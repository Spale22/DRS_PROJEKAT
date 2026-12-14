from typing import Optional, Protocol

from backend.services.errors import Unavailable


class CacheUnavailable(Unavailable):
    """The cache operation failed and its outcome may be unknown."""

    def __init__(self) -> None:
        super().__init__("Cache temporarily unavailable.")


class Cache(Protocol):
    """Binary values keyed by application-relative strings.

    Operations raise CacheUnavailable on backend failure.
    """

    def get(self, key: str) -> Optional[bytes]:
        """Read a value, returning None when the key is absent or expired."""
        ...

    def set(self, key: str, value: bytes, *, ttl_seconds: int) -> None:
        """Replace the value and its expiry atomically using a positive integer TTL."""
        ...

    def delete(self, key: str) -> bool:
        """Remove the key and return whether it existed."""
        ...
