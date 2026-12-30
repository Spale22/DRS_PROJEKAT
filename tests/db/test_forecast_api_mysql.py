"""Forecast HTTP contract using committed MySQL revisions and real Redis/RQ."""

from datetime import datetime, timedelta, timezone

from rq.job import Job
from rq.serializers import JSONSerializer

from backend.bootstrap.config import JobSettings, WeatherSettings
from backend.bootstrap.weather_jobs import build_weather_cache
from backend.domain.weather import calculate_suitability
from backend.infra.persistence.models import Location
from backend.infra.redis.jobs import rq_queue
from backend.infra.redis.keys import redis_key
from backend.services.fishing_config import FORECAST_RETRY_AFTER_SECONDS
from backend.services.job_queue import QueueName
from backend.services.weather_cache import weather_key
from backend.services.weather_forecast import FishingDay, FishingForecast
from backend.services.weather_provider import DailyWeather, FORECAST_DAYS, WeatherDay
from backend.services.weather_serialization import serialize_forecast
from test_auth_sessions_mysql import login, session_app
from test_catch_api_mysql import catch_location


def test_forecast_routes_deduplicate_real_jobs_serve_stale_and_respect_sql_revision(
    session_app, catch_location
):
    app, client, database, redis = session_app
    location, _ = catch_location
    ident = int(location)
    path = f"/api/v1/locations/{location}/forecast"
    queue = rq_queue(QueueName.WEATHER, redis)
    assert queue.count == 0, "Use an empty disposable weather queue."
    assert not list(redis.scan_iter(match=redis_key(f"weather:{ident}:*")))
    cache = build_weather_cache(redis, WeatherSettings(), JobSettings())
    with database.sessions() as session:
        revision = session.get(Location, ident).weather_revision

    jobs = set()

    def remember_jobs():
        jobs.update(queue.job_ids)

    try:
        assert client.get(path).status_code == 401
        assert queue.count == 0
        assert login(client).status_code == 200
        first = client.get(path)
        remember_jobs()
        assert first.status_code == 202, first.json
        assert first.json == {
            "status": "pending",
            "retry_after_seconds": FORECAST_RETRY_AFTER_SECONDS,
        }
        assert first.headers["Retry-After"] == str(FORECAST_RETRY_AFTER_SECONDS)
        assert client.get(path).json == first.json
        assert queue.count == 1
        original_job = next(iter(jobs))
        assert (
            redis.get(redis_key(weather_key(ident, revision, "job")))
            == original_job.encode()
        )

        now = datetime.now(timezone.utc)
        weather = DailyWeather(20, 15, 25, 15, 180, 1000, 4)
        days = tuple(
            FishingDay(
                WeatherDay(now.date() + timedelta(days=i), 24, 24, weather),
                calculate_suitability(20, 15, 4),
            )
            for i in range(FORECAST_DAYS)
        )
        assert cache.store_success(
            ident, revision, serialize_forecast(FishingForecast(now, "UTC", days)), original_job
        )
        fresh = client.get(path)
        assert fresh.status_code == 200 and fresh.json["status"] == "fresh"
        assert fresh.json["days"] and not fresh.json["refresh_pending"]

        redis.delete(redis_key(weather_key(ident, revision, "fresh")))
        stale = client.get(path)
        assert stale.status_code == 200
        assert stale.json["status"] == "stale" and stale.json["refresh_pending"]
        assert stale.json["days"] == fresh.json["days"]
        assert queue.count == 1

        with database.sessions.begin() as session:
            stored = session.get(Location, ident)
            stored.latitude = 45
            stored.weather_revision += 1
        changed = client.get(path)
        remember_jobs()
        assert changed.status_code == 202 and changed.json["status"] == "pending"
        assert queue.count == 2
        assert (
            redis.get(redis_key(weather_key(ident, revision + 1, "job")))
            != original_job.encode()
        )
        with database.sessions.begin() as session:
            session.delete(session.get(Location, ident))
        assert client.get(path).status_code == 404
        assert queue.count == 2
    finally:
        remember_jobs()
        for job_id in jobs:
            queue.remove(job_id)
            Job.fetch(job_id, connection=redis, serializer=JSONSerializer).delete()
        keys = list(redis.scan_iter(match=redis_key(f"weather:{ident}:*")))
        if keys:
            redis.delete(*keys)
