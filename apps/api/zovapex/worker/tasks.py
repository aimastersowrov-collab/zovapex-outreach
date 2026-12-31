import smtplib
from datetime import UTC, datetime, timedelta

import structlog
from sqlalchemy import delete

from zovapex.core.db import session_scope
from zovapex.core.mail import send_mail
from zovapex.models import AuthSession, AuthToken
from zovapex.worker.app import celery_app

log = structlog.get_logger()

RETENTION_AFTER_EXPIRY = timedelta(days=30)


@celery_app.task(  # type: ignore[untyped-decorator]
    name="zovapex.send_account_mail",
    autoretry_for=(OSError, smtplib.SMTPException),
    retry_backoff=5,
    retry_backoff_max=600,
    retry_jitter=True,
    max_retries=6,
)
def send_account_mail(to: str, subject: str, body: str) -> None:
    send_mail(to, subject, body)


@celery_app.task(name="zovapex.purge_expired_auth")  # type: ignore[untyped-decorator]
def purge_expired_auth() -> None:
    cutoff = datetime.now(UTC) - RETENTION_AFTER_EXPIRY
    with session_scope() as db:
        sessions = db.execute(delete(AuthSession).where(AuthSession.expires_at < cutoff))
        tokens = db.execute(delete(AuthToken).where(AuthToken.expires_at < cutoff))
        db.commit()
        log.info(
            "expired_auth_purged",
            session_count=sessions.rowcount,  # type: ignore[attr-defined]
            link_count=tokens.rowcount,  # type: ignore[attr-defined]
        )


def queue_account_mail(to: str, subject: str, body: str) -> bool:
    """Queue mail after the caller has committed.

    Returns False when the queue is unreachable. The account change is already saved, and every
    such mail can be requested again, so this must not fail the request.
    """
    try:
        send_account_mail.delay(to, subject, body)
    except Exception:
        log.error("account_mail_not_queued", subject=subject, exc_info=True)
        return False
    return True
