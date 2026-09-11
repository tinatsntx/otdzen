"""Regression cases from the September 11 review; all providers are test doubles."""
import asyncio

import pytest
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from packages.core.enums import ConversationChannel, MessageDirection, QuoteStatus
from packages.db.database import Base
from packages.db.models import Conversation, Dealer, Message, PilotEngagement, VehicleIdentitySnapshot
from services.api import main as api_main
from services.ingest.parser import parse_quote_text
from services.ingest.persistence import persist_quote_parse
from services.messaging.adapter import OutboundSendResult
from services.orchestrator.counter import evaluate_quote_and_draft_counter
from services.pilot.evidence import assess_quote, usable_offers
from services.pilot.reports import report_lines
from test_quote_evidence_enrichment import _scenario
from test_quote_response_flow import _seed_quote


@pytest.mark.parametrize("entrypoint", ["direct", "reply", "bootstrap", "voice_handoff"])
@pytest.mark.parametrize("enforcement,kill_switch", [("true", "true"), ("false", "false")])
def test_legacy_dealer_send_requires_approved_dispatcher(monkeypatch, entrypoint, enforcement, kill_switch):
    monkeypatch.setenv("OTDZEN_PACKAGE_ENTITLEMENT_ENFORCEMENT_ENABLED", enforcement)
    monkeypatch.setenv("OTDZEN_PACKAGE_ENTITLEMENT_ROLLOUT_MODE", "public")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_GLOBAL_KILL_SWITCH", kill_switch)
    monkeypatch.setenv("OTDZEN_AUTOPILOT_LIVE_OUTREACH_ENABLED", "true")
    calls = []

    async def fake_send(**kwargs):
        calls.append(kwargs)
        return OutboundSendResult(provider="sendgrid", reply_to="quotes@example.test",
            provider_message_id="fake-send", internet_message_id="fake-message",
            request_payload={}, response_payload={}, status_code=202)

    monkeypatch.setattr(api_main.email_adapter, "is_configured", lambda: True)
    monkeypatch.setattr(api_main.email_adapter, "send_outbound", fake_send)

    async def run():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            async with async_sessionmaker(engine, expire_on_commit=False)() as db:
                request, conversation, quote = await _seed_quote(db)
                draft = await evaluate_quote_and_draft_counter(quote, request, conversation, db)
                if entrypoint == "direct":
                    with pytest.raises(HTTPException) as blocked:
                        await api_main.send_message_via_policy(db, None, message=draft,
                            conversation=conversation, dealer=await db.get(Dealer, 1))
                    assert blocked.value.status_code == 409
                    assert "approved" in str(blocked.value.detail).lower()
                elif entrypoint == "reply":
                    assert not await api_main.auto_send_inbound_reply(db, None,
                        message=draft, conversation=conversation, reason="review_regression")
                elif entrypoint == "bootstrap":
                    assert await api_main.auto_send_bootstrapped_messages(db, None, request_id=1) == 0
                else:
                    await api_main.send_voice_contact_message_if_ready(db, None, message=draft)
                assert calls == []
                assert draft.sent_at is None
                assert draft.delivery_status == "draft"
        finally:
            await engine.dispose()
    asyncio.run(run())


@pytest.mark.parametrize("condition,expected_usable", [
    ("Price requires dealer financing.", False),
    ("Trade-in required.", False),
    ("Military rebate included; not all buyers qualify.", False),
    ("While supplies last.", True),
])
def test_dealer_conditions_survive_assessment_and_control_usable_offer(condition, expected_usable):
    async def check(db, _buyer, _request, _factory):
        parsed = await parse_quote_text(
            "2026 Toyota Camry LE\nSale price $30,000\nDoc fee $225\nSales tax $1,900\n"
            "Title registration $150\nOut the door $32,275\n"
            "This offer is valid through 06/30/2027.\n" + condition)
        expected_conditions = [part.strip() for part in condition.split(";")]
        assert set(expected_conditions) <= set(parsed.conditions)
        assert parsed.is_ambiguous is not expected_usable
        source = Message(conversation_id=1, buyer_id=1, direction=MessageDirection.INBOUND,
            channel=ConversationChannel.EMAIL, body_text="Synthetic source")
        db.add(source)
        await db.flush()
        quote = await persist_quote_parse(db, conversation=await db.get(Conversation, 1),
            parsed=parsed, source_message_id=source.id)
        # Previously saved or manually verified quotes must remain subject to
        # the condition gate, independently of the parser's new draft decision.
        quote.status = QuoteStatus.VERIFIED
        quote.needs_clarification = False
        identity = VehicleIdentitySnapshot(vehicle_request_id=1, vin="1HGCM82633A004352",
            year=2026, make="Toyota", model="Camry", trim_label="LE", drivetrain="FWD",
            confidence="high", unresolved_fields_json=[], vpic_decoded=False)
        db.add(identity)
        await db.flush()
        quote.vehicle_identity_snapshot_id = identity.id
        row = PilotEngagement(buyer_id=1, vehicle_request_id=1, scope_snapshot={
            "make":"Toyota", "model":"Camry", "year_range":"2026", "trim":"LE", "drivetrain":"FWD"})
        evidence = await assess_quote(db, row, quote)
        assert evidence["usable"] is expected_usable
        assert set(expected_conditions) <= set(evidence["conditions"])
        assert len(usable_offers([evidence])) == int(expected_usable)
        assert evidence["written_otd_cents"] == 3227500
        snapshot = dict(engagement_id=1, completed_at="2026-09-11", completion_reason="deadline_reached",
            usable_quote_count=int(expected_usable), actions=[], quotes=[evidence], next_steps=[])
        assert all(term in "\n".join(report_lines(snapshot)) for term in expected_conditions)
    asyncio.run(_scenario(check))
