from dataclasses import dataclass
import logging

from packages.core.enums import FeeLineType
from packages.db.models import Quote, VehicleRequest, Conversation, Message, MessageDirection, ConversationChannel, ConversationState, FeeLine
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from services.messaging.templates import OUTBOUND_TEMPLATE_VERSION, RenderedTemplate, render_counter_request, render_hold_notice
from services.pricing.clean_otd import compute_clean_otd
from services.pricing.money import cents_to_float, money_to_cents

logger = logging.getLogger("otdzen.counter")


@dataclass(frozen=True)
class CounterReplyPlan:
    rendered_template: RenderedTemplate
    reason: str
    evaluated_clean_otd: float
    proposed_otd: float | None
    flagged_fee_items: tuple[str, ...]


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
        reason = "disputed charge; removal requires the dealer's written agreement" if fee.is_mandatory else "optional item; confirm removal in a revised written quote"
        items.append(f"{label} (${amount:,.2f}) - {reason}")
    return tuple(items[:4])


async def evaluate_quote_and_draft_counter(quote: Quote, request: VehicleRequest, conversation: Conversation, db: AsyncSession) -> Message | None:
    """
    Evaluates a verified quote against the buyer's target OTD.
    Drafts the immediate dealer reply: a counter when the quote is high, or
    a receipt/review note when the quote is already at or below target.
    """
    plan = await build_counter_reply_plan(
        quote,
        request,
        conversation,
        db,
    )
    evaluated_otd = plan.evaluated_clean_otd
    logger.info(f"Evaluating Quote {quote.id} (Clean OTD: ${evaluated_otd}) against Target: ${request.target_otd}")

    if plan.proposed_otd is None:
        logger.info(f"Quote {quote.id} meets target! Ready for buyer review.")
        conversation.state = ConversationState.AWAITING_BUYER
    else:
        logger.info("Quote is too high. Drafting counter-offer...")

    msg = Message(
        conversation_id=conversation.id,
        direction=MessageDirection.OUTBOUND,
        channel=ConversationChannel.EMAIL,
        provider="sendgrid",
        subject=plan.rendered_template.subject,
        body_text=plan.rendered_template.body_text,
        body_html=plan.rendered_template.body_html,
        raw_payload={
            "render": {
                **plan.rendered_template.render_metadata,
                "source_quote_id": quote.id,
                "auto_reply_reason": plan.reason,
                "evaluated_clean_otd": evaluated_otd,
                "target_otd": request.target_otd,
                "flagged_fee_items": list(plan.flagged_fee_items),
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
    logger.info(
        "Quote reply drafted with reason %s and saved for Conversation %s",
        plan.reason,
        conversation.id,
    )
    return msg


async def build_counter_reply_plan(
    quote: Quote,
    request: VehicleRequest,
    conversation: Conversation,
    db: AsyncSession,
    *,
    counter_otd: float | None = None,
) -> CounterReplyPlan:
    """Build a transaction-neutral quote response for a caller-owned executor."""

    fee_result = await db.execute(
        select(FeeLine)
        .where(FeeLine.quote_id == quote.id)
        .order_by(FeeLine.id.asc())
    )
    fees = list(fee_result.scalars().all())
    financials = compute_clean_otd(
        quoted_otd=quote.out_the_door_total,
        fees=fees,
    )
    evaluated_otd = cents_to_float(financials.quoted_otd_cents)
    flagged_items = _flagged_fee_items(fees)
    approved_counter = (
        float(counter_otd)
        if counter_otd is not None
        else float(request.target_otd)
    )
    if evaluated_otd <= approved_counter:
        return CounterReplyPlan(
            rendered_template=render_hold_notice(
                request,
                thread_subject=conversation.subject_line,
            ),
            reason="quote_receipt_target_met",
            evaluated_clean_otd=evaluated_otd,
            proposed_otd=None,
            flagged_fee_items=flagged_items,
        )

    overage_cents = money_to_cents(evaluated_otd) - money_to_cents(
        approved_counter
    )
    tone = "firm" if overage_cents > 400000 else "collaborative"
    return CounterReplyPlan(
        rendered_template=render_counter_request(
            request,
            evaluated_otd=evaluated_otd,
            counter_otd=approved_counter,
            flagged_fee_items=flagged_items,
            thread_subject=conversation.subject_line,
        ),
        reason=f"counter_{tone}",
        evaluated_clean_otd=evaluated_otd,
        proposed_otd=approved_counter,
        flagged_fee_items=flagged_items,
    )
