"""The visitor against real sockets and a real browser, on local test websites."""

import asyncio
from collections.abc import Callable, Coroutine, Iterator
from typing import Any

import pytest
from pydantic import ValidationError

from tests.website import Websites
from zovapex.visitor import browser, guard, web
from zovapex.visitor.contract import PageOut, SiteOut
from zovapex.visitor.guard import Blocked, Guard
from zovapex.visitor.settings import VisitorSettings, get_settings


@pytest.fixture(scope="module")
def websites() -> Iterator[Websites]:
    server = Websites()
    server.start()
    yield server
    server.shutdown()


@pytest.fixture(autouse=True)
def fresh(websites: Websites, monkeypatch: pytest.MonkeyPatch) -> None:
    websites.seen.clear()
    web._robots_cache.clear()
    # Tests may run as root, where Chromium's sandbox cannot start.
    monkeypatch.setattr(get_settings(), "visitor_sandbox", False)


def guarded[T](websites: Websites, action: Callable[[Guard], Coroutine[Any, Any, T]]) -> T:
    async def run() -> T:
        async with Guard(max_bytes=5_000_000, test_hosts=websites.hosts) as active:
            return await action(active)

    return asyncio.run(run())


def open_site(websites: Websites, host: str) -> SiteOut:
    return guarded(websites, lambda g: web.open_site(g, f"http://{host}/"))


def visit(websites: Websites, url: str, *, first: bool = False) -> PageOut:
    return guarded(websites, lambda g: browser.visit(g, url, first=first))


@pytest.mark.parametrize(
    ("address", "public"),
    [
        ("93.184.215.14", True),
        ("2606:2800:21f:cb07:6820:80da:af6b:8b2c", True),
        ("127.0.0.1", False),
        ("10.1.2.3", False),
        ("172.17.0.1", False),
        ("192.168.0.1", False),
        ("169.254.169.254", False),
        ("100.64.0.1", False),
        ("0.0.0.0", False),  # noqa: S104
        ("0.1.2.3", False),
        ("224.0.0.251", False),
        ("255.255.255.255", False),
        ("::1", False),
        ("::", False),
        ("fe80::1%eth0", False),
        ("fd00::1", False),
        ("::ffff:10.0.0.1", False),
        ("64:ff9b::a00:1", False),
        ("2002:a00:1::", False),
        ("2001:0:1::1", False),
    ],
)
def test_only_public_addresses_are_allowed(address: str, public: bool) -> None:
    assert guard.is_public(address) is public


@pytest.mark.parametrize(
    ("host", "port"),
    [
        ("127.0.0.1", 80),
        ("localhost", 80),
        ("2130706433", 80),
        ("0x7f.1", 443),
        ("[::1]", 80),
        ("1.1.1.1", 5432),
    ],
)
def test_names_for_private_addresses_are_refused(host: str, port: int) -> None:
    with pytest.raises(Blocked) as error:
        asyncio.run(guard.resolve(host.strip("[]"), port))
    assert error.value.code == "unsafe"


def test_one_private_answer_refuses_the_whole_name(monkeypatch: pytest.MonkeyPatch) -> None:
    async def lookup(*_: object, **__: object) -> list[Any]:
        return [(0, 0, 0, "", ("93.184.215.14", 80)), (0, 0, 0, "", ("10.0.0.5", 80))]

    async def run() -> None:
        monkeypatch.setattr(asyncio.get_running_loop(), "getaddrinfo", lookup)
        await guard.resolve("rebinding.example", 80)

    with pytest.raises(Blocked, match="public internet"):
        asyncio.run(run())


def test_where_an_address_leads(websites: Websites) -> None:
    site = open_site(websites, "moved.test")
    assert site.problem is None
    assert (site.url, site.redirects) == ("http://good.test/", ["http://moved.test/"])
    assert site.sitemap_url == "http://good.test/sitemap.xml"
    assert (site.has_robots, bool(site.https_error)) == (True, True)
    assert all("ZovapexBot/1.0" in agent for _, _, agent in websites.seen)


@pytest.mark.parametrize(
    ("host", "code"),
    [
        ("blocked.test", "refused"),
        ("busy.test", "refused"),
        ("robots.test", "robots"),
        ("patient.test", "robots"),
        ("broken.test", "http_error"),
        ("loop.test", "http_error"),
        ("platform.test", "platform"),
    ],
)
def test_websites_that_cannot_be_visited_say_why(websites: Websites, host: str, code: str) -> None:
    site = open_site(websites, host)
    assert site.problem is not None
    assert site.problem.code == code
    if code == "robots":
        assert {path for _, path, _ in websites.seen} == {"/robots.txt"}


def test_a_redirect_into_a_private_network_is_refused(
    websites: Websites, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def resolves_inside(host: str, port: int) -> str:
        raise Blocked("unsafe", f"{host}:{port}")

    monkeypatch.setattr(guard, "resolve", resolves_inside)
    site = open_site(websites, "inside.test")
    assert site.problem is not None
    assert site.problem.code == "unsafe"


def test_a_page_is_measured(websites: Websites) -> None:
    page = visit(websites, "http://good.test/contact", first=True)
    assert page.problem is None
    facts, timing = page.facts, page.timing
    assert facts and timing and page.phone_image and page.desktop_image
    assert facts.title == "Contact | Harbour Plumbing Sydney"
    assert facts.description == "Contact at Harbour Plumbing."
    assert (facts.language, facts.has_viewport, facts.has_phone_link) == ("en-AU", True, True)
    assert [(h.level, h.text) for h in facts.headings] == [(1, "Contact")]
    assert facts.structured_types == ["Plumber"]
    assert facts.forms[0].fields == ["text", "email", "textarea", "radio"]
    assert facts.content_width == facts.screen_width == 390
    assert (facts.image_count, facts.images_without_alt, facts.broken_images) == (1, 0, [])
    assert timing.finished and timing.largest_paint_ms and timing.received_bytes > 1000


def test_faults_are_seen_and_addresses_of_people_are_not_kept(websites: Websites) -> None:
    page = visit(websites, "http://flawed.test/")
    assert page.facts
    assert page.facts.content_width >= 900 > page.facts.screen_width
    assert page.facts.broken_images == ["http://flawed.test/missing.png"]
    assert page.facts.robots == "noindex, follow"
    assert "Hidden words" not in page.facts.text
    assert "owner@" not in page.model_dump_json()
    assert "[email address]" in page.facts.text


@pytest.mark.parametrize(
    ("url", "code"),
    [
        ("http://challenge.test/", "refused"),
        ("http://good.test/nothing", "http_error"),
        ("http://good.test/private/x", "robots"),
        ("http://leaves.test/", "not_a_page"),
        ("http://file.test/", "not_a_page"),
        ("http://liar.test/", "crashed"),
    ],
)
def test_pages_that_give_no_measurement_say_why(websites: Websites, url: str, code: str) -> None:
    page = visit(websites, url)
    assert page.problem is not None
    assert (page.problem.code, page.facts) == (code, None)


def test_a_hostile_page_cannot_reach_inside(
    websites: Websites, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked = []

    async def refuse(host: str, port: int) -> str:
        asked.append(host)
        raise Blocked("unsafe", "")

    monkeypatch.setattr(guard, "resolve", refuse)
    page = visit(websites, "http://hostile.test/")
    assert page.facts
    assert {"127.0.0.1", "metadata.test"} <= set(asked), "the page must have tried"
    assert not [path for _, path, _ in websites.seen if "secret" in path]


def test_the_footer_of_a_page_with_a_huge_menu_is_read(websites: Websites) -> None:
    facts = visit(websites, "http://menu.test/").facts
    assert facts and facts.links_cut
    assert len(facts.links) == 400
    assert facts.links[-1].url == "https://www.instagram.com/bigshoptest"


def test_signs_of_things_not_shown_are_noticed(websites: Websites) -> None:
    facts = visit(websites, "http://hints.test/").facts
    assert facts and set(facts.signs) == {"reviews", "form", "social", "business"}
    assert facts.contact_link_top is not None
    plain = visit(websites, "http://flawed.test/").facts
    assert plain and (plain.signs, plain.contact_link_top) == ([], None)


def test_a_hidden_main_heading_is_noticed(websites: Websites) -> None:
    hidden = visit(websites, "http://flawed.test/about").facts
    missing = visit(websites, "http://flawed.test/").facts
    assert hidden and missing
    assert (hidden.headings, hidden.hidden_main_heading) == ([], True)
    assert (missing.headings, missing.hidden_main_heading) == ([], False)


def test_links_are_checked_within_the_rules(websites: Websites) -> None:
    urls = [f"http://good.test/{path}" for path in ("services", "nothing", "private/x")]
    answers = guarded(websites, lambda g: web.check_links(g, urls, 0))
    assert [a.status for a in answers] == [200, 404, None]
    paths = [path for _, path, _ in websites.seen]
    assert (paths.count("/nothing"), paths.count("/private/x")) == (2, 0)


def test_downloads_are_limited(websites: Websites) -> None:
    async def run() -> PageOut:
        async with Guard(max_bytes=300, test_hosts=websites.hosts) as active:
            return await browser.visit(active, "http://good.test/", first=False)

    page = asyncio.run(run())
    assert page.problem is not None
    assert page.facts is None


def test_unsafe_settings_are_refused() -> None:
    hosts = "a.test=127.0.0.1:1"
    with pytest.raises(ValidationError, match="automated tests"):
        VisitorSettings(environment="development", visitor_test_hosts=hosts)
    with pytest.raises(ValidationError, match="SANDBOX"):
        VisitorSettings(environment="production", visitor_sandbox=False)
    with pytest.raises(ValidationError, match="CONTACT_URL"):
        VisitorSettings(environment="production")
