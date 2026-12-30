from contextlib import ExitStack
from functools import partial
from typing import Callable, Optional, Sequence

from flask import Blueprint, Flask

from backend.api.author_profiles import author_profiles_blueprint
from backend.api.author_ranking import author_ranking_blueprint
from backend.api.errors import register_error_handlers
from backend.api.health import health_blueprint
from backend.api.reports import reports_blueprint
from backend.api.websocket import register_websocket
from backend.bootstrap.config import MAX_REQUEST_BYTES, AuthSettings, Settings
from backend.bootstrap.fishing import configure_fishing
from backend.bootstrap.identity import configure_authentication, configure_identity
from backend.bootstrap.locations import configure_locations
from backend.bootstrap.redis import build_redis, redis_is_ready
from backend.infra.notifications.connections import Connections
from backend.infra.persistence.author_profiles import SqlAlchemyAuthorProfiles
from backend.infra.persistence.author_ranking import SqlAlchemyAuthorRankings
from backend.infra.persistence.catch_queries import SqlAlchemyCatchQueries
from backend.infra.persistence.database import Database, build_engine
from backend.infra.persistence.followers import SqlAlchemyFollowers
from backend.infra.persistence.report_statistics import SqlAlchemySiteStatistics
from backend.infra.redis.cache import RedisCache
from backend.infra.redis.jobs import RqJobQueue
from backend.infra.redis.ranking_generations import RedisRankingGenerations
from backend.infra.redis.realtime import RedisEventListener, RedisEventPublisher
from backend.services.author_profiles import AuthorProfiles
from backend.services.author_ranking import AuthorRanking
from backend.services.ranking_cache import RankingCache
from backend.services.realtime import FollowerReader
from backend.services.report_pdf import ReportPdfStore, Reports


def create_app(
    settings: Optional[Settings] = None,
    *,
    configure_api: Optional[Callable[[Flask, Blueprint, Database], None]] = None,
    readiness_checks: Sequence[Callable[[], bool]] = (),
    list_follower_ids: FollowerReader | None = None,
) -> Flask:
    """Compose the API. Dependency checks return False when their service is unavailable."""
    settings = settings or Settings.from_env()
    auth = settings.auth or AuthSettings.from_env()
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = MAX_REQUEST_BYTES
    ws = settings.websocket
    app.config["SOCK_SERVER_OPTIONS"] = {
        "ping_interval": ws.ping_interval_seconds,
        "max_message_size": ws.max_client_message_bytes,
    }
    app.logger.setLevel(settings.log_level)

    with ExitStack() as rollback:
        database = Database(
            build_engine(settings.database_url, settings=settings.database)
        )
        rollback.callback(database.engine.dispose)
        redis = build_redis(settings.redis)
        rollback.callback(redis.close)
        app.extensions["database"] = database
        app.extensions["redis"] = redis
        cache = RedisCache(redis)
        app.extensions["cache"] = cache
        job_queue = RqJobQueue(redis, settings=settings.jobs, logger=app.logger)
        app.extensions["job_queue"] = job_queue
        connections = Connections(settings.ws_max_connections, ws.queue_size)
        if list_follower_ids is None:
            list_follower_ids = SqlAlchemyFollowers(database.sessions).list_follower_ids
        app.extensions["ws_listener"] = RedisEventListener(
            redis,
            connections,
            app.logger,
            ws,
            list_follower_ids=list_follower_ids,
        )
        app.extensions["event_publisher"] = RedisEventPublisher(redis, app.logger)
        register_websocket(
            app,
            connections.admit,
            settings.allowed_origins,
            auth_check_interval=ws.auth_check_interval_seconds,
            receive_timeout=ws.receive_timeout_seconds,
            write_timeout=ws.write_timeout_seconds,
        )

        register_error_handlers(app)
        app.register_blueprint(
            health_blueprint(
                (database.is_ready, partial(redis_is_ready, redis), *readiness_checks)
            )
        )

        api = Blueprint("api", __name__, url_prefix="/api/v1")
        ranking_cache = RankingCache(
            cache, RedisRankingGenerations(redis), settings.ranking_ttl_seconds
        )
        configure_identity(
            api,
            database,
            redis,
            settings.allowed_origins,
            settings.auth.trusted_proxy_cidrs if settings.auth is not None else (),
        )
        configure_authentication(
            app,
            api,
            database,
            redis,
            auth,
            settings.allowed_origins,
            app.extensions["event_publisher"],
            ranking_cache.invalidate_after_commit,
        )
        api.register_blueprint(
            author_ranking_blueprint(
                AuthorRanking(
                    SqlAlchemyAuthorRankings(database.sessions).top,
                    ranking_cache,
                )
            )
        )
        catches = SqlAlchemyCatchQueries(database.sessions)
        api.register_blueprint(
            author_profiles_blueprint(
                AuthorProfiles(
                    SqlAlchemyAuthorProfiles(database.sessions).read,
                    catches.get_author_location_record,
                )
            )
        )
        api.register_blueprint(
            reports_blueprint(
                SqlAlchemySiteStatistics(database.sessions).read,
                Reports(
                    job_queue,
                    job_queue.owned_report_status,
                    ReportPdfStore(cache, settings.jobs.status_ttl),
                ),
            )
        )
        configure_locations(
            api,
            database,
            job_queue,
            ranking_cache,
        )
        configure_fishing(
            api, database, redis, settings, app.extensions["event_publisher"]
        )
        if configure_api is not None:
            configure_api(app, api, database)
        app.register_blueprint(api)
        rollback.pop_all()

    return app
