"""Researches real websites through the API, a job and a running visitor, and prints the reports.

    ZOVAPEX_VISITOR_URL=http://localhost:8200 python -m tests.live https://example.com ...

Not part of the test suite: it needs the internet, and other people's websites change. It uses the
disposable test database. Fails when a report breaks a promise, never because of what it says.

With LIVE_OUTPUT set to a folder, the details go there instead of into the log: the reports,
pictures, what the browser measured, and each page as sent.
"""

import json
import os
import re
import sys
import time
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock
from urllib.parse import urljoin

VISITOR = os.environ["ZOVAPEX_VISITOR_URL"]
OUTPUT = os.environ.get("LIVE_OUTPUT")
# Invented services, to try the matching. The websites and findings are real.
SERVICES = {
    "Website redesign": ["Website looks outdated", "Website is hard to use on a phone"],
    "Speed optimisation": ["Website loads slowly"],
    "SEO": ["Not found on Google", "Missing page titles and descriptions"],
    "Online booking setup": ["Customers cannot book online"],
    "Bookkeeping": ["Messy accounts"],
}

import httpx2  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select  # noqa: E402

from tests import conftest  # noqa: E402 - sets the test configuration, without a visitor
from tests.support import recreate_database  # noqa: E402
from zovapex.core.config import get_settings  # noqa: E402
from zovapex.core.db import session_scope, set_context  # noqa: E402
from zovapex.main import app  # noqa: E402
from zovapex.models import ResearchPage  # noqa: E402
from zovapex.modules.research.checks import CHECKS  # noqa: E402
from zovapex.worker import jobs, tasks  # noqa: E402


def main(urls: list[str]) -> None:
    get_settings().visitor_url = VISITOR
    recreate_database(conftest.DB_NAME)
    queue = conftest.Queue()
    enqueue = mock.patch.object(jobs.run_job, "apply_async", lambda args, **_: queue.append(args))
    no_mail = mock.patch.object(tasks.send_account_mail, "delay")
    with enqueue, no_mail, TestClient(app) as client:
        client.headers["x-zovapex-client"] = "live"
        body = {"email": "live@example.com", "full_name": "Live", "organization_name": "Live",
                "password": conftest.PASSWORD}  # fmt: skip
        assert client.post("/v1/auth/register", json=body).status_code == 201
        for name, problems in SERVICES.items():
            service = {"name": name, "description": f"{name} (test service)", "problems": problems}
            assert client.post("/v1/services", json=service).status_code == 201
        for number, url in enumerate(urls):
            lead = client.post("/v1/leads", json={"name": url, "website_url": url}).json()["id"]
            started = client.post("/v1/research", json={"lead_ids": [lead]})
            assert started.status_code == 201, started.text
            queue.work()
            job = client.get(f"/v1/jobs/{started.json()['job']['id']}").json()
            assert job["status"] == "succeeded", job["error"]
            summary = client.get(f"/v1/leads/{lead}/research").json()[0]
            report = client.get(f"/v1/research/{summary['id']}").json()
            check(report)
            if OUTPUT:
                print(f"website {number + 1} of {len(urls)}: {report['status']}")
                save(Path(OUTPUT) / re.sub(r"\W+", "_", url), client, report)
            else:
                show(url, report)
                compare(report)


def show(url: str, report: dict) -> None:  # type: ignore[type-arg]
    print(f"\n=== {url}: {report['status']} {report['problem_message'] or ''}")
    for page in report["pages"]:
        print(f"  opened {page['kind']:9} {page['url']} {page['problem_message'] or ''}")
    for finding in report["findings"]:
        print(f"  {finding['outcome']:10} {finding['code']:20} {finding['title']}", end="")
        print(f" ({finding['confidence']})" if finding["confidence"] else "")
        for evidence in finding["evidence"][:3]:
            print(f"      {evidence['observed'][:200]} <{evidence['url'][:120]}>")
        if finding["outcome"] == "not_tested":
            print(f"      {finding['explanation']}")
    for suggestion in report["suggestions"]:
        print(f"  suggests {suggestion['service_name']}: {suggestion['reasons'][0]['text']}")


def check(report: dict) -> None:  # type: ignore[type-arg]
    for finding in report["findings"]:
        if finding["outcome"] == "not_tested":
            assert not finding["evidence"]
        else:
            assert finding["evidence"] and all(e["url"] for e in finding["evidence"])
    if report["status"] == "complete":
        assert len(report["findings"]) == len(CHECKS)
        assert report["pages"][0]["has_phone_image"] and report["pages"][0]["has_desktop_image"]


def save(folder: Path, client: TestClient, report: dict) -> None:  # type: ignore[type-arg]
    folder.mkdir(parents=True)
    (folder / "report.json").write_text(json.dumps(report, indent=1))
    with session_scope() as db:
        set_context(db, organization_id=conftest.organization_id(client))
        pages = db.scalars(
            select(ResearchPage)
            .where(ResearchPage.report_id == report["id"])
            .order_by(ResearchPage.position)
        )
        records = [{"url": p.url, "kind": p.kind, "record": p.record} for p in pages]
    (folder / "measured.json").write_text(json.dumps(records, indent=1))
    agent = {"User-Agent": "ZovapexBot/1.0 (test run)"}
    with httpx2.Client(headers=agent, timeout=20, follow_redirects=True) as http:
        for n, page in enumerate(report["pages"]):
            for screen in ("phone", "desktop"):
                if page[f"has_{screen}_image"]:
                    image = client.get(f"/v1/research/pages/{page['id']}/{screen}.jpg")
                    (folder / f"{n}_{screen}.jpg").write_bytes(image.content)
            if page["problem_message"]:
                continue
            time.sleep(2)
            try:
                (folder / f"{n}.html").write_bytes(http.get(page["url"]).content)
            except httpx2.HTTPError as error:
                (folder / f"{n}.error").write_text(type(error).__name__)


class Source(HTMLParser):
    """The page as sent, before any script ran."""

    def __init__(self, page: httpx2.Response) -> None:
        super().__init__()
        self.title, self.inside = "", ""
        self.headings: list[str] = []
        self.meta: dict[str, str] = {}
        self.feed(page.text)

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "meta" and values.get("name"):
            self.meta[str(values["name"]).lower()] = values.get("content") or ""
        if tag in ("title", "h1"):
            self.inside = tag
            if tag == "h1":
                self.headings.append("")

    def handle_endtag(self, tag: str) -> None:
        if tag == self.inside:
            self.inside = ""

    def handle_data(self, data: str) -> None:
        if self.inside == "h1":
            self.headings[-1] += data.strip()
        elif self.inside == "title" and len(self.title) < 500:
            self.title += data


SOCIAL = r"(?:facebook|instagram|linkedin|youtube|tiktok|pinterest|twitter|x)\.com/[\w.@/-]+"
SIGNS = {
    "phone links": r"href=.?tel:",
    "email links": r"href=.?mailto:|/cdn-cgi/l/email-protection",
    "form tags": r"<form",
    "frames": r"<iframe[^>]*src=.?https?://([\w.-]+)",
    "social": SOCIAL,
    "structured": r'"@type"\s*:\s*"(\w+)"',
    "words": r"[^<>]{0,25}\b(?:testimonial|review|book (?:now|online|an)|quote)\w*[^<>]{0,25}",
    "years": r"(?:©|&copy;|copyright)[^<]{0,60}(?:<[^>]+>[^<]{0,20}){0,3}",
}


def compare(report: dict) -> None:  # type: ignore[type-arg]
    """Ask the website again without our browser, so the report is not only judged by itself.

    The page as sent can differ from the finished one, so differences are shown, not judged.
    """
    if report["status"] != "complete":
        return
    broken = next(f for f in report["findings"] if f["code"] == "broken_links")
    agent = {"User-Agent": "ZovapexBot/1.0 (test run)"}
    with httpx2.Client(headers=agent, timeout=20, follow_redirects=True) as http:

        def ask(url: str) -> httpx2.Response | None:
            time.sleep(2)
            try:
                return http.get(url)
            except httpx2.HTTPError as error:
                print(f"  second look: {type(error).__name__} for {url[:120]}")
                return None

        if broken["outcome"] == "problem":
            for evidence in broken["evidence"]:
                for url in re.findall(r"goes to (\S+),", evidence["observed"])[:3]:
                    if again := ask(url):
                        print(f"  second look: {again.status_code} for {url[:120]}")
        if again := ask(urljoin(report["final_url"], "/sitemap.xml")):
            print(f"  second look: {again.status_code} for sitemap.xml, {again.text[:60]!r}")
        for page in report["pages"]:
            if page["problem_message"] or not (sent := ask(page["url"])):
                continue
            source = Source(sent)
            print(f"  second look: {sent.status_code} {page['url'][:120]}")
            print(f"      title {' '.join(source.title.split())!r}, h1 {source.headings}")
            for name in ("viewport", "description", "robots"):
                print(f"      {name}: {source.meta.get(name)}"[:200])
            for name, pattern in SIGNS.items():
                matches = re.findall(pattern, sent.text, re.IGNORECASE)
                shown = [" ".join(m.split())[:80] for m in dict.fromkeys(matches)][:6]
                print(f"      {name}: {len(matches)} {shown}")


if __name__ == "__main__":
    main(sys.argv[1:])
