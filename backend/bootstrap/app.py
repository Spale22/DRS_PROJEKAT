from contextlib import ExitStack
from functools import partial
from typing import Callable, Optional, Sequence

from flask import Blueprint, Flask

from backend.api.errors import register_error_handlers
from backend.api.health import health_blueprint
from backend.bootstrap.config import Settings
from backend.bootstrap.redis import build_redis, redis_is_ready
from backend.infra.persistence.database import Database, build_engine
from backend.infra.redis.cache import RedisCache
from backend.infra.redis.jobs import RqJobQueue


def create_app(
    settings: Optional[Settings] = None,
    *,
    configure_api: Optional[Callable[[Flask, Blueprint, Database], None]] = None,
    readiness_checks: Sequence[Callable[[], bool]] = (),
) -> Flask:
    """Compose the API. Dependency checks return False when their service is unavailable."""
    settings = settings or Settings.from_env()
    app = Flask(__name__, static_folder=None)
    app.config["MAX_CONTENT_LENGTH"] = 6 * 1024 * 1024
    app.logger.setLevel(settings.log_level)

    with ExitStack() as rollback:
        database = Database(build_engine(settings.database_url))
        rollback.callback(database.engine.dispose)
        redis = build_redis(settings.redis)
        rollback.callback(redis.close)
        app.extensions["database"] = database
        app.extensions["redis"] = redis
        app.extensions["cache"] = RedisCache(redis)
        app.extensions["job_queue"] = RqJobQueue(redis, logger=app.logger)

        register_error_handlers(app)
        app.register_blueprint(
            health_blueprint((database.is_ready, partial(redis_is_ready, redis), *readiness_checks))
        )

        api = Blueprint("api", __name__, url_prefix="/api/v1")
        if configure_api is not None:
            configure_api(app, api, database)
        app.register_blueprint(api)
        rollback.pop_all()

    return app
