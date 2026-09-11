from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.enums import QuoteStatus, RequestStatus
from packages.db.models import Conversation, FeeLine, Message, Quote, VehicleRequest
from packages.schemas.core import QuoteParseResult
from services.ingest.parser import summarize_quote_components
from services.messaging.buyer_notifications import enqueue_new_quote_notification
from services.pricing.clean_otd import compute_clean_otd


async def persist_quote_parse(
    db: AsyncSession,
    *,
    conversation: Conversation,
    parsed: QuoteParseResult,
    source_message_id: int | None = None,
    source_artifact_id: str | None = None,
) -> Quote:
    source_message = (
        await db.get(Message, source_message_id)
        if source_message_id is not None
        else None
    )
    # Serialize revisions to a conversation and retain usable evidence when a
    # dealer sends an incomplete follow-up rather than a replacement offer.
    await db.execute(select(Conversation).where(Conversation.id == conversation.id).with_for_update())
    existing_result = await db.execute(select(Quote).where(Quote.conversation_id == conversation.id))
    for existing_quote in existing_result.scalars().all():
        if not parsed.is_ambiguous or existing_quote.status != QuoteStatus.VERIFIED:
            existing_quote.status = QuoteStatus.SUPERSEDED

    totals = summarize_quote_components(parsed)
    financials = compute_clean_otd(quoted_otd=parsed.out_the_door_total, fees=parsed.fees)
    quote = Quote(
        conversation_id=conversation.id,
        autopilot_outreach_run_id=(
            source_message.autopilot_outreach_run_id
            if source_message is not None
            else None
        ),
        autopilot_dealer_target_id=(
            source_message.autopilot_dealer_target_id
            if source_message is not None
            else None
        ),
        buyer_id=conversation.buyer_id,
        vehicle_request_id=conversation.vehicle_request_id,
        dealer_id=conversation.dealer_id,
        source_message_id=source_message_id,
        source_artifact_id=source_artifact_id,
        source_type="upload" if source_artifact_id else "email" if source_message_id else "parser_stub",
        vehicle_price=parsed.vehicle_price,
        dealer_discount=parsed.dealer_discount,
        manufacturer_incentives=parsed.manufacturer_incentives,
        dealer_addons_total=totals.dealer_addons_total,
        doc_fee=totals.doc_fee,
        tax=totals.tax,
        registration=totals.registration,
        other_fees_total=totals.other_fees_total,
        out_the_door_total=parsed.out_the_door_total,
        clean_out_the_door_total=financials.clean_otd_cents / 100,
        comparable_score=parsed.comparable_score,
        parse_confidence=parsed.parse_confidence,
        needs_clarification=parsed.is_ambiguous,
        clarification_reason=(
            "Quote is missing a reliable itemized total OTD or enough line-item detail."
            if parsed.is_ambiguous
            else None
        ),
        raw_parser_output=parsed.model_dump(mode="json"),
        status=QuoteStatus.VERIFIED if not parsed.is_ambiguous else QuoteStatus.DRAFT,
    )
    db.add(quote)
    await db.flush()

    for fee in parsed.fees:
        db.add(
            FeeLine(
                quote_id=quote.id,
                line_type=fee.type,
                label=fee.label,
                amount=fee.amount,
                is_mandatory=fee.is_mandatory,
                is_suspicious=fee.is_suspicious,
                needs_clarification=parsed.is_ambiguous,
                raw_text=fee.label,
            )
        )

    vehicle_request = await db.get(VehicleRequest, conversation.vehicle_request_id)
    if vehicle_request:
        vehicle_request.status = (
            RequestStatus.QUOTE_VERIFIED if not parsed.is_ambiguous else RequestStatus.QUOTE_PARSED
        )

    if parsed.vin:
        from services.pricing.intelligence import resolve_vehicle_snapshot

        identity_snapshot, _resolved = await resolve_vehicle_snapshot(
            db,
            vehicle_request_id=conversation.vehicle_request_id,
            vin=parsed.vin,
        )
        quote.vehicle_identity_snapshot_id = identity_snapshot.id

    if quote.status == QuoteStatus.VERIFIED:
        await enqueue_new_quote_notification(db, quote=quote)

    return quote
