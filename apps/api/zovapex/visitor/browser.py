"""Opens one page in a fresh browser and measures it."""

import asyncio
import base64
import re
from functools import cache
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import structlog
from playwright.async_api import Browser, Page, Playwright, async_playwright
from playwright.async_api import Error as BrowserError
from playwright.async_api import TimeoutError as BrowserTimeout
from pydantic import ValidationError

from zovapex.visitor import web
from zovapex.visitor.contract import Facts, PageOut, Problem, Timing
from zovapex.visitor.guard import Guard
from zovapex.visitor.settings import get_settings

log = structlog.get_logger()

PHONE = {"width": 390, "height": 844}
DESKTOP = {"width": 1280, "height": 800}
LOAD_TIMEOUT_MS = 25_000
VISIT_TIMEOUT = 100
# A slow first result is measured again, because one bad moment proves nothing.
SLOW_PAINT_MS = 4000
# The preset browsers call "Fast 4G".
CONNECTION = {
    "offline": False,
    "latency": 165,
    "downloadThroughput": 1_012_500,
    "uploadThroughput": 168_750,
}
_CERTIFICATE = re.compile(r"ERR_(CERT|SSL)_")
_CHALLENGE = re.compile(
    r"just a moment\.\.\.|attention required! \| cloudflare|verify(ing)? (that )?you are (a )?human"
    r"|are you a robot|access denied|pardon our interruption",
    re.IGNORECASE,
)
# Addresses belong to people. They are only collected with a lawful reason, which is not here.
_EMAIL = re.compile(r"[\w.+%-]+@[\w-]+(\.[\w-]+)+")
_PAINT = """() => new Promise((resolve) => {
  let paint = null;
  let shift = 0;
  try {
    new PerformanceObserver((list) => { for (const e of list.getEntries()) paint = e.startTime; })
      .observe({ type: "largest-contentful-paint", buffered: true });
    new PerformanceObserver((list) => {
      for (const e of list.getEntries()) if (!e.hadRecentInput) shift += e.value;
    }).observe({ type: "layout-shift", buffered: true });
  } catch {}
  setTimeout(() => resolve([paint, shift]), 200);
})"""


@cache
def _extract() -> str:
    return (Path(__file__).parent / "extract.js").read_text()


def hide_emails(value: Any) -> Any:
    if isinstance(value, str):
        return _EMAIL.sub("[email address]", value)
    if isinstance(value, list):
        return [hide_emails(item) for item in value]
    if isinstance(value, dict):
        return {key: hide_emails(item) for key, item in value.items()}
    return value


def same_site(a: str, b: str) -> bool:
    hosts = [(urlsplit(url).hostname or "").removeprefix("www.") for url in (a, b)]
    return hosts[0] == hosts[1]


def _failure(error: Exception) -> Problem:
    text = str(error)
    if _CERTIFICATE.search(text):
        return web.problem("certificate", "Browsers show a security warning instead of this page.")
    if isinstance(error, BrowserTimeout):
        return web.problem("timeout", "The page took too long to answer.")
    if "ERR_ABORTED" in text or "Download is starting" in text:
        return web.problem("not_a_page", "This address is a file, not a page.")
    if "net::ERR_" in text:
        return web.problem("unreachable", "The website closed the connection.")
    return web.problem("crashed", "The page could not be shown in a browser.")


async def visit(guard: Guard, url: str, *, first: bool) -> PageOut:
    async with web.client(guard) as http:
        if found := await web.robots_problem(http, url):
            return PageOut(url=url, final_url=url, problem=found)
    await guard.check(url)
    async with async_playwright() as playwright:
        browser = await _launch(playwright, guard)
        try:
            return await asyncio.wait_for(_measure(browser, guard, url, first), VISIT_TIMEOUT)
        except TimeoutError:
            found = web.problem("timeout", "The page kept the browser busy for too long.")
        except BrowserError as error:
            found = _failure(error)
        except (ValidationError, ValueError, TypeError):
            # The page interfered with the measurement. Nothing it said is used.
            log.warning("page_facts_rejected", exc_info=True)
            found = web.problem("crashed", "The page could not be measured.")
        finally:
            await browser.close()
    return PageOut(url=url, final_url=url, problem=found)


async def _launch(playwright: Playwright, guard: Guard) -> Browser:
    return await playwright.chromium.launch(
        chromium_sandbox=get_settings().visitor_sandbox,
        # "<-loopback>" removes Chromium's exception for local addresses: they use the guard too.
        proxy={"server": guard.url, "bypass": "<-loopback>"},
        args=[
            "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
            "--disable-quic",
            "--disable-dev-shm-usage",
        ],
    )


async def _page(browser: Browser, size: dict[str, int], *, phone: bool) -> Page:
    context = await browser.new_context(
        viewport=size,  # type: ignore[arg-type]
        is_mobile=phone,
        has_touch=phone,
        user_agent=web.user_agent(browser.version),
        accept_downloads=False,
        service_workers="block",
    )
    context.set_default_timeout(LOAD_TIMEOUT_MS)
    return await context.new_page()


async def _open(page: Page, url: str) -> tuple[int | None, bool]:
    """Status code, and whether the page finished loading."""
    response = await page.goto(url, wait_until="commit")
    finished = True
    try:
        await page.wait_for_load_state("load")
        await page.wait_for_load_state("networkidle", timeout=3000)
    except BrowserTimeout:
        finished = bool(await page.evaluate("document.readyState === 'complete'"))
    return (response.status if response else None), finished


async def _load_phone(browser: Browser, guard: Guard, url: str) -> tuple[Page, int | None, Timing]:
    page = await _page(browser, PHONE, phone=True)
    requests = 0

    def count(_: object) -> None:
        nonlocal requests
        requests += 1

    page.on("request", count)
    session = await page.context.new_cdp_session(page)
    await session.send("Network.enable")
    await session.send("Network.emulateNetworkConditions", CONNECTION)
    before = guard.received
    status, finished = await _open(page, url)
    paint, shift = await page.evaluate(_PAINT)
    timing = Timing(
        largest_paint_ms=round(paint) if paint else None,
        layout_shift=round(shift, 3),
        received_bytes=guard.received - before,
        request_count=requests,
        finished=finished,
        runs=1,
    )
    return page, status, timing


async def _measure(browser: Browser, guard: Guard, url: str, first: bool) -> PageOut:
    page, status, timing = await _load_phone(browser, guard, url)
    result = PageOut(url=url, final_url=page.url[:2000], status=status)
    result.problem = web.status_problem(status or 0)
    if result.problem:
        return result
    if not same_site(url, page.url):
        message = "This page sends visitors to a different website."
        result.problem = web.problem("not_a_page", message)
        return result
    kind = await page.evaluate("document.contentType")
    if kind not in ("text/html", "application/xhtml+xml"):
        result.problem = web.problem("not_a_page", "This address is a file, not a page.")
        return result
    raw = await page.evaluate(_extract())
    result.facts = Facts.model_validate(hide_emails(raw))
    facts = result.facts
    if len(facts.text) < 1500 and _CHALLENGE.search(f"{facts.title}\n{facts.text}"):
        result.facts = None
        result.problem = web.problem(
            "refused", "The website asked our visit to prove it is human, so we left."
        )
        return result
    result.phone_image = await _picture(page)
    if first:
        if (timing.largest_paint_ms or 0) > SLOW_PAINT_MS:
            await page.context.close()
            _, _, again = await _load_phone(browser, guard, url)
            best = min(timing, again, key=lambda t: t.largest_paint_ms or 10**9)
            timing = best.model_copy(update={"runs": 2})
        result.desktop_image = await _desktop(browser, url)
    result.timing = timing
    return result


async def _picture(page: Page) -> str | None:
    try:
        data = await page.screenshot(type="jpeg", quality=60, scale="css", timeout=10_000)
    except BrowserError:
        return None
    return base64.b64encode(data).decode()


async def _desktop(browser: Browser, url: str) -> str | None:
    """A picture is a bonus: the report does not depend on it."""
    page = await _page(browser, DESKTOP, phone=False)
    try:
        await _open(page, url)
    except BrowserError:
        return None
    return await _picture(page)
