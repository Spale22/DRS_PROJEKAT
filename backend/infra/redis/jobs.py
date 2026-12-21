import logging
import os
from typing import Optional
from uuid import uuid4

from redis import Redis
from redis.exceptions import RedisError
from rq import Callback, Queue
from rq.exceptions import NoSuchJobError
from rq.job import Job
from rq.serializers import JSONSerializer

from backend.bootstrap.config import JobSettings
from backend.services.job_queue import JobArgument, JobState, QueueFull, QueueName, QueueUnavailable
from backend.services.report_pdf import REPORT_JOB_KIND


LOGGER = logging.getLogger(__name__)
DISPATCH_FUNCTION = "backend.worker.dispatch.execute_job"


def rq_queue(name: QueueName, connection: Redis) -> Queue:
    return Queue(name.value, connection=connection, serializer=JSONSerializer)


class RqJobQueue:
    def __init__(
        self, connection: Redis, *, settings: JobSettings = JobSettings(), logger: logging.Logger = LOGGER
    ) -> None:
        self._connection = connection
        self._logger = logger
        self._settings = settings
        self._queues = {name: rq_queue(name, connection) for name in QueueName}

    def enqueue(
        self, queue: QueueName, *args: JobArgument, job_id: Optional[str] = None
    ) -> str:
        if any(type(arg) not in (str, int, bool, type(None)) for arg in args):
            raise TypeError("Job arguments must be scalar JSON values.")
        policy = self._settings.policy(queue)
        target = self._queues[queue]
        job_id = uuid4().hex if job_id is None else job_id
        try:
            if target.count >= policy.waiting_limit:
                raise QueueFull()
            job = target.enqueue_call(
                DISPATCH_FUNCTION,
                args=args,
                job_id=job_id,
                timeout=policy.execution_timeout,
                ttl=policy.waiting_ttl,
                result_ttl=self._settings.status_ttl,
                failure_ttl=self._settings.status_ttl,
                description=target.name,
                on_failure=Callback(
                    "backend.worker.dispatch.handle_failure", timeout=self._settings.failure_callback_timeout,
                ),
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
            if job.origin not in self._queues:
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
