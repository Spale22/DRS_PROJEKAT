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
class Settings:
    database_url: URL = field(repr=False)
    redis: RedisSettings
    log_level: int = logging.INFO

    @classmethod
    def from_env(cls) -> "Settings":
        url = database_url()
        level = os.environ.get("LOG_LEVEL", "INFO").upper()
        log_level = getattr(logging, level, None)
        if not isinstance(log_level, int):
            raise ValueError("Set LOG_LEVEL to a valid logging level.")
        return cls(database_url=url, redis=RedisSettings.from_env(), log_level=log_level)
