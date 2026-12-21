from contextlib import ExitStack
from functools import partial
from typing import Callable, Optional, Sequence

from flask import Blueprint, Flask

from backend.api.author_ranking import author_ranking_blueprint
from backend.api.errors import register_error_handlers
from backend.api.health import health_blueprint
from backend.api.websocket import register_websocket
from backend.bootstrap.config import AuthSettings, Settings
from backend.bootstrap.identity import configure_authentication, configure_identity
from backend.bootstrap.locations import configure_locations
from backend.bootstrap.redis import build_redis, redis_is_ready
from backend.infra.notifications.connections import Connections
from backend.infra.persistence.author_ranking import SqlAlchemyAuthorRankings
from backend.infra.persistence.database import Database, build_engine
from backend.infra.redis.cache import RedisCache
from backend.infra.redis.jobs import RqJobQueue
from backend.infra.redis.ranking_generations import RedisRankingGenerations
from backend.infra.redis.realtime import RedisEventListener, RedisEventPublisher
from backend.services.author_ranking import AuthorRanking
from backend.services.ranking_cache import RankingCache


def create_app(
    settings: Optional[Settings] = None,
    *,
    configure_api: Optional[Callable[[Flask, Blueprint, Database], None]] = None,
    readiness_checks: Sequence[Callable[[], bool]] = (),
) -> Flask:
    """Compose the API. Dependency checks return False when their service is unavailable."""
    settings = settings or Settings.from_env()
    auth = settings.auth or AuthSettings.from_env()
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = 6 * 1024 * 1024
    ws = settings.websocket
    app.config["SOCK_SERVER_OPTIONS"] = {
        "ping_interval": ws.ping_interval_seconds,
        "max_message_size": ws.max_client_message_bytes,
    }
    app.logger.setLevel(settings.log_level)

    with ExitStack() as rollback:
        database = Database(build_engine(settings.database_url))
        rollback.callback(database.engine.dispose)
        redis = build_redis(settings.redis)
        rollback.callback(redis.close)
        app.extensions["database"] = database
        app.extensions["redis"] = redis
        cache = RedisCache(redis)
        app.extensions["cache"] = cache
        app.extensions["job_queue"] = RqJobQueue(redis, logger=app.logger)
        connections = Connections(settings.ws_max_connections, ws.queue_size)
        app.extensions["ws_listener"] = RedisEventListener(redis, connections, app.logger, ws)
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
            health_blueprint((database.is_ready, partial(redis_is_ready, redis), *readiness_checks))
        )

        api = Blueprint("api", __name__, url_prefix="/api/v1")
        configure_identity(api, database, settings.allowed_origins)
        configure_authentication(app, api, database, redis, auth, settings.allowed_origins, app.extensions["event_publisher"])
        api.register_blueprint(author_ranking_blueprint(AuthorRanking(
            SqlAlchemyAuthorRankings(database.sessions).top,
            RankingCache(cache, RedisRankingGenerations(redis)),
        )))
        configure_locations(
            api,
            database,
            cache,
            app.extensions["job_queue"],
            RedisRankingGenerations(redis),
        )
        if configure_api is not None:
            configure_api(app, api, database)
        app.register_blueprint(api)
        rollback.pop_all()

    return app
