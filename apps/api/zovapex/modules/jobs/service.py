"""Background jobs: creation, control, and the step-by-step runner.

A handler does one small step per call. The step's writes and the job's new position commit in
one transaction, so stopping at any moment neither repeats nor loses work.
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import structlog
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session, undefer

from zovapex.core import audit
from zovapex.core.db import session_scope, set_context
from zovapex.core.deps import Tenant
from zovapex.core.errors import ApiError
from zovapex.models import AutomationJob

log = structlog.get_logger()

ACTIVE = ("queued", "running")
MAX_UNFINISHED = 5
MAX_ATTEMPTS = 4
STALE_AFTER = timedelta(minutes=3)

# Does one step inside the caller's transaction. Returns True when the job is complete.
Step = Callable[[Session, AutomationJob], bool]


class JobError(Exception):
    """The job cannot succeed however often it is tried. The message is shown to the user."""


def create_job(
    tenant: Tenant, *, kind: str, title: str, payload: dict[str, Any], total: int
) -> AutomationJob:
    unfinished = tenant.db.scalar(
        select(func.count())
        .select_from(AutomationJob)
        .where(
            AutomationJob.organization_id == tenant.organization_id,
            AutomationJob.status.in_((*ACTIVE, "paused")),
        )
    )
    if (unfinished or 0) >= MAX_UNFINISHED:
        raise ApiError(
            409,
            "too_many_jobs",
            f"This workspace already has {MAX_UNFINISHED} unfinished jobs. "
            "Wait for one to finish, or cancel one.",
        )
    job = AutomationJob(
        organization_id=tenant.organization_id,
        kind=kind,
        title=title[:300],
        payload=payload,
        total=total,
        created_by_user_id=tenant.user.id,
    )
    tenant.db.add(job)
    tenant.db.flush()
    _record(tenant, job, "job.created")
    return job


def _record(tenant: Tenant, job: AutomationJob, action: str) -> None:
    audit.record(
        tenant.db,
        organization_id=tenant.organization_id,
        actor=tenant.user,
        action=action,
        ip=tenant.ip,
        target_type="job",
        target_id=job.id,
        details={"title": job.title},
    )


def _locked(db: Session, organization_id: UUID, job_id: UUID) -> AutomationJob | None:
    return db.scalar(
        select(AutomationJob)
        .where(AutomationJob.organization_id == organization_id, AutomationJob.id == job_id)
        .options(undefer(AutomationJob.payload))
        .with_for_update()
        .execution_options(populate_existing=True)
    )


_TRANSITIONS: dict[str, tuple[tuple[str, ...], str]] = {
    "pause": (ACTIVE, "paused"),
    "resume": (("paused", "failed"), "queued"),
    "cancel": ((*ACTIVE, "paused", "failed"), "cancelled"),
}
_ACTIONS = {"pause": "job.paused", "resume": "job.resumed", "cancel": "job.cancelled"}


def control(tenant: Tenant, job_id: UUID, command: str) -> AutomationJob:
    """Pause, resume or cancel. The runner takes the same lock, so this lands between steps."""
    job = _locked(tenant.db, tenant.organization_id, job_id)
    if job is None:
        raise ApiError(404, "not_found", "This job does not exist.")
    allowed, target = _TRANSITIONS[command]
    if job.status not in allowed:
        raise ApiError(409, "job_state_changed", f"This job is already {job.status}.")
    job.status = target
    job.attempts = 0
    job.error = None
    if target == "cancelled":
        job.payload = None
        job.finished_at = datetime.now(UTC)
    _record(tenant, job, _ACTIONS[command])
    return job


def begin(organization_id: UUID, job_id: UUID) -> bool:
    """Count a start before doing any work, so a job that kills its worker also runs out."""
    with session_scope() as db:
        set_context(db, organization_id=organization_id)
        job = _locked(db, organization_id, job_id)
        if job is None or job.status not in ACTIVE:
            return False
        if job.attempts >= MAX_ATTEMPTS:
            _finish(db, job, "failed", "This kept stopping unexpectedly. You can try it again.")
            db.commit()
            return False
        job.status = "running"
        job.attempts += 1
        db.commit()
        return True


def advance(organization_id: UUID, job_id: UUID, handlers: dict[str, Step]) -> bool:
    """Do one step. Returns True while there is more to do."""
    with session_scope() as db:
        set_context(db, organization_id=organization_id)
        job = _locked(db, organization_id, job_id)
        if job is None or job.status != "running":
            return False
        try:
            finished = handlers[job.kind](db, job)
        except JobError as error:
            db.rollback()
            job = _locked(db, organization_id, job_id)
            if job is not None:
                _finish(db, job, "failed", str(error))
                db.commit()
            return False
        job.attempts = 0
        # Written every time: a recent value is what tells the sweeper this job is alive.
        job.updated_at = datetime.now(UTC)
        if finished:
            _finish(db, job, "succeeded")
        db.commit()
        return not finished


def _finish(db: Session, job: AutomationJob, status: str, error: str | None = None) -> None:
    job.status = status
    job.error = error
    job.finished_at = datetime.now(UTC)
    if status == "succeeded":
        job.payload = None
    details = {"title": job.title}
    if error:
        details["error"] = error
    audit.record(
        db,
        organization_id=job.organization_id,
        actor=None,
        action=f"job.{status}",
        ip=None,
        target_type="job",
        target_id=job.id,
        details=details,
    )


def find_stale() -> list[tuple[UUID, UUID]]:
    """Active jobs nobody is working on, in every organization.

    A dedicated read-only policy opens unfinished jobs to this one transaction. Only identifiers
    are read; the work itself runs inside the owning organization's context.
    """
    with session_scope() as db:
        db.execute(text("SELECT set_config('app.job_sweep', 'on', true)"))
        rows = db.execute(
            select(AutomationJob.organization_id, AutomationJob.id)
            .where(
                AutomationJob.status.in_(ACTIVE),
                AutomationJob.updated_at < func.now() - STALE_AFTER,
            )
            .order_by(AutomationJob.updated_at)
            .limit(200)
        )
        return [(organization_id, job_id) for organization_id, job_id in rows]
