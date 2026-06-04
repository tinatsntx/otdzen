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
    QuoteStatus,
    RequestStatus,
)
from packages.db.database import Base, get_db
from packages.db.models import (
    ApprovalGate,
    AuditEvent,
    AutopilotActivationRequest,
    Buyer,
    Conversation,
    Dealer,
    Message,
    ProductEvent,
    Quote,
    VehicleRequest,
    VoiceCallAttempt,
    WebformAttempt,
)
from services.api.main import app


def _client() -> TestClient:
    return TestClient(app, base_url="https://api.otdzen.app")


def _buyer_headers(buyer_id: int = 1, email: str | None = None) -> dict[str, str]:
    buyer_email = email or f"buyer{buyer_id}@example.com"
    return {
        "x-otdzen-internal-key": "topsecret",
        "x-otdzen-buyer-id": str(buyer_id),
        "x-otdzen-buyer-email": buyer_email,
        "x-otdzen-buyer-name": f"Buyer {buyer_id}",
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


def test_autopilot_readiness_requires_buyer_auth_and_scope(monkeypatch):
    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            async with session_factory() as session:
                session.add_all(
                    [
                        Buyer(id=1, email="buyer1@example.com", legal_name="Buyer One", home_state="TX", active=True),
                        Buyer(id=2, email="buyer2@example.com", legal_name="Buyer Two", home_state="TX", active=True),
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
                    ]
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            client = _client()

            unauthenticated = client.get(
                "/api/vehicle-requests/1/autopilot-readiness",
                headers={"x-otdzen-internal-key": "topsecret"},
            )
            assert unauthenticated.status_code == 401

            cross_buyer = client.get("/api/vehicle-requests/1/autopilot-readiness", headers=_buyer_headers(2))
            assert cross_buyer.status_code == 404

            cross_buyer_post = client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(2))
            assert cross_buyer_post.status_code == 404
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_not_ready_request_returns_blockers_and_records_blocked_events(monkeypatch):
    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            async with session_factory() as session:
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
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            client = _client()

            viewed = client.get("/api/vehicle-requests/1/autopilot-readiness", headers=_buyer_headers(1))
            assert viewed.status_code == 200
            viewed_payload = viewed.json()
            assert viewed_payload["ready"] is False
            assert viewed_payload["status"] == "needs_input"
            assert "vehicle_identity" in {item["key"] for item in viewed_payload["checklist"] if item["status"] == "missing"}
            assert any("target OTD" in reason for reason in viewed_payload["blocking_reasons"])

            requested = client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(1))
            assert requested.status_code == 200
            request_payload = requested.json()
            assert request_payload["ready"] is False
            assert request_payload["activation_requested"] is False

            async with session_factory() as session:
                audit_events = (await session.execute(select(AuditEvent).order_by(AuditEvent.id.asc()))).scalars().all()
                product_events = (await session.execute(select(ProductEvent).order_by(ProductEvent.id.asc()))).scalars().all()

                assert [event.event_type for event in audit_events] == [
                    "autopilot.readiness_checked",
                    "autopilot.activation_blocked",
                    "autopilot.activation_queue_blocked",
                ]
                assert [event.event_name for event in product_events] == [
                    "autopilot_readiness_viewed",
                    "autopilot_activation_blocked",
                    "autopilot_activation_queue_blocked",
                ]
                assert product_events[-1].properties_json["ready"] is False
                assert "actor_email" not in (audit_events[-1].payload_json or {})
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_ready_request_records_non_binding_activation_intent_without_outbound_actions(monkeypatch):
    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            async with session_factory() as session:
                session.add_all(
                    [
                        Buyer(id=1, email="buyer1@example.com", legal_name="Buyer One", home_state="TX", active=True),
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
                    ]
                )
                await session.flush()

                conversation = Conversation(
                    id=1,
                    buyer_id=1,
                    dealer_id=1,
                    vehicle_request_id=1,
                    channel=ConversationChannel.EMAIL,
                    state=ConversationState.AWAITING_DEALER,
                    subject_line="OTD request",
                    dealer_email="sales@austintoyota.example",
                    disclosure_version="email-v1",
                    policy_snapshot_id="policy-1",
                )
                session.add(conversation)
                await session.flush()
                session.add(
                    Message(
                        id=1,
                        conversation_id=1,
                        buyer_id=1,
                        provider="stub",
                        direction=MessageDirection.OUTBOUND,
                        channel=ConversationChannel.EMAIL,
                        subject="OTD request",
                        body_text="Please send an itemized OTD quote.",
                        raw_payload={},
                        delivery_status="draft",
                        parse_status="not_applicable",
                        policy_status="allowed",
                    )
                )
                session.add(
                    Quote(
                        id=1,
                        buyer_id=1,
                        vehicle_request_id=1,
                        conversation_id=1,
                        dealer_id=1,
                        source_message_id=1,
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
                    )
                )
                session.add(
                    ApprovalGate(
                        buyer_id=1,
                        vehicle_request_id=1,
                        gate_type=GateType.OUTBOUND_MESSAGE,
                        summary="Buyer should review any outbound dealer draft before delivery.",
                        status=GateStatus.PENDING,
                    )
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            client = _client()

            ready_response = client.get("/api/vehicle-requests/1/autopilot-readiness", headers=_buyer_headers(1))
            assert ready_response.status_code == 200
            ready_payload = ready_response.json()
            assert ready_payload["ready"] is True
            assert ready_payload["status"] == "ready"
            assert ready_payload["activation_requested"] is False
            assert any("approval gate" in warning for warning in ready_payload["warnings"])
            checklist_by_key = {item["key"]: item for item in ready_payload["checklist"]}
            assert checklist_by_key["target_otd"]["status"] == "complete"
            assert checklist_by_key["target_otd"]["value"] == 41000
            assert checklist_by_key["walkaway_otd"]["status"] == "complete"
            assert checklist_by_key["walkaway_otd"]["value"] == 42500

            activation = client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(1))
            assert activation.status_code == 200
            activation_payload = activation.json()
            assert activation_payload["ready"] is True
            assert activation_payload["status"] == "requested"
            assert activation_payload["activation_requested"] is True
            assert activation_payload["activation"]["status"] == "kickoff_plan_prepared"
            assert activation_payload["activation"]["kickoff_plan_prepared"] is True

            duplicate = client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(1))
            assert duplicate.status_code == 200
            assert duplicate.json()["status"] == "requested"
            assert duplicate.json()["activation"]["status"] == "kickoff_plan_prepared"

            async with session_factory() as session:
                activations = (await session.execute(select(AutopilotActivationRequest))).scalars().all()
                product_events = (await session.execute(select(ProductEvent).order_by(ProductEvent.id.asc()))).scalars().all()
                audit_events = (await session.execute(select(AuditEvent).order_by(AuditEvent.id.asc()))).scalars().all()
                conversations = (await session.execute(select(Conversation))).scalars().all()
                messages = (await session.execute(select(Message))).scalars().all()
                webforms = (await session.execute(select(WebformAttempt))).scalars().all()
                voice_calls = (await session.execute(select(VoiceCallAttempt))).scalars().all()
                gates = (await session.execute(select(ApprovalGate))).scalars().all()

                event_names = [event.event_name for event in product_events]
                event_types = [event.event_type for event in audit_events]
                assert event_names.count("autopilot_readiness_viewed") == 1
                assert event_names.count("autopilot_activation_requested") == 1
                assert event_names.count("autopilot_activation_queued") == 1
                assert event_names.count("autopilot_automated_policy_review_policy_safe") == 1
                activation_audits = [event for event in audit_events if event.event_type == "autopilot.activation_requested"]
                queued_audits = [event for event in audit_events if event.event_type == "autopilot.activation_queued"]
                assert len(activation_audits) == 1
                assert len(queued_audits) == 1
                assert event_types.count("autopilot.automated_policy_review_policy_safe") == 1
                assert activation_audits[0].payload_json["non_binding"] is True
                assert activation_audits[0].payload_json["outreach_triggered"] is False
                assert len(activations) == 1
                activation_record = activations[0]
                assert activation_record.status == "kickoff_plan_prepared"
                assert activation_record.reviewed_by_operator_id is None
                plan = activation_record.kickoff_plan_json
                assert plan["kickoff_draft_packet"]["draft_status"] == "prepared"
                assert plan["automated_policy_review"]["status"] == "policy_safe_outreach_ready"
                assert plan["autopilot_authorization"]["status"] == "policy_safe_outreach_ready"
                assert plan["autopilot_authorization"]["approval_gate_id"] is None
                assert len(conversations) == 1
                assert len(messages) == 1
                assert len(gates) == 1
                assert webforms == []
                assert voice_calls == []
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())
