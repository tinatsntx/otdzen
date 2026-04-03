import logging

from packages.db.models import Quote, VehicleRequest, Conversation, Message, MessageDirection, ConversationChannel, ConversationState
from sqlalchemy.ext.asyncio import AsyncSession
from services.messaging.templates import OUTBOUND_TEMPLATE_VERSION, render_counter_request
from services.pricing.money import money_to_cents

logger = logging.getLogger("otdzen.counter")

async def evaluate_quote_and_draft_counter(quote: Quote, request: VehicleRequest, conversation: Conversation, db: AsyncSession):
    """
    Evaluates a verified quote against the buyer's target OTD.
    If it's too high, drafts a counter-offer message based on market comparables.
    """
    evaluated_otd = quote.clean_out_the_door_total or quote.out_the_door_total or 0
    logger.info(f"Evaluating Quote {quote.id} (Clean OTD: ${evaluated_otd}) against Target: ${request.target_otd}")
    
    if evaluated_otd <= request.target_otd:
        logger.info(f"Quote {quote.id} meets target! Ready for buyer review.")
        conversation.state = ConversationState.AWAITING_BUYER
        await db.commit()
        return
        
    logger.info("Quote is too high. Drafting counter-offer...")

    overage_cents = money_to_cents(evaluated_otd) - money_to_cents(request.target_otd)
    if overage_cents > 400000:
        tone = "firm"
        rebuttal = (
            f"Your clean out-the-door price of ${evaluated_otd:,.2f} is still materially above the best number "
            "we can justify from current quotes."
        )
    else:
        tone = "collaborative"
        rebuttal = f"We are getting close, but ${evaluated_otd:,.2f} is still above our target."
        
    rendered_template = render_counter_request(
        request,
        evaluated_otd=evaluated_otd,
        thread_subject=conversation.subject_line,
    )
    msg = Message(
        conversation_id=conversation.id,
        direction=MessageDirection.OUTBOUND,
        channel=ConversationChannel.EMAIL,
        provider="sendgrid",
        subject=rendered_template.subject,
        body_text=rendered_template.body_text,
        body_html=rendered_template.body_html,
        raw_payload={"render": rendered_template.render_metadata},
        delivery_status="draft",
        parse_status="not_applicable",
    )
    
    db.add(msg)
    conversation.state = ConversationState.COUNTERING
    conversation.disclosure_version = OUTBOUND_TEMPLATE_VERSION
    
    await db.commit()
    logger.info(f"Counter-offer drafted with {tone} tone and saved for Conversation {conversation.id}")
