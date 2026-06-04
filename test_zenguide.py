import asyncio

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from packages.core.enums import ConversationChannel, ConversationState, FeeLineType, FinanceMode, MessageDirection, QuoteStatus, RequestStatus
from packages.db.database import Base, get_db
from packages.db.models import (
    ApprovalGate,
    Artifact,
    AuditEvent,
    Buyer,
    Conversation,
    Dealer,
    FeeLine,
    Message,
    Quote,
    VehicleRequest,
    ZenGuideActionDraft,
    ZenGuideContextSnapshot,
    ZenGuideInsightCard,
    ZenGuideRecommendation,
)
from seed_db import seed_zenguide_demo_data
from services.api.main import app
from services.api.security import reset_rate_limit_store
from services.zenguide.provider import (
    FakeZenGuideProvider,
    OpenAIZenGuideProvider,
    _json_for_prompt,
    get_zenguide_provider,
    zenguide_model,
)


@pytest.fixture(autouse=True)
def _force_deterministic_zenguide_provider(monkeypatch):
    monkeypatch.setenv("OTDZEN_ZENGUIDE_PROVIDER", "fake")


def _client() -> TestClient:
    return TestClient(app, base_url="https://api.otdzen.app")


def _buyer_headers(buyer_id: int = 1, email: str = "buyer@example.com") -> dict[str, str]:
    return {
        "x-otdzen-internal-key": "topsecret",
        "x-otdzen-buyer-id": str(buyer_id),
        "x-otdzen-buyer-email": email,
        "x-otdzen-buyer-name": "Zen Buyer",
    }


def test_zenguide_provider_uses_openai_model_convention_but_falls_back_without_key(monkeypatch):
    monkeypatch.setenv("OTDZEN_ZENGUIDE_PROVIDER", "openai")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("OTDZEN_ZENGUIDE_MODEL", raising=False)
    monkeypatch.setenv("OTDZEN_PARSER_MODEL", "gpt-shared-mini")

    provider = get_zenguide_provider()

    assert isinstance(provider, FakeZenGuideProvider)
    assert zenguide_model() == "gpt-shared-mini"


def test_zenguide_provider_can_select_openai_and_honor_model_override(monkeypatch):
    monkeypatch.setenv("OTDZEN_ZENGUIDE_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("OTDZEN_ZENGUIDE_MODEL", "gpt-5.5")

    provider = get_zenguide_provider()

    assert isinstance(provider, OpenAIZenGuideProvider)
    assert provider.model == "gpt-5.5"


def test_zenguide_provider_unknown_config_falls_back_to_fake(monkeypatch):
    monkeypatch.setenv("OTDZEN_ZENGUIDE_PROVIDER", "mystery")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")

    assert isinstance(get_zenguide_provider(), FakeZenGuideProvider)


def test_zenguide_prompt_payload_redacts_raw_text_and_secrets():
    payload = _json_for_prompt(
        {
            "fee": {"label": "Protection package", "raw_text": "dealer worksheet raw fee wording"},
            "nested": {"provider_api_key": "sk-secret", "auth_token": "token-secret"},
        }
    )

    assert "dealer worksheet raw fee wording" not in payload
    assert "sk-secret" not in payload
    assert "token-secret" not in payload
    assert "[omitted]" in payload
    assert "[redacted]" in payload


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


async def _seed(session) -> None:
    session.add_all(
        [
            Buyer(id=1, email="buyer@example.com", legal_name="Buyer One", home_state="TX", active=True),
            Buyer(id=2, email="other@example.com", legal_name="Buyer Two", home_state="TX", active=True),
            Dealer(
                id=1,
                rooftop_name="Policy Toyota",
                group_name="Policy Auto",
                state="TX",
                city="Austin",
                franchise_brand="Toyota",
                primary_domain="policy.example",
                contact_email="sales@policy.example",
                active=True,
            ),
            Dealer(
                id=2,
                rooftop_name="Other Toyota",
                group_name="Other Auto",
                state="TX",
                city="Dallas",
                franchise_brand="Toyota",
                primary_domain="other.example",
                contact_email="sales@other.example",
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
                walk_away_otd=42000,
                finance_mode=FinanceMode.CASH,
                radius_miles=100,
                status=RequestStatus.QUOTE_VERIFIED,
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
                status=RequestStatus.QUOTE_VERIFIED,
            ),
            Conversation(
                id=1,
                buyer_id=1,
                dealer_id=1,
                vehicle_request_id=1,
                channel=ConversationChannel.EMAIL,
                state=ConversationState.AWAITING_BUYER,
                subject_line="OTD request",
                dealer_email="sales@policy.example",
                disclosure_version="email-v1",
            ),
            Conversation(
                id=2,
                buyer_id=2,
                dealer_id=2,
                vehicle_request_id=2,
                channel=ConversationChannel.EMAIL,
                state=ConversationState.AWAITING_BUYER,
                subject_line="OTD request",
                dealer_email="sales@other.example",
                disclosure_version="email-v1",
            ),
            Message(
                id=1,
                conversation_id=1,
                buyer_id=1,
                provider="stub",
                direction=MessageDirection.INBOUND,
                channel=ConversationChannel.EMAIL,
                subject="Quote",
                body_text="OTD $43,000 with protection package.",
                delivery_status="received",
                parse_status="parsed",
                policy_status="ingested",
            ),
            Quote(
                id=1,
                conversation_id=1,
                buyer_id=1,
                vehicle_request_id=1,
                dealer_id=1,
                source_message_id=1,
                source_type="email",
                vehicle_price=39500,
                dealer_discount=1500,
                manufacturer_incentives=0,
                dealer_addons_total=1200,
                doc_fee=225,
                tax=2500,
                registration=100,
                other_fees_total=0,
                out_the_door_total=43000,
                clean_out_the_door_total=41800,
                comparable_score=0.8,
                parse_confidence=0.92,
                needs_clarification=False,
                status=QuoteStatus.VERIFIED,
            ),
            Quote(
                id=2,
                conversation_id=2,
                buyer_id=2,
                vehicle_request_id=2,
                dealer_id=2,
                source_type="email",
                vehicle_price=35000,
                dealer_discount=0,
                manufacturer_incentives=0,
                dealer_addons_total=0,
                doc_fee=225,
                tax=2200,
                registration=100,
                other_fees_total=0,
                out_the_door_total=37525,
                clean_out_the_door_total=37525,
                comparable_score=0.9,
                parse_confidence=0.9,
                needs_clarification=False,
                status=QuoteStatus.VERIFIED,
            ),
            FeeLine(
                id=1,
                quote_id=1,
                line_type=FeeLineType.ADDON,
                label="Protection package",
                amount=1200,
                is_mandatory=True,
                is_suspicious=True,
            ),
        ]
    )
    await session.commit()


def test_zenguide_context_is_buyer_scoped_and_explain_quote_is_structured(monkeypatch):
    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            async with session_factory() as session:
                await _seed(session)

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.delenv("OPENAI_API_KEY", raising=False)
            reset_rate_limit_store()
            client = _client()

            denied = client.post(
                "/api/zenguide/sessions",
                headers=_buyer_headers(1),
                json={"context_type": "quote", "context_id": "2"},
            )
            assert denied.status_code == 404

            created = client.post(
                "/api/zenguide/sessions",
                headers=_buyer_headers(1),
                json={"context_type": "quote", "context_id": "1"},
            )
            assert created.status_code == 200
            session_id = created.json()["session_id"]
            assert created.json()["context_summary"].startswith("Quote 1")

            fetched = client.get(f"/api/zenguide/sessions/{session_id}", headers=_buyer_headers(1))
            assert fetched.status_code == 200
            assert fetched.json()["session_id"] == session_id

            direct_explanation = client.post(
                "/api/zenguide/actions/explain-quote",
                headers=_buyer_headers(1),
                json={"quote_id": 1},
            )
            assert direct_explanation.status_code == 200
            assert direct_explanation.json()["quote_id"] == 1
            assert direct_explanation.json()["fee_flags"][0]["label"] == "Protection package"

            response = client.post(
                f"/api/zenguide/sessions/{session_id}/messages",
                headers=_buyer_headers(1),
                json={"message": "Explain this quote", "selected_action": "Explain this quote in plain English"},
            )
            assert response.status_code == 200
            payload = response.json()
            assert payload["quote_explanation"]["quote_id"] == 1
            assert payload["quote_explanation"]["total_otd"] == 43000
            assert payload["quote_explanation"]["fee_flags"][0]["label"] == "Protection package"
            assert payload["recommendations"][0]["recommendation_type"] == "explain_quote"
            recommendation_id = payload["recommendations"][0]["id"]

            accepted = client.post(f"/api/zenguide/recommendations/{recommendation_id}/accept", headers=_buyer_headers(1))
            assert accepted.status_code == 200
            assert accepted.json()["recommendation"]["status"] == "accepted"
            dismissed = client.post(f"/api/zenguide/recommendations/{recommendation_id}/dismiss", headers=_buyer_headers(1))
            assert dismissed.status_code == 200
            assert dismissed.json()["recommendation"]["status"] == "dismissed"

            async with session_factory() as session:
                audit_types = {row.event_type for row in (await session.execute(select(AuditEvent))).scalars().all()}
                assert "zenguide.recommendation_created" in audit_types
                assert "zenguide.assistant_message_created" in audit_types
                assert "zenguide.recommendation_accepted" in audit_types
                assert "zenguide.recommendation_dismissed" in audit_types
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_zenguide_dashboard_context_uses_current_active_request_not_history(monkeypatch):
    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            async with session_factory() as session:
                session.add_all(
                    [
                        Buyer(id=1, email="buyer@example.com", legal_name="Buyer One", home_state="TX", active=True),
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
                            walk_away_otd=42000,
                            finance_mode=FinanceMode.CASH,
                            radius_miles=100,
                            status=RequestStatus.QUOTE_VERIFIED,
                        ),
                        VehicleRequest(
                            id=2,
                            buyer_id=1,
                            purchase_state="TX",
                            search_city="Dallas",
                            make="Lexus",
                            model="LX",
                            trim="600",
                            year_range="2026",
                            drivetrain="AWD",
                            msrp_cap=98000,
                            target_otd=93000,
                            walk_away_otd=96000,
                            finance_mode=FinanceMode.CASH,
                            radius_miles=100,
                            status=RequestStatus.COMPLETED,
                        ),
                        VehicleRequest(
                            id=3,
                            buyer_id=1,
                            purchase_state="TX",
                            search_city="Houston",
                            make="Toyota",
                            model="Camry",
                            trim="SE",
                            year_range="2026",
                            drivetrain="FWD",
                            msrp_cap=36000,
                            target_otd=34000,
                            walk_away_otd=35000,
                            finance_mode=FinanceMode.CASH,
                            radius_miles=100,
                            status=RequestStatus.ABANDONED,
                        ),
                    ]
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            reset_rate_limit_store()
            client = _client()

            created = client.post(
                "/api/zenguide/sessions",
                headers=_buyer_headers(1),
                json={"context_type": "dashboard"},
            )

            assert created.status_code == 200
            payload = created.json()
            assert payload["context_summary"].startswith("Current request: 2026 Toyota RAV4 XLE")
            assert "3 active requests" not in payload["context_summary"]
            request_refs = [ref for ref in payload["source_record_refs"] if ref["record_type"] == "vehicle_request"]
            assert request_refs == [
                {
                    "record_type": "vehicle_request",
                    "record_id": "1",
                    "label": "2026 Toyota RAV4 XLE",
                    "field": None,
                    "metadata": {},
                }
            ]
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_zenguide_drafts_do_not_send_and_policy_gates_deposit(monkeypatch):
    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            async with session_factory() as session:
                await _seed(session)

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            reset_rate_limit_store()
            client = _client()

            before_messages = client.get("/api/conversations/1", headers=_buyer_headers(1)).json()["messages"]
            draft = client.post(
                "/api/zenguide/actions/draft-dealer-message",
                headers=_buyer_headers(1),
                json={
                    "context_type": "quote",
                    "context_id": "1",
                    "quote_id": 1,
                    "conversation_id": 1,
                    "buyer_intent": "Ask the dealer to clarify the protection package",
                },
            )
            assert draft.status_code == 200
            draft_payload = draft.json()
            assert draft_payload["status"] == "draft"
            assert "has not been sent" not in draft_payload["body"].lower()
            assert draft_payload["policy_decision"]["decision"] in {"allow", "inject_disclosure"}
            assert any("Protected steps" in note for note in draft_payload["safety_notes"])

            session_response = client.post(
                "/api/zenguide/sessions",
                headers=_buyer_headers(1),
                json={"context_type": "conversation", "context_id": "1"},
            )
            assert session_response.status_code == 200
            session_id = session_response.json()["session_id"]
            reply = client.post(
                f"/api/zenguide/sessions/{session_id}/messages",
                headers=_buyer_headers(1),
                json={"message": "Draft the next reply", "selected_action": "Draft the next reply"},
            )
            assert reply.status_code == 200
            assert reply.json()["dealer_message_draft"]["status"] == "draft"

            after_messages = client.get("/api/conversations/1", headers=_buyer_headers(1)).json()["messages"]
            assert len(after_messages) == len(before_messages)

            deposit = client.post(
                "/api/zenguide/actions/check-policy",
                headers=_buyer_headers(1),
                json={
                    "action_type": "deposit",
                    "target_entity_type": "vehicle_request",
                    "target_entity_id": "1",
                },
            )
            assert deposit.status_code == 200
            deposit_payload = deposit.json()
            assert deposit_payload["decision"] == "requires_buyer_approval"
            assert deposit_payload["required_approval_gate_type"] == "deposit"
            assert deposit_payload["approval_gate_id"] is not None

            async with session_factory() as session:
                drafts = (await session.execute(select(ZenGuideActionDraft))).scalars().all()
                gates = (await session.execute(select(ApprovalGate))).scalars().all()
                assert len(drafts) == 2
                assert all(draft.status == "draft" for draft in drafts)
                assert any(gate.gate_type.value == "deposit" for gate in gates)
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_zenguide_counter_respects_walkaway_and_blocks_forbidden_policy_actions(monkeypatch):
    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            async with session_factory() as session:
                await _seed(session)

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            reset_rate_limit_store()
            client = _client()

            counter = client.post(
                "/api/zenguide/actions/recommend-counter",
                headers=_buyer_headers(1),
                json={"quote_id": 1},
            )
            assert counter.status_code == 200
            counter_payload = counter.json()
            assert counter_payload["proposed_counter_amount"] == 41000
            assert counter_payload["proposed_counter_amount"] <= 42000
            assert counter_payload["policy_decision"]["decision"] in {"allow", "inject_disclosure"}

            voice = client.post(
                "/api/zenguide/actions/check-policy",
                headers=_buyer_headers(1),
                json={"action_type": "autonomous_voice", "target_entity_type": "vehicle_request", "target_entity_id": "1"},
            )
            assert voice.status_code == 200
            assert voice.json()["decision"] == "block"
            assert voice.json()["reasons"] in (["launch_scope_block"], ["no_autonomous_voice"])

            cross_buyer_policy = client.post(
                "/api/zenguide/actions/check-policy",
                headers=_buyer_headers(1),
                json={
                    "action_type": "dealer_message",
                    "target_entity_type": "quote",
                    "target_entity_id": "2",
                    "proposed_subject": "OTD request",
                    "proposed_body": "Please send an itemized OTD quote.",
                },
            )
            assert cross_buyer_policy.status_code == 404

            for action_type, expected_gate in {
                "purchase_order": "contract",
                "signature": "contract",
                "legal_commitment": "contract",
                "identity_release": "identity_release",
                "title_commitment": "title_registration",
                "registration_commitment": "title_registration",
                "trade": "trade",
            }.items():
                protected = client.post(
                    "/api/zenguide/actions/check-policy",
                    headers=_buyer_headers(1),
                    json={
                        "action_type": action_type,
                        "target_entity_type": "vehicle_request",
                        "target_entity_id": "1",
                    },
                )
                assert protected.status_code == 200
                assert protected.json()["decision"] == "requires_buyer_approval"
                assert protected.json()["required_approval_gate_type"] == expected_gate

            direct_send = client.post(
                "/api/zenguide/actions/check-policy",
                headers=_buyer_headers(1),
                json={"action_type": "outbound_send", "target_entity_type": "conversation", "target_entity_id": "1"},
            )
            assert direct_send.status_code == 200
            assert direct_send.json()["decision"] == "block"
            assert "no_direct_outbound_send" in direct_send.json()["reasons"]

            unsupported_savings = client.post(
                "/api/zenguide/actions/check-policy",
                headers=_buyer_headers(1),
                json={
                    "action_type": "dealer_message",
                    "target_entity_type": "conversation",
                    "target_entity_id": "1",
                    "proposed_subject": "OTD request",
                    "proposed_body": "This is guaranteed savings.",
                },
            )
            assert unsupported_savings.status_code == 200
            assert unsupported_savings.json()["decision"] == "block"
            assert unsupported_savings.json()["required_approval_gate_type"] == "unsupported_savings_claim"
            assert unsupported_savings.json()["approval_gate_id"] is None

            human = client.post(
                "/api/zenguide/actions/check-policy",
                headers=_buyer_headers(1),
                json={
                    "action_type": "dealer_message",
                    "target_entity_type": "conversation",
                    "target_entity_id": "1",
                    "proposed_subject": "OTD request",
                    "proposed_body": "I am a human negotiator and this is guaranteed savings.",
                },
            )
            assert human.status_code == 200
            assert human.json()["decision"] == "block"

            async with session_factory() as session:
                recommendations = (await session.execute(select(ZenGuideRecommendation))).scalars().all()
                audits = {row.event_type for row in (await session.execute(select(AuditEvent))).scalars().all()}
                assert "zenguide.policy_decision_created" in audits
                assert recommendations == []
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_zenguide_context_fee_compare_and_approval_actions(monkeypatch):
    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            async with session_factory() as session:
                await _seed(session)
                session.add_all(
                    [
                        Dealer(
                            id=3,
                            rooftop_name="Clarify Toyota",
                            group_name="Clarify Auto",
                            state="TX",
                            city="Austin",
                            franchise_brand="Toyota",
                            primary_domain="clarify.example",
                            contact_email="sales@clarify.example",
                            active=True,
                        ),
                        Conversation(
                            id=3,
                            buyer_id=1,
                            dealer_id=3,
                            vehicle_request_id=1,
                            channel=ConversationChannel.EMAIL,
                            state=ConversationState.AWAITING_BUYER,
                            subject_line="OTD request",
                            dealer_email="sales@clarify.example",
                            disclosure_version="email-v1",
                        ),
                        Quote(
                            id=3,
                            conversation_id=3,
                            buyer_id=1,
                            vehicle_request_id=1,
                            dealer_id=3,
                            source_type="email",
                            vehicle_price=40000,
                            dealer_discount=0,
                            manufacturer_incentives=0,
                            dealer_addons_total=0,
                            doc_fee=0,
                            tax=0,
                            registration=0,
                            other_fees_total=0,
                            out_the_door_total=40000,
                            clean_out_the_door_total=None,
                            comparability_status="non_comparable",
                            non_comparable_reason_codes_json=["missing_taxes_registration", "missing_vin_stock"],
                            comparable_score=0.25,
                            parse_confidence=0.45,
                            needs_clarification=True,
                            clarification_reason="Taxes, registration, and VIN are missing.",
                            status=QuoteStatus.DRAFT,
                        ),
                        Artifact(
                            id="artifact-upload-1",
                            buyer_id=1,
                            vehicle_request_id=1,
                            filename="dealer-quote.pdf",
                            content_type="application/pdf",
                            size_bytes=24,
                            sha256="abc123",
                            extracted_text="raw quote text should not appear in ZenGuide context",
                            artifact_type="quote_upload",
                            status="parsed",
                            blob_bytes=b"%PDF-raw-bytes",
                        ),
                    ]
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            reset_rate_limit_store()
            client = _client()

            context = client.get("/api/zenguide/context?context_type=upload&context_id=1", headers=_buyer_headers(1))
            assert context.status_code == 200
            context_payload = context.json()
            assert context_payload["context_type"] == "upload"
            assert "dealer-quote.pdf" in str(context_payload["context_snapshot"])
            assert "raw quote text should not appear" not in str(context_payload["context_snapshot"])
            assert context_payload["insight_cards"]

            translated = client.post(
                "/api/zenguide/actions/translate-fees",
                headers=_buyer_headers(1),
                json={"quote_id": 1},
            )
            assert translated.status_code == 200
            translation = translated.json()
            assert translation["lines"][0]["control_type"] == "dealer"
            assert translation["lines"][0]["clarification_request"]

            compared = client.post(
                "/api/zenguide/actions/compare-offers",
                headers=_buyer_headers(1),
                json={"context_type": "leaderboard", "context_id": "1"},
            )
            assert compared.status_code == 200
            comparison = compared.json()
            assert comparison["best_clean_otd"] == 41800
            assert any(not row["comparable"] for row in comparison["rows"])

            deposit = client.post(
                "/api/zenguide/actions/check-policy",
                headers=_buyer_headers(1),
                json={
                    "action_type": "deposit",
                    "target_entity_type": "vehicle_request",
                    "target_entity_id": "1",
                },
            )
            assert deposit.status_code == 200
            approval_gate_id = deposit.json()["approval_gate_id"]

            approval = client.post(
                "/api/zenguide/actions/explain-approval",
                headers=_buyer_headers(1),
                json={"approval_gate_id": approval_gate_id},
            )
            assert approval.status_code == 200
            approval_payload = approval.json()
            assert approval_payload["approval_gate_id"] == approval_gate_id
            assert "cannot approve" in approval_payload["answer"].lower()
            assert "money" in approval_payload["protected_topics"]

            async with session_factory() as session:
                snapshots = (await session.execute(select(ZenGuideContextSnapshot))).scalars().all()
                cards = (await session.execute(select(ZenGuideInsightCard))).scalars().all()
                audit_types = {row.event_type for row in (await session.execute(select(AuditEvent))).scalars().all()}
                assert snapshots
                assert cards
                assert "raw quote text should not appear" not in str(snapshots[0].summary_json)
                assert "zenguide.fees_translated" in audit_types
                assert "zenguide.offers_compared" in audit_types
                assert "zenguide.approval_gate_explained" in audit_types
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_zenguide_seed_backfills_partial_demo_fixture():
    async def scenario():
        engine, session_factory = await _engine_session()
        try:
            async with session_factory() as session:
                session.add_all(
                    [
                        Buyer(id=1, email="buyer@example.com", legal_name="Buyer One", home_state="TX", active=True),
                        VehicleRequest(
                            id=1,
                            buyer_id=1,
                            purchase_state="TX",
                            search_city="Austin",
                            make="Toyota",
                            model="4Runner",
                            trim="TRD Pro",
                            year_range="2026",
                            drivetrain="4WD",
                            msrp_cap=62000,
                            target_otd=39800,
                            walk_away_otd=57500,
                            finance_mode=FinanceMode.CASH,
                            radius_miles=150,
                            status=RequestStatus.COUNTER_RECOMMENDED,
                        ),
                    ]
                )
                await session.commit()
                await seed_zenguide_demo_data(session)
                await session.commit()

                quotes = (await session.execute(select(Quote).where(Quote.buyer_id == 1))).scalars().all()
                quote_ids = {quote.id for quote in quotes}
                assert {1, 2, 4}.issubset(quote_ids)
                fee_labels = {
                    fee.label
                    for fee in (
                        await session.execute(select(FeeLine).where(FeeLine.quote_id.in_([1, 2, 4])))
                    ).scalars().all()
                }
                assert "Protection package" in fee_labels
                assert "Finance rebate only if financed through dealer" in fee_labels
                assert "Title and registration" in fee_labels
        finally:
            await engine.dispose()

    asyncio.run(scenario())
