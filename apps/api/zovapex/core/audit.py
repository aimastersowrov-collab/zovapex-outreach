from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from zovapex.models import AuditLog, User


def record(
    db: Session,
    *,
    organization_id: UUID,
    actor: User | None,
    action: str,
    ip: str | None,
    target_type: str | None = None,
    target_id: UUID | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    """Add an audit entry to the current transaction, so it commits or fails with the action."""
    db.add(
        AuditLog(
            organization_id=organization_id,
            actor_user_id=actor.id if actor else None,
            actor_email=actor.email if actor else None,
            action=action,
            target_type=target_type,
            target_id=target_id,
            details=details or {},
            ip_address=ip,
        )
    )
