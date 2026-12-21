"""Weather cache reads, refresh scheduling and retry policy."""

from dataclasses import dataclass
from enum import Enum
from time import monotonic
from typing import Optional, Protocol
from uuid import uuid4

from backend.services.cache import Cache, CacheUnavailable
from backend.services.job_queue import JobQueue, JobState, QueueName, QueueUnavailable

WEATHER_FRESH_TTL_SECONDS = 1800
WEATHER_LAST_GOOD_TTL_SECONDS = 172800
WEATHER_JOB_POINTER_TTL_SECONDS = 600
WEATHER_LOCK_TTL_SECONDS = 10
WEATHER_RETRY_COOLDOWN_SECONDS = 30
WEATHER_ENQUEUE_MIN_LEASE_SECONDS = 5

_ACTIVE_JOB_STATES = (JobState.QUEUED, JobState.STARTED)


class WeatherCacheState(str, Enum):
    FRESH = "fresh"
    STALE = "stale"
    PENDING = "pending"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class WeatherCacheSnapshot:
    state: WeatherCacheState
    payload: Optional[bytes] = None
    job_id: Optional[str] = None

    @property
    def refresh_pending(self) -> bool:
        return self.job_id is not None


class WeatherLockLease(Protocol):
    def reserve_job(
        self,
        pointer_key: str,
        fresh_key: str,
        retry_key: str,
        expected_pointer: Optional[bytes],
        job_id: str,
        *,
        ttl_seconds: int,
        min_remaining_ms: int,
    ) -> bool:
        """Replace the expected pointer only while the lease is valid."""
        ...

    def can_enqueue(
        self,
        pointer_key: str,
        fresh_key: str,
        retry_key: str,
        job_id: str,
        *,
        min_remaining_ms: int,
    ) -> bool:
        """Recheck ownership, pointer and lease budget immediately before enqueue."""
        ...

    def discard_job(self, pointer_key: str, job_id: str) -> bool:
        """Delete a matching pointer only while this lease owns the lock."""
        ...

    def release(self) -> bool:
        ...


class WeatherLockStore(Protocol):
    def acquire(
        self, key: str, token: str, ttl_seconds: int
    ) -> Optional[WeatherLockLease]:
        ...


class WeatherForecastWriter(Protocol):
    def store(
        self,
        fresh_key: str,
        last_good_key: str,
        payload: bytes,
        *,
        fresh_ttl_seconds: int,
        last_good_ttl_seconds: int,
    ) -> None:
        """Publish both forecast entries with their respective expiries atomically.

        Raise CacheUnavailable on storage failure or an unknown outcome.
        """
        ...


def weather_key(location_id: int, revision: int, suffix: str) -> str:
    if type(location_id) is not int or location_id <= 0:
        raise ValueError("Location ID must be a positive integer.")
    if type(revision) is not int or revision <= 0:
        raise ValueError("Weather revision must be a positive integer.")
    return f"weather:{location_id}:{revision}:{suffix}"


def _pointer_id(pointer: Optional[bytes]) -> Optional[str]:
    if not pointer:
        return None
    try:
        return pointer.decode("ascii")
    except UnicodeDecodeError:
        return None


def _fallback(
    stale: Optional[bytes], job_id: Optional[str] = None
) -> WeatherCacheSnapshot:
    if stale is not None:
        return WeatherCacheSnapshot(WeatherCacheState.STALE, stale, job_id)
    if job_id is not None:
        return WeatherCacheSnapshot(WeatherCacheState.PENDING, job_id=job_id)
    return WeatherCacheSnapshot(WeatherCacheState.UNAVAILABLE)


class WeatherCacheService:
    def __init__(
        self,
        cache: Cache,
        locks: WeatherLockStore,
        jobs: JobQueue,
        writer: WeatherForecastWriter,
        *,
        fresh_ttl_seconds: int = WEATHER_FRESH_TTL_SECONDS,
        last_good_ttl_seconds: int = WEATHER_LAST_GOOD_TTL_SECONDS,
    ) -> None:
        self._cache = cache
        self._locks = locks
        self._jobs = jobs
        self._writer = writer
        self._fresh_ttl_seconds = fresh_ttl_seconds
        self._last_good_ttl_seconds = last_good_ttl_seconds

    def snapshot(self, location_id: int, revision: int) -> WeatherCacheSnapshot:
        return self._read_snapshot(location_id, revision)

    def _read_snapshot(
        self,
        location_id: int,
        revision: int,
        stale: Optional[bytes] = None,
    ) -> WeatherCacheSnapshot:
        try:
            fresh = self._cache.get(weather_key(location_id, revision, "fresh"))
            if fresh is not None:
                return WeatherCacheSnapshot(WeatherCacheState.FRESH, payload=fresh)

            stale = self._cache.get(weather_key(location_id, revision, "last_good"))
            pointer = self._cache.get(weather_key(location_id, revision, "job"))
            job_id = _pointer_id(pointer)
            if job_id is not None and self._jobs.status(job_id) in _ACTIVE_JOB_STATES:
                return _fallback(stale, job_id)
        except (CacheUnavailable, QueueUnavailable):
            # A failed status lookup must not discard already-read data.
            pass
        return _fallback(stale)

    def store_success(
        self,
        location_id: int,
        revision: int,
        payload: bytes,
    ) -> bool:
        try:
            self._writer.store(
                weather_key(location_id, revision, "fresh"),
                weather_key(location_id, revision, "last_good"),
                payload,
                fresh_ttl_seconds=self._fresh_ttl_seconds,
                last_good_ttl_seconds=self._last_good_ttl_seconds,
            )
            return True
        except CacheUnavailable:
            return False

    def mark_failure(self, location_id: int, revision: int) -> bool:
        try:
            self._cache.set(
                weather_key(location_id, revision, "retry_after"),
                b"1",
                ttl_seconds=WEATHER_RETRY_COOLDOWN_SECONDS,
            )
            return True
        except CacheUnavailable:
            return False

    def is_current_job(
        self,
        location_id: int,
        revision: int,
        job_id: str,
    ) -> bool:
        try:
            pointer = self._cache.get(weather_key(location_id, revision, "job"))
            return (
                pointer is not None
                and type(job_id) is str
                and bool(job_id)
                and pointer == job_id.encode("ascii")
            )
        except (CacheUnavailable, UnicodeEncodeError):
            return False

    def reserve_refresh(self, location_id: int, revision: int) -> WeatherCacheSnapshot:
        observed = self.snapshot(location_id, revision)
        if observed.state == WeatherCacheState.FRESH or observed.refresh_pending:
            return observed

        lock_key = weather_key(location_id, revision, "lock")
        token = uuid4().hex
        deadline = monotonic() + WEATHER_LOCK_TTL_SECONDS
        try:
            lease = self._locks.acquire(lock_key, token, WEATHER_LOCK_TTL_SECONDS)
        except CacheUnavailable:
            lease = None

        if lease is None:
            return self._read_snapshot(location_id, revision, observed.payload)

        try:
            result = self._reserve_locked(
                location_id, revision, lease, deadline, observed.payload
            )
        finally:
            try:
                lease.release()
            except CacheUnavailable:
                pass

        if result.state == WeatherCacheState.FRESH or result.refresh_pending:
            return result
        return self._read_snapshot(location_id, revision, result.payload)

    def _reserve_locked(
        self,
        location_id: int,
        revision: int,
        lease: WeatherLockLease,
        deadline: float,
        stale: Optional[bytes],
    ) -> WeatherCacheSnapshot:
        fresh_key = weather_key(location_id, revision, "fresh")
        job_key = weather_key(location_id, revision, "job")
        retry_key = weather_key(location_id, revision, "retry_after")
        try:
            fresh = self._cache.get(fresh_key)
            if fresh is not None:
                return WeatherCacheSnapshot(WeatherCacheState.FRESH, payload=fresh)

            stale = self._cache.get(weather_key(location_id, revision, "last_good"))
            pointer = self._cache.get(job_key)
            existing_job = _pointer_id(pointer)
            if existing_job is not None:
                if self._jobs.status(existing_job) in _ACTIVE_JOB_STATES:
                    return _fallback(stale, existing_job)

            if self._cache.get(retry_key) is not None:
                return _fallback(stale)

            if deadline - monotonic() < WEATHER_ENQUEUE_MIN_LEASE_SECONDS:
                return _fallback(stale)

            job_id = uuid4().hex
            if not lease.reserve_job(
                job_key,
                fresh_key,
                retry_key,
                pointer,
                job_id,
                ttl_seconds=WEATHER_JOB_POINTER_TTL_SECONDS,
                min_remaining_ms=1000 * WEATHER_ENQUEUE_MIN_LEASE_SECONDS,
            ):
                return _fallback(stale)

            if (
                deadline - monotonic() < WEATHER_ENQUEUE_MIN_LEASE_SECONDS
                or not lease.can_enqueue(
                    job_key, fresh_key, retry_key, job_id,
                    min_remaining_ms=1000 * WEATHER_ENQUEUE_MIN_LEASE_SECONDS,
                )
                or deadline - monotonic() < WEATHER_ENQUEUE_MIN_LEASE_SECONDS
            ):
                lease.discard_job(job_key, job_id)
                return _fallback(stale)

            try:
                queued_id = self._jobs.enqueue(
                    QueueName.WEATHER,
                    location_id,
                    revision,
                    job_id,
                    job_id=job_id,
                )
                if queued_id != job_id:
                    raise QueueUnavailable()
            except QueueUnavailable:
                if self._jobs.status(job_id) in _ACTIVE_JOB_STATES:
                    return _fallback(stale, job_id)
                lease.discard_job(job_key, job_id)
                return _fallback(stale)

            return _fallback(stale, job_id)
        except (CacheUnavailable, QueueUnavailable):
            return _fallback(stale)
