import asyncio

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from packages.core.enums import ConversationChannel, ConversationState, FinanceMode, GateStatus, MessageDirection, QuoteStatus, RequestStatus
from packages.db.database import Base, get_db
from packages.db.models import ApprovalGate, Artifact, AuditEvent, Buyer, Conversation, Dealer, DealerEventTag, Message, Quote, VehicleRequest
from services.api.main import app


def _client() -> TestClient:
    return TestClient(app, base_url="https://api.otdzen.app")


def _buyer_headers() -> dict[str, str]:
    return {
        "x-otdzen-internal-key": "topsecret",
        "x-otdzen-buyer-id": "1",
        "x-otdzen-buyer-email": "buyer@example.com",
        "x-otdzen-buyer-name": "Buyer Example",
    }


async def _seed_request(session) -> None:
    session.add_all(
        [
            Buyer(
                id=1,
                email="buyer@example.com",
                legal_name="Buyer Example",
                home_state="TX",
                active=True,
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
                response_score=0.9,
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
                target_otd=124545,
                walk_away_otd=126045,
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
        subject_line="OTD request: 2026 Lexus LX 600 Luxury",
        dealer_email="sales@parkplacelexusplano.com",
        disclosure_version="email-v1",
        policy_snapshot_id="policy-1",
    )
    session.add(conversation)
    await session.flush()

    session.add(
        Message(
            id=1,
            conversation_id=1,
            provider="sendgrid",
            direction=MessageDirection.OUTBOUND,
            channel=ConversationChannel.EMAIL,
            subject="OTD request: 2026 Lexus LX 600 Luxury",
            body_text="Initial request",
            raw_payload={},
            delivery_status="delivered",
            parse_status="not_applicable",
            policy_status="allowed",
        )
    )
    session.add(
        Quote(
            id=1,
            conversation_id=1,
            dealer_id=1,
            source_message_id=1,
            vehicle_price=116950,
            dealer_discount=0,
            manufacturer_incentives=0,
            clean_selling_price=116950,
            conditional_rebates_total=0,
            dealer_addons_total=0,
            doc_fee=225,
            tax=7600,
            registration=225,
            other_fees_total=0,
            out_the_door_total=125000,
            clean_out_the_door_total=125000,
            comparable_score=0.9,
            parse_confidence=0.9,
            status=QuoteStatus.VERIFIED,
        )
    )
    await session.commit()


def test_public_quote_audit_flags_suspicious_addons_and_persists_session(monkeypatch):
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

            app.dependency_overrides[get_db] = override_db
            client = _client()
            response = client.post(
                "/api/public/quote-audit",
                data={
                    "raw_text": (
                        "2026 Lexus LX 600 Luxury\n"
                        "Dealer: Sewell Lexus of Dallas\n"
                        "sale price $116,950\n"
                        "paint protection package $1,995\n"
                        "doc fee $225\n"
                        "tax $7,600\n"
                        "registration $225\n"
                        "OTD $127,000"
                    )
                },
            )

            assert response.status_code == 200
            payload = response.json()
            assert payload["quoted_otd"] == 127000
            assert payload["clean_otd"] == 125005
            assert payload["delta_from_clean"] == 1995
            assert payload["dealer_name"] == "Sewell Lexus of Dallas"
            assert payload["audit_session_id"]
            assert payload["import_path"].endswith(payload["audit_session_id"])
            assert any(flag["code"] == "dealer_add_on" for flag in payload["suspicious_flags"])

            get_response = client.get(f"/api/public/quote-audit/{payload['audit_session_id']}")
            assert get_response.status_code == 200
            fetched = get_response.json()
            assert fetched["clean_otd"] == 125005
            assert fetched["recommended_reply"]["body"]

            async with session_factory() as session:
                events = (
                    await session.execute(
                        select(AuditEvent).where(AuditEvent.entity_id == payload["audit_session_id"]).order_by(AuditEvent.id.asc())
                    )
                ).scalars().all()
                event_types = {event.event_type for event in events}
                assert "public_audit.started" in event_types
                assert "public_audit.parse_succeeded" in event_types
                assert "public_audit.reply_generated" in event_types

                dealer_signals = (
                    await session.execute(select(AuditEvent).where(AuditEvent.entity_type == "dealer_signal"))
                ).scalars().all()
                dealer_signal_types = {event.event_type for event in dealer_signals}
                assert "dealer_signal.doc_fee_observed" in dealer_signal_types
                assert "dealer_signal.add_on_observed" in dealer_signal_types
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_public_quote_audit_low_confidence_requests_targeted_clarification(monkeypatch):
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

            app.dependency_overrides[get_db] = override_db
            client = _client()
            response = client.post(
                "/api/public/quote-audit",
                data={
                    "raw_text": (
                        "2026 Lexus LX 600 Luxury sale price $116,950 "
                        "paint protection package $1,995 doc fee $225"
                    )
                },
            )

            assert response.status_code == 200
            payload = response.json()
            assert payload["confidence"]["tier"] == "low"
            assert payload["clean_otd"] is None
            assert payload["clarification"] is not None
            assert "optional or mandatory" in payload["clarification"]["question"].lower()
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_public_audit_import_attaches_artifact_and_note_to_request(monkeypatch):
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

        async def supported_model(**_kwargs):
            return True

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                session.add(
                    Buyer(
                        id=1,
                        email="buyer@example.com",
                        legal_name="Buyer Example",
                        home_state="TX",
                        active=True,
                    )
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setattr("services.api.main.vehicle_catalog_service.is_supported_model", supported_model)
            client = _client()

            audit_response = client.post(
                "/api/public/quote-audit",
                files={"file": ("quote.txt", b"2026 Lexus LX 600 Luxury sale price $116,950 OTD $127,000", "text/plain")},
            )
            assert audit_response.status_code == 200
            audit_payload = audit_response.json()

            request_response = client.post(
                "/api/vehicle-requests",
                headers=_buyer_headers(),
                json={
                    "public_audit_session_id": audit_payload["audit_session_id"],
                    "purchase_state": "TX",
                    "search_city": "Dallas",
                    "year_range": "2026",
                    "make": "Lexus",
                    "model": "LX",
                    "trim": "LX 600 Luxury",
                    "drivetrain": "4WD",
                    "color_preferences": [],
                    "option_constraints": [],
                    "msrp_cap": 116950,
                    "target_otd": 124545,
                    "finance_mode": "cash",
                    "radius_miles": 100,
                    "notes": None,
                },
            )

            assert request_response.status_code == 200
            created_request = request_response.json()

            async with session_factory() as session:
                imported_artifact = (
                    await session.execute(
                        select(Artifact).where(
                            Artifact.uploaded_by_email == "public_audit",
                            Artifact.vehicle_request_id == created_request["id"],
                        )
                    )
                ).scalar_one_or_none()
                assert imported_artifact is not None

                request_record = await session.get(VehicleRequest, created_request["id"])
                assert request_record is not None
                assert "Imported public quote audit session" in (request_record.notes or "")

                import_events = (
                    await session.execute(
                        select(AuditEvent).where(AuditEvent.event_type == "public_audit.imported_to_workspace")
                    )
                ).scalars().all()
                assert len(import_events) == 1
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_closing_audit_creates_contract_gate_and_dealer_truth_tags(monkeypatch):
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
                await _seed_request(session)

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            client = _client()

            closing_text = (
                "Customer cash due on delivery $129,900\n"
                "Monthly payment $1,899\n"
                "APR 8.99%\n"
                "Term 72 months\n"
                "Paint protection package $2,495\n"
            )
            response = client.post(
                "/api/vehicle-requests/1/closing-audits",
                headers=_buyer_headers(),
                data={"conversation_id": "1", "expected_total_due": "125000"},
                files={"file": ("worksheet.txt", closing_text.encode("utf-8"), "text/plain")},
            )

            assert response.status_code == 200
            payload = response.json()
            assert payload["material_drift"] is True
            assert payload["approval_gate_id"] is not None
            assert any(item["label"] == "Closing total drift" for item in payload["drift_items"])
            assert any(item["label"] == "Finance terms on cash deal" for item in payload["drift_items"])

            async with session_factory() as session:
                gates = (
                    await session.execute(select(ApprovalGate).where(ApprovalGate.status == GateStatus.PENDING))
                ).scalars().all()
                tags = (
                    await session.execute(select(DealerEventTag).where(DealerEventTag.conversation_id == 1))
                ).scalars().all()
                assert len(gates) == 1
                persisted_tag_ids = {tag.tag for tag in tags}
                assert "closing_drift_detected" in persisted_tag_ids
                assert "closing_add_on_insertion" in persisted_tag_ids
                assert "cash_buyer_finance_switch" in persisted_tag_ids

            listing_response = client.get(
                "/api/vehicle-requests/1/closing-audits",
                headers=_buyer_headers(),
            )
            assert listing_response.status_code == 200
            listed = listing_response.json()
            assert len(listed) == 1
            assert listed[0]["material_drift"] is True
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())
