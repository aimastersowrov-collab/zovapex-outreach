from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, StringConstraints, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from zovapex.core import audit
from zovapex.core.deps import Tenant, require
from zovapex.core.errors import ApiError
from zovapex.core.permissions import Permission
from zovapex.models import Service

router = APIRouter(prefix="/services", tags=["services"])

Reader = Annotated[Tenant, Depends(require(Permission.SERVICES_READ))]
Manager = Annotated[Tenant, Depends(require(Permission.SERVICES_MANAGE))]


def _text(minimum: int, maximum: int) -> StringConstraints:
    return StringConstraints(strip_whitespace=True, min_length=minimum, max_length=maximum)


class ServiceIn(BaseModel):
    name: Annotated[str, _text(2, 120)]
    description: Annotated[str, _text(10, 2000)]
    problems: list[Annotated[str, _text(3, 200)]] = Field(min_length=1, max_length=20)
    ideal_customer: Annotated[str, _text(3, 500)] | None = None
    page_url: HttpUrl | None = None

    @field_validator("page_url")
    @classmethod
    def page_length(cls, value: HttpUrl | None) -> HttpUrl | None:
        if value and len(str(value)) > 500:
            raise ValueError("Use an address under 500 characters.")
        return value


class ArchiveIn(BaseModel):
    archived: bool


class ServiceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    description: str
    problems: list[str]
    ideal_customer: str | None
    page_url: str | None
    archived_at: datetime | None


def _find(tenant: Tenant, service_id: UUID) -> Service:
    service = tenant.db.scalar(
        select(Service).where(
            Service.organization_id == tenant.organization_id, Service.id == service_id
        )
    )
    if service is None:
        raise ApiError(404, "not_found", "This service does not exist.")
    return service


def _save(tenant: Tenant, service: Service, action: str) -> ServiceOut:
    try:
        tenant.db.flush()
    except IntegrityError as error:
        if "uq_services_org_name" not in str(error.orig):
            raise
        message = "You already have a service with this name."
        raise ApiError(409, "duplicate_name", message, {"name": message}) from None
    audit.record(
        tenant.db,
        organization_id=tenant.organization_id,
        actor=tenant.user,
        action=action,
        ip=tenant.ip,
        target_type="service",
        target_id=service.id,
        details={"name": service.name},
    )
    tenant.db.commit()
    return ServiceOut.model_validate(service)


@router.get("")
def list_services(tenant: Reader) -> list[ServiceOut]:
    rows = tenant.db.scalars(
        select(Service)
        .where(Service.organization_id == tenant.organization_id)
        .order_by(Service.archived_at.is_not(None), func.lower(Service.name))
    )
    return [ServiceOut.model_validate(row) for row in rows]


@router.post("", status_code=201)
def create_service(data: ServiceIn, tenant: Manager) -> ServiceOut:
    service = Service(organization_id=tenant.organization_id, **data.model_dump(mode="json"))
    tenant.db.add(service)
    return _save(tenant, service, "service.created")


@router.put("/{service_id}")
def update_service(service_id: UUID, data: ServiceIn, tenant: Manager) -> ServiceOut:
    service = _find(tenant, service_id)
    for name, value in data.model_dump(mode="json").items():
        setattr(service, name, value)
    return _save(tenant, service, "service.updated")


@router.post("/{service_id}/archive")
def archive_service(service_id: UUID, data: ArchiveIn, tenant: Manager) -> ServiceOut:
    """Archived services are kept for past records but are never offered to new leads."""
    service = _find(tenant, service_id)
    service.archived_at = datetime.now(UTC) if data.archived else None
    return _save(tenant, service, "service.archived" if data.archived else "service.restored")
