import time
from datetime import timedelta
from uuid import UUID

import sentry_sdk
import structlog

from zovapex.modules.discovery.job import discover_step
from zovapex.modules.jobs import service
from zovapex.modules.leads.importer import import_step
from zovapex.modules.research import job as research
from zovapex.worker.app import celery_app

log = structlog.get_logger()

HANDLERS: dict[str, service.Handler] = {
    "lead_import": import_step,
    "lead_discovery": discover_step,
    "website_research": service.SlowStep(fetch=research.fetch, store=research.store),
}
# After this long a job goes to the back of the queue, so it cannot hold up email or other jobs.
SLICE = timedelta(seconds=20)


@celery_app.task(name="zovapex.run_job")  # type: ignore[untyped-decorator]
def run_job(organization_id: str, job_id: str, kind: str) -> None:
    ids = UUID(organization_id), UUID(job_id)
    structlog.contextvars.bind_contextvars(organization_id=organization_id, job_id=job_id)
    try:
        if not service.begin(*ids):
            return
        deadline = time.monotonic() + SLICE.total_seconds()
        try:
            while service.advance(*ids, HANDLERS):
                if time.monotonic() > deadline:
                    _again(*ids, kind)
                    return
        except Exception as error:
            # The step rolled back. begin() counts starts and gives up after a few.
            log.error("job_step_failed", exc_info=True)
            sentry_sdk.capture_exception(error)
            _again(*ids, kind, countdown=15)
    finally:
        structlog.contextvars.unbind_contextvars("organization_id", "job_id")


def _again(organization_id: UUID, job_id: UUID, kind: str, *, countdown: int = 0) -> None:
    if service.release(organization_id, job_id):
        dispatch(organization_id, job_id, kind, countdown=countdown)


@celery_app.task(name="zovapex.resume_stale_jobs")  # type: ignore[untyped-decorator]
def resume_stale_jobs() -> None:
    for organization_id, job_id, kind in service.requeue_stale():
        log.warning("stale_job_resumed", organization_id=str(organization_id), job_id=str(job_id))
        dispatch(organization_id, job_id, kind)


def dispatch(organization_id: UUID, job_id: UUID, kind: str, *, countdown: int = 0) -> None:
    """Queue a committed job. If the queue is down, the sweeper picks the job up later."""
    try:
        run_job.apply_async(
            (str(organization_id), str(job_id), kind),
            countdown=countdown,
            queue="research" if kind in service.SLOW_KINDS else "celery",
        )
    except Exception:
        log.error("job_not_queued", job_id=str(job_id), exc_info=True)
