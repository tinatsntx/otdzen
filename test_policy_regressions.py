import asyncio

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from packages.core.enums import ConversationChannel, ConversationState, FinanceMode, MessageDirection, RequestStatus
from packages.db.database import Base, get_db
from packages.db.models import AuditEvent, Buyer, Conversation, Dealer, Message, VehicleRequest
from packages.schemas.core import PolicyEvalRequest, PolicyEvalResponse
from services.api.main import app
from services.api.security import reset_rate_limit_store
from services.policy.middleware import policy_service


def _client() -> TestClient:
    return TestClient(app, base_url="https://api.otdzen.app")


def _buyer_headers(buyer_id: int = 1, email: str = "buyer@example.com") -> dict[str, str]:
    return {
        "x-otdzen-internal-key": "topsecret",
        "x-otdzen-buyer-id": str(buyer_id),
        "x-otdzen-buyer-email": email,
        "x-otdzen-buyer-name": "Policy Buyer",
    }


def test_policy_blocks_sensitive_actions_with_machine_readable_gate_payloads():
    async def scenario():
        gated_actions = {
            "credit_application": "credit_app",
            "submit_credit_application": "credit_app",
            "deposit": "deposit",
            "payment_authorization": "deposit",
            "title_registration": "title_registration",
            "title_commitment": "title_registration",
            "registration_commitment": "title_registration",
            "trade": "trade",
            "trade_transfer": "trade",
            "contract_acceptance": "contract",
            "purchase_order": "contract",
            "signature": "contract",
            "legal_commitment": "contract",
            "identity_release": "identity_release",
        }

        for action_type, gate_type in gated_actions.items():
            decision = await policy_service.evaluate_action(
                PolicyEvalRequest(actor="system", action_type=action_type, target_id="request-1", payload={})
            )
            assert decision.allowed is False
            assert decision.requires_buyer_approval is True
            assert decision.gate_type == gate_type
            assert decision.gate_required == gate_type
            assert decision.reason
            assert isinstance(decision.audit_payload, dict)

        for action_type in (
            "autonomous_voice",
            "voice_call",
            "human_impersonation",
            "pretend_human",
            "outbound_send",
            "send_dealer_message",
            "unsupported_savings_claim",
            "guaranteed_savings_claim",
        ):
            decision = await policy_service.evaluate_action(
                PolicyEvalRequest(actor="system", action_type=action_type, target_id="request-1", payload={})
            )
            assert decision.allowed is False
            assert decision.requires_buyer_approval is False
            assert decision.blocked_terms == [action_type]
            assert decision.audit_payload["action_type"] == action_type

    asyncio.run(scenario())


def test_policy_blocks_sensitive_outbound_copy_and_unverified_best_deal_claims():
    async def scenario():
        cases = [
            ("Credit", "Please submit the buyer credit application.", "credit_app", True),
            ("Deposit", "Please charge the card and reserve the vehicle with a deposit.", "deposit", True),
            ("Title", "We can register the vehicle and handle title paperwork today.", "title_registration", True),
            ("Registration", "Please make the registration commitment today.", "title_registration", True),
            ("Trade", "Transfer the trade-in decision to this buyer order.", "trade", True),
            ("Purchase order", "Please send the purchase order for buyer acceptance.", "contract", True),
            ("Signature", "Buyer signature required on the final paperwork.", "contract", True),
            ("Legal", "This creates a binding legal commitment.", "contract", True),
            ("Identity", "Please send the buyer's ID and release the buyer identity.", "identity_release", True),
            ("Human", "I am a human negotiator helping the buyer.", None, False),
            ("Savings", "This is guaranteed savings of $500.", "unsupported_savings_claim", False),
            ("Best", "This is the best deal available.", "unsupported_savings_claim", False),
        ]
        for subject, body, gate_type, requires_approval in cases:
            decision = await policy_service.evaluate_outbound_message(
                subject=subject,
                body=body,
                channel="email",
                quote_data_available=False,
                verified_quote_available=False,
            )
            assert decision.allowed is False
            assert decision.reason
            assert decision.blocked_terms
            if gate_type is not None:
                assert decision.requires_buyer_approval is requires_approval
                assert decision.gate_type == gate_type

        voice = await policy_service.evaluate_outbound_message(subject="Call", body="Please call the dealer.", channel="voice")
        assert voice.allowed is False
        assert "no_autonomous_voice" in voice.reasons

    asyncio.run(scenario())


def test_policy_allows_safe_quote_clarification_with_disclosure():
    async def scenario():
        allowed_bodies = [
            "Please send an itemized OTD quote with VIN and stock number.",
            "Please explain whether the accessory package is mandatory or removable.",
            "Can you clarify the protection package and itemize tax, title, and registration?",
            "Using verified quote data, the buyer can counter at $41,000 OTD within their target range.",
        ]
        for body in allowed_bodies:
            decision = await policy_service.evaluate_outbound_message(
                subject="OTD quote request",
                body=body,
                channel="email",
                quote_data_available=True,
                verified_quote_available=True,
            )
            assert decision.allowed is True
            assert decision.requires_buyer_approval is False
            assert decision.disclosure_required is True
            assert decision.injected_disclosure
            assert isinstance(decision.audit_payload, dict)

    asyncio.run(scenario())


def test_send_next_runs_policy_before_message_can_be_drafted(monkeypatch):
    async def scenario():
        engine = create_async_engine(
            "sqlite+aiosqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)
        calls: list[dict[str, str | None]] = []

        async def override_db():
            async with session_factory() as session:
                yield session

        async def fake_policy(**kwargs):
            calls.append({"subject": kwargs.get("subject"), "body": kwargs.get("body"), "channel": kwargs.get("channel")})
            return PolicyEvalResponse(
                allowed=True,
                reason="safe test draft",
                severity="allow",
                audit_payload={"policy_stub": True},
            )

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                session.add_all(
                    [
                        Buyer(id=1, email="buyer@example.com", legal_name="Buyer", home_state="TX", active=True),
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
                        Conversation(
                            id=1,
                            buyer_id=1,
                            dealer_id=1,
                            vehicle_request_id=1,
                            channel=ConversationChannel.EMAIL,
                            state=ConversationState.DRAFTING,
                            dealer_email="sales@policy.example",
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
                            to_address="sales@policy.example",
                            raw_payload={},
                            delivery_status="draft",
                            parse_status="not_applicable",
                            policy_status="pending",
                        ),
                    ]
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setattr(policy_service, "evaluate_outbound_message", fake_policy)
            reset_rate_limit_store()

            response = _client().post("/api/conversations/1/send-next", headers=_buyer_headers())

            assert response.status_code == 200
            assert response.json()["status"] == "draft"
            assert len(calls) == 1

            async with session_factory() as session:
                message = await session.get(Message, 1)
                audit_types = {row.event_type for row in (await session.execute(select(AuditEvent))).scalars().all()}
                assert message is not None
                assert message.delivery_status == "draft"
                assert message.policy_decision_json["allowed"] is True
                assert "outbound_message_policy_checked" in audit_types
                assert "outbound_message_queued_or_drafted" in audit_types
        finally:
            reset_rate_limit_store()
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())
