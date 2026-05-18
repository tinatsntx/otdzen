import asyncio

import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from packages.core.enums import ConversationChannel, ConversationState, FeeLineType, FinanceMode, QuoteStatus, RequestStatus
from packages.db.database import Base
from packages.db.models import Buyer, Conversation, Dealer, EmailDeliveryEvent, FeeLine, Quote, VehicleRequest
from services.api import main as api_main
from services.api.main import auto_send_inbound_reply, build_compare_rows
from services.messaging.adapter import OutboundSendResult
from services.orchestrator.counter import evaluate_quote_and_draft_counter


async def _seed_quote(session):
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
        status=RequestStatus.QUOTE_VERIFIED,
    )
    conversation = Conversation(
        id=1,
        buyer_id=1,
        dealer_id=1,
        vehicle_request_id=1,
        channel=ConversationChannel.EMAIL,
        state=ConversationState.AWAITING_BUYER,
        subject_line="OTD request: 2026 Toyota RAV4",
        dealer_email="sales@toyota.example",
        disclosure_version="email-v1-2026-03",
    )
    quote = Quote(
        id=1,
        conversation_id=1,
        dealer_id=1,
        vehicle_price=39672,
        dealer_discount=0,
        manufacturer_incentives=0,
        dealer_addons_total=599,
        doc_fee=225,
        tax=2451,
        registration=85,
        other_fees_total=0,
        out_the_door_total=42097,
        clean_out_the_door_total=41498,
        comparable_score=0.9,
        parse_confidence=0.97,
        status=QuoteStatus.VERIFIED,
    )
    fee = FeeLine(
        quote_id=1,
        line_type=FeeLineType.ADDON,
        label="Vehicle Protection Premium Package",
        amount=599,
        is_mandatory=False,
        is_suspicious=True,
    )
    session.add_all([buyer, dealer, request, conversation, quote, fee])
    await session.flush()
    return request, conversation, quote


def test_quote_counter_reply_explains_fee_flags_and_auto_sends(monkeypatch):
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        async def fake_send_outbound(**kwargs):
            return OutboundSendResult(
                provider="sendgrid",
                reply_to="quotes@otdzen.com",
                provider_message_id="provider-counter-1",
                internet_message_id="internet-counter-1",
                request_payload={"to": kwargs["to_address"], "subject": kwargs["subject"]},
                response_payload={"status": "queued"},
                status_code=202,
            )

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            monkeypatch.setattr(api_main.email_adapter, "is_configured", lambda: True)
            monkeypatch.setattr(api_main.email_adapter, "send_outbound", fake_send_outbound)

            async with session_factory() as session:
                request, conversation, quote = await _seed_quote(session)

                draft = await evaluate_quote_and_draft_counter(quote, request, conversation, session)

                assert draft is not None
                assert draft.delivery_status == "draft"
                assert "Vehicle Protection Premium Package" in (draft.body_text or "")
                assert "government taxes, title, or registration fees" in (draft.body_text or "")
                assert "$40,210" in (draft.body_text or "")

                sent = await auto_send_inbound_reply(
                    session,
                    None,
                    message=draft,
                    conversation=conversation,
                    reason="counter_test",
                )
                rows = await build_compare_rows(session, request)
                event = (await session.get(EmailDeliveryEvent, 1))

                assert sent is True
                assert draft.sent_at is not None
                assert draft.delivery_status == "queued"
                assert draft.to_address == "sales@toyota.example"
                assert event is not None
                assert rows[0]["suspicious_fee_lines"][0]["label"] == "Vehicle Protection Premium Package"
                assert "Protection products" in rows[0]["suspicious_fee_lines"][0]["flag_reason"]
        finally:
            await engine.dispose()

    asyncio.run(scenario())
