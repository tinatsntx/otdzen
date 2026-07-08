import asyncio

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
    MessageDirection,
    RequestStatus,
)
from packages.db.database import Base, get_db
from packages.db.models import (
    ApprovalGate,
    AuditEvent,
    AutomationRecoveryAction,
    Buyer,
    Conversation,
    Dealer,
    Message,
    RouteStrategy,
    VehicleRequest,
    VoiceCallAttempt,
)
from services.api.main import app
from services.automation.recovery import normalize_recovery_action_type


def _client() -> TestClient:
    return TestClient(app, base_url="https://api.otdzen.app")


def _operator_headers() -> dict[str, str]:
    return {
        "x-otdzen-internal-key": "topsecret",
        "x-otdzen-operator-email": "operator@otdzen.app",
        "x-otdzen-operator-name": "Operator",
        "x-otdzen-operator-role": "operator",
    }


async def _seed_recovery_context(session) -> None:
    buyer = Buyer(
        id=1,
        email="buyer@example.com",
        legal_name="Buyer",
        home_state="TX",
        active=True,
    )
    dealer = Dealer(
        id=1,
        rooftop_name="City Toyota",
        group_name="City Auto",
        state="TX",
        city="Austin",
        franchise_brand="Toyota",
        primary_domain="citytoyota.com",
        contact_email="sales@citytoyota.com",
        response_score=0.9,
        active=True,
    )
    vehicle_request = VehicleRequest(
        id=1,
        buyer_id=1,
        purchase_state="TX",
        make="Toyota",
        model="4Runner",
        trim="TRD Pro",
        year_range="2026",
        drivetrain="4WD",
        msrp_cap=62000,
        target_otd=39800,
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
        subject_line="OTD request: 2026 Toyota 4Runner",
        dealer_email="sales@citytoyota.com",
        disclosure_version="email-v1-2026-03",
    )
    recoverable_message = Message(
        id=1,
        conversation_id=1,
        buyer_id=1,
        provider="stub",
        direction=MessageDirection.OUTBOUND,
        channel=ConversationChannel.EMAIL,
        subject="Dealer quote request",
        body_text="Please send your best itemized out-the-door quote.",
        delivery_status="send_failed",
        policy_status="pending",
    )
    gated_message = Message(
        id=2,
        conversation_id=1,
        buyer_id=1,
        provider="stub",
        direction=MessageDirection.OUTBOUND,
        channel=ConversationChannel.EMAIL,
        subject="Contract approval",
        body_text="Please accept this purchase contract.",
        delivery_status="blocked",
        policy_status="approval_required",
        requires_buyer_approval=True,
    )
    gate = ApprovalGate(
        id=1,
        buyer_id=1,
        vehicle_request_id=1,
        conversation_id=1,
        message_id=2,
        gate_type=GateType.OUTBOUND_MESSAGE,
        summary="Buyer approval required",
        status=GateStatus.PENDING,
    )
    session.add_all(
        [
            buyer,
            dealer,
            vehicle_request,
            conversation,
            recoverable_message,
            gated_message,
            gate,
        ]
    )
    await session.flush()


async def _run_with_db(monkeypatch, scenario):
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

    async def override_db():
        async with session_factory() as session:
            yield session

    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with session_factory() as session:
            await _seed_recovery_context(session)
            await session.commit()

        app.dependency_overrides[get_db] = override_db
        monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
        await scenario(session_factory)
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


def test_recovery_plan_is_operator_protected_and_dry_run_does_not_touch_routes(
    monkeypatch,
):
    async def scenario(session_factory):
        client = _client()
        unauthenticated = client.post(
            "/api/admin/automation-health/recovery-plan",
            headers={"x-otdzen-internal-key": "topsecret"},
            json={
                "idempotency_key": "plan-route-1",
                "action_type": "refresh_route_strategy",
                "conversation_id": 1,
            },
        )
        assert unauthenticated.status_code == 403
        unauthenticated_list = client.get(
            "/api/admin/automation-health/recovery-actions",
            headers={"x-otdzen-internal-key": "topsecret"},
        )
        assert unauthenticated_list.status_code == 403

        response = client.post(
            "/api/admin/automation-health/recovery-plan",
            headers=_operator_headers(),
            json={
                "idempotency_key": "plan-route-1",
                "action_type": "refresh_route_strategy",
                "conversation_id": 1,
            },
        )
        assert response.status_code == 200
        payload = response.json()
        assert payload["status"] == "planned"
        assert payload["dry_run"] is True

        async with session_factory() as session:
            route_count = len(
                (await session.execute(select(RouteStrategy))).scalars().all()
            )
            assert route_count == 0

    asyncio.run(_run_with_db(monkeypatch, scenario))


def test_refresh_route_strategy_executes_once_for_same_idempotency_key(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        body = {
            "idempotency_key": "exec-route-1",
            "action_type": "refresh_route_strategy",
            "conversation_id": 1,
        }
        first = client.post(
            "/api/admin/automation-health/recovery-actions",
            headers=_operator_headers(),
            json=body,
        )
        second = client.post(
            "/api/admin/automation-health/recovery-actions",
            headers=_operator_headers(),
            json=body,
        )

        assert first.status_code == 200
        assert second.status_code == 200
        assert first.json()["id"] == second.json()["id"]
        assert first.json()["status"] == "executed"
        listed = client.get(
            "/api/admin/automation-health/recovery-actions?status=executed",
            headers=_operator_headers(),
        )
        assert listed.status_code == 200
        listed_payload = listed.json()
        assert len(listed_payload) == 1
        assert listed_payload[0]["id"] == first.json()["id"]

        async with session_factory() as session:
            route_strategies = (
                (await session.execute(select(RouteStrategy))).scalars().all()
            )
            assert len(route_strategies) == 1
            actions = (
                (await session.execute(select(AutomationRecoveryAction)))
                .scalars()
                .all()
            )
            assert len(actions) == 1
            events = (
                (
                    await session.execute(
                        select(AuditEvent).where(
                            AuditEvent.event_type == "automation_recovery.executed"
                        )
                    )
                )
                .scalars()
                .all()
            )
            assert len(events) == 1

    asyncio.run(_run_with_db(monkeypatch, scenario))


def test_retry_failed_email_reruns_policy_and_keeps_message_as_draft(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        response = client.post(
            "/api/admin/automation-health/recovery-actions",
            headers=_operator_headers(),
            json={
                "idempotency_key": "exec-email-1",
                "action_type": "prepare_email_retry_draft",
                "message_id": 1,
            },
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload["status"] == "executed"
        assert payload["action_type"] == "prepare_email_retry_draft"
        assert payload["message_id"] == 1
        assert payload["policy_decision_json"]["allowed"] is True

        async with session_factory() as session:
            message = await session.get(Message, 1)
            assert message is not None
            assert message.delivery_status == "draft"
            assert message.policy_decision_id is not None
            assert message.policy_decision_json["allowed"] is True

    asyncio.run(_run_with_db(monkeypatch, scenario))


def test_legacy_recovery_action_alias_maps_to_canonical_action(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        response = client.post(
            "/api/admin/automation-health/recovery-plan",
            headers=_operator_headers(),
            json={
                "idempotency_key": "legacy-email-alias-1",
                "action_type": "retry_failed_email_or_draft",
                "message_id": 1,
            },
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload["action_type"] == "prepare_email_retry_draft"
        assert payload["channel"] == "email"
        assert payload["plan_json"]["requires_policy_check"] is True

    asyncio.run(_run_with_db(monkeypatch, scenario))


def test_retry_failed_email_does_not_bypass_pending_approval_gate(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        response = client.post(
            "/api/admin/automation-health/recovery-actions",
            headers=_operator_headers(),
            json={
                "idempotency_key": "exec-email-blocked-1",
                "action_type": "prepare_email_retry_draft",
                "message_id": 2,
            },
        )

        assert response.status_code == 200
        payload = response.json()
        assert payload["status"] == "blocked"
        assert "approval" in payload["result_json"]["blocked_reason"].lower()

        async with session_factory() as session:
            message = await session.get(Message, 2)
            assert message is not None
            assert message.delivery_status == "blocked"
            assert message.policy_status == "approval_required"

    asyncio.run(_run_with_db(monkeypatch, scenario))


def test_plan_only_voice_recovery_does_not_create_voice_attempt(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        response = client.post(
            "/api/admin/automation-health/recovery-actions",
            headers=_operator_headers(),
            json={
                "idempotency_key": "exec-voice-plan-only-1",
                "action_type": "prepare_voice_contact_plan",
                "conversation_id": 1,
            },
        )

        assert response.status_code == 200
        assert response.json()["status"] == "blocked"

        async with session_factory() as session:
            attempts = (await session.execute(select(VoiceCallAttempt))).scalars().all()
            assert attempts == []

    asyncio.run(_run_with_db(monkeypatch, scenario))


def test_normalize_recovery_action_type():
    # Empty values return 'operator_review'
    assert normalize_recovery_action_type(None) == "operator_review"
    assert normalize_recovery_action_type("") == "operator_review"
    assert normalize_recovery_action_type("   ") == "operator_review"

    # Action names are properly formatted
    assert (
        normalize_recovery_action_type(" RETRY-failed-email-or-draft ")
        == "prepare_email_retry_draft"
    )
    assert normalize_recovery_action_type("SOME-action_type") == "some_action_type"

    # Aliases are resolved correctly
    assert (
        normalize_recovery_action_type("retry_failed_email_or_draft")
        == "prepare_email_retry_draft"
    )
    assert (
        normalize_recovery_action_type("prepare_webform_retry")
        == "prepare_webform_retry_plan"
    )
    assert (
        normalize_recovery_action_type("prepare_sms_bridge_followup")
        == "prepare_sms_followup_plan"
    )
    assert (
        normalize_recovery_action_type("prepare_voice_contact_retry")
        == "prepare_voice_contact_plan"
    )
    assert (
        normalize_recovery_action_type("rerun_contact_discovery")
        == "prepare_contact_discovery_plan"
    )
    assert (
        normalize_recovery_action_type("mark_policy_blocked_no_action")
        == "policy_blocked_no_action"
    )

    # Unknown actions are returned correctly in their normalized form
    assert normalize_recovery_action_type("unknown_action") == "unknown_action"
