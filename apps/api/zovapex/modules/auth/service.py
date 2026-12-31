from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from zovapex.core import audit
from zovapex.core.config import get_settings
from zovapex.core.db import set_context
from zovapex.core.errors import ApiError
from zovapex.core.security import (
    hash_password,
    hash_token,
    new_token,
    password_needs_rehash,
    verify_password,
)
from zovapex.models import AuthSession, AuthToken, Membership, User
from zovapex.modules.auth.schemas import RegisterIn
from zovapex.modules.organizations.service import create_organization
from zovapex.modules.team.service import accept_invitation
from zovapex.worker.tasks import queue_account_mail

Purpose = Literal["verify_email", "reset_password"]
_LIFETIME: dict[Purpose, timedelta] = {
    "verify_email": timedelta(days=3),
    "reset_password": timedelta(hours=1),
}


def check_password_strength(password: str, email: str, field: str = "password") -> None:
    local_part = email.split("@")[0]
    lowered = password.lower()
    if len(set(password)) < 5 or (len(local_part) >= 4 and local_part in lowered):
        message = "Choose something harder to guess, without your email address."
        raise ApiError(422, "weak_password", message, {field: message})


def open_session(
    db: Session, user: User, *, ip: str, user_agent: str | None, organization_id: UUID | None
) -> str:
    token = new_token()
    db.add(
        AuthSession(
            user_id=user.id,
            token_hash=hash_token(token),
            active_organization_id=organization_id,
            ip_address=ip,
            user_agent=(user_agent or "")[:300] or None,
            expires_at=datetime.now(UTC) + timedelta(days=get_settings().session_idle_days),
        )
    )
    return token


def revoke_sessions(db: Session, user_id: UUID, *, except_id: UUID | None = None) -> None:
    query = update(AuthSession).where(
        AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None)
    )
    if except_id:
        query = query.where(AuthSession.id != except_id)
    db.execute(query.values(revoked_at=datetime.now(UTC)))


def register(db: Session, data: RegisterIn, *, ip: str) -> tuple[User, UUID]:
    """Create an account with either a new workspace or an invited one."""
    if (data.organization_name is None) == (data.invitation_token is None):
        raise ApiError(
            422,
            "validation_error",
            "Name your workspace to continue.",
            {"organization_name": "Enter a workspace name."},
        )
    check_password_strength(data.password, data.email)
    user = User(
        id=uuid4(),
        email=data.email,
        full_name=data.full_name,
        password_hash=hash_password(data.password),
    )
    db.add(user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        message = "An account with this email already exists."
        raise ApiError(409, "email_taken", message, {"email": message}) from exc
    if data.invitation_token:
        return user, accept_invitation(db, data.invitation_token, user, ip)
    assert data.organization_name is not None  # noqa: S101 - narrowed above
    return user, create_organization(db, name=data.organization_name, owner=user, ip=ip).id


def authenticate(db: Session, email: str, password: str) -> User:
    user = db.scalar(select(User).where(User.email == email))
    if not verify_password(password, user.password_hash if user else None) or user is None:
        raise ApiError(401, "invalid_credentials", "Email or password is incorrect.")
    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    return user


def default_organization_id(db: Session, user: User) -> UUID | None:
    """The workspace used most recently, if the user still belongs to it, else the first."""
    set_context(db, user_id=user.id)
    member_of = list(
        db.scalars(
            select(Membership.organization_id)
            .where(Membership.user_id == user.id)
            .order_by(Membership.created_at)
        )
    )
    last_used = db.scalar(
        select(AuthSession.active_organization_id)
        .where(AuthSession.user_id == user.id, AuthSession.active_organization_id.in_(member_of))
        .order_by(AuthSession.last_seen_at.desc())
        .limit(1)
    )
    return last_used or (member_of[0] if member_of else None)


def record_in_active_organization(
    db: Session, user: User, organization_id: UUID | None, action: str, ip: str
) -> None:
    if organization_id is None:
        return
    set_context(db, user_id=user.id, organization_id=organization_id)
    audit.record(db, organization_id=organization_id, actor=user, action=action, ip=ip)


def issue_token(db: Session, user: User, purpose: Purpose) -> str:
    """Issue a single-use token and invalidate earlier ones for the same purpose."""
    now = datetime.now(UTC)
    db.execute(
        update(AuthToken)
        .where(
            AuthToken.user_id == user.id,
            AuthToken.purpose == purpose,
            AuthToken.used_at.is_(None),
        )
        .values(used_at=now)
    )
    token = new_token()
    db.add(
        AuthToken(
            user_id=user.id,
            purpose=purpose,
            token_hash=hash_token(token),
            expires_at=now + _LIFETIME[purpose],
        )
    )
    return token


def consume_token(db: Session, token: str, purpose: Purpose) -> User:
    """Atomically mark a token used. Two simultaneous requests cannot both succeed."""
    now = datetime.now(UTC)
    user_id = db.scalar(
        update(AuthToken)
        .where(
            AuthToken.token_hash == hash_token(token),
            AuthToken.purpose == purpose,
            AuthToken.used_at.is_(None),
            AuthToken.expires_at > now,
        )
        .values(used_at=now)
        .returning(AuthToken.user_id)
    )
    user = db.get(User, user_id) if user_id else None
    if user is None:
        raise ApiError(400, "token_invalid", "This link has expired or was already used.")
    return user


# Tokens travel in the URL fragment, which browsers never send to servers or in Referer headers.
def send_verification_mail(user: User, token: str) -> bool:
    link = f"{get_settings().web_origin}/verify-email#token={token}"
    return queue_account_mail(
        user.email,
        "Verify your email for Zovapex",
        f"Hi {user.full_name},\n\nVerify your email address:\n{link}\n\n"
        "The link works for 3 days. If you did not create this account, ignore this email.",
    )


def send_reset_mail(user: User, token: str) -> bool:
    link = f"{get_settings().web_origin}/reset-password#token={token}"
    return queue_account_mail(
        user.email,
        "Reset your Zovapex password",
        f"Hi {user.full_name},\n\nChoose a new password:\n{link}\n\n"
        "The link works for 1 hour. If you did not ask for this, ignore this email; "
        "your password has not changed.",
    )
