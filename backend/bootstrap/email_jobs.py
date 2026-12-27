from __future__ import annotations

import logging
import os
from typing import TYPE_CHECKING

from backend.bootstrap.config import SmtpSettings
from backend.bootstrap.demo_config import demo_inbox
from backend.infra.notifications.email_reads import read_email_notification
from backend.infra.notifications.smtp import SmtpMailSender
from backend.services.mail import EmailKind
from backend.services.resource_ids import is_resource_number

if TYPE_CHECKING:
    from backend.bootstrap.jobs import JobResources


LOGGER = logging.getLogger(__name__)


def build_mail_sender() -> SmtpMailSender:
    settings = SmtpSettings.from_env()
    return SmtpMailSender(
        host=settings.host,
        port=settings.port,
        security=settings.security,
        username=settings.username,
        password=settings.password,
        sender=settings.sender,
        timeout=settings.timeout,
        delivery_inbox=demo_inbox(),
    )


def run_email_job(resources: JobResources, kind_value: str, resource_id: int) -> None:
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO").upper())
    kind = EmailKind(kind_value)
    if not is_resource_number(resource_id):
        raise ValueError("Email notification requires a positive resource ID.")

    with resources.database.sessions() as session:
        notification = read_email_notification(session, kind, resource_id)

    if notification is None:
        outcome = "skipped"
    else:
        notification.send(build_mail_sender())
        outcome = "smtp_accepted"
    LOGGER.info(
        "Email job %s child_pid=%d kind=%s outcome=%s",
        resources.job_id,
        os.getpid(),
        kind.value,
        outcome,
    )
