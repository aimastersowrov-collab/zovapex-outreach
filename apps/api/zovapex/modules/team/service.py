from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from zovapex.core import audit
from zovapex.core.config import get_settings
from zovapex.core.db import set_context
from zovapex.core.deps import Tenant
from zovapex.core.errors import ApiError
from zovapex.core.permissions import Role, outranks_or_equals
from zovapex.core.security import hash_token, new_token
from zovapex.models import Invitation, Membership, Organization, User
from zovapex.worker.tasks import queue_account_mail

INVITATION_LIFETIME = timedelta(days=7)


def _require_rank(tenant: Tenant, role: Role) -> None:
    if not outranks_or_equals(tenant.role, role):
        raise ApiError(403, "role_too_high", "You cannot grant or change a role above your own.")


def _lock_membership(tenant: Tenant, membership_id: UUID) -> Membership:
    # Locking the organization serialises role changes, so two owners cannot demote each other
    # at the same moment and leave the workspace without one.
    tenant.db.execute(
        select(Organization.id).where(Organization.id == tenant.organization_id).with_for_update()
    )
    membership = tenant.db.scalar(
        select(Membership)
        .where(Membership.id == membership_id, Membership.organization_id == tenant.organization_id)
        .execution_options(populate_existing=True)
    )
    if membership is None:
        raise ApiError(404, "not_found", "That team member no longer exists.")
    return membership


def _require_other_owner(tenant: Tenant, membership: Membership) -> None:
    others = tenant.db.scalar(
        select(func.count())
        .select_from(Membership)
        .where(
            Membership.organization_id == tenant.organization_id,
            Membership.role == Role.OWNER,
            Membership.id != membership.id,
        )
    )
    if not others:
        raise ApiError(409, "last_owner", "Make someone else an owner first.")


def change_role(tenant: Tenant, membership_id: UUID, role: Role) -> None:
    membership = _lock_membership(tenant, membership_id)
    previous = Role(membership.role)
    if previous == role:
        return
    _require_rank(tenant, previous)
    _require_rank(tenant, role)
    if previous == Role.OWNER:
        _require_other_owner(tenant, membership)
    membership.role = role
    audit.record(
        tenant.db,
        organization_id=tenant.organization_id,
        actor=tenant.user,
        action="member.role_changed",
        ip=tenant.ip,
        target_type="user",
        target_id=membership.user_id,
        details={"from": previous, "to": role},
    )


def remove_member(tenant: Tenant, membership_id: UUID, *, can_manage: bool) -> None:
    membership = _lock_membership(tenant, membership_id)
    leaving = membership.user_id == tenant.user.id
    if not leaving and not can_manage:
        raise ApiError(403, "permission_denied", "Your role does not allow this action.")
    role = Role(membership.role)
    _require_rank(tenant, role)
    if role == Role.OWNER:
        _require_other_owner(tenant, membership)
    audit.record(
        tenant.db,
        organization_id=tenant.organization_id,
        actor=tenant.user,
        action="member.left" if leaving else "member.removed",
        ip=tenant.ip,
        target_type="user",
        target_id=membership.user_id,
        details={"role": role},
    )
    tenant.db.delete(membership)


def create_invitation(tenant: Tenant, email: str, role: Role) -> tuple[Invitation, str]:
    """Create an invitation, replacing any pending one for the same address."""
    if tenant.user.email_verified_at is None:
        raise ApiError(403, "email_unverified", "Verify your email address before inviting others.")
    _require_rank(tenant, role)
    db = tenant.db
    already_member = db.scalar(
        select(Membership.id)
        .join(User, User.id == Membership.user_id)
        .where(Membership.organization_id == tenant.organization_id, User.email == email)
    )
    if already_member:
        raise ApiError(
            409, "already_member", "That person is already on the team.", {"email": "Already added"}
        )
    # Serialises concurrent invitations to the same address.
    db.execute(
        select(Organization.id).where(Organization.id == tenant.organization_id).with_for_update()
    )
    now = datetime.now(UTC)
    for pending in db.scalars(
        select(Invitation).where(
            Invitation.organization_id == tenant.organization_id,
            Invitation.email == email,
            Invitation.accepted_at.is_(None),
            Invitation.revoked_at.is_(None),
        )
    ):
        _require_rank(tenant, Role(pending.role))
        pending.revoked_at = now
    db.flush()
    token = new_token()
    invitation = Invitation(
        organization_id=tenant.organization_id,
        email=email,
        role=role,
        token_hash=hash_token(token),
        invited_by_user_id=tenant.user.id,
        expires_at=now + INVITATION_LIFETIME,
    )
    db.add(invitation)
    db.flush()
    audit.record(
        db,
        organization_id=tenant.organization_id,
        actor=tenant.user,
        action="invitation.created",
        ip=tenant.ip,
        target_type="invitation",
        target_id=invitation.id,
        details={"email": email, "role": role},
    )
    return invitation, token


def send_invitation_mail(
    invitation: Invitation, token: str, *, organization_name: str, inviter: User
) -> bool:
    link = f"{get_settings().web_origin}/invite#token={token}"
    return queue_account_mail(
        invitation.email,
        f"{inviter.full_name} invited you to {organization_name} on Zovapex",
        f"{inviter.full_name} ({inviter.email}) invited you to join {organization_name} "
        f"as {invitation.role}.\n\nAccept the invitation:\n{link}\n\n"
        "The link works for 7 days. If you were not expecting this, ignore this email.",
    )


def revoke_invitation(tenant: Tenant, invitation_id: UUID) -> None:
    invitation = tenant.db.scalar(
        select(Invitation).where(
            Invitation.id == invitation_id,
            Invitation.organization_id == tenant.organization_id,
            Invitation.accepted_at.is_(None),
            Invitation.revoked_at.is_(None),
        )
    )
    if invitation is None:
        raise ApiError(404, "not_found", "That invitation is no longer pending.")
    _require_rank(tenant, Role(invitation.role))
    invitation.revoked_at = datetime.now(UTC)
    audit.record(
        tenant.db,
        organization_id=tenant.organization_id,
        actor=tenant.user,
        action="invitation.revoked",
        ip=tenant.ip,
        target_type="invitation",
        target_id=invitation.id,
        details={"email": invitation.email},
    )


def find_invitation(db: Session, token: str, *, lock: bool = False) -> Invitation:
    """Look up a usable invitation by its secret, before the caller has any tenant context."""
    token_hash = hash_token(token)
    set_context(db, invitation_token_hash=token_hash)
    query = select(Invitation).where(
        Invitation.token_hash == token_hash,
        Invitation.accepted_at.is_(None),
        Invitation.revoked_at.is_(None),
        Invitation.expires_at > func.now(),
    )
    invitation = db.scalar(query)
    if invitation is not None and lock:
        # The update policy needs tenant context; the token has just authorised it.
        set_context(db, organization_id=invitation.organization_id)
        invitation = db.scalar(query.with_for_update().execution_options(populate_existing=True))
    if invitation is None:
        raise ApiError(
            404, "invitation_invalid", "This invitation has expired or was already used."
        )
    return invitation


def accept_invitation(db: Session, token: str, user: User, ip: str) -> UUID:
    invitation = find_invitation(db, token, lock=True)
    if invitation.email != user.email:
        raise ApiError(
            403,
            "invitation_email_mismatch",
            f"This invitation was sent to {invitation.email}. Sign in with that address.",
        )
    set_context(db, user_id=user.id)
    # Holding the secret proves control of the mailbox it was sent to.
    user.email_verified_at = user.email_verified_at or datetime.now(UTC)
    invitation.accepted_at = datetime.now(UTC)
    db.execute(
        insert(Membership)
        .values(organization_id=invitation.organization_id, user_id=user.id, role=invitation.role)
        .on_conflict_do_nothing(index_elements=["organization_id", "user_id"])
    )
    audit.record(
        db,
        organization_id=invitation.organization_id,
        actor=user,
        action="invitation.accepted",
        ip=ip,
        target_type="invitation",
        target_id=invitation.id,
        details={"role": invitation.role},
    )
    db.flush()
    return invitation.organization_id
