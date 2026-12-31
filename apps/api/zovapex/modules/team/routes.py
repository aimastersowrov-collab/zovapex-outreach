from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select

from zovapex.core import ratelimit
from zovapex.core.deps import ClientIp, CurrentIdentity, Db, Tenant, get_tenant, require
from zovapex.core.permissions import Permission, Role
from zovapex.models import Invitation, Membership, Organization, User
from zovapex.modules.auth.schemas import Email, TokenIn
from zovapex.modules.team import service

router = APIRouter(tags=["team"])

Reader = Annotated[Tenant, Depends(require(Permission.MEMBERS_READ))]
Manager = Annotated[Tenant, Depends(require(Permission.MEMBERS_MANAGE))]


class MemberOut(BaseModel):
    id: UUID
    user_id: UUID
    full_name: str
    email: str
    role: Role
    joined_at: datetime


class RoleIn(BaseModel):
    role: Role


class InvitationIn(BaseModel):
    email: Email
    role: Role


class InvitationOut(BaseModel):
    id: UUID
    email: str
    role: Role
    expires_at: datetime
    expired: bool


class InvitationCreatedOut(InvitationOut):
    email_queued: bool


class InvitationPreviewOut(BaseModel):
    organization_name: str
    email: str
    role: Role
    account_exists: bool


class AcceptedOut(BaseModel):
    organization_id: UUID


@router.get("/members")
def list_members(tenant: Reader) -> list[MemberOut]:
    rows = tenant.db.execute(
        select(Membership, User)
        .join(User, User.id == Membership.user_id)
        .where(Membership.organization_id == tenant.organization_id)
        .order_by(User.full_name, User.id)
    )
    return [
        MemberOut(
            id=m.id,
            user_id=u.id,
            full_name=u.full_name,
            email=u.email,
            role=Role(m.role),
            joined_at=m.created_at,
        )
        for m, u in rows
    ]


@router.patch("/members/{membership_id}", status_code=204)
def change_role(membership_id: UUID, data: RoleIn, tenant: Manager) -> None:
    service.change_role(tenant, membership_id, data.role)
    tenant.db.commit()


@router.delete("/members/{membership_id}", status_code=204)
def remove_member(membership_id: UUID, tenant: Annotated[Tenant, Depends(get_tenant)]) -> None:
    """Remove a member. Anyone may remove themselves, which is leaving the workspace."""
    service.remove_member(tenant, membership_id, can_manage=tenant.can(Permission.MEMBERS_MANAGE))
    tenant.db.commit()


@router.get("/invitations")
def list_invitations(tenant: Manager) -> list[InvitationOut]:
    rows = tenant.db.execute(
        select(Invitation, Invitation.expires_at <= func.now())
        .where(
            Invitation.organization_id == tenant.organization_id,
            Invitation.accepted_at.is_(None),
            Invitation.revoked_at.is_(None),
        )
        .order_by(Invitation.created_at.desc())
    )
    return [
        InvitationOut(
            id=i.id, email=i.email, role=Role(i.role), expires_at=i.expires_at, expired=expired
        )
        for i, expired in rows
    ]


@router.post("/invitations", status_code=201)
def invite(data: InvitationIn, tenant: Manager) -> InvitationCreatedOut:
    ratelimit.enforce("invite", str(tenant.organization_id), limit=50, window_seconds=86400)
    invitation, token = service.create_invitation(tenant, data.email, data.role)
    name = tenant.db.scalars(
        select(Organization.name).where(Organization.id == tenant.organization_id)
    ).one()
    tenant.db.commit()
    queued = service.send_invitation_mail(
        invitation, token, organization_name=name, inviter=tenant.user
    )
    return InvitationCreatedOut(
        id=invitation.id,
        email=invitation.email,
        role=Role(invitation.role),
        expires_at=invitation.expires_at,
        expired=False,
        email_queued=queued,
    )


@router.delete("/invitations/{invitation_id}", status_code=204)
def revoke_invitation(invitation_id: UUID, tenant: Manager) -> None:
    service.revoke_invitation(tenant, invitation_id)
    tenant.db.commit()


# The token is a secret, so it is sent in a body and never appears in a logged URL.
@router.post("/invitations/preview")
def preview_invitation(data: TokenIn, db: Db, ip: ClientIp) -> InvitationPreviewOut:
    ratelimit.enforce("token", ip, limit=30, window_seconds=300)
    invitation = service.find_invitation(db, data.token, lock=True)
    name = db.scalars(
        select(Organization.name).where(Organization.id == invitation.organization_id)
    ).one()
    exists = db.scalar(select(User.id).where(User.email == invitation.email)) is not None
    return InvitationPreviewOut(
        organization_name=name,
        email=invitation.email,
        role=Role(invitation.role),
        account_exists=exists,
    )


@router.post("/invitations/accept")
def accept_invitation(data: TokenIn, identity: CurrentIdentity) -> AcceptedOut:
    ratelimit.enforce("token", identity.ip, limit=30, window_seconds=300)
    organization_id = service.accept_invitation(identity.db, data.token, identity.user, identity.ip)
    identity.session.active_organization_id = organization_id
    identity.db.commit()
    return AcceptedOut(organization_id=organization_id)
