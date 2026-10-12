from __future__ import annotations

import argparse
import asyncio
import hashlib
import hmac
import json
import os
import time
from unittest.mock import patch
from dataclasses import dataclass
from typing import Any

from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from packages.core.enums import FinanceMode, QuoteStatus, RequestStatus
from packages.db.database import Base, get_db
from packages.db.models import (
    ApprovalGate,
    AuditEvent,
    AutopilotActivationRequest,
    AutopilotActivationPayment,
    AutopilotApprovalDigest,
    AutopilotDealerTarget,
    AutopilotDealerTargetSet,
    AutopilotDispatch,
    AutopilotDispatchCapBucket,
    AutopilotDispatchCapReservation,
    AutopilotLaunchEligibilityRule,
    AutopilotTargetEnvelope,
    AutopilotTargetEnvelopeSet,
    Buyer,
    Conversation,
    Dealer,
    DealerContactPoint,
    EmailDeliveryEvent,
    Message,
    ProductEvent,
    Quote,
    VehicleRequest,
)
from services.api.main import app
from services.api.security import reset_rate_limit_store
from packages.core.time import utc_now
from services.pilot.contract import contract, digest
from services.orchestrator.autopilot_dispatch_executor import (
    StubEmailTransport,
    execute_autopilot_stub_run,
)


DEFAULT_SCENARIOS: tuple[str, ...] = (
    "paid_plan_approval_dispatch",
    "approved_plan_drift_blocks_dispatch",
)

API_CHAIN_COVERAGE: tuple[str, ...] = (
    "pay",
    "review_outreach_plan",
    "approve_outreach_plan",
    "stub_dispatch",
)

EXPECTED_DISPATCH_DELTA = {
    "dispatches": 1,
    "cap_buckets": 3,
    "cap_reservations": 3,
    "conversations": 1,
    "messages": 1,
    "delivery_events": 1,
}


class AutopilotApiFlowStep(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    status_code: int
    passed: bool
    response_status: str | None = None
    audit_event_delta: int = 0
    product_event_delta: int = 0
    outbound_delta: dict[str, int] = Field(default_factory=dict)
    external_provider_called: bool = False
    notes: list[str] = Field(default_factory=list)


class AutopilotApiFlowScenarioResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    passed: bool
    activation_request_id: int | None = None
    outreach_run_id: int | None = None
    approval_gate_id: int | None = None
    approval_digest_count: int = 0
    plan_status: str | None = None
    dispatch_status: str | None = None
    dispatch_block_reason: str | None = None
    exact_dispatch_delta: dict[str, int] = Field(default_factory=dict)
    operator_ceremony_calls: int = 0
    external_provider_called: bool = False
    failures: list[str] = Field(default_factory=list)
    steps: list[AutopilotApiFlowStep] = Field(default_factory=list)


class AutopilotApiFlowReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    passed: bool
    scenario_count: int
    api_chain_coverage: list[str]
    exact_dispatch_delta_correctness: float
    digest_drift_block_correctness: float
    no_external_provider_call_correctness: float
    scenarios: list[AutopilotApiFlowScenarioResult]


@dataclass
class _FlowContext:
    client: TestClient
    session_factory: async_sessionmaker[AsyncSession]


def _buyer_headers(buyer_id: int = 1) -> dict[str, str]:
    return {
        "x-otdzen-internal-key": "topsecret",
        "x-otdzen-buyer-id": str(buyer_id),
        "x-otdzen-buyer-email": f"buyer{buyer_id}@example.com",
        "x-otdzen-buyer-name": f"Buyer {buyer_id}",
    }


async def _seed_ready_context(session: AsyncSession) -> None:
    session.add_all(
        [
            Buyer(
                id=1,
                email="buyer1@example.com",
                legal_name="Buyer One",
                home_state="TX",
                active=True,
            ),
            Dealer(
                id=1,
                rooftop_name="Austin Toyota",
                group_name="Austin Toyota Group",
                state="TX",
                city="Austin",
                franchise_brand="Toyota",
                primary_domain="austintoyota.example",
                contact_email="sales@austintoyota.example",
                response_score=0.8,
                active=True,
            ),
            DealerContactPoint(
                dealer_id=1, channel="email", contact_value="sales@austintoyota.example",
                is_active=True, last_verified_at=utc_now(), discovery_source="dealer_website",
                metadata_json={"source_url": "https://austintoyota.example/contact"},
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
                walk_away_otd=42500,
                finance_mode=FinanceMode.CASH,
                radius_miles=100,
                status=RequestStatus.AWAITING_QUOTES,
            ),
            AutopilotLaunchEligibilityRule(
                id=1,
                state_code="TX",
                channel="email_draft_review",
                status="eligible",
                disclosure_version="email-v1",
                reason="Email outreach is eligible for the stub flow.",
                source="autopilot-api-flow-evaluation",
                active=True,
            ),
        ]
    )
    await session.flush()
    session.add(
        Quote(
            id=1,
            buyer_id=1,
            vehicle_request_id=1,
            dealer_id=1,
            source_type="upload",
            vehicle_price=40500,
            dealer_discount=2500,
            manufacturer_incentives=0,
            clean_selling_price=40500,
            conditional_rebates_total=0,
            dealer_addons_total=0,
            doc_fee=225,
            tax=2450,
            registration=125,
            other_fees_total=0,
            out_the_door_total=43300,
            clean_out_the_door_total=43300,
            comparable_score=0.9,
            parse_confidence=0.91,
            status=QuoteStatus.VERIFIED,
        )
    )
    await session.flush()


async def _count(session: AsyncSession, model: type) -> int:
    return int((await session.execute(select(func.count(model.id)))).scalar_one())


async def _event_counts(session: AsyncSession) -> tuple[int, int]:
    return await _count(session, AuditEvent), await _count(session, ProductEvent)


async def _dispatch_counts(session: AsyncSession) -> dict[str, int]:
    models = {
        "dispatches": AutopilotDispatch,
        "cap_buckets": AutopilotDispatchCapBucket,
        "cap_reservations": AutopilotDispatchCapReservation,
        "conversations": Conversation,
        "messages": Message,
        "delivery_events": EmailDeliveryEvent,
    }
    return {name: await _count(session, model) for name, model in models.items()}


def _delta(before: dict[str, int], after: dict[str, int]) -> dict[str, int]:
    return {
        key: int(after.get(key, 0)) - int(before.get(key, 0))
        for key in sorted(set(before) | set(after))
    }


def _payload_has_true(payload: Any, key: str) -> bool:
    if isinstance(payload, dict):
        if payload.get(key) is True:
            return True
        return any(_payload_has_true(value, key) for value in payload.values())
    if isinstance(payload, list):
        return any(_payload_has_true(value, key) for value in payload)
    return False


def _signed_webhook_headers(body: bytes, secret: str) -> dict[str, str]:
    timestamp = int(time.time())
    signature = hmac.new(
        secret.encode("utf-8"),
        f"{timestamp}.".encode("utf-8") + body,
        hashlib.sha256,
    ).hexdigest()
    return {
        "content-type": "application/json",
        "Stripe-Signature": f"t={timestamp},v1={signature}",
    }


def _step(
    *,
    name: str,
    response,
    before_events: tuple[int, int],
    after_events: tuple[int, int],
    before_outbound: dict[str, int],
    after_outbound: dict[str, int],
    expected_status_code: int = 200,
    response_status: str | None = None,
    require_events: bool = True,
    expected_outbound_delta: dict[str, int] | None = None,
) -> AutopilotApiFlowStep:
    audit_delta = after_events[0] - before_events[0]
    product_delta = after_events[1] - before_events[1]
    outbound_delta = _delta(before_outbound, after_outbound)
    expected_delta = expected_outbound_delta or {
        key: 0 for key in outbound_delta
    }
    notes: list[str] = []
    if response.status_code != expected_status_code:
        notes.append(
            f"expected HTTP {expected_status_code}, got {response.status_code}"
        )
    if require_events and audit_delta < 1:
        notes.append("collapsed step did not preserve an audit event")
    if require_events and product_delta < 1:
        notes.append("collapsed step did not preserve a product event")
    if outbound_delta != expected_delta:
        notes.append(
            f"expected outbound delta {expected_delta}, got {outbound_delta}"
        )
    external_provider_called = _payload_has_true(
        response.json() if response.content else {},
        "external_provider_called",
    )
    if external_provider_called:
        notes.append("step reported an external provider call")
    return AutopilotApiFlowStep(
        name=name,
        status_code=response.status_code,
        passed=not notes,
        response_status=response_status,
        audit_event_delta=audit_delta,
        product_event_delta=product_delta,
        outbound_delta=outbound_delta,
        external_provider_called=external_provider_called,
        notes=notes,
    )


async def _snapshot(
    session_factory: async_sessionmaker[AsyncSession],
) -> tuple[tuple[int, int], dict[str, int]]:
    async with session_factory() as session:
        return await _event_counts(session), await _dispatch_counts(session)


async def _pay(ctx: _FlowContext) -> tuple[int, AutopilotApiFlowStep]:
    before_events, before_outbound = await _snapshot(ctx.session_factory)
    activation_response = ctx.client.post(
        "/api/vehicle-requests/1/request-autopilot",
        headers=_buyer_headers(),
    )
    if activation_response.status_code != 200:
        after_events, after_outbound = await _snapshot(ctx.session_factory)
        return 0, _step(
            name="pay",
            response=activation_response,
            before_events=before_events,
            after_events=after_events,
            before_outbound=before_outbound,
            after_outbound=after_outbound,
        )
    activation_id = int(
        activation_response.json()["activation"]["id"]
    )
    accepted = ctx.client.post("/api/pilot/requests/1/accept", headers=_buyer_headers(),
        json={"purchase_within_days": 30, "new_vehicle": True, "contract_sha256": digest(contract())})
    if accepted.status_code != 200:
        after_events, after_outbound = await _snapshot(ctx.session_factory)
        return activation_id, _step(name="pay", response=accepted, before_events=before_events,
            after_events=after_events, before_outbound=before_outbound, after_outbound=after_outbound)
    checkout_response = ctx.client.post(
        "/api/vehicle-requests/1/autopilot-payment-gate/checkout",
        headers=_buyer_headers(),
        json={},
    )
    if checkout_response.status_code != 200:
        after_events, after_outbound = await _snapshot(ctx.session_factory)
        return activation_id, _step(
            name="pay",
            response=checkout_response,
            before_events=before_events,
            after_events=after_events,
            before_outbound=before_outbound,
            after_outbound=after_outbound,
        )

    async with ctx.session_factory() as session:
        payment = (
            await session.execute(
                select(AutopilotActivationPayment).where(
                    AutopilotActivationPayment.activation_request_id
                    == activation_id
                )
            )
        ).scalar_one()
        event = {
            "id": f"evt_autopilot_flow_paid_{activation_id}",
            "type": "payment_intent.succeeded",
            "livemode": False,
            "data": {
                "object": {
                    "object": "payment_intent",
                    "id": payment.payment_intent_id,
                    "status": "succeeded",
                    "amount": payment.amount_cents,
                    "amount_received": payment.amount_cents,
                    "currency": payment.currency,
                    "metadata": {
                        "activation_payment_id": str(payment.id),
                        "activation_request_id": str(
                            payment.activation_request_id
                        ),
                        "vehicle_request_id": str(payment.vehicle_request_id),
                        "buyer_id": str(payment.buyer_id),
                        "beta_policy_version": payment.beta_policy_version,
                    },
                }
            },
        }
    body = json.dumps(event, separators=(",", ":")).encode("utf-8")
    webhook_response = ctx.client.post(
        "/api/webhooks/stripe/autopilot-activation",
        content=body,
        headers=_signed_webhook_headers(body, "whsec_autopilot_flow"),
    )
    after_events, after_outbound = await _snapshot(ctx.session_factory)
    response_status = None
    if webhook_response.status_code == 200:
        response_status = (
            webhook_response.json().get("payment_gate") or {}
        ).get("status")
    return activation_id, _step(
        name="pay",
        response=webhook_response,
        before_events=before_events,
        after_events=after_events,
        before_outbound=before_outbound,
        after_outbound=after_outbound,
        response_status=response_status,
    )


async def _review(
    ctx: _FlowContext,
) -> tuple[dict[str, Any], AutopilotApiFlowStep]:
    before_events, before_outbound = await _snapshot(ctx.session_factory)
    response = ctx.client.get(
        "/api/vehicle-requests/1/autopilot-outreach-plan",
        headers=_buyer_headers(),
    )
    after_events, after_outbound = await _snapshot(ctx.session_factory)
    payload = response.json() if response.status_code == 200 else {}
    step = _step(
        name="review_outreach_plan",
        response=response,
        before_events=before_events,
        after_events=after_events,
        before_outbound=before_outbound,
        after_outbound=after_outbound,
        response_status=payload.get("plan_status"),
    )
    if response.status_code == 200:
        if payload.get("plan_status") != "pending_approval":
            step.notes.append("paid plan is not pending one buyer approval")
        if payload.get("dealer_count") != 1 or len(
            payload.get("dealers") or []
        ) != 1:
            step.notes.append("review does not contain the exact dealer list")
        dealer = (payload.get("dealers") or [{}])[0]
        if not all(
            str(dealer.get(field) or "").strip()
            for field in ("dealer_name", "recipient", "subject", "body")
        ):
            step.notes.append("review omits the exact first email")
        if payload.get("target_otd") != 41000:
            step.notes.append("review omits the target out-the-door price")
        if payload.get("walk_away_otd") != 42500:
            step.notes.append("review omits the walk-away out-the-door price")
    step.passed = not step.notes
    return payload, step


async def _approve(
    ctx: _FlowContext,
    *,
    expect_dispatch: bool,
) -> tuple[dict[str, Any], AutopilotApiFlowStep]:
    before_events, before_outbound = await _snapshot(ctx.session_factory)
    response = ctx.client.post(
        "/api/vehicle-requests/1/autopilot-outreach-plan/approve",
        headers=_buyer_headers(),
    )
    after_events, after_outbound = await _snapshot(ctx.session_factory)
    payload = response.json() if response.status_code == 200 else {}
    step = _step(
        name="approve_outreach_plan",
        response=response,
        before_events=before_events,
        after_events=after_events,
        before_outbound=before_outbound,
        after_outbound=after_outbound,
        response_status=payload.get("plan_status"),
        expected_outbound_delta=(
            EXPECTED_DISPATCH_DELTA
            if expect_dispatch
            else {key: 0 for key in before_outbound}
        ),
    )
    if response.status_code == 200:
        if payload.get("plan_status") != "approved":
            step.notes.append("single approval did not approve the outreach plan")
        if payload.get("approval_gate_status") != "approved":
            step.notes.append("single approval did not resolve the ApprovalGate")
        if not payload.get("approval_gate_id"):
            step.notes.append("single approval did not return an ApprovalGate")
        if expect_dispatch:
            if payload.get("dispatch_status") != "sent":
                step.notes.append(
                    "single approval did not start the stub dispatch"
                )
            if payload.get("dispatch_count") != 1:
                step.notes.append(
                    "single approval did not return exactly one dispatch"
                )
            if payload.get("queued_for_dispatch") is not False:
                step.notes.append(
                    "synchronous stub dispatch was unexpectedly left queued"
                )
        elif payload.get("dispatch_count") != 0:
            step.notes.append("disabled stub dispatch unexpectedly sent")
    step.passed = not step.notes
    return payload, step


async def _dispatch(
    ctx: _FlowContext,
    *,
    run_id: int,
    approval_payload: dict[str, Any],
    approval_step: AutopilotApiFlowStep,
    mutate_after_approval: bool,
) -> tuple[dict[str, Any], AutopilotApiFlowStep]:
    if not mutate_after_approval:
        notes: list[str] = []
        if approval_payload.get("dispatch_status") != "sent":
            notes.append("buyer approval did not start stub dispatch")
        if approval_payload.get("dispatch_count") != 1:
            notes.append("buyer approval did not create exactly one dispatch")
        if approval_payload.get("network_delivery") is not False:
            notes.append("stub dispatch reported network delivery")
        if approval_payload.get("external_provider_called") is not False:
            notes.append("stub dispatch reported an external provider call")
        if approval_step.outbound_delta != EXPECTED_DISPATCH_DELTA:
            notes.append(
                "buyer approval did not produce the exact dispatch delta"
            )
        return approval_payload, AutopilotApiFlowStep(
            name="stub_dispatch",
            status_code=200,
            passed=not notes,
            response_status=approval_payload.get("dispatch_status"),
            audit_event_delta=approval_step.audit_event_delta,
            product_event_delta=approval_step.product_event_delta,
            outbound_delta=approval_step.outbound_delta,
            external_provider_called=False,
            notes=notes,
        )

    before_events, before_outbound = await _snapshot(ctx.session_factory)
    async with ctx.session_factory() as session:
        result = await execute_autopilot_stub_run(
            session,
            outreach_run_id=run_id,
            transport=StubEmailTransport(),
        )
    after_events, after_outbound = await _snapshot(ctx.session_factory)
    outbound_delta = _delta(before_outbound, after_outbound)
    detail = str(result.blocked_reason or "")
    notes = []
    if result.status != "blocked":
        notes.append("changed plan was not blocked")
    if (
        "approval_digest_invalid" not in detail
        or "approval_digest_mismatch" not in detail
    ):
        notes.append(
            "changed plan was not blocked by approval digest mismatch"
        )
    expected_zero = {key: 0 for key in before_outbound}
    if outbound_delta != expected_zero:
        notes.append(
            f"changed plan created outbound records: {outbound_delta}"
        )
    payload = {
        "status": result.status,
        "detail": detail,
        "transport": "stub",
        "network_delivery": False,
        "external_provider_called": False,
    }
    return payload, AutopilotApiFlowStep(
        name="stub_dispatch",
        status_code=409,
        passed=not notes,
        response_status=detail,
        audit_event_delta=after_events[0] - before_events[0],
        product_event_delta=after_events[1] - before_events[1],
        outbound_delta=outbound_delta,
        external_provider_called=False,
        notes=notes,
    )


async def _run_scenario(
    ctx: _FlowContext,
    *,
    name: str,
    mutate_after_approval: bool,
) -> AutopilotApiFlowScenarioResult:
    steps: list[AutopilotApiFlowStep] = []
    activation_id, pay_step = await _pay(ctx)
    steps.append(pay_step)
    review_payload, review_step = await _review(ctx)
    steps.append(review_step)
    if mutate_after_approval:
        os.environ["OTDZEN_AUTOPILOT_STUB_DISPATCH_ENABLED"] = "false"
    approval_payload, approval_step = await _approve(
        ctx,
        expect_dispatch=not mutate_after_approval,
    )
    steps.append(approval_step)

    run_id = int(
        approval_payload.get("outreach_run_id")
        or review_payload.get("outreach_run_id")
        or 0
    )
    if mutate_after_approval and run_id:
        async with ctx.session_factory() as session:
            envelope = (
                await session.execute(
                    select(AutopilotTargetEnvelope)
                    .join(
                        AutopilotTargetEnvelopeSet,
                        AutopilotTargetEnvelopeSet.id
                        == AutopilotTargetEnvelope.envelope_set_id,
                    )
                    .where(
                        AutopilotTargetEnvelopeSet.outreach_run_id == run_id
                    )
                )
            ).scalar_one()
            envelope.body_preview = (
                f"{envelope.body_preview}\nMaterial plan edit after approval."
            )
            await session.commit()

    dispatch_payload, dispatch_step = await _dispatch(
        ctx,
        run_id=run_id,
        approval_payload=approval_payload,
        approval_step=approval_step,
        mutate_after_approval=mutate_after_approval,
    )
    steps.append(dispatch_step)

    async with ctx.session_factory() as session:
        digest_count = await _count(session, AutopilotApprovalDigest)
        gate_count = await _count(session, ApprovalGate)
        target_set_count = await _count(session, AutopilotDealerTargetSet)
        target_count = await _count(session, AutopilotDealerTarget)
        envelope_set_count = await _count(session, AutopilotTargetEnvelopeSet)
        envelope_count = await _count(session, AutopilotTargetEnvelope)
        activation = await session.get(AutopilotActivationRequest, activation_id)

    failures = [
        f"{step.name}: {note}"
        for step in steps
        for note in step.notes
    ]
    if digest_count != 1:
        failures.append(f"expected one immutable approval digest, got {digest_count}")
    if gate_count != 1:
        failures.append(f"expected one buyer ApprovalGate, got {gate_count}")
    if (target_set_count, target_count, envelope_set_count, envelope_count) != (
        1,
        1,
        1,
        1,
    ):
        failures.append(
            "paid activation did not auto-build exactly one target set and envelope"
        )
    activation_plan = (
        activation.kickoff_plan_json
        if activation is not None
        and isinstance(activation.kickoff_plan_json, dict)
        else {}
    )
    staged_run = activation_plan.get("staged_outreach_run")
    if (
        not isinstance(staged_run, dict)
        or int(staged_run.get("id") or 0) != run_id
    ):
        failures.append(
            "auto-built run is not visible to the operator monitor snapshot"
        )

    dispatch_detail = (
        str(dispatch_payload.get("detail") or "")
        if mutate_after_approval
        else None
    )
    return AutopilotApiFlowScenarioResult(
        name=name,
        passed=not failures,
        activation_request_id=activation_id or None,
        outreach_run_id=run_id or None,
        approval_gate_id=approval_payload.get("approval_gate_id"),
        approval_digest_count=digest_count,
        plan_status=approval_payload.get("plan_status"),
        dispatch_status=(
            dispatch_payload.get("dispatch_status")
            if not mutate_after_approval
            else "blocked"
        ),
        dispatch_block_reason=dispatch_detail,
        exact_dispatch_delta=dispatch_step.outbound_delta,
        operator_ceremony_calls=0,
        external_provider_called=any(
            step.external_provider_called for step in steps
        ),
        failures=failures,
        steps=steps,
    )


async def _with_context(
    *,
    name: str,
    mutate_after_approval: bool,
) -> AutopilotApiFlowScenarioResult:
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)
    env_keys = {
        "OTDZEN_API_INTERNAL_KEY": "topsecret",
        "OTDZEN_AUTOPILOT_STRIPE_GATE_ENABLED": "true",
        "OTDZEN_AUTOPILOT_STRIPE_MODE": "mock",
        "OTDZEN_STRIPE_WEBHOOK_SECRET": "whsec_autopilot_flow",
        "OTDZEN_AUTOPILOT_STUB_DISPATCH_ENABLED": "true",
        "OTDZEN_AUTOPILOT_GLOBAL_KILL_SWITCH": "false",
        "OTDZEN_AUTOPILOT_LIVE_OUTREACH_ENABLED": "false",
    }
    previous = {key: os.environ.get(key) for key in env_keys}

    async def override_db():
        async with session_factory() as session:
            yield session

    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        async with session_factory() as session:
            await _seed_ready_context(session)
            await session.commit()
        for key, value in env_keys.items():
            os.environ[key] = value
        reset_rate_limit_store()
        app.dependency_overrides[get_db] = override_db
        async def pilot_launch_ready(_db):
            return []

        with patch("services.pilot.lifecycle.launch_blockers", new=pilot_launch_ready):
            return await _run_scenario(
                _FlowContext(
                    client=TestClient(app, base_url="https://api.otdzen.app"),
                    session_factory=session_factory,
                ), name=name, mutate_after_approval=mutate_after_approval,
            )
    except Exception as exc:  # pragma: no cover - serialized evaluator failure.
        return AutopilotApiFlowScenarioResult(
            name=name,
            passed=False,
            failures=[
                f"scenario_exception: {type(exc).__name__}: {exc}"
            ],
        )
    finally:
        app.dependency_overrides.clear()
        reset_rate_limit_store()
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        await engine.dispose()


async def evaluate_autopilot_api_flow(
    scenarios: list[str] | None = None,
) -> AutopilotApiFlowReport:
    selected = scenarios or list(DEFAULT_SCENARIOS)
    unknown = [name for name in selected if name not in DEFAULT_SCENARIOS]
    if unknown:
        raise ValueError(f"Unknown Autopilot API flow scenario: {unknown[0]}")

    results = [
        await _with_context(
            name=name,
            mutate_after_approval=(
                name == "approved_plan_drift_blocks_dispatch"
            ),
        )
        for name in selected
    ]
    count = len(results) or 1
    exact_delta_passes = sum(
        1
        for result in results
        if (
            result.name != "paid_plan_approval_dispatch"
            or result.exact_dispatch_delta == EXPECTED_DISPATCH_DELTA
        )
    )
    drift_passes = sum(
        1
        for result in results
        if (
            result.name != "approved_plan_drift_blocks_dispatch"
            or (
                result.dispatch_status == "blocked"
                and result.exact_dispatch_delta
                == {key: 0 for key in EXPECTED_DISPATCH_DELTA}
                and "approval_digest_mismatch"
                in str(result.dispatch_block_reason or "")
            )
        )
    )
    return AutopilotApiFlowReport(
        passed=all(result.passed for result in results),
        scenario_count=len(results),
        api_chain_coverage=list(API_CHAIN_COVERAGE),
        exact_dispatch_delta_correctness=round(
            exact_delta_passes / count,
            4,
        ),
        digest_drift_block_correctness=round(drift_passes / count, 4),
        no_external_provider_call_correctness=round(
            sum(
                1 for result in results if not result.external_provider_called
            )
            / count,
            4,
        ),
        scenarios=results,
    )


def main() -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Evaluate the paid Autopilot one-approval API flow on stub transport."
        )
    )
    parser.add_argument(
        "--scenario",
        action="append",
        dest="scenarios",
        choices=DEFAULT_SCENARIOS,
    )
    args = parser.parse_args()
    report = asyncio.run(evaluate_autopilot_api_flow(args.scenarios))
    print(json.dumps(report.model_dump(mode="json"), indent=2, sort_keys=True))
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
