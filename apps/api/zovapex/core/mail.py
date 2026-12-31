"""Transactional account email (verification, resets, invitations).

This is separate from campaign sending, which has its own accounts and policy checks.
"""

import smtplib
import ssl
from email.message import EmailMessage

import structlog

from zovapex.core.config import get_settings

log = structlog.get_logger()


def send_mail(to: str, subject: str, body: str) -> None:
    settings = get_settings()
    if settings.mail_backend == "console":
        # Refused in production by Settings: the body contains account links.
        log.info("console_mail", to=to, subject=subject, body=body)
        return
    message = EmailMessage()
    message["From"] = settings.mail_from
    message["To"] = to
    message["Subject"] = subject
    message.set_content(body)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as smtp:
        if settings.smtp_starttls:
            smtp.starttls(context=ssl.create_default_context())
        if settings.smtp_username:
            smtp.login(settings.smtp_username, settings.smtp_password)
        smtp.send_message(message)
