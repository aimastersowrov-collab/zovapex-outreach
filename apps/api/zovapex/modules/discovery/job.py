from sqlalchemy.orm import Session

from zovapex.models import AutomationJob
from zovapex.modules.discovery.providers import PROVIDERS, Criteria
from zovapex.modules.jobs.service import JobError
from zovapex.modules.leads.service import add_leads

STEP_SIZE = 100


def discover_step(db: Session, job: AutomationJob) -> bool:
    """Add businesses until the requested number of new leads exists or the source runs out."""
    payload = job.payload
    provider = PROVIDERS.get(payload["provider"]) if payload else None
    if payload is None or provider is None:
        raise JobError("This source is no longer available. Start a new search.")
    size = min(STEP_SIZE, job.total - job.done)
    found = provider.search(db, Criteria(**payload["criteria"]), after=job.cursor, limit=size)
    result = {"created": 0, "duplicate": 0, "removed_before": 0} | (job.result or {})
    candidates = [item.candidate for item in found]
    for outcome, _ in add_leads(db, job.organization_id, candidates, respect_deleted=True):
        result[outcome.value] += 1
    job.result = result
    job.done = result["created"]
    if found:
        job.cursor = found[-1].position
    return len(found) < size or job.done >= job.total
