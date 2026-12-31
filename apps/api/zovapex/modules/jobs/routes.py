from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from zovapex.core.deps import Tenant, require
from zovapex.core.errors import ApiError
from zovapex.core.permissions import Permission
from zovapex.models import AutomationJob
from zovapex.modules.jobs import service
from zovapex.worker.jobs import dispatch

router = APIRouter(prefix="/jobs", tags=["jobs"])

Reader = Annotated[Tenant, Depends(require(Permission.LEADS_READ))]
Writer = Annotated[Tenant, Depends(require(Permission.LEADS_WRITE))]


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    kind: str
    status: str
    title: str
    done: int
    total: int
    result: dict[str, Any]
    error: str | None
    created_at: datetime
    finished_at: datetime | None


@router.get("")
def list_jobs(tenant: Reader) -> list[JobOut]:
    """The 50 most recent jobs."""
    rows = tenant.db.scalars(
        select(AutomationJob)
        .where(AutomationJob.organization_id == tenant.organization_id)
        .order_by(AutomationJob.created_at.desc(), AutomationJob.id.desc())
        .limit(50)
    )
    return [JobOut.model_validate(row) for row in rows]


@router.get("/{job_id}")
def read_job(job_id: UUID, tenant: Reader) -> JobOut:
    job = tenant.db.scalar(
        select(AutomationJob).where(
            AutomationJob.organization_id == tenant.organization_id, AutomationJob.id == job_id
        )
    )
    if job is None:
        raise ApiError(404, "not_found", "This job does not exist.")
    return JobOut.model_validate(job)


@router.post("/{job_id}/{command}")
def control_job(
    job_id: UUID, command: Literal["pause", "resume", "cancel"], tenant: Writer
) -> JobOut:
    job = service.control(tenant, job_id, command)
    tenant.db.commit()
    if command == "resume":
        dispatch(tenant.organization_id, job.id, job.kind)
    return JobOut.model_validate(job)
