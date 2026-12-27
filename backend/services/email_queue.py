import logging
from typing import Optional

from backend.services.job_queue import JobQueue, QueueName, QueueUnavailable
from backend.services.mail import EmailKind
from backend.services.resource_ids import is_resource_number


LOGGER = logging.getLogger(__name__)


def enqueue_email(queue: JobQueue, kind: EmailKind, resource_id: int) -> Optional[str]:
    """Enqueue an email job after its related write has already committed."""
    if not is_resource_number(resource_id):
        raise ValueError("Email notification requires a positive resource ID.")
    kind_value = EmailKind(kind).value
    try:
        return queue.enqueue(QueueName.EMAILS, kind_value, resource_id)
    except QueueUnavailable:
        LOGGER.warning("Email enqueue failed after commit kind=%s", kind_value)
        return None
