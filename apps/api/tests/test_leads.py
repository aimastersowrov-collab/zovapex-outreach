import pytest
from fastapi.testclient import TestClient

from tests.conftest import Join, Queue, SignUp, error_code
from zovapex.modules.leads.importer import CsvError, parse, suggest_mapping
from zovapex.modules.leads.normalize import clean_text, name_key, normalize_website


def add(client: TestClient, **values: object) -> dict[str, object]:
    response = client.post("/v1/leads", json=values)
    assert response.status_code == 201, response.text
    return response.json()  # type: ignore[no-any-return]


def names(client: TestClient, **params: str) -> list[str]:
    return [lead["name"] for lead in client.get("/v1/leads", params=params).json()["items"]]


@pytest.mark.parametrize(
    ("raw", "url", "domain"),
    [
        ("WWW.Example.com", "https://www.example.com/", "example.com"),
        ("http://example.com/a?b=1#c", "http://example.com/a?b=1", "example.com"),
        ("https://shop.example.com", "https://shop.example.com/", "shop.example.com"),
        ("bücher.example", "https://xn--bcher-kva.example/", "xn--bcher-kva.example"),
        ("https://www.facebook.com/cafe", "https://www.facebook.com/cafe", None),
        ("https://notfacebook.com", "https://notfacebook.com/", "notfacebook.com"),
    ],
)
def test_websites_are_normalized(raw: str, url: str, domain: str | None) -> None:
    assert normalize_website(raw) == (url, domain)


@pytest.mark.parametrize(
    "raw",
    [
        "", "n/a", "localhost", "javascript:alert(1)", "ftp://example.com", "http://127.0.0.1",
        "http://user:pw@example.com", "https://example.com:8443", "http://[::1]/", "a b.com",
        "https://example.com:99999", "me@example.com",
    ],
)  # fmt: skip
def test_unusable_websites_are_refused(raw: str) -> None:
    with pytest.raises(ValueError):
        normalize_website(raw)


def test_names_compare_without_noise() -> None:
    assert name_key("Café Luna Pty. Ltd.") == name_key("CAFE  LUNA") == "cafe luna"
    assert name_key("Smith & Sons") == name_key("Smith and Sons")
    assert name_key("Co") == "co"
    assert name_key("東京歯科") != name_key("大阪歯科")
    assert name_key("!!!") == "!!!"
    assert clean_text(" a\x00b\n c ", 10) == "a b c"


def test_lead_life_cycle(sign_up: SignUp) -> None:
    ana = sign_up("ana")
    lead = add(ana, name="Luna Cafe", website_url="lunacafe.example", locality="Austin")
    path = f"/v1/leads/{lead['id']}"
    assert lead["domain"] == "lunacafe.example"
    assert lead["status"] == "new"

    changed = ana.patch(path, json={"status": "qualified", "notes": "Call first"}).json()
    assert (changed["status"], changed["locality"]) == ("qualified", "Austin")
    [source] = changed["sources"]
    assert source["provider"] == "manual"
    assert source["confidence"] is None
    assert source["record"]["website_url"] == "https://lunacafe.example/"

    assert ana.patch(path, json={"name": None}).status_code == 422
    assert ana.patch(path, json={"website_url": "nonsense"}).status_code == 422
    assert ana.patch(path, json={"website_url": None}).json()["domain"] is None
    assert ana.delete(path).status_code == 204
    assert ana.get(path).status_code == 404
    assert names(ana) == []
    actions = [e["action"] for e in ana.get("/v1/audit-logs").json()["items"][:4]]
    assert actions == ["lead.deleted", "lead.updated", "lead.updated", "lead.created"]


def test_duplicates_are_refused_by_website_or_by_name_and_place(sign_up: SignUp) -> None:
    ana = sign_up("ana")
    add(ana, name="Luna Cafe", website_url="https://www.luna.example/menu", locality="Austin")
    for duplicate in (
        {"name": "Something else", "website_url": "http://luna.example"},
        {"name": "Luna Café LLC", "locality": "AUSTIN"},
    ):
        response = ana.post("/v1/leads", json=duplicate)
        assert (response.status_code, error_code(response)) == (409, "duplicate_lead")
    # Same name elsewhere, or with a website of its own, is another business.
    add(ana, name="Luna Cafe", locality="Boston")
    other = add(ana, name="Luna Cafe", locality="Austin", website_url="luna-two.example")
    taken = ana.patch(f"/v1/leads/{other['id']}", json={"website_url": "luna.example"})
    assert taken.json()["error"]["fields"] == {"website_url": "Luna Cafe already has this website."}
    assert len(names(ana)) == 3


def test_pages_on_shared_platforms_do_not_merge_businesses(sign_up: SignUp) -> None:
    ana = sign_up("ana")
    add(ana, name="One", website_url="facebook.com/one")
    add(ana, name="Two", website_url="facebook.com/two")


def test_search_filter_and_paging(sign_up: SignUp) -> None:
    ana = sign_up("ana")
    ids = [add(ana, name=f"Shop {i}", locality="100% Town" if i else "Elsewhere")["id"]
           for i in range(5)]  # fmt: skip
    assert names(ana, q="100%") == ["Shop 4", "Shop 3", "Shop 2", "Shop 1"]
    assert names(ana, q="_") == []
    assert ana.post(
        "/v1/leads/status", json={"lead_ids": ids[:2], "status": "not_a_fit"}
    ).status_code == 204  # fmt: skip
    assert names(ana, status="not_a_fit") == ["Shop 1", "Shop 0"]
    first = ana.get("/v1/leads", params={"limit": 3}).json()
    rest = ana.get("/v1/leads", params={"limit": 3, "cursor": first["next_cursor"]}).json()
    assert [x["name"] for x in first["items"] + rest["items"]] == [
        f"Shop {i}" for i in (4, 3, 2, 1, 0)
    ]
    assert rest["next_cursor"] is None
    counts = ana.get("/v1/overview").json()
    assert counts["leads"] == {"new": 3, "qualified": 0, "not_a_fit": 2}
    assert counts["setup"]["lead_added"] is True


def test_other_tenants_leads_are_unreachable(sign_up: SignUp) -> None:
    ana, bob = sign_up("ana", "Ana"), sign_up("bob", "Bob")
    lead = add(bob, name="Secret", website_url="secret.example")
    path = f"/v1/leads/{lead['id']}"
    assert ana.get(path).status_code == 404
    assert ana.patch(path, json={"notes": "x"}).status_code == 404
    assert ana.delete(path).status_code == 404
    ana.post("/v1/leads/status", json={"lead_ids": [lead["id"]], "status": "not_a_fit"})
    assert bob.get(path).json()["status"] == "new"
    assert ana.get("/v1/leads", params={"cursor": lead["id"]}).json()["items"] == []
    # Having the same business is not a conflict, and is not revealed.
    add(ana, name="Secret", website_url="secret.example")


def test_viewers_only_read(sign_up: SignUp, join: Join) -> None:
    ana = sign_up("ana")
    lead = add(ana, name="Luna")
    viewer, member = join(ana, "vic", "viewer"), join(ana, "mel", "member")
    assert names(viewer) == ["Luna"]
    file = {"filename": "a.csv", "content": "name\nA", "mapping": {"name": 0}}
    for method, path, body in (
        ("POST", "/v1/leads", {"name": "X"}),
        ("PATCH", f"/v1/leads/{lead['id']}", {"notes": "x"}),
        ("DELETE", f"/v1/leads/{lead['id']}", None),
        ("POST", "/v1/leads/status", {"lead_ids": [lead["id"]], "status": "new"}),
        ("POST", "/v1/leads/imports", file),
    ):
        assert viewer.request(method, path, json=body).status_code == 403, path
    assert member.post("/v1/leads", json={"name": "X"}).status_code == 201


def test_services(sign_up: SignUp, join: Join) -> None:
    ana = sign_up("ana")
    body = {
        "name": "Web design",
        "description": "Fast websites for small firms",
        "problems": ["Site is slow on phones"],
        "page_url": "https://example.com/web",
    }
    service = ana.post("/v1/services", json=body).json()
    path = f"/v1/services/{service['id']}"
    assert ana.get("/v1/overview").json()["setup"]["service_added"] is True
    clash = ana.post("/v1/services", json=body | {"name": "WEB DESIGN"})
    assert (clash.status_code, error_code(clash)) == (409, "duplicate_name")
    assert ana.post("/v1/services", json=body | {"problems": []}).status_code == 422
    assert ana.post("/v1/services", json=body | {"page_url": "javascript:x"}).status_code == 422
    assert ana.put(path, json=body | {"ideal_customer": "Clinics"}).json()["ideal_customer"]
    assert ana.post(f"{path}/archive", json={"archived": True}).json()["archived_at"]
    assert ana.get("/v1/overview").json()["setup"]["service_added"] is False

    member, manager = join(ana, "mel", "member"), join(ana, "max", "manager")
    assert len(member.get("/v1/services").json()) == 1
    assert member.put(path, json=body).status_code == 403
    assert manager.post(f"{path}/archive", json={"archived": False}).json()["archived_at"] is None
    assert sign_up("bob").put(path, json=body).status_code == 404


CSV = """\ufeffCompany Name;Website;City;Country;Email;Notes
Luna Cafe;luna.example;Austin;USA;a@luna.example;x
"Smith; Sons";;Boston;US;;
;nobody.example;;;;

Luna again;https://www.luna.example/;;Atlantis;;
Bad Site;not a site;Austin;US;;
"""


def test_csv_import(sign_up: SignUp, queue: Queue) -> None:
    ana = sign_up("ana")
    file = {"filename": "leads.csv", "content": CSV}
    preview = ana.post("/v1/leads/imports/preview", json=file).json()
    assert preview["row_count"] == 5
    assert preview["mapping"] == {"name": 0, "website_url": 1, "locality": 2, "country_code": 3}
    assert names(ana) == []

    job = ana.post("/v1/leads/imports", json=file | {"mapping": preview["mapping"]}).json()
    assert (job["status"], job["total"]) == ("queued", 5)
    queue.work()
    job = ana.get(f"/v1/jobs/{job['id']}").json()
    assert (job["status"], job["done"]) == ("succeeded", 5)
    result = job["result"]
    assert (result["created"], result["duplicate"], result["skipped"]) == (3, 1, 1)
    # Row numbers match what a spreadsheet shows, including the blank line.
    assert [p["row"] for p in result["problems"]] == [4, 6, 7]
    assert result["problem_count"] == 3

    leads = {x["name"]: x for x in ana.get("/v1/leads").json()["items"]}
    assert set(leads) == {"Luna Cafe", "Smith; Sons", "Bad Site"}
    assert leads["Luna Cafe"]["country_code"] == "US"
    detail = ana.get(f"/v1/leads/{leads['Luna Cafe']['id']}")
    assert [s["reference"] for s in detail.json()["sources"]] == [
        "leads.csv, row 2",
        "leads.csv, row 6",
    ]
    assert "a@luna.example" not in detail.text


def test_import_fills_blanks_but_never_overwrites_or_revives(sign_up: SignUp, queue: Queue) -> None:
    ana = sign_up("ana")
    kept = add(ana, name="Luna", website_url="luna.example", phone="1")
    gone = add(ana, name="Gone", website_url="gone.example")
    ana.delete(f"/v1/leads/{gone['id']}")
    content = "name,website,phone,city\nLUNA!,luna.example,2,Austin\nGone,gone.example,,\n"
    mapping = {"name": 0, "website_url": 1, "phone": 2, "locality": 3}
    body = {"filename": "a.csv", "content": content, "mapping": mapping, "default_country": "US"}
    job = ana.post("/v1/leads/imports", json=body).json()
    queue.work()
    result = ana.get(f"/v1/jobs/{job['id']}").json()["result"]
    assert (result["created"], result["duplicate"], result["removed_before"]) == (0, 1, 1)
    lead = ana.get(f"/v1/leads/{kept['id']}").json()
    assert (lead["name"], lead["phone"], lead["locality"], lead["country_code"]) == (
        "Luna", "1", "Austin", "US",
    )  # fmt: skip
    # A person can still add it back on purpose.
    add(ana, name="Gone", website_url="gone.example")


def test_unreadable_files_are_explained(sign_up: SignUp) -> None:
    for content in ("", "\n\n", "name\n", "name\n" + "x\n" * 10_001):
        with pytest.raises(CsvError):
            parse(content)
    ana = sign_up("ana")
    path = "/v1/leads/imports"
    base = {"filename": "a.csv", "content": "name\nA", "mapping": {"name": 0}}
    assert error_code(ana.post(path, json=base | {"content": "name\n"})) == "unreadable_file"
    for bad in (
        {"mapping": {}},
        {"mapping": {"name": 5}},
        {"mapping": {"name": 0, "status": 0}},
        {"content": "PK\x00\x01"},
        {"content": "x" * 4_000_001},
    ):
        assert ana.post(path, json=base | bad).status_code == 422, bad
    too_large = ana.post(path, json=base | {"content": "x" * 9_000_000})
    assert too_large.status_code == 413
    assert suggest_mapping(["Web-Site", "business_name", "URL"]) == {"name": 1, "website_url": 2}
