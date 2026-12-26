import logging

from redis import Redis
from rq import SimpleWorker
from rq.serializers import JSONSerializer
from rq.worker import DequeueStrategy

from backend.bootstrap.config import RQ_DEQUEUE_TIMEOUT, RQ_WORKER_TTL, Settings
from backend.bootstrap.redis import build_redis
from backend.infra.redis.jobs import rq_queue
from backend.services.job_queue import QueueName


class Dispatcher(SimpleWorker):
    @property
    def dequeue_timeout(self) -> int:
        # RQ increases the socket timeout of this dedicated connection to
        # dequeue_timeout + 10 seconds. Keep idle blocking waits short.
        return RQ_DEQUEUE_TIMEOUT


def build_dispatcher(connection: Redis) -> Dispatcher:
    return Dispatcher(
        [rq_queue(name, connection) for name in QueueName],
        connection=connection,
        serializer=JSONSerializer,
        worker_ttl=RQ_WORKER_TTL,
        log_job_description=False,
    )


def main() -> None:
    settings = Settings.from_env()
    logging.basicConfig(level=settings.log_level)
    with build_redis(settings.redis) as connection:
        build_dispatcher(connection).work(
            dequeue_strategy=DequeueStrategy.ROUND_ROBIN,
            logging_level=settings.log_level,
        )


if __name__ == "__main__":
    main()
