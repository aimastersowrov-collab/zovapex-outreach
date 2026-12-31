"""Background jobs: creation, control, and the step-by-step runner.

A handler does one small step per call. The step's writes and the job's new position commit in
one transaction, so stopping at any moment neither repeats nor loses work.
"""

import copy
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import structlog
from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session, undefer

from zovapex.core import audit
from zovapex.core.db import session_scope, set_context
from zovapex.core.deps import Tenant
from zovapex.core.errors import ApiError
from zovapex.models import AutomationJob

log = structlog.get_logger()

ACTIVE = ("queued", "running")
MAX_UNFINISHED = 5
# Kinds handled by a SlowStep. They wait for websites, so they have a queue of their own.
SLOW_KINDS = frozenset({"website_research"})
MAX_ATTEMPTS = 4
# A running job commits a step, and so a new updated_at, well within this time. One that has not
# done so has lost its worker.
STALE_AFTER = timedelta(minutes=3)

# Does one step inside the caller's transaction. Returns True when the job is complete.
Step = Callable[[Session, AutomationJob], bool]


@dataclass(frozen=True)
class Snapshot:
    """A job as it was before a slow step started."""

    organization_id: UUID
    payload: dict[str, Any]
    cursor: str | None
    # Earlier starts that ended without progress.
    failures: int


@dataclass(frozen=True)
class SlowStep:
    """A step that waits for the outside world.

    ``fetch`` runs without a transaction or a lock, so people can pause or cancel meanwhile.
    ``store`` then saves its result like an ordinary step, and must move ``job.cursor``: a result
    fetched for an older position is thrown away.
    """

    fetch: Callable[[Snapshot], Any]
    store: Callable[[Session, AutomationJob, Any], bool]


Handler = Step | SlowStep


class JobError(Exception):
    """The job cannot succeed however often it is tried. The message is shown to the user."""


def create_job(
    tenant: Tenant, *, kind: str, title: str, payload: dict[str, Any], total: int
) -> AutomationJob:
    _check_limit(tenant)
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


def _check_limit(tenant: Tenant) -> None:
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
    if job.status == "failed" and target == "queued":
        _check_limit(tenant)
    job.status = target
    job.attempts = 0
    job.error = None
    job.finished_at = None
    if target == "cancelled":
        job.payload = None
        job.finished_at = datetime.now(UTC)
    _record(tenant, job, _ACTIONS[command])
    return job


def begin(organization_id: UUID, job_id: UUID) -> bool:
    """Claim a job. Returns False when it is not waiting, or another worker is on it.

    The start is counted before any work, so a job that kills its worker also runs out.
    """
    with session_scope() as db:
        set_context(db, organization_id=organization_id)
        job = _locked(db, organization_id, job_id)
        if job is None or job.status != "queued":
            return False
        if job.attempts >= MAX_ATTEMPTS:
            _finish(db, job, "failed", "This kept stopping unexpectedly. You can try it again.")
            db.commit()
            return False
        job.status = "running"
        job.attempts += 1
        db.commit()
        return True


def release(organization_id: UUID, job_id: UUID) -> bool:
    """Give a claimed job back to the queue. Returns False if it was stopped meanwhile."""
    with session_scope() as db:
        set_context(db, organization_id=organization_id)
        job = _locked(db, organization_id, job_id)
        if job is None or job.status != "running":
            return False
        job.status = "queued"
        db.commit()
        return True


def advance(organization_id: UUID, job_id: UUID, handlers: dict[str, Handler]) -> bool:
    """Do one step. Returns True while there is more to do."""
    snapshot = _snapshot(organization_id, job_id)
    if snapshot is None:
        return False
    kind, before = snapshot
    handler = handlers[kind]
    fetched = handler.fetch(before) if isinstance(handler, SlowStep) else None
    with session_scope() as db:
        set_context(db, organization_id=organization_id)
        job = _locked(db, organization_id, job_id)
        if job is None or job.status != "running" or job.cursor != before.cursor:
            return False
        try:
            if isinstance(handler, SlowStep):
                finished = handler.store(db, job, fetched)
            else:
                finished = handler(db, job)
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


def _snapshot(organization_id: UUID, job_id: UUID) -> tuple[str, Snapshot] | None:
    with session_scope() as db:
        set_context(db, organization_id=organization_id)
        job = db.scalar(
            select(AutomationJob).where(
                AutomationJob.organization_id == organization_id,
                AutomationJob.id == job_id,
                AutomationJob.status == "running",
            )
        )
        if job is None:
            return None
        # Reading the payload costs a query, and only slow steps look at this copy.
        payload = copy.deepcopy(job.payload or {}) if job.kind in SLOW_KINDS else {}
        return job.kind, Snapshot(organization_id, payload, job.cursor, max(0, job.attempts - 1))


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


def requeue_stale() -> list[tuple[UUID, UUID, str]]:
    """Put unfinished jobs nobody is working on back in line, in every organization.

    A dedicated read-only policy opens unfinished jobs to the first transaction, which reads only
    identifiers. Each job is then changed inside its own organization's context. The new
    ``updated_at`` keeps a busy queue from collecting the same job every minute.
    """
    stale = (
        AutomationJob.status.in_(ACTIVE),
        AutomationJob.updated_at < func.now() - STALE_AFTER,
    )
    with session_scope() as db:
        db.execute(text("SELECT set_config('app.job_sweep', 'on', true)"))
        found = db.execute(
            select(AutomationJob.organization_id, AutomationJob.id, AutomationJob.kind)
            .where(*stale)
            .order_by(AutomationJob.updated_at)
            .limit(200)
        ).all()
    requeued = []
    for organization_id, job_id, kind in found:
        with session_scope() as db:
            set_context(db, organization_id=organization_id)
            changed = db.scalar(
                update(AutomationJob)
                .where(
                    AutomationJob.organization_id == organization_id,
                    AutomationJob.id == job_id,
                    *stale,
                )
                .values(status="queued", updated_at=func.now())
                .returning(AutomationJob.id)
            )
            db.commit()
        if changed:
            requeued.append((organization_id, job_id, kind))
    return requeued
