from __future__ import annotations

import asyncio
from collections import Counter
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

import pytest
from sqlalchemy import func, select

from packages.core.enums import GateStatus, MessageDirection
from packages.db.models import (
    ApprovalGate,
    AuditEvent,
    AutopilotDealerTarget,
    AutopilotDispatch,
    AutopilotNegotiationTouch,
    AutopilotOutreachRun,
    Conversation,
    DealerSuppression,
    EmailDeliveryEvent,
    Message,
    ProductEvent,
    Quote,
    VehicleRequest,
)
from services.api.main import build_leaderboard_rows, ingest_inbound_message
from services.api.main import auto_send_bootstrapped_messages
from services.orchestrator.autopilot_dispatch_executor import (
    AutopilotDispatchBlocked,
    StubEmailTransport,
    autopilot_business_hours_open,
    execute_autopilot_stub_dispatch,
    execute_autopilot_stub_run,
)
from services.orchestrator.autopilot_loop import (
    run_autopilot_loop_iteration,
)
from test_autopilot_dispatch_executor import (
    _seed_approved_run,
    _session_factory,
)


FIXTURE = json.loads(
    (
        Path(__file__).parent
        / "tests"
        / "fixtures"
        / "autopilot"
        / "loop_sequences.json"
    ).read_text(encoding="utf-8")
)


async def _count(session, model) -> int:
    return int(
        (await session.execute(select(func.count(model.id)))).scalar_one()
    )


async def _counts(session) -> dict[str, int]:
    return {
        "dispatches": await _count(session, AutopilotDispatch),
        "touches": await _count(session, AutopilotNegotiationTouch),
        "messages": await _count(session, Message),
        "quotes": await _count(session, Quote),
        "gates": await _count(session, ApprovalGate),
        "deliveries": await _count(session, EmailDeliveryEvent),
        "suppressions": await _count(session, DealerSuppression),
        "audit_events": await _count(session, AuditEvent),
        "product_events": await _count(session, ProductEvent),
    }


async def _kickoff(session):
    ids = await _seed_approved_run(session)
    transport = StubEmailTransport()
    result = await execute_autopilot_stub_run(
        session,
        outreach_run_id=ids["run_id"],
        transport=transport,
        kill_switch_enabled=lambda: False,
    )
    conversation = await session.get(
        Conversation,
        result.dispatches[0].conversation_id,
    )
    outbound = await session.get(
        Message,
        result.dispatches[0].message_id,
    )
    return ids, transport, conversation, outbound


async def _ingest(
    session,
    *,
    conversation: Conversation,
    outbound: Message,
    body: str,
    suffix: str,
    received_at: datetime,
) -> dict:
    message_id = f"<dealer-{suffix}@safe-dealer.example>"
    result = await ingest_inbound_message(
        session,
        request=None,
        conversation=conversation,
        provider="test",
        payload={
            "from": "jane@safe-dealer.example",
            "to": "buyer@otdzen.example",
            "subject": f"Re: {outbound.subject}",
            "message_id": message_id,
            "in_reply_to": outbound.external_message_id,
            "references": outbound.external_message_id,
        },
        raw_payload_bytes=body.encode("utf-8"),
        raw_payload_filename=f"{suffix}.eml",
        raw_payload_content_type="message/rfc822",
        body_text=body,
        body_html=None,
        attachments=[],
    )
    inbound = await session.get(Message, result["message_id"])
    inbound.received_at = received_at
    await session.commit()
    return result


def test_fixture_quote_to_counter_to_approval_and_leaderboard() -> None:
    async def scenario() -> None:
        engine, factory = await _session_factory()
        try:
            async with factory() as session:
                ids, transport, conversation, outbound = await _kickoff(session)
                baseline = await _counts(session)
                at = datetime(2026, 8, 3, 15, 0, tzinfo=timezone.utc)
                ingested = await _ingest(
                    session,
                    conversation=conversation,
                    outbound=outbound,
                    body=FIXTURE["cases"]["quote"]["body"],
                    suffix="quote",
                    received_at=at,
                )
                assert ingested["status"] == "autopilot_queued"
                inbound = await session.get(Message, ingested["message_id"])
                quote = await session.get(Quote, ingested["quote_id"])
                assert inbound.autopilot_outreach_run_id == ids["run_id"]
                assert inbound.autopilot_dealer_target_id == ids["target_id"]
                assert quote.autopilot_outreach_run_id == ids["run_id"]
                assert quote.autopilot_dealer_target_id == ids["target_id"]
                after_ingest = await _counts(session)
                assert after_ingest["messages"] == baseline["messages"] + 1
                assert after_ingest["dispatches"] == baseline["dispatches"]
                assert after_ingest["deliveries"] == baseline["deliveries"]
                assert len(transport.sent_requests) == 1

                iteration = await run_autopilot_loop_iteration(
                    session,
                    transport=transport,
                    now=at,
                    kill_switch_enabled=lambda: False,
                    business_hours_open=lambda _now: True,
                )
                assert iteration.touches_sent == 1
                assert len(transport.sent_requests) == 2
                assert "$31,500" in transport.sent_requests[-1].body_text
                after_counter = await _counts(session)
                assert after_counter == {
                    **baseline,
                    "dispatches": baseline["dispatches"] + 1,
                    "touches": baseline["touches"] + 1,
                    "messages": baseline["messages"] + 2,
                    "quotes": baseline["quotes"] + 1,
                    "deliveries": baseline["deliveries"] + 1,
                    "audit_events": baseline["audit_events"] + 4,
                    "product_events": baseline["product_events"] + 3,
                }
                vehicle_request = await session.get(
                    VehicleRequest,
                    ids["vehicle_request_id"],
                )
                leaderboard = await build_leaderboard_rows(
                    session,
                    vehicle_request,
                )
                assert [row["quote_id"] for row in leaderboard] == [quote.id]

                counter_message_result = await session.execute(
                    select(Message)
                    .where(
                        Message.autopilot_outreach_run_id == ids["run_id"],
                        Message.direction == MessageDirection.OUTBOUND,
                    )
                    .order_by(Message.id.desc())
                )
                counter_message = counter_message_result.scalars().first()
                accepted_at = at + timedelta(hours=1)
                await _ingest(
                    session,
                    conversation=conversation,
                    outbound=counter_message,
                    body=FIXTURE["cases"]["counter_accept"]["body"],
                    suffix="accepted",
                    received_at=accepted_at,
                )
                accepted_iteration = await run_autopilot_loop_iteration(
                    session,
                    transport=transport,
                    now=accepted_at,
                    kill_switch_enabled=lambda: False,
                    business_hours_open=lambda _now: True,
                )
                assert accepted_iteration.approval_gates_created == 1
                assert accepted_iteration.touches_sent == 0
                assert len(transport.sent_requests) == 2
                run = await session.get(AutopilotOutreachRun, ids["run_id"])
                target = await session.get(
                    AutopilotDealerTarget,
                    ids["target_id"],
                )
                gate_result = await session.execute(
                    select(ApprovalGate).where(
                        ApprovalGate.metadata_json["kind"].as_string()
                        == "autopilot_negotiation_action"
                    )
                )
                gate = gate_result.scalar_one()
                assert gate.status == GateStatus.PENDING
                assert run.negotiation_status == "awaiting_buyer"
                assert target.outcome_status == "approval_pending"

                replay_before = await _counts(session)
                replay = await run_autopilot_loop_iteration(
                    session,
                    transport=transport,
                    now=accepted_at,
                    kill_switch_enabled=lambda: False,
                    business_hours_open=lambda _now: True,
                )
                assert replay.runs_seen == 0
                assert await _counts(session) == replay_before
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_generated_counter_outside_approved_envelope_fails_closed() -> None:
    async def scenario() -> None:
        engine, factory = await _session_factory()
        try:
            async with factory() as session:
                ids, transport, _conversation, _outbound = await _kickoff(
                    session
                )
                kickoff = (
                    await session.execute(
                        select(AutopilotDispatch).where(
                            AutopilotDispatch.outreach_run_id == ids["run_id"],
                            AutopilotDispatch.touch_sequence == 0,
                        )
                    )
                ).scalar_one()
                before_due = (kickoff.sent_at or datetime.now()) + timedelta(
                    hours=1
                )
                await run_autopilot_loop_iteration(
                    session,
                    transport=transport,
                    now=before_due,
                    kill_switch_enabled=lambda: False,
                    business_hours_open=lambda _now: True,
                )
                touch = (
                    await session.execute(select(AutopilotNegotiationTouch))
                ).scalar_one()
                touch_id = touch.id
                touch_sequence = touch.touch_sequence
                before = await _counts(session)
                await session.rollback()
                with pytest.raises(AutopilotDispatchBlocked) as caught:
                    await execute_autopilot_stub_dispatch(
                        session,
                        outreach_run_id=ids["run_id"],
                        target_envelope_id=ids["envelope_id"],
                        transport=transport,
                        kill_switch_enabled=lambda: False,
                        touch_kind="counter",
                        touch_sequence=touch_sequence,
                        negotiation_touch_id=touch_id,
                        subject_override="OTD counter",
                        body_override="Our approved counter is $34,000 OTD.",
                        proposed_otd=34_000.0,
                        business_hours_open=lambda _now: True,
                    )
                assert (
                    caught.value.reason_code
                    == "counter_outside_approved_envelope"
                )
                assert await _counts(session) == before
                assert len(transport.sent_requests) == 1
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_legacy_retry_quarantines_autopilot_managed_drafts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def scenario() -> None:
        engine, factory = await _session_factory()
        try:
            async with factory() as session:
                ids, _transport, conversation, _outbound = await _kickoff(
                    session
                )
                session.add(
                    Message(
                        conversation_id=conversation.id,
                        autopilot_outreach_run_id=ids["run_id"],
                        autopilot_dealer_target_id=ids["target_id"],
                        buyer_id=ids["buyer_id"],
                        provider="stub",
                        direction=MessageDirection.OUTBOUND,
                        channel=conversation.channel,
                        subject="Managed draft",
                        body_text="Must not use the legacy sender.",
                        delivery_status="draft",
                    )
                )
                await session.commit()
                monkeypatch.setattr(
                    "services.api.main.email_adapter.is_configured",
                    lambda: True,
                )

                async def forbidden_send(*_args, **_kwargs):
                    raise AssertionError("legacy sender was called")

                monkeypatch.setattr(
                    "services.api.main.send_message_via_policy",
                    forbidden_send,
                )
                assert (
                    await auto_send_bootstrapped_messages(
                        session,
                        request=None,
                        request_id=None,
                    )
                    == 0
                )
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_fixture_refusal_and_silence_terminal_states_and_touch_cap() -> None:
    async def refusal_scenario() -> None:
        engine, factory = await _session_factory()
        try:
            async with factory() as session:
                ids, transport, conversation, outbound = await _kickoff(session)
                baseline = await _counts(session)
                at = datetime(2026, 8, 3, 15, 0, tzinfo=timezone.utc)
                await _ingest(
                    session,
                    conversation=conversation,
                    outbound=outbound,
                    body=FIXTURE["cases"]["refusal"]["body"],
                    suffix="refusal",
                    received_at=at,
                )
                result = await run_autopilot_loop_iteration(
                    session,
                    transport=transport,
                    now=at,
                    kill_switch_enabled=lambda: False,
                    business_hours_open=lambda _now: True,
                )
                assert result.targets_terminal == 1
                assert result.touches_sent == 0
                assert len(transport.sent_requests) == 1
                target = await session.get(
                    AutopilotDealerTarget,
                    ids["target_id"],
                )
                run = await session.get(AutopilotOutreachRun, ids["run_id"])
                assert target.outcome_status == "dealer_refused"
                assert run.negotiation_status == "completed"
                deltas = {
                    key: value - baseline[key]
                    for key, value in (await _counts(session)).items()
                }
                assert deltas == {
                    "dispatches": 0,
                    "touches": 1,
                    "messages": 1,
                    "quotes": 0,
                    "gates": 0,
                    "deliveries": 0,
                    "suppressions": 0,
                    "audit_events": 5,
                    "product_events": 2,
                }
        finally:
            await engine.dispose()

    async def silence_scenario() -> None:
        engine, factory = await _session_factory()
        try:
            async with factory() as session:
                ids, transport, _conversation, _outbound = await _kickoff(
                    session
                )
                kickoff = (
                    await session.execute(
                        select(AutopilotDispatch).where(
                            AutopilotDispatch.outreach_run_id == ids["run_id"],
                            AutopilotDispatch.touch_sequence == 0,
                        )
                    )
                ).scalar_one()
                start = datetime(2026, 8, 3, 15, 0, tzinfo=timezone.utc)
                kickoff.sent_at = start
                await session.commit()
                baseline = await _counts(session)
                expected_transport = 1
                for hours in FIXTURE["cases"]["silence"]["advance_hours"]:
                    result = await run_autopilot_loop_iteration(
                        session,
                        transport=transport,
                        now=start + timedelta(hours=hours),
                        kill_switch_enabled=lambda: False,
                        business_hours_open=lambda _now: True,
                    )
                    if hours < 147:
                        assert result.touches_sent == 1
                        expected_transport += 1
                    else:
                        assert result.targets_terminal == 1
                        assert result.touches_sent == 0
                    assert len(transport.sent_requests) == expected_transport

                target = await session.get(
                    AutopilotDealerTarget,
                    ids["target_id"],
                )
                run = await session.get(AutopilotOutreachRun, ids["run_id"])
                assert target.outcome_status == "max_touches"
                assert run.negotiation_status == "completed"
                final_counts = await _counts(session)
                assert final_counts["dispatches"] == baseline["dispatches"] + 2
                assert final_counts["touches"] == baseline["touches"] + 3
                assert final_counts["messages"] == baseline["messages"] + 2
                assert final_counts["deliveries"] == baseline["deliveries"] + 2
                assert len(transport.sent_requests) == 3

                event_names = Counter(
                    (
                        await session.execute(
                            select(AuditEvent.event_type).where(
                                AuditEvent.event_type.like("autopilot.loop.%")
                            )
                        )
                    ).scalars()
                )
                assert event_names == Counter(
                    {
                        "autopilot.loop.touch_scheduled": 3,
                        "autopilot.loop.touch_sent": 2,
                        "autopilot.loop.target_terminal": 1,
                    }
                )
                replay_before = await _counts(session)
                await run_autopilot_loop_iteration(
                    session,
                    transport=transport,
                    now=start + timedelta(hours=200),
                    kill_switch_enabled=lambda: False,
                    business_hours_open=lambda _now: True,
                )
                assert await _counts(session) == replay_before
                assert len(transport.sent_requests) == 3
        finally:
            await engine.dispose()

    asyncio.run(refusal_scenario())
    asyncio.run(silence_scenario())


def test_explicit_stop_creates_suppression_and_never_replies() -> None:
    async def scenario() -> None:
        engine, factory = await _session_factory()
        try:
            async with factory() as session:
                ids, transport, conversation, outbound = await _kickoff(session)
                at = datetime(2026, 8, 3, 15, 0, tzinfo=timezone.utc)
                await _ingest(
                    session,
                    conversation=conversation,
                    outbound=outbound,
                    body=FIXTURE["cases"]["opt_out"]["body"],
                    suffix="opt-out",
                    received_at=at,
                )
                result = await run_autopilot_loop_iteration(
                    session,
                    transport=transport,
                    now=at,
                    kill_switch_enabled=lambda: False,
                    business_hours_open=lambda _now: True,
                )
                assert result.targets_terminal == 1
                assert result.touches_sent == 0
                assert len(transport.sent_requests) == 1
                suppression = (
                    await session.execute(select(DealerSuppression))
                ).scalar_one()
                assert suppression.reason_code == "dealer_opt_out"
                assert suppression.scope == "global"
                assert suppression.buyer_id is None
                assert suppression.contact_hash
                assert suppression.redacted_evidence_json == {
                    "source_message_id": 2,
                    "contact_sha256": suppression.contact_hash,
                    "raw_contact_included": False,
                    "raw_message_included": False,
                }
                target = await session.get(
                    AutopilotDealerTarget,
                    ids["target_id"],
                )
                assert target.outcome_status == "dealer_opted_out"
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_business_hours_follow_dealer_state_timezone() -> None:
    monday_1500_utc = datetime(
        2026,
        8,
        3,
        15,
        0,
        tzinfo=timezone.utc,
    )
    assert autopilot_business_hours_open(monday_1500_utc, "TX") is True
    assert autopilot_business_hours_open(monday_1500_utc, "CA") is False


def test_business_hours_defers_without_side_effects() -> None:
    async def scenario() -> None:
        engine, factory = await _session_factory()
        try:
            async with factory() as session:
                ids, transport, _conversation, _outbound = await _kickoff(
                    session
                )
                kickoff = (
                    await session.execute(
                        select(AutopilotDispatch).where(
                            AutopilotDispatch.outreach_run_id == ids["run_id"],
                            AutopilotDispatch.touch_sequence == 0,
                        )
                    )
                ).scalar_one()
                start = datetime(2026, 8, 3, 15, 0, tzinfo=timezone.utc)
                kickoff.sent_at = start
                await session.commit()
                due = start + timedelta(hours=49)
                result = await run_autopilot_loop_iteration(
                    session,
                    transport=transport,
                    now=due,
                    kill_switch_enabled=lambda: False,
                    business_hours_open=lambda _now: False,
                )
                assert result.touches_scheduled == 1
                assert result.deferred_outside_business_hours == 1
                assert result.touches_sent == 0
                assert len(transport.sent_requests) == 1
                touch = (
                    await session.execute(select(AutopilotNegotiationTouch))
                ).scalar_one()
                assert touch.status == "scheduled"
        finally:
            await engine.dispose()

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("guard", "expected_error"),
    [
        ("kill_switch", "autopilot_global_kill_switch_enabled"),
        ("suppression", "dealer_or_contact_suppressed"),
    ],
)
def test_follow_up_rechecks_dispatch_guards(
    guard: str,
    expected_error: str,
) -> None:
    async def scenario() -> None:
        engine, factory = await _session_factory()
        try:
            async with factory() as session:
                ids, transport, _conversation, outbound = await _kickoff(
                    session
                )
                kickoff = (
                    await session.execute(
                        select(AutopilotDispatch).where(
                            AutopilotDispatch.outreach_run_id == ids["run_id"],
                            AutopilotDispatch.touch_sequence == 0,
                        )
                    )
                ).scalar_one()
                start = datetime(2026, 8, 3, 15, 0)
                kickoff.sent_at = start
                if guard == "suppression":
                    contact_hash = __import__("hashlib").sha256(
                        str(outbound.to_address).lower().encode("utf-8")
                    ).hexdigest()
                    session.add(
                        DealerSuppression(
                            suppression_key=("b" * 64),
                            scope="buyer",
                            buyer_id=ids["buyer_id"],
                            dealer_id=ids["dealer_id"],
                            contact_hash=contact_hash,
                            hash_algorithm="sha256",
                            channel="email",
                            reason_code="test_suppression",
                            source="test",
                            active=True,
                            starts_at=datetime(2026, 7, 1, 0, 0),
                        )
                    )
                await session.commit()
                before = await _counts(session)
                result = await run_autopilot_loop_iteration(
                    session,
                    transport=transport,
                    now=start + timedelta(hours=49),
                    kill_switch_enabled=(
                        (lambda: True)
                        if guard == "kill_switch"
                        else (lambda: False)
                    ),
                    business_hours_open=lambda _now: True,
                )
                assert result.blocked == 1
                assert result.touches_sent == 0
                assert len(transport.sent_requests) == 1
                touch = (
                    await session.execute(select(AutopilotNegotiationTouch))
                ).scalar_one()
                assert touch.status == (
                    "scheduled" if guard == "kill_switch" else "skipped"
                )
                assert touch.last_error_code == expected_error
                run = await session.get(
                    AutopilotOutreachRun,
                    ids["run_id"],
                )
                target = await session.get(
                    AutopilotDealerTarget,
                    ids["target_id"],
                )
                if guard == "kill_switch":
                    assert run.negotiation_status == "active"
                    assert target.outcome_status == "awaiting_reply"
                else:
                    assert run.negotiation_status == "completed"
                    assert target.outcome_status == "suppressed"
                after = await _counts(session)
                assert after["dispatches"] == before["dispatches"]
                assert after["messages"] == before["messages"]
                assert after["deliveries"] == before["deliveries"]
        finally:
            await engine.dispose()

    asyncio.run(scenario())
