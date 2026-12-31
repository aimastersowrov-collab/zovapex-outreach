from typing import Annotated
from uuid import UUID
from zoneinfo import available_timezones

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, HttpUrl, StringConstraints, field_validator
from sqlalchemy import select

from zovapex.core import audit, ratelimit
from zovapex.core.deps import CurrentIdentity, Tenant, require
from zovapex.core.errors import ApiError
from zovapex.core.permissions import Permission
from zovapex.models import Membership, Organization
from zovapex.modules.auth.schemas import Name
from zovapex.modules.organizations.service import create_organization

router = APIRouter(prefix="/organizations", tags=["organizations"])
_TIMEZONES = available_timezones()


class OrganizationCreateIn(BaseModel):
    name: Name


class SwitchIn(BaseModel):
    organization_id: UUID


class OrganizationUpdateIn(BaseModel):
    """Omitted fields are left unchanged; null clears an optional field."""

    name: Name = ""
    country_code: Annotated[str, Field(pattern="^[A-Z]{2}$")] | None = None
    timezone: str = "UTC"
    website_url: HttpUrl | None = None
    postal_address: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=500)]
        | None
    ) = None

    @field_validator("timezone")
    @classmethod
    def known_timezone(cls, value: str) -> str:
        if value not in _TIMEZONES:
            raise ValueError("Unknown time zone.")
        return value

    @field_validator("website_url")
    @classmethod
    def website_length(cls, value: HttpUrl | None) -> HttpUrl | None:
        if value and len(str(value)) > 300:
            raise ValueError("Use an address under 300 characters.")
        return value


class OrganizationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    slug: str
    country_code: str | None
    timezone: str
    website_url: str | None
    postal_address: str | None


@router.post("", status_code=201)
def create(data: OrganizationCreateIn, identity: CurrentIdentity) -> OrganizationOut:
    ratelimit.enforce("create-org", str(identity.user.id), limit=10, window_seconds=86400)
    organization = create_organization(
        identity.db, name=data.name, owner=identity.user, ip=identity.ip
    )
    identity.session.active_organization_id = organization.id
    identity.db.commit()
    return OrganizationOut.model_validate(organization)


@router.post("/switch", status_code=204)
def switch(data: SwitchIn, identity: CurrentIdentity) -> None:
    is_member = identity.db.scalar(
        select(Membership.id).where(
            Membership.organization_id == data.organization_id,
            Membership.user_id == identity.user.id,
        )
    )
    if not is_member:
        raise ApiError(404, "not_found", "You do not belong to that workspace.")
    identity.session.active_organization_id = data.organization_id
    identity.db.commit()


def _current(tenant: Tenant) -> Organization:
    return tenant.db.scalars(
        select(Organization).where(Organization.id == tenant.organization_id)
    ).one()


@router.get("/current")
def read(
    tenant: Annotated[Tenant, Depends(require(Permission.ORGANIZATION_READ))],
) -> OrganizationOut:
    return OrganizationOut.model_validate(_current(tenant))


@router.patch("/current")
def update(
    data: OrganizationUpdateIn,
    tenant: Annotated[Tenant, Depends(require(Permission.ORGANIZATION_UPDATE))],
) -> OrganizationOut:
    organization = _current(tenant)
    values = data.model_dump(mode="json", exclude_unset=True)
    changed = [name for name, value in values.items() if getattr(organization, name) != value]
    for name in changed:
        setattr(organization, name, values[name])
    if changed:
        audit.record(
            tenant.db,
            organization_id=tenant.organization_id,
            actor=tenant.user,
            action="organization.updated",
            ip=tenant.ip,
            target_type="organization",
            target_id=organization.id,
            details={"fields": changed},
        )
    tenant.db.commit()
    return OrganizationOut.model_validate(organization)
