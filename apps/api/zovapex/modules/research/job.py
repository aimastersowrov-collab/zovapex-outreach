"""The research job: one website after the other, one visit per step.

Position in ``job.payload``: ``leads`` still to do, and for the website in progress ``current`` with
its queue of pages and links.
"""

import base64
import binascii
import copy
import time
from datetime import UTC, date, datetime
from typing import Any
from uuid import UUID, uuid4

import structlog
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.orm import Session, undefer

from zovapex.core.blobs import get_store
from zovapex.core.ratelimit import get_redis
from zovapex.models import AutomationJob, Lead, ResearchFinding, ResearchPage, ResearchReport
from zovapex.modules.jobs.service import MAX_ATTEMPTS, JobError, Snapshot
from zovapex.modules.research import checks, pages
from zovapex.modules.research.checks import Evidence, Found, NotTested, SeenPage
from zovapex.modules.research.provider import VisitorUnavailable, get_visitor
from zovapex.visitor.contract import LinkOut, PageOut, Problem, SiteOut

log = structlog.get_logger()

# Pause between two requests to one website, also across workspaces.
MIN_DELAY = 2.0
LINKS_PER_STEP = 5
CRASHED = Problem(code="crashed", message="The website could not be opened by our browser.")


def _wait_for_turn(domain: str, delay: float) -> None:
    """Never visit a website more often than it allows, whoever asked for the visit."""
    deadline = time.monotonic() + delay
    while time.monotonic() < deadline:
        try:
            if get_redis().set(f"visit:{domain}", 1, nx=True, px=int(delay * 1000)):
                return
        except RedisError:
            time.sleep(delay)
            return
        time.sleep(0.2)


def fetch(before: Snapshot) -> Any:
    """Make the next visit. Returns the visitor's answer, or None when nothing is left."""
    visitor = get_visitor()
    if visitor is None:
        raise VisitorUnavailable("ZOVAPEX_VISITOR_URL is not set")
    payload = before.payload
    current, leads = payload.get("current"), payload.get("leads")
    url = current["url"] if current else leads[0]["url"] if leads else None
    if url is None:
        return None
    _wait_for_turn(pages.host(url), max(MIN_DELAY, current["delay"] if current else 0))
    try:
        if not current:
            return visitor.open_site(url)
        if current["pages"]:
            target = current["pages"][0]
            return visitor.open_page(target["url"], first=target["kind"] == "home")
        return visitor.check_links(
            current["links"][:LINKS_PER_STEP], delay=max(1.0, current["delay"])
        )
    except VisitorUnavailable:
        # One website that keeps breaking the visitor must not stop the others in this job.
        if before.failures < MAX_ATTEMPTS - 1 or not visitor.healthy():
            raise
        log.warning("website_breaks_visitor", exc_info=True)
        if not current:
            return SiteOut(url=url, problem=CRASHED)
        if current["pages"]:
            target_url = current["pages"][0]["url"]
            return PageOut(url=target_url, final_url=target_url, problem=CRASHED)
        return [LinkOut(url=u, status=None) for u in current["links"][:LINKS_PER_STEP]]


def store(db: Session, job: AutomationJob, answer: Any) -> bool:
    if not job.payload:
        raise JobError("This job can no longer continue. Start it again.")
    payload = copy.deepcopy(job.payload)
    result = {"complete": 0, "unreadable": 0, "skipped": 0} | (job.result or {})
    current = payload.get("current")
    if current:
        report = db.scalars(
            select(ResearchReport).where(
                ResearchReport.organization_id == job.organization_id,
                ResearchReport.id == UUID(current["report_id"]),
            )
        ).one()
        if isinstance(answer, PageOut):
            _store_page(db, report, current, answer)
        else:
            current["links"] = current["links"][len(answer) :]
            current["answers"] += [a.model_dump() for a in answer]
        if report.status == "collecting" and not current["pages"] and not current["links"]:
            _conclude(db, report, current)
        if report.status != "collecting":
            result[report.status] += 1
            job.done += 1
            payload["current"] = None
    elif payload["leads"]:
        target = payload["leads"].pop(0)
        started = _start_report(db, job, target, answer)
        if started is None:
            result["skipped"] += 1
        elif started.status == "unreadable":
            result["unreadable"] += 1
        else:
            payload["current"] = _plan(started, answer)
        if payload.get("current") is None:
            job.done += 1
    job.payload = payload
    job.result = result
    job.cursor = str(int(job.cursor or 0) + 1)
    return not payload.get("current") and not payload["leads"]


def _start_report(
    db: Session, job: AutomationJob, target: dict[str, str], answer: SiteOut
) -> ResearchReport | None:
    lead = db.scalar(
        select(Lead).where(
            Lead.organization_id == job.organization_id,
            Lead.id == UUID(target["id"]),
            Lead.deleted_at.is_(None),
        )
    )
    if lead is None:
        return None
    report = ResearchReport(
        id=uuid4(),
        organization_id=job.organization_id,
        lead_id=lead.id,
        job_id=job.id,
        requested_url=target["url"],
        site=answer.model_dump(exclude={"problem"}) | {"phone": lead.phone},
        status="collecting",
    )
    db.add(report)
    if answer.problem:
        _give_up(report, answer.problem)
    db.flush()
    return report


def _give_up(report: ResearchReport, problem: Problem) -> None:
    report.status = "unreadable"
    report.problem_code = problem.code
    report.problem_message = problem.message
    report.finished_at = datetime.now(UTC)


def _plan(report: ResearchReport, answer: SiteOut) -> dict[str, Any]:
    return {
        "report_id": str(report.id),
        "url": answer.url,
        "delay": answer.crawl_delay,
        "pages": [{"url": answer.url, "kind": "home"}],
        "visited": [],
        "links": [],
        "answers": [],
    }


def _store_page(
    db: Session, report: ResearchReport, current: dict[str, Any], answer: PageOut
) -> None:
    target = current["pages"].pop(0)
    repeated = pages.key(answer.final_url) in {pages.key(url) for url in current["visited"]}
    current["visited"] += [target["url"], answer.final_url]
    if answer.status:
        current["answers"].append({"url": target["url"], "status": answer.status})
    if repeated and target["kind"] != "home":
        # Two links to one page. Counting it twice would report every problem twice.
        if not current["pages"]:
            current["links"] = _links_to_check(db, report, current)
        return
    page = ResearchPage(
        id=uuid4(),
        organization_id=report.organization_id,
        report_id=report.id,
        position=len(current["visited"]) // 2,
        kind=target["kind"],
        url=answer.final_url,
        problem_code=answer.problem.code if answer.problem else None,
        problem_message=answer.problem.message if answer.problem else None,
        record=answer.model_dump(exclude={"phone_image", "desktop_image"}),
    )
    page.phone_image_key = _save_picture(page, "phone", answer.phone_image)
    page.desktop_image_key = _save_picture(page, "desktop", answer.desktop_image)
    db.add(page)
    db.flush()
    if target["kind"] == "home":
        if answer.problem or answer.facts is None:
            _give_up(report, answer.problem or CRASHED)
            if answer.problem and answer.problem.code == "certificate":
                _report_certificate(db, report, answer)
            return
        chosen = pages.choose(answer.facts, answer.final_url)
        current["pages"] = [{"url": url, "kind": kind} for url, kind in chosen]
    if not current["pages"]:
        current["links"] = _links_to_check(db, report, current)


def _save_picture(page: ResearchPage, screen: str, encoded: str | None) -> str | None:
    if not encoded:
        return None
    try:
        data = base64.b64decode(encoded, validate=True)
    except binascii.Error:
        return None
    if not data.startswith(b"\xff\xd8\xff"):
        return None
    key = f"research/{page.organization_id}/{page.report_id}/{page.id}-{screen}.jpg"
    try:
        get_store().put(key, data, "image/jpeg")
    except Exception:
        # The report is worth more than the picture.
        log.error("picture_not_saved", exc_info=True)
        return None
    return key


def _seen(db: Session, report: ResearchReport) -> list[SeenPage]:
    rows = db.scalars(
        select(ResearchPage)
        .where(
            ResearchPage.organization_id == report.organization_id,
            ResearchPage.report_id == report.id,
        )
        .options(undefer(ResearchPage.record))
        .order_by(ResearchPage.position)
    )
    answers = [(row, PageOut.model_validate(row.record)) for row in rows]
    return [
        SeenPage(row.url, row.kind, answer.facts, answer.timing)
        for row, answer in answers
        if answer.facts
    ]


def _links_to_check(db: Session, report: ResearchReport, current: dict[str, Any]) -> list[str]:
    seen = [(page.url, page.facts) for page in _seen(db, report)]
    return pages.unvisited(seen, current["visited"])


def _conclude(db: Session, report: ResearchReport, current: dict[str, Any]) -> None:
    seen = _seen(db, report)
    answers = [LinkOut.model_validate(a) for a in current["answers"]]
    found = {pages.key(x.url) for p in seen for x in pages.internal(p.facts, p.url)}
    site = checks.Site(
        pages=seen,
        today=date.today(),
        https_error=report.site.get("https_error"),
        sitemap_url=report.site.get("sitemap_url"),
        robots_url=report.site.get("robots_url"),
        missing=checks.missing_pages(answers, seen),
        links_tested=len({pages.key(a.url) for a in answers if a.status} & found),
        links_found=len(found),
        phone=report.site.get("phone"),
    )
    home = seen[0].facts
    if len(home.text) < 80 and not home.headings:
        message = "The page showed almost no text, so there was nothing reliable to check."
        _give_up(report, Problem(code="not_a_page", message=message))
        return
    for result in checks.run_checks(site):
        db.add(_finding(report, result))
    report.site = report.site | {
        "title": home.title,
        "description": home.description,
        "language": home.language,
        "heading": next((h.text for h in home.headings if h.level == 1), None),
        "social": {name: url for name, (url, _) in checks.social_links(seen).items()},
    }
    report.status = "complete"
    report.finished_at = datetime.now(UTC)


def _finding(report: ResearchReport, result: checks.Result) -> ResearchFinding:
    check, outcome = result.check, result.outcome
    row = ResearchFinding(
        organization_id=report.organization_id,
        report_id=report.id,
        code=check.code,
        category=check.category,
        importance=check.importance,
        evidence=[],
    )
    if isinstance(outcome, NotTested):
        row.outcome, row.title, row.explanation = "not_tested", check.label, outcome.reason
        return row
    row.outcome = "problem" if isinstance(outcome, Found) else "passed"
    row.title = outcome.title[:200]
    row.explanation = check.why if isinstance(outcome, Found) else check.label
    row.confidence = outcome.confidence
    row.confidence_reason = outcome.reason[:300]
    row.evidence = [{"url": e.url, "observed": e.observed[:2500]} for e in outcome.evidence]
    return row


def _report_certificate(db: Session, report: ResearchReport, answer: PageOut) -> None:
    """The one thing that can be said about a website that browsers warn about."""
    https = next(c for c in checks.CHECKS if c.code == "https")
    outcome = Found(
        "Browsers warn visitors that this website is not safe",
        [Evidence(answer.url, "Chrome shows a certificate warning instead of the page.")],
        90,
        "Seen in one visit with the browser engine Chrome uses.",
    )
    db.add(_finding(report, checks.Result(https, outcome)))
