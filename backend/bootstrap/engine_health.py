import os
import socket
from http.client import HTTPConnection, HTTPException

from redis import Redis
from redis.exceptions import RedisError
from rq import Worker


def api_is_ready() -> bool:
    port = int(os.environ.get("ENGINE_PORT", "8000"))
    connection = HTTPConnection("127.0.0.1", port, timeout=2)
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
        with Redis.from_url(
            os.environ["REDIS_URL"], socket_connect_timeout=1, socket_timeout=1
        ) as connection:
            for worker in Worker.all(connection=connection):
                if worker.hostname != hostname or not worker.pid:
                    continue
                if worker.get_state() not in ("idle", "busy"):
                    continue
                try:
                    os.kill(worker.pid, 0)
                except ProcessLookupError:
                    continue
                return True
    except (RedisError, OSError):
        return False
    return False


if __name__ == "__main__":
    raise SystemExit(0 if api_is_ready() and dispatcher_is_ready() else 1)
