from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select

from zovapex.core.blobs import get_store
from zovapex.core.deps import Tenant, require
from zovapex.core.errors import ApiError
from zovapex.core.permissions import Permission
from zovapex.models import (
    AutomationJob,
    Lead,
    ResearchFinding,
    ResearchPage,
    ResearchReport,
    Service,
)
from zovapex.modules.jobs.routes import JobOut
from zovapex.modules.jobs.service import ACTIVE, create_job
from zovapex.modules.research import matching
from zovapex.modules.research.provider import get_visitor
from zovapex.worker.jobs import dispatch

router = APIRouter(tags=["research"])

Reader = Annotated[Tenant, Depends(require(Permission.LEADS_READ))]
Writer = Annotated[Tenant, Depends(require(Permission.LEADS_WRITE))]
MAX_LEADS = 25


class ResearchIn(BaseModel):
    lead_ids: list[UUID] = Field(min_length=1, max_length=MAX_LEADS)


class ResearchStartedOut(BaseModel):
    job: JobOut
    # Leads left out because they have no website of their own.
    skipped: int


class ReportSummaryOut(BaseModel):
    id: UUID
    # "stopped" when its job was cancelled or failed before the report was finished.
    status: Literal["collecting", "paused", "complete", "unreadable", "stopped"]
    created_at: datetime
    finished_at: datetime | None
    problem_count: int


class PageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    kind: str
    url: str
    problem_message: str | None
    visited_at: datetime
    has_phone_image: bool
    has_desktop_image: bool


class EvidenceOut(BaseModel):
    url: str
    observed: str


class FindingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    code: str
    category: str
    outcome: str
    title: str
    explanation: str
    importance: int
    confidence: int | None
    confidence_reason: str | None
    evidence: list[EvidenceOut]


class ReasonOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    finding_code: str
    text: str


class SuggestionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    service_id: UUID
    service_name: str
    relevance: int
    reasons: list[ReasonOut]


class SiteSummaryOut(BaseModel):
    title: str | None = None
    description: str | None = None
    heading: str | None = None
    language: str | None = None
    social: dict[str, str] = Field(default_factory=dict)
    redirects: list[str] = Field(default_factory=list)


class ReportOut(ReportSummaryOut):
    lead_id: UUID
    requested_url: str
    final_url: str
    problem_code: str | None
    problem_message: str | None
    site: SiteSummaryOut
    pages: list[PageOut]
    findings: list[FindingOut]
    suggestions: list[SuggestionOut]
    has_services: bool


@router.post("/research", status_code=201)
def start_research(data: ResearchIn, tenant: Writer) -> ResearchStartedOut:
    if get_visitor() is None:
        raise ApiError(
            503, "research_unavailable", "Website research is not set up on this installation."
        )
    wanted = set(data.lead_ids)
    leads = tenant.db.scalars(
        select(Lead)
        .where(
            Lead.organization_id == tenant.organization_id,
            Lead.id.in_(wanted),
            Lead.deleted_at.is_(None),
        )
        .order_by(Lead.created_at, Lead.id)
    ).all()
    if len(leads) != len(wanted):
        raise ApiError(404, "not_found", "One of these leads does not exist any more.")
    usable = [lead for lead in leads if lead.website_url and lead.domain]
    if not usable:
        message = "There is no website to research: a social or shared page does not count."
        raise ApiError(409, "no_website", message)
    _refuse_running(tenant, usable)
    title = usable[0].name if len(usable) == 1 else f"{len(usable)} websites"
    job = create_job(
        tenant,
        kind="website_research",
        title=f"Research {title}",
        payload={"leads": [{"id": str(x.id), "url": x.website_url} for x in usable]},
        total=len(usable),
    )
    tenant.db.commit()
    dispatch(tenant.organization_id, job.id, job.kind)
    return ResearchStartedOut(job=JobOut.model_validate(job), skipped=len(leads) - len(usable))


def _refuse_running(tenant: Tenant, leads: list[Lead]) -> None:
    """Visiting a website twice at the same time helps nobody and annoys its owner."""
    payloads = tenant.db.scalars(
        select(AutomationJob.payload["leads"]).where(
            AutomationJob.organization_id == tenant.organization_id,
            AutomationJob.kind == "website_research",
            AutomationJob.status.in_((*ACTIVE, "paused")),
        )
    )
    waiting = {item["id"] for items in payloads for item in items or []}
    in_progress = {
        str(lead_id)
        for lead_id in tenant.db.scalars(
            select(ResearchReport.lead_id)
            .join(AutomationJob, AutomationJob.id == ResearchReport.job_id)
            .where(
                ResearchReport.organization_id == tenant.organization_id,
                ResearchReport.status == "collecting",
                AutomationJob.status.in_((*ACTIVE, "paused")),
            )
        )
    }
    for lead in leads:
        if str(lead.id) in waiting | in_progress:
            raise ApiError(409, "already_running", f"{lead.name} is already being researched.")


def _status(report: ResearchReport, job_status: str) -> Any:
    if report.status != "collecting" or job_status in ACTIVE:
        return report.status
    return "paused" if job_status == "paused" else "stopped"


@router.get("/leads/{lead_id}/research")
def list_reports(lead_id: UUID, tenant: Reader) -> list[ReportSummaryOut]:
    """The 20 most recent reports about a lead, newest first."""
    problems = (
        select(func.count())
        .where(
            ResearchFinding.organization_id == ResearchReport.organization_id,
            ResearchFinding.report_id == ResearchReport.id,
            ResearchFinding.outcome == "problem",
        )
        .scalar_subquery()
    )
    rows = tenant.db.execute(
        select(ResearchReport, AutomationJob.status, problems)
        .join(AutomationJob, AutomationJob.id == ResearchReport.job_id)
        .join(Lead, Lead.id == ResearchReport.lead_id)
        .where(
            ResearchReport.organization_id == tenant.organization_id,
            ResearchReport.lead_id == lead_id,
            Lead.deleted_at.is_(None),
        )
        .order_by(ResearchReport.created_at.desc(), ResearchReport.id)
        .limit(20)
    )
    return [
        ReportSummaryOut(
            id=report.id,
            status=_status(report, job_status),
            created_at=report.created_at,
            finished_at=report.finished_at,
            problem_count=count,
        )
        for report, job_status, count in rows
    ]


@router.get("/research/{report_id}")
def read_report(report_id: UUID, tenant: Reader) -> ReportOut:
    db, organization_id = tenant.db, tenant.organization_id
    row = db.execute(
        select(ResearchReport, AutomationJob.status)
        .join(AutomationJob, AutomationJob.id == ResearchReport.job_id)
        .join(Lead, Lead.id == ResearchReport.lead_id)
        .where(
            ResearchReport.organization_id == organization_id,
            ResearchReport.id == report_id,
            Lead.deleted_at.is_(None),
        )
    ).one_or_none()
    if row is None:
        raise ApiError(404, "not_found", "This report does not exist.")
    report, job_status = row
    pages = db.scalars(
        select(ResearchPage)
        .where(ResearchPage.organization_id == organization_id, ResearchPage.report_id == report_id)
        .order_by(ResearchPage.position)
    ).all()
    findings = db.scalars(
        select(ResearchFinding)
        .where(
            ResearchFinding.organization_id == organization_id,
            ResearchFinding.report_id == report_id,
        )
        .order_by(
            ResearchFinding.importance.desc(),
            ResearchFinding.confidence.desc().nulls_last(),
            ResearchFinding.code,
        )
    ).all()
    services = db.scalars(
        select(Service).where(
            Service.organization_id == organization_id, Service.archived_at.is_(None)
        )
    ).all()
    return ReportOut(
        id=report.id,
        status=_status(report, job_status),
        created_at=report.created_at,
        finished_at=report.finished_at,
        problem_count=sum(f.outcome == "problem" for f in findings),
        lead_id=report.lead_id,
        requested_url=report.requested_url,
        final_url=report.site.get("url") or report.requested_url,
        problem_code=report.problem_code,
        problem_message=report.problem_message,
        site=SiteSummaryOut.model_validate(report.site),
        pages=[
            PageOut(
                id=page.id,
                kind=page.kind,
                url=page.url,
                problem_message=page.problem_message,
                visited_at=page.visited_at,
                has_phone_image=page.phone_image_key is not None,
                has_desktop_image=page.desktop_image_key is not None,
            )
            for page in pages
        ],
        findings=[FindingOut.model_validate(f) for f in findings],
        suggestions=[
            SuggestionOut.model_validate(s, from_attributes=True)
            for s in matching.suggest(findings, services)
        ],
        has_services=bool(services),
    )


@router.get("/research/pages/{page_id}/{screen}.jpg", response_class=Response)
def read_picture(page_id: UUID, screen: Literal["phone", "desktop"], tenant: Reader) -> Response:
    page = tenant.db.scalar(
        select(ResearchPage)
        .join(ResearchReport, ResearchReport.id == ResearchPage.report_id)
        .join(Lead, Lead.id == ResearchReport.lead_id)
        .where(
            ResearchPage.organization_id == tenant.organization_id,
            ResearchPage.id == page_id,
            Lead.deleted_at.is_(None),
        )
    )
    key = (page.phone_image_key if screen == "phone" else page.desktop_image_key) if page else None
    data = get_store().get(key) if key else None
    if data is None:
        raise ApiError(404, "not_found", "This picture does not exist.")
    return Response(data, media_type="image/jpeg")
