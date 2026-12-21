import logging
import os
from dataclasses import dataclass
from typing import Optional
from uuid import uuid4

from redis import Redis
from redis.exceptions import RedisError
from rq import Callback, Queue
from rq.exceptions import NoSuchJobError
from rq.job import Job
from rq.serializers import JSONSerializer

from backend.services.job_queue import JobArgument, JobState, QueueFull, QueueName, QueueUnavailable
from backend.services.report_pdf import REPORT_JOB_KIND


@dataclass(frozen=True)
class QueuePolicy:
    waiting_ttl: int
    child_timeout: int
    execution_timeout: int


QUEUE_POLICIES = {
    QueueName.EMAILS: QueuePolicy(1800, 15, 20),
    QueueName.WEATHER: QueuePolicy(120, 25, 30),
    QueueName.REPORTS: QueuePolicy(300, 55, 60),
}
STATUS_TTL = 600
WAITING_LIMIT = 100
LOGGER = logging.getLogger(__name__)
DISPATCH_FUNCTION = "backend.worker.dispatch.execute_job"


def rq_queue(name: QueueName, connection: Redis) -> Queue:
    return Queue(name.value, connection=connection, serializer=JSONSerializer)


class RqJobQueue:
    def __init__(self, connection: Redis, *, logger: logging.Logger = LOGGER) -> None:
        self._connection = connection
        self._logger = logger
        self._queues = {name: rq_queue(name, connection) for name in QUEUE_POLICIES}

    def enqueue(
        self, queue: QueueName, *args: JobArgument, job_id: Optional[str] = None
    ) -> str:
        if any(type(arg) not in (str, int, bool, type(None)) for arg in args):
            raise TypeError("Job arguments must be scalar JSON values.")
        policy = QUEUE_POLICIES[queue]
        target = self._queues[queue]
        job_id = uuid4().hex if job_id is None else job_id
        try:
            if target.count >= WAITING_LIMIT:
                raise QueueFull()
            job = target.enqueue_call(
                DISPATCH_FUNCTION,
                args=args,
                job_id=job_id,
                timeout=policy.execution_timeout,
                ttl=policy.waiting_ttl,
                result_ttl=STATUS_TTL,
                failure_ttl=STATUS_TTL,
                description=target.name,
                on_failure=Callback("backend.worker.dispatch.handle_failure", timeout=3),
            )
        except RedisError:
            raise QueueUnavailable() from None
        self._logger.info(
            "Enqueued job %s queue=%s producer_pid=%d", job.id, target.name, os.getpid()
        )
        return job.id

    def status(self, job_id: str) -> Optional[JobState]:
        try:
            job = Job.fetch(job_id, connection=self._connection, serializer=JSONSerializer)
            if job.origin not in QUEUE_POLICIES:
                return None
            return JobState(job.get_status(refresh=False).value)
        except NoSuchJobError:
            return None
        except (RedisError, ValueError):
            raise QueueUnavailable() from None

    def owned_report_status(self, job_id: str, requester_id: str) -> Optional[JobState]:
        try:
            job = Job.fetch(job_id, connection=self._connection, serializer=JSONSerializer)
            if (
                job.origin != QueueName.REPORTS.value
                or job.func_name != DISPATCH_FUNCTION
                or tuple(job.args) != (REPORT_JOB_KIND, requester_id)
            ):
                return None
            return JobState(job.get_status(refresh=False).value)
        except NoSuchJobError:
            return None
        except (RedisError, ValueError):
            raise QueueUnavailable() from None
