import asyncio

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from packages.core.enums import (
    ClosingAuditStatus,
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
    Artifact,
    AuditEvent,
    Buyer,
    ClosingAudit,
    ClosingDriftItem,
    Conversation,
    Dealer,
    DealerEventTag,
    Message,
    ProductEvent,
    Quote,
    VehicleRequest,
)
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


def _second_buyer_headers() -> dict[str, str]:
    return {
        "x-otdzen-internal-key": "topsecret",
        "x-otdzen-buyer-id": "2",
        "x-otdzen-buyer-email": "second@example.com",
        "x-otdzen-buyer-name": "Second Buyer",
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

                quote = (
                    await session.execute(select(Quote).where(Quote.vehicle_request_id == created_request["id"]))
                ).scalar_one_or_none()
                assert quote is not None
                assert quote.source_type == "public_audit"
                assert quote.status in {QuoteStatus.PARSED, QuoteStatus.NEEDS_CLARIFICATION}
                assert quote.conversation_id is not None

                product_events = (
                    await session.execute(
                        select(ProductEvent)
                        .where(
                            ProductEvent.anonymous_id == audit_payload["audit_session_id"],
                            ProductEvent.event_name.in_(
                                [
                                    "public_quote_audit_conversion_started",
                                    "public_quote_audit_converted_to_request",
                                ]
                            ),
                        )
                        .order_by(ProductEvent.id.asc())
                    )
                ).scalars().all()
                assert [event.event_name for event in product_events] == [
                    "public_quote_audit_conversion_started",
                    "public_quote_audit_converted_to_request",
                ]
                assert product_events[-1].vehicle_request_id == created_request["id"]
                assert product_events[-1].properties_json["quote_imported"] is True
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_public_audit_import_is_idempotent_for_same_buyer(monkeypatch):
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
                session.add(Buyer(id=1, email="buyer@example.com", legal_name="Buyer Example", home_state="TX", active=True))
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setattr("services.api.main.vehicle_catalog_service.is_supported_model", supported_model)
            client = _client()

            audit_response = client.post(
                "/api/public/quote-audit",
                data={
                    "raw_text": (
                        "2026 Lexus LX 600 Luxury sale price $116,950 "
                        "doc fee $225 tax $7,600 registration $225 OTD $125,000"
                    )
                },
            )
            assert audit_response.status_code == 200
            session_id = audit_response.json()["audit_session_id"]

            request_payload = {
                "public_audit_session_id": session_id,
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
            }
            first_response = client.post("/api/vehicle-requests", headers=_buyer_headers(), json=request_payload)
            second_response = client.post("/api/vehicle-requests", headers=_buyer_headers(), json=request_payload)

            assert first_response.status_code == 200
            assert second_response.status_code == 200
            assert second_response.json()["id"] == first_response.json()["id"]

            async with session_factory() as session:
                request_count = (
                    await session.execute(select(VehicleRequest).where(VehicleRequest.buyer_id == 1))
                ).scalars().all()
                assert len(request_count) == 1

                quotes = (
                    await session.execute(select(Quote).where(Quote.vehicle_request_id == first_response.json()["id"]))
                ).scalars().all()
                assert len(quotes) == 1

                duplicate_events = (
                    await session.execute(
                        select(ProductEvent).where(
                            ProductEvent.event_name == "public_quote_audit_converted_to_request",
                            ProductEvent.anonymous_id == session_id,
                        )
                    )
                ).scalars().all()
                assert len(duplicate_events) == 2
                assert duplicate_events[-1].properties_json["duplicate_import"] is True
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_public_audit_import_cannot_reassign_claimed_artifact_to_another_buyer(monkeypatch):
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
                session.add_all(
                    [
                        Buyer(id=1, email="buyer@example.com", legal_name="Buyer Example", home_state="TX", active=True),
                        Buyer(id=2, email="second@example.com", legal_name="Second Buyer", home_state="TX", active=True),
                    ]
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
            session_id = audit_response.json()["audit_session_id"]
            request_payload = {
                "public_audit_session_id": session_id,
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
            }

            first_response = client.post("/api/vehicle-requests", headers=_buyer_headers(), json=request_payload)
            assert first_response.status_code == 200
            second_response = client.post("/api/vehicle-requests", headers=_second_buyer_headers(), json=request_payload)
            assert second_response.status_code == 409

            async with session_factory() as session:
                artifact = (
                    await session.execute(select(Artifact).where(Artifact.uploaded_by_email == "public_audit"))
                ).scalar_one()
                assert artifact.vehicle_request_id == first_response.json()["id"]
                assert artifact.buyer_id == 1
                failed_event = (
                    await session.execute(
                        select(ProductEvent).where(
                            ProductEvent.event_name == "public_quote_audit_conversion_failed",
                            ProductEvent.anonymous_id == session_id,
                        )
                    )
                ).scalar_one()
                assert failed_event.properties_json["failure_reason"] == "already_claimed"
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
            assert payload["id"] != payload["artifact_id"]
            assert payload["document_type"] == "other"
            assert any(item["label"] == "Closing total drift" for item in payload["drift_items"])
            assert any(item["label"] == "Finance terms on cash deal" for item in payload["drift_items"])

            async with session_factory() as session:
                gates = (
                    await session.execute(select(ApprovalGate).where(ApprovalGate.status == GateStatus.PENDING))
                ).scalars().all()
                audits = (await session.execute(select(ClosingAudit))).scalars().all()
                drift_items = (await session.execute(select(ClosingDriftItem))).scalars().all()
                tags = (
                    await session.execute(select(DealerEventTag).where(DealerEventTag.conversation_id == 1))
                ).scalars().all()
                assert len(gates) >= 2
                gate_types = {gate.gate_type for gate in gates}
                assert GateType.CONTRACT in gate_types
                assert GateType.CREDIT_APP in gate_types
                assert len(audits) == 1
                assert audits[0].buyer_id == 1
                assert audits[0].vehicle_request_id == 1
                assert audits[0].upload_artifact_id == payload["artifact_id"]
                assert audits[0].material_drift is True
                assert len(drift_items) >= 2
                assert {item.closing_audit_id for item in drift_items} == {audits[0].id}
                assert {item.approval_gate_id for item in drift_items if item.requires_approval}.issubset(
                    {gate.id for gate in gates}
                )
                persisted_tag_ids = {tag.tag for tag in tags}
                assert "closing_drift_detected" in persisted_tag_ids
                assert "closing_add_on_insertion" in persisted_tag_ids
                assert "cash_buyer_finance_switch" in persisted_tag_ids

            detail_response = client.get(
                f"/api/closing-audits/{payload['id']}",
                headers=_buyer_headers(),
            )
            assert detail_response.status_code == 200
            detail_payload = detail_response.json()
            assert detail_payload["id"] == payload["id"]
            assert detail_payload["source_artifact"]["id"] == payload["artifact_id"]
            assert detail_payload["drift_items"][0]["approval_gate_status"] == "pending"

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


def test_closing_audit_is_buyer_scoped_and_rejects_cross_request_quote(monkeypatch):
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
                session.add_all(
                    [
                        Buyer(
                            id=2,
                            email="second@example.com",
                            legal_name="Second Buyer",
                            home_state="TX",
                            active=True,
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
                            msrp_cap=38000,
                            target_otd=37000,
                            walk_away_otd=39000,
                            finance_mode=FinanceMode.CASH,
                            radius_miles=100,
                            status=RequestStatus.AWAITING_QUOTES,
                        ),
                        Conversation(
                            id=2,
                            buyer_id=2,
                            dealer_id=1,
                            vehicle_request_id=2,
                            channel=ConversationChannel.EMAIL,
                            state=ConversationState.AWAITING_DEALER,
                            subject_line="OTD request: 2026 Toyota Camry",
                            dealer_email="sales@parkplacelexusplano.com",
                            disclosure_version="email-v1",
                            policy_snapshot_id="policy-1",
                        ),
                    ]
                )
                await session.flush()
                session.add(
                    Message(
                        id=2,
                        conversation_id=2,
                        provider="stub",
                        direction=MessageDirection.INBOUND,
                        channel=ConversationChannel.EMAIL,
                        subject="Re: OTD request: 2026 Toyota Camry",
                        body_text="Sale price $35,500. Doc fee $225. Tax $2,250. Registration $180. OTD $38,155.",
                        raw_payload={},
                        delivery_status="received",
                        parse_status="parsed",
                        policy_status="ingested",
                    )
                )
                session.add(
                    Quote(
                        id=2,
                        conversation_id=2,
                        buyer_id=2,
                        vehicle_request_id=2,
                        dealer_id=1,
                        source_message_id=2,
                        vehicle_price=35500,
                        dealer_discount=0,
                        manufacturer_incentives=0,
                        clean_selling_price=35500,
                        conditional_rebates_total=0,
                        dealer_addons_total=0,
                        doc_fee=225,
                        tax=2250,
                        registration=180,
                        other_fees_total=0,
                        out_the_door_total=38155,
                        clean_out_the_door_total=38155,
                        comparable_score=0.88,
                        parse_confidence=0.91,
                        status=QuoteStatus.VERIFIED,
                    )
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            client = _client()

            cross_quote_response = client.post(
                "/api/vehicle-requests/1/closing-audits",
                headers=_buyer_headers(),
                data={"quote_id": "2", "expected_total_due": "125000"},
                files={"file": ("worksheet.txt", b"Customer cash due on delivery $125,000", "text/plain")},
            )
            assert cross_quote_response.status_code == 404

            create_response = client.post(
                "/api/vehicle-requests/1/closing-audits",
                headers=_buyer_headers(),
                data={"quote_id": "1", "document_type": "buyers_order", "expected_total_due": "125000"},
                files={"file": ("buyers-order.txt", b"Customer cash due on delivery $125,000", "text/plain")},
            )
            assert create_response.status_code == 200
            audit_id = create_response.json()["id"]

            denied_detail = client.get(f"/api/closing-audits/{audit_id}", headers=_second_buyer_headers())
            assert denied_detail.status_code == 404

            denied_list = client.get("/api/vehicle-requests/1/closing-audits", headers=_second_buyer_headers())
            assert denied_list.status_code == 404

            denied_acknowledge = client.post(
                f"/api/closing-audits/{audit_id}/acknowledge",
                headers=_second_buyer_headers(),
                json={"note": "not my audit"},
            )
            assert denied_acknowledge.status_code == 404

            denied_clarification = client.post(
                f"/api/closing-audits/{audit_id}/request-clarification",
                headers=_second_buyer_headers(),
                json={"note": "not my audit"},
            )
            assert denied_clarification.status_code == 404
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_closing_audit_sensitive_terms_create_distinct_approval_gates(monkeypatch):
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
                "Final contract total due on delivery $125,000. "
                "Non-refundable deposit $500 required to hold vehicle. "
                "Buyer signature required through DocuSign purchase agreement acceptance. "
                "Title application and registration application with lienholder filing. "
                "Trade payoff $18,500 with odometer disclosure and power of attorney assignment. "
                "SSN required for credit application and hard inquiry authorization. "
                "GAP $600 and vehicle service contract $1,200 included before signature."
            )
            response = client.post(
                "/api/vehicle-requests/1/closing-audits",
                headers=_buyer_headers(),
                data={"conversation_id": "1", "quote_id": "1", "document_type": "retail_installment_contract"},
                files={"file": ("final-contract.txt", closing_text.encode("utf-8"), "text/plain")},
            )

            assert response.status_code == 200
            payload = response.json()
            drift_types = {item["drift_type"] for item in payload["drift_items"]}
            assert "deposit_or_payment_requested" in drift_types
            assert "contract_or_signature_required" in drift_types
            assert "title_registration_commitment" in drift_types
            assert "trade_payoff_changed" in drift_types
            assert "identity_or_credit_sensitive" in drift_types
            assert "warranty_or_product_inserted" in drift_types

            async with session_factory() as session:
                gates = (
                    await session.execute(select(ApprovalGate).where(ApprovalGate.status == GateStatus.PENDING))
                ).scalars().all()
                gate_types = {gate.gate_type for gate in gates}
                assert GateType.DEPOSIT in gate_types
                assert GateType.CONTRACT in gate_types
                assert GateType.TITLE_REGISTRATION in gate_types
                assert GateType.TRADE in gate_types
                assert GateType.CREDIT_APP in gate_types
                drift_items = (await session.execute(select(ClosingDriftItem))).scalars().all()
                assert all(item.approval_gate_id is not None for item in drift_items if item.requires_approval)
                gate_events = (
                    await session.execute(
                        select(AuditEvent).where(AuditEvent.event_type == "closing_audit.approval_gate_created")
                    )
                ).scalars().all()
                assert len(gate_events) >= 5
                assert all("blob_bytes" not in event.payload_json for event in gate_events)

            acknowledge_response = client.post(
                f"/api/closing-audits/{payload['id']}/acknowledge",
                headers=_buyer_headers(),
                json={"note": "I saw the approval-required items."},
            )
            assert acknowledge_response.status_code == 409

            async with session_factory() as session:
                gates = (
                    await session.execute(select(ApprovalGate).where(ApprovalGate.status == GateStatus.PENDING))
                ).scalars().all()
                assert len(gates) >= 5
                assert all(gate.status == GateStatus.PENDING for gate in gates)
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_closing_audit_acknowledges_only_non_blocking_findings(monkeypatch):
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
                "Final worksheet\n"
                "Customer cash due on delivery $124,600\n"
                "sale price $116,950\n"
                "doc fee $225\n"
                "tax $7,600\n"
                "registration $225\n"
            )
            create_response = client.post(
                "/api/vehicle-requests/1/closing-audits",
                headers=_buyer_headers(),
                data={"conversation_id": "1", "expected_total_due": "125000"},
                files={"file": ("final-worksheet.txt", closing_text.encode("utf-8"), "text/plain")},
            )
            assert create_response.status_code == 200
            audit_payload = create_response.json()
            assert audit_payload["acknowledgement_available"] is True
            assert any(not item["requires_approval"] for item in audit_payload["drift_items"])

            acknowledge_response = client.post(
                f"/api/closing-audits/{audit_payload['id']}/acknowledge",
                headers=_buyer_headers(),
                json={"note": "Reviewed informational total movement."},
            )

            assert acknowledge_response.status_code == 200
            acknowledged_payload = acknowledge_response.json()
            assert acknowledged_payload["acknowledged_by_buyer_id"] == 1
            assert acknowledged_payload["acknowledged_drift_item_count"] == acknowledged_payload["acknowledgeable_drift_item_count"]
            assert acknowledged_payload["acknowledgement_available"] is False
            assert acknowledged_payload["approval_gate_id"] is None
            assert all(
                item["acknowledged_at"] is not None
                for item in acknowledged_payload["drift_items"]
                if not item["requires_approval"]
            )

            async with session_factory() as session:
                gates = (await session.execute(select(ApprovalGate))).scalars().all()
                events = (
                    await session.execute(select(AuditEvent).where(AuditEvent.event_type == "closing_audit.acknowledged"))
                ).scalars().all()
                assert gates == []
                assert len(events) == 1
                assert "blob_bytes" not in events[0].payload_json
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_closing_audit_request_clarification_prepares_policy_checked_stub_draft(monkeypatch):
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
                "Final worksheet\n"
                "Customer cash due on delivery $126,250\n"
                "sale price $116,950\n"
                "doc fee $225\n"
                "tax $7,600\n"
                "registration $225\n"
            )
            create_response = client.post(
                "/api/vehicle-requests/1/closing-audits",
                headers=_buyer_headers(),
                data={"conversation_id": "1", "quote_id": "1", "document_type": "buyers_order"},
                files={"file": ("buyers-order.txt", closing_text.encode("utf-8"), "text/plain")},
            )
            assert create_response.status_code == 200
            audit_id = create_response.json()["id"]

            clarification_response = client.post(
                f"/api/closing-audits/{audit_id}/request-clarification",
                headers=_buyer_headers(),
                json={"note": "Please ask for corrected numbers."},
            )

            assert clarification_response.status_code == 200
            payload = clarification_response.json()
            assert payload["status"] in {"draft", "blocked"}
            assert payload["closing_audit"]["clarification_message_id"] is not None
            assert payload["closing_audit"]["clarification_policy_status"] in {"allowed", "inject", "blocked", "approval_required"}
            assert payload["policy_decision"] is not None

            repeated_response = client.post(
                f"/api/closing-audits/{audit_id}/request-clarification",
                headers=_buyer_headers(),
                json={"note": "Do not create another draft."},
            )
            assert repeated_response.status_code == 200
            repeated_payload = repeated_response.json()
            assert repeated_payload["message"]["id"] == payload["closing_audit"]["clarification_message_id"]

            async with session_factory() as session:
                audit = (await session.execute(select(ClosingAudit))).scalar_one()
                message = await session.get(Message, audit.clarification_message_id)
                assert message is not None
                assert message.provider == "stub"
                assert message.sent_at is None
                assert message.delivery_status in {"draft", "blocked"}
                assert message.policy_decision_json
                assert message.raw_payload["delivery_adapter"] == "stub"
                messages = (await session.execute(select(Message).order_by(Message.id.asc()))).scalars().all()
                assert len(messages) == 2
                events = (
                    await session.execute(
                        select(AuditEvent).where(
                            AuditEvent.event_type.in_(
                                [
                                    "closing_audit.clarification_requested",
                                    "closing_audit.policy_checked",
                                    "outbound_message_policy_checked",
                                ]
                            )
                        )
                    )
                ).scalars().all()
                event_types = {event.event_type for event in events}
                assert "closing_audit.clarification_requested" in event_types
                assert "closing_audit.policy_checked" in event_types
                assert "outbound_message_policy_checked" in event_types
                assert all("blob_bytes" not in event.payload_json for event in events)
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_closing_audit_request_clarification_without_conversation_is_policy_checked_preview(monkeypatch):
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
                session.add(
                    VehicleRequest(
                        id=3,
                        buyer_id=1,
                        purchase_state="TX",
                        search_city="Dallas",
                        make="Lexus",
                        model="TX",
                        trim="Premium",
                        year_range="2026",
                        drivetrain="AWD",
                        msrp_cap=60000,
                        target_otd=65000,
                        walk_away_otd=67000,
                        finance_mode=FinanceMode.CASH,
                        radius_miles=100,
                        status=RequestStatus.AWAITING_QUOTES,
                    )
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            client = _client()

            create_response = client.post(
                "/api/vehicle-requests/3/closing-audits",
                headers=_buyer_headers(),
                data={"expected_total_due": "65000", "document_type": "purchase_worksheet"},
                files={
                    "file": (
                        "worksheet.txt",
                        b"Customer cash due on delivery $66,250. Final worksheet only.",
                        "text/plain",
                    )
                },
            )
            assert create_response.status_code == 200
            audit_id = create_response.json()["id"]

            clarification_response = client.post(
                f"/api/closing-audits/{audit_id}/request-clarification",
                headers=_buyer_headers(),
                json={},
            )

            assert clarification_response.status_code == 200
            payload = clarification_response.json()
            assert payload["status"] in {"preview", "preview_blocked"}
            assert payload["draft_preview"]["subject"] == "Clarification needed on final paperwork"
            assert payload["policy_decision"] is not None
            assert payload["closing_audit"]["clarification_message_id"] is None

            async with session_factory() as session:
                messages = (await session.execute(select(Message))).scalars().all()
                assert len(messages) == 1
                events = (
                    await session.execute(
                        select(AuditEvent).where(
                            AuditEvent.event_type.in_(
                                [
                                    "closing_audit.clarification_requested",
                                    "closing_audit.policy_checked",
                                ]
                            )
                        )
                    )
                ).scalars().all()
                event_types = {event.event_type for event in events}
                assert "closing_audit.clarification_requested" in event_types
                assert "closing_audit.policy_checked" in event_types
                assert all("blob_bytes" not in event.payload_json for event in events)
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_closing_audit_failed_parse_is_persisted(monkeypatch):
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

            response = client.post(
                "/api/vehicle-requests/1/closing-audits",
                headers=_buyer_headers(),
                data={"document_type": "buyers_order"},
                files={"file": ("unreadable.bin", b"\x00\x01\x02\x03", "application/octet-stream")},
            )
            assert response.status_code == 400

            async with session_factory() as session:
                audit = (await session.execute(select(ClosingAudit))).scalar_one()
                assert audit.status == ClosingAuditStatus.FAILED
                assert audit.needs_buyer_review is True
                assert audit.upload_artifact_id is not None
                events = (
                    await session.execute(select(AuditEvent).where(AuditEvent.event_type == "closing_audit.parse_failed"))
                ).scalars().all()
                assert len(events) == 1
                assert "blob_bytes" not in events[0].payload_json
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())
