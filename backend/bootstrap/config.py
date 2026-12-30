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
    CONNECT_TIMEOUT,
    READ_TIMEOUT,
    RESPONSE_BUDGET_SECONDS,
)
from backend.services.job_queue import QueueName
from backend.services.media import MAX_IMAGE_BYTES
from backend.services.weather_breaker import FAILURE_THRESHOLD, OPEN_SECONDS
from backend.services.weather_cache import WeatherCachePolicy


GUNICORN_THREADS = 24
GUNICORN_GRACEFUL_TIMEOUT = 8
ENGINE_PORT = 8000
ENGINE_SHUTDOWN_TIMEOUT = 10
ENGINE_POLL_INTERVAL = 0.1
ENGINE_FINAL_WAIT_TIMEOUT = 2
ENGINE_HEALTH_HTTP_TIMEOUT = 2
RQ_DEQUEUE_TIMEOUT = 2
RQ_WORKER_TTL = 120
RQ_IDLE_HEARTBEAT_LIMIT = 5
RQ_BUSY_HEARTBEAT_LIMIT = 60
RQ_CHILD_CLEANUP_WAIT = 0.5
RQ_CHILD_CLEANUP_MARGIN = 2
MAX_REQUEST_BYTES = (
    MAX_IMAGE_BYTES + 1024 * 1024
)  # Allow multipart envelope and metadata.
RANKING_TTL_SECONDS = 300
DEFAULT_REPORT_FONT_PATH = (
    Path(__file__).resolve().parents[1]
    / "assets"
    / "fonts"
    / "LiberationSans-Regular.ttf"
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
        raise ValueError(
            "DATABASE_URL must use mysql+mysqlconnector and name a database."
        )
    return url


def _positive_seconds(name: str, default: float) -> float:
    try:
        timeout = float(os.environ.get(name, default))
    except ValueError:
        raise ValueError(f"{name} must be a positive number of seconds.") from None
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError(f"{name} must be a positive number of seconds.")
    return timeout


def _positive_int(name: str, default: int) -> int:
    try:
        value = int(os.environ.get(name, default))
        if 0 < value <= 2**31 - 1:
            return value
    except ValueError:
        pass
    raise ValueError(f"{name} must be a positive 32-bit integer.")


def engine_port() -> int:
    return int(os.environ.get("ENGINE_PORT", ENGINE_PORT))


def gunicorn_threads() -> int:
    load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)
    return _positive_int("GUNICORN_THREADS", GUNICORN_THREADS)


@dataclass(frozen=True)
class DatabaseSettings:
    pool_timeout: float = 1
    connect_timeout: int = 1
    read_timeout: Optional[int] = 5
    write_timeout: Optional[int] = 5

    @classmethod
    def from_env(cls) -> "DatabaseSettings":
        return cls(
            pool_timeout=_positive_seconds("DB_POOL_TIMEOUT", cls.pool_timeout),
            connect_timeout=_positive_int("DB_CONNECT_TIMEOUT", cls.connect_timeout),
            read_timeout=_positive_int("DB_READ_TIMEOUT", cls.read_timeout),
            write_timeout=_positive_int("DB_WRITE_TIMEOUT", cls.write_timeout),
        )


@dataclass(frozen=True)
class QueuePolicy:
    waiting_ttl: int
    child_timeout: int
    execution_timeout: int
    waiting_limit: int = 100

    @classmethod
    def from_env(cls, queue: QueueName, defaults: "QueuePolicy") -> "QueuePolicy":
        prefix = f"RQ_{queue.name}"
        policy = cls(
            waiting_ttl=_positive_int(f"{prefix}_WAITING_TTL", defaults.waiting_ttl),
            child_timeout=_positive_int(
                f"{prefix}_CHILD_TIMEOUT", defaults.child_timeout
            ),
            execution_timeout=_positive_int(
                f"{prefix}_EXECUTION_TIMEOUT", defaults.execution_timeout
            ),
            waiting_limit=_positive_int(
                f"{prefix}_WAITING_LIMIT", defaults.waiting_limit
            ),
        )
        if policy.execution_timeout - policy.child_timeout < RQ_CHILD_CLEANUP_MARGIN:
            raise ValueError(
                f"{prefix}_EXECUTION_TIMEOUT must leave {RQ_CHILD_CLEANUP_MARGIN} seconds for child cleanup."
            )
        return policy


@dataclass(frozen=True)
class JobSettings:
    emails: QueuePolicy = QueuePolicy(1800, 15, 20)
    weather: QueuePolicy = QueuePolicy(120, 25, 30)
    reports: QueuePolicy = QueuePolicy(300, 55, 60)
    status_ttl: int = 600
    failure_callback_timeout: int = 3
    admission_attempts: int = 8

    def validate_health(self) -> None:
        longest_child = max(
            policy.child_timeout
            for policy in (self.emails, self.weather, self.reports)
        )
        minimum_busy = longest_child + RQ_CHILD_CLEANUP_MARGIN
        if RQ_BUSY_HEARTBEAT_LIMIT < minimum_busy:
            raise ValueError(
                "RQ busy readiness must cover the longest supported child "
                "timeout plus cleanup time."
            )
        if RQ_WORKER_TTL < RQ_BUSY_HEARTBEAT_LIMIT:
            raise ValueError(
                "RQ_WORKER_TTL must not be shorter than busy readiness."
            )

    def policy(self, queue: QueueName) -> QueuePolicy:
        return getattr(self, queue.value)

    @classmethod
    def from_env(cls) -> "JobSettings":
        return cls(
            emails=QueuePolicy.from_env(QueueName.EMAILS, cls.emails),
            weather=QueuePolicy.from_env(QueueName.WEATHER, cls.weather),
            reports=QueuePolicy.from_env(QueueName.REPORTS, cls.reports),
            status_ttl=_positive_int("RQ_STATUS_TTL", cls.status_ttl),
            failure_callback_timeout=_positive_int(
                "RQ_FAILURE_CALLBACK_TIMEOUT", cls.failure_callback_timeout
            ),
        )


@dataclass(frozen=True)
class SmtpSettings:
    host: str
    port: int
    security: str
    username: str
    password: str = field(repr=False)
    sender: str
    timeout: float = 5

    @classmethod
    def from_env(cls) -> "SmtpSettings":
        username = os.environ.get("SMTP_USERNAME", "")
        return cls(
            host=os.environ.get("SMTP_HOST", "smtp.gmail.com"),
            port=_positive_int("SMTP_PORT", 587),
            security=os.environ.get("SMTP_SECURITY", "starttls"),
            username=username,
            password=os.environ.get("SMTP_PASSWORD", ""),
            sender=os.environ.get("SMTP_FROM") or username,
            timeout=_positive_seconds("SMTP_TIMEOUT", cls.timeout),
        )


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
            raise ValueError(
                "Set REDIS_URL to a valid redis:// or rediss:// URL without options."
            )
        for timeout in (self.connect_timeout, self.socket_timeout):
            if not math.isfinite(timeout) or timeout <= 0:
                raise ValueError("Redis timeouts must be positive numbers of seconds.")

    @classmethod
    def from_env(cls) -> "RedisSettings":
        return cls(
            url=os.environ.get("REDIS_URL", ""),
            connect_timeout=_positive_seconds(
                "REDIS_CONNECT_TIMEOUT", cls.connect_timeout
            ),
            socket_timeout=_positive_seconds(
                "REDIS_SOCKET_TIMEOUT", cls.socket_timeout
            ),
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

    @classmethod
    def from_env(cls) -> "WebSocketSettings":
        settings = cls(
            queue_size=_positive_int("WS_QUEUE_SIZE", cls.queue_size),
            auth_check_interval_seconds=_positive_seconds(
                "WS_AUTH_CHECK_INTERVAL", cls.auth_check_interval_seconds
            ),
            receive_timeout_seconds=_positive_seconds(
                "WS_RECEIVE_TIMEOUT", cls.receive_timeout_seconds
            ),
            write_timeout_seconds=_positive_seconds(
                "WS_WRITE_TIMEOUT", cls.write_timeout_seconds
            ),
            ping_interval_seconds=_positive_seconds(
                "WS_PING_INTERVAL", cls.ping_interval_seconds
            ),
            redis_poll_interval_seconds=_positive_seconds(
                "WS_REDIS_POLL_INTERVAL", cls.redis_poll_interval_seconds
            ),
            redis_heartbeat_interval_seconds=_positive_seconds(
                "WS_REDIS_HEARTBEAT_INTERVAL", cls.redis_heartbeat_interval_seconds
            ),
            redis_response_timeout_seconds=_positive_seconds(
                "WS_REDIS_RESPONSE_TIMEOUT", cls.redis_response_timeout_seconds
            ),
            redis_reconnect_initial_seconds=_positive_seconds(
                "WS_REDIS_RECONNECT_INITIAL", cls.redis_reconnect_initial_seconds
            ),
            redis_reconnect_max_seconds=_positive_seconds(
                "WS_REDIS_RECONNECT_MAX", cls.redis_reconnect_max_seconds
            ),
            redis_shutdown_timeout_seconds=_positive_seconds(
                "WS_REDIS_SHUTDOWN_TIMEOUT", cls.redis_shutdown_timeout_seconds
            ),
        )
        if (
            settings.redis_reconnect_initial_seconds
            > settings.redis_reconnect_max_seconds
        ):
            raise ValueError(
                "WS_REDIS_RECONNECT_INITIAL must not exceed WS_REDIS_RECONNECT_MAX."
            )
        return settings


DEFAULT_WEATHER_CACHE = WeatherCachePolicy(
    fresh_ttl_seconds=1800,
    last_good_ttl_seconds=172800,
    job_pointer_ttl_seconds=600,
    lock_ttl_seconds=10,
    retry_cooldown_seconds=30,
    min_enqueue_lease_seconds=5,
)


@dataclass(frozen=True)
class WeatherSettings:
    connect_timeout: float = CONNECT_TIMEOUT
    read_timeout: float = READ_TIMEOUT
    failure_threshold: int = FAILURE_THRESHOLD
    open_seconds: int = OPEN_SECONDS
    cache: WeatherCachePolicy = DEFAULT_WEATHER_CACHE

    def __post_init__(self) -> None:
        for name, timeout in (
            ("WEATHER_CONNECT_TIMEOUT", self.connect_timeout),
            ("WEATHER_READ_TIMEOUT", self.read_timeout),
        ):
            if not 0 < timeout <= RESPONSE_BUDGET_SECONDS:
                raise ValueError(
                    f"{name} must be between 0 and {RESPONSE_BUDGET_SECONDS} seconds, excluding 0."
                )
        if (
            not 0
            < self.cache.fresh_ttl_seconds
            < self.cache.last_good_ttl_seconds
            <= 2**31 - 1
        ):
            raise ValueError(
                "Weather TTLs must satisfy 0 < WEATHER_FRESH_TTL < WEATHER_STALE_TTL <= 2147483647."
            )
        if (
            not 0 < self.failure_threshold <= 2**31 - 1
            or not 0 < self.open_seconds <= 2**31 - 1
        ):
            raise ValueError(
                "BREAKER_FAILURE_THRESHOLD and BREAKER_OPEN_SECONDS must be positive 32-bit integers."
            )
        if not 0 < self.cache.min_enqueue_lease_seconds < self.cache.lock_ttl_seconds:
            raise ValueError(
                "WEATHER_MIN_ENQUEUE_LEASE must be shorter than WEATHER_LOCK_TTL."
            )

    def validate_reservation(self, jobs: JobSettings) -> None:
        minimum = (
            self.cache.lock_ttl_seconds
            + jobs.weather.waiting_ttl
            + jobs.weather.execution_timeout
            + RQ_DEQUEUE_TIMEOUT
            + jobs.failure_callback_timeout
        )
        if self.cache.job_pointer_ttl_seconds <= minimum:
            raise ValueError(
                f"WEATHER_JOB_POINTER_TTL must exceed {minimum} seconds "
                "(reservation, weather queue wait, execution and cleanup)."
            )

    @classmethod
    def from_env(cls) -> "WeatherSettings":
        defaults = cls.cache
        return cls(
            connect_timeout=_positive_seconds(
                "WEATHER_CONNECT_TIMEOUT", cls.connect_timeout
            ),
            read_timeout=_positive_seconds("WEATHER_READ_TIMEOUT", cls.read_timeout),
            failure_threshold=_positive_int(
                "BREAKER_FAILURE_THRESHOLD", cls.failure_threshold
            ),
            open_seconds=_positive_int("BREAKER_OPEN_SECONDS", cls.open_seconds),
            cache=WeatherCachePolicy(
                fresh_ttl_seconds=_positive_int(
                    "WEATHER_FRESH_TTL", defaults.fresh_ttl_seconds
                ),
                last_good_ttl_seconds=_positive_int(
                    "WEATHER_STALE_TTL", defaults.last_good_ttl_seconds
                ),
                job_pointer_ttl_seconds=_positive_int(
                    "WEATHER_JOB_POINTER_TTL", defaults.job_pointer_ttl_seconds
                ),
                lock_ttl_seconds=_positive_int(
                    "WEATHER_LOCK_TTL", defaults.lock_ttl_seconds
                ),
                retry_cooldown_seconds=_positive_int(
                    "WEATHER_RETRY_COOLDOWN", defaults.retry_cooldown_seconds
                ),
                min_enqueue_lease_seconds=_positive_int(
                    "WEATHER_MIN_ENQUEUE_LEASE", defaults.min_enqueue_lease_seconds
                ),
            ),
        )


@dataclass(frozen=True)
class AuthSettings:
    secret_key: str = field(repr=False)
    cookie_secure: bool = False
    trusted_proxy_cidrs: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if (
            not isinstance(self.secret_key, str)
            or not self.secret_key.strip()
            or len(self.secret_key.encode("utf-8")) < 32
        ):
            raise ValueError("JWT_SECRET_KEY must contain at least 32 bytes.")
        if type(self.cookie_secure) is not bool:
            raise ValueError("JWT_COOKIE_SECURE must be true or false.")
        try:
            for value in self.trusted_proxy_cidrs:
                ip_network(value, strict=False)
        except (ValueError, TypeError):
            raise ValueError(
                "AUTH_TRUSTED_PROXY_CIDRS must contain valid IP networks."
            ) from None

    @classmethod
    def from_env(cls) -> "AuthSettings":
        secure = os.environ.get("JWT_COOKIE_SECURE", "false").lower()
        if secure not in ("true", "false"):
            raise ValueError("JWT_COOKIE_SECURE must be true or false.")
        proxies = tuple(
            value.strip()
            for value in os.environ.get("AUTH_TRUSTED_PROXY_CIDRS", "").split(",")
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
    database: DatabaseSettings = field(default_factory=DatabaseSettings)
    jobs: JobSettings = field(default_factory=JobSettings)
    gunicorn_threads: int = GUNICORN_THREADS
    ranking_ttl_seconds: int = RANKING_TTL_SECONDS

    def __post_init__(self) -> None:
        self.weather.validate_reservation(self.jobs)
        self.jobs.validate_health()
        if not 1 <= self.ws_max_connections < self.gunicorn_threads:
            raise ValueError(
                "WS_MAX_CONNECTIONS must be positive and less than GUNICORN_THREADS."
            )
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
            origin.strip()
            for origin in os.environ.get("ALLOWED_ORIGINS", "").split(",")
            if origin.strip()
        )
        # Worker and seed also use these common settings, without JWT signing.
        # create_app loads/validates AuthSettings when composing the HTTP API.
        return cls(
            url,
            RedisSettings.from_env(),
            log_level,
            origins,
            _positive_int("WS_MAX_CONNECTIONS", cls.ws_max_connections),
            websocket=WebSocketSettings.from_env(),
            report_font_path=Path(
                os.environ.get("REPORT_FONT_PATH") or DEFAULT_REPORT_FONT_PATH
            ),
            weather=WeatherSettings.from_env(),
            database=DatabaseSettings.from_env(),
            jobs=JobSettings.from_env(),
            gunicorn_threads=gunicorn_threads(),
            ranking_ttl_seconds=_positive_int(
                "RANKING_CACHE_TTL", cls.ranking_ttl_seconds
            ),
        )
