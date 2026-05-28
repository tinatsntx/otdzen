import asyncio
from datetime import datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from packages.core.enums import ConversationChannel, ConversationState, FeeLineType, FinanceMode, GateStatus, GateType, MessageDirection, QuoteStatus, RequestStatus
from packages.db.database import Base, get_db
from packages.db.models import ApprovalGate, Artifact, Buyer, Conversation, Dealer, FeeLine, Message, Quote, VehicleRequest
from services.api.main import app
from services.api.security import reset_rate_limit_store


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


def test_buyer_scoped_authorization_blocks_cross_buyer_vertical_slice_access(monkeypatch):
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
                        Dealer(
                            id=1,
                            rooftop_name="Buyer One Toyota",
                            group_name="Toyota",
                            state="TX",
                            city="Austin",
                            franchise_brand="Toyota",
                            primary_domain="one.example",
                            contact_email="one@example.com",
                            active=True,
                        ),
                        Dealer(
                            id=2,
                            rooftop_name="Buyer Two Toyota",
                            group_name="Toyota",
                            state="TX",
                            city="Dallas",
                            franchise_brand="Toyota",
                            primary_domain="two.example",
                            contact_email="two@example.com",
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
                            msrp_cap=38000,
                            target_otd=36000,
                            finance_mode=FinanceMode.CASH,
                            radius_miles=100,
                            status=RequestStatus.AWAITING_QUOTES,
                        ),
                        Conversation(
                            id=1,
                            buyer_id=1,
                            dealer_id=1,
                            vehicle_request_id=1,
                            channel=ConversationChannel.EMAIL,
                            state=ConversationState.DRAFTING,
                            dealer_email="one@example.com",
                            disclosure_version="email-v1",
                        ),
                        Conversation(
                            id=2,
                            buyer_id=2,
                            dealer_id=2,
                            vehicle_request_id=2,
                            channel=ConversationChannel.EMAIL,
                            state=ConversationState.DRAFTING,
                            dealer_email="two@example.com",
                            disclosure_version="email-v1",
                        ),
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
                            policy_decision_json={"allowed": True, "delivery": "stub"},
                            requires_buyer_approval=False,
                        ),
                        Message(
                            id=2,
                            conversation_id=2,
                            buyer_id=2,
                            provider="stub",
                            direction=MessageDirection.OUTBOUND,
                            channel=ConversationChannel.EMAIL,
                            subject="Deposit request",
                            body_text="Please authorize a deposit.",
                            raw_payload={},
                            delivery_status="blocked",
                            parse_status="not_applicable",
                            policy_status="approval_required",
                            policy_decision_json={"allowed": False, "gate_type": "deposit"},
                            requires_buyer_approval=True,
                            approval_gate_id=2,
                        ),
                        Artifact(
                            id="artifact-buyer-2",
                            buyer_id=2,
                            vehicle_request_id=2,
                            conversation_id=2,
                            filename="buyer-two-quote.txt",
                            content_type="text/plain",
                            size_bytes=24,
                            sha256="sha256-buyer-two",
                            extracted_text="Sale price $35,000 OTD $37,000",
                            uploaded_by_email="buyer2@example.com",
                            storage_key="artifact-buyer-2",
                            artifact_type="quote_text",
                            status="uploaded",
                            blob_bytes=b"Sale price $35,000 OTD $37,000",
                        ),
                        Quote(
                            id=1,
                            conversation_id=1,
                            buyer_id=1,
                            vehicle_request_id=1,
                            dealer_id=1,
                            vehicle_price=40000,
                            dealer_discount=0,
                            manufacturer_incentives=0,
                            dealer_addons_total=0,
                            doc_fee=225,
                            tax=2500,
                            registration=180,
                            other_fees_total=0,
                            out_the_door_total=42905,
                            clean_out_the_door_total=42905,
                            comparable_score=0.9,
                            parse_confidence=0.9,
                            status=QuoteStatus.VERIFIED,
                        ),
                        Quote(
                            id=2,
                            conversation_id=2,
                            buyer_id=2,
                            vehicle_request_id=2,
                            dealer_id=2,
                            source_artifact_id="artifact-buyer-2",
                            vehicle_price=35000,
                            dealer_discount=0,
                            manufacturer_incentives=0,
                            dealer_addons_total=0,
                            doc_fee=225,
                            tax=2200,
                            registration=180,
                            other_fees_total=0,
                            out_the_door_total=37000,
                            clean_out_the_door_total=37000,
                            comparable_score=0.9,
                            parse_confidence=0.9,
                            status=QuoteStatus.VERIFIED,
                        ),
                        ApprovalGate(
                            id=1,
                            buyer_id=1,
                            vehicle_request_id=1,
                            conversation_id=1,
                            gate_type=GateType.OUTBOUND_MESSAGE,
                            summary="Buyer one gate",
                            status=GateStatus.PENDING,
                        ),
                        ApprovalGate(
                            id=2,
                            buyer_id=2,
                            vehicle_request_id=2,
                            conversation_id=2,
                            gate_type=GateType.DEPOSIT,
                            summary="Buyer two deposit gate",
                            status=GateStatus.PENDING,
                        ),
                    ]
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            reset_rate_limit_store()
            client = _client()
            buyer_one = _buyer_headers(1, "buyer1@example.com")

            owned_conversation = client.get("/api/conversations/1", headers=buyer_one)
            assert owned_conversation.status_code == 200
            owned_payload = owned_conversation.json()
            assert owned_payload["dealer"]["rooftop_name"] == "Buyer One Toyota"
            assert owned_payload["messages"][0]["delivery_status"] == "draft"
            assert owned_payload["messages"][0]["policy_decision_json"]["allowed"] is True
            assert owned_payload["messages"][0]["requires_buyer_approval"] is False

            assert client.get("/api/vehicle-requests/2", headers=buyer_one).status_code == 404
            assert client.get("/api/vehicle-requests/2/leaderboard", headers=buyer_one).status_code == 404
            assert client.get("/api/vehicle-requests/2/approvals", headers=buyer_one).status_code == 404
            assert client.get("/api/conversations/2", headers=buyer_one).status_code == 404
            assert client.get("/api/quotes/2", headers=buyer_one).status_code == 404
            assert client.post("/api/quotes/2/verify", headers=buyer_one).status_code == 404
            assert client.post("/api/approvals/2/approve", headers=buyer_one).status_code == 404

            upload = client.post(
                "/api/uploads",
                headers=buyer_one,
                files={"file": ("quote.txt", b"Sale price $35,000 OTD $37,000", "text/plain")},
                data={"vehicle_request_id": "2", "parse_quote": "false"},
            )
            assert upload.status_code == 404

            parse = client.post(
                "/api/quotes/parse",
                headers=buyer_one,
                json={"upload_artifact_id": "artifact-buyer-2"},
            )
            assert parse.status_code == 404
        finally:
            reset_rate_limit_store()
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_leaderboard_ranking_and_fee_totals_are_stable(monkeypatch):
    async def scenario():
        engine, session_factory = await _engine_session()
        base_time = datetime(2026, 5, 1, 12, 0, 0)

        async def override_db():
            async with session_factory() as session:
                yield session

        def quote(
            quote_id: int,
            conversation_id: int,
            dealer_id: int,
            *,
            clean_otd: float,
            confidence: float,
            status: QuoteStatus,
            created_offset: int,
            dealer_addons: float = 0,
            doc_fee: float = 225,
            tax: float = 2500,
            registration: float = 180,
            other_fees: float = 0,
        ) -> Quote:
            return Quote(
                id=quote_id,
                conversation_id=conversation_id,
                buyer_id=1,
                vehicle_request_id=1,
                dealer_id=dealer_id,
                vehicle_price=40000,
                dealer_discount=0,
                manufacturer_incentives=0,
                dealer_addons_total=dealer_addons,
                doc_fee=doc_fee,
                tax=tax,
                registration=registration,
                other_fees_total=other_fees,
                out_the_door_total=clean_otd,
                clean_out_the_door_total=clean_otd,
                comparable_score=confidence,
                parse_confidence=confidence,
                status=status,
                created_at=base_time + timedelta(minutes=created_offset),
            )

        try:
            async with session_factory() as session:
                session.add(Buyer(id=1, email="buyer@example.com", legal_name="Buyer", home_state="TX", active=True))
                session.add(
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
                        finance_mode=FinanceMode.CASH,
                        radius_miles=100,
                        status=RequestStatus.AWAITING_QUOTES,
                    )
                )
                for idx in range(1, 7):
                    session.add(
                        Dealer(
                            id=idx,
                            rooftop_name=f"Dealer {idx}",
                            group_name="Group",
                            state="TX",
                            city="Austin",
                            franchise_brand="Toyota",
                            primary_domain=f"dealer{idx}.example",
                            contact_email=f"dealer{idx}@example.com",
                            active=True,
                        )
                    )
                    session.add(
                        Conversation(
                            id=idx,
                            buyer_id=1,
                            dealer_id=idx,
                            vehicle_request_id=1,
                            channel=ConversationChannel.EMAIL,
                            state=ConversationState.ACTIVE,
                            dealer_email=f"dealer{idx}@example.com",
                            disclosure_version="email-v1",
                        )
                    )

                session.add_all(
                    [
                        quote(1, 1, 1, clean_otd=40000, confidence=0.7, status=QuoteStatus.VERIFIED, created_offset=1),
                        quote(2, 2, 2, clean_otd=41000, confidence=0.9, status=QuoteStatus.VERIFIED, created_offset=2, dealer_addons=500),
                        quote(3, 3, 3, clean_otd=41000, confidence=0.95, status=QuoteStatus.VERIFIED, created_offset=3, dealer_addons=900),
                        quote(4, 4, 4, clean_otd=41000, confidence=0.95, status=QuoteStatus.VERIFIED, created_offset=4),
                        quote(5, 5, 5, clean_otd=41000, confidence=0.95, status=QuoteStatus.VERIFIED, created_offset=5),
                        quote(6, 6, 6, clean_otd=39000, confidence=0.99, status=QuoteStatus.PARSED, created_offset=6),
                    ]
                )
                session.add_all(
                    [
                        FeeLine(quote_id=2, line_type=FeeLineType.ADDON, label="Protection package", amount=500, is_suspicious=True),
                        FeeLine(quote_id=3, line_type=FeeLineType.ADDON, label="Protection package", amount=300, is_suspicious=True),
                        FeeLine(quote_id=3, line_type=FeeLineType.ADDON, label="Nitrogen", amount=300, is_suspicious=True),
                        FeeLine(quote_id=3, line_type=FeeLineType.ADDON, label="Tint", amount=300, is_suspicious=True),
                    ]
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            reset_rate_limit_store()
            response = _client().get("/api/vehicle-requests/1/leaderboard", headers=_buyer_headers(1, "buyer@example.com"))

            assert response.status_code == 200
            rows = response.json()
            assert [row["quote_id"] for row in rows] == [1, 5, 4, 3, 2, 6]
            assert rows[0]["best_current_offer"] is True
            assert rows[0]["rank"] == 1
            assert rows[1]["rank"] == 2
            assert rows[4]["dealer_controlled_fees"] == 725
            assert rows[4]["tax_title_registration"] == 2680
            assert rows[3]["suspicious_fee_count"] == 3
            assert rows[-1]["status"] == "parsed"
        finally:
            reset_rate_limit_store()
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())
