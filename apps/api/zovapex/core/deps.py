from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID

import structlog
from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from zovapex.core.config import get_settings
from zovapex.core.db import get_db, set_context
from zovapex.core.errors import ApiError
from zovapex.core.permissions import ROLE_PERMISSIONS, Permission, Role
from zovapex.core.ratelimit import client_ip
from zovapex.core.security import hash_token
from zovapex.models import AuthSession, Membership, User

Db = Annotated[Session, Depends(get_db)]
ClientIp = Annotated[str, Depends(client_ip)]


@dataclass(frozen=True)
class Identity:
    """A signed-in user, not yet acting in any organization."""

    db: Session
    user: User
    session: AuthSession
    ip: str


@dataclass(frozen=True)
class Tenant(Identity):
    """A signed-in user acting in an organization they belong to."""

    organization_id: UUID
    role: Role

    def can(self, permission: Permission) -> bool:
        return permission in ROLE_PERMISSIONS[self.role]


def get_identity(request: Request, db: Db, ip: ClientIp) -> Identity:
    settings = get_settings()
    token = request.cookies.get(settings.session_cookie_name)
    row = (
        db.execute(
            select(AuthSession, User)
            .join(User, User.id == AuthSession.user_id)
            .where(AuthSession.token_hash == hash_token(token), AuthSession.revoked_at.is_(None))
        ).one_or_none()
        if token
        else None
    )
    now = datetime.now(UTC)
    if row is None or row.AuthSession.expires_at <= now:
        raise ApiError(401, "unauthenticated", "Sign in to continue.")
    session, user = row.AuthSession, row.User
    if session.last_seen_at < now - timedelta(minutes=5):
        session.last_seen_at = now
        absolute = session.created_at + timedelta(days=settings.session_absolute_days)
        session.expires_at = min(now + timedelta(days=settings.session_idle_days), absolute)
        db.commit()
    set_context(db, user_id=user.id)
    structlog.contextvars.bind_contextvars(user_id=str(user.id))
    return Identity(db=db, user=user, session=session, ip=ip)


CurrentIdentity = Annotated[Identity, Depends(get_identity)]


def get_tenant(request: Request, identity: CurrentIdentity) -> Tenant:
    organization_id = identity.session.active_organization_id
    # Membership is read on every request, so removal and role changes apply immediately.
    role = (
        identity.db.scalar(
            select(Membership.role).where(
                Membership.organization_id == organization_id,
                Membership.user_id == identity.user.id,
            )
        )
        if organization_id
        else None
    )
    if organization_id is None or role is None:
        raise ApiError(403, "no_active_organization", "Choose or create a workspace to continue.")
    # The active workspace is per session. A stale tab must not act on a different workspace.
    expected = request.headers.get("x-organization-id")
    if expected and expected != str(organization_id):
        raise ApiError(
            409, "workspace_changed", "You switched workspace in another tab. Reload this page."
        )
    set_context(identity.db, organization_id=organization_id)
    structlog.contextvars.bind_contextvars(organization_id=str(organization_id))
    return Tenant(
        db=identity.db,
        user=identity.user,
        session=identity.session,
        ip=identity.ip,
        organization_id=organization_id,
        role=Role(role),
    )


def require(permission: Permission) -> Callable[[Tenant], Tenant]:
    def dependency(tenant: Annotated[Tenant, Depends(get_tenant)]) -> Tenant:
        if not tenant.can(permission):
            raise ApiError(403, "permission_denied", "Your role does not allow this action.")
        return tenant

    return dependency
