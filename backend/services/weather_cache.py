"""Weather cache reads, refresh scheduling and retry policy."""

from dataclasses import dataclass
from enum import Enum
from time import monotonic
from typing import Optional, Protocol
from uuid import uuid4

from backend.services.cache import Cache, CacheUnavailable
from backend.services.job_queue import JobQueue, JobState, QueueName, QueueUnavailable
from backend.services.resource_ids import is_resource_number

_ACTIVE_JOB_STATES = (JobState.QUEUED, JobState.STARTED)


@dataclass(frozen=True)
class WeatherCachePolicy:
    fresh_ttl_seconds: int
    last_good_ttl_seconds: int
    job_pointer_ttl_seconds: int
    lock_ttl_seconds: int
    retry_cooldown_seconds: int
    min_enqueue_lease_seconds: int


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

    def release(self) -> bool: ...


class WeatherLockStore(Protocol):
    def acquire(
        self, key: str, token: str, ttl_seconds: int
    ) -> Optional[WeatherLockLease]: ...


class WeatherForecastWriter(Protocol):
    def store(
        self,
        fresh_key: str,
        last_good_key: str,
        payload: bytes,
        pointer_key: str,
        job_id: str,
        *,
        fresh_ttl_seconds: int,
        last_good_ttl_seconds: int,
    ) -> bool:
        """Publish both forecasts only if job_id still owns the reservation.

        Return False for expired or superseded work; raise CacheUnavailable
        on storage failure or an unknown outcome.
        """
        ...

    def mark_failure_if_current(
        self,
        pointer_key: str,
        retry_key: str,
        job_id: str,
        *,
        ttl_seconds: int,
    ) -> bool:
        """Atomically write cooldown only for the matching reservation."""
        ...


def weather_key(location_id: int, revision: int, suffix: str) -> str:
    if not is_resource_number(location_id):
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
        policy: WeatherCachePolicy,
    ) -> None:
        self._cache = cache
        self._locks = locks
        self._jobs = jobs
        self._writer = writer
        self._policy = policy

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
        job_id: str,
    ) -> bool:
        return self._writer.store(
            weather_key(location_id, revision, "fresh"),
            weather_key(location_id, revision, "last_good"),
            payload,
            weather_key(location_id, revision, "job"),
            job_id,
            fresh_ttl_seconds=self._policy.fresh_ttl_seconds,
            last_good_ttl_seconds=self._policy.last_good_ttl_seconds,
        )

    def mark_failure(self, location_id: int, revision: int, job_id: str) -> bool:
        try:
            return self._writer.mark_failure_if_current(
                weather_key(location_id, revision, "job"),
                weather_key(location_id, revision, "retry_after"),
                job_id,
                ttl_seconds=self._policy.retry_cooldown_seconds,
            )
        except CacheUnavailable:
            return False

    def is_current_job(
        self,
        location_id: int,
        revision: int,
        job_id: str,
    ) -> bool:
        """Return False for absent/replaced reservations; propagate cache failure."""
        if type(job_id) is not str or not job_id:
            return False
        try:
            expected = job_id.encode("ascii")
        except UnicodeEncodeError:
            return False
        return self._cache.get(weather_key(location_id, revision, "job")) == expected

    def reserve_refresh(self, location_id: int, revision: int) -> WeatherCacheSnapshot:
        observed = self.snapshot(location_id, revision)
        if observed.state == WeatherCacheState.FRESH or observed.refresh_pending:
            return observed

        lock_key = weather_key(location_id, revision, "lock")
        token = uuid4().hex
        deadline = monotonic() + self._policy.lock_ttl_seconds
        try:
            lease = self._locks.acquire(lock_key, token, self._policy.lock_ttl_seconds)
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

            if deadline - monotonic() < self._policy.min_enqueue_lease_seconds:
                return _fallback(stale)

            job_id = uuid4().hex
            if not lease.reserve_job(
                job_key,
                fresh_key,
                retry_key,
                pointer,
                job_id,
                ttl_seconds=self._policy.job_pointer_ttl_seconds,
                min_remaining_ms=1000 * self._policy.min_enqueue_lease_seconds,
            ):
                return _fallback(stale)

            if (
                deadline - monotonic() < self._policy.min_enqueue_lease_seconds
                or not lease.can_enqueue(
                    job_key,
                    fresh_key,
                    retry_key,
                    job_id,
                    min_remaining_ms=1000 * self._policy.min_enqueue_lease_seconds,
                )
                or deadline - monotonic() < self._policy.min_enqueue_lease_seconds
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
