from __future__ import annotations

import math
from datetime import datetime, timedelta

from sqlalchemy import select
from packages.core.time import utc_now
from packages.db.models import Artifact, FeeLine, Message, Quote, VehicleIdentitySnapshot
from services.pilot.lifecycle import enum_value
from services.pricing.clean_otd import compute_clean_otd
from services.ingest.conditions import offer_conditions, unresolved_condition_reasons


async def assess_quote(db, row, quote: Quote, *, now=None) -> dict:
    now = now or utc_now()
    reasons = []
    if quote.buyer_id != row.buyer_id or quote.vehicle_request_id != row.vehicle_request_id:
        raise ValueError("quote_not_found")
    total = quote.out_the_door_total
    if total is None or not math.isfinite(total) or total <= 0:
        reasons.append("written_total_missing")
    if enum_value(quote.status) != "verified" or quote.needs_clarification:
        reasons.append("quote_not_verified")
    if any(getattr(quote, field) is None for field in ("vehicle_price", "tax", "registration", "doc_fee")):
        reasons.append("itemization_incomplete")
    metadata = quote.raw_parser_output or {}
    conditions = offer_conditions(metadata.get("conditions"))
    reasons.extend(unresolved_condition_reasons(conditions))
    validity = metadata.get("valid_until")
    if not quote.created_at or quote.created_at > now or (not validity and quote.created_at < now - timedelta(hours=48)):
        reasons.append("quote_not_current")
    source = None
    if quote.source_message_id:
        message = await db.get(Message, quote.source_message_id)
        if message and message.buyer_id == row.buyer_id and enum_value(message.direction) == "inbound" and message.conversation_id == quote.conversation_id:
            source = {"message_id": message.id}
    if quote.source_artifact_id:
        artifact = await db.get(Artifact, quote.source_artifact_id)
        if artifact and artifact.buyer_id == row.buyer_id and artifact.vehicle_request_id == row.vehicle_request_id:
            source = {"artifact_id": artifact.id}
    if source is None:
        reasons.append("attributable_source_missing")
    identity = await db.get(VehicleIdentitySnapshot, quote.vehicle_identity_snapshot_id) if quote.vehicle_identity_snapshot_id else None
    scope = row.scope_snapshot
    matching = bool(identity and identity.vehicle_request_id == row.vehicle_request_id and identity.vin and not identity.unresolved_fields_json)
    if matching:
        for field, requested in (("make", "make"), ("model", "model"), ("year", "year_range"), ("trim_label", "trim"), ("drivetrain", "drivetrain")):
            matching = matching and str(getattr(identity, field) or "").casefold() == str(scope.get(requested) or "").casefold()
    if not matching:
        reasons.append("configuration_or_vin_unconfirmed")
    if scope.get("color_preferences") or scope.get("option_constraints"):
        # Decoding a VIN does not prove the agreed colors/options; require the
        # existing comparability assessment rather than inferring availability.
        if quote.comparability_status != "comparable":
            reasons.append("approved_colors_options_unconfirmed")
    if quote.comparability_status in {"non_comparable", "not_comparable", "blocked"}:
        reasons.append("not_comparable")
    if validity:
        try:
            expires = datetime.fromisoformat(str(validity).replace("Z", "+00:00"))
            if expires.tzinfo:
                from datetime import timezone
                expires = expires.astimezone(timezone.utc).replace(tzinfo=None)
            if expires <= now:
                reasons.append("expired")
        except ValueError:
            reasons.append("validity_unclear")
    fees = (await db.execute(select(FeeLine).where(FeeLine.quote_id == quote.id))).scalars().all()
    if any(enum_value(fee.line_type) == "finance_condition" for fee in fees):
        reasons.append("conditional_financing_unconfirmed")
    if quote.conditional_rebates_total:
        reasons.append("conditional_incentives_unconfirmed")
    financials = compute_clean_otd(quoted_otd=total if total is not None and math.isfinite(total) and total > 0 else 0, fees=fees)
    return {"quote_id": quote.id, "dealer_id": quote.dealer_id, "source": source,
            "usable": not reasons, "comparable": not reasons, "reasons": sorted(set(reasons)),
            "written_otd_cents": financials.quoted_otd_cents,
            "hypothetical_otd_cents": financials.clean_otd_cents,
            "hypothetical_reductions_are_not_dealer_agreements": True,
            "disputed_fees_cents": financials.suspicious_fees_cents,
            "validity_stated": bool(validity), "valid_until": str(validity)[:50] if validity else None,
            "identity_snapshot_id": identity.id if identity and identity.vehicle_request_id == row.vehicle_request_id else None,
            "conditions": conditions, "received_at": quote.created_at.isoformat() if quote.created_at else None}


async def quote_evidence(db, row, *, now=None) -> list[dict]:
    quotes = (await db.execute(select(Quote).where(Quote.buyer_id == row.buyer_id,
        Quote.vehicle_request_id == row.vehicle_request_id, Quote.dealer_id.in_(row.authorized_dealer_ids),
        Quote.status != "SUPERSEDED").order_by(Quote.id))).scalars().all()
    return [await assess_quote(db, row, quote, now=now) for quote in quotes]


def usable_offers(evidence: list[dict]) -> list[dict]:
    # Multiple VINs/replies from one dealer are not multiple collected offers.
    best = {}
    for offer in evidence:
        if offer["usable"] and (offer["dealer_id"] not in best or offer["written_otd_cents"] < best[offer["dealer_id"]]["written_otd_cents"]):
            best[offer["dealer_id"]] = offer
    return sorted(best.values(), key=lambda o: (o["written_otd_cents"], o["quote_id"]))
