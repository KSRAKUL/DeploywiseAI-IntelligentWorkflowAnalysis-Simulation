"""UTC time helpers shared by models, schemas and API serialization."""
from __future__ import annotations

from datetime import UTC, datetime


def utcnow() -> datetime:
    """Return the current time as a timezone-aware UTC datetime."""
    return datetime.now(UTC)


def iso_utc(value: datetime | None) -> str | None:
    """
    Serialize a datetime as ISO-8601 with an explicit UTC offset.

    SQLite drops timezone information, so naive values read back from the database
    are UTC. Without the offset, browsers would interpret them as local time.
    """
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat()
