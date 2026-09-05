from __future__ import annotations

import asyncio
import hashlib
import json
from datetime import timedelta
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from packages.core.enums import (
    ConversationChannel,
    ConversationState,
    FinanceMode,
    GateStatus,
    GateType,
    QuoteStatus,
    RequestStatus,
)
from packages.core.time import utc_now
from packages.db.database import Base, get_db
from packages.db.models import (
    ApprovalGate,
    AutopilotOutreachRun,
    Buyer,
    BuyerNotificationDelivery,
    BuyerNotificationPreference,
    Conversation,
    Dealer,
    Quote,
    VehicleRequest,
)
from services.api.buyer_notification_routes import (
    build_buyer_notification_router,
)
from services.messaging.adapter import SimpleEmailSendResult
from services.messaging.buyer_notification_templates import (
    render_new_quote_notification,
    render_pending_approval_notification,
    render_run_completion_notification,
)
from services.messaging.buyer_notifications import (
    create_unsubscribe_token,
    enqueue_new_quote_notification,
    enqueue_pending_approval_notification,
    enqueue_run_completion_notification,
    read_unsubscribe_token,
    run_buyer_notification_iteration,
    unsubscribe_buyer,
)
from services.ingest.persistence import persist_quote_parse
from packages.schemas.core import QuoteParseResult


SNAPSHOT_PATH = Path(
    "tests/fixtures/email_snapshots/buyer_notifications.json"
)


class CapturingAdapter:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    async def send_simple_email(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleEmailSendResult(
            provider="test_provider",
            provider_message_id="raw-provider-message-id",
            internet_message_id="<notification@example.test>",
            status_code=202,
        )


class FailingAdapter:
    async def send_simple_email(self, **_kwargs):
        raise RuntimeError("provider response that must not be persisted")


def _configure_email(monkeypatch) -> None:
    monkeypatch.setenv("EMAIL_FROM", "updates@otdzen.com")
    monkeypatch.setenv("EMAIL_FROM_NAME", "OTDZEN Buying Desk")
    monkeypatch.setenv("EMAIL_REPLY_TO", "support@otdzen.com")
    monkeypatch.setenv("EMAIL_BASE_URL", "https://otdzen.example")
    monkeypatch.setenv(
        "OTDZEN_NOTIFICATION_UNSUBSCRIBE_SECRET",
        "notification-test-secret",
    )


def _normalized(value: str) -> str:
    return value.replace("\r\n", "\n").strip()


def _digest(value: str) -> str:
    return hashlib.sha256(_normalized(value).encode("utf-8")).hexdigest()


def test_buyer_notification_rendering_goldens(monkeypatch):
    _configure_email(monkeypatch)
    preference_url = (
        "https://otdzen.example/api/public/notification-unsubscribe?token=test"
    )
    rendered = {
        "new_quote": render_new_quote_notification(
            buyer_name="Tina",
            vehicle_label="2026 Toyota RAV4 XLE",
            dealer_name="Example Toyota",
            out_the_door_total="$37,425.18",
            request_url="https://otdzen.example/app/requests/7",
            preference_url=preference_url,
        ),
        "pending_approval": render_pending_approval_notification(
            buyer_name="Tina",
            vehicle_label="2026 Toyota RAV4 XLE",
            approval_summary="Approve a refundable deposit request",
            approval_url="https://otdzen.example/app/approvals",
            preference_url=preference_url,
        ),
        "run_completion": render_run_completion_notification(
            buyer_name="Tina",
            vehicle_label="2026 Toyota RAV4 XLE",
            run_status="sent",
            sent_count=3,
            request_url="https://otdzen.example/app/requests/7",
            preference_url=preference_url,
        ),
    }
    expected = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))

    actual = {
        key: {
            "template_name": value.template_name,
            "subject": value.subject,
            "text_sha256": _digest(value.body_text),
            "html_sha256": _digest(value.body_html or ""),
        }
        for key, value in rendered.items()
    }

    assert actual == expected
    for value in rendered.values():
        assert "Manage email preferences or unsubscribe" in value.body_text
        assert "Manage email preferences or unsubscribe" in (
            value.body_html or ""
        )
        assert 'href="https://otdzen.example/' in (value.body_html or "")


async def _seed_sources(session):
    buyer = Buyer(
        id=1,
        email="buyer@example.com",
        legal_name="Tina Buyer",
        home_state="TX",
    )
    vehicle_request = VehicleRequest(
        id=10,
        buyer_id=buyer.id,
        purchase_state="TX",
        make="Toyota",
        model="RAV4",
        trim="XLE",
        year_range="2026",
        finance_mode=FinanceMode.CASH,
        status=RequestStatus.QUOTE_VERIFIED,
    )
    dealer = Dealer(id=20, rooftop_name="Example Toyota", state="TX")
    conversation = Conversation(
        id=25,
        buyer_id=buyer.id,
        vehicle_request_id=vehicle_request.id,
        dealer_id=dealer.id,
        channel=ConversationChannel.EMAIL,
        state=ConversationState.AWAITING_DEALER,
        disclosure_version="email-v2-2026-04",
        policy_snapshot_id="notification-test-policy",
    )
    quote = Quote(
        id=30,
        conversation_id=conversation.id,
        buyer_id=buyer.id,
        vehicle_request_id=vehicle_request.id,
        dealer_id=dealer.id,
        out_the_door_total=37425.18,
        clean_out_the_door_total=37425.18,
        status=QuoteStatus.VERIFIED,
    )
    gate = ApprovalGate(
        id=40,
        buyer_id=buyer.id,
        vehicle_request_id=vehicle_request.id,
        conversation_id=conversation.id,
        gate_type=GateType.DEPOSIT,
        summary="Approve a refundable deposit request",
        status=GateStatus.PENDING,
    )
    run = AutopilotOutreachRun(
        id=50,
        buyer_id=buyer.id,
        vehicle_request_id=vehicle_request.id,
        activation_request_id=60,
        preflight_report_id=70,
        status="sent",
        negotiation_status="not_started",
        idempotency_key="notification-test-run",
        side_effect_counts_json={"dispatches_sent": 3},
        forbidden_side_effects_confirmed=True,
    )
    session.add_all(
        [buyer, vehicle_request, dealer, conversation, quote, gate, run]
    )
    await session.commit()
    return buyer, quote, gate, run


def test_verified_quote_persistence_enqueues_once_and_ambiguous_parse_does_not():
    async def scenario(session, _session_factory):
        await _seed_sources(session)
        conversation = await session.get(Conversation, 25)
        verified = QuoteParseResult(
            comparable_score=0.91,
            parse_confidence=0.92,
            out_the_door_total=36950.0,
            vehicle_price=36950.0,
            fees=[],
            is_ambiguous=False,
        )
        ambiguous = QuoteParseResult(
            comparable_score=0.4,
            parse_confidence=0.4,
            out_the_door_total=36950.0,
            vehicle_price=36950.0,
            fees=[],
            is_ambiguous=True,
        )

        verified_quote = await persist_quote_parse(
            session,
            conversation=conversation,
            parsed=verified,
        )
        ambiguous_quote = await persist_quote_parse(
            session,
            conversation=conversation,
            parsed=ambiguous,
        )
        await session.commit()

        deliveries = (
            await session.execute(
                select(BuyerNotificationDelivery).order_by(
                    BuyerNotificationDelivery.id
                )
            )
        ).scalars().all()
        assert verified_quote.status == QuoteStatus.VERIFIED
        assert ambiguous_quote.status == QuoteStatus.DRAFT
        assert len(deliveries) == 1
        assert deliveries[0].notification_type == "new_quote"
        assert deliveries[0].source_entity_type == "quote"
        assert deliveries[0].source_entity_id == str(verified_quote.id)

    asyncio.run(_with_session(scenario))


async def _with_session(scenario):
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    session_factory = async_sessionmaker(
        bind=engine,
        expire_on_commit=False,
    )
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        async with session_factory() as session:
            return await scenario(session, session_factory)
    finally:
        await engine.dispose()


def test_outbox_enqueue_replay_and_delivery_are_idempotent(monkeypatch):
    _configure_email(monkeypatch)

    async def scenario(session, _session_factory):
        _buyer, quote, gate, run = await _seed_sources(session)
        quote_delivery, quote_created = await enqueue_new_quote_notification(
            session,
            quote=quote,
        )
        replay, replay_created = await enqueue_new_quote_notification(
            session,
            quote=quote,
        )
        gate_delivery, gate_created = (
            await enqueue_pending_approval_notification(
                session,
                approval_gate=gate,
            )
        )
        run_delivery, run_created = await enqueue_run_completion_notification(
            session,
            outreach_run=run,
        )
        await session.commit()

        assert quote_created is True
        assert replay_created is False
        assert replay.id == quote_delivery.id
        assert gate_created is True
        assert run_created is True
        assert {quote_delivery.id, gate_delivery.id, run_delivery.id} == {
            1,
            2,
            3,
        }

        adapter = CapturingAdapter()
        first = await run_buyer_notification_iteration(
            session,
            adapter=adapter,
        )
        second = await run_buyer_notification_iteration(
            session,
            adapter=adapter,
        )

        assert first.to_payload() == {
            "claimed": 3,
            "sent": 3,
            "skipped": 0,
            "retried": 0,
            "failed": 0,
        }
        assert second.claimed == 0
        assert len(adapter.calls) == 3
        assert {
            call["headers"]["X-OTDZEN-Notification-Type"]
            for call in adapter.calls
        } == {"new_quote", "pending_approval", "run_completion"}
        for call in adapter.calls:
            assert call["headers"]["List-Unsubscribe"].startswith(
                "<https://otdzen.example/api/public/notification-unsubscribe?"
            )
            assert (
                call["headers"]["List-Unsubscribe-Post"]
                == "List-Unsubscribe=One-Click"
            )

        deliveries = (
            await session.execute(
                select(BuyerNotificationDelivery).order_by(
                    BuyerNotificationDelivery.id
                )
            )
        ).scalars().all()
        assert [delivery.status for delivery in deliveries] == [
            "sent",
            "sent",
            "sent",
        ]
        assert all(
            delivery.provider_message_id_sha256
            == hashlib.sha256(b"raw-provider-message-id").hexdigest()
            for delivery in deliveries
        )
        assert all(
            "raw-provider-message-id" not in str(delivery.__dict__)
            for delivery in deliveries
        )

    asyncio.run(_with_session(scenario))


def test_unsubscribe_is_signed_idempotent_and_honored(monkeypatch):
    _configure_email(monkeypatch)

    async def scenario(session, _session_factory):
        buyer, quote, _gate, _run = await _seed_sources(session)
        token = create_unsubscribe_token(
            buyer_id=buyer.id,
            token_version=1,
            issued_at=1_800_000_000,
        )
        assert read_unsubscribe_token(token, now=1_800_000_001) == (1, 1)
        assert read_unsubscribe_token(
            f"{token[:-1]}x",
            now=1_800_000_001,
        ) is None

        preference = await unsubscribe_buyer(session, token=token)
        assert preference is not None
        first_unsubscribed_at = preference.unsubscribed_at
        repeated = await unsubscribe_buyer(session, token=token)
        assert repeated is not None
        assert repeated.unsubscribed_at == first_unsubscribed_at
        assert repeated.email_enabled is False

        await enqueue_new_quote_notification(session, quote=quote)
        await session.commit()
        adapter = CapturingAdapter()
        result = await run_buyer_notification_iteration(
            session,
            adapter=adapter,
        )
        delivery = (
            await session.execute(select(BuyerNotificationDelivery))
        ).scalar_one()
        assert result.skipped == 1
        assert adapter.calls == []
        assert delivery.status == "skipped"
        assert delivery.failure_code == "buyer_unsubscribed"

    asyncio.run(_with_session(scenario))


def test_notification_type_preferences_are_buyer_scoped(monkeypatch):
    _configure_email(monkeypatch)

    async def scenario(session, _session_factory):
        buyer, quote, gate, _run = await _seed_sources(session)
        session.add(
            BuyerNotificationPreference(
                buyer_id=buyer.id,
                email_enabled=True,
                new_quote_enabled=False,
                pending_approval_enabled=True,
                run_completion_enabled=True,
            )
        )
        await enqueue_new_quote_notification(session, quote=quote)
        await enqueue_pending_approval_notification(
            session,
            approval_gate=gate,
        )
        await session.commit()

        adapter = CapturingAdapter()
        result = await run_buyer_notification_iteration(
            session,
            adapter=adapter,
        )
        deliveries = (
            await session.execute(
                select(BuyerNotificationDelivery).order_by(
                    BuyerNotificationDelivery.id
                )
            )
        ).scalars().all()

        assert result.sent == 1
        assert result.skipped == 1
        assert len(adapter.calls) == 1
        assert (
            adapter.calls[0]["headers"]["X-OTDZEN-Notification-Type"]
            == "pending_approval"
        )
        assert [delivery.status for delivery in deliveries] == [
            "skipped",
            "sent",
        ]

    asyncio.run(_with_session(scenario))


def test_uncertain_provider_failures_are_redacted_and_not_retried(monkeypatch):
    _configure_email(monkeypatch)

    async def scenario(session, _session_factory):
        _buyer, quote, _gate, _run = await _seed_sources(session)
        await enqueue_new_quote_notification(session, quote=quote)
        await session.commit()

        result = await run_buyer_notification_iteration(
            session,
            adapter=FailingAdapter(),
        )
        delivery = (
            await session.execute(select(BuyerNotificationDelivery))
        ).scalar_one()

        assert result.failed == 1
        assert result.retried == 0
        assert delivery.status == "failed"
        assert delivery.attempt_count == 1
        assert delivery.failure_code == "uncertain_send_requires_reconciliation"
        assert "provider response" not in str(delivery.__dict__)
        retry = await run_buyer_notification_iteration(session, adapter=FailingAdapter())
        assert retry.claimed == 0

    asyncio.run(_with_session(scenario))


def test_configuration_failure_does_not_claim_notifications(monkeypatch):
    import pytest
    monkeypatch.setenv("RENDER", "true")

    async def scenario(session, _session_factory):
        _buyer, quote, _gate, _run = await _seed_sources(session)
        delivery, _ = await enqueue_new_quote_notification(session, quote=quote)
        await session.commit()
        with pytest.raises(RuntimeError, match="UNSUBSCRIBE_SECRET"):
            await run_buyer_notification_iteration(session, adapter=CapturingAdapter())
        await session.refresh(delivery)
        assert delivery.status == "pending"
        assert delivery.attempt_count == 0

    asyncio.run(_with_session(scenario))


def test_old_pending_and_uncertain_claims_are_held(monkeypatch):
    _configure_email(monkeypatch)

    async def scenario(session, _session_factory):
        _buyer, quote, gate, _run = await _seed_sources(session)
        stale, _ = await enqueue_new_quote_notification(session, quote=quote)
        stale.created_at = utc_now() - timedelta(days=2)
        uncertain, _ = await enqueue_pending_approval_notification(session, approval_gate=gate)
        uncertain.status = "sending"
        uncertain.claimed_at = utc_now() - timedelta(hours=1)
        await session.commit()
        adapter = CapturingAdapter()
        result = await run_buyer_notification_iteration(session, adapter=adapter)
        assert result.claimed == 0
        assert not adapter.calls
        await session.refresh(stale)
        await session.refresh(uncertain)
        assert stale.status == uncertain.status == "failed"
        assert stale.failure_code == "stale_notification_requires_review"
        assert uncertain.failure_code == "uncertain_send_requires_reconciliation"

    asyncio.run(_with_session(scenario))


def test_public_unsubscribe_route_requires_valid_token(monkeypatch):
    _configure_email(monkeypatch)

    async def scenario(session, session_factory):
        buyer, _quote, _gate, _run = await _seed_sources(session)

        async def override_db():
            async with session_factory() as route_session:
                yield route_session

        api = FastAPI()
        api.include_router(build_buyer_notification_router())
        api.dependency_overrides[get_db] = override_db
        client = TestClient(api)
        token = create_unsubscribe_token(
            buyer_id=buyer.id,
            token_version=1,
        )

        confirmation = client.get(
            "/api/public/notification-unsubscribe",
            params={"token": token},
        )
        invalid = client.post(
            "/api/public/notification-unsubscribe",
            params={"token": f"{token[:-1]}x"},
        )
        applied = client.post(
            "/api/public/notification-unsubscribe",
            params={"token": token},
        )

        assert confirmation.status_code == 200
        assert "Unsubscribe" in confirmation.text
        assert invalid.status_code == 400
        assert applied.status_code == 200
        assert "You are unsubscribed" in applied.text

        async with session_factory() as verify_session:
            preference = (
                await verify_session.execute(
                    select(BuyerNotificationPreference).where(
                        BuyerNotificationPreference.buyer_id == buyer.id
                    )
                )
            ).scalar_one()
            assert preference.email_enabled is False

    asyncio.run(_with_session(scenario))
