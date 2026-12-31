from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select, tuple_
from sqlalchemy.orm import Session

from zovapex.core.deps import Tenant, require
from zovapex.core.permissions import Permission
from zovapex.models import AuditLog

router = APIRouter(prefix="/audit-logs", tags=["audit"])


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    actor_email: str | None
    action: str
    target_type: str | None
    target_id: UUID | None
    details: dict[str, Any]
    ip_address: str | None
    created_at: datetime


class AuditLogPage(BaseModel):
    items: list[AuditLogOut]
    next_cursor: UUID | None


def read_page(
    db: Session, organization_id: UUID, *, limit: int, cursor: UUID | None = None
) -> AuditLogPage:
    query = select(AuditLog).where(AuditLog.organization_id == organization_id)
    if cursor:
        after = (
            select(AuditLog.created_at, AuditLog.id)
            .where(AuditLog.id == cursor, AuditLog.organization_id == organization_id)
            .subquery()
        )
        query = query.where(
            tuple_(AuditLog.created_at, AuditLog.id)
            < select(after.c.created_at, after.c.id).scalar_subquery()
        )
    rows = list(
        db.scalars(query.order_by(AuditLog.created_at.desc(), AuditLog.id.desc()).limit(limit + 1))
    )
    page = rows[:limit]
    return AuditLogPage(
        items=[AuditLogOut.model_validate(row) for row in page],
        next_cursor=page[-1].id if len(rows) > limit else None,
    )


@router.get("")
def list_audit_logs(
    tenant: Annotated[Tenant, Depends(require(Permission.AUDIT_READ))],
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    cursor: UUID | None = None,
) -> AuditLogPage:
    return read_page(tenant.db, tenant.organization_id, limit=limit, cursor=cursor)
