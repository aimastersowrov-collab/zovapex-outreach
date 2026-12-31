from datetime import UTC, date, datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator
from sqlalchemy import or_, select, tuple_, update

from zovapex.core import audit, ratelimit
from zovapex.core.deps import Tenant, require
from zovapex.core.errors import ApiError
from zovapex.core.permissions import Permission
from zovapex.models import Lead, LeadSource
from zovapex.modules.jobs.routes import JobOut
from zovapex.modules.jobs.service import create_job
from zovapex.modules.leads import importer
from zovapex.modules.leads.normalize import name_key, normalize_website
from zovapex.modules.leads.service import Candidate, Outcome, Source, add_leads, lock_leads
from zovapex.worker.jobs import dispatch

router = APIRouter(prefix="/leads", tags=["leads"])

Reader = Annotated[Tenant, Depends(require(Permission.LEADS_READ))]
Writer = Annotated[Tenant, Depends(require(Permission.LEADS_WRITE))]
Status = Literal["new", "qualified", "not_a_fit"]
CountryCode = Annotated[str, Field(pattern="^[A-Z]{2}$")]
MAX_FILE_CHARACTERS = 4_000_000


def _text(maximum: int) -> StringConstraints:
    return StringConstraints(strip_whitespace=True, min_length=1, max_length=maximum)


class LeadFields(BaseModel):
    website_url: str | None = None
    phone: Annotated[str, _text(50)] | None = None
    address: Annotated[str, _text(300)] | None = None
    locality: Annotated[str, _text(120)] | None = None
    region: Annotated[str, _text(120)] | None = None
    postcode: Annotated[str, _text(20)] | None = None
    country_code: CountryCode | None = None
    category: Annotated[str, _text(200)] | None = None

    @field_validator("website_url")
    @classmethod
    def usable_website(cls, value: str | None) -> str | None:
        return normalize_website(value)[0] if value and value.strip() else None


class LeadIn(LeadFields):
    name: Annotated[str, _text(200)]


class LeadUpdateIn(LeadFields):
    """Omitted fields are left unchanged; null clears an optional field."""

    name: Annotated[str, _text(200)] = ""
    status: Status = "new"
    notes: Annotated[str, _text(5000)] | None = None


class BulkStatusIn(BaseModel):
    lead_ids: list[UUID] = Field(min_length=1, max_length=100)
    status: Status


class LeadOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    website_url: str | None
    domain: str | None
    phone: str | None
    address: str | None
    locality: str | None
    region: str | None
    postcode: str | None
    country_code: str | None
    category: str | None
    status: Status
    notes: str | None
    created_at: datetime
    updated_at: datetime


class SourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    provider: str
    reference: str
    source_url: str | None
    source_date: date | None
    confidence: str | None
    confidence_reasons: list[str]
    record: dict[str, Any]
    collected_at: datetime


class LeadDetailOut(LeadOut):
    sources: list[SourceOut]


class LeadPage(BaseModel):
    items: list[LeadOut]
    next_cursor: UUID | None


class ImportFileIn(BaseModel):
    filename: Annotated[str, _text(200)]
    content: str = Field(min_length=1, max_length=MAX_FILE_CHARACTERS)

    @field_validator("content")
    @classmethod
    def is_text(cls, value: str) -> str:
        if "\x00" in value:
            raise ValueError("This is not a CSV file. In your spreadsheet app, export it as CSV.")
        return value


class ImportIn(ImportFileIn):
    # Field name -> column position.
    mapping: dict[str, Annotated[int, Field(ge=0, le=1000)]]
    default_country: CountryCode | None = None

    @field_validator("mapping")
    @classmethod
    def usable_mapping(cls, value: dict[str, int]) -> dict[str, int]:
        if unknown := set(value) - set(importer.FIELDS):
            raise ValueError(f"Unknown fields: {', '.join(sorted(unknown))}.")
        if "name" not in value:
            raise ValueError("Choose the column that holds the business name.")
        return value


class ImportPreviewOut(BaseModel):
    headers: list[str]
    row_count: int
    sample: list[list[str]]
    mapping: dict[str, int]


def _find(tenant: Tenant, lead_id: UUID) -> Lead:
    lead = tenant.db.scalar(
        select(Lead).where(
            Lead.organization_id == tenant.organization_id,
            Lead.id == lead_id,
            Lead.deleted_at.is_(None),
        )
    )
    if lead is None:
        raise ApiError(404, "not_found", "This lead does not exist.")
    return lead


def _record(tenant: Tenant, action: str, lead: Lead | None, details: dict[str, Any]) -> None:
    audit.record(
        tenant.db,
        organization_id=tenant.organization_id,
        actor=tenant.user,
        action=action,
        ip=tenant.ip,
        target_type="lead",
        target_id=lead.id if lead else None,
        details=details,
    )


@router.get("")
def list_leads(
    tenant: Reader,
    q: Annotated[str, Query(max_length=200)] = "",
    status: Status | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    cursor: UUID | None = None,
) -> LeadPage:
    query = select(Lead).where(
        Lead.organization_id == tenant.organization_id, Lead.deleted_at.is_(None)
    )
    if q.strip():
        term = q.strip()
        query = query.where(
            or_(
                *(
                    column.icontains(term, autoescape=True)
                    for column in (Lead.name, Lead.domain, Lead.locality, Lead.category)
                )
            )
        )
    if status:
        query = query.where(Lead.status == status)
    if cursor:
        after = (
            select(Lead.created_at, Lead.id)
            .where(Lead.id == cursor, Lead.organization_id == tenant.organization_id)
            .subquery()
        )
        query = query.where(
            tuple_(Lead.created_at, Lead.id)
            < select(after.c.created_at, after.c.id).scalar_subquery()
        )
    rows = list(
        tenant.db.scalars(query.order_by(Lead.created_at.desc(), Lead.id.desc()).limit(limit + 1))
    )
    page = rows[:limit]
    return LeadPage(
        items=[LeadOut.model_validate(row) for row in page],
        next_cursor=page[-1].id if len(rows) > limit else None,
    )


@router.post("", status_code=201)
def create_lead(data: LeadIn, tenant: Writer) -> LeadOut:
    values = data.model_dump()
    website = values.pop("website_url")
    domain = normalize_website(website)[1] if website else None
    candidate = Candidate(
        **values,
        website_url=website,
        domain=domain,
        source=Source(
            provider="manual",
            reference=f"Added by {tenant.user.email}",
            record=data.model_dump(exclude_none=True),
        ),
    )
    # A person adding a business by hand may bring back one that was deleted.
    [(outcome, lead)] = add_leads(
        tenant.db, tenant.organization_id, [candidate], respect_deleted=False
    )
    if outcome is Outcome.DUPLICATE:
        name = lead.name
        tenant.db.rollback()
        raise ApiError(409, "duplicate_lead", f"{name} is already in your leads.")
    _record(tenant, "lead.created", lead, {"name": lead.name})
    tenant.db.commit()
    return LeadOut.model_validate(lead)


@router.post("/status", status_code=204)
def set_status(data: BulkStatusIn, tenant: Writer) -> None:
    changed = tenant.db.scalars(
        update(Lead)
        .where(
            Lead.organization_id == tenant.organization_id,
            Lead.id.in_(data.lead_ids),
            Lead.deleted_at.is_(None),
            Lead.status != data.status,
        )
        .values(status=data.status)
        .returning(Lead.id)
    ).all()
    if changed:
        _record(tenant, "lead.status_changed", None, {"count": len(changed), "to": data.status})
    tenant.db.commit()


@router.post("/imports/preview")
def preview_import(data: ImportFileIn, tenant: Writer) -> ImportPreviewOut:
    """Read a file without storing it, and suggest which column is which."""
    ratelimit.enforce("import", str(tenant.organization_id), limit=60, window_seconds=300)
    table = _parse(data.content)
    return ImportPreviewOut(
        headers=table.headers,
        row_count=len(table.rows),
        sample=[[cell[:100] for cell in cells] for _, cells in table.rows[:5]],
        mapping=importer.suggest_mapping(table.headers),
    )


@router.post("/imports", status_code=201)
def start_import(data: ImportIn, tenant: Writer) -> JobOut:
    ratelimit.enforce("import", str(tenant.organization_id), limit=60, window_seconds=300)
    table = _parse(data.content)
    if max(data.mapping.values()) >= len(table.headers):
        message = "This file does not have that many columns."
        raise ApiError(422, "validation_error", message, {"mapping": message})
    job = create_job(
        tenant,
        kind="lead_import",
        title=f"Import {data.filename}",
        payload=data.model_dump(),
        total=len(table.rows),
    )
    tenant.db.commit()
    dispatch(tenant.organization_id, job.id, job.kind)
    return JobOut.model_validate(job)


def _parse(content: str) -> importer.Table:
    try:
        return importer.parse(content)
    except importer.CsvError as error:
        raise ApiError(422, "unreadable_file", str(error), {"content": str(error)}) from None


@router.get("/{lead_id}")
def read_lead(lead_id: UUID, tenant: Reader) -> LeadDetailOut:
    return _detail(tenant, _find(tenant, lead_id))


def _detail(tenant: Tenant, lead: Lead) -> LeadDetailOut:
    sources = tenant.db.scalars(
        select(LeadSource)
        .where(LeadSource.organization_id == tenant.organization_id, LeadSource.lead_id == lead.id)
        .order_by(LeadSource.collected_at, LeadSource.id)
    )
    return LeadDetailOut(
        **LeadOut.model_validate(lead).model_dump(),
        sources=[SourceOut.model_validate(source) for source in sources],
    )


@router.patch("/{lead_id}")
def update_lead(lead_id: UUID, data: LeadUpdateIn, tenant: Writer) -> LeadDetailOut:
    lock_leads(tenant.db, tenant.organization_id)
    lead = _find(tenant, lead_id)
    values = data.model_dump(exclude_unset=True)
    if "website_url" in values:
        website = values["website_url"]
        values["domain"] = normalize_website(website)[1] if website else None
        if values["domain"]:
            _refuse_taken_domain(tenant, lead, values["domain"])
    changed = [name for name, value in values.items() if getattr(lead, name) != value]
    for name in changed:
        setattr(lead, name, values[name])
    if "name" in changed:
        lead.name_key = name_key(lead.name)
    if changed:
        fields = [name for name in changed if name != "domain"]
        _record(tenant, "lead.updated", lead, {"name": lead.name, "fields": fields})
    tenant.db.commit()
    tenant.db.refresh(lead)
    return _detail(tenant, lead)


def _refuse_taken_domain(tenant: Tenant, lead: Lead, domain: str) -> None:
    other = tenant.db.scalar(
        select(Lead.name).where(
            Lead.organization_id == tenant.organization_id,
            Lead.domain == domain,
            Lead.id != lead.id,
            Lead.deleted_at.is_(None),
        )
    )
    if other:
        message = f"{other} already has this website."
        raise ApiError(409, "duplicate_lead", message, {"website_url": message})


@router.delete("/{lead_id}", status_code=204)
def delete_lead(lead_id: UUID, tenant: Writer) -> None:
    """Hide a lead. It is remembered so that imports and searches do not add it again."""
    lead = _find(tenant, lead_id)
    lead.deleted_at = datetime.now(UTC)
    _record(tenant, "lead.deleted", lead, {"name": lead.name})
    tenant.db.commit()
