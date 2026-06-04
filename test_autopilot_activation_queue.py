import asyncio
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from packages.core.enums import FinanceMode, QuoteStatus, RequestStatus
from packages.core.time import utc_now
from packages.db.database import Base, get_db
from packages.db.models import (
    ApprovalGate,
    AuditEvent,
    AutopilotActivationRequest,
    AutopilotLaunchEligibilityRule,
    Buyer,
    ContactDiscoveryAttempt,
    Conversation,
    Dealer,
    EmailDeliveryEvent,
    MaskedNumberBinding,
    Message,
    ProductEvent,
    Quote,
    SmsBridgeState,
    SourcingJob,
    VehicleRequest,
    VoiceCallAttempt,
    WebchatTranscript,
    WebformAttempt,
)
from services.api.main import app


def _client() -> TestClient:
    return TestClient(app, base_url="https://api.otdzen.app")


def _buyer_headers(buyer_id: int = 1) -> dict[str, str]:
    return {
        "x-otdzen-internal-key": "topsecret",
        "x-otdzen-buyer-id": str(buyer_id),
        "x-otdzen-buyer-email": f"buyer{buyer_id}@example.com",
        "x-otdzen-buyer-name": f"Buyer {buyer_id}",
    }


def _admin_headers() -> dict[str, str]:
    return {
        "x-otdzen-internal-key": "topsecret",
        "x-otdzen-operator-email": "admin@otdzen.app",
        "x-otdzen-operator-name": "Admin",
        "x-otdzen-operator-role": "admin",
    }


async def _autopilot_side_effect_record_counts(session) -> dict[str, int]:
    models = {
        "conversations": Conversation,
        "messages": Message,
        "webforms": WebformAttempt,
        "sms_bridge_states": SmsBridgeState,
        "masked_number_bindings": MaskedNumberBinding,
        "voice_calls": VoiceCallAttempt,
        "contact_discovery": ContactDiscoveryAttempt,
        "webchat_transcripts": WebchatTranscript,
        "email_delivery_events": EmailDeliveryEvent,
    }
    return {
        name: len((await session.execute(select(model))).scalars().all())
        for name, model in models.items()
    }


async def _engine_session():
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return engine, session_factory


async def _seed_ready_context(session) -> None:
    session.add_all(
        [
            Buyer(id=1, email="buyer1@example.com", legal_name="Buyer One", home_state="TX", active=True),
            Buyer(id=2, email="buyer2@example.com", legal_name="Buyer Two", home_state="TX", active=True),
            Dealer(
                id=1,
                rooftop_name="Austin Toyota",
                group_name="Austin Toyota Group",
                state="TX",
                city="Austin",
                franchise_brand="Toyota",
                primary_domain="austintoyota.example",
                contact_email="sales@austintoyota.example",
                response_score=0.8,
                active=True,
            ),
            VehicleRequest(
                id=1,
                buyer_id=1,
                purchase_state="TX",
                search_city="Austin",
                make="Toyota",
                model="RAV4",
                trim="XLE",
                year_range="2026",
                drivetrain="AWD",
                msrp_cap=43000,
                target_otd=41000,
                walk_away_otd=42500,
                finance_mode=FinanceMode.CASH,
                radius_miles=100,
                status=RequestStatus.AWAITING_QUOTES,
            ),
            VehicleRequest(
                id=2,
                buyer_id=2,
                purchase_state="TX",
                search_city="Dallas",
                make="Toyota",
                model="Camry",
                trim="SE",
                year_range="2026",
                drivetrain="FWD",
                msrp_cap=36000,
                target_otd=34500,
                walk_away_otd=35800,
                finance_mode=FinanceMode.CASH,
                radius_miles=75,
                status=RequestStatus.AWAITING_QUOTES,
            ),
        ]
    )
    await session.flush()
    session.add_all(
        [
            AutopilotLaunchEligibilityRule(
                id=1,
                state_code="TX",
                channel="email_draft_review",
                status="eligible",
                disclosure_version="email-v1",
                reason="Email draft review is eligible for staged operator review in Texas.",
                source="test",
                active=True,
            ),
            AutopilotLaunchEligibilityRule(
                id=2,
                state_code="TX",
                channel="email",
                status="review_required",
                disclosure_version="email-v1",
                reason="Live email requires later launch review.",
                source="test",
                active=True,
            ),
        ]
    )
    session.add_all(
        [
            Quote(
                id=1,
                buyer_id=1,
                vehicle_request_id=1,
                dealer_id=1,
                source_type="upload",
                vehicle_price=40500,
                dealer_discount=2500,
                manufacturer_incentives=0,
                clean_selling_price=40500,
                conditional_rebates_total=0,
                dealer_addons_total=0,
                doc_fee=225,
                tax=2450,
                registration=125,
                other_fees_total=0,
                out_the_door_total=43300,
                clean_out_the_door_total=43300,
                comparable_score=0.9,
                parse_confidence=0.91,
                status=QuoteStatus.VERIFIED,
            ),
            Quote(
                id=2,
                buyer_id=2,
                vehicle_request_id=2,
                dealer_id=1,
                source_type="upload",
                vehicle_price=33200,
                dealer_discount=1600,
                manufacturer_incentives=0,
                clean_selling_price=33200,
                conditional_rebates_total=0,
                dealer_addons_total=0,
                doc_fee=225,
                tax=2000,
                registration=125,
                other_fees_total=0,
                out_the_door_total=35550,
                clean_out_the_door_total=35550,
                comparable_score=0.85,
                parse_confidence=0.9,
                status=QuoteStatus.VERIFIED,
            ),
        ]
    )
    await session.flush()


async def _run_with_db(monkeypatch, seed, scenario) -> None:
    engine, session_factory = await _engine_session()

    async def override_db():
        async with session_factory() as session:
            yield session

    try:
        async with session_factory() as session:
            await seed(session)
            await session.commit()

        app.dependency_overrides[get_db] = override_db
        monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
        await scenario(session_factory)
    finally:
        app.dependency_overrides.clear()
        await engine.dispose()


def test_ready_autopilot_request_creates_idempotent_activation_queue_record(monkeypatch):
    async def scenario(session_factory):
        client = _client()

        async with session_factory() as session:
            before_counts = await _autopilot_side_effect_record_counts(session)

        first = client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(1))
        second = client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(1))

        assert first.status_code == 200
        assert second.status_code == 200
        first_payload = first.json()
        second_payload = second.json()
        assert first_payload["activation"]["status"] == "kickoff_plan_prepared"
        assert first_payload["activation"]["kickoff_plan_prepared"] is True
        assert second_payload["activation"]["id"] == first_payload["activation"]["id"]
        assert second_payload["activation"]["status"] == "kickoff_plan_prepared"
        assert second_payload["activation"]["kickoff_plan_prepared"] is True

        async with session_factory() as session:
            after_counts = await _autopilot_side_effect_record_counts(session)
            activations = (await session.execute(select(AutopilotActivationRequest))).scalars().all()
            gates = (await session.execute(select(ApprovalGate))).scalars().all()
            product_events = (await session.execute(select(ProductEvent).order_by(ProductEvent.id.asc()))).scalars().all()
            audit_events = (await session.execute(select(AuditEvent).order_by(AuditEvent.id.asc()))).scalars().all()

            assert after_counts == before_counts
            assert gates == []
            assert len(activations) == 1
            activation = activations[0]
            assert activation.buyer_id == 1
            assert activation.vehicle_request_id == 1
            assert activation.status == "kickoff_plan_prepared"
            assert activation.reviewed_by_operator_id is None
            assert activation.readiness_snapshot_json["ready"] is True
            plan = activation.kickoff_plan_json
            assert plan["kickoff_draft_packet"]["draft_status"] == "prepared"
            assert plan["automated_policy_review"]["status"] == "policy_safe_outreach_ready"
            assert plan["automated_policy_review"]["reviewed_by"] == "ai_policy_pipeline"
            assert plan["automated_policy_review"]["approval_gate_id"] is None
            assert plan["autopilot_authorization"]["status"] == "policy_safe_outreach_ready"
            assert plan["autopilot_authorization"]["approval_gate_id"] is None
            assert plan["autopilot_authorization"]["scope_summary"]["automated_policy_review"] is True
            assert plan["autopilot_authorization"]["outreach_triggered"] is False
            assert [event.event_name for event in product_events].count("autopilot_activation_queued") == 1
            assert [event.event_name for event in product_events].count("autopilot_automated_policy_review_policy_safe") == 1
            assert [event.event_type for event in audit_events].count("autopilot.activation_queued") == 1
            assert [event.event_type for event in audit_events].count("autopilot.automated_policy_review_policy_safe") == 1

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_buyer_activation_status_is_buyer_scoped(monkeypatch):
    async def scenario(_session_factory):
        client = _client()
        assert client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(1)).status_code == 200

        own = client.get("/api/vehicle-requests/1/autopilot-activation", headers=_buyer_headers(1))
        cross_request = client.get("/api/vehicle-requests/1/autopilot-activation", headers=_buyer_headers(2))

        assert own.status_code == 200
        assert own.json()["activation"]["vehicle_request_id"] == 1
        assert cross_request.status_code == 404

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_not_ready_request_does_not_create_activation_record(monkeypatch):
    async def seed_not_ready(session) -> None:
        session.add_all(
            [
                Buyer(id=1, email="buyer1@example.com", legal_name="Buyer One", home_state="TX", active=True),
                VehicleRequest(
                    id=1,
                    buyer_id=1,
                    purchase_state=None,
                    search_city=None,
                    make="Toyota",
                    model="RAV4",
                    trim="",
                    year_range=None,
                    drivetrain="AWD",
                    msrp_cap=43000,
                    target_otd=None,
                    walk_away_otd=None,
                    finance_mode=FinanceMode.UNDECIDED,
                    radius_miles=None,
                    status=RequestStatus.SOURCING,
                ),
            ]
        )
        await session.flush()

    async def scenario(session_factory):
        client = _client()
        response = client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(1))
        assert response.status_code == 200
        assert response.json()["ready"] is False
        assert response.json()["activation"] is None

        async with session_factory() as session:
            activations = (await session.execute(select(AutopilotActivationRequest))).scalars().all()
            product_events = (await session.execute(select(ProductEvent).order_by(ProductEvent.id.asc()))).scalars().all()
            audit_events = (await session.execute(select(AuditEvent).order_by(AuditEvent.id.asc()))).scalars().all()
            assert activations == []
            assert "autopilot_activation_queue_blocked" in [event.event_name for event in product_events]
            assert "autopilot.activation_queue_blocked" in [event.event_type for event in audit_events]

    asyncio.run(_run_with_db(monkeypatch, seed_not_ready, scenario))


def test_operator_queue_is_admin_protected_and_exposes_detail(monkeypatch):
    async def scenario(_session_factory):
        client = _client()
        assert client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(1)).status_code == 200

        blocked = client.get("/api/admin/autopilot-activations", headers={"x-otdzen-internal-key": "topsecret"})
        assert blocked.status_code == 403

        listed = client.get("/api/admin/autopilot-activations", headers=_admin_headers())
        assert listed.status_code == 200
        payload = listed.json()
        assert len(payload) == 1
        assert payload[0]["vehicle_request_id"] == 1
        assert payload[0]["buyer_summary"]["id"] == 1
        assert "email" not in payload[0]["buyer_summary"]

        detail = client.get(f"/api/admin/autopilot-activations/{payload[0]['id']}", headers=_admin_headers())
        assert detail.status_code == 200
        assert detail.json()["readiness_snapshot_json"]["outreach_triggered"] is False

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_operator_queue_hides_internal_activations_before_limit_and_direct_actions(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        activation_response = client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(1))
        assert activation_response.status_code == 200
        live_activation_id = activation_response.json()["activation"]["id"]

        async with session_factory() as session:
            requested_at = utc_now() + timedelta(minutes=1)
            session.add_all(
                [
                    Buyer(
                        id=3,
                        email="qa-buyer@internal.example",
                        legal_name="QA Internal Buyer",
                        home_state="TX",
                        active=True,
                    ),
                    VehicleRequest(
                        id=3,
                        buyer_id=3,
                        purchase_state="TX",
                        search_city="Dallas",
                        make="Toyota",
                        model="Sienna",
                        trim="Limited",
                        year_range="2026",
                        drivetrain="AWD",
                        msrp_cap=56000,
                        target_otd=54000,
                        walk_away_otd=55500,
                        finance_mode=FinanceMode.CASH,
                        radius_miles=100,
                        status=RequestStatus.AWAITING_QUOTES,
                    ),
                    AutopilotActivationRequest(
                        id=99,
                        buyer_id=3,
                        vehicle_request_id=3,
                        requested_by_buyer_id=3,
                        status="ready_for_operator_review",
                        requested_at=requested_at,
                        readiness_snapshot_json={
                            "ready": True,
                            "blocking_reasons": [],
                            "warnings": [],
                            "outreach_triggered": False,
                        },
                    ),
                ]
            )
            await session.commit()

        listed = client.get("/api/admin/autopilot-activations?limit=1", headers=_admin_headers())
        assert listed.status_code == 200
        payload = listed.json()
        assert [activation["id"] for activation in payload] == [live_activation_id]

        direct_detail = client.get("/api/admin/autopilot-activations/99", headers=_admin_headers())
        direct_readiness = client.get("/api/admin/autopilot-activations/99/execution-readiness", headers=_admin_headers())
        direct_action = client.post("/api/admin/autopilot-activations/99/prepare-kickoff-plan", headers=_admin_headers())
        assert direct_detail.status_code == 404
        assert direct_readiness.status_code == 404
        assert direct_action.status_code == 404

        async with session_factory() as session:
            hidden_activation = await session.get(AutopilotActivationRequest, 99)
            assert hidden_activation is not None
            assert hidden_activation.status == "ready_for_operator_review"
            assert hidden_activation.kickoff_plan_json in (None, {})

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_prepare_kickoff_plan_is_plan_only_and_records_events(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        activation_response = client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(1))
        activation_id = activation_response.json()["activation"]["id"]

        async with session_factory() as session:
            before_counts = {
                "conversations": len((await session.execute(select(Conversation))).scalars().all()),
                "messages": len((await session.execute(select(Message))).scalars().all()),
                "webforms": len((await session.execute(select(WebformAttempt))).scalars().all()),
                "voice_calls": len((await session.execute(select(VoiceCallAttempt))).scalars().all()),
                "contact_discovery": len((await session.execute(select(ContactDiscoveryAttempt))).scalars().all()),
                "sourcing_jobs": len((await session.execute(select(SourcingJob))).scalars().all()),
            }

        blocked = client.post(
            f"/api/admin/autopilot-activations/{activation_id}/prepare-kickoff-plan",
            headers={"x-otdzen-internal-key": "topsecret"},
        )
        assert blocked.status_code == 403

        prepared = client.post(
            f"/api/admin/autopilot-activations/{activation_id}/prepare-kickoff-plan",
            headers=_admin_headers(),
        )
        assert prepared.status_code == 200
        prepared_payload = prepared.json()
        assert prepared_payload["activation"]["status"] == "kickoff_plan_prepared"
        assert prepared_payload["plan"]["plan_only"] is True
        assert prepared_payload["plan"]["outreach_triggered"] is False
        assert "send_email" in prepared_payload["plan"]["forbidden_actions"]

        async with session_factory() as session:
            after_counts = {
                "conversations": len((await session.execute(select(Conversation))).scalars().all()),
                "messages": len((await session.execute(select(Message))).scalars().all()),
                "webforms": len((await session.execute(select(WebformAttempt))).scalars().all()),
                "voice_calls": len((await session.execute(select(VoiceCallAttempt))).scalars().all()),
                "contact_discovery": len((await session.execute(select(ContactDiscoveryAttempt))).scalars().all()),
                "sourcing_jobs": len((await session.execute(select(SourcingJob))).scalars().all()),
            }
            product_events = (await session.execute(select(ProductEvent))).scalars().all()
            audit_events = (await session.execute(select(AuditEvent))).scalars().all()

            assert after_counts == before_counts
            assert "autopilot_kickoff_plan_prepared" in [event.event_name for event in product_events]
            assert "autopilot.kickoff_plan_prepared" in [event.event_type for event in audit_events]

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))
