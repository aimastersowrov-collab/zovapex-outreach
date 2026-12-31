from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from tests.conftest import PASSWORD, Mail, NewClient, SignUp, error_code
from zovapex.core.db import session_scope
from zovapex.models import AuthSession, AuthToken, User
from zovapex.worker import tasks


def login(client: TestClient, email: str, password: str = PASSWORD) -> int:
    return client.post("/v1/auth/login", json={"email": email, "password": password}).status_code


def test_register_creates_verified_owner_workspace(sign_up: SignUp, outbox: list[Mail]) -> None:
    client = sign_up("ana", "Ana Studio", verified=False)
    me = client.get("/v1/me").json()
    assert me["role"] == "owner"
    assert me["organizations"][0]["name"] == "Ana Studio"
    assert me["user"]["email_verified"] is False

    token = outbox[0].token
    assert client.post("/v1/auth/verify-email", json={"token": token}).status_code == 204
    assert client.get("/v1/me").json()["user"]["email_verified"] is True
    reused = client.post("/v1/auth/verify-email", json={"token": token})
    assert error_code(reused) == "token_invalid"


def test_register_validation(new_client: NewClient, sign_up: SignUp) -> None:
    sign_up("ana")
    base = {"full_name": "A", "organization_name": "A", "password": PASSWORD}
    client = new_client()

    def register(**values: str) -> tuple[int, str]:
        response = client.post("/v1/auth/register", json=base | values)
        return response.status_code, error_code(response)

    assert register(email="ANA@example.com") == (409, "email_taken")
    assert register(email="b@example.com", password="short") == (422, "validation_error")
    assert register(email="b@example.com", password="aaaaaaaaaaaaaaaa") == (422, "weak_password")
    assert register(email="robert@example.com", password="robert-is-here-99") == (
        422,
        "weak_password",
    )


def test_validation_errors_do_not_echo_passwords(new_client: NewClient) -> None:
    response = new_client().post(
        "/v1/auth/register", json={"email": "x@example.com", "password": "hunter2"}
    )
    assert response.status_code == 422
    assert "hunter2" not in response.text


def test_login_and_logout(sign_up: SignUp, new_client: NewClient) -> None:
    sign_up("ana")
    client = new_client()
    assert login(client, "ana@example.com", "wrong password!!") == 401
    assert login(client, "nobody@example.com") == 401
    assert login(client, " Ana@Example.com") == 204
    cookie = client.cookies["zovapex_session"]
    assert client.get("/v1/me").status_code == 200
    assert client.post("/v1/auth/logout").status_code == 204

    # The server forgets the session; it is not enough that the browser dropped the cookie.
    replay = new_client()
    replay.cookies.set("zovapex_session", cookie)
    assert replay.get("/v1/me").status_code == 401


def test_session_cookie_flags_and_hashed_storage(sign_up: SignUp, new_client: NewClient) -> None:
    sign_up("ana")
    client = new_client()
    response = client.post(
        "/v1/auth/login", json={"email": "ana@example.com", "password": PASSWORD}
    )
    header = response.headers["set-cookie"].lower()
    assert "httponly" in header
    assert "samesite=lax" in header
    with session_scope() as db:
        hashes = set(db.scalars(select(AuthSession.token_hash)))
        user = db.scalars(select(User)).one()
    assert client.cookies["zovapex_session"] not in hashes
    assert user.password_hash.startswith("$argon2id$")


def test_expired_session_is_rejected(sign_up: SignUp) -> None:
    client = sign_up("ana")
    with session_scope() as db:
        db.execute(update(AuthSession).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
        db.commit()
    assert client.get("/v1/me").status_code == 401


def test_session_never_outlives_absolute_limit(sign_up: SignUp) -> None:
    client = sign_up("ana")
    now = datetime.now(UTC)
    with session_scope() as db:
        db.execute(
            update(AuthSession).values(
                created_at=now - timedelta(days=59), last_seen_at=now - timedelta(hours=1)
            )
        )
        db.commit()
    assert client.get("/v1/me").status_code == 200
    with session_scope() as db:
        session = db.scalars(select(AuthSession)).one()
    assert session.expires_at < now + timedelta(days=1, minutes=5)


def test_password_reset(sign_up: SignUp, new_client: NewClient, outbox: list[Mail]) -> None:
    signed_in = sign_up("ana")
    outbox.clear()
    client = new_client()
    for email in ("ana@example.com", "nobody@example.com"):
        response = client.post("/v1/auth/forgot-password", json={"email": email})
        assert (response.status_code, response.content) == (204, b"")
    assert [mail.to for mail in outbox] == ["ana@example.com"]

    token = outbox[0].token
    # A verification endpoint must not accept a reset token.
    assert client.post("/v1/auth/verify-email", json={"token": token}).status_code == 400
    weak = client.post("/v1/auth/reset-password", json={"token": token, "password": "a" * 12})
    assert error_code(weak) == "weak_password"
    new_password = "a different passphrase"
    body = {"token": token, "password": new_password}
    assert client.post("/v1/auth/reset-password", json=body).status_code == 204
    assert client.post("/v1/auth/reset-password", json=body).status_code == 400

    assert signed_in.get("/v1/me").status_code == 401
    assert login(client, "ana@example.com") == 401
    assert login(client, "ana@example.com", new_password) == 204


def test_expired_reset_link(sign_up: SignUp, new_client: NewClient, outbox: list[Mail]) -> None:
    sign_up("ana")
    client = new_client()
    client.post("/v1/auth/forgot-password", json={"email": "ana@example.com"})
    with session_scope() as db:
        db.execute(update(AuthToken).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
        db.commit()
    body = {"token": outbox[-1].token, "password": "a different passphrase"}
    assert client.post("/v1/auth/reset-password", json=body).status_code == 400


def test_change_password_signs_out_other_sessions(sign_up: SignUp, new_client: NewClient) -> None:
    current = sign_up("ana")
    other = new_client()
    login(other, "ana@example.com")
    body = {"current_password": "wrong", "new_password": "a different passphrase"}
    assert current.post("/v1/me/password", json=body).status_code == 400
    body["current_password"] = PASSWORD
    assert current.post("/v1/me/password", json=body).status_code == 204
    assert current.get("/v1/me").status_code == 200
    assert other.get("/v1/me").status_code == 401


def test_sessions_can_be_listed_and_revoked(sign_up: SignUp, new_client: NewClient) -> None:
    ana = sign_up("ana")
    other = new_client()
    login(other, "ana@example.com")
    sessions = ana.get("/v1/me/sessions").json()
    assert len(sessions) == 2
    target = next(s["id"] for s in sessions if not s["current"])

    bob = sign_up("bob", "Bob Ltd")
    assert bob.delete(f"/v1/me/sessions/{target}").status_code == 404
    assert ana.delete(f"/v1/me/sessions/{target}").status_code == 204
    assert other.get("/v1/me").status_code == 401


def test_login_is_rate_limited_per_account(sign_up: SignUp, new_client: NewClient) -> None:
    sign_up("ana")
    client = new_client()
    statuses = [login(client, "ana@example.com", "wrong password!!") for _ in range(11)]
    assert statuses == [401] * 10 + [429]


@pytest.mark.parametrize(
    ("headers", "allowed"),
    [
        ({"origin": "http://localhost:3000"}, True),
        ({"origin": "https://evil.example"}, False),
        ({"origin": "null"}, False),
    ],
)
def test_cross_site_requests_are_blocked(
    sign_up: SignUp, headers: dict[str, str], allowed: bool
) -> None:
    response = sign_up("ana").patch("/v1/me", json={"full_name": "New"}, headers=headers)
    assert (response.status_code == 200) is allowed


def test_requests_without_client_header_are_blocked(sign_up: SignUp) -> None:
    client = sign_up("ana")
    del client.headers["x-zovapex-client"]
    assert error_code(client.patch("/v1/me", json={"full_name": "N"})) == "cross_site_request"


def test_registration_survives_queue_outage(
    new_client: NewClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def unavailable(*_: object) -> None:
        raise ConnectionError("broker down")

    monkeypatch.setattr(tasks.send_account_mail, "delay", unavailable)
    client = new_client()
    response = client.post(
        "/v1/auth/register",
        json={
            "email": "ana@example.com",
            "full_name": "Ana",
            "password": PASSWORD,
            "organization_name": "Acme",
        },
    )
    assert response.status_code == 201
    # Asking for the mail explicitly reports the failure instead of pretending it was sent.
    assert client.post("/v1/auth/resend-verification").status_code == 503


def test_purge_removes_only_long_expired_rows(sign_up: SignUp) -> None:
    sign_up("ana")
    sign_up("bob", "Bob Ltd")
    with session_scope() as db:
        bob = db.scalars(select(User.id).where(User.email == "bob@example.com")).one()
        for model in (AuthSession, AuthToken):
            db.execute(
                update(model)
                .where(model.user_id == bob)
                .values(expires_at=datetime.now(UTC) - timedelta(days=31))
            )
        db.commit()
    tasks.purge_expired_auth()
    with session_scope() as db:
        assert bob not in set(db.scalars(select(AuthSession.user_id)))
        assert bob not in set(db.scalars(select(AuthToken.user_id)))
        assert db.scalars(select(AuthSession.user_id)).one()
