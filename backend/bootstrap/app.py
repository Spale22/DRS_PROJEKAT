from typing import Callable, Optional, Sequence

from flask import Blueprint, Flask

from backend.api.errors import register_error_handlers
from backend.api.health import health_blueprint
from backend.bootstrap.config import Settings
from backend.infra.persistence.database import Database, build_engine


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

    database = Database(build_engine(settings.database_url))
    app.extensions["database"] = database
    try:
        register_error_handlers(app)
        app.register_blueprint(health_blueprint((database.is_ready, *readiness_checks)))

        api = Blueprint("api", __name__, url_prefix="/api/v1")
        if configure_api is not None:
            configure_api(app, api, database)
        app.register_blueprint(api)
    except Exception:
        database.engine.dispose()
        raise

    return app
