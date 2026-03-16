import asyncio
import logging
from packages.db.models import Quote, VehicleRequest, Conversation, Message, MessageDirection, ConversationChannel, ConversationState
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger("otdzen.counter")

async def evaluate_quote_and_draft_counter(quote: Quote, request: VehicleRequest, conversation: Conversation, db: AsyncSession):
    """
    Evaluates a verified quote against the buyer's target OTD.
    If it's too high, drafts a counter-offer message based on market comparables.
    """
    logger.info(f"Evaluating Quote {quote.id} (OTD: ${quote.out_the_door_total}) against Target: ${request.target_otd}")
    
    if quote.out_the_door_total <= request.target_otd:
        logger.info(f"Quote {quote.id} meets target! Ready for buyer review.")
        # Trigger policy or notifications for closing
        # ... skipped for MVP
        return
        
    # Quote is too high. Generate a Counter-Offer!
    logger.info("Quote is too high. Drafting counter-offer...")
    
    # In a full app, we use an LLM here with comparable sales data.
    # For MVP, we'll generate a smart, deterministic template that sounds like an AI Negotiator.
    
    overage = quote.out_the_door_total - request.target_otd
    
    if overage > 4000:
        tone = "firm"
        rebuttal = f"Your out-the-door price of ${quote.out_the_door_total:,.2f} is unfortunately quite a bit higher than the market comparables in the area."
    else:
        tone = "collaborative"
        rebuttal = f"We are getting close, but ${quote.out_the_door_total:,.2f} is still a bit over our target."
        
    ai_body = f"""Hi Internet Sales Team,

Thanks for providing the breakdown. {rebuttal} 

My client is a ready, qualified buyer looking to close this week. We have a firm target out-the-door price of ${request.target_otd:,.2f}. 
If you can meet this number by matching discounts from other local dealers and waiving any optional protection packages, we can proceed to sign right away.

Let me know if we can make a deal at ${request.target_otd:,.2f} OTD.

Best,
OTDZEN AI Buyer Agent
"""
    
    # Save the drafted message
    msg = Message(
        conversation_id=conversation.id,
        direction=MessageDirection.OUTBOUND,
        channel=ConversationChannel.EMAIL,
        subject="Re: Inquiry: " + (conversation.id and f"#{conversation.id}" or "Quote Follow-up"),
        body_text=ai_body
    )
    
    db.add(msg)
    
    # Update conversation status
    conversation.state = ConversationState.COUNTERING
    
    await db.commit()
    logger.info(f"Counter-offer drafted and saved for Conversation {conversation.id}")
