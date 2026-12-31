from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import psycopg
import pytest

from tests.conftest import (
    ADMIN_URL,
    DB_NAME,
    PASSWORD,
    Join,
    Mail,
    NewClient,
    SignUp,
    error_code,
    membership_id,
)
from zovapex.core.permissions import ROLE_PERMISSIONS, Permission, Role


def test_role_matrix_is_what_we_documented() -> None:
    managers = {role for role in Role if Permission.MEMBERS_MANAGE in ROLE_PERMISSIONS[role]}
    assert managers == {Role.OWNER, Role.ADMIN}
    assert set(ROLE_PERMISSIONS) == set(Role)


@pytest.mark.parametrize("role", ["manager", "member", "viewer"])
def test_non_admin_roles_are_read_only(sign_up: SignUp, join: Join, role: str) -> None:
    ana = sign_up("ana")
    cal = join(ana, "cal", role)
    ana_membership = membership_id(cal, "ana@example.com")
    denied = [
        cal.patch("/v1/organizations/current", json={"name": "x"}),
        cal.post("/v1/invitations", json={"email": "d@example.com", "role": "viewer"}),
        cal.get("/v1/invitations"),
        cal.patch(f"/v1/members/{ana_membership}", json={"role": "viewer"}),
        cal.delete(f"/v1/members/{ana_membership}"),
        cal.get("/v1/audit-logs"),
    ]
    assert {(r.status_code, error_code(r)) for r in denied} == {(403, "permission_denied")}
    assert cal.get("/v1/overview").json()["recent_activity"] is None


def test_admin_cannot_touch_or_create_owners(sign_up: SignUp, join: Join) -> None:
    ana = sign_up("ana")
    adam = join(ana, "adam", "admin")
    owner, admin = (membership_id(adam, f"{n}@example.com") for n in ("ana", "adam"))
    attempts = [
        adam.patch(f"/v1/members/{owner}", json={"role": "viewer"}),
        adam.delete(f"/v1/members/{owner}"),
        adam.patch(f"/v1/members/{admin}", json={"role": "owner"}),
        adam.post("/v1/invitations", json={"email": "d@example.com", "role": "owner"}),
    ]
    assert {error_code(r) for r in attempts} == {"role_too_high"}


def test_admin_cannot_replace_owner_invitation(sign_up: SignUp, join: Join) -> None:
    ana = sign_up("ana")
    adam = join(ana, "adam", "admin")
    ana.post("/v1/invitations", json={"email": "d@example.com", "role": "owner"})
    response = adam.post("/v1/invitations", json={"email": "d@example.com", "role": "viewer"})
    assert error_code(response) == "role_too_high"


def test_last_owner_is_protected(sign_up: SignUp, join: Join) -> None:
    ana = sign_up("ana")
    own = membership_id(ana, "ana@example.com")
    assert error_code(ana.patch(f"/v1/members/{own}", json={"role": "admin"})) == "last_owner"
    assert error_code(ana.delete(f"/v1/members/{own}")) == "last_owner"
    join(ana, "olga", "owner")
    assert ana.delete(f"/v1/members/{own}").status_code == 204
    assert ana.get("/v1/me").json()["organizations"] == []


def test_simultaneous_owner_demotion_leaves_one_owner(sign_up: SignUp, join: Join) -> None:
    ana = sign_up("ana")
    olga = join(ana, "olga", "owner")
    ids = {name: membership_id(ana, f"{name}@example.com") for name in ("ana", "olga")}
    with ThreadPoolExecutor(2) as pool:
        results = [
            pool.submit(client.patch, f"/v1/members/{ids[target]}", json={"role": "viewer"})
            for client, target in ((ana, "olga"), (olga, "ana"))
        ]
        statuses = sorted(r.result().status_code for r in results)
    roles = [m["role"] for m in (ana.get("/v1/members").json())]
    assert roles.count("owner") >= 1
    assert statuses[0] == 204


def test_member_can_leave(sign_up: SignUp, join: Join) -> None:
    ana = sign_up("ana")
    cal = join(ana, "cal", "viewer")
    own = membership_id(cal, "cal@example.com")
    assert cal.delete(f"/v1/members/{own}").status_code == 204
    actions = [e["action"] for e in ana.get("/v1/audit-logs").json()["items"]]
    assert actions[0] == "member.left"


def test_unverified_user_cannot_send_invitations(sign_up: SignUp) -> None:
    ana = sign_up("ana", verified=False)
    response = ana.post("/v1/invitations", json={"email": "d@example.com", "role": "viewer"})
    assert error_code(response) == "email_unverified"


def test_invitation_for_existing_account(
    sign_up: SignUp, new_client: NewClient, outbox: list[Mail]
) -> None:
    ana, bob = sign_up("ana", "Ana Ltd"), sign_up("bob", "Bob Ltd")
    ana.post("/v1/invitations", json={"email": "bob@example.com", "role": "manager"})
    token = {"token": outbox[-1].token}
    preview = new_client().post("/v1/invitations/preview", json=token).json()
    assert preview == {
        "organization_name": "Ana Ltd",
        "email": "bob@example.com",
        "role": "manager",
        "account_exists": True,
    }
    eve = sign_up("eve", "Eve Ltd")
    assert error_code(eve.post("/v1/invitations/accept", json=token)) == "invitation_email_mismatch"
    assert bob.post("/v1/invitations/accept", json=token).status_code == 200
    me = bob.get("/v1/me").json()
    assert (me["role"], len(me["organizations"])) == ("manager", 2)
    assert error_code(bob.post("/v1/invitations/accept", json=token)) == "invitation_invalid"


def test_failed_invited_registration_creates_no_account(
    sign_up: SignUp, new_client: NewClient, outbox: list[Mail]
) -> None:
    ana = sign_up("ana")
    ana.post("/v1/invitations", json={"email": "d@example.com", "role": "viewer"})
    client = new_client()
    body = {
        "email": "someone-else@example.com",
        "full_name": "E",
        "password": PASSWORD,
        "invitation_token": outbox[-1].token,
    }
    response = client.post("/v1/auth/register", json=body)
    assert error_code(response) == "invitation_email_mismatch"
    login = {"email": body["email"], "password": PASSWORD}
    assert client.post("/v1/auth/login", json=login).status_code == 401


def test_reinviting_replaces_and_revoking_disables(
    sign_up: SignUp, new_client: NewClient, outbox: list[Mail]
) -> None:
    ana = sign_up("ana")
    invite = {"email": "d@example.com", "role": "viewer"}
    ana.post("/v1/invitations", json=invite)
    first = outbox[-1].token
    second_id = ana.post("/v1/invitations", json=invite | {"role": "member"}).json()["id"]
    second = outbox[-1].token
    assert [i["role"] for i in ana.get("/v1/invitations").json()] == ["member"]

    guest = new_client()
    assert guest.post("/v1/invitations/preview", json={"token": first}).status_code == 404
    assert guest.post("/v1/invitations/preview", json={"token": second}).status_code == 200
    assert ana.delete(f"/v1/invitations/{second_id}").status_code == 204
    assert guest.post("/v1/invitations/preview", json={"token": second}).status_code == 404


def test_expired_invitation(sign_up: SignUp, new_client: NewClient, outbox: list[Mail]) -> None:
    ana = sign_up("ana")
    ana.post("/v1/invitations", json={"email": "d@example.com", "role": "viewer"})
    with psycopg.connect(ADMIN_URL.rsplit("/", 1)[0] + f"/{DB_NAME}", autocommit=True) as admin:
        admin.execute(
            "UPDATE invitations SET expires_at = %s", (datetime.now(UTC) - timedelta(seconds=1),)
        )
    preview = new_client().post("/v1/invitations/preview", json={"token": outbox[-1].token})
    assert error_code(preview) == "invitation_invalid"
    assert ana.get("/v1/invitations").json()[0]["expired"] is True


def test_inviting_a_member_again(sign_up: SignUp) -> None:
    ana = sign_up("ana")
    response = ana.post("/v1/invitations", json={"email": "ANA@example.com", "role": "viewer"})
    assert error_code(response) == "already_member"
