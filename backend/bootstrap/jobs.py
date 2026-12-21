from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterator, Optional

from redis import Redis

from backend.bootstrap.config import Settings, WeatherSettings
from backend.bootstrap.email_jobs import run_email_job
from backend.bootstrap.redis import build_redis
from backend.bootstrap.report_jobs import run_report_job
from backend.bootstrap.weather_jobs import handle_weather_failure, run_weather_job
from backend.infra.persistence.database import Database, build_engine
from backend.infra.redis.cache import RedisCache
from backend.services.job_queue import QueueName


@dataclass(frozen=True)
class JobResources:
    job_id: str
    database: Database
    redis: Redis
    cache: RedisCache
    report_font_path: Path
    weather: WeatherSettings


@dataclass(frozen=True)
class JobHandler:
    run: Callable[..., None]
    on_failure: Optional[Callable[..., None]] = None


# Register module-level business handlers here. The failure callback receives
# (redis, job_id, *args) and performs only short, idempotent Redis operations.
JOB_HANDLERS: dict[QueueName, JobHandler] = {
    QueueName.EMAILS: JobHandler(run_email_job),
    QueueName.WEATHER: JobHandler(run_weather_job, handle_weather_failure),
    QueueName.REPORTS: JobHandler(run_report_job),
}


@contextmanager
def job_resources(job_id: str) -> Iterator[JobResources]:
    settings = Settings.from_env()
    with ExitStack() as cleanup:
        engine = build_engine(settings.database_url)
        cleanup.callback(engine.dispose)
        redis = cleanup.enter_context(build_redis(settings.redis))
        yield JobResources(
            job_id, Database(engine), redis, RedisCache(redis), settings.report_font_path, settings.weather,
        )
