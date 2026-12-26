import logging
from typing import Callable, Optional

from redis import Redis
from rq import get_current_job
from rq.job import Job

from backend.bootstrap.config import RQ_CHILD_CLEANUP_MARGIN, JobSettings, RedisSettings
from backend.bootstrap.jobs import JOB_HANDLERS, job_resources
from backend.bootstrap.redis import build_redis
from backend.services.job_queue import JobArgument, QueueName
from backend.worker.runner import ChildFailed, run_child


LOGGER = logging.getLogger(__name__)


def _execute_in_child(
    job_id: str, run: Callable[..., None], result_ttl: Optional[int], *args: JobArgument
) -> None:
    with job_resources(job_id, result_ttl) as resources:
        run(resources, *args)


def execute_job(*args: JobArgument) -> dict[str, int]:
    job = get_current_job()
    if job is None:
        raise ChildFailed("Background job requires an RQ dispatcher.")
    queue = QueueName(job.origin)
    handler = JOB_HANDLERS.get(queue)
    if handler is None:
        raise ChildFailed("Background job handler is unavailable.")
    policy = JobSettings.from_env().policy(queue)
    # A pending job can retain a shorter outer timeout from an earlier deployment.
    execution_timeout = job.timeout or policy.execution_timeout
    timeout = min(policy.child_timeout, execution_timeout - RQ_CHILD_CLEANUP_MARGIN)
    if timeout <= 0:
        raise ChildFailed("Background job has insufficient time for child cleanup.")
    pid = run_child(
        _execute_in_child, job.id, (handler.run, job.result_ttl, *args), timeout=timeout
    )
    return {"child_pid": pid}


def handle_failure(job: Job, _connection: Redis, *_exc_info: object) -> None:
    handler = JOB_HANDLERS.get(QueueName(job.origin))
    if handler is None or handler.on_failure is None:
        return
    try:
        with build_redis(RedisSettings.from_env()) as redis:
            handler.on_failure(redis, job.id, *job.args)
    except Exception:
        LOGGER.error("Failure callback could not finish for job %s", job.id)
