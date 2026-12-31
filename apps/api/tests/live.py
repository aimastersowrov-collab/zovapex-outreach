"""Researches real websites through the API, a job and a running visitor, and prints the reports.

    ZOVAPEX_VISITOR_URL=http://localhost:8200 python -m tests.live https://example.com ...

Not part of the test suite: it needs the internet, and other people's websites change. It uses the
disposable test database. Fails when a report breaks a promise, never because of what it says.
"""

import os
import re
import sys
from html.parser import HTMLParser
from unittest import mock

VISITOR = os.environ["ZOVAPEX_VISITOR_URL"]

import httpx2  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from tests import conftest  # noqa: E402 - sets the test configuration, without a visitor
from tests.support import recreate_database  # noqa: E402
from zovapex.core.config import get_settings  # noqa: E402
from zovapex.main import app  # noqa: E402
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
        for url in urls:
            lead = client.post("/v1/leads", json={"name": url, "website_url": url}).json()["id"]
            started = client.post("/v1/research", json={"lead_ids": [lead]})
            assert started.status_code == 201, started.text
            queue.work()
            job = client.get(f"/v1/jobs/{started.json()['job']['id']}").json()
            assert job["status"] == "succeeded", job["error"]
            summary = client.get(f"/v1/leads/{lead}/research").json()[0]
            report = client.get(f"/v1/research/{summary['id']}").json()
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
            assert not finding["evidence"]
            print(f"      {finding['explanation']}")
        else:
            assert finding["evidence"] and all(e["url"] for e in finding["evidence"])
    if report["status"] == "complete":
        assert len(report["findings"]) == len(CHECKS)
        assert report["pages"][0]["has_phone_image"] and report["pages"][0]["has_desktop_image"]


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


def compare(report: dict) -> None:  # type: ignore[type-arg]
    """Ask the website again without our browser, so the report is not only judged by itself.

    The page as sent can differ from the finished one, so differences are shown, not judged.
    """
    if report["status"] != "complete":
        return
    found = {f["code"]: f for f in report["findings"] if f["outcome"] == "problem"}
    agent = {"User-Agent": "ZovapexBot/1.0 (test run)"}
    with httpx2.Client(headers=agent, timeout=20, follow_redirects=True) as http:

        def ask(url: str) -> httpx2.Response | None:
            try:
                return http.get(url)
            except httpx2.HTTPError as error:
                print(f"  second look: {type(error).__name__} for {url[:120]}")
                return None

        for evidence in found.get("broken_links", {"evidence": []})["evidence"]:
            for url in re.findall(r"goes to (\S+),", evidence["observed"])[:3]:
                if again := ask(url):
                    print(f"  second look: {again.status_code} for {url[:120]}")
        for evidence in found.get("headings", {"evidence": []})["evidence"]:
            if page := ask(evidence["url"]):
                headings = Source(page).headings
                print(f"  second look: main headings {headings} on {evidence['url'][:120]}")
        home = ask(report["final_url"])
    if home is None or home.status_code != 200:
        print(f"  second look: not possible ({home.status_code if home else 'no answer'})")
        return
    source = Source(home)
    title = " ".join(source.title.split())
    print("  second look: title", "matches" if title == report["site"]["title"] else title)
    for name in ("viewport", "description", "robots"):
        print(f"  second look: {name} {source.meta.get(name)}"[:200])


if __name__ == "__main__":
    main(sys.argv[1:])
