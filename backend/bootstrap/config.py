import logging
import math
import os
import re
from dataclasses import dataclass, field
from ipaddress import ip_network
from pathlib import Path
from typing import Optional
from urllib.parse import urlsplit

from dotenv import load_dotenv
from sqlalchemy.engine import URL, make_url
from sqlalchemy.exc import ArgumentError

from backend.infra.weather.open_meteo import (
    CONNECT_TIMEOUT, FORECAST_URL, READ_TIMEOUT, RESPONSE_BUDGET_SECONDS,
)
from backend.services.weather_breaker import FAILURE_THRESHOLD, OPEN_SECONDS
from backend.services.weather_cache import WEATHER_FRESH_TTL_SECONDS, WEATHER_LAST_GOOD_TTL_SECONDS


GUNICORN_THREADS = 24
DEFAULT_REPORT_FONT_PATH = (
    Path(__file__).resolve().parents[1] / "assets" / "fonts" / "LiberationSans-Regular.ttf"
)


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
class WeatherSettings:
    connect_timeout: float = CONNECT_TIMEOUT
    read_timeout: float = READ_TIMEOUT
    fresh_ttl_seconds: int = WEATHER_FRESH_TTL_SECONDS
    last_good_ttl_seconds: int = WEATHER_LAST_GOOD_TTL_SECONDS
    failure_threshold: int = FAILURE_THRESHOLD
    open_seconds: int = OPEN_SECONDS

    def __post_init__(self) -> None:
        for name, timeout in (
            ("WEATHER_CONNECT_TIMEOUT", self.connect_timeout),
            ("WEATHER_READ_TIMEOUT", self.read_timeout),
        ):
            if not 0 < timeout <= RESPONSE_BUDGET_SECONDS:
                raise ValueError(f"{name} must be between 0 and {RESPONSE_BUDGET_SECONDS} seconds, excluding 0.")
        if not 0 < self.fresh_ttl_seconds < self.last_good_ttl_seconds <= 2**31 - 1:
            raise ValueError("Weather TTLs must satisfy 0 < WEATHER_FRESH_TTL < WEATHER_STALE_TTL <= 2147483647.")
        if not 0 < self.failure_threshold <= 2**31 - 1 or not 0 < self.open_seconds <= 2**31 - 1:
            raise ValueError("BREAKER_FAILURE_THRESHOLD and BREAKER_OPEN_SECONDS must be positive 32-bit integers.")

    @classmethod
    def from_env(cls) -> "WeatherSettings":
        if os.environ.get("WEATHER_API_URL", FORECAST_URL) != FORECAST_URL:
            raise ValueError("WEATHER_API_URL must be the fixed Open-Meteo forecast URL.")
        try:
            values = (
                float(os.environ.get("WEATHER_CONNECT_TIMEOUT", CONNECT_TIMEOUT)),
                float(os.environ.get("WEATHER_READ_TIMEOUT", READ_TIMEOUT)),
                int(os.environ.get("WEATHER_FRESH_TTL", WEATHER_FRESH_TTL_SECONDS)),
                int(os.environ.get("WEATHER_STALE_TTL", WEATHER_LAST_GOOD_TTL_SECONDS)),
                int(os.environ.get("BREAKER_FAILURE_THRESHOLD", FAILURE_THRESHOLD)),
                int(os.environ.get("BREAKER_OPEN_SECONDS", OPEN_SECONDS)),
            )
        except ValueError:
            raise ValueError("Weather timeouts, TTLs and breaker settings must be numeric.") from None
        return cls(*values)


@dataclass(frozen=True)
class AuthSettings:
    secret_key: str = field(repr=False)
    cookie_secure: bool = False
    trusted_proxy_cidrs: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if (not isinstance(self.secret_key, str) or not self.secret_key.strip()
                or len(self.secret_key.encode("utf-8")) < 32):
            raise ValueError("JWT_SECRET_KEY must contain at least 32 bytes.")
        if type(self.cookie_secure) is not bool:
            raise ValueError("JWT_COOKIE_SECURE must be true or false.")
        try:
            for value in self.trusted_proxy_cidrs:
                ip_network(value, strict=False)
        except (ValueError, TypeError):
            raise ValueError("AUTH_TRUSTED_PROXY_CIDRS must contain valid IP networks.") from None

    @classmethod
    def from_env(cls) -> "AuthSettings":
        secure = os.environ.get("JWT_COOKIE_SECURE", "false").lower()
        if secure not in ("true", "false"):
            raise ValueError("JWT_COOKIE_SECURE must be true or false.")
        proxies = tuple(
            value.strip() for value in os.environ.get("AUTH_TRUSTED_PROXY_CIDRS", "").split(",")
            if value.strip()
        )
        return cls(os.environ.get("JWT_SECRET_KEY", ""), secure == "true", proxies)


@dataclass(frozen=True)
class Settings:
    database_url: URL = field(repr=False)
    redis: RedisSettings
    log_level: int = logging.INFO
    allowed_origins: tuple[str, ...] = ()
    ws_max_connections: int = 8
    websocket: WebSocketSettings = field(default_factory=WebSocketSettings)
    auth: Optional[AuthSettings] = None
    report_font_path: Path = DEFAULT_REPORT_FONT_PATH
    weather: WeatherSettings = field(default_factory=WeatherSettings)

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
        # Worker and seed also use these common settings, without JWT signing.
        # create_app loads/validates AuthSettings when composing the HTTP API.
        return cls(
            url, RedisSettings.from_env(), log_level, origins, ws_max_connections,
            report_font_path=Path(os.environ.get("REPORT_FONT_PATH") or DEFAULT_REPORT_FONT_PATH),
            weather=WeatherSettings.from_env(),
        )
