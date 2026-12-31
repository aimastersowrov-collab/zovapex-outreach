"""Tests run against real PostgreSQL and Redis, as the restricted runtime role.

Defaults match docker-compose and CI. Set TEST_ADMIN_DATABASE_URL to use another server.
"""

import base64
import os
import re
from collections import deque
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from uuid import UUID

import psycopg
import pytest

from tests.support import ADMIN_URL, SERVER, recreate_database

SHARD = os.environ.get("TEST_SHARD", "")
DB_NAME = f"zovapex_test{SHARD}"
REDIS_DATABASE = {"": 15, "2": 13, "3": 12}[SHARD]

os.environ.update(
    ZOVAPEX_ENVIRONMENT="test",
    ZOVAPEX_DATABASE_URL=f"postgresql+psycopg://zovapex_app:zovapex_app@{SERVER}/{DB_NAME}",
    ZOVAPEX_MIGRATION_DATABASE_URL=(
        f"postgresql+psycopg://zovapex_owner:zovapex_owner@{SERVER}/{DB_NAME}"
    ),
    ZOVAPEX_REDIS_URL=os.environ.get("TEST_REDIS_URL", f"redis://localhost:6379/{REDIS_DATABASE}"),
    ZOVAPEX_WEB_ORIGIN="http://localhost:3000",
    ZOVAPEX_COOKIE_SECURE="false",
    ZOVAPEX_MAIL_BACKEND="console",
    ZOVAPEX_VISITOR_URL="",
    ZOVAPEX_LOG_LEVEL="WARNING",
    # Throwaway keys for tests only.
    ZOVAPEX_CREDENTIAL_KEYS=",".join(
        f"{name}:{base64.b64encode(name.encode() * 16).decode()}" for name in ("k2", "k1")
    ),
)

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from zovapex.core.ratelimit import get_redis  # noqa: E402
from zovapex.main import app  # noqa: E402
from zovapex.worker import jobs, tasks  # noqa: E402

PASSWORD = "correct horse battery"


@pytest.fixture(scope="session", autouse=True)
def database() -> Iterator[None]:
    recreate_database(DB_NAME)
    # Every migration must be reversible, so prove it on each run.
    config = Config("alembic.ini")
    command.downgrade(config, "base")
    command.upgrade(config, "head")
    yield


@pytest.fixture(autouse=True)
def clean(database: None) -> Iterator[None]:
    with psycopg.connect(ADMIN_URL.rsplit("/", 1)[0] + f"/{DB_NAME}", autocommit=True) as admin:
        admin.execute("TRUNCATE users, organizations, places, place_datasets CASCADE")
    get_redis().flushdb()
    yield


@dataclass
class Mail:
    to: str
    subject: str
    body: str

    @property
    def token(self) -> str:
        match = re.search(r"#token=(\S+)", self.body)
        assert match
        return match.group(1)


@pytest.fixture
def outbox(monkeypatch: pytest.MonkeyPatch) -> list[Mail]:
    sent: list[Mail] = []

    def deliver(to: str, subject: str, body: str) -> None:
        sent.append(Mail(to, subject, body))

    monkeypatch.setattr(tasks.send_account_mail, "delay", deliver)
    return sent


class Queue(deque[tuple[str, str, str]]):
    """Jobs waiting for a worker. Tests decide when, and how often, they are delivered."""

    def work(self) -> None:
        while self:
            jobs.run_job(*self.popleft())


@pytest.fixture(autouse=True)
def queue(monkeypatch: pytest.MonkeyPatch) -> Queue:
    waiting = Queue()

    def deliver(args: tuple[str, str, str], countdown: int = 0, queue: str = "") -> None:
        waiting.append(args)

    monkeypatch.setattr(jobs.run_job, "apply_async", deliver)
    return waiting


NewClient = Callable[[], TestClient]


@pytest.fixture
def new_client(outbox: list[Mail]) -> Iterator[NewClient]:
    """Independent browsers sharing one running application."""
    with TestClient(app) as running:

        def make() -> TestClient:
            client = TestClient(running.app)
            client.headers["x-zovapex-client"] = "test"
            return client

        yield make


SignUp = Callable[..., TestClient]


@pytest.fixture
def sign_up(new_client: NewClient, outbox: list[Mail]) -> SignUp:
    def make(name: str, organization: str = "Acme", *, verified: bool = True) -> TestClient:
        client = new_client()
        response = client.post(
            "/v1/auth/register",
            json={
                "email": f"{name}@example.com",
                "full_name": name.title(),
                "password": PASSWORD,
                "organization_name": organization,
            },
        )
        assert response.status_code == 201, response.text
        if verified:
            token = outbox[-1].token
            assert client.post("/v1/auth/verify-email", json={"token": token}).status_code == 204
        return client

    return make


Join = Callable[[TestClient, str, str], TestClient]


@pytest.fixture
def join(new_client: NewClient, outbox: list[Mail]) -> Join:
    """Invite a new person with the given role and register them through the invitation."""

    def make(inviter: TestClient, name: str, role: str) -> TestClient:
        email = f"{name}@example.com"
        invited = inviter.post("/v1/invitations", json={"email": email, "role": role})
        assert invited.status_code == 201, invited.text
        client = new_client()
        response = client.post(
            "/v1/auth/register",
            json={
                "email": email,
                "full_name": name.title(),
                "password": PASSWORD,
                "invitation_token": outbox[-1].token,
            },
        )
        assert response.status_code == 201, response.text
        return client

    return make


def error_code(response: object) -> str:
    return response.json()["error"]["code"]  # type: ignore[attr-defined, no-any-return]


def membership_id(client: TestClient, email: str) -> str:
    return next(m["id"] for m in client.get("/v1/members").json() if m["email"] == email)


def organization_id(client: TestClient) -> UUID:
    return UUID(client.get("/v1/me").json()["active_organization_id"])
