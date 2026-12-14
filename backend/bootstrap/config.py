import logging
import math
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
from urllib.parse import urlsplit

from dotenv import load_dotenv
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError


GUNICORN_THREADS = 24


def database_url(value: Optional[str] = None) -> URL:
    if value is None:
        load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
        value = os.environ.get("DATABASE_URL", "")
    try:
        url = make_url(value)
    except (ArgumentError, ValueError):
        raise ValueError("Set DATABASE_URL to a valid MySQL Connector URL.") from None
    if url.drivername != "mysql+mysqlconnector" or not url.database:
        raise ValueError("DATABASE_URL must use mysql+mysqlconnector and name a database.")
    return url


def _redis_timeout(name: str) -> float:
    try:
        timeout = float(os.environ.get(name, "1"))
    except ValueError:
        raise ValueError(f"{name} must be a positive number of seconds.") from None
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError(f"{name} must be a positive number of seconds.")
    return timeout


@dataclass(frozen=True)
class RedisSettings:
    url: str = field(repr=False)
    connect_timeout: float = 1.0
    socket_timeout: float = 1.0

    def __post_init__(self) -> None:
        try:
            url = urlsplit(self.url)
            valid_port = url.port is None or url.port > 0
            valid = (
                url.scheme in ("redis", "rediss")
                and url.hostname
                and valid_port
                and (not url.path or re.fullmatch(r"/[0-9]*", url.path))
                and not url.query
                and not url.fragment
            )
        except ValueError:
            valid = False
        if not valid:
            raise ValueError("Set REDIS_URL to a valid redis:// or rediss:// URL without options.")
        for timeout in (self.connect_timeout, self.socket_timeout):
            if not math.isfinite(timeout) or timeout <= 0:
                raise ValueError("Redis timeouts must be positive numbers of seconds.")

    @classmethod
    def from_env(cls) -> "RedisSettings":
        return cls(
            url=os.environ.get("REDIS_URL", ""),
            connect_timeout=_redis_timeout("REDIS_CONNECT_TIMEOUT"),
            socket_timeout=_redis_timeout("REDIS_SOCKET_TIMEOUT"),
        )


@dataclass(frozen=True)
class WebSocketSettings:
    queue_size: int = 16
    auth_check_interval_seconds: float = 30
    receive_timeout_seconds: float = 0.25
    write_timeout_seconds: float = 1
    ping_interval_seconds: float = 25
    max_client_message_bytes: int = 1024
    max_event_bytes: int = 2048
    redis_poll_interval_seconds: float = 0.25
    redis_heartbeat_interval_seconds: float = 5
    redis_response_timeout_seconds: float = 2
    redis_reconnect_initial_seconds: float = 1
    redis_reconnect_max_seconds: float = 15
    redis_shutdown_timeout_seconds: float = 3


@dataclass(frozen=True)
class Settings:
    database_url: URL = field(repr=False)
    redis: RedisSettings
    log_level: int = logging.INFO
    allowed_origins: tuple[str, ...] = ()
    ws_max_connections: int = 8
    websocket: WebSocketSettings = field(default_factory=WebSocketSettings)

    def __post_init__(self) -> None:
        if not 1 <= self.ws_max_connections < GUNICORN_THREADS:
            raise ValueError(f"WS_MAX_CONNECTIONS must be between 1 and {GUNICORN_THREADS - 1}.")
        for origin in self.allowed_origins:
            try:
                parsed = urlsplit(origin)
                valid = (
                    parsed.scheme in ("http", "https")
                    and parsed.hostname
                    and re.fullmatch(r"https?://[^\s/?#@*,]+", origin)
                    and (parsed.port is None or parsed.port > 0)
                )
            except ValueError:
                valid = False
            if not valid:
                raise ValueError("ALLOWED_ORIGINS must contain exact HTTP(S) origins.")

    @classmethod
    def from_env(cls) -> "Settings":
        url = database_url()
        level = os.environ.get("LOG_LEVEL", "INFO").upper()
        log_level = getattr(logging, level, None)
        if not isinstance(log_level, int):
            raise ValueError("Set LOG_LEVEL to a valid logging level.")
        origins = tuple(
            origin.strip() for origin in os.environ.get("ALLOWED_ORIGINS", "").split(",") if origin.strip()
        )
        try:
            ws_max_connections = int(os.environ.get("WS_MAX_CONNECTIONS", "8"))
        except ValueError:
            raise ValueError("WS_MAX_CONNECTIONS must be an integer.") from None
        return cls(url, RedisSettings.from_env(), log_level, origins, ws_max_connections)
