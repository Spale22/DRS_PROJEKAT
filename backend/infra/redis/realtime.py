from __future__ import annotations

import json
from logging import Logger
from threading import Event, Lock, Thread
from time import monotonic
from typing import TYPE_CHECKING, Callable, Mapping, Optional

from redis import Redis
from redis.exceptions import RedisError, TimeoutError

from backend.infra.notifications.connections import Connections
from backend.infra.redis.keys import redis_key
from backend.services.realtime import (
    CATCH_CREATED,
    ROLE_REQUEST_CREATED,
    SESSION_REVOKED,
    FollowerReader,
    event_payload,
)


if TYPE_CHECKING:
    from backend.bootstrap.config import WebSocketSettings


EVENT_CHANNEL = redis_key("ws:events")


class RedisEventPublisher:
    def __init__(self, redis: Redis, logger: Logger):
        self._redis = redis
        self._logger = logger

    def publish_event(self, event_type: str, data: Mapping[str, str]) -> bool:
        payload = json.dumps(event_payload(event_type, data), separators=(",", ":"))
        try:
            return self._redis.publish(EVENT_CHANNEL, payload) > 0
        except RedisError:
            self._logger.warning("Could not publish real-time event to Redis.")
            return False


class RedisEventListener:
    def __init__(
        self,
        redis: Redis,
        connections: Connections,
        logger: Logger,
        settings: WebSocketSettings,
        *,
        list_follower_ids: FollowerReader | None = None,
    ):
        self._redis = redis
        self._connections = connections
        self._logger = logger
        self._settings = settings
        self._list_follower_ids = list_follower_ids
        self._stop = Event()
        self._lock = Lock()
        self._thread: Optional[Thread] = None

    def start(self, worker_stopping: Callable[[], bool] = lambda: False) -> None:
        with self._lock:
            if self._thread is None and not self._stop.is_set():
                self._thread = Thread(
                    target=self._run,
                    args=(worker_stopping,),
                    name="redis-ws-listener",
                    daemon=True,
                )
                self._thread.start()

    def stop(self) -> None:
        with self._lock:
            self._stop.set()
            self._connections.disconnected(stopping=True)
            thread = self._thread
        if thread is not None:
            thread.join(timeout=self._settings.redis_shutdown_timeout_seconds)
            if thread.is_alive():
                self._logger.warning(
                    "Redis real-time listener exceeded the shutdown deadline."
                )

    def _run(self, worker_stopping: Callable[[], bool]) -> None:
        def stopping() -> bool:
            return self._stop.is_set() or worker_stopping()

        settings = self._settings
        delay = settings.redis_reconnect_initial_seconds
        try:
            while not stopping():
                try:
                    with self._redis.pubsub() as subscription:
                        subscription.subscribe(EVENT_CHANNEL)
                        deadline = monotonic() + settings.redis_response_timeout_seconds
                        next_ping = None
                        while not stopping():
                            message = subscription.get_message(
                                timeout=settings.redis_poll_interval_seconds
                            )
                            now = monotonic()
                            if message:
                                if message["type"] == "subscribe":
                                    self._connections.subscribed()
                                    delay = settings.redis_reconnect_initial_seconds
                                    deadline, next_ping = (
                                        None,
                                        now + settings.redis_heartbeat_interval_seconds,
                                    )
                                elif message["type"] == "pong":
                                    deadline, next_ping = (
                                        None,
                                        now + settings.redis_heartbeat_interval_seconds,
                                    )
                                elif message["type"] == "message":
                                    self._dispatch(message["data"])
                            if deadline is not None and now >= deadline:
                                raise TimeoutError("Redis Pub/Sub response timed out.")
                            if next_ping is not None and now >= next_ping:
                                subscription.ping("ws")
                                deadline, next_ping = (
                                    now + settings.redis_response_timeout_seconds,
                                    None,
                                )
                except (RedisError, OSError):
                    if stopping():
                        break
                    self._connections.disconnected()
                    self._logger.warning(
                        "Redis real-time subscription interrupted. Retrying in %gs.",
                        delay,
                    )
                    retry_at = monotonic() + delay
                    while not stopping() and (remaining := retry_at - monotonic()) > 0:
                        self._stop.wait(
                            min(remaining, settings.redis_poll_interval_seconds)
                        )
                    delay = min(delay * 2, settings.redis_reconnect_max_seconds)
        finally:
            self._connections.disconnected(stopping=True)

    def _dispatch(self, raw: bytes) -> None:
        if not isinstance(raw, bytes) or len(raw) > self._settings.max_event_bytes:
            return
        try:
            payload = json.loads(raw)
            if not isinstance(payload, dict) or payload.keys() != {"type", "data"}:
                return
            if not isinstance(payload["data"], dict):
                return
            event = event_payload(payload["type"], payload["data"])
        except (ValueError, RecursionError):
            return

        if event["type"] == SESSION_REVOKED:
            self._connections.revoke(event["data"]["session_id"])
        elif event["type"] == ROLE_REQUEST_CREATED:
            self._connections.send_to_role(
                "admin", json.dumps(event, separators=(",", ":"))
            )
        elif event["type"] == CATCH_CREATED and self._list_follower_ids is not None:
            connected = self._connections.connected_user_ids()
            if not connected:
                return
            try:
                followers = self._list_follower_ids(
                    event["data"]["location_id"], candidate_ids=connected
                )
                recipients = set(followers)
            except Exception:
                self._logger.warning("Could not resolve catch notification followers.")
                return
            self._connections.send_to_users(
                recipients, json.dumps(event, separators=(",", ":"))
            )
