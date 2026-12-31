"""Plain HTTP requests: where an address leads, robots.txt, the sitemap, and link checks."""

import asyncio
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import cast
from urllib.parse import urljoin, urlsplit

import httpx2
from protego import Protego

from zovapex.modules.leads.normalize import normalize_website
from zovapex.visitor.contract import LinkOut, Problem, ProblemCode, SiteOut
from zovapex.visitor.guard import Blocked, Guard
from zovapex.visitor.settings import get_settings

ROBOT_NAME = "ZovapexBot"
MAX_REDIRECTS = 5
MAX_ROBOTS_BYTES = 500_000
ROBOTS_LIFETIME = 600
# Codes with which a site turns robots away. We take the hint and do not try another way.
REFUSALS = {401, 403, 407, 429, 451}
LONGEST_CRAWL_DELAY = 30

_robots_cache: dict[str, tuple[float, Protego | None, bool]] = {}


def identity() -> str:
    contact = get_settings().visitor_contact_url
    return f"{ROBOT_NAME}/1.0" + (f"; +{contact}" if contact else "")


def user_agent(chromium: str = "159.0.0.0") -> str:
    """A phone browser, because that is what is measured, which also says plainly who it is."""
    return (
        "Mozilla/5.0 (Linux; Android 10; K) AppleWebKit/537.36 (KHTML, like Gecko) "
        f"Chrome/{chromium.split('.')[0]}.0.0.0 Mobile Safari/537.36 (compatible; {identity()})"
    )


def origin(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


def problem(code: str, message: str, status: int | None = None) -> Problem:
    return Problem(code=cast(ProblemCode, code), message=message, status=status)


def status_problem(status: int) -> Problem | None:
    if status in REFUSALS:
        return problem("refused", f"The website turned our visit away (code {status}).", status)
    if status >= 400:
        return problem("http_error", f"The website answered with error {status}.", status)
    return None


@asynccontextmanager
async def client(guard: Guard) -> AsyncIterator[httpx2.AsyncClient]:
    # Certificates are judged by the browser, which knows how to complete a chain. Here only public
    # data is read, and refusing it would hide where a site with a faulty certificate leads.
    async with httpx2.AsyncClient(
        proxy=guard.url,
        verify=False,
        trust_env=False,
        timeout=15,
        headers={"User-Agent": user_agent(), "Accept-Language": "*"},
    ) as http:
        yield http


async def _robots(http: httpx2.AsyncClient, url: str) -> tuple[Protego | None, bool]:
    """Rules of the site, and whether robots may visit at all when there are none (RFC 9309)."""
    key = origin(url)
    now = time.monotonic()
    cached = _robots_cache.get(key)
    if cached and cached[0] > now:
        return cached[1], cached[2]
    rules, open_to_all = None, True
    try:
        async with http.stream("GET", f"{key}/robots.txt", follow_redirects=True) as response:
            if response.status_code == 200:
                body = b""
                async for chunk in response.aiter_bytes():
                    body += chunk
                    if len(body) > MAX_ROBOTS_BYTES:
                        break
                rules = Protego.parse(body[:MAX_ROBOTS_BYTES].decode("utf-8", "replace"))
            elif response.status_code >= 500 or response.status_code == 429:
                open_to_all = False
    except httpx2.TimeoutException:
        raise Blocked("timeout", "The website took too long to answer.") from None
    except (httpx2.HTTPError, httpx2.InvalidURL):
        raise Blocked("unreachable", "The website closed the connection.") from None
    for stale in [k for k, value in _robots_cache.items() if value[0] <= now]:
        del _robots_cache[stale]
    _robots_cache[key] = (now + ROBOTS_LIFETIME, rules, open_to_all)
    return rules, open_to_all


async def robots_problem(http: httpx2.AsyncClient, url: str) -> Problem | None:
    rules, open_to_all = await _robots(http, url)
    if not open_to_all:
        return problem("robots", "The website's rules for robots could not be read, so we left.")
    if rules is None:
        return None
    if not rules.can_fetch(url, ROBOT_NAME):
        return problem("robots", "The website's robots.txt asks automated visitors to stay away.")
    if float(rules.crawl_delay(ROBOT_NAME) or 0) > LONGEST_CRAWL_DELAY:
        return problem("robots", "The website asks robots to visit more slowly than we can.")
    return None


async def open_site(guard: Guard, url: str) -> SiteOut:
    """Follow the address to its page. https is tried first; http only when https is not there."""
    secure = url.replace("http://", "https://", 1)
    async with client(guard) as http:
        try:
            return await _follow(guard, http, secure)
        except Blocked as error:
            if error.code != "unreachable":
                return SiteOut(url=url, problem=problem(error.code, str(error)))
        plain = secure.replace("https://", "http://", 1)
        try:
            site = await _follow(guard, http, plain)
        except Blocked as error:
            return SiteOut(url=url, problem=problem(error.code, str(error)))
        site.https_error = "Nothing answers at the https address."
        return site


async def _follow(guard: Guard, http: httpx2.AsyncClient, url: str) -> SiteOut:
    redirects: list[str] = []
    while True:
        try:
            clean, domain = normalize_website(url)
        except ValueError:
            raise Blocked("unsafe", "The website leads to an address we cannot open.") from None
        if domain is None:
            message = "This address leads to a page on another platform, not to a website."
            return SiteOut(url=clean, redirects=redirects, problem=problem("platform", message))
        await guard.check(clean)
        if found := await robots_problem(http, clean):
            return SiteOut(url=clean, redirects=redirects, problem=found)
        try:
            async with http.stream("GET", clean) as response:
                status, location = response.status_code, response.headers.get("location")
        except httpx2.TimeoutException:
            raise Blocked("timeout", "The website took too long to answer.") from None
        except (httpx2.HTTPError, httpx2.InvalidURL):
            raise Blocked("unreachable", "The website closed the connection.") from None
        if status in (301, 302, 303, 307, 308) and location:
            if len(redirects) >= MAX_REDIRECTS:
                message = "The website keeps redirecting without arriving anywhere."
                return SiteOut(
                    url=clean, redirects=redirects, problem=problem("http_error", message, status)
                )
            redirects.append(clean)
            url = urljoin(clean, location)
            continue
        rules, _ = await _robots(http, clean)
        site = SiteOut(
            url=clean,
            redirects=redirects,
            problem=status_problem(status),
            robots_url=f"{origin(clean)}/robots.txt",
            has_robots=rules is not None,
            crawl_delay=float(rules.crawl_delay(ROBOT_NAME) or 0) if rules else 0,
        )
        if site.problem is None:
            site.sitemap_url = await _sitemap(http, clean, rules)
        return site


async def _sitemap(http: httpx2.AsyncClient, url: str, rules: Protego | None) -> str | None:
    listed = [urljoin(url, str(s)) for s in rules.sitemaps] if rules else []
    for candidate in [*listed[:2], f"{origin(url)}/sitemap.xml"]:
        if rules and not rules.can_fetch(candidate, ROBOT_NAME):
            continue
        try:
            async with http.stream("GET", candidate, follow_redirects=True) as response:
                if response.status_code != 200:
                    continue
                async for chunk in response.aiter_bytes():
                    # Some sites answer every address with their home page.
                    if b"<urlset" in chunk[:5000] or b"<sitemapindex" in chunk[:5000]:
                        return candidate[:2000]
                    break
        except (httpx2.HTTPError, httpx2.InvalidURL):
            continue
    return None


async def check_links(guard: Guard, urls: list[str], delay: float) -> list[LinkOut]:
    """Ask for each address. Only "not found" is reported, and only after asking twice."""
    results = []
    async with client(guard) as http:
        for url in urls:
            try:
                allowed = await robots_problem(http, url) is None
            except Blocked:
                allowed = False
            status = await _status(http, url) if allowed else None
            if status in (404, 410):
                await asyncio.sleep(max(delay, 1))
                status = status if await _status(http, url) == status else None
            results.append(LinkOut(url=url, status=status))
            await asyncio.sleep(delay)
    return results


async def _status(http: httpx2.AsyncClient, url: str) -> int | None:
    try:
        async with http.stream("GET", url, follow_redirects=True) as response:
            return response.status_code
    except (httpx2.HTTPError, httpx2.InvalidURL):
        return None
