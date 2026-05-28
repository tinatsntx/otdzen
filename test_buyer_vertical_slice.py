import asyncio

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from packages.core.enums import (
    FinanceMode,
    GateStatus,
    GateType,
    MessageDirection,
    RequestStatus,
)
from packages.db.database import Base, get_db
from packages.db.models import ApprovalGate, AuditEvent, Buyer, FeeLine, Message, VehicleRequest
from packages.schemas.core import PolicyEvalRequest
from services.api.main import app
from services.policy.middleware import policy_service


def _client() -> TestClient:
    return TestClient(app, base_url="https://api.otdzen.app")


def _buyer_headers(buyer_id: int, email: str) -> dict[str, str]:
    return {
        "x-otdzen-internal-key": "topsecret",
        "x-otdzen-buyer-id": str(buyer_id),
        "x-otdzen-buyer-email": email,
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


def test_vehicle_request_requires_authenticated_buyer_and_ignores_body_buyer_id(monkeypatch):
    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        async def supported_model(**_kwargs):
            return True

        try:
            async with session_factory() as session:
                session.add_all(
                    [
                        Buyer(id=1, email="buyer1@example.com", legal_name="Buyer One", home_state="TX", active=True),
                        Buyer(id=2, email="buyer2@example.com", legal_name="Buyer Two", home_state="TX", active=True),
                    ]
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setenv("OTDZEN_DISABLE_DEALER_DISCOVERY", "true")
            monkeypatch.setattr("services.api.main.vehicle_catalog_service.is_supported_model", supported_model)
            client = _client()
            body = {
                "buyer_id": 2,
                "purchase_state": "TX",
                "search_city": "Austin",
                "year_range": "2026",
                "make": "Toyota",
                "model": "RAV4",
                "trim": "XLE",
                "drivetrain": "AWD",
                "msrp_cap": 43000,
                "target_otd": 41000,
                "finance_mode": "undecided",
                "radius_miles": 125,
                "notes": "Do not trust body buyer_id.",
            }

            unauthenticated = client.post(
                "/api/vehicle-requests",
                headers={"x-otdzen-internal-key": "topsecret"},
                json=body,
            )
            assert unauthenticated.status_code == 401

            created = client.post(
                "/api/vehicle-requests",
                headers=_buyer_headers(1, "buyer1@example.com"),
                json=body,
            )
            assert created.status_code == 200
            payload = created.json()
            assert payload["buyer_id"] == 1
            assert payload["finance_mode"] == "undecided"

            listed = client.get("/api/vehicle-requests", headers=_buyer_headers(1, "buyer1@example.com"))
            assert listed.status_code == 200
            assert [item["id"] for item in listed.json()] == [payload["id"]]

            async with session_factory() as session:
                stored_request = await session.get(VehicleRequest, payload["id"])
                assert stored_request is not None
                assert stored_request.buyer_id == 1
                event = (
                    await session.execute(
                        select(AuditEvent).where(AuditEvent.event_type == "vehicle_request_created")
                    )
                ).scalar_one()
                assert event.buyer_id == 1
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_upload_parse_quote_detail_leaderboard_and_verify_are_buyer_scoped(monkeypatch):
    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            async with session_factory() as session:
                buyer = Buyer(id=1, email="buyer@example.com", legal_name="Buyer", home_state="TX", active=True)
                other_buyer = Buyer(id=2, email="other@example.com", legal_name="Other", home_state="TX", active=True)
                request = VehicleRequest(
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
                    finance_mode=FinanceMode.CASH,
                    radius_miles=100,
                    status=RequestStatus.AWAITING_QUOTES,
                )
                session.add_all([buyer, other_buyer, request])
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            client = _client()
            quote_text = (
                "MSRP $43,000. Selling price $40,500. Dealer discount $2,500. "
                "Doc fee $225. Sales tax $2,450. Title and registration $125. "
                "Protection package $1,200. OTD $44,500."
            )
            upload = client.post(
                "/api/uploads",
                headers=_buyer_headers(1, "buyer@example.com"),
                files={"file": ("quote.txt", quote_text, "text/plain")},
                data={"vehicle_request_id": "1", "parse_quote": "true"},
            )
            assert upload.status_code == 200
            upload_payload = upload.json()
            quote_id = upload_payload["quote"]["id"]
            artifact_id = upload_payload["artifact"]["id"]
            assert upload_payload["artifact"]["status"] == "parsed"

            detail = client.get(f"/api/quotes/{quote_id}", headers=_buyer_headers(1, "buyer@example.com"))
            assert detail.status_code == 200
            normalized = detail.json()
            assert normalized["upload_artifact_id"] == artifact_id
            assert normalized["total_otd"] == 44500
            assert any(line["is_suspicious"] for line in normalized["fee_lines"])

            denied = client.post(f"/api/quotes/{quote_id}/verify", headers=_buyer_headers(2, "other@example.com"))
            assert denied.status_code == 404

            verified = client.post(f"/api/quotes/{quote_id}/verify", headers=_buyer_headers(1, "buyer@example.com"))
            assert verified.status_code == 200
            assert verified.json()["status"] == "verified"

            leaderboard = client.get("/api/vehicle-requests/1/leaderboard", headers=_buyer_headers(1, "buyer@example.com"))
            assert leaderboard.status_code == 200
            assert leaderboard.json()[0]["quote_id"] == quote_id
            assert leaderboard.json()[0]["best_current_offer"] is True
            assert leaderboard.json()[0]["suspicious_fee_count"] >= 1

            async with session_factory() as session:
                fee_count = len((await session.execute(select(FeeLine).where(FeeLine.quote_id == quote_id))).scalars().all())
                audit_types = {
                    row.event_type
                    for row in (await session.execute(select(AuditEvent))).scalars().all()
                }
                assert fee_count >= 4
                assert {"upload_created", "quote_parse_requested", "quote_parsed", "quote_verified"} <= audit_types
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_conversation_send_next_policy_gate_and_approval_scope(monkeypatch):
    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            async with session_factory() as session:
                session.add_all(
                    [
                        Buyer(id=1, email="buyer@example.com", legal_name="Buyer", home_state="TX", active=True),
                        Buyer(id=2, email="other@example.com", legal_name="Other", home_state="TX", active=True),
                        VehicleRequest(
                            id=1,
                            buyer_id=1,
                            purchase_state="TX",
                            search_city="Austin",
                            make="Honda",
                            model="CR-V",
                            trim="Sport Touring",
                            year_range="2026",
                            drivetrain="AWD",
                            msrp_cap=43000,
                            target_otd=41000,
                            finance_mode=FinanceMode.FINANCE,
                            radius_miles=100,
                            status=RequestStatus.AWAITING_QUOTES,
                        ),
                    ]
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            client = _client()
            bootstrap = client.post(
                "/api/conversations/bootstrap",
                headers=_buyer_headers(1, "buyer@example.com"),
                json={
                    "vehicle_request_id": 1,
                    "dealer_name": "Austin Honda",
                    "state": "TX",
                    "city": "Austin",
                    "franchise": "Honda",
                    "domain": "austinhonda.example",
                    "email": "internet@austinhonda.example",
                    "subject": "OTD request",
                    "body": "Please submit the buyer credit application and reserve the vehicle with a deposit.",
                },
            )
            assert bootstrap.status_code == 200
            conversation_id = bootstrap.json()["id"]

            send_next = client.post(
                f"/api/conversations/{conversation_id}/send-next",
                headers=_buyer_headers(1, "buyer@example.com"),
            )
            assert send_next.status_code == 200
            assert send_next.json()["status"] == "blocked"
            assert send_next.json()["approval_gate"]["gate_type"] in {"credit_app", "deposit"}

            approvals = client.get("/api/vehicle-requests/1/approvals", headers=_buyer_headers(1, "buyer@example.com"))
            assert approvals.status_code == 200
            gate_id = approvals.json()[0]["id"]

            denied = client.post(f"/api/approvals/{gate_id}/approve", headers=_buyer_headers(2, "other@example.com"))
            assert denied.status_code == 404

            approved = client.post(
                f"/api/approvals/{gate_id}/approve",
                headers=_buyer_headers(1, "buyer@example.com"),
                json={"reason": "Approve for later manual action only."},
            )
            assert approved.status_code == 200
            assert approved.json()["new_status"] == "approved"

            async with session_factory() as session:
                gate = await session.get(ApprovalGate, gate_id)
                message = (
                    await session.execute(
                        select(Message).where(Message.conversation_id == conversation_id, Message.direction == MessageDirection.OUTBOUND)
                    )
                ).scalar_one()
                assert gate is not None
                assert gate.status == GateStatus.APPROVED
                assert gate.vehicle_request_id == 1
                assert message.requires_buyer_approval is True
                assert message.delivery_status == "blocked"
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_policy_blocks_launch_scope_actions():
    async def scenario():
        voice = await policy_service.evaluate_outbound_message(subject="Call", body="Hello", channel="voice")
        human = await policy_service.evaluate_outbound_message(
            subject="Quote",
            body="I am a human negotiator and this is the best deal guaranteed savings of $500.",
            channel="email",
        )
        action = await policy_service.evaluate_action(
            request=PolicyEvalRequest(
                actor="system",
                action_type="title_registration",
                target_id="request-1",
                payload={},
            )
        )

        assert voice.allowed is False
        assert "no_autonomous_voice" in voice.reasons
        assert human.allowed is False
        assert "no_human_impersonation" in human.reasons
        assert action.allowed is False
        assert action.gate_required == GateType.TITLE_REGISTRATION.value

    asyncio.run(scenario())
