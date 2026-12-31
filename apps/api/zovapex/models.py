from datetime import date, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    LargeBinary,
    MetaData,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

from zovapex.core.permissions import Role

ROLE_CHECK = "role IN ({})".format(", ".join(f"'{role.value}'" for role in Role))


class Base(DeclarativeBase):
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_N_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map = {datetime: DateTime(timezone=True)}  # noqa: RUF012


class IdMixin:
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)


class CreatedMixin:
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class User(IdMixin, CreatedMixin, Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("email = lower(email)", name="email_lowercase"),)

    email: Mapped[str] = mapped_column(String(254), unique=True)
    full_name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str] = mapped_column(Text)
    email_verified_at: Mapped[datetime | None]
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class Organization(IdMixin, CreatedMixin, Base):
    __tablename__ = "organizations"

    name: Mapped[str] = mapped_column(String(120))
    slug: Mapped[str] = mapped_column(String(80), unique=True)
    country_code: Mapped[str | None] = mapped_column(String(2))
    timezone: Mapped[str] = mapped_column(String(64), server_default="UTC")
    website_url: Mapped[str | None] = mapped_column(String(300))
    postal_address: Mapped[str | None] = mapped_column(String(500))
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class Membership(IdMixin, CreatedMixin, Base):
    __tablename__ = "memberships"
    __table_args__ = (
        UniqueConstraint("organization_id", "user_id"),
        CheckConstraint(ROLE_CHECK, name="role_valid"),
    )

    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id"))
    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"), index=True)
    role: Mapped[str] = mapped_column(String(20))

    user: Mapped[User] = relationship(lazy="raise")
    organization: Mapped[Organization] = relationship(lazy="raise")


class Invitation(IdMixin, CreatedMixin, Base):
    __tablename__ = "invitations"
    __table_args__ = (
        CheckConstraint(ROLE_CHECK, name="role_valid"),
        Index(
            "uq_invitations_pending_email",
            "organization_id",
            "email",
            unique=True,
            postgresql_where=text("accepted_at IS NULL AND revoked_at IS NULL"),
        ),
    )

    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id"))
    email: Mapped[str] = mapped_column(String(254))
    role: Mapped[str] = mapped_column(String(20))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    invited_by_user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    expires_at: Mapped[datetime]
    accepted_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]


class AuthSession(IdMixin, CreatedMixin, Base):
    __tablename__ = "auth_sessions"

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    active_organization_id: Mapped[UUID | None] = mapped_column(ForeignKey("organizations.id"))
    ip_address: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(300))
    last_seen_at: Mapped[datetime] = mapped_column(server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(index=True)
    revoked_at: Mapped[datetime | None]


class AuthToken(IdMixin, CreatedMixin, Base):
    """Single-use tokens sent by email."""

    __tablename__ = "auth_tokens"
    __table_args__ = (
        CheckConstraint("purpose IN ('verify_email', 'reset_password')", name="purpose_valid"),
    )

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    purpose: Mapped[str] = mapped_column(String(20))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(index=True)
    used_at: Mapped[datetime | None]


class AuditLog(IdMixin, Base):
    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_logs_org_created", "organization_id", "created_at", "id"),)

    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id"))
    actor_user_id: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    actor_email: Mapped[str | None] = mapped_column(String(254))
    action: Mapped[str] = mapped_column(String(80))
    target_type: Mapped[str | None] = mapped_column(String(40))
    target_id: Mapped[UUID | None]
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    ip_address: Mapped[str | None] = mapped_column(String(64))
    # clock_timestamp, not now(): several entries in one transaction keep their order.
    created_at: Mapped[datetime] = mapped_column(server_default=func.clock_timestamp())


class Service(IdMixin, CreatedMixin, Base):
    """Something this organization sells. Later stages may only pitch what is listed here."""

    __tablename__ = "services"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        Index("uq_services_org_name", "organization_id", func.lower(text("name")), unique=True),
    )

    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id"))
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(String(2000))
    # Observable problems this service fixes, one per entry.
    problems: Mapped[list[str]] = mapped_column(ARRAY(String(200)), server_default=text("'{}'"))
    ideal_customer: Mapped[str | None] = mapped_column(String(500))
    page_url: Mapped[str | None] = mapped_column(String(500))
    archived_at: Mapped[datetime | None]
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class Lead(IdMixin, CreatedMixin, Base):
    __tablename__ = "leads"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        CheckConstraint("status IN ('new', 'qualified', 'not_a_fit')", name="status_valid"),
        Index(
            "uq_leads_org_domain",
            "organization_id",
            "domain",
            unique=True,
            postgresql_where=text("deleted_at IS NULL AND domain IS NOT NULL"),
        ),
        Index("ix_leads_org_created", "organization_id", "created_at", "id"),
        Index("ix_leads_org_name_key", "organization_id", "name_key"),
    )

    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id"))
    name: Mapped[str] = mapped_column(String(200))
    # Name without case, accents, punctuation and legal suffixes. Used to find duplicates.
    name_key: Mapped[str] = mapped_column(String(200))
    website_url: Mapped[str | None] = mapped_column(String(500))
    # Host that identifies the business. NULL when the website is a page on a shared platform.
    domain: Mapped[str | None] = mapped_column(String(253))
    phone: Mapped[str | None] = mapped_column(String(50))
    address: Mapped[str | None] = mapped_column(String(300))
    locality: Mapped[str | None] = mapped_column(String(120))
    region: Mapped[str | None] = mapped_column(String(120))
    postcode: Mapped[str | None] = mapped_column(String(20))
    country_code: Mapped[str | None] = mapped_column(String(2))
    category: Mapped[str | None] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), server_default="new")
    notes: Mapped[str | None] = mapped_column(String(5000))
    deleted_at: Mapped[datetime | None]
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class LeadSource(IdMixin, Base):
    """Where a lead came from and exactly what that source said. Never edited."""

    __tablename__ = "lead_sources"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "lead_id"],
            ["leads.organization_id", "leads.id"],
            name="fk_lead_sources_lead",
        ),
        UniqueConstraint("organization_id", "lead_id", "provider", "reference"),
    )

    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id"))
    lead_id: Mapped[UUID]
    provider: Mapped[str] = mapped_column(String(40))
    reference: Mapped[str] = mapped_column(String(300))
    source_url: Mapped[str | None] = mapped_column(String(500))
    # Date the source itself last confirmed the record, when it says so.
    source_date: Mapped[date | None]
    # NULL for data a person provided: Zovapex has no basis to rate it.
    confidence: Mapped[str | None] = mapped_column(String(10))
    confidence_reasons: Mapped[list[str]] = mapped_column(
        ARRAY(String(200)), server_default=text("'{}'")
    )
    record: Mapped[dict[str, Any]] = mapped_column(JSONB)
    collected_at: Mapped[datetime] = mapped_column(server_default=func.clock_timestamp())


class ResearchReport(IdMixin, CreatedMixin, Base):
    """One visit to a lead's website. A new visit makes a new report; old ones are kept."""

    __tablename__ = "research_reports"
    __table_args__ = (
        CheckConstraint("status IN ('collecting', 'complete', 'unreadable')", name="status_valid"),
        ForeignKeyConstraint(
            ["organization_id", "lead_id"],
            ["leads.organization_id", "leads.id"],
            name="fk_research_reports_lead",
        ),
        ForeignKeyConstraint(
            ["organization_id", "job_id"],
            ["automation_jobs.organization_id", "automation_jobs.id"],
            name="fk_research_reports_job",
        ),
        UniqueConstraint("organization_id", "id"),
        Index("ix_research_reports_org_lead", "organization_id", "lead_id", "created_at"),
    )

    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id"))
    lead_id: Mapped[UUID]
    job_id: Mapped[UUID]
    requested_url: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(20), server_default="collecting")
    # Why the website could not be read.
    problem_code: Mapped[str | None] = mapped_column(String(20))
    problem_message: Mapped[str | None] = mapped_column(String(300))
    # What the website says about itself, and how it was reached.
    site: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    finished_at: Mapped[datetime | None]


class ResearchPage(IdMixin, Base):
    """One page as it was when we looked."""

    __tablename__ = "research_pages"
    __table_args__ = (
        ForeignKeyConstraint(
            ["organization_id", "report_id"],
            ["research_reports.organization_id", "research_reports.id"],
            name="fk_research_pages_report",
        ),
        Index("ix_research_pages_org_report", "organization_id", "report_id", "position"),
    )

    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id"))
    report_id: Mapped[UUID]
    position: Mapped[int]
    kind: Mapped[str] = mapped_column(String(20))
    url: Mapped[str] = mapped_column(String(2000))
    problem_code: Mapped[str | None] = mapped_column(String(20))
    problem_message: Mapped[str | None] = mapped_column(String(300))
    # The visitor's full answer without pictures. Every finding can be traced back to it.
    record: Mapped[dict[str, Any]] = mapped_column(JSONB, deferred=True)
    phone_image_key: Mapped[str | None] = mapped_column(String(200))
    desktop_image_key: Mapped[str | None] = mapped_column(String(200))
    visited_at: Mapped[datetime] = mapped_column(server_default=func.clock_timestamp())


class ResearchFinding(IdMixin, Base):
    """The outcome of one check. A check that could not be made says so and claims nothing."""

    __tablename__ = "research_findings"
    __table_args__ = (
        CheckConstraint("outcome IN ('problem', 'passed', 'not_tested')", name="outcome_valid"),
        CheckConstraint(
            "outcome = 'not_tested' OR (jsonb_array_length(evidence) > 0 "
            "AND confidence BETWEEN 1 AND 100)",
            name="claims_have_evidence",
        ),
        ForeignKeyConstraint(
            ["organization_id", "report_id"],
            ["research_reports.organization_id", "research_reports.id"],
            name="fk_research_findings_report",
        ),
        UniqueConstraint("organization_id", "report_id", "code"),
    )

    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id"))
    report_id: Mapped[UUID]
    code: Mapped[str] = mapped_column(String(40))
    category: Mapped[str] = mapped_column(String(20))
    outcome: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(200))
    # For a problem why it matters, for a check that was not made why not.
    explanation: Mapped[str] = mapped_column(String(600))
    # 3 costs visitors or enquiries directly, 1 is housekeeping.
    importance: Mapped[int]
    confidence: Mapped[int | None]
    confidence_reason: Mapped[str | None] = mapped_column(String(300))
    # [{"url": exact page, "observed": what was seen there}]
    evidence: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, server_default=text("'[]'::jsonb")
    )


class AutomationJob(IdMixin, CreatedMixin, Base):
    __tablename__ = "automation_jobs"
    __table_args__ = (
        UniqueConstraint("organization_id", "id"),
        CheckConstraint(
            "status IN ('queued', 'running', 'paused', 'succeeded', 'failed', 'cancelled')",
            name="status_valid",
        ),
        Index("ix_automation_jobs_org_created", "organization_id", "created_at", "id"),
        Index(
            "ix_automation_jobs_unfinished",
            "updated_at",
            postgresql_where=text("status IN ('queued', 'running')"),
        ),
    )

    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id"))
    kind: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20), server_default="queued")
    title: Mapped[str] = mapped_column(String(300))
    # Everything the job needs to run. Can hold a whole uploaded file, so it is loaded only on
    # request and removed when the job ends.
    payload: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True), deferred=True)
    # Position after the last committed step, so a restarted worker continues from there.
    cursor: Mapped[str | None] = mapped_column(String(300))
    done: Mapped[int] = mapped_column(server_default="0")
    total: Mapped[int] = mapped_column(server_default="0")
    result: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    # Starts since the last step that succeeded.
    attempts: Mapped[int] = mapped_column(server_default="0")
    error: Mapped[str | None] = mapped_column(String(500))
    created_by_user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    finished_at: Mapped[datetime | None]
    updated_at: Mapped[datetime] = mapped_column(
        server_default=func.now(), onupdate=func.clock_timestamp()
    )


class IntegrationCredential(IdMixin, CreatedMixin, Base):
    """A customer's secret for an outside service, encrypted before it reaches the database."""

    __tablename__ = "integration_credentials"
    __table_args__ = (UniqueConstraint("organization_id", "provider"),)

    organization_id: Mapped[UUID] = mapped_column(ForeignKey("organizations.id"))
    provider: Mapped[str] = mapped_column(String(40))
    key_id: Mapped[str] = mapped_column(String(40))
    nonce: Mapped[bytes] = mapped_column(LargeBinary)
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary)
    hint: Mapped[str] = mapped_column(String(10))
    created_by_user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id"))
    updated_at: Mapped[datetime] = mapped_column(server_default=func.now(), onupdate=func.now())


class Place(Base):
    """Shared business directory. Public open data, the same for every organization."""

    __tablename__ = "places"
    __table_args__ = (
        Index("ix_places_locality", "country_code", func.lower(text("locality")), "id"),
        Index("ix_places_region", "country_code", func.lower(text("region")), "id"),
    )

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    address: Mapped[str | None] = mapped_column(String(300))
    locality: Mapped[str | None] = mapped_column(String(120))
    region: Mapped[str | None] = mapped_column(String(120))
    postcode: Mapped[str | None] = mapped_column(String(20))
    country_code: Mapped[str] = mapped_column(String(2))
    phone: Mapped[str | None] = mapped_column(String(50))
    website: Mapped[str | None] = mapped_column(String(500))
    domain: Mapped[str | None] = mapped_column(String(253))
    categories: Mapped[str] = mapped_column(String(1000), server_default="")
    refreshed_on: Mapped[date | None]


class PlaceDataset(Base):
    """Which release of the directory is loaded for each country."""

    __tablename__ = "place_datasets"

    country_code: Mapped[str] = mapped_column(String(2), primary_key=True)
    release: Mapped[date]
    place_count: Mapped[int]
    loaded_at: Mapped[datetime] = mapped_column(server_default=func.now())
