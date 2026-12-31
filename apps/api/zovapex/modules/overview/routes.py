from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select

from zovapex.core.deps import Tenant, require
from zovapex.core.permissions import Permission
from zovapex.models import Invitation, Membership, Organization
from zovapex.modules.audit.routes import AuditLogOut, read_page

router = APIRouter(tags=["overview"])


class SetupOut(BaseModel):
    email_verified: bool
    sender_details_complete: bool
    team_invited: bool


class OverviewOut(BaseModel):
    member_count: int
    pending_invitation_count: int
    setup: SetupOut
    # None when the role may not read the audit log.
    recent_activity: list[AuditLogOut] | None


@router.get("/overview")
def overview(
    tenant: Annotated[Tenant, Depends(require(Permission.ORGANIZATION_READ))],
) -> OverviewOut:
    db, organization_id = tenant.db, tenant.organization_id
    members = db.scalar(
        select(func.count())
        .select_from(Membership)
        .where(Membership.organization_id == organization_id)
    )
    pending = db.scalar(
        select(func.count())
        .select_from(Invitation)
        .where(
            Invitation.organization_id == organization_id,
            Invitation.accepted_at.is_(None),
            Invitation.revoked_at.is_(None),
            Invitation.expires_at > func.now(),
        )
    )
    organization = db.scalars(select(Organization).where(Organization.id == organization_id)).one()
    return OverviewOut(
        member_count=members or 0,
        pending_invitation_count=pending or 0,
        setup=SetupOut(
            email_verified=tenant.user.email_verified_at is not None,
            sender_details_complete=bool(organization.country_code and organization.postal_address),
            team_invited=(members or 0) > 1 or bool(pending),
        ),
        recent_activity=(
            read_page(db, organization_id, limit=8).items
            if tenant.can(Permission.AUDIT_READ)
            else None
        ),
    )
