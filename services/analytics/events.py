from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timedelta
import json
import logging
import math
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.time import utc_now
from packages.db.models import ProductEvent


logger = logging.getLogger(__name__)

SENSITIVE_PROPERTY_KEY_FRAGMENTS = (
    "email",
    "phone",
    "ssn",
    "token",
    "secret",
    "password",
    "authorization",
    "raw_text",
    "body_text",
    "body_html",
    "document",
    "blob",
    "file",
    "transcript",
    "webhook_payload",
)

MAX_ANALYTICS_STRING_LENGTH = 500


def _is_sensitive_key(key: str) -> bool:
    normalized = key.lower()
    return any(fragment in normalized for fragment in SENSITIVE_PROPERTY_KEY_FRAGMENTS)


def _json_safe_value(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, str)):
        if isinstance(value, str) and len(value) > MAX_ANALYTICS_STRING_LENGTH:
            return value[:MAX_ANALYTICS_STRING_LENGTH]
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, dict):
        return _sanitize_mapping(value)
    if isinstance(value, (list, tuple, set)):
        return [_json_safe_value(item) for item in value]
    return str(value)[:MAX_ANALYTICS_STRING_LENGTH]


def _sanitize_mapping(properties: dict[Any, Any]) -> dict[str, Any]:
    sanitized: dict[str, Any] = {}
    for raw_key, raw_value in properties.items():
        key = str(raw_key)
        if _is_sensitive_key(key):
            continue
        safe_value = _json_safe_value(raw_value)
        try:
            json.dumps(safe_value, allow_nan=False)
        except (TypeError, ValueError):
            safe_value = str(safe_value)[:MAX_ANALYTICS_STRING_LENGTH]
        sanitized[key] = safe_value
    return sanitized


def sanitize_product_event_properties(properties: dict[str, Any] | None) -> dict[str, Any]:
    if not properties:
        return {}
    if not isinstance(properties, dict):
        return {}
    return _sanitize_mapping(properties)


def _coerce_actor_type(actor_type: Any) -> str | None:
    if actor_type is None:
        return None
    value = getattr(actor_type, "value", actor_type)
    text = str(value).strip().lower()
    return text or None


async def record_product_event(
    db: AsyncSession,
    *,
    event_name: str,
    actor_type: Any = None,
    buyer_id: int | None = None,
    anonymous_id: str | None = None,
    vehicle_request_id: int | None = None,
    entity_type: str | None = None,
    entity_id: str | int | None = None,
    source: str | None = None,
    route: str | None = None,
    properties: dict[str, Any] | None = None,
    suppress_errors: bool = True,
) -> ProductEvent | None:
    event = ProductEvent(
        event_name=event_name,
        actor_type=_coerce_actor_type(actor_type),
        buyer_id=buyer_id,
        anonymous_id=anonymous_id,
        vehicle_request_id=vehicle_request_id,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        source=source,
        route=route,
        properties_json=sanitize_product_event_properties(properties),
    )
    if not suppress_errors:
        db.add(event)
        await db.flush()
        return event

    try:
        async with db.begin_nested():
            db.add(event)
            await db.flush()
    except Exception:
        logger.exception("Product analytics event write failed for %s", event_name)
        return None
    return event


async def build_product_event_summary(
    db: AsyncSession,
    *,
    since_hours: int = 168,
    event_name: str | None = None,
) -> dict[str, Any]:
    until = utc_now()
    since = until - timedelta(hours=since_hours)
    query = select(ProductEvent).where(ProductEvent.created_at >= since, ProductEvent.created_at <= until)
    if event_name:
        query = query.where(ProductEvent.event_name == event_name)
    result = await db.execute(query)
    events = result.scalars().all()

    counts_by_event = Counter(event.event_name for event in events)
    counts_by_day = Counter(
        (event.created_at.date().isoformat() if event.created_at else "unknown")
        for event in events
    )
    return {
        "since": since,
        "until": until,
        "total_count": len(events),
        "counts_by_event": dict(sorted(counts_by_event.items())),
        "counts_by_day": [
            {"day": day, "count": count}
            for day, count in sorted(counts_by_day.items())
        ],
    }
