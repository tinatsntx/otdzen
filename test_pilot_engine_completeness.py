"""Pass 5: engine completeness — notification retries/suppression, AI usage
metering into PilotUsage, stale-sending sweeper, identity gate re-anchor."""
from __future__ import annotations

import asyncio
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from packages.core.enums import (
    ConversationChannel,
    ConversationState,
    FinanceMode,
    RequestStatus,
)
from packages.core.time import utc_now
from packages.db.database import Base
from packages.db.models import (
    Buyer,
    BuyerNotificationDelivery,
    BuyerNotificationPreference,
    Conversation,
    Dealer,
    Message,
    VehicleRequest,
)
from packages.db.pilot_models import PilotAction, PilotEngagement, PilotUsage
from services.messaging.adapter import SendGridSendError, SimpleEmailSendResult
from services.messaging.buyer_notifications import (
    enqueue_dealer_reply_notification,
    enqueue_new_quote_notification,
    run_buyer_notification_iteration,
    suppress_buyer_email_for_delivery_event,
    _preference_allows,
)
from services.pilot.metering import (
    ai_metered_scope,
    drain_events,
    price_ai_call_event,
    reconcile_action_usage,
)
from services.pilot.worker import sweep_stale_sending_actions
from services.ai_runtime import CALL_EVENTS


def _configure_email(monkeypatch) -> None:
    monkeypatch.setenv("EMAIL_FROM", "updates@otdzen.com")
    monkeypatch.setenv("EMAIL_FROM_NAME", "OTDZEN Buying Desk")
    monkeypatch.setenv("EMAIL_BASE_URL", "https://otdzen.example")
    monkeypatch.setenv("OTDZEN_NOTIFICATION_UNSUBSCRIBE_SECRET", "test-secret")


async def _with_session(fn):
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    factory = async_sessionmaker(bind=engine, expire_on_commit=False)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with factory() as session:
            return await fn(session)
    finally:
        await engine.dispose()


async def _seed(session):
    buyer = Buyer(id=1, email="buyer@example.com", legal_name="Tina Buyer", home_state="TX")
    request = VehicleRequest(
        id=10, buyer_id=1, purchase_state="TX", make="Toyota", model="RAV4",
        trim="XLE", year_range="2026", finance_mode=FinanceMode.CASH,
        status=RequestStatus.QUOTE_VERIFIED,
    )
    dealer = Dealer(id=20, rooftop_name="Example Toyota", state="TX")
    conversation = Conversation(
        id=25, buyer_id=1, vehicle_request_id=10, dealer_id=20,
        channel=ConversationChannel.EMAIL, state=ConversationState.AWAITING_DEALER,
        dealer_email="sales@example-toyota.test",
    )
    engagement = PilotEngagement(
        id=60, buyer_id=1, vehicle_request_id=10, activation_request_id=61,
        contract_version="v1", contract_snapshot={"provider_budget_cents": 500, "price_cents": 9900, "currency": "usd"},
        scope_snapshot={}, scope_sha256="0" * 64, status="collecting",
        authorized_dealer_ids=[20], reserved_cost_cents=10,
    )
    action = PilotAction(
        id=70, engagement_id=60, dealer_id=20, kind="kickoff", status="sending",
        idempotency_key="pilot:test:70", attempts=1, reserved_cost_cents=10,
        attempted_at=utc_now() - timedelta(minutes=30),
    )
    session.add_all([buyer, request, dealer, conversation, engagement, action])
    await session.commit()


class TransientAdapter:
    def __init__(self):
        self.calls = 0

    async def send_simple_email(self, **_kwargs):
        self.calls += 1
        if self.calls == 1:
            raise SendGridSendError("SendGrid send failed with status 503", status_code=503)
        return SimpleEmailSendResult(
            provider="test", provider_message_id="pm-1",
            internet_message_id="<n@test>", status_code=202,
        )


class RejectingAdapter:
    async def send_simple_email(self, **_kwargs):
        raise SendGridSendError("SendGrid send failed with status 400", status_code=400)


def test_transient_provider_error_retries_then_sends(monkeypatch):
    _configure_email(monkeypatch)

    async def scenario(session):
        from packages.db.models import Quote
        from packages.core.enums import QuoteStatus
        await _seed(session)
        quote = Quote(
            id=30, conversation_id=25, buyer_id=1, vehicle_request_id=10,
            dealer_id=20, out_the_door_total=37000, status=QuoteStatus.VERIFIED,
        )
        session.add(quote)
        await session.commit()
        await enqueue_new_quote_notification(session, quote=quote)
        await session.commit()

        adapter = TransientAdapter()
        first = await run_buyer_notification_iteration(session, adapter=adapter)
        assert first.retried == 1 and first.sent == 0
        delivery = (await session.execute(select(BuyerNotificationDelivery))).scalar_one()
        assert delivery.status == "pending"
        assert delivery.attempt_count == 1
        assert delivery.next_attempt_at is not None

        delivery.next_attempt_at = utc_now() - timedelta(minutes=1)
        await session.commit()
        second = await run_buyer_notification_iteration(session, adapter=adapter)
        assert second.sent == 1
        await session.refresh(delivery)
        assert delivery.status == "sent"

    asyncio.run(_with_session(scenario))


def test_permanent_provider_rejection_fails_without_retry(monkeypatch):
    _configure_email(monkeypatch)

    async def scenario(session):
        from packages.db.models import Quote
        from packages.core.enums import QuoteStatus
        await _seed(session)
        quote = Quote(
            id=30, conversation_id=25, buyer_id=1, vehicle_request_id=10,
            dealer_id=20, out_the_door_total=37000, status=QuoteStatus.VERIFIED,
        )
        session.add(quote)
        await session.commit()
        await enqueue_new_quote_notification(session, quote=quote)
        await session.commit()

        result = await run_buyer_notification_iteration(session, adapter=RejectingAdapter())
        assert result.failed == 1 and result.retried == 0
        delivery = (await session.execute(select(BuyerNotificationDelivery))).scalar_one()
        assert delivery.status == "failed"
        assert delivery.failure_code == "provider_rejected_send"

    asyncio.run(_with_session(scenario))


def test_bounce_suppression_blocks_deliveries(monkeypatch):
    _configure_email(monkeypatch)

    async def scenario(session):
        from packages.db.models import Quote
        from packages.core.enums import QuoteStatus
        await _seed(session)
        suppressed = await suppress_buyer_email_for_delivery_event(
            session, buyer_email="buyer@example.com", reason="sendgrid_bounce"
        )
        assert suppressed is True
        preference = (
            await session.execute(
                select(BuyerNotificationPreference).where(
                    BuyerNotificationPreference.buyer_id == 1
                )
            )
        ).scalar_one()
        assert preference.email_suppressed_at is not None
        assert _preference_allows(preference, "new_quote") is False

        quote = Quote(
            id=30, conversation_id=25, buyer_id=1, vehicle_request_id=10,
            dealer_id=20, out_the_door_total=37000, status=QuoteStatus.VERIFIED,
        )
        session.add(quote)
        await session.commit()
        await enqueue_new_quote_notification(session, quote=quote)
        await session.commit()
        result = await run_buyer_notification_iteration(session, adapter=TransientAdapter())
        assert result.skipped == 1

        unknown = await suppress_buyer_email_for_delivery_event(
            session, buyer_email="nobody@example.com", reason="sendgrid_bounce"
        )
        assert unknown is False

    asyncio.run(_with_session(scenario))


def test_ai_metering_prices_events_and_releases_reserve():
    async def scenario(session):
        await _seed(session)
        engagement = await session.get(PilotEngagement, 60)
        action = await session.get(PilotAction, 70)
        events = [
            {"workload": "parser", "usage": {"input_tokens": 2000, "output_tokens": 500}},
            {"workload": "zenguide_answer", "usage": {"input_tokens": 1000, "output_tokens": 1000}},
        ]
        usage = await reconcile_action_usage(
            session, engagement=engagement, action=action, events=events
        )
        assert usage is not None
        expected = price_ai_call_event(events[0]) + price_ai_call_event(events[1])
        assert usage.cost_cents == expected > 0
        assert usage.engagement_id == 60
        assert usage.action_id == 70
        assert engagement.actual_cost_cents == expected
        assert engagement.reserved_cost_cents == 0
        assert action.reserved_cost_cents == 0

        replay = await reconcile_action_usage(
            session, engagement=engagement, action=action, events=events
        )
        assert replay.id == usage.id
        rows = (await session.execute(select(PilotUsage))).scalars().all()
        assert len(rows) == 1

        empty = await reconcile_action_usage(
            session, engagement=engagement,
            action=PilotAction(id=71, engagement_id=60, dealer_id=20, kind="follow_up",
                               idempotency_key="pilot:test:71"),
            events=[],
        )
        assert empty is None

    asyncio.run(_with_session(scenario))


def test_ai_metered_scope_captures_and_resets_events():
    from services.ai_runtime import record

    with ai_metered_scope() as scope:
        record("parser", "gpt-5-mini", 0.0)
    events = drain_events(scope)
    assert len(events) == 1
    assert events[0]["workload"] == "parser"
    assert CALL_EVENTS.get() is None


def test_stale_sending_sweeper_marks_unknown_and_pauses():
    async def scenario(session):
        await _seed(session)
        swept = await sweep_stale_sending_actions(session)
        assert swept == 1
        action = await session.get(PilotAction, 70)
        assert action.status == "unknown"
        assert action.failure_code == "uncertain_send_requires_reconciliation"
        engagement = await session.get(PilotEngagement, 60)
        assert engagement.status == "paused"
        assert engagement.exception_code == "uncertain_send_requires_reconciliation"

        # A fresh sending action is not swept.
        action.status = "sending"
        action.attempted_at = utc_now()
        await session.commit()
        assert await sweep_stale_sending_actions(session) == 0

    asyncio.run(_with_session(scenario))


def test_dealer_reply_notification_enqueue_is_idempotent():
    async def scenario(session):
        await _seed(session)
        message = Message(
            id=80, conversation_id=25, buyer_id=1, provider="sendgrid",
            direction="inbound", channel="email", subject="Re: quote",
            from_address="sales@example-toyota.test", to_address="quotes@otdzen.com",
        )
        session.add(message)
        await session.commit()
        first, created = await enqueue_dealer_reply_notification(session, message=message)
        again, again_created = await enqueue_dealer_reply_notification(session, message=message)
        assert created is True and again_created is False
        assert again.id == first.id
        assert first.notification_type == "dealer_reply_no_quote"

    asyncio.run(_with_session(scenario))


def test_identity_gate_reanchored_off_outreach(monkeypatch):
    monkeypatch.setenv("OTDZEN_STRIPE_IDENTITY_GATE_ENABLED", "true")
    from services.identity.stripe_identity import (
        IDENTITY_STATUS_NOT_STARTED,
        SMS_CONSENT_NOT_SET,
        identity_gate_summary,
    )
    from packages.db.models import AutopilotActivationRequest

    activation = AutopilotActivationRequest(id=61, buyer_id=1, vehicle_request_id=10)
    gate = identity_gate_summary(None, activation=activation)
    # ID+selfie no longer blocks outreach; terms + SMS preference still do.
    assert any("SMS preference" in r for r in gate["blocked_reasons"])
    assert not any("Stripe Identity" in r for r in gate["blocked_reasons"])
    assert gate["identity_release_allowed"] is False
    assert any(
        "Stripe Identity verification is required before identity release" in r
        for r in gate["high_risk_blocked_reasons"]
    )
    assert gate["identity_status"] == IDENTITY_STATUS_NOT_STARTED
