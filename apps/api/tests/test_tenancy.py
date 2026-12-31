"""Tenant isolation, checked in the database itself and through the API."""

from uuid import UUID, uuid4

import pytest
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.exc import DBAPIError, IntegrityError, ProgrammingError
from sqlalchemy.orm import Session

from tests.conftest import Join, Mail, SignUp, error_code, membership_id
from zovapex.core.db import (
    assert_runtime_role_is_restricted,
    get_engine,
    session_scope,
    set_context,
)
from zovapex.models import (
    AuditLog,
    AutomationJob,
    Base,
    IntegrationCredential,
    Invitation,
    Lead,
    LeadSource,
    Membership,
    Organization,
    ResearchFinding,
    ResearchPage,
    ResearchReport,
    Service,
)

OWNED_MODELS = (
    Membership,
    Invitation,
    AuditLog,
    Service,
    Lead,
    LeadSource,
    AutomationJob,
    IntegrationCredential,
    ResearchReport,
    ResearchPage,
    ResearchFinding,
)
TENANT_MODELS = (Organization, *OWNED_MODELS)
# Read before a tenant is known; see docs/DATABASE.md.
GLOBAL_TABLES = {"users", "auth_sessions", "auth_tokens", "places", "place_datasets"}


@pytest.fixture
def two_tenants(sign_up: SignUp) -> tuple[UUID, UUID]:
    ids = []
    for name in ("ana", "bob"):
        client = sign_up(name, f"{name} ltd")
        client.post("/v1/invitations", json={"email": f"friend@{name}.com", "role": "member"})
        me = client.get("/v1/me").json()
        organization_id = UUID(me["active_organization_id"])
        ids.append(organization_id)
        service = {"name": "SEO", "description": "Search optimisation", "problems": ["Slow site"]}
        assert client.post("/v1/services", json=service).status_code == 201
        assert client.post("/v1/leads", json={"name": "Shared Cafe"}).status_code == 201
        file = {"filename": "a.csv", "content": "name\nCafe", "mapping": {"name": 0}}
        assert client.post("/v1/leads/imports", json=file).status_code == 201
        with session_scope() as db:
            set_context(db, organization_id=organization_id)
            db.add(
                IntegrationCredential(
                    organization_id=organization_id,
                    provider="test",
                    key_id="k",
                    nonce=b"n",
                    ciphertext=b"c",
                    hint="…",
                    created_by_user_id=UUID(me["user"]["id"]),
                )
            )
            report = ResearchReport(
                id=uuid4(),
                organization_id=organization_id,
                lead_id=db.scalars(select(Lead.id)).one(),
                job_id=db.scalars(select(AutomationJob.id)).one(),
                requested_url="https://a.example/",
            )
            db.add(report)
            db.flush()
            owner = {"organization_id": organization_id, "report_id": report.id}
            db.add(ResearchPage(**owner, position=1, kind="home", url="x", record={}))
            db.add(
                ResearchFinding(
                    **owner,
                    code="x",
                    category="seo",
                    outcome="not_tested",
                    title="x",
                    explanation="x",
                    importance=1,
                )
            )
            db.commit()
    return ids[0], ids[1]


def count(db: Session, model: type[Base]) -> int:
    return db.scalar(select(func.count()).select_from(model)) or 0


def test_every_table_is_isolated_or_deliberately_global() -> None:
    """Fails when a new table is added without a decision about row level security."""
    with get_engine().connect() as connection:
        rows = connection.execute(
            text(
                "SELECT relname, relrowsecurity AND relforcerowsecurity FROM pg_class "
                "WHERE relnamespace = 'public'::regnamespace AND relkind IN ('r', 'p')"
            )
        ).all()
    protected = {name for name, forced in rows if forced}
    assert protected == set(Base.metadata.tables) - GLOBAL_TABLES
    assert protected == {model.__tablename__ for model in TENANT_MODELS}


def test_no_context_sees_nothing(two_tenants: tuple[UUID, UUID]) -> None:
    with session_scope() as db:
        assert [count(db, model) for model in TENANT_MODELS] == [0] * len(TENANT_MODELS)


def test_context_sees_only_its_tenant(two_tenants: tuple[UUID, UUID]) -> None:
    ana, _ = two_tenants
    with session_scope() as db:
        set_context(db, organization_id=ana)
        assert set(db.scalars(select(Organization.id))) == {ana}
        for model in OWNED_MODELS:
            assert set(db.scalars(select(model.organization_id))) == {ana}


def test_writes_to_another_tenant_fail(two_tenants: tuple[UUID, UUID]) -> None:
    ana, bob = two_tenants
    with session_scope() as db:
        set_context(db, organization_id=ana)
        renamed = db.execute(update(Organization).where(Organization.id == bob).values(name="x"))
        removed = db.execute(delete(Membership).where(Membership.organization_id == bob))
        assert (renamed.rowcount, removed.rowcount) == (0, 0)
        db.add(AuditLog(organization_id=bob, action="forged"))
        with pytest.raises(ProgrammingError, match="row-level security"):
            db.flush()


def test_a_row_cannot_point_at_another_tenants_lead(two_tenants: tuple[UUID, UUID]) -> None:
    ana, bob = two_tenants
    with session_scope() as db:
        set_context(db, organization_id=bob)
        lead_id = db.scalars(select(Lead.id)).first()
    with session_scope() as db:
        set_context(db, organization_id=ana)
        db.add(
            LeadSource(organization_id=ana, lead_id=lead_id, provider="x", reference="x", record={})
        )
        with pytest.raises(IntegrityError, match="fk_lead_sources_lead"):
            db.flush()


def test_job_sweep_is_read_only(two_tenants: tuple[UUID, UUID]) -> None:
    with session_scope() as db:
        db.execute(text("SELECT set_config('app.job_sweep', 'on', true)"))
        assert count(db, AutomationJob) == 2
        assert count(db, Lead) == 0
        assert db.execute(update(AutomationJob).values(title="x")).rowcount == 0


def test_own_membership_elsewhere_is_read_only(two_tenants: tuple[UUID, UUID]) -> None:
    """The policy that lets users list their workspaces must not let them change their role."""
    ana, bob = two_tenants
    with session_scope() as db:
        set_context(db, organization_id=bob)
        bob_user = db.scalars(select(Membership.user_id)).one()
    with session_scope() as db:
        set_context(db, user_id=bob_user, organization_id=ana)
        assert db.scalar(select(Membership.id).where(Membership.organization_id == bob))
        changed = db.execute(
            update(Membership).where(Membership.organization_id == bob).values(role="viewer")
        )
        assert changed.rowcount == 0


def test_context_survives_commit_but_not_the_connection(two_tenants: tuple[UUID, UUID]) -> None:
    ana, _ = two_tenants
    with session_scope() as db:
        set_context(db, organization_id=ana)
        assert count(db, Organization) == 1
        db.commit()
        assert count(db, Organization) == 1
        pid = db.scalar(text("SELECT pg_backend_pid()"))
    with session_scope() as db:
        assert db.scalar(text("SELECT pg_backend_pid()")) == pid, "expected a reused connection"
        assert count(db, Organization) == 0


def test_audit_log_and_provenance_are_append_only(two_tenants: tuple[UUID, UUID]) -> None:
    ana, _ = two_tenants
    for statement in (
        update(AuditLog).values(action="x"),
        delete(AuditLog),
        update(LeadSource).values(reference="x"),
        delete(LeadSource),
    ):
        with session_scope() as db:
            set_context(db, organization_id=ana)
            with pytest.raises(ProgrammingError, match="permission denied"):
                db.execute(statement)


def test_runtime_role_cannot_disable_isolation() -> None:
    with get_engine().connect() as connection:
        assert_runtime_role_is_restricted(connection)
        with pytest.raises(DBAPIError, match="must be owner"):
            connection.execute(text("ALTER TABLE audit_logs DISABLE ROW LEVEL SECURITY"))


def test_api_hides_other_tenants(sign_up: SignUp) -> None:
    ana, bob = sign_up("ana", "Ana Ltd"), sign_up("bob", "Bob Ltd")
    bob_membership = membership_id(bob, "bob@example.com")
    bob_org = bob.get("/v1/me").json()["active_organization_id"]
    invitation = bob.post(
        "/v1/invitations", json={"email": "c@example.com", "role": "viewer"}
    ).json()["id"]

    assert [m["email"] for m in ana.get("/v1/members").json()] == ["ana@example.com"]
    assert ana.patch(f"/v1/members/{bob_membership}", json={"role": "viewer"}).status_code == 404
    assert ana.delete(f"/v1/members/{bob_membership}").status_code == 404
    assert ana.delete(f"/v1/invitations/{invitation}").status_code == 404
    switched = ana.post("/v1/organizations/switch", json={"organization_id": bob_org})
    assert switched.status_code == 404
    unknown = ana.post("/v1/organizations/switch", json={"organization_id": str(uuid4())})
    assert unknown.json()["error"]["message"] == switched.json()["error"]["message"]

    log = ana.get("/v1/audit-logs").json()["items"]
    assert "bob@example.com" not in str(log)
    cursor = bob.get("/v1/audit-logs").json()["items"][0]["id"]
    assert ana.get("/v1/audit-logs", params={"cursor": cursor}).json()["items"] == []


def test_stale_tab_cannot_act_on_another_workspace(sign_up: SignUp) -> None:
    ana = sign_up("ana", "First")
    first = ana.get("/v1/me").json()["active_organization_id"]
    assert ana.post("/v1/organizations", json={"name": "Second"}).status_code == 201
    response = ana.patch(
        "/v1/organizations/current", json={"name": "Oops"}, headers={"x-organization-id": first}
    )
    assert error_code(response) == "workspace_changed"
    names = {o["name"] for o in ana.get("/v1/me").json()["organizations"]}
    assert names == {"First", "Second"}


def test_removed_member_loses_access_immediately(
    sign_up: SignUp, join: Join, outbox: list[Mail]
) -> None:
    ana = sign_up("ana")
    cal = join(ana, "cal", "manager")
    assert cal.get("/v1/members").status_code == 200
    assert ana.delete(f"/v1/members/{membership_id(ana, 'cal@example.com')}").status_code == 204
    assert error_code(cal.get("/v1/members")) == "no_active_organization"
