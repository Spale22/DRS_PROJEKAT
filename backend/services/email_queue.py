import logging
from typing import Optional

from backend.services.job_queue import JobQueue, QueueName, QueueUnavailable
from backend.services.mail import EmailKind
from backend.services.unit_of_work import UnitOfWork


LOGGER = logging.getLogger(__name__)


def commit_and_enqueue_email(
    uow: UnitOfWork, queue: JobQueue, kind: EmailKind, resource_id: int
) -> Optional[str]:
    """Commit the write before enqueueing. Return None if the queue is unavailable."""
    if type(resource_id) is not int or resource_id <= 0:
        raise ValueError("Email notification requires a positive resource ID.")
    kind_value = EmailKind(kind).value
    uow.commit()
    try:
        return queue.enqueue(QueueName.EMAILS, kind_value, resource_id)
    except QueueUnavailable:
        LOGGER.warning("Email enqueue failed after commit kind=%s", kind_value)
        return None
