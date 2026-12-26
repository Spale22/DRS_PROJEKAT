import logging
import os
from typing import Optional, Protocol
from uuid import uuid4

from redis import Redis
from redis.exceptions import RedisError, WatchError
from rq import Callback, Queue
from rq.exceptions import NoSuchJobError
from rq.job import Job
from rq.serializers import JSONSerializer

from backend.services.job_queue import (
    JobArgument,
    JobState,
    QueueFull,
    QueueName,
    QueueUnavailable,
)
from backend.services.report_pdf import REPORT_JOB_KIND


LOGGER = logging.getLogger(__name__)
DISPATCH_FUNCTION = "backend.worker.dispatch.execute_job"


class AdmissionPolicy(Protocol):
    @property
    def waiting_ttl(self) -> int: ...

    @property
    def execution_timeout(self) -> int: ...

    @property
    def waiting_limit(self) -> int: ...


class QueueSettings(Protocol):
    @property
    def status_ttl(self) -> int: ...

    @property
    def failure_callback_timeout(self) -> int: ...

    @property
    def admission_attempts(self) -> int: ...

    def policy(self, queue: QueueName) -> AdmissionPolicy: ...


def rq_queue(name: QueueName, connection: Redis) -> Queue:
    return Queue(name.value, connection=connection, serializer=JSONSerializer)


class RqJobQueue:
    def __init__(
        self,
        connection: Redis,
        *,
        settings: QueueSettings,
        logger: logging.Logger = LOGGER,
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
        job_id = uuid4().hex if job_id is None else job_id
        for _ in range(self._settings.admission_attempts):
            try:
                self._admit_once(queue, args, job_id)
                break
            except WatchError:
                continue
            except RedisError:
                raise QueueUnavailable() from None
        else:
            raise QueueUnavailable()
        self._logger.info(
            "Enqueued job %s queue=%s producer_pid=%d", job_id, queue.value, os.getpid()
        )
        return job_id

    def _admit_once(
        self, queue: QueueName, args: tuple[JobArgument, ...], job_id: str
    ) -> None:
        policy = self._settings.policy(queue)
        target = self._queues[queue]
        with self._connection.pipeline() as pipe:
            pipe.watch(target.key)
            expired = []
            if pipe.llen(target.key) >= policy.waiting_limit:
                # RQ expires job hashes independently of the waiting list.
                waiting = pipe.lrange(target.key, 0, -1)
                expired = self._expired_ids(waiting)
                if len(waiting) - len(expired) >= policy.waiting_limit:
                    raise QueueFull()

            pipe.multi()
            for stale_id in expired:
                pipe.lrem(target.key, 1, stale_id)
            target.enqueue_call(
                DISPATCH_FUNCTION,
                args=args,
                job_id=job_id,
                timeout=policy.execution_timeout,
                ttl=policy.waiting_ttl,
                result_ttl=self._settings.status_ttl,
                failure_ttl=self._settings.status_ttl,
                description=target.name,
                on_failure=Callback(
                    "backend.worker.dispatch.handle_failure",
                    timeout=self._settings.failure_callback_timeout,
                ),
                pipeline=pipe,
            )
            pipe.execute()

    def _expired_ids(self, waiting: list[bytes]) -> list[bytes]:
        with self._connection.pipeline(transaction=False) as checks:
            for job_id in waiting:
                checks.exists(Job.key_for(job_id.decode()))
            return [
                job_id for job_id, live in zip(waiting, checks.execute()) if not live
            ]

    def status(self, job_id: str) -> Optional[JobState]:
        try:
            job = Job.fetch(
                job_id, connection=self._connection, serializer=JSONSerializer
            )
            if job.origin not in self._queues:
                return None
            return JobState(job.get_status(refresh=False).value)
        except NoSuchJobError:
            return None
        except (RedisError, ValueError):
            raise QueueUnavailable() from None

    def owned_report_status(self, job_id: str, requester_id: str) -> Optional[JobState]:
        try:
            job = Job.fetch(
                job_id, connection=self._connection, serializer=JSONSerializer
            )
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
