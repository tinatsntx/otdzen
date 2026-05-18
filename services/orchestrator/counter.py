import logging

from packages.core.enums import FeeLineType
from packages.db.models import Quote, VehicleRequest, Conversation, Message, MessageDirection, ConversationChannel, ConversationState, FeeLine
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from services.messaging.templates import OUTBOUND_TEMPLATE_VERSION, render_counter_request, render_hold_notice
from services.pricing.clean_otd import compute_clean_otd
from services.pricing.money import cents_to_float, money_to_cents

logger = logging.getLogger("otdzen.counter")


def _flagged_fee_items(fees: list[FeeLine]) -> tuple[str, ...]:
    items: list[str] = []
    for fee in fees:
        if isinstance(fee.line_type, FeeLineType):
            line_type = fee.line_type
        else:
            raw_line_type = str(fee.line_type)
            line_type = FeeLineType.__members__.get(raw_line_type) or FeeLineType(raw_line_type.lower())
        if not (fee.is_suspicious or (line_type == FeeLineType.ADDON and not fee.is_mandatory)):
            continue
        label = (fee.label or "dealer add-on").strip()
        amount = float(fee.amount or 0)
        reason = "flagged as a removable dealer add-on, not a tax/title/registration fee"
        items.append(f"{label} (${amount:,.2f}) - {reason}")
    return tuple(items[:4])


async def evaluate_quote_and_draft_counter(quote: Quote, request: VehicleRequest, conversation: Conversation, db: AsyncSession) -> Message | None:
    """
    Evaluates a verified quote against the buyer's target OTD.
    Drafts the immediate dealer reply: a counter when the quote is high, or
    a receipt/review note when the quote is already at or below target.
    """
    fee_result = await db.execute(select(FeeLine).where(FeeLine.quote_id == quote.id).order_by(FeeLine.id.asc()))
    fees = fee_result.scalars().all()
    financials = compute_clean_otd(quoted_otd=quote.out_the_door_total, fees=fees)
    evaluated_otd = quote.clean_out_the_door_total or cents_to_float(financials.clean_otd_cents)
    logger.info(f"Evaluating Quote {quote.id} (Clean OTD: ${evaluated_otd}) against Target: ${request.target_otd}")

    if evaluated_otd <= request.target_otd:
        logger.info(f"Quote {quote.id} meets target! Ready for buyer review.")
        rendered_template = render_hold_notice(
            request,
            thread_subject=conversation.subject_line,
        )
        reason = "quote_receipt_target_met"
        conversation.state = ConversationState.AWAITING_BUYER
    else:
        logger.info("Quote is too high. Drafting counter-offer...")

        overage_cents = money_to_cents(evaluated_otd) - money_to_cents(request.target_otd)
        tone = "firm" if overage_cents > 400000 else "collaborative"

        rendered_template = render_counter_request(
            request,
            evaluated_otd=evaluated_otd,
            counter_otd=request.target_otd,
            flagged_fee_items=_flagged_fee_items(fees),
            thread_subject=conversation.subject_line,
        )
        reason = f"counter_{tone}"

    msg = Message(
        conversation_id=conversation.id,
        direction=MessageDirection.OUTBOUND,
        channel=ConversationChannel.EMAIL,
        provider="sendgrid",
        subject=rendered_template.subject,
        body_text=rendered_template.body_text,
        body_html=rendered_template.body_html,
        raw_payload={
            "render": {
                **rendered_template.render_metadata,
                "source_quote_id": quote.id,
                "auto_reply_reason": reason,
                "evaluated_clean_otd": evaluated_otd,
                "target_otd": request.target_otd,
                "flagged_fee_items": list(_flagged_fee_items(fees)),
            }
        },
        delivery_status="draft",
        parse_status="not_applicable",
    )

    db.add(msg)
    if evaluated_otd > request.target_otd:
        conversation.state = ConversationState.COUNTERING
    conversation.disclosure_version = OUTBOUND_TEMPLATE_VERSION
    await db.flush()
    await db.commit()
    logger.info("Quote reply drafted with reason %s and saved for Conversation %s", reason, conversation.id)
    return msg
