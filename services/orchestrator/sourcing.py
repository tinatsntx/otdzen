import asyncio
import logging
from sqlalchemy.ext.asyncio import AsyncSession
from packages.db.models import Dealer, InventoryUnit, Conversation, Message, VehicleRequest, RequestStatus, ConversationChannel, ConversationState, MessageDirection

logger = logging.getLogger("otdzen.sourcing")

async def source_dealers_for_request(request: VehicleRequest, db: AsyncSession):
    """
    Simulates finding 2 nearby dealers that have matching inventory
    and kicks off the outbound email conversations.
    """
    if request.status != RequestStatus.SOURCING:
        logger.warning(f"Request {request.id} is not in SOURCING state. Skipping.")
        return

    logger.info(f"Sourcing dealers for Request {request.id} ({request.year_range} {request.make} {request.model})")

    # Mock Dealer 1
    dealer1 = Dealer(
        rooftop_name=f"Downtown {request.make}",
        group_name="Big Auto Group",
        state="TX",
        city="Austin",
        franchise_brand=request.make,
        primary_domain=f"downtown{request.make.lower()}.com",
        response_score=0.88
    )
    db.add(dealer1)

    # Mock Dealer 2
    dealer2 = Dealer(
        rooftop_name=f"Suburban {request.make} Mall",
        group_name="Suburban Auto",
        state="TX",
        city="Round Rock",
        franchise_brand=request.make,
        primary_domain=f"suburban{request.make.lower()}.com",
        response_score=0.92
    )
    db.add(dealer2)
    
    await db.commit()
    await db.refresh(dealer1)
    await db.refresh(dealer2)

    dealers_to_contact = [dealer1, dealer2]

    # Bootstrap conversations
    for dealer in dealers_to_contact:
        conv = Conversation(
            buyer_id=request.buyer_id,
            dealer_id=dealer.id,
            vehicle_request_id=request.id,
            channel=ConversationChannel.EMAIL,
            state=ConversationState.AWAITING_DEALER
        )
        db.add(conv)
        await db.commit()
        await db.refresh(conv)

        # Generate initial outbound message
        # In a real app, an LLM drafts this based on buyer preferences
        finance_text = "I am paying cash" if request.finance_mode.value == 'cash' else f"I plan to {request.finance_mode.value}"
        body = f"""Hi Internet Sales Team,

I am looking to purchase a new {request.year_range} {request.make} {request.model} {request.trim} this week.
{finance_text}. 

Could you please provide your best out-the-door price for an in-stock unit? 
Please break out any dealer add-ons or mandatory accessories in your quote.

Thanks,
OTDZEN AI Buyer Agent (on behalf of client)
"""
        msg = Message(
            conversation_id=conv.id,
            direction=MessageDirection.OUTBOUND,
            channel=ConversationChannel.EMAIL,
            subject=f"Inquiry: {request.year_range} {request.make} {request.model}",
            body_text=body
        )
        db.add(msg)
    
    request.status = RequestStatus.AWAITING_QUOTES
    await db.commit()
    logger.info(f"Successfully bootstrapped 2 conversations for Request {request.id}")
