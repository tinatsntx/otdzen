from __future__ import annotations

from datetime import UTC, datetime


def utc_now() -> datetime:
    """Return a naive UTC datetime to preserve existing DB/storage semantics."""
    return datetime.now(UTC).replace(tzinfo=None)


def utc_fromtimestamp(timestamp: int | float) -> datetime:
    """Return a naive UTC datetime from a UNIX timestamp."""
    return datetime.fromtimestamp(timestamp, UTC).replace(tzinfo=None)
