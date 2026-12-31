import pytest

from tests.conftest import Join, SignUp
from zovapex.core.config import Settings
from zovapex.core.logging import _redact


def test_update_organization_and_overview(sign_up: SignUp, join: Join) -> None:
    ana = sign_up("ana")
    before = ana.get("/v1/overview").json()
    assert before["setup"] == {
        "email_verified": True,
        "sender_details_complete": False,
        "team_invited": False,
        "service_added": False,
        "lead_added": False,
    }
    details = {
        "country_code": "AU",
        "timezone": "Australia/Melbourne",
        "website_url": "https://example.com",
        "postal_address": "1 Example St, Melbourne VIC 3000",
    }
    updated = ana.patch("/v1/organizations/current", json=details).json()
    assert (updated["name"], updated["country_code"]) == ("Acme", "AU")
    join(ana, "cal", "member")
    after = ana.get("/v1/overview").json()
    assert after["member_count"] == 2
    setup = after["setup"]
    assert setup["email_verified"] and setup["sender_details_complete"] and setup["team_invited"]
    assert after["recent_activity"][0]["action"] == "invitation.accepted"

    cleared = ana.patch("/v1/organizations/current", json={"postal_address": None}).json()
    assert cleared["postal_address"] is None
    assert cleared["country_code"] == "AU"


@pytest.mark.parametrize(
    "body",
    [
        {"timezone": "Mars/Base"},
        {"country_code": "Australia"},
        {"website_url": "javascript:alert(1)"},
        {"name": "  "},
        {"name": None},
    ],
)
def test_invalid_organization_updates(sign_up: SignUp, body: dict[str, str | None]) -> None:
    assert sign_up("ana").patch("/v1/organizations/current", json=body).status_code == 422


def test_audit_log_pagination(sign_up: SignUp) -> None:
    ana = sign_up("ana")
    for number in range(5):
        ana.patch("/v1/organizations/current", json={"name": f"Name {number}"})
    seen: list[str] = []
    cursor = None
    while True:
        params = {"limit": 2} | ({"cursor": cursor} if cursor else {})
        page = ana.get("/v1/audit-logs", params=params).json()
        seen += [item["id"] for item in page["items"]]
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert len(seen) == len(set(seen)) == 6


def test_health(sign_up: SignUp) -> None:
    client = sign_up("ana")
    assert client.get("/health/live").status_code == 200
    assert client.get("/health/ready").json() == {"database": True, "redis": True}


def test_production_refuses_unsafe_settings() -> None:
    with pytest.raises(ValueError, match="Unsafe production configuration") as error:
        Settings(environment="production", _env_file=None)  # type: ignore[call-arg]
    for problem in ("COOKIE_SECURE", "WEB_ORIGIN", "MAIL_BACKEND"):
        assert problem in str(error.value)


def test_logs_redact_secrets() -> None:
    event = _redact(None, "", {"event": "x", "smtp_password": "a", "session_token": "b"})
    assert event == {"event": "x", "smtp_password": "[redacted]", "session_token": "[redacted]"}
