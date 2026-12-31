from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Request, Response
from sqlalchemy import select

from zovapex.core import ratelimit
from zovapex.core.config import get_settings
from zovapex.core.deps import ClientIp, CurrentIdentity, Db, Identity
from zovapex.core.errors import ApiError
from zovapex.core.permissions import ROLE_PERMISSIONS, Role
from zovapex.core.security import hash_password, verify_password
from zovapex.models import AuthSession, Membership, Organization, User
from zovapex.modules.auth import service
from zovapex.modules.auth.schemas import (
    ChangePasswordIn,
    ForgotPasswordIn,
    LoginIn,
    MembershipOut,
    MeOut,
    RegisterIn,
    ResetPasswordIn,
    SessionOut,
    TokenIn,
    UpdateProfileIn,
    UserOut,
)

router = APIRouter(tags=["auth"])


def set_session_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        settings.session_cookie_name,
        token,
        max_age=settings.session_absolute_days * 86400,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        path="/",
    )


@router.post("/auth/register", status_code=201)
def register(data: RegisterIn, request: Request, response: Response, db: Db, ip: ClientIp) -> None:
    ratelimit.enforce("register", ip, limit=10, window_seconds=3600)
    user, organization_id = service.register(db, data, ip=ip)
    session_token = service.open_session(
        db,
        user,
        ip=ip,
        user_agent=request.headers.get("user-agent"),
        organization_id=organization_id,
    )
    verification = None if user.email_verified_at else service.issue_token(db, user, "verify_email")
    db.commit()
    if verification:
        service.send_verification_mail(user, verification)
    set_session_cookie(response, session_token)


@router.post("/auth/login", status_code=204)
def login(data: LoginIn, request: Request, response: Response, db: Db, ip: ClientIp) -> None:
    ratelimit.enforce("login-ip", ip, limit=30, window_seconds=300)
    ratelimit.enforce("login-account", data.email, limit=10, window_seconds=900)
    user = service.authenticate(db, data.email, data.password)
    organization_id = service.default_organization_id(db, user)
    token = service.open_session(
        db,
        user,
        ip=ip,
        user_agent=request.headers.get("user-agent"),
        organization_id=organization_id,
    )
    service.record_in_active_organization(db, user, organization_id, "auth.signed_in", ip)
    db.commit()
    set_session_cookie(response, token)


@router.post("/auth/logout", status_code=204)
def logout(response: Response, identity: CurrentIdentity) -> None:
    identity.session.revoked_at = datetime.now(UTC)
    identity.db.commit()
    settings = get_settings()
    response.delete_cookie(
        settings.session_cookie_name,
        path="/",
        secure=settings.cookie_secure,
        httponly=True,
        samesite="lax",
    )


@router.post("/auth/verify-email", status_code=204)
def verify_email(data: TokenIn, db: Db, ip: ClientIp) -> None:
    ratelimit.enforce("token", ip, limit=30, window_seconds=300)
    user = service.consume_token(db, data.token, "verify_email")
    user.email_verified_at = user.email_verified_at or datetime.now(UTC)
    db.commit()


@router.post("/auth/resend-verification", status_code=204)
def resend_verification(identity: CurrentIdentity) -> None:
    if identity.user.email_verified_at:
        return
    ratelimit.enforce("resend", str(identity.user.id), limit=5, window_seconds=3600)
    token = service.issue_token(identity.db, identity.user, "verify_email")
    identity.db.commit()
    if not service.send_verification_mail(identity.user, token):
        raise ApiError(503, "mail_unavailable", "We could not send the email. Try again shortly.")


@router.post("/auth/forgot-password", status_code=204)
def forgot_password(data: ForgotPasswordIn, db: Db, ip: ClientIp) -> None:
    """Always succeeds, so it cannot be used to find out who has an account."""
    ratelimit.enforce("forgot-ip", ip, limit=10, window_seconds=3600)
    ratelimit.enforce("forgot-account", data.email, limit=5, window_seconds=3600)
    user = db.scalar(select(User).where(User.email == data.email))
    if user is None:
        return
    token = service.issue_token(db, user, "reset_password")
    db.commit()
    service.send_reset_mail(user, token)


@router.post("/auth/reset-password", status_code=204)
def reset_password(data: ResetPasswordIn, db: Db, ip: ClientIp) -> None:
    ratelimit.enforce("token", ip, limit=30, window_seconds=300)
    user = service.consume_token(db, data.token, "reset_password")
    # Raising here rolls back, so the link stays usable after a weak-password error.
    service.check_password_strength(data.password, user.email)
    user.password_hash = hash_password(data.password)
    user.email_verified_at = user.email_verified_at or datetime.now(UTC)
    service.revoke_sessions(db, user.id)
    service.record_in_active_organization(
        db, user, service.default_organization_id(db, user), "auth.password_reset", ip
    )
    db.commit()


def user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        email_verified=user.email_verified_at is not None,
    )


@router.get("/me")
def me(identity: CurrentIdentity) -> MeOut:
    rows = identity.db.execute(
        select(Membership.organization_id, Membership.role, Organization.name)
        .join(Organization, Organization.id == Membership.organization_id)
        .where(Membership.user_id == identity.user.id)
        .order_by(Organization.name)
    ).all()
    organizations = [
        MembershipOut(organization_id=row.organization_id, name=row.name, role=Role(row.role))
        for row in rows
    ]
    active = next(
        (o for o in organizations if o.organization_id == identity.session.active_organization_id),
        None,
    )
    return MeOut(
        user=user_out(identity.user),
        organizations=organizations,
        active_organization_id=active.organization_id if active else None,
        role=active.role if active else None,
        permissions=sorted(ROLE_PERMISSIONS[active.role]) if active else [],
    )


@router.patch("/me")
def update_profile(data: UpdateProfileIn, identity: CurrentIdentity) -> UserOut:
    identity.user.full_name = data.full_name
    identity.db.commit()
    return user_out(identity.user)


@router.post("/me/password", status_code=204)
def change_password(data: ChangePasswordIn, identity: CurrentIdentity) -> None:
    user = identity.user
    ratelimit.enforce("change-password", str(user.id), limit=10, window_seconds=900)
    if not verify_password(data.current_password, user.password_hash):
        message = "Your current password is incorrect."
        raise ApiError(400, "invalid_credentials", message, {"current_password": message})
    service.check_password_strength(data.new_password, user.email, "new_password")
    user.password_hash = hash_password(data.new_password)
    service.revoke_sessions(identity.db, user.id, except_id=identity.session.id)
    _audit_if_member(identity, "auth.password_changed")
    identity.db.commit()


def _audit_if_member(identity: Identity, action: str) -> None:
    organization_id = identity.db.scalar(
        select(Membership.organization_id).where(
            Membership.user_id == identity.user.id,
            Membership.organization_id == identity.session.active_organization_id,
        )
    )
    service.record_in_active_organization(
        identity.db, identity.user, organization_id, action, identity.ip
    )


@router.get("/me/sessions")
def list_sessions(identity: CurrentIdentity) -> list[SessionOut]:
    sessions = identity.db.scalars(
        select(AuthSession)
        .where(
            AuthSession.user_id == identity.user.id,
            AuthSession.revoked_at.is_(None),
            AuthSession.expires_at > datetime.now(UTC),
        )
        .order_by(AuthSession.last_seen_at.desc())
    )
    return [
        SessionOut(
            id=s.id,
            current=s.id == identity.session.id,
            ip_address=s.ip_address,
            user_agent=s.user_agent,
            created_at=s.created_at,
            last_seen_at=s.last_seen_at,
        )
        for s in sessions
    ]


@router.delete("/me/sessions/{session_id}", status_code=204)
def revoke_session(session_id: UUID, identity: CurrentIdentity) -> None:
    session = identity.db.scalar(
        select(AuthSession).where(
            AuthSession.id == session_id,
            AuthSession.user_id == identity.user.id,
            AuthSession.revoked_at.is_(None),
        )
    )
    if session is None:
        raise ApiError(404, "not_found", "That session has already ended.")
    session.revoked_at = datetime.now(UTC)
    identity.db.commit()
