"""Website research: reports, visited pages and findings."""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


ORG = "NULLIF(current_setting('app.organization_id', true), '')::uuid"
TENANT_TABLES = ("research_reports", "research_pages", "research_findings")

SECURITY = (
    "".join(
        f"""
ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
ALTER TABLE {table} FORCE ROW LEVEL SECURITY;
CREATE POLICY {table}_tenant ON {table}
    USING (organization_id = {ORG}) WITH CHECK (organization_id = {ORG});
"""
        for table in TENANT_TABLES
    )
    + """
GRANT SELECT, INSERT, UPDATE ON research_reports TO zovapex_app;
-- What was seen, and what was concluded from it, is written once.
GRANT SELECT, INSERT ON research_pages, research_findings TO zovapex_app;
"""
)


def upgrade() -> None:
    op.create_unique_constraint(
        op.f("uq_automation_jobs_organization_id_id"), "automation_jobs", ["organization_id", "id"]
    )
    op.create_table(
        "research_reports",
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("lead_id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("requested_url", sa.String(length=500), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="collecting", nullable=False),
        sa.Column("problem_code", sa.String(length=20), nullable=True),
        sa.Column("problem_message", sa.String(length=300), nullable=True),
        sa.Column(
            "site",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "status IN ('collecting', 'complete', 'unreadable')",
            name=op.f("ck_research_reports_status_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "job_id"],
            ["automation_jobs.organization_id", "automation_jobs.id"],
            name="fk_research_reports_job",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "lead_id"],
            ["leads.organization_id", "leads.id"],
            name="fk_research_reports_lead",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_research_reports_organization_id_organizations"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_research_reports")),
        sa.UniqueConstraint(
            "organization_id", "id", name=op.f("uq_research_reports_organization_id_id")
        ),
    )
    op.create_index(
        "ix_research_reports_org_lead",
        "research_reports",
        ["organization_id", "lead_id", "created_at"],
        unique=False,
    )
    op.create_table(
        "research_findings",
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("report_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("category", sa.String(length=20), nullable=False),
        sa.Column("outcome", sa.String(length=20), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("explanation", sa.String(length=600), nullable=False),
        sa.Column("importance", sa.Integer(), nullable=False),
        sa.Column("confidence", sa.Integer(), nullable=True),
        sa.Column("confidence_reason", sa.String(length=300), nullable=True),
        sa.Column(
            "evidence",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'[]'::jsonb"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.CheckConstraint(
            "outcome = 'not_tested' OR (jsonb_array_length(evidence) > 0 "
            "AND confidence BETWEEN 1 AND 100)",
            name=op.f("ck_research_findings_claims_have_evidence"),
        ),
        sa.CheckConstraint(
            "outcome IN ('problem', 'passed', 'not_tested')",
            name=op.f("ck_research_findings_outcome_valid"),
        ),
        sa.ForeignKeyConstraint(
            ["organization_id", "report_id"],
            ["research_reports.organization_id", "research_reports.id"],
            name="fk_research_findings_report",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_research_findings_organization_id_organizations"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_research_findings")),
        sa.UniqueConstraint(
            "organization_id",
            "report_id",
            "code",
            name=op.f("uq_research_findings_organization_id_report_id_code"),
        ),
    )
    op.create_table(
        "research_pages",
        sa.Column("organization_id", sa.Uuid(), nullable=False),
        sa.Column("report_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("url", sa.String(length=2000), nullable=False),
        sa.Column("problem_code", sa.String(length=20), nullable=True),
        sa.Column("problem_message", sa.String(length=300), nullable=True),
        sa.Column("record", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("phone_image_key", sa.String(length=200), nullable=True),
        sa.Column("desktop_image_key", sa.String(length=200), nullable=True),
        sa.Column(
            "visited_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("clock_timestamp()"),
            nullable=False,
        ),
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(
            ["organization_id", "report_id"],
            ["research_reports.organization_id", "research_reports.id"],
            name="fk_research_pages_report",
        ),
        sa.ForeignKeyConstraint(
            ["organization_id"],
            ["organizations.id"],
            name=op.f("fk_research_pages_organization_id_organizations"),
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_research_pages")),
    )
    op.create_index(
        "ix_research_pages_org_report",
        "research_pages",
        ["organization_id", "report_id", "position"],
        unique=False,
    )
    op.execute(SECURITY)


def downgrade() -> None:
    op.drop_index("ix_research_pages_org_report", table_name="research_pages")
    op.drop_table("research_pages")
    op.drop_table("research_findings")
    op.drop_index("ix_research_reports_org_lead", table_name="research_reports")
    op.drop_table("research_reports")
    op.drop_constraint(
        op.f("uq_automation_jobs_organization_id_id"), "automation_jobs", type_="unique"
    )
