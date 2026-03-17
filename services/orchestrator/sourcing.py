import logging
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from packages.core.us_states import normalize_us_state_code
from packages.db.models import Buyer, Conversation, Dealer, Message, VehicleRequest
from packages.core.enums import (
    ConversationChannel,
    ConversationState,
    MessageDirection,
    RequestStatus,
)

logger = logging.getLogger("otdzen.sourcing")

@dataclass(frozen=True)
class DealerCoverageSummary:
    preferred_state: str | None
    matching_dealer_count: int
    in_state_dealer_count: int


async def resolve_request_purchase_state(request: VehicleRequest, db: AsyncSession) -> str | None:
    explicit_state = normalize_us_state_code(getattr(request, "purchase_state", None))
    if explicit_state:
        return explicit_state

    buyer_id = getattr(request, "buyer_id", None)
    if buyer_id is None:
        return None

    buyer = await db.get(Buyer, buyer_id)
    return normalize_us_state_code(buyer.home_state if buyer is not None else None)


async def summarize_request_dealer_coverage(request: VehicleRequest, db: AsyncSession) -> DealerCoverageSummary:
    preferred_state = await resolve_request_purchase_state(request, db)
    result = await db.execute(
        select(Dealer.state)
        .where(
            func.lower(Dealer.franchise_brand) == request.make.strip().lower(),
            Dealer.active.is_(True),
            Dealer.contact_email.is_not(None),
        )
    )
    dealer_states = [normalize_us_state_code(state) for state in result.scalars().all()]
    in_state_dealer_count = 0
    if preferred_state:
        in_state_dealer_count = sum(1 for dealer_state in dealer_states if dealer_state == preferred_state)
    return DealerCoverageSummary(
        preferred_state=preferred_state,
        matching_dealer_count=len(dealer_states),
        in_state_dealer_count=in_state_dealer_count,
    )


async def source_dealers_for_request(request: VehicleRequest, db: AsyncSession):
    """
    Finds active dealer contacts for the requested brand and bootstraps real outreach drafts.
    """
    if request.status not in {RequestStatus.SOURCING, RequestStatus.NO_DEALER_COVERAGE}:
        logger.warning(f"Request {request.id} is not in SOURCING state. Skipping.")
        return 0

    coverage = await summarize_request_dealer_coverage(request, db)
    logger.info(
        "Sourcing dealers for Request %s (%s %s %s) in %s",
        request.id,
        request.year_range,
        request.make,
        request.model,
        coverage.preferred_state or "national roster",
    )

    dealer_query = (
        select(Dealer)
        .where(
            func.lower(Dealer.franchise_brand) == request.make.strip().lower(),
            Dealer.active.is_(True),
            Dealer.contact_email.is_not(None),
        )
    )
    if coverage.preferred_state and coverage.in_state_dealer_count > 0:
        dealer_query = dealer_query.where(func.lower(Dealer.state) == coverage.preferred_state.lower())
        dealer_query = dealer_query.order_by(Dealer.response_score.desc(), Dealer.id.asc())
    elif coverage.preferred_state:
        dealer_query = dealer_query.order_by(
            case(
                (func.lower(Dealer.state) == coverage.preferred_state.lower(), 0),
                else_=1,
            ),
            Dealer.response_score.desc(),
            Dealer.id.asc(),
        )
    else:
        dealer_query = dealer_query.order_by(Dealer.response_score.desc(), Dealer.id.asc())
    dealer_result = await db.execute(dealer_query.limit(8))
    dealers_to_contact = dealer_result.scalars().all()

    if coverage.matching_dealer_count == 0:
        logger.info("No active dealer contacts found for %s on request %s", request.make, request.id)
        request.status = RequestStatus.NO_DEALER_COVERAGE
        await db.flush()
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

    if bootstrapped or existing_dealer_ids:
        request.status = RequestStatus.AWAITING_QUOTES

    await db.flush()
    logger.info("Successfully bootstrapped %s conversations for Request %s", bootstrapped, request.id)
    return bootstrapped
