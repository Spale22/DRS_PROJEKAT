import os
import socket
from datetime import datetime, timezone
from http.client import HTTPConnection, HTTPException

from redis.exceptions import RedisError
from rq import Worker

from backend.bootstrap.config import (
    ENGINE_HEALTH_HTTP_TIMEOUT,
    RQ_BUSY_HEARTBEAT_LIMIT,
    RQ_IDLE_HEARTBEAT_LIMIT,
    RedisSettings,
    engine_port,
)
from backend.bootstrap.redis import build_redis


def api_is_ready() -> bool:
    connection = HTTPConnection(
        "127.0.0.1", engine_port(), timeout=ENGINE_HEALTH_HTTP_TIMEOUT
    )
    try:
        connection.request("GET", "/health/ready")
        return connection.getresponse().status == 200
    except (OSError, HTTPException):
        return False
    finally:
        connection.close()


def dispatcher_is_ready() -> bool:
    hostname = socket.gethostname()
    try:
        limits = {
            "idle": RQ_IDLE_HEARTBEAT_LIMIT,
            "busy": RQ_BUSY_HEARTBEAT_LIMIT,
        }
        with build_redis(RedisSettings.from_env()) as connection:
            for worker in Worker.all(connection=connection):
                if worker.hostname != hostname or not worker.pid:
                    continue
                limit = limits.get(worker.get_state())
                if limit is None or worker.last_heartbeat is None:
                    continue
                age = datetime.now(timezone.utc) - worker.last_heartbeat
                if not 0 <= age.total_seconds() <= limit:
                    continue
                try:
                    os.kill(worker.pid, 0)
                except ProcessLookupError:
                    continue
                return True
    except (RedisError, OSError, ValueError):
        return False
    return False


if __name__ == "__main__":
    raise SystemExit(0 if api_is_ready() and dispatcher_is_ready() else 1)
