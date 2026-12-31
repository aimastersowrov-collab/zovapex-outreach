"""Research from the API to the report, with the real visitor and browser on local websites."""

from collections.abc import Iterator
from datetime import date
from typing import Any
from uuid import UUID

import boto3
import pytest
from fastapi.testclient import TestClient
from moto import mock_aws
from sqlalchemy.exc import IntegrityError

from tests.conftest import Join, Queue, SignUp, error_code, organization_id
from tests.website import Websites
from zovapex.core import blobs
from zovapex.core.config import get_settings
from zovapex.core.db import session_scope, set_context
from zovapex.models import ResearchFinding
from zovapex.modules.jobs import service
from zovapex.modules.research import checks, job, languages, pages, provider
from zovapex.modules.research.checks import Found, NotTested, Passed, SeenPage, Site
from zovapex.modules.research.provider import BrowserVisitor, VisitorUnavailable
from zovapex.visitor import app as visitor
from zovapex.visitor import web
from zovapex.visitor.contract import Facts, Link, LinkOut, Timing
from zovapex.worker import jobs

VISITED = "http://flawed.test/"


@pytest.fixture(scope="module")
def websites() -> Iterator[Websites]:
    server = Websites()
    server.start()
    yield server
    server.shutdown()


@pytest.fixture
def research(
    websites: Websites, monkeypatch: pytest.MonkeyPatch, tmp_path: object
) -> Iterator[BrowserVisitor]:
    websites.seen.clear()
    web._robots_cache.clear()
    hosts = ",".join(f"{n}={a}:{p}" for n, (a, p) in websites.hosts.items())
    monkeypatch.setattr(visitor.settings, "visitor_test_hosts", hosts)
    monkeypatch.setattr(visitor.settings, "visitor_sandbox", False)
    monkeypatch.setattr(job, "MIN_DELAY", 0.01)
    monkeypatch.setattr(get_settings(), "storage_folder", str(tmp_path))
    blobs.get_store.cache_clear()
    client = BrowserVisitor("http://visitor")
    with TestClient(visitor.app, base_url="http://visitor") as http:
        client._http = http
        monkeypatch.setattr(job, "get_visitor", lambda: client)
        monkeypatch.setattr("zovapex.modules.research.routes.get_visitor", lambda: client)
        yield client
    blobs.get_store.cache_clear()


def add_lead(client: TestClient, name: str, website: str | None, **values: str) -> str:
    response = client.post("/v1/leads", json={"name": name, "website_url": website, **values})
    assert response.status_code == 201, response.text
    return response.json()["id"]  # type: ignore[no-any-return]


def start(client: TestClient, *lead_ids: str) -> dict[str, Any]:
    response = client.post("/v1/research", json={"lead_ids": lead_ids})
    assert response.status_code == 201, response.text
    return response.json()  # type: ignore[no-any-return]


def latest(client: TestClient, lead_id: str) -> dict[str, Any]:
    summary = client.get(f"/v1/leads/{lead_id}/research").json()[0]
    return client.get(f"/v1/research/{summary['id']}").json()  # type: ignore[no-any-return]


def outcomes(report: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {f["code"]: f for f in report["findings"]}


def test_a_flawed_website(
    sign_up: SignUp, queue: Queue, research: BrowserVisitor, websites: Websites
) -> None:
    ana = sign_up("ana")
    for name, problems in {
        "Website redesign": ["Site is slow on phones", "Pages do not fit the screen on mobile"],
        "SEO": ["Not found on Google"],
        "Mobile app development": ["No app"],
        "Bookkeeping": ["Messy accounts"],
    }.items():
        body = {"name": name, "description": f"{name} for businesses", "problems": problems}
        assert ana.post("/v1/services", json=body).status_code == 201
    lead = add_lead(ana, "Flawed", VISITED, phone="+61 2 5550 1234", country_code="AU")
    assert start(ana, lead)["job"]["total"] == 1
    queue.work()

    report = latest(ana, lead)
    assert (report["status"], report["final_url"]) == ("complete", VISITED)
    found = outcomes(report)
    assert set(found) == {c.code for c in checks.CHECKS}, "every check reports its outcome"
    problems = {code for code, f in found.items() if f["outcome"] == "problem"}
    assert problems == {
        "broken_images", "broken_links", "business_details", "contact", "copyright_year",
        "descriptions", "first_screen_action", "headings", "hidden_from_search", "https",
        "mobile_setup", "mobile_width", "online_enquiry", "reviews", "services_page", "sitemap",
        "social", "tap_to_call", "titles",
    }  # fmt: skip
    visited = {p["url"] for p in report["pages"]} | {"http://flawed.test/robots.txt"}
    for finding in report["findings"]:
        if finding["outcome"] == "not_tested":
            assert (finding["evidence"], finding["confidence"]) == ([], None)
            assert finding["explanation"]
        else:
            assert {e["url"] for e in finding["evidence"]} <= visited
            assert 1 <= finding["confidence"] <= 100
            assert finding["confidence_reason"] and finding["explanation"]
    [gone, team] = sorted(e["observed"] for e in found["broken_links"]["evidence"])
    assert "“Old offer” goes to http://flawed.test/gone" in gone
    assert "“Our team”" in team
    assert "pixels wide on a screen of 390" in found["mobile_width"]["evidence"][0]["observed"]
    assert found["copyright_year"]["title"] == "The footer still says 2019"

    names = [s["service_name"] for s in report["suggestions"]]
    assert set(names) == {"Website redesign", "SEO"}
    redesign = report["suggestions"][names.index("Website redesign")]
    reasons = {r["finding_code"]: r["text"] for r in redesign["reasons"]}
    assert "Pages do not fit the screen" in reasons["mobile_width"]
    # The page was fast, so a listed speed problem is no reason for anything found here.
    assert outcomes(report)["speed"]["outcome"] == "passed"
    assert not any("Site is slow on phones" in text for text in reasons.values())
    assert {r["finding_code"] for r in redesign["reasons"]} <= problems

    assert "owner@" not in ana.get(f"/v1/research/{report['id']}").text
    page = report["pages"][0]
    picture = ana.get(f"/v1/research/pages/{page['id']}/phone.jpg")
    assert picture.headers["content-type"] == "image/jpeg"
    assert picture.content.startswith(b"\xff\xd8\xff")
    assert ana.get("/v1/jobs").json()[0]["result"] == {
        "complete": 1, "unreadable": 0, "skipped": 0,
    }  # fmt: skip
    pages = [path for host, path, _ in websites.seen if host == "flawed.test"]
    assert pages.count("/about") == 1, "each page is visited once"


def test_a_good_website_gets_no_invented_problems(
    sign_up: SignUp, queue: Queue, research: BrowserVisitor
) -> None:
    ana = sign_up("ana")
    body = {"name": "Website redesign", "description": "New websites", "problems": ["Slow site"]}
    ana.post("/v1/services", json=body)
    lead = add_lead(ana, "Good", "http://moved.test/")
    start(ana, lead)
    queue.work()
    report = latest(ana, lead)
    problems = {c for c, f in outcomes(report).items() if f["outcome"] == "problem"}
    # The local test server cannot offer https.
    assert problems == {"https"}
    assert report["site"]["redirects"] == ["http://moved.test/"]
    assert report["site"]["social"] == {"Facebook": "https://www.facebook.com/harbourplumbingtest"}
    assert {p["kind"] for p in report["pages"]} == {"home", "services", "contact", "reviews"}


def test_unreadable_websites_do_not_stop_the_others(
    sign_up: SignUp, queue: Queue, research: BrowserVisitor
) -> None:
    ana = sign_up("ana")
    expected = {
        "blocked.test": "refused",
        "challenge.test": "refused",
        "robots.test": "robots",
        "platform.test": "platform",
        "broken.test": "http_error",
        "empty.test": "not_a_page",
        "old.test": None,
    }
    leads = {host: add_lead(ana, host, f"http://{host}/") for host in expected}
    social = add_lead(ana, "Social", "facebook.com/someone")
    started = start(ana, *leads.values(), social)
    assert (started["job"]["total"], started["skipped"]) == (7, 1)
    queue.work()
    for host, code in expected.items():
        report = latest(ana, leads[host])
        assert report["problem_code"] == code, host
        assert report["status"] == ("unreadable" if code else "complete")
        if code:
            assert report["problem_message"]
            assert (report["findings"], report["suggestions"]) == ([], [])
    old = outcomes(latest(ana, leads["old.test"]))
    assert old["mobile_setup"]["outcome"] == "problem"
    # No phone layout and no known language: these cannot be judged, so nothing is claimed.
    for code in ("mobile_width", "small_text", "first_screen_action", "reviews", "services_page"):
        assert old[code]["outcome"] == "not_tested"
    finished = ana.get("/v1/jobs").json()[0]
    assert finished["status"] == "succeeded"
    assert finished["result"] == {"complete": 1, "unreadable": 6, "skipped": 0}


def test_pausing_works_during_a_visit(
    sign_up: SignUp, queue: Queue, research: BrowserVisitor, monkeypatch: pytest.MonkeyPatch
) -> None:
    ana = sign_up("ana")
    lead = add_lead(ana, "Good", "http://good.test/")
    job_id = start(ana, lead)["job"]["id"]
    real, commands = research.open_page, ["pause"]

    def pauses_meanwhile(url: str, *, first: bool) -> Any:
        answer = real(url, first=first)
        if commands:
            command = commands.pop()
            assert ana.post(f"/v1/jobs/{job_id}/{command}").status_code == 200
        return answer

    monkeypatch.setattr(research, "open_page", pauses_meanwhile)
    queue.work()
    assert latest(ana, lead)["status"] == "paused"
    assert latest(ana, lead)["pages"] == [], "a visit that ended after the pause is not used"
    assert error_code(ana.post("/v1/research", json={"lead_ids": [lead]})) == "already_running"
    ana.post(f"/v1/jobs/{job_id}/resume")
    queue.work()
    assert latest(ana, lead)["status"] == "complete"

    commands.append("cancel")
    start_again = start(ana, lead)["job"]["id"]
    job_id = start_again
    queue.work()
    assert [r["status"] for r in ana.get(f"/v1/leads/{lead}/research").json()] == [
        "stopped", "complete",
    ]  # fmt: skip


def test_visitor_outage_is_not_blamed_on_the_website(
    sign_up: SignUp, queue: Queue, research: BrowserVisitor, monkeypatch: pytest.MonkeyPatch
) -> None:
    def down(*_: object, **__: object) -> None:
        raise VisitorUnavailable

    ana = sign_up("ana")
    lead = add_lead(ana, "Good", "http://good.test/")
    job_id = start(ana, lead)["job"]["id"]
    with monkeypatch.context() as patch:
        patch.setattr(research, "open_site", down)
        patch.setattr(research, "healthy", lambda: False)
        queue.work()
    assert ana.get(f"/v1/jobs/{job_id}").json()["status"] == "failed"
    assert ana.get(f"/v1/leads/{lead}/research").json() == []

    # The service is fine, but this one website keeps breaking it.
    monkeypatch.setattr(research, "open_page", down)
    ana.post(f"/v1/jobs/{job_id}/resume")
    queue.work()
    assert ana.get(f"/v1/jobs/{job_id}").json()["status"] == "succeeded"
    assert latest(ana, lead)["problem_code"] == "crashed"


def test_who_may_do_and_see_what(
    sign_up: SignUp, join: Join, queue: Queue, research: BrowserVisitor
) -> None:
    ana, bob = sign_up("ana"), sign_up("bob")
    viewer = join(ana, "vic", "viewer")
    lead = add_lead(ana, "Good", "http://good.test/")
    assert error_code(viewer.post("/v1/research", json={"lead_ids": [lead]})) == "permission_denied"
    assert bob.post("/v1/research", json={"lead_ids": [lead]}).status_code == 404
    start(ana, lead)
    queue.work()
    report = latest(viewer, lead)
    picture = f"/v1/research/pages/{report['pages'][0]['id']}/phone.jpg"
    assert viewer.get(picture).status_code == 200
    assert bob.get(f"/v1/leads/{lead}/research").json() == []
    assert bob.get(f"/v1/research/{report['id']}").status_code == 404
    assert bob.get(picture).status_code == 404

    nothing = add_lead(ana, "None", None)
    assert error_code(ana.post("/v1/research", json={"lead_ids": [nothing]})) == "no_website"
    ana.delete(f"/v1/leads/{lead}")
    assert ana.get(f"/v1/research/{report['id']}").status_code == 404
    assert ana.get(picture).status_code == 404


def test_without_a_visitor_the_app_says_so(sign_up: SignUp) -> None:
    provider.get_visitor.cache_clear()
    ana = sign_up("ana")
    lead = add_lead(ana, "Good", "http://good.test/")
    response = ana.post("/v1/research", json={"lead_ids": [lead]})
    assert (response.status_code, error_code(response)) == (503, "research_unavailable")


def test_the_database_refuses_a_claim_without_evidence(
    sign_up: SignUp, queue: Queue, research: BrowserVisitor
) -> None:
    ana = sign_up("ana")
    lead = add_lead(ana, "Blocked", "http://blocked.test/")
    start(ana, lead)
    queue.work()
    organization = organization_id(ana)
    with session_scope() as db:
        set_context(db, organization_id=organization)
        db.add(
            ResearchFinding(
                organization_id=organization, report_id=UUID(latest(ana, lead)["id"]), code="x",
                category="seo", outcome="problem", title="Invented", explanation="", importance=1,
                confidence=90, evidence=[],
            )
        )  # fmt: skip
        with pytest.raises(IntegrityError, match="claims_have_evidence"):
            db.flush()


def facts(**values: Any) -> Facts:
    return Facts.model_validate(
        {
            "title": "Shop", "description": "d", "robots": None, "language": "en",
            "has_viewport": True, "headings": [{"level": 1, "text": "Shop"}], "links": [],
            "buttons": [], "forms": [], "frame_hosts": [], "structured_types": [],
            "has_phone_link": False, "has_email_link": False, "image_count": 0,
            "images_without_alt": 0, "broken_images": [], "content_width": 390,
            "screen_width": 390, "text_length": 1000, "small_text_length": 0, "text": "Hello",
        } | values
    )  # fmt: skip


def outcome(code: str, timing: Timing | None = None, **values: Any) -> checks.Outcome:
    page = SeenPage("https://a.example/", "home", facts(**values), timing)
    site = Site([page], date(2026, 12, 31), phone="+61 2 5550 1234")
    return next(c for c in checks.CHECKS if c.code == code).run(site)


def timed(paint: int | None, **values: Any) -> Timing:
    return Timing.model_validate(
        {"largest_paint_ms": paint, "layout_shift": 0, "received_bytes": 10, "request_count": 1,
         "finished": True, "runs": 1} | values
    )  # fmt: skip


def test_judgements_at_their_limits() -> None:
    assert isinstance(outcome("speed", timed(4001)), Found)
    assert isinstance(outcome("speed", timed(4000)), Passed)
    assert isinstance(outcome("speed", timed(None)), NotTested)
    assert isinstance(outcome("speed"), NotTested)
    once, twice = outcome("speed", timed(9000)), outcome("speed", timed(9000, runs=2))
    assert isinstance(once, Found) and isinstance(twice, Found)
    assert once.confidence < twice.confidence
    assert isinstance(outcome("weight", timed(1, received_bytes=9_000_000)), Found)
    assert isinstance(outcome("weight", timed(1, finished=False)), NotTested)
    assert isinstance(outcome("mobile_width", content_width=410), Passed)
    assert isinstance(outcome("mobile_width", content_width=411), Found)
    assert isinstance(outcome("small_text", small_text_length=401), Found)
    assert isinstance(outcome("small_text", text_length=299), NotTested)
    assert isinstance(outcome("copyright_year", text="© 2019-2025 Shop"), Passed)
    assert isinstance(outcome("copyright_year", text="© 2024"), Found)
    assert isinstance(outcome("copyright_year", text="Since 1999"), NotTested)
    assert isinstance(outcome("copyright_year", text="Map data ©2026 Google"), NotTested)
    assert isinstance(outcome("copyright_year", text="Map data ©2026 Google\n© 2019 Shop"), Found)


def test_a_missing_link_is_only_reported_when_all_links_were_read() -> None:
    for code in ("services_page", "reviews", "social", "online_enquiry"):
        assert isinstance(outcome(code), Found), code
        assert isinstance(outcome(code, links_cut=True), NotTested), code


def test_hints_in_the_code_forbid_a_claim_of_absence() -> None:
    for code, sign in {"reviews": "reviews", "social": "social", "online_enquiry": "form",
                       "contact": "form", "business_details": "business"}.items():  # fmt: skip
        assert isinstance(outcome(code), Found), code
        assert isinstance(outcome(code, signs=[sign]), NotTested), code
        assert isinstance(outcome(code, text_length=50), NotTested), code


def test_any_kind_of_business_counts_as_business_details() -> None:
    for kind in ("AutoRepair", "HairSalon", "Dentist", "Organization", "HVACBusiness"):
        assert isinstance(outcome("business_details", structured_types=[kind]), Passed), kind
    page = ["WebSite", "WebPage", "BreadcrumbList", "ListItem", "SearchAction", "ImageObject"]
    assert isinstance(outcome("business_details", structured_types=page), Found)


def test_a_visible_phone_number_is_a_next_step() -> None:
    assert isinstance(outcome("first_screen_action", contact_link_top=40), Passed)
    assert isinstance(outcome("first_screen_action", contact_link_top=2000), Found)


def test_services_can_be_named_in_a_heading() -> None:
    headings = [{"level": 2, "text": "Our services"}]
    assert isinstance(outcome("services_page", headings=headings), Passed)


def test_log_books_are_no_booking() -> None:
    english = languages.LANGUAGES["en"]
    for text in ("Log book servicing", "Bookkeeping", "scheduled clean outs"):
        assert not languages.says(english.booking, text), text
    for text in ("Book now", "Online booking", "Schedule a visit"):
        assert languages.says(english.booking, text), text


def test_a_shop_needs_no_enquiry_form() -> None:
    cart = Link(url="https://a.example/cart", text="Cart", top=1)
    assert isinstance(outcome("online_enquiry", links=[cart]), NotTested)


def test_account_pages_are_left_alone() -> None:
    for path in ("account/register", "pages/create-account", "wishlist", "cart", "?action=logout"):
        assert pages.AVOID.search(f"/{path}"), path
    for path in ("accounting", "cartridges", "register-your-interest", "services/accounts"):
        assert not pages.AVOID.search(f"/{path}"), path


def test_an_account_button_is_no_next_step() -> None:
    def shown(text: str) -> checks.Outcome:
        link = Link(url="https://a.example/x", text=text, top=100)
        return outcome("first_screen_action", links=[link])

    assert isinstance(shown("Sign In or Sign Up"), Found)
    assert isinstance(shown("Sign up for a class"), Passed)


def test_contact_lenses_are_no_contact_page() -> None:
    german = languages.LANGUAGES["de"]
    lenses = Link(url="https://a.example/kontaktlinsen/", text="Kontaktlinsen", top=1)
    contact = Link(url="https://a.example/kontakt/", text="Kontakt", top=1)
    assert pages.kind_of(lenses, german) is None
    assert pages.kind_of(contact, german) == "contact"


def test_a_hidden_main_heading_is_not_called_missing() -> None:
    assert isinstance(outcome("headings", headings=[]), Found)
    assert isinstance(outcome("headings", headings=[], hidden_main_heading=True), NotTested)


def test_wording_is_only_judged_in_known_languages() -> None:
    button = {"url": "", "text": "Termin buchen", "top": 100}
    assert isinstance(outcome("first_screen_action", language="de", buttons=[button]), Passed)
    assert isinstance(outcome("first_screen_action", language="en", buttons=[button]), Found)
    assert isinstance(outcome("first_screen_action", language="ja", buttons=[button]), NotTested)
    below = button | {"text": "Contact", "top": 900}
    assert isinstance(outcome("first_screen_action", buttons=[below]), Found)
    unnamed = button | {"text": ""}
    assert isinstance(outcome("first_screen_action", buttons=[unnamed]), NotTested)


def test_phone_numbers_are_only_judged_when_they_are_the_leads() -> None:
    assert isinstance(outcome("tap_to_call", text="Call (02) 5550-1234 now"), Found)
    assert isinstance(outcome("tap_to_call", text="Call (02) 5550-9999 now"), NotTested)
    assert isinstance(outcome("tap_to_call", has_phone_link=True), Passed)


def test_only_clear_answers_count_as_broken_links() -> None:
    link = Link(url="https://a.example/x", text="X", top=1)
    page = SeenPage("https://a.example/", "home", facts(links=[link]))
    for status, count in ((404, 1), (410, 1), (403, 0), (500, 0), (None, 0)):
        found = checks.missing_pages([LinkOut(url=link.url, status=status)], [page])
        assert len(found) == count, status


def test_pictures_in_a_bucket_and_in_a_folder(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"):
        monkeypatch.setenv(name, "testing")
    with mock_aws():
        boto3.client("s3", region_name="us-east-1").create_bucket(Bucket="pictures")
        stores: list[blobs.BlobStore] = [
            blobs.S3Store("pictures", "", "us-east-1"),
            blobs.FolderStore(tmp_path),
        ]
        for store in stores:
            store.put("a/b.jpg", b"data", "image/jpeg")
            assert store.get("a/b.jpg") == b"data"
            assert store.get("a/missing.jpg") is None
    with pytest.raises(ValueError, match="leaves"):
        blobs.FolderStore(tmp_path).get("../secret")


assert {
    kind for kind, handler in jobs.HANDLERS.items() if isinstance(handler, service.SlowStep)
} == service.SLOW_KINDS, "every slow step needs its own queue"
