import logging
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from packages.db.models import Conversation, Dealer, Message, VehicleRequest
from packages.core.enums import (
    ConversationChannel,
    ConversationState,
    MessageDirection,
    RequestStatus,
)

logger = logging.getLogger("otdzen.sourcing")

async def source_dealers_for_request(request: VehicleRequest, db: AsyncSession):
    """
    Finds active dealer contacts for the requested brand and bootstraps real outreach drafts.
    """
    if request.status != RequestStatus.SOURCING:
        logger.warning(f"Request {request.id} is not in SOURCING state. Skipping.")
        return 0

    logger.info(f"Sourcing dealers for Request {request.id} ({request.year_range} {request.make} {request.model})")

    dealer_result = await db.execute(
        select(Dealer)
        .where(
            func.lower(Dealer.franchise_brand) == request.make.strip().lower(),
            Dealer.active.is_(True),
            Dealer.contact_email.is_not(None),
        )
        .order_by(Dealer.response_score.desc(), Dealer.id.asc())
        .limit(8)
    )
    dealers_to_contact = dealer_result.scalars().all()

    if not dealers_to_contact:
        logger.info("No active dealer contacts found for %s on request %s", request.make, request.id)
        await db.commit()
        return 0

    existing_result = await db.execute(
        select(Conversation.dealer_id).where(Conversation.vehicle_request_id == request.id)
    )
    existing_dealer_ids = set(existing_result.scalars().all())
    bootstrapped = 0

    # Bootstrap conversations
    for dealer in dealers_to_contact:
        if dealer.id in existing_dealer_ids:
            continue

        conv = Conversation(
            buyer_id=request.buyer_id,
            dealer_id=dealer.id,
            vehicle_request_id=request.id,
            channel=ConversationChannel.EMAIL,
            state=ConversationState.DRAFTING,
            subject_line=f"{request.year_range} {request.make} {request.model} {request.trim} OTD request",
            thread_token=f"request-{request.id}-dealer-{dealer.id}",
            dealer_email=dealer.contact_email,
            last_message_at=datetime.utcnow(),
        )
        db.add(conv)
        await db.flush()

        # Generate initial outbound message
        finance_text = "I am paying cash" if request.finance_mode.value == 'cash' else f"I plan to {request.finance_mode.value}"
        body = f"""Hi Internet Sales Team,

I am looking to purchase a new {request.year_range} {request.make} {request.model} {request.trim} this week.
{finance_text}. 
My target is a clean out-the-door number with taxes and mandatory fees included.

Could you please provide your best out-the-door price for an in-stock unit? 
Please break out any dealer add-ons or mandatory accessories in your quote.
If there are optional protection packages or financing-only discounts, please identify them clearly.

Thanks,
OTDZEN AI Buyer Agent (on behalf of client)
"""
        msg = Message(
            conversation_id=conv.id,
            direction=MessageDirection.OUTBOUND,
            channel=ConversationChannel.EMAIL,
            subject=f"Inquiry: {request.year_range} {request.make} {request.model}",
            body_text=body,
            to_address=dealer.contact_email,
        )
        db.add(msg)
        bootstrapped += 1

    if bootstrapped:
        request.status = RequestStatus.AWAITING_QUOTES

    await db.commit()
    logger.info("Successfully bootstrapped %s conversations for Request %s", bootstrapped, request.id)
    return bootstrapped
