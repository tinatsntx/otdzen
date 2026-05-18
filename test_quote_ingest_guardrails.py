import asyncio

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from packages.core.enums import ConversationChannel, ConversationState, FinanceMode, QuoteStatus, RequestStatus
from packages.db.database import Base
from packages.db.models import Buyer, Conversation, Dealer, Quote, VehicleRequest
from packages.schemas.core import QuoteParseResult
from services.api import main as api_main
from services.api.main import load_request_quote_contexts, parse_and_persist_quote_result


async def _seed_request(session):
    buyer = Buyer(id=1, email="buyer@example.com", legal_name="Buyer")
    dealer = Dealer(
        id=1,
        rooftop_name="Pat Lobb Toyota of McKinney",
        group_name="Toyota",
        state="TX",
        city="McKinney",
        franchise_brand="Toyota",
        primary_domain="toyota.example",
        contact_email="sales@toyota.example",
        response_score=0.8,
        active=True,
    )
    request = VehicleRequest(
        id=1,
        buyer_id=1,
        purchase_state="TX",
        make="Toyota",
        model="RAV4",
        trim="XLE Premium",
        year_range="2026",
        drivetrain="AWD",
        msrp_cap=43000,
        target_otd=40210,
        finance_mode=FinanceMode.CASH,
        radius_miles=250,
        status=RequestStatus.AWAITING_QUOTES,
    )
    conversation = Conversation(
        id=1,
        buyer_id=1,
        dealer_id=1,
        vehicle_request_id=1,
        channel=ConversationChannel.EMAIL,
        state=ConversationState.AWAITING_DEALER,
    )
    session.add_all([buyer, dealer, request, conversation])
    await session.flush()
    return request, conversation


def test_parse_and_persist_skips_zero_total_quotes(monkeypatch):
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        async def fake_parse_quote_text(_raw_text: str) -> QuoteParseResult:
            return QuoteParseResult(
                comparable_score=0,
                parse_confidence=0.25,
                out_the_door_total=0,
                vehicle_price=None,
                dealer_discount=0,
                manufacturer_incentives=0,
                fees=[],
                is_ambiguous=True,
            )

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            monkeypatch.setattr(api_main, "parse_quote_text", fake_parse_quote_text)

            async with session_factory() as session:
                request, conversation = await _seed_request(session)
                quote, parsed = await parse_and_persist_quote_result(
                    session,
                    conversation=conversation,
                    raw_text="Thanks for reaching out. Can you clarify which package you want?",
                )
                await session.flush()

                quote_result = await session.execute(select(Quote))
                refreshed_request = await session.get(VehicleRequest, request.id)

                assert quote is None
                assert parsed is not None
                assert parsed.out_the_door_total == 0
                assert quote_result.scalars().all() == []
                assert refreshed_request is not None
                assert refreshed_request.status == RequestStatus.AWAITING_QUOTES
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_request_quote_contexts_filter_implausibly_low_totals():
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                _request, conversation = await _seed_request(session)
                session.add(
                    Quote(
                        conversation_id=conversation.id,
                        dealer_id=conversation.dealer_id,
                        vehicle_price=39672,
                        dealer_discount=0,
                        manufacturer_incentives=0,
                        dealer_addons_total=2120,
                        doc_fee=225,
                        tax=5396,
                        registration=85,
                        other_fees_total=84,
                        out_the_door_total=2026,
                        clean_out_the_door_total=1427,
                        comparable_score=0.95,
                        parse_confidence=0.97,
                        status=QuoteStatus.VERIFIED,
                    )
                )
                await session.flush()

                contexts = await load_request_quote_contexts(session, 1)

                assert contexts == []
        finally:
            await engine.dispose()

    asyncio.run(scenario())
