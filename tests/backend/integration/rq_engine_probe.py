import os
import time

from sqlalchemy import text

from backend.bootstrap.jobs import JOB_HANDLERS, JobHandler, JobResources
from backend.services.job_queue import QueueName
from backend.worker.__main__ import main


def probe(resources: JobResources, key: str) -> None:
    with resources.database.sessions() as session:
        value = session.scalar(text("SELECT 1"))
    resources.cache.set(key, f"{value}:{os.getpid()}".encode(), ttl_seconds=60)
    time.sleep(120)


if __name__ == "__main__":
    # Import under the module name so spawn can resolve the handler independently.
    from rq_engine_probe import probe

    JOB_HANDLERS[QueueName.WEATHER] = JobHandler(probe)
    main()
