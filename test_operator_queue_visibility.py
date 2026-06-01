import asyncio

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from packages.core.enums import (
    ActorType,
    ConversationChannel,
    ConversationState,
    FinanceMode,
    GateStatus,
    GateType,
    QuoteStatus,
    RequestStatus,
)
from packages.db.database import Base, get_db
from packages.db.models import ApprovalGate, AuditEvent, Buyer, Conversation, Dealer, Quote, VehicleRequest
from services.api.main import app
from services.api.security import reset_rate_limit_store


def _client() -> TestClient:
    return TestClient(app, base_url="https://api.otdzen.app")


def _operator_headers() -> dict[str, str]:
    return {
        "x-otdzen-internal-key": "topsecret",
        "x-otdzen-operator-email": "operator@otdzen.app",
        "x-otdzen-operator-name": "Operator",
        "x-otdzen-operator-role": "admin",
    }


def _buyer_headers() -> dict[str, str]:
    return {
        "x-otdzen-internal-key": "topsecret",
        "x-otdzen-buyer-id": "1",
        "x-otdzen-buyer-email": "buyer@example.com",
        "x-otdzen-buyer-name": "Buyer",
    }


def test_operator_dashboard_stats_and_compare_board_ignore_internal_requests(monkeypatch):
    async def scenario():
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
                session.add_all(
                    [
                        Buyer(
                            id=1,
                            email="buyer@example.com",
                            legal_name="Buyer",
                            home_state="TX",
                            active=True,
                        ),
                        Buyer(
                            id=2,
                            email="buyer2@mock.com",
                            legal_name="Codex Verification Buyer",
                            home_state="TX",
                            active=True,
                        ),
                        VehicleRequest(
                            id=1,
                            buyer_id=1,
                            purchase_state="TX",
                            make="Lexus",
                            model="LX",
                            trim="LX 600 Luxury",
                            year_range="2026",
                            drivetrain="4WD",
                            msrp_cap=116950,
                            target_otd=124542,
                            finance_mode=FinanceMode.CASH,
                            radius_miles=100,
                            status=RequestStatus.AWAITING_QUOTES,
                        ),
                        VehicleRequest(
                            id=2,
                            buyer_id=2,
                            purchase_state="TX",
                            make="Acura",
                            model="RDX",
                            trim="A-Spec Advance",
                            year_range="2026",
                            drivetrain="AWD",
                            msrp_cap=56000,
                            target_otd=55250,
                            finance_mode=FinanceMode.CASH,
                            radius_miles=100,
                            status=RequestStatus.AWAITING_QUOTES,
                        ),
                        Dealer(
                            id=1,
                            rooftop_name="Lexus Dallas",
                            group_name="Park Place",
                            state="TX",
                            city="Plano",
                            franchise_brand="Lexus",
                            primary_domain="parkplacelexusplano.com",
                            contact_email="sales@parkplacelexusplano.com",
                            response_score=0.8,
                            active=True,
                        ),
                        Dealer(
                            id=2,
                            rooftop_name="Metro Acura",
                            group_name="Metro Auto",
                            state="TX",
                            city="Dallas",
                            franchise_brand="Acura",
                            primary_domain="metroacura.com",
                            contact_email="sales@metroacura.com",
                            response_score=0.7,
                            active=True,
                        ),
                    ]
                )
                await session.flush()
                session.add_all(
                    [
                        Conversation(
                            id=1,
                            buyer_id=1,
                            dealer_id=1,
                            vehicle_request_id=1,
                            channel=ConversationChannel.EMAIL,
                            state=ConversationState.AWAITING_DEALER,
                        ),
                        Conversation(
                            id=2,
                            buyer_id=2,
                            dealer_id=2,
                            vehicle_request_id=2,
                            channel=ConversationChannel.EMAIL,
                            state=ConversationState.AWAITING_DEALER,
                        ),
                    ]
                )
                await session.flush()
                session.add_all(
                    [
                        Quote(
                            id=1,
                            conversation_id=1,
                            dealer_id=1,
                            vehicle_price=112000,
                            dealer_discount=0,
                            manufacturer_incentives=0,
                            dealer_addons_total=0,
                            doc_fee=150,
                            tax=9000,
                            registration=392,
                            other_fees_total=0,
                            out_the_door_total=121542,
                            clean_out_the_door_total=121542,
                            parse_confidence=0.97,
                            status=QuoteStatus.VERIFIED,
                        ),
                        Quote(
                            id=2,
                            conversation_id=2,
                            dealer_id=2,
                            vehicle_price=50000,
                            dealer_discount=0,
                            manufacturer_incentives=0,
                            dealer_addons_total=0,
                            doc_fee=150,
                            tax=4000,
                            registration=250,
                            other_fees_total=0,
                            out_the_door_total=54400,
                            clean_out_the_door_total=54400,
                            parse_confidence=0.97,
                            status=QuoteStatus.VERIFIED,
                        ),
                        ApprovalGate(
                            id=1,
                            buyer_id=1,
                            vehicle_request_id=1,
                            conversation_id=1,
                            gate_type=GateType.OUTBOUND_MESSAGE,
                            summary="Live buyer approval",
                            status=GateStatus.PENDING,
                        ),
                        ApprovalGate(
                            id=2,
                            buyer_id=2,
                            vehicle_request_id=2,
                            conversation_id=2,
                            gate_type=GateType.DEPOSIT,
                            summary="Internal demo approval",
                            status=GateStatus.PENDING,
                        ),
                        AuditEvent(
                            id=1,
                            actor_type=ActorType.BUYER,
                            actor_id="1",
                            buyer_id=1,
                            event_type="vehicle_request.created",
                            entity_type="vehicle_request",
                            entity_id="1",
                            payload_json={"buyer_id": 1, "vehicle_request_id": 1},
                        ),
                        AuditEvent(
                            id=2,
                            actor_type=ActorType.BUYER,
                            actor_id="2",
                            buyer_id=2,
                            event_type="vehicle_request.created",
                            entity_type="vehicle_request",
                            entity_id="2",
                            payload_json={"buyer_id": 2, "vehicle_request_id": 2},
                        ),
                        AuditEvent(
                            id=3,
                            actor_type=ActorType.OPERATOR,
                            actor_id="operator@otdzen.app",
                            event_type="operator.login",
                            entity_type="operator_user",
                            entity_id="1",
                            payload_json={"actor_name": "Operator"},
                        ),
                        AuditEvent(
                            id=4,
                            actor_type=ActorType.OPERATOR,
                            actor_id="operator@otdzen.app",
                            event_type="approval_gate.resolved",
                            entity_type="approval_gate",
                            entity_id="2",
                            payload_json={"conversation_id": 2},
                        ),
                        AuditEvent(
                            id=5,
                            actor_type=ActorType.SYSTEM,
                            actor_id=None,
                            event_type="operator_user.created",
                            entity_type="operator_user",
                            entity_id="1",
                            payload_json={},
                        ),
                    ]
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            reset_rate_limit_store()
            client = _client()

            stats_response = client.get("/api/dashboard/stats", headers=_operator_headers())
            assert stats_response.status_code == 200
            assert stats_response.json()["active_requests"] == 1
            assert stats_response.json()["pending_approvals"] == 1
            assert stats_response.json()["quotes_received"] == 1

            requests_response = client.get("/api/vehicle-requests", headers=_operator_headers())
            assert requests_response.status_code == 200
            requests_payload = requests_response.json()
            assert len(requests_payload) == 1
            assert requests_payload[0]["id"] == 1
            assert requests_payload[0]["internal_record"] is False

            direct_internal_response = client.get("/api/vehicle-requests/2", headers=_operator_headers())
            assert direct_internal_response.status_code == 404

            internal_conversations_response = client.get(
                "/api/vehicle-requests/2/conversations",
                headers=_operator_headers(),
            )
            assert internal_conversations_response.status_code == 404

            internal_conversation_response = client.get("/api/conversations/2", headers=_operator_headers())
            assert internal_conversation_response.status_code == 404

            internal_compare_response = client.get("/api/vehicle-requests/2/compare-table", headers=_operator_headers())
            assert internal_compare_response.status_code == 404

            approvals_response = client.get("/api/approvals", headers=_operator_headers())
            assert approvals_response.status_code == 200
            approvals_payload = approvals_response.json()
            assert [item["id"] for item in approvals_payload] == [1]

            internal_approval_response = client.post("/api/approvals/2/approve", headers=_operator_headers())
            assert internal_approval_response.status_code == 404
            async with session_factory() as session:
                internal_gate = await session.get(ApprovalGate, 2)
                assert internal_gate is not None
                assert internal_gate.status == GateStatus.PENDING

            audit_response = client.get("/api/audit-events?limit=10", headers=_operator_headers())
            assert audit_response.status_code == 200
            audit_payload = audit_response.json()
            assert {item["id"] for item in audit_payload} == {1, 3, 5}
            assert all(item["payload_json"].get("buyer_id") != 2 for item in audit_payload)

            buyer_audit_response = client.get("/api/audit-events?limit=10", headers=_buyer_headers())
            assert buyer_audit_response.status_code == 200
            buyer_audit_payload = buyer_audit_response.json()
            assert {item["id"] for item in buyer_audit_payload} == {1}

            unauthenticated_audit_response = client.get(
                "/api/audit-events?limit=10",
                headers={"x-otdzen-internal-key": "topsecret"},
            )
            assert unauthenticated_audit_response.status_code == 401

            compare_response = client.get("/api/compare-board", headers=_operator_headers())
            assert compare_response.status_code == 200
            compare_payload = compare_response.json()
            assert len(compare_payload) == 1
            assert compare_payload[0]["request_id"] == 1
            assert compare_payload[0]["dealer_name"] == "Lexus Dallas"
        finally:
            reset_rate_limit_store()
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_request_summary_and_compare_table_hide_internal_qa_dealer_routes(monkeypatch):
    async def scenario():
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
                session.add_all(
                    [
                        Buyer(
                            id=1,
                            email="buyer@example.com",
                            legal_name="Buyer",
                            home_state="TX",
                            active=True,
                        ),
                        VehicleRequest(
                            id=1,
                            buyer_id=1,
                            purchase_state="TX",
                            search_city="Dallas",
                            make="Lexus",
                            model="LX",
                            trim="LX 600 Luxury",
                            year_range="2026",
                            drivetrain="4WD",
                            msrp_cap=116950,
                            target_otd=124542,
                            finance_mode=FinanceMode.CASH,
                            radius_miles=100,
                            status=RequestStatus.AWAITING_QUOTES,
                        ),
                        Dealer(
                            id=1,
                            rooftop_name="Lexus Dallas",
                            group_name="Park Place",
                            state="TX",
                            city="Plano",
                            franchise_brand="Lexus",
                            primary_domain="parkplacelexusplano.com",
                            contact_email="sales@parkplacelexusplano.com",
                            response_score=0.8,
                            active=True,
                        ),
                        Dealer(
                            id=2,
                            rooftop_name="OTDZEN Synthetic Lexus SMS",
                            group_name="OTDZEN QA",
                            state="TX",
                            city="Dallas",
                            franchise_brand="Lexus",
                            primary_domain="synthetic-lexus-sms.otdzen.invalid",
                            contact_email="sales@synthetic-lexus-sms.otdzen.invalid",
                            response_score=0.5,
                            active=True,
                        ),
                    ]
                )
                await session.flush()
                session.add_all(
                    [
                        Conversation(
                            id=1,
                            buyer_id=1,
                            dealer_id=1,
                            vehicle_request_id=1,
                            channel=ConversationChannel.EMAIL,
                            state=ConversationState.AWAITING_DEALER,
                        ),
                        Conversation(
                            id=2,
                            buyer_id=1,
                            dealer_id=2,
                            vehicle_request_id=1,
                            channel=ConversationChannel.EMAIL,
                            state=ConversationState.AWAITING_DEALER,
                        ),
                    ]
                )
                await session.flush()
                session.add_all(
                    [
                        Quote(
                            id=1,
                            conversation_id=1,
                            dealer_id=1,
                            vehicle_price=112000,
                            dealer_discount=0,
                            manufacturer_incentives=0,
                            dealer_addons_total=0,
                            doc_fee=150,
                            tax=9000,
                            registration=392,
                            other_fees_total=0,
                            out_the_door_total=121542,
                            clean_out_the_door_total=121542,
                            parse_confidence=0.97,
                            status=QuoteStatus.VERIFIED,
                        ),
                        Quote(
                            id=2,
                            conversation_id=2,
                            dealer_id=2,
                            vehicle_price=0,
                            dealer_discount=0,
                            manufacturer_incentives=0,
                            dealer_addons_total=0,
                            doc_fee=0,
                            tax=0,
                            registration=0,
                            other_fees_total=0,
                            out_the_door_total=0,
                            clean_out_the_door_total=0,
                            parse_confidence=0,
                            status=QuoteStatus.VERIFIED,
                        ),
                    ]
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            reset_rate_limit_store()
            client = _client()

            request_response = client.get("/api/vehicle-requests/1", headers=_buyer_headers())
            assert request_response.status_code == 200
            assert request_response.json()["dealers_contacted"] == 1
            assert request_response.json()["best_clean_otd"] == 121542.0

            compare_response = client.get("/api/vehicle-requests/1/compare-table", headers=_buyer_headers())
            assert compare_response.status_code == 200
            compare_payload = compare_response.json()
            assert len(compare_payload) == 1
            assert compare_payload[0]["dealer_name"] == "Lexus Dallas"
        finally:
            reset_rate_limit_store()
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())
