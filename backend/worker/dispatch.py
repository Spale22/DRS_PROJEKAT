import logging
from typing import Callable

from redis import Redis
from rq import get_current_job
from rq.job import Job

from backend.bootstrap.config import RedisSettings
from backend.bootstrap.jobs import JOB_HANDLERS, job_resources
from backend.bootstrap.redis import build_redis
from backend.infra.redis.jobs import QUEUE_POLICIES
from backend.services.job_queue import JobArgument, QueueName
from backend.worker.runner import ChildFailed, run_child


LOGGER = logging.getLogger(__name__)


def _execute_in_child(job_id: str, run: Callable[..., None], *args: JobArgument) -> None:
    with job_resources(job_id) as resources:
        run(resources, *args)


def execute_job(*args: JobArgument) -> dict[str, int]:
    job = get_current_job()
    if job is None:
        raise ChildFailed("Background job requires an RQ dispatcher.")
    queue = QueueName(job.origin)
    handler = JOB_HANDLERS.get(queue)
    if handler is None:
        raise ChildFailed("Background job handler is unavailable.")
    pid = run_child(
        _execute_in_child, job.id, (handler.run, *args), timeout=QUEUE_POLICIES[queue].child_timeout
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
