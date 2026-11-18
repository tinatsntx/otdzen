from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timedelta
import json
import logging
import math
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.time import utc_now
from packages.db.models import Buyer, ProductEvent, VehicleRequest
from services.api.internal_records import is_internal_buyer_record
from services.analytics.funnel import (
    AUDIT_BOOLEAN_FIELDS,
    DEAL_CHECK_BUY_INTENT,
    build_funnel_summary,
    sanitize_audit_funnel_properties,
    sanitize_deal_check_intent_properties,
)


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

SAFE_SENSITIVE_PROPERTY_KEYS = frozenset(
    {
        "email_draft_created",
        "email_provider_called",
    }
)

MAX_ANALYTICS_STRING_LENGTH = 500


def _is_sensitive_key(key: str) -> bool:
    normalized = key.lower()
    if normalized in SAFE_SENSITIVE_PROPERTY_KEYS:
        return False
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
    if event_name in AUDIT_BOOLEAN_FIELDS:
        # Audit envelope is closed too: only the existing random audit reference
        # may link records. Caller-supplied identities, routes and sources drop.
        session_id = anonymous_id if isinstance(anonymous_id, str) and re.fullmatch(r"pa_[A-Za-z0-9_-]{16}", anonymous_id) else None
        actor_type, buyer_id, vehicle_request_id = "system", None, None
        anonymous_id = entity_id = session_id
        entity_type, source, route = "public_audit_session", "public_quote_audit", "/api/public/quote-audit"
        event_properties = sanitize_audit_funnel_properties(event_name, properties)
    elif event_name == DEAL_CHECK_BUY_INTENT:
        event_properties = sanitize_deal_check_intent_properties(properties)
        if "source_section" not in event_properties:
            return None
        # The intent can never be joined to a buyer, session or URL, even if
        # an internal caller accidentally supplies that metadata.
        actor_type, buyer_id, anonymous_id, vehicle_request_id = "system", None, None, None
        entity_type = entity_id = source = route = None
    else:
        event_properties = sanitize_product_event_properties(properties)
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
        properties_json=event_properties,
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
    events, excluded_internal_count = await _exclude_internal_product_events(db, events)

    counts_by_event = Counter(event.event_name for event in events)
    counts_by_day = Counter(
        (event.created_at.date().isoformat() if event.created_at else "unknown")
        for event in events
    )
    return {
        "since": since,
        "until": until,
        "total_count": len(events),
        "excluded_internal_count": excluded_internal_count,
        "counts_by_event": dict(sorted(counts_by_event.items())),
        "counts_by_day": [
            {"day": day, "count": count}
            for day, count in sorted(counts_by_day.items())
        ],
        "funnel_by_source": await build_funnel_summary(db, since=since, until=until) if event_name is None else [],
    }


async def _exclude_internal_product_events(
    db: AsyncSession,
    events: list[ProductEvent],
) -> tuple[list[ProductEvent], int]:
    if not events:
        return events, 0

    buyer_ids: set[int] = set()
    request_ids: set[int] = set()
    for event in events:
        if event.buyer_id is not None:
            buyer_ids.add(int(event.buyer_id))
        if event.vehicle_request_id is not None:
            request_ids.add(int(event.vehicle_request_id))
        if event.entity_id is not None and event.entity_type:
            entity_id = _parse_int_id(event.entity_id)
            if entity_id is None:
                continue
            normalized_entity_type = event.entity_type.strip().lower()
            if normalized_entity_type in {"buyer", "buyers"}:
                buyer_ids.add(entity_id)
            elif normalized_entity_type in {"vehicle_request", "vehicle_requests", "request", "requests"}:
                request_ids.add(entity_id)

    requests_by_id: dict[int, VehicleRequest] = {}
    if request_ids:
        request_result = await db.execute(select(VehicleRequest).where(VehicleRequest.id.in_(request_ids)))
        requests_by_id = {int(request.id): request for request in request_result.scalars().all()}
        buyer_ids.update(int(request.buyer_id) for request in requests_by_id.values() if request.buyer_id is not None)

    buyers_by_id: dict[int, Buyer] = {}
    if buyer_ids:
        buyer_result = await db.execute(select(Buyer).where(Buyer.id.in_(buyer_ids)))
        buyers_by_id = {int(buyer.id): buyer for buyer in buyer_result.scalars().all()}

    filtered: list[ProductEvent] = []
    excluded_count = 0
    for event in events:
        event_buyer = buyers_by_id.get(int(event.buyer_id)) if event.buyer_id is not None else None
        event_request = requests_by_id.get(int(event.vehicle_request_id)) if event.vehicle_request_id is not None else None
        request_buyer = (
            buyers_by_id.get(int(event_request.buyer_id))
            if event_request is not None and event_request.buyer_id is not None
            else None
        )
        entity_buyer: Buyer | None = None
        entity_request_buyer: Buyer | None = None
        entity_id = _parse_int_id(event.entity_id)
        normalized_entity_type = (event.entity_type or "").strip().lower()
        if entity_id is not None and normalized_entity_type in {"buyer", "buyers"}:
            entity_buyer = buyers_by_id.get(entity_id)
        elif entity_id is not None and normalized_entity_type in {"vehicle_request", "vehicle_requests", "request", "requests"}:
            entity_request = requests_by_id.get(entity_id)
            entity_request_buyer = (
                buyers_by_id.get(int(entity_request.buyer_id))
                if entity_request is not None and entity_request.buyer_id is not None
                else None
            )

        if (
            is_internal_buyer_record(event_buyer)
            or is_internal_buyer_record(request_buyer)
            or is_internal_buyer_record(entity_buyer)
            or is_internal_buyer_record(entity_request_buyer)
        ):
            excluded_count += 1
            continue
        filtered.append(event)

    return filtered, excluded_count


def _parse_int_id(value: str | int | None) -> int | None:
    if value is None:
        return None
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None
