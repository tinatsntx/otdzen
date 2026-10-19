"""Closed audit metadata and a read-only projection of existing funnel records."""
from __future__ import annotations

from collections import defaultdict
from datetime import datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.db.models import AutopilotActivationPayment, Buyer, ProductEvent, Purchase, VehicleRequest
from services.api.internal_records import is_internal_buyer_record

ACQUISITION_SOURCES = frozenset({"unattributed", "direct", "google", "bing", "facebook", "instagram", "x", "referral", "other"})
TRAFFIC_TYPES = frozenset({"public", "internal", "test"})
AUDIT_STARTED = "public_quote_audit_started"
AUDIT_COMPLETED = "public_quote_audit_completed"
AUDIT_IMPORTED = "public_quote_audit_converted_to_request"
AUDIT_BOOLEAN_FIELDS = {
    AUDIT_STARTED: frozenset({"pasted_text_present", "upload_present", "vehicle_hint_present"}),
    AUDIT_COMPLETED: frozenset({"artifact_present", "quoted_otd_present", "clean_otd_present", "useful_result"}),
}
AUDIT_ENUM_FIELDS = {
    "acquisition_source": ACQUISITION_SOURCES,
    "traffic_type": TRAFFIC_TYPES,
    "confidence_tier": frozenset({"low", "medium", "high"}),
    "source_kind": frozenset({"text", "file", "application/pdf", "image/png", "image/jpeg", "image/webp", "text/plain", "text/html", "message/rfc822"}),
}
FUNNEL_COUNTERS = (
    "audit_started", "audit_completed", "useful_result",
    "deal_check_checkout_started", "deal_check_paid", "deal_check_refunded",
    "pilot_checkout_started", "pilot_paid", "pilot_refunded",
)


def acquisition_source(value: Any) -> str:
    # Exact enum matching only. Never persist or return arbitrary campaign text.
    return value if isinstance(value, str) and value in ACQUISITION_SOURCES else "unattributed"


def traffic_type(value: Any) -> str:
    return value if isinstance(value, str) and value in TRAFFIC_TYPES else "public"


def sanitize_audit_funnel_properties(event_name: str, properties: Any) -> dict[str, Any]:
    if not isinstance(properties, dict):
        return {}
    result = {}
    for key in AUDIT_BOOLEAN_FIELDS[event_name]:
        if type(properties.get(key)) is bool:
            result[key] = properties[key]
    enum_keys = {"acquisition_source", "traffic_type"}
    if event_name == AUDIT_COMPLETED:
        enum_keys.update({"source_kind", "confidence_tier"})
        for key in ("suspicious_flag_count", "missing_line_count"):
            value = properties.get(key)
            if type(value) is int and 0 <= value <= 100:
                result[key] = value
    for key in enum_keys:
        value = properties.get(key)
        if isinstance(value, str) and value in AUDIT_ENUM_FIELDS[key]:
            result[key] = value
    return result


async def build_funnel_summary(db: AsyncSession, *, since: datetime, until: datetime) -> list[dict[str, Any]]:
    # Existing opaque operational references are used for joins only. The output
    # has closed source names and aggregate counters, never record identifiers.
    from services.analytics.events import _exclude_internal_product_events

    events = list((await db.scalars(select(ProductEvent).where(
        ProductEvent.event_name.in_((AUDIT_STARTED, AUDIT_COMPLETED, AUDIT_IMPORTED)),
        ProductEvent.created_at <= until,
    ).order_by(ProductEvent.created_at, ProductEvent.id))).all())
    public_events, _ = await _exclude_internal_product_events(db, events)
    public_ids = {event.id for event in public_events}
    excluded_sessions = {
        event.anonymous_id for event in events
        if event.anonymous_id and (
            event.id not in public_ids
            or traffic_type((event.properties_json or {}).get("traffic_type")) != "public"
        )
    }
    sources = {}
    for event in events:
        if event.anonymous_id and event.event_name == AUDIT_STARTED:
            sources.setdefault(event.anonymous_id, acquisition_source((event.properties_json or {}).get("acquisition_source")))

    rows = defaultdict(lambda: dict.fromkeys(FUNNEL_COUNTERS, 0))
    seen_audits = set()
    for event in public_events:
        if event.event_name not in AUDIT_BOOLEAN_FIELDS or not since <= event.created_at <= until:
            continue
        if event.anonymous_id in excluded_sessions:
            continue
        identity = event.anonymous_id or f"legacy-event-{event.id}"
        key = (identity, event.event_name)
        if key in seen_audits:
            continue
        seen_audits.add(key)
        source = sources.get(event.anonymous_id, acquisition_source((event.properties_json or {}).get("acquisition_source")))
        row = rows[source]
        row["audit_started" if event.event_name == AUDIT_STARTED else "audit_completed"] += 1
        if event.event_name == AUDIT_COMPLETED and (event.properties_json or {}).get("useful_result") is True:
            row["useful_result"] += 1

    imports_by_scope = defaultdict(list)
    for event in events:
        if event.event_name == AUDIT_IMPORTED and event.anonymous_id:
            imports_by_scope[(event.buyer_id, None)].append(event)
            if event.vehicle_request_id is not None:
                imports_by_scope[(event.buyer_id, event.vehicle_request_id)].append(event)
    seen_payments = set()
    for model, package_filter in (
        (Purchase, (Purchase.package_id == "deal_check_pass") & (Purchase.amount_cents == 1900)),
        (AutopilotActivationPayment, AutopilotActivationPayment.amount_cents == 9900),
    ):
        records = (await db.execute(select(model, Buyer, VehicleRequest).join(
            Buyer, model.buyer_id == Buyer.id,
        ).outerjoin(VehicleRequest, model.vehicle_request_id == VehicleRequest.id).where(
            package_filter, model.provider == "stripe", model.mode == "live", model.currency == "usd",
            or_(*[getattr(model, field).between(since, until) for field in ("checkout_created_at", "paid_at", "refunded_at")]),
        ).order_by(model.id))).all()
        for payment, buyer, vehicle_request in records:
            if is_internal_buyer_record(buyer) or (
                vehicle_request is not None and vehicle_request.buyer_id != buyer.id
            ):
                continue
            # Freeze attribution at checkout time. Request-scoped purchases must
            # match that request; account purchases use the latest prior import.
            cutoff = payment.checkout_created_at or payment.created_at
            imported = next((event for event in reversed(imports_by_scope[(buyer.id, payment.vehicle_request_id)])
                             if event.created_at <= cutoff), None)
            if imported is not None and imported.anonymous_id in excluded_sessions:
                continue
            source = sources.get(imported.anonymous_id, "unattributed") if imported else "unattributed"
            prefix = "deal_check" if model is Purchase else "pilot"
            row = rows[source]
            for field, counter in (("checkout_created_at", "checkout_started"), ("paid_at", "paid"), ("refunded_at", "refunded")):
                timestamp = getattr(payment, field)
                if timestamp is None or not since <= timestamp <= until:
                    continue
                # Replayed/different provider event IDs cannot inflate a stage.
                identity = payment.payment_intent_id or (model.__tablename__, payment.id)
                key = (prefix, counter, identity)
                if key not in seen_payments:
                    seen_payments.add(key)
                    row[f"{prefix}_{counter}"] += 1
    return [{"acquisition_source": source, **rows[source]} for source in sorted(rows)]
