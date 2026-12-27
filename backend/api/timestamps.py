"""UTC timestamps for HTTP responses."""

from datetime import datetime, timezone


def utc_timestamp(value: datetime, *, timespec: str = "seconds") -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return (
        value.astimezone(timezone.utc)
        .isoformat(timespec=timespec)
        .replace("+00:00", "Z")
    )
