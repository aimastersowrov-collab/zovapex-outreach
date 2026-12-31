from celery import Celery
from celery.schedules import crontab
from celery.signals import setup_logging

from zovapex.core.config import get_settings
from zovapex.core.logging import configure_logging

settings = get_settings()

celery_app = Celery(
    "zovapex", broker=settings.redis_url, include=["zovapex.worker.tasks", "zovapex.worker.jobs"]
)
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    task_ignore_result=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_time_limit=300,
    task_soft_time_limit=240,
    broker_connection_retry_on_startup=True,
    broker_transport_options={"visibility_timeout": 3600, "socket_connect_timeout": 2},
    task_publish_retry_policy={"max_retries": 1, "interval_start": 0, "interval_max": 0.2},
    timezone="UTC",
    beat_schedule={
        "purge-expired-auth": {
            "task": "zovapex.purge_expired_auth",
            "schedule": crontab(hour="3", minute="17"),
        },
        "resume-stale-jobs": {"task": "zovapex.resume_stale_jobs", "schedule": 60.0},
    },
)


@setup_logging.connect  # type: ignore[untyped-decorator]
def _logging(**_: object) -> None:
    configure_logging(settings.log_level, json=settings.is_production)
