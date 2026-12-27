import logging
from typing import Optional

from backend.services.job_queue import JobQueue, QueueName, QueueUnavailable
from backend.services.mail import EmailKind
from backend.services.resource_ids import is_resource_number
from backend.services.unit_of_work import UnitOfWork


LOGGER = logging.getLogger(__name__)


def commit_and_enqueue_email(
    uow: UnitOfWork, queue: JobQueue, kind: EmailKind, resource_id: int
) -> Optional[str]:
    """Commit the write before enqueueing. Return None if the queue is unavailable."""
    kind_value = _validated_kind(kind, resource_id)
    uow.commit()
    return _enqueue(queue, kind_value, resource_id)


def enqueue_email(queue: JobQueue, kind: EmailKind, resource_id: int) -> Optional[str]:
    """Enqueue an email job after its related write has already committed."""
    return _enqueue(queue, _validated_kind(kind, resource_id), resource_id)


def _validated_kind(kind: EmailKind, resource_id: int) -> str:
    if not is_resource_number(resource_id):
        raise ValueError("Email notification requires a positive resource ID.")
    return EmailKind(kind).value


def _enqueue(queue: JobQueue, kind_value: str, resource_id: int) -> Optional[str]:
    try:
        return queue.enqueue(QueueName.EMAILS, kind_value, resource_id)
    except QueueUnavailable:
        LOGGER.warning("Email enqueue failed after commit kind=%s", kind_value)
        return None
