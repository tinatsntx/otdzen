from __future__ import annotations

import asyncio
from datetime import timedelta
import json

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from packages.core.enums import GateStatus, GateType
from packages.core.time import utc_now
from packages.db.database import Base
from packages.db.models import (
    ApprovalGate,
    AutopilotActivationPayment,
    AutopilotActivationRequest,
    AutopilotApprovalDigest,
    AutopilotDealerTarget,
    AutopilotDealerTargetSet,
    AutopilotDispatch,
    AutopilotDispatchCapBucket,
    AutopilotDispatchCapReservation,
    AutopilotOutreachRun,
    AutopilotPreflightReport,
    AutopilotTargetEnvelope,
    AutopilotTargetEnvelopeSet,
    Buyer,
    BuyerNotificationDelivery,
    Conversation,
    Dealer,
    DealerContactPoint,
    DealerSuppression,
    EmailDeliveryEvent,
    Message,
    VehicleRequest,
    WebformAttempt,
    WebformRecipe,
)
from services.billing.autopilot_activation import (
    AUTOPILOT_BETA_POLICY_VERSION,
)
from services.messaging.templates import DISCLOSURE_FOOTER, ensure_disclosure
from services.messaging.adapter import OutboundSendResult
from services.messaging.webforms import WebformExecutionResult
from services.orchestrator.autopilot_approval_digest import (
    approval_envelope_from_records,
    approval_scope_from_records,
    autopilot_approval_digest_record_values,
    build_autopilot_approval_digest,
)
from services.orchestrator.autopilot_dispatch_executor import (
    AUTOPILOT_DEALER_DAILY_CAP,
    AutopilotDispatchBlocked,
    StubEmailTransport,
    execute_autopilot_dispatch,
    execute_autopilot_run,
    execute_autopilot_stub_dispatch,
    execute_autopilot_stub_run,
)
from services.orchestrator.live_execution_providers import (
    PrivateEmailExecutionTransport,
    SendGridExecutionTransport,
    WebformExecutionTransport,
)
from services.policy.middleware import OUTBOUND_MESSAGE_POLICY_VERSION


SUBJECT = "Request for an itemized OTD quote"
BODY = "Please provide the vehicle price and an itemized fee breakdown."
RECIPIENT = "sales@safe-dealer.example"
WEBFORM_URL = "https://safe-dealer.example/contact"


async def _session_factory():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    return engine, async_sessionmaker(engine, expire_on_commit=False)


async def _seed_approved_run(
    session,
    *,
    channel: str = "email_draft_review",
) -> dict[str, int]:
    now = utc_now()
    buyer = Buyer(
        email="buyer@example.com",
        legal_name="Buyer",
        home_state="TX",
        active=True,
    )
    session.add(buyer)
    await session.flush()
    vehicle_request = VehicleRequest(
        buyer_id=buyer.id,
        purchase_state="TX",
        search_city="Austin",
        make="Toyota",
        model="Camry",
        year_range="2026",
        target_otd=31_500.0,
        walk_away_otd=33_000.0,
    )
    dealer = Dealer(
        rooftop_name="Safe Toyota",
        state="TX",
        city="Austin",
        franchise_brand="Toyota",
        primary_domain="safe-dealer.example",
        contact_email=RECIPIENT,
        active=True,
        do_not_call=False,
    )
    session.add_all([vehicle_request, dealer])
    await session.flush()
    contact_point = None
    webform_recipe = None
    recipient_reference = RECIPIENT
    if channel == "webform":
        contact_point = DealerContactPoint(
            dealer_id=dealer.id,
            channel="webform",
            endpoint_url=WEBFORM_URL,
            contact_role="sales",
            is_active=True,
        )
        webform_recipe = WebformRecipe(
            dealer_id=dealer.id,
            dealer_domain=dealer.primary_domain,
            form_url=WEBFORM_URL,
            version_label="v1",
            recipe_json={
                "mode": "playwright",
                "submit": {"selector": "#submit"},
            },
            active=True,
        )
        session.add_all([contact_point, webform_recipe])
        await session.flush()
        recipient_reference = WEBFORM_URL

    activation = AutopilotActivationRequest(
        buyer_id=buyer.id,
        vehicle_request_id=vehicle_request.id,
        status="kickoff_plan_prepared",
        kickoff_plan_json={
            "kickoff_draft_packet": {
                "draft_status": "prepared",
                "template_id": "autopilot-kickoff",
                "template_version": "v1",
                "draft_fingerprint": "draft-fingerprint-v1",
            }
        },
    )
    session.add(activation)
    await session.flush()
    authorization_gate = ApprovalGate(
        buyer_id=buyer.id,
        vehicle_request_id=vehicle_request.id,
        gate_type=GateType.OUTBOUND_MESSAGE,
        summary="Authorize dealer outreach",
        metadata_json={
            "kind": "autopilot_outreach_authorization",
            "activation_request_id": activation.id,
        },
        status=GateStatus.APPROVED,
        resolved_at=now,
        decided_at=now,
    )
    session.add(authorization_gate)
    await session.flush()
    preflight = AutopilotPreflightReport(
        buyer_id=buyer.id,
        vehicle_request_id=vehicle_request.id,
        activation_request_id=activation.id,
        approval_gate_id=authorization_gate.id,
        status="passed",
        forbidden_side_effects_confirmed=True,
    )
    session.add(preflight)
    await session.flush()
    run = AutopilotOutreachRun(
        buyer_id=buyer.id,
        vehicle_request_id=vehicle_request.id,
        activation_request_id=activation.id,
        preflight_report_id=preflight.id,
        approval_gate_id=authorization_gate.id,
        status="staged",
        idempotency_key="approved-run-v1",
        recommended_first_channel=channel,
        kickoff_draft_snapshot_json={"draft_status": "prepared"},
        authorization_snapshot_json={
            "authorization_status": "approved_no_outreach_started",
            "approval_gate_id": authorization_gate.id,
            "approval_gate_status": "approved",
        },
        forbidden_side_effects_confirmed=True,
        expires_at=now + timedelta(hours=24),
    )
    session.add(run)
    await session.flush()

    target_set = AutopilotDealerTargetSet(
        buyer_id=buyer.id,
        vehicle_request_id=vehicle_request.id,
        activation_request_id=activation.id,
        outreach_run_id=run.id,
        status="ready",
        idempotency_key="approved-target-set-v1",
        strategy_version="target-v1",
        target_count=1,
        included_target_count=1,
        forbidden_side_effects_confirmed=True,
    )
    session.add(target_set)
    await session.flush()
    target_set_gate = ApprovalGate(
        buyer_id=buyer.id,
        vehicle_request_id=vehicle_request.id,
        gate_type=GateType.OUTBOUND_MESSAGE,
        summary="Approve dealer set",
        metadata_json={
            "kind": "autopilot_dealer_target_set_review",
            "target_set_id": target_set.id,
        },
        status=GateStatus.APPROVED,
        resolved_at=now,
        decided_at=now,
    )
    session.add(target_set_gate)
    await session.flush()
    target = AutopilotDealerTarget(
        target_set_id=target_set.id,
        dealer_id=dealer.id,
        dealer_name=dealer.rooftop_name,
        channel=channel,
        recommended_order=1,
        status="included",
        contact_point_id=(
            contact_point.id if contact_point is not None else None
        ),
        outcome_status="not_started",
    )
    session.add(target)
    await session.flush()
    envelope_set = AutopilotTargetEnvelopeSet(
        buyer_id=buyer.id,
        vehicle_request_id=vehicle_request.id,
        activation_request_id=activation.id,
        outreach_run_id=run.id,
        target_set_id=target_set.id,
        target_review_gate_id=target_set_gate.id,
        status="prepared",
        idempotency_key="approved-envelope-set-v1",
        envelope_count=1,
        prepared_count=1,
        forbidden_side_effects_confirmed=True,
    )
    session.add(envelope_set)
    await session.flush()
    envelope = AutopilotTargetEnvelope(
        envelope_set_id=envelope_set.id,
        target_id=target.id,
        dealer_id=dealer.id,
        dealer_name=dealer.rooftop_name,
        channel=channel,
        status="prepared",
        subject_preview=SUBJECT,
        body_preview=BODY,
        webform_preview=BODY if channel == "webform" else None,
        template_id="autopilot-kickoff",
        template_version="v1",
        draft_fingerprint="draft-fingerprint-v1",
        policy_decision_json={
            "allowed": True,
            "policy_version": OUTBOUND_MESSAGE_POLICY_VERSION,
            "policy_checked_template_id": "autopilot-kickoff",
            "policy_checked_template_version": "v1",
            "policy_checked_draft_fingerprint": "draft-fingerprint-v1",
        },
        launch_eligibility_status="eligible",
        metadata_json={
            "launch_eligibility": {
                "allowed": True,
                "status": "eligible",
            }
        },
    )
    session.add(envelope)
    await session.flush()

    scope = approval_scope_from_records(
        activation=activation,
        run=run,
        target_set=target_set,
        envelope_set=envelope_set,
        target_otd=vehicle_request.target_otd,
        walk_away_otd=vehicle_request.walk_away_otd,
        envelopes=(
            approval_envelope_from_records(
                envelope=envelope,
                target=target,
                recipient_reference=recipient_reference,
                final_disclosed_body=ensure_disclosure(BODY),
            ),
        ),
    )
    digest = build_autopilot_approval_digest(scope)
    envelope_gate = ApprovalGate(
        buyer_id=buyer.id,
        vehicle_request_id=vehicle_request.id,
        gate_type=GateType.OUTBOUND_MESSAGE,
        summary="Approve exact dealer message",
        metadata_json={
            "kind": "autopilot_dispatch_approval",
            "activation_request_id": activation.id,
            "outreach_run_id": run.id,
            "target_set_id": target_set.id,
            "envelope_set_id": envelope_set.id,
            **digest.gate_metadata,
        },
        status=GateStatus.APPROVED,
        resolved_at=now,
        decided_at=now,
    )
    session.add(envelope_gate)
    await session.flush()
    run.approval_gate_id = envelope_gate.id
    run.authorization_snapshot_json = {
        "authorization_status": "approved",
        "status": "approved",
        "approval_gate_id": envelope_gate.id,
        "approval_gate_status": "approved",
    }
    session.add(
        AutopilotApprovalDigest(
            **autopilot_approval_digest_record_values(
                approval_gate=envelope_gate,
                scope=scope,
            )
        )
    )
    payment = AutopilotActivationPayment(
        buyer_id=buyer.id,
        vehicle_request_id=vehicle_request.id,
        activation_request_id=activation.id,
        provider="stripe",
        status="paid",
        mode="mock",
        amount_cents=9900,
        currency="usd",
        beta_policy_version=AUTOPILOT_BETA_POLICY_VERSION,
        idempotency_key="paid-activation-v1",
        paid_at=now,
        refund_credit_eligibility_status="not_evaluated",
    )
    session.add(payment)
    await session.commit()
    return {
        "buyer_id": buyer.id,
        "vehicle_request_id": vehicle_request.id,
        "dealer_id": dealer.id,
        "activation_id": activation.id,
        "authorization_gate_id": envelope_gate.id,
        "run_id": run.id,
        "target_id": target.id,
        "envelope_id": envelope.id,
        "approval_digest_id": 1,
        "payment_id": payment.id,
        "contact_point_id": (
            contact_point.id if contact_point is not None else None
        ),
        "webform_recipe_id": (
            webform_recipe.id if webform_recipe is not None else None
        ),
    }


async def _counts(session) -> dict[str, int]:
    models = {
        "dispatches": AutopilotDispatch,
        "reservations": AutopilotDispatchCapReservation,
        "conversations": Conversation,
        "messages": Message,
        "deliveries": EmailDeliveryEvent,
        "webforms": WebformAttempt,
        "notifications": BuyerNotificationDelivery,
    }
    counts = {}
    for name, model in models.items():
        counts[name] = int(
            (await session.execute(select(func.count(model.id)))).scalar_one()
        )
    return counts


def _set_live_dispatch_runtime(monkeypatch, *, channel: str) -> None:
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_GATE_ENABLED", "true")
    monkeypatch.setenv(
        "OTDZEN_AUTOPILOT_LIVE_OUTREACH_ENABLED",
        "true",
    )
    monkeypatch.setenv(
        "OTDZEN_AUTOPILOT_GLOBAL_KILL_SWITCH",
        "false",
    )
    monkeypatch.setenv(
        "OTDZEN_AUTOPILOT_INTERNAL_CANARY_ENABLED",
        "false",
    )
    monkeypatch.setenv(
        "OTDZEN_AUTOPILOT_ALLOWED_STATES",
        json.dumps([" tx "]),
    )
    monkeypatch.setenv(
        "OTDZEN_AUTOPILOT_ALLOWED_CHANNELS",
        json.dumps([f" {channel.upper()} "]),
    )
    monkeypatch.setenv(
        {
            "email": "OTDZEN_AUTOPILOT_EMAIL_LIVE",
            "webform": "OTDZEN_AUTOPILOT_WEBFORM_LIVE",
        }[channel],
        "true",
    )


def test_stub_run_sends_once_with_exact_side_effects_and_replays() -> None:
    async def scenario() -> None:
        engine, factory = await _session_factory()
        try:
            async with factory() as session:
                ids = await _seed_approved_run(session)
                before = await _counts(session)
                await session.rollback()
                transport = StubEmailTransport()
                result = await execute_autopilot_stub_run(
                    session,
                    outreach_run_id=ids["run_id"],
                    transport=transport,
                    kill_switch_enabled=lambda: False,
                )
                after = await _counts(session)
                await session.rollback()

                assert result.status == "sent"
                assert len(result.dispatches) == 1
                assert result.dispatches[0].replayed is False
                assert len(transport.sent_requests) == 1
                assert after == {
                    "dispatches": before["dispatches"] + 1,
                    "reservations": before["reservations"] + 3,
                    "conversations": before["conversations"] + 1,
                    "messages": before["messages"] + 1,
                    "deliveries": before["deliveries"] + 1,
                    "webforms": before["webforms"],
                    "notifications": before["notifications"] + 1,
                }
                sent_request = transport.sent_requests[0]
                assert sent_request.to_address == RECIPIENT
                assert sent_request.body_text.endswith(DISCLOSURE_FOOTER)

                receipt = result.dispatches[0].redacted_receipt
                serialized_receipt = json.dumps(receipt, sort_keys=True)
                assert RECIPIENT not in serialized_receipt
                assert SUBJECT not in serialized_receipt
                assert BODY not in serialized_receipt
                assert receipt["external_provider_called"] is False

                replay = await execute_autopilot_stub_run(
                    session,
                    outreach_run_id=ids["run_id"],
                    transport=transport,
                    kill_switch_enabled=lambda: False,
                )
                replay_counts = await _counts(session)
                assert replay.status == "sent"
                assert replay.dispatches[0].replayed is True
                assert replay_counts == after
                assert len(transport.sent_requests) == 1

                run = await session.get(AutopilotOutreachRun, ids["run_id"])
                target = await session.get(
                    AutopilotDealerTarget,
                    ids["target_id"],
                )
                assert run.status == "sent"
                assert target.outbound_message_id is not None
                assert target.outreach_sent_at is not None
                assert target.outcome_status == "outreach_sent"
        finally:
            await engine.dispose()

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("provider_name", "channel"),
    [
        ("sendgrid", "email"),
        ("private_email", "email"),
        ("webform", "webform"),
    ],
)
def test_paid_approved_run_sends_once_through_live_adapter(
    provider_name: str,
    channel: str,
    monkeypatch,
) -> None:
    _set_live_dispatch_runtime(monkeypatch, channel=channel)

    async def scenario() -> None:
        engine, factory = await _session_factory()
        provider_calls: list[dict] = []
        try:
            async with factory() as session:
                ids = await _seed_approved_run(
                    session,
                    channel=channel,
                )
                before = await _counts(session)
                await session.rollback()

                if provider_name == "webform":
                    async def fake_webform_execute(**kwargs):
                        provider_calls.append(kwargs)
                        return WebformExecutionResult(
                            status="submitted",
                            result_json={
                                "mode": "playwright",
                                "final_url": (
                                    "https://safe-dealer.example/thanks"
                                ),
                                "fields_applied": sorted(
                                    kwargs["fields"]
                                ),
                            },
                            screenshot_bytes=b"private-screenshot",
                            dom_html="<html>private DOM</html>",
                        )

                    transport = WebformExecutionTransport(
                        executor=fake_webform_execute,
                        sender_email="quotes@otdzen.example",
                    )
                else:
                    class FakeEmailProvider:
                        async def send_outbound(self, **kwargs):
                            provider_calls.append(kwargs)
                            return OutboundSendResult(
                                provider=provider_name,
                                reply_to="reply@otdzen.example",
                                provider_message_id=(
                                    f"{provider_name}-message-1"
                                ),
                                internet_message_id=(
                                    "<autopilot-1@otdzen.example>"
                                ),
                                request_payload={
                                    "recipient": kwargs["to_address"],
                                    "body": kwargs["body_text"],
                                },
                                response_payload={
                                    "private_provider_data": "redact"
                                },
                                status_code=(
                                    202
                                    if provider_name == "sendgrid"
                                    else 250
                                ),
                            )

                    transport = (
                        SendGridExecutionTransport(
                            FakeEmailProvider()
                        )
                        if provider_name == "sendgrid"
                        else PrivateEmailExecutionTransport(
                            FakeEmailProvider()
                        )
                    )

                result = await execute_autopilot_run(
                    session,
                    outreach_run_id=ids["run_id"],
                    transport=transport,
                    kill_switch_enabled=lambda: False,
                )
                after = await _counts(session)
                await session.rollback()

                assert result.status == "sent"
                assert len(result.dispatches) == 1
                assert result.dispatches[0].replayed is False
                assert len(provider_calls) == 1
                assert after == {
                    "dispatches": before["dispatches"] + 1,
                    "reservations": before["reservations"] + 3,
                    "conversations": before["conversations"] + 1,
                    "messages": before["messages"] + 1,
                    "deliveries": before["deliveries"]
                    + (1 if channel == "email" else 0),
                    "webforms": before["webforms"]
                    + (1 if channel == "webform" else 0),
                    "notifications": before["notifications"] + 1,
                }

                if channel == "email":
                    assert (
                        provider_calls[0]["to_address"]
                        == RECIPIENT
                    )
                    assert provider_calls[0][
                        "body_text"
                    ].endswith(DISCLOSURE_FOOTER)
                else:
                    assert (
                        provider_calls[0]["target_url"]
                        == WEBFORM_URL
                    )
                    assert provider_calls[0]["fields"][
                        "message"
                    ].endswith(DISCLOSURE_FOOTER)

                receipt = result.dispatches[0].redacted_receipt
                serialized = json.dumps(receipt, sort_keys=True)
                assert recipient_reference_for(channel) not in serialized
                assert SUBJECT not in serialized
                assert BODY not in serialized
                assert "private_provider_data" not in serialized
                assert "private DOM" not in serialized
                assert receipt["provider"] == provider_name
                assert receipt["external_provider_called"] is True
                assert receipt["raw_provider_receipt_included"] is False

                dispatch = await session.get(
                    AutopilotDispatch,
                    result.dispatches[0].dispatch_id,
                )
                message = await session.get(
                    Message,
                    result.dispatches[0].message_id,
                )
                assert dispatch.provider_name == provider_name
                assert dispatch.status == "sent"
                assert message.provider == provider_name
                assert message.body_text.endswith(DISCLOSURE_FOOTER)
                if channel == "webform":
                    attempts = (
                        await session.execute(
                            select(WebformAttempt)
                        )
                    ).scalars().all()
                    assert len(attempts) == 1
                    assert attempts[0].status == "submitted"
                    assert (
                        attempts[0].request_payload_json[
                            "raw_form_fields_included"
                        ]
                        is False
                    )

                await session.rollback()
                replay = await execute_autopilot_run(
                    session,
                    outreach_run_id=ids["run_id"],
                    transport=transport,
                    kill_switch_enabled=lambda: False,
                )
                assert replay.dispatches[0].replayed is True
                assert len(provider_calls) == 1
                assert await _counts(session) == after
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def recipient_reference_for(channel: str) -> str:
    return WEBFORM_URL if channel == "webform" else RECIPIENT


def test_ambiguous_live_delivery_is_persisted_and_never_retried(
    monkeypatch,
) -> None:
    _set_live_dispatch_runtime(monkeypatch, channel="email")

    async def scenario() -> None:
        engine, factory = await _session_factory()
        calls = 0
        try:
            async with factory() as session:
                ids = await _seed_approved_run(session, channel="email")
                before = await _counts(session)
                await session.rollback()

                class AmbiguousEmailProvider:
                    async def send_outbound(self, **_kwargs):
                        nonlocal calls
                        calls += 1
                        raise TimeoutError("private provider detail")

                transport = SendGridExecutionTransport(
                    AmbiguousEmailProvider()
                )
                result = await execute_autopilot_run(
                    session,
                    outreach_run_id=ids["run_id"],
                    transport=transport,
                    kill_switch_enabled=lambda: False,
                )
                after = await _counts(session)

                assert result.status == "failed"
                assert result.blocked_reason == (
                    "provider_delivery_outcome_unknown"
                )
                assert len(result.dispatches) == 1
                assert result.dispatches[0].status == "delivery_unknown"
                assert calls == 1
                assert after == {
                    "dispatches": before["dispatches"] + 1,
                    "reservations": before["reservations"] + 3,
                    "conversations": before["conversations"] + 1,
                    "messages": before["messages"] + 1,
                    "deliveries": before["deliveries"],
                    "webforms": before["webforms"],
                    "notifications": before["notifications"] + 1,
                }
                receipt = result.dispatches[0].redacted_receipt
                assert receipt["failure_code"] == (
                    "provider_delivery_outcome_unknown"
                )
                assert "private provider detail" not in json.dumps(receipt)

                run = await session.get(
                    AutopilotOutreachRun,
                    ids["run_id"],
                )
                assert run.status == "failed"
                await session.rollback()
                retry = await execute_autopilot_run(
                    session,
                    outreach_run_id=ids["run_id"],
                    transport=transport,
                    kill_switch_enabled=lambda: False,
                )
                assert retry.status == "blocked"
                assert retry.blocked_reason == "outreach_run_not_staged"
                assert calls == 1
        finally:
            await engine.dispose()

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("mutation", "reason_prefix"),
    [
        ("unpaid", "activation_payment_not_paid"),
        ("digest", "approval_digest_invalid:"),
    ],
)
def test_payment_and_immutable_digest_fail_closed(
    mutation: str,
    reason_prefix: str,
) -> None:
    async def scenario() -> None:
        engine, factory = await _session_factory()
        try:
            async with factory() as session:
                ids = await _seed_approved_run(session)
                if mutation == "unpaid":
                    payment = await session.get(
                        AutopilotActivationPayment,
                        ids["payment_id"],
                    )
                    payment.status = "authorized"
                    payment.paid_at = None
                else:
                    envelope = await session.get(
                        AutopilotTargetEnvelope,
                        ids["envelope_id"],
                    )
                    envelope.subject_preview = f"{SUBJECT} changed"
                await session.commit()

                before = await _counts(session)
                await session.rollback()
                transport = StubEmailTransport()
                with pytest.raises(AutopilotDispatchBlocked) as caught:
                    await execute_autopilot_stub_dispatch(
                        session,
                        outreach_run_id=ids["run_id"],
                        target_envelope_id=ids["envelope_id"],
                        transport=transport,
                        kill_switch_enabled=lambda: False,
                    )
                after = await _counts(session)
                assert caught.value.reason_code.startswith(reason_prefix)
                assert after == before
                assert transport.sent_requests == []
        finally:
            await engine.dispose()

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("revenue_eligible", "expected_status"),
    [
        (False, "sent"),
        (True, "activation_payment_terms_mismatch"),
    ],
)
def test_internal_comp_payment_linkage_requires_exact_non_revenue_marker(
    revenue_eligible: bool,
    expected_status: str,
) -> None:
    async def scenario() -> None:
        engine, factory = await _session_factory()
        try:
            async with factory() as session:
                ids = await _seed_approved_run(session)
                buyer = await session.get(Buyer, ids["buyer_id"])
                payment = await session.get(
                    AutopilotActivationPayment,
                    ids["payment_id"],
                )
                assert buyer is not None
                assert payment is not None
                buyer.email = "qa-canary@otdzen.com"
                buyer.legal_name = "OTDZEN QA Buyer"
                payment.provider = "internal_comp"
                payment.mode = "comp"
                payment.idempotency_key = (
                    f"autopilot_internal_comp:{ids['activation_id']}:"
                    "founding-autopilot-beta-v1"
                )
                payment.metadata_json = {
                    "processed_event_ids": [],
                    "required_for_live_outreach": True,
                    "internal_comp_activation": True,
                    "internal_buyer_verified": True,
                    "reason_code": "provider_canary",
                    "revenue_eligible": revenue_eligible,
                    "payment_collected": False,
                    "cash_value_cents": 0,
                }
                payment.provider_payload_summary_json = {
                    "payment_kind": "internal_comp",
                    "external_provider_called": False,
                }
                await session.commit()
                before = await _counts(session)
                await session.rollback()
                transport = StubEmailTransport()

                if expected_status == "sent":
                    result = await execute_autopilot_stub_dispatch(
                        session,
                        outreach_run_id=ids["run_id"],
                        target_envelope_id=ids["envelope_id"],
                        transport=transport,
                        kill_switch_enabled=lambda: False,
                    )
                    assert result.status == "sent"
                    assert len(transport.sent_requests) == 1
                else:
                    with pytest.raises(AutopilotDispatchBlocked) as caught:
                        await execute_autopilot_stub_dispatch(
                            session,
                            outreach_run_id=ids["run_id"],
                            target_envelope_id=ids["envelope_id"],
                            transport=transport,
                            kill_switch_enabled=lambda: False,
                        )
                    assert caught.value.reason_code == expected_status
                    assert await _counts(session) == before
                    assert transport.sent_requests == []
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_authorization_suppression_and_kill_switch_fail_closed() -> None:
    async def scenario(mutation: str) -> None:
        engine, factory = await _session_factory()
        try:
            async with factory() as session:
                ids = await _seed_approved_run(session)
                if mutation == "authorization":
                    gate = await session.get(
                        ApprovalGate,
                        ids["authorization_gate_id"],
                    )
                    gate.status = GateStatus.REJECTED
                elif mutation == "suppression":
                    recipient_hash = __import__("hashlib").sha256(
                        RECIPIENT.encode("utf-8")
                    ).hexdigest()
                    session.add(
                        DealerSuppression(
                            suppression_key="a" * 64,
                            scope="global",
                            dealer_id=ids["dealer_id"],
                            contact_hash=recipient_hash,
                            hash_algorithm="sha256",
                            channel="email",
                            reason_code="dealer_opt_out",
                            source="test",
                            active=True,
                            starts_at=utc_now(),
                        )
                    )
                await session.commit()
                before = await _counts(session)
                await session.rollback()
                transport = StubEmailTransport()
                with pytest.raises(AutopilotDispatchBlocked) as caught:
                    await execute_autopilot_stub_dispatch(
                        session,
                        outreach_run_id=ids["run_id"],
                        target_envelope_id=ids["envelope_id"],
                        transport=transport,
                        kill_switch_enabled=(
                            (lambda: True)
                            if mutation == "kill_switch"
                            else (lambda: False)
                        ),
                    )
                assert (
                    caught.value.reason_code
                    == {
                        "authorization": "outreach_plan_not_approved",
                        "suppression": "dealer_or_contact_suppressed",
                        "kill_switch": "autopilot_global_kill_switch_enabled",
                    }[mutation]
                )
                assert await _counts(session) == before
                assert transport.sent_requests == []
        finally:
            await engine.dispose()

    asyncio.run(scenario("authorization"))
    asyncio.run(scenario("suppression"))
    asyncio.run(scenario("kill_switch"))


def test_final_dispatch_boundary_blocks_non_allowlisted_canary_recipient(
    monkeypatch,
) -> None:
    monkeypatch.setenv("OTDZEN_AUTOPILOT_INTERNAL_CANARY_ENABLED", "true")
    monkeypatch.setenv(
        "OTDZEN_AUTOPILOT_INTERNAL_CANARY_TARGETS_JSON",
        json.dumps(["owned-canary@otdzen.com"]),
    )
    monkeypatch.setenv(
        "OTDZEN_AUTOPILOT_ALLOWED_STATES",
        json.dumps(["TX"]),
    )
    monkeypatch.setenv(
        "OTDZEN_AUTOPILOT_ALLOWED_CHANNELS",
        json.dumps(["email"]),
    )

    async def scenario() -> None:
        engine, factory = await _session_factory()
        try:
            async with factory() as session:
                ids = await _seed_approved_run(session)
                await session.commit()
                before = await _counts(session)
                await session.rollback()
                transport = StubEmailTransport()

                with pytest.raises(AutopilotDispatchBlocked) as caught:
                    await execute_autopilot_stub_dispatch(
                        session,
                        outreach_run_id=ids["run_id"],
                        target_envelope_id=ids["envelope_id"],
                        transport=transport,
                        kill_switch_enabled=lambda: False,
                    )

                assert (
                    caught.value.reason_code
                    == "dispatch_recipient_not_allowlisted"
                )
                assert await _counts(session) == before
                assert transport.sent_requests == []
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_final_dispatch_boundary_matches_canary_recipient_exactly_after_normalization(
    monkeypatch,
) -> None:
    monkeypatch.setenv("OTDZEN_AUTOPILOT_INTERNAL_CANARY_ENABLED", "true")
    monkeypatch.setenv(
        "OTDZEN_AUTOPILOT_INTERNAL_CANARY_TARGETS_JSON",
        json.dumps([f"  {RECIPIENT.upper()}  "]),
    )
    monkeypatch.setenv(
        "OTDZEN_AUTOPILOT_ALLOWED_STATES",
        json.dumps([" tx "]),
    )
    monkeypatch.setenv(
        "OTDZEN_AUTOPILOT_ALLOWED_CHANNELS",
        json.dumps([" EMAIL_DRAFT_REVIEW "]),
    )

    async def scenario() -> None:
        engine, factory = await _session_factory()
        try:
            async with factory() as session:
                ids = await _seed_approved_run(session)
                await session.commit()
                transport = StubEmailTransport()

                result = await execute_autopilot_stub_dispatch(
                    session,
                    outreach_run_id=ids["run_id"],
                    target_envelope_id=ids["envelope_id"],
                    transport=transport,
                    kill_switch_enabled=lambda: False,
                )

                assert result.status == "sent"
                assert len(transport.sent_requests) == 1
                assert transport.sent_requests[0].to_address == RECIPIENT
        finally:
            await engine.dispose()

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("allowed_states", "allowed_channels", "reason"),
    [
        ([], ["email"], "dispatch_state_not_allowlisted"),
        (["CA"], ["email"], "dispatch_state_not_allowlisted"),
        (["TX"], [], "dispatch_channel_not_allowlisted"),
        (["TX"], ["webform"], "dispatch_channel_not_allowlisted"),
    ],
)
def test_final_dispatch_boundary_requires_exact_state_and_channel_allowlists(
    monkeypatch,
    allowed_states: list[str],
    allowed_channels: list[str],
    reason: str,
) -> None:
    monkeypatch.setenv("OTDZEN_AUTOPILOT_INTERNAL_CANARY_ENABLED", "true")
    monkeypatch.setenv(
        "OTDZEN_AUTOPILOT_INTERNAL_CANARY_TARGETS_JSON",
        json.dumps([RECIPIENT]),
    )
    monkeypatch.setenv(
        "OTDZEN_AUTOPILOT_ALLOWED_STATES",
        json.dumps(allowed_states),
    )
    monkeypatch.setenv(
        "OTDZEN_AUTOPILOT_ALLOWED_CHANNELS",
        json.dumps(allowed_channels),
    )

    async def scenario() -> None:
        engine, factory = await _session_factory()
        try:
            async with factory() as session:
                ids = await _seed_approved_run(session)
                before = await _counts(session)
                await session.rollback()
                transport = StubEmailTransport()

                with pytest.raises(AutopilotDispatchBlocked) as caught:
                    await execute_autopilot_stub_dispatch(
                        session,
                        outreach_run_id=ids["run_id"],
                        target_envelope_id=ids["envelope_id"],
                        transport=transport,
                        kill_switch_enabled=lambda: False,
                    )

                assert caught.value.reason_code == reason
                assert await _counts(session) == before
                assert transport.sent_requests == []
        finally:
            await engine.dispose()

    asyncio.run(scenario())


@pytest.mark.parametrize(
    ("mutation", "reason"),
    [
        ("kill_switch", "autopilot_global_kill_switch_enabled"),
        ("live_outreach", "autopilot_live_outreach_disabled"),
        ("channel_live", "autopilot_email_live_disabled"),
        ("public_gate", "autopilot_internal_canary_required"),
    ],
)
def test_final_dispatch_boundary_rechecks_live_runtime_without_resolver(
    monkeypatch,
    mutation: str,
    reason: str,
) -> None:
    _set_live_dispatch_runtime(monkeypatch, channel="email")
    if mutation == "kill_switch":
        monkeypatch.setenv(
            "OTDZEN_AUTOPILOT_GLOBAL_KILL_SWITCH",
            "true",
        )
    elif mutation == "live_outreach":
        monkeypatch.setenv(
            "OTDZEN_AUTOPILOT_LIVE_OUTREACH_ENABLED",
            "false",
        )
    elif mutation == "channel_live":
        monkeypatch.setenv("OTDZEN_AUTOPILOT_EMAIL_LIVE", "false")
    else:
        monkeypatch.setenv(
            "OTDZEN_AUTOPILOT_STRIPE_GATE_ENABLED",
            "false",
        )

    async def scenario() -> None:
        engine, factory = await _session_factory()
        provider_calls: list[dict] = []

        class NeverCalledEmailProvider:
            async def send_outbound(self, **kwargs):
                provider_calls.append(kwargs)
                raise AssertionError("provider must not be called")

        try:
            async with factory() as session:
                ids = await _seed_approved_run(session)
                before = await _counts(session)
                await session.rollback()
                transport = SendGridExecutionTransport(
                    NeverCalledEmailProvider()
                )

                with pytest.raises(AutopilotDispatchBlocked) as caught:
                    await execute_autopilot_dispatch(
                        session,
                        outreach_run_id=ids["run_id"],
                        target_envelope_id=ids["envelope_id"],
                        transport=transport,
                        # A caller-provided override may not bypass the
                        # environment kill switch for network transports.
                        kill_switch_enabled=lambda: False,
                    )

                assert caught.value.reason_code == reason
                assert await _counts(session) == before
                assert provider_calls == []
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_dealer_daily_cap_is_reserved_concurrency_safely() -> None:
    async def scenario() -> None:
        engine, factory = await _session_factory()
        try:
            async with factory() as session:
                ids = await _seed_approved_run(session)
                today = utc_now().date()
                bucket = AutopilotDispatchCapBucket(
                    bucket_date=today,
                    scope="dealer",
                    bucket_key=str(ids["dealer_id"]),
                    dealer_id=ids["dealer_id"],
                    limit_value=AUTOPILOT_DEALER_DAILY_CAP,
                )
                session.add(bucket)
                await session.flush()
                for slot in range(1, AUTOPILOT_DEALER_DAILY_CAP + 1):
                    dispatch = AutopilotDispatch(
                        buyer_id=ids["buyer_id"],
                        vehicle_request_id=ids["vehicle_request_id"],
                        outreach_run_id=ids["run_id"] + slot,
                        target_envelope_id=ids["envelope_id"] + slot,
                        approval_digest_id=ids["approval_digest_id"],
                        approval_gate_id=ids["authorization_gate_id"],
                        dealer_id=ids["dealer_id"],
                        payment_source_type="autopilot_activation_payment",
                        activation_payment_id=ids["payment_id"],
                        channel="email",
                        status="sent",
                        idempotency_key=f"prior-dealer-send-{slot}",
                        attempt_count=1,
                        claimed_at=utc_now(),
                        sent_at=utc_now(),
                    )
                    session.add(dispatch)
                    await session.flush()
                    session.add(
                        AutopilotDispatchCapReservation(
                            dispatch_id=dispatch.id,
                            cap_bucket_id=bucket.id,
                            scope="dealer",
                            slot_number=slot,
                        )
                    )
                await session.commit()
                before = await _counts(session)
                await session.rollback()
                transport = StubEmailTransport()
                with pytest.raises(AutopilotDispatchBlocked) as caught:
                    await execute_autopilot_stub_dispatch(
                        session,
                        outreach_run_id=ids["run_id"],
                        target_envelope_id=ids["envelope_id"],
                        transport=transport,
                        kill_switch_enabled=lambda: False,
                    )
                assert (
                    caught.value.reason_code
                    == "dispatch_dealer_daily_cap_reached"
                )
                assert await _counts(session) == before
                assert transport.sent_requests == []
        finally:
            await engine.dispose()

    asyncio.run(scenario())
