from dataclasses import asdict
from datetime import date
from typing import Annotated, Self
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, StringConstraints, model_validator

from zovapex.core import ratelimit
from zovapex.core.deps import Tenant, require
from zovapex.core.errors import ApiError
from zovapex.core.permissions import Permission
from zovapex.modules.discovery.providers import PROVIDERS, Criteria, DiscoveryProvider
from zovapex.modules.jobs.routes import JobOut
from zovapex.modules.jobs.service import create_job
from zovapex.modules.leads.service import find_matches
from zovapex.worker.jobs import dispatch

router = APIRouter(prefix="/discovery", tags=["discovery"])

Reader = Annotated[Tenant, Depends(require(Permission.LEADS_READ))]
Writer = Annotated[Tenant, Depends(require(Permission.LEADS_WRITE))]
Place = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]

COUNT_LIMIT = 1000


class CoverageOut(BaseModel):
    country_code: str
    as_of: date
    business_count: int


class ProviderOut(BaseModel):
    name: str
    label: str
    licence: str
    coverage: list[CoverageOut]


class SearchIn(BaseModel):
    provider: str
    country_code: str = Field(pattern="^[A-Z]{2}$")
    keyword: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]
    locality: Place | None = None
    region: Place | None = None
    website_required: bool = True

    @model_validator(mode="after")
    def somewhere(self) -> Self:
        if not self.locality and not self.region:
            raise ValueError("Enter a city or a state.")
        return self

    def criteria(self) -> Criteria:
        return Criteria(**self.model_dump(exclude={"provider", "max_leads"}))


class DiscoveryIn(SearchIn):
    max_leads: int = Field(ge=1, le=500)


class MatchOut(BaseModel):
    name: str
    website_url: str | None
    locality: str | None
    category: str | None
    source_url: str | None
    source_date: date | None
    confidence: str | None
    confidence_reasons: list[str]
    existing_lead_id: UUID | None


class PreviewOut(BaseModel):
    count: int
    # The real number is higher than ``count``.
    more: bool
    sample: list[MatchOut]


def _provider(db_tenant: Tenant, data: SearchIn) -> DiscoveryProvider:
    provider = PROVIDERS.get(data.provider)
    if provider is None:
        raise ApiError(404, "not_found", "This source does not exist.")
    if data.country_code not in {c.country_code for c in provider.coverage(db_tenant.db)}:
        raise ApiError(
            409, "country_not_loaded", f"{provider.label} is not loaded for this country."
        )
    return provider


@router.get("/providers")
def list_providers(tenant: Reader) -> list[ProviderOut]:
    return [
        ProviderOut(
            name=p.name,
            label=p.label,
            licence=p.licence,
            coverage=[CoverageOut(**asdict(c)) for c in p.coverage(tenant.db)],
        )
        for p in PROVIDERS.values()
    ]


@router.post("/preview")
def preview(data: SearchIn, tenant: Writer) -> PreviewOut:
    ratelimit.enforce("discovery", str(tenant.organization_id), limit=60, window_seconds=300)
    provider = _provider(tenant, data)
    criteria = data.criteria()
    count = provider.count(tenant.db, criteria, limit=COUNT_LIMIT + 1)
    found = [item.candidate for item in provider.search(tenant.db, criteria, after=None, limit=10)]
    matches = find_matches(tenant.db, tenant.organization_id, found, deleted=False)
    return PreviewOut(
        count=min(count, COUNT_LIMIT),
        more=count > COUNT_LIMIT,
        sample=[
            MatchOut(
                name=c.name,
                website_url=c.website_url,
                locality=c.locality,
                category=c.category,
                source_url=c.source.source_url,
                source_date=c.source.source_date,
                confidence=c.source.confidence,
                confidence_reasons=c.source.confidence_reasons,
                existing_lead_id=matches[index].id if index in matches else None,
            )
            for index, c in enumerate(found)
        ],
    )


@router.post("/jobs", status_code=201)
def start(data: DiscoveryIn, tenant: Writer) -> JobOut:
    provider = _provider(tenant, data)
    place = ", ".join(filter(None, (data.locality, data.region, data.country_code)))
    job = create_job(
        tenant,
        kind="lead_discovery",
        title=f"Find “{data.keyword}” in {place}",
        payload={"provider": provider.name, "criteria": asdict(data.criteria())},
        total=data.max_leads,
    )
    tenant.db.commit()
    dispatch(tenant.organization_id, job.id, job.kind)
    return JobOut.model_validate(job)
