from typing import Callable, Sequence

from flask import Blueprint


def health_blueprint(checks: Sequence[Callable[[], bool]]) -> Blueprint:
    health = Blueprint("health", __name__, url_prefix="/health")

    @health.get("/live")
    def live():
        return {"status": "live"}

    @health.get("/ready")
    def ready():
        if all(check() for check in checks):
            return {"status": "ready"}
        return {"status": "unavailable"}, 503

    return health
