from datetime import UTC, datetime, timedelta
from pathlib import Path

import psycopg
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from tests.conftest import Queue, SignUp, error_code, organization_id
from tests.support import PLACES, load_places, place
from zovapex.core import vault
from zovapex.core.config import get_settings
from zovapex.core.db import session_scope, set_context
from zovapex.models import AutomationJob, IntegrationCredential, User
from zovapex.modules.discovery import directory
from zovapex.modules.jobs import service
from zovapex.modules.leads import importer
from zovapex.worker import jobs


def start_import(client: TestClient, rows: int) -> str:
    content = "name\n" + "".join(f"Shop {i}\n" for i in range(rows))
    body = {"filename": "a.csv", "content": content, "mapping": {"name": 0}}
    response = client.post("/v1/leads/imports", json=body)
    assert response.status_code == 201, response.text
    return response.json()["id"]  # type: ignore[no-any-return]


def lead_count(client: TestClient) -> int:
    return client.get("/v1/overview").json()["leads"]["new"]  # type: ignore[no-any-return]


@pytest.fixture
def small_steps(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(importer, "STEP_ROWS", 2)


def test_pause_resume_and_cancel_between_steps(
    sign_up: SignUp, queue: Queue, small_steps: None
) -> None:
    ana = sign_up("ana")
    job_id = start_import(ana, 5)
    ids = organization_id(ana), service.UUID(job_id)
    assert service.begin(*ids)
    assert service.advance(*ids, jobs.HANDLERS)
    assert ana.post(f"/v1/jobs/{job_id}/pause").json()["status"] == "paused"
    queue.work()
    assert lead_count(ana) == 2
    assert error_code(ana.post(f"/v1/jobs/{job_id}/pause")) == "job_state_changed"

    assert ana.post(f"/v1/jobs/{job_id}/resume").json()["status"] == "queued"
    queue.work()
    assert lead_count(ana) == 5
    assert error_code(ana.post(f"/v1/jobs/{job_id}/cancel")) == "job_state_changed"

    other = start_import(ana, 9)
    assert ana.post(f"/v1/jobs/{other}/cancel").json()["status"] == "cancelled"
    queue.work()
    assert lead_count(ana) == 5
    with session_scope() as db:
        set_context(db, organization_id=ids[0])
        assert set(db.scalars(select(AutomationJob.payload))) == {None}


def test_repeated_delivery_does_not_repeat_work(
    sign_up: SignUp, queue: Queue, small_steps: None
) -> None:
    ana = sign_up("ana")
    job_id = start_import(ana, 5)
    queue.append(queue[0])
    queue.append(queue[0])
    queue.work()
    job = ana.get(f"/v1/jobs/{job_id}").json()
    assert (job["done"], job["result"]["created"], job["result"]["duplicate"]) == (5, 5, 0)


def test_a_failing_step_rolls_back_retries_and_then_stops(
    sign_up: SignUp, queue: Queue, small_steps: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    ana = sign_up("ana")
    job_id = start_import(ana, 5)
    real, calls = jobs.HANDLERS["lead_import"], []

    def breaks_after_first_step(db: service.Session, job: AutomationJob) -> bool:
        calls.append(job.done)
        finished = real(db, job)
        if len(calls) > 1:
            db.flush()
            raise RuntimeError("secret internal detail")
        return finished

    monkeypatch.setitem(jobs.HANDLERS, "lead_import", breaks_after_first_step)
    queue.work()
    job = ana.get(f"/v1/jobs/{job_id}").json()
    # The first failure happens in a start that had already made progress, so it is not counted.
    assert calls == [0] + [2] * (service.MAX_ATTEMPTS + 1)
    assert (job["status"], job["done"], lead_count(ana)) == ("failed", 2, 2)
    assert "secret" not in job["error"]
    assert ana.get("/v1/audit-logs").json()["items"][0]["action"] == "job.failed"

    monkeypatch.setitem(jobs.HANDLERS, "lead_import", real)
    ana.post(f"/v1/jobs/{job_id}/resume")
    queue.work()
    assert (lead_count(ana), ana.get(f"/v1/jobs/{job_id}").json()["status"]) == (5, "succeeded")


def test_lost_jobs_are_found_again(sign_up: SignUp, queue: Queue) -> None:
    ana = sign_up("ana")
    job_id = start_import(ana, 1)
    queue.clear()
    jobs.resume_stale_jobs()
    assert not queue, "a job that was just queued is not stale"
    with session_scope() as db:
        set_context(db, organization_id=organization_id(ana))
        old = datetime.now(UTC) - timedelta(minutes=10)
        db.execute(update(AutomationJob).values(updated_at=old))
        db.commit()
    jobs.resume_stale_jobs()
    queue.work()
    assert ana.get(f"/v1/jobs/{job_id}").json()["status"] == "succeeded"


def test_a_job_has_one_worker_at_a_time(sign_up: SignUp, queue: Queue, small_steps: None) -> None:
    ana = sign_up("ana")
    ids = organization_id(ana), service.UUID(start_import(ana, 5))
    assert service.begin(*ids)
    assert not service.begin(*ids), "a second worker must not join"
    assert service.advance(*ids, jobs.HANDLERS)

    # The first worker dies. Nothing happens until its job counts as lost, and then only once.
    jobs.resume_stale_jobs()
    assert len(queue) == 1, "only the original message"
    with session_scope() as db:
        set_context(db, organization_id=ids[0])
        old = datetime.now(UTC) - timedelta(minutes=10)
        db.execute(update(AutomationJob).values(updated_at=old))
        db.commit()
    jobs.resume_stale_jobs()
    jobs.resume_stale_jobs()
    assert len(queue) == 2, "a waiting job is not collected again every minute"
    queue.work()
    assert lead_count(ana) == 5


def test_trying_again_counts_towards_the_limit(
    sign_up: SignUp, queue: Queue, monkeypatch: pytest.MonkeyPatch
) -> None:
    ana = sign_up("ana")
    failed = start_import(ana, 1)

    def fails(*_: object) -> bool:
        raise service.JobError("No.")

    with monkeypatch.context() as patch:
        patch.setitem(jobs.HANDLERS, "lead_import", fails)
        queue.work()
    assert ana.get(f"/v1/jobs/{failed}").json()["finished_at"]
    others = [start_import(ana, 1) for _ in range(service.MAX_UNFINISHED)]
    assert error_code(ana.post(f"/v1/jobs/{failed}/resume")) == "too_many_jobs"
    ana.post(f"/v1/jobs/{others[0]}/cancel")
    resumed = ana.post(f"/v1/jobs/{failed}/resume").json()
    assert (resumed["status"], resumed["finished_at"]) == ("queued", None)


def test_queue_outage_does_not_lose_the_job(
    sign_up: SignUp, monkeypatch: pytest.MonkeyPatch
) -> None:
    def down(*_: object, **__: object) -> None:
        raise ConnectionError

    ana = sign_up("ana")
    monkeypatch.setattr(jobs.run_job, "apply_async", down)
    assert ana.get(f"/v1/jobs/{start_import(ana, 1)}").json()["status"] == "queued"


def test_unfinished_jobs_are_limited_and_private(sign_up: SignUp) -> None:
    ana, bob = sign_up("ana"), sign_up("bob")
    ids = [start_import(ana, 1) for _ in range(service.MAX_UNFINISHED)]
    body = {"filename": "a.csv", "content": "name\nA", "mapping": {"name": 0}}
    assert error_code(ana.post("/v1/leads/imports", json=body)) == "too_many_jobs"
    assert bob.get("/v1/jobs").json() == []
    assert bob.get(f"/v1/jobs/{ids[0]}").status_code == 404
    assert bob.post(f"/v1/jobs/{ids[0]}/cancel").status_code == 404


@pytest.fixture
def loaded(tmp_path: Path) -> Path:
    return load_places(PLACES, tmp_path / "places.parquet")


SEARCH = {
    "provider": "foursquare_os",
    "country_code": "AU",
    "keyword": "dentist",
    "locality": "sydney",
}


def test_discovery_without_data_says_so(sign_up: SignUp) -> None:
    ana = sign_up("ana")
    [provider] = ana.get("/v1/discovery/providers").json()
    assert provider["coverage"] == []
    assert error_code(ana.post("/v1/discovery/preview", json=SEARCH)) == "country_not_loaded"


def test_discovery(sign_up: SignUp, queue: Queue, loaded: Path) -> None:
    ana = sign_up("ana")
    [provider] = ana.get("/v1/discovery/providers").json()
    assert provider["coverage"] == [
        {"country_code": "AU", "as_of": "2026-12-01", "business_count": 6}
    ]
    ana.post("/v1/leads", json={"name": "Mine", "website_url": "p1.example"})
    preview = ana.post("/v1/discovery/preview", json=SEARCH).json()
    assert (preview["count"], preview["more"]) == (2, False)
    found = {m["name"]: m for m in preview["sample"]}
    assert set(found) == {"Bright Dental", "Old Dental"}
    assert found["Bright Dental"]["existing_lead_id"]
    assert found["Bright Dental"]["confidence"] == "high"
    assert found["Old Dental"]["confidence"] == "low"
    everything = ana.post("/v1/discovery/preview", json=SEARCH | {"website_required": False})
    assert everything.json()["count"] == 4

    job = ana.post("/v1/discovery/jobs", json=SEARCH | {"max_leads": 50}).json()
    queue.work()
    job = ana.get(f"/v1/jobs/{job['id']}").json()
    assert job["status"] == "succeeded"
    assert job["result"] == {"created": 1, "duplicate": 1, "removed_before": 0}
    lead = ana.get("/v1/leads").json()["items"][0]
    assert (lead["name"], lead["category"]) == ("Old Dental", "Dentist")
    detail = ana.get(f"/v1/leads/{lead['id']}")
    [source] = detail.json()["sources"]
    assert source["source_url"] == "https://foursquare.com/placemakers/review-place/p2"
    assert source["source_date"] == "2019-01-01"
    assert "private.example" not in detail.text


def test_discovery_stops_at_the_requested_number(
    sign_up: SignUp, queue: Queue, tmp_path: Path
) -> None:
    many = [place(f"m{i:04}", f"Dental {i}") for i in range(250)]
    load_places(many, tmp_path / "many.parquet")
    ana = sign_up("ana")
    for expected in (120, 240, 250):
        ana.post("/v1/discovery/jobs", json=SEARCH | {"max_leads": 120})
        queue.work()
        assert lead_count(ana) == expected


def test_countries_are_separate_and_none_is_built_in(
    sign_up: SignUp, loaded: Path, tmp_path: Path
) -> None:
    american = tmp_path / "us.parquet"
    pq.write_table(pa.Table.from_pylist([place("u1", "Sydney Dental", country="US")]), american)
    directory.main(["--country", "US", "--release", "2026-12-01", str(american)])
    ana = sign_up("ana")
    [provider] = ana.get("/v1/discovery/providers").json()
    assert [c["country_code"] for c in provider["coverage"]] == ["AU", "US"]
    names = {}
    for country in ("AU", "US"):
        found = ana.post("/v1/discovery/preview", json=SEARCH | {"country_code": country}).json()
        names[country] = {m["name"] for m in found["sample"]}
    assert names == {"AU": {"Bright Dental", "Old Dental"}, "US": {"Sydney Dental"}}


def test_search_input_is_checked(sign_up: SignUp, loaded: Path) -> None:
    ana = sign_up("ana")
    nowhere = {k: v for k, v in SEARCH.items() if k != "locality"}
    assert ana.post("/v1/discovery/preview", json=nowhere).status_code == 422
    unknown = ana.post("/v1/discovery/preview", json=SEARCH | {"provider": "x"})
    assert unknown.status_code == 404
    wildcard = ana.post("/v1/discovery/preview", json=SEARCH | {"keyword": "%%"})
    assert wildcard.json()["count"] == 0
    too_many = ana.post("/v1/discovery/jobs", json=SEARCH | {"max_leads": 501})
    assert too_many.status_code == 422


def test_loading_replaces_a_country_or_changes_nothing(loaded: Path, tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="no open businesses for FR"):
        directory.main(["--country", "FR", "--release", "2026-12-01", str(loaded)])
    wrong = tmp_path / "wrong.parquet"
    pq.write_table(pa.table({"name": ["x"]}), wrong)
    with pytest.raises(SystemExit, match="missing the columns"):
        directory.main(["--country", "AU", "--release", "2026-12-01", str(wrong)])
    pq.write_table(pa.Table.from_pylist([place("new", "New")]), wrong)
    url = get_settings().migration_database_url.replace("+psycopg", "")
    with psycopg.connect(url) as db:
        assert db.execute("SELECT count(*) FROM places").fetchone() == (6,)
    directory.main(["--country", "AU", "--release", "2026-12-20", str(wrong)])
    with psycopg.connect(url) as db:
        assert db.execute("SELECT id FROM places").fetchall() == [("new",)]


def test_credentials_are_encrypted_and_bound_to_their_owner(
    sign_up: SignUp, monkeypatch: pytest.MonkeyPatch
) -> None:
    ana, bob = organization_id(sign_up("ana")), organization_id(sign_up("bob"))
    secret = "sk-test-0123456789abcdef"

    def save(organization: object, value: str) -> None:
        with session_scope() as db:
            set_context(db, organization_id=organization)  # type: ignore[arg-type]
            actor = db.scalars(select(User)).first()
            vault.store(db, organization_id=organization, provider="p", secret=value, actor=actor)
            db.commit()

    save(ana, "older-value-that-is-replaced")
    save(ana, secret)
    save(bob, "another-secret-value")
    with session_scope() as db:
        set_context(db, organization_id=ana)
        [row] = db.scalars(select(IntegrationCredential))
        assert (row.hint, row.key_id) == ("…cdef", "k2")
        assert secret.encode() not in row.ciphertext
        assert vault.reveal(db, organization_id=ana, provider="p") == secret
        assert vault.reveal(db, organization_id=ana, provider="missing") is None
        stolen = (row.nonce, row.ciphertext)
    with session_scope() as db:
        set_context(db, organization_id=bob)
        [row] = db.scalars(select(IntegrationCredential))
        row.nonce, row.ciphertext = stolen
        db.flush()
        with pytest.raises(vault.VaultError, match="integrity"):
            vault.reveal(db, organization_id=bob, provider="p")

    keys = get_settings().credential_keys.split(",")
    with session_scope() as db:
        set_context(db, organization_id=ana)
        # Rotation: a new first key, and the old one kept for reading.
        monkeypatch.setattr(get_settings(), "credential_keys", ",".join(reversed(keys)))
        assert vault.reveal(db, organization_id=ana, provider="p") == secret
        for broken in ("", keys[1], "k2:tooshort"):
            monkeypatch.setattr(get_settings(), "credential_keys", broken)
            with pytest.raises(vault.VaultError):
                vault.reveal(db, organization_id=ana, provider="p")
