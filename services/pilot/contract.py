from __future__ import annotations

import hashlib
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo


CENTRAL = ZoneInfo("America/Chicago")


def contract() -> dict:
    catalog = Path(__file__).resolve().parents[2] / "packages/core/launch_pricing.json"
    return json.loads(catalog.read_text(encoding="utf-8"))["pilot_contract"]


def digest(value: dict) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest()


def _observed(day: date) -> date:
    if day.weekday() == 5:
        return day - timedelta(days=1)
    if day.weekday() == 6:
        return day + timedelta(days=1)
    return day


def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    first = date(year, month, 1)
    return first + timedelta(days=(weekday - first.weekday()) % 7 + 7 * (n - 1))


def federal_holidays(year: int) -> set[date]:
    # Adjacent years cover New Year's Day observed on December 31.
    holidays = {_observed(date(y, m, d)) for y in (year - 1, year, year + 1)
                for m, d in ((1, 1), (6, 19), (7, 4), (11, 11), (12, 25))}
    holidays.update({_nth_weekday(year, 1, 0, 3), _nth_weekday(year, 2, 0, 3),
                     _nth_weekday(year, 9, 0, 1), _nth_weekday(year, 10, 0, 2),
                     _nth_weekday(year, 11, 3, 4)})
    last_may = date(year, 5, 31)
    holidays.add(last_may - timedelta(days=last_may.weekday()))
    return holidays


def business_deadline(start: datetime, days: int) -> datetime:
    """UTC-naive storage, preserving Central wall-clock time across DST."""
    if days < 0:
        raise ValueError("Business days cannot be negative")
    local = start.replace(tzinfo=timezone.utc).astimezone(CENTRAL) if start.tzinfo is None else start.astimezone(CENTRAL)
    remaining = days
    while remaining:
        local += timedelta(days=1)
        if local.weekday() < 5 and local.date() not in federal_holidays(local.year):
            remaining -= 1
    return local.astimezone(timezone.utc).replace(tzinfo=None)
