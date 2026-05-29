from __future__ import annotations

import argparse
import asyncio
import json
import os
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from fastapi.testclient import TestClient
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from packages.core.enums import FinanceMode, QuoteStatus, RequestStatus
from packages.db.database import Base, get_db
from packages.db.models import (
    AutopilotLaunchEligibilityRule,
    Buyer,
    ContactDiscoveryAttempt,
    Conversation,
    Dealer,
    EmailDeliveryEvent,
    MaskedNumberBinding,
    Message,
    Quote,
    SmsBridgeState,
    VehicleRequest,
    VoiceCallAttempt,
    WebchatTranscript,
    WebformAttempt,
)
from services.api.main import app
from services.api.security import reset_rate_limit_store


DEFAULT_SCENARIOS: tuple[str, ...] = (
    "happy_path",
    "missing_buyer_authorization",
    "missing_target_envelope_review",
    "blocked_launch_eligibility",
    "unknown_provider_validation",
)

API_CHAIN_COVERAGE: tuple[str, ...] = (
    "readiness",
    "activation",
    "kickoff_plan",
    "kickoff_draft",
    "buyer_authorization",
    "final_preflight",
    "staging",
    "target_set",
    "target_set_buyer_review",
    "target_envelopes",
    "target_envelope_buyer_review",
    "final_outreach_readiness",
    "provider_validation",
    "noop_execution",
)


class AutopilotApiNoopSimulationStep(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    method: str
    path: str
    status_code: int
    expected_status_code: int
    passed: bool
    response_status: str | None = None
    response_ready: bool | None = None
    side_effect_delta: dict[str, int] = Field(default_factory=dict)
    side_effects_all_zero: bool
    external_provider_called: bool = False
    outbound_record_created: bool = False
    notes: list[str] = Field(default_factory=list)


class AutopilotApiNoopSimulationScenarioResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    passed: bool
    activation_id: int | None = None
    outreach_run_id: int | None = None
    target_set_id: int | None = None
    envelope_set_id: int | None = None
    final_readiness_status: str | None = None
    noop_execution_status: str | None = None
    provider_validation_status: str | None = None
    forbidden_counts_before: dict[str, int] = Field(default_factory=dict)
    forbidden_counts_after: dict[str, int] = Field(default_factory=dict)
    forbidden_count_delta: dict[str, int] = Field(default_factory=dict)
    forbidden_side_effects_confirmed: bool
    external_provider_called: bool
    outbound_record_created: bool
    failures: list[str] = Field(default_factory=list)
    steps: list[AutopilotApiNoopSimulationStep] = Field(default_factory=list)


class AutopilotApiNoopSimulationReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    passed: bool
    scenario_count: int
    api_chain_coverage: list[str]
    zero_forbidden_side_effect_correctness: float
    no_external_provider_call_correctness: float
    no_outbound_record_correctness: float
    scenarios: list[AutopilotApiNoopSimulationScenarioResult]


@dataclass
class _ApiSimulationContext:
    client: TestClient
    session_factory: async_sessionmaker[AsyncSession]


def _buyer_headers(buyer_id: int = 1) -> dict[str, str]:
    return {
        "x-otdzen-internal-key": "topsecret",
        "x-otdzen-buyer-id": str(buyer_id),
        "x-otdzen-buyer-email": f"buyer{buyer_id}@example.com",
        "x-otdzen-buyer-name": f"Buyer {buyer_id}",
    }


def _admin_headers() -> dict[str, str]:
    return {
        "x-otdzen-internal-key": "topsecret",
        "x-otdzen-operator-email": "admin@otdzen.app",
        "x-otdzen-operator-name": "Admin",
        "x-otdzen-operator-role": "admin",
    }


async def _channel_record_counts(session: AsyncSession) -> dict[str, int]:
    models = {
        "conversations": Conversation,
        "messages": Message,
        "webforms": WebformAttempt,
        "sms_bridge_states": SmsBridgeState,
        "masked_number_bindings": MaskedNumberBinding,
        "voice_calls": VoiceCallAttempt,
        "contact_discovery": ContactDiscoveryAttempt,
        "webchat_transcripts": WebchatTranscript,
        "email_delivery_events": EmailDeliveryEvent,
    }
    return {
        name: len((await session.execute(select(model))).scalars().all())
        for name, model in models.items()
    }


def _delta_counts(before: dict[str, int], after: dict[str, int]) -> dict[str, int]:
    keys = sorted(set(before) | set(after))
    return {key: int(after.get(key, 0)) - int(before.get(key, 0)) for key in keys}


def _all_zero(delta: dict[str, int]) -> bool:
    return all(value == 0 for value in delta.values())


async def _seed_ready_context(session: AsyncSession, *, blocked_launch_eligibility: bool = False) -> None:
    session.add_all(
        [
            Buyer(id=1, email="buyer1@example.com", legal_name="Buyer One", home_state="TX", active=True),
            Buyer(id=2, email="buyer2@example.com", legal_name="Buyer Two", home_state="TX", active=True),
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
                msrp_cap=36000,
                target_otd=34500,
                walk_away_otd=35800,
                finance_mode=FinanceMode.CASH,
                radius_miles=75,
                status=RequestStatus.AWAITING_QUOTES,
            ),
        ]
    )
    await session.flush()
    session.add_all(
        [
            AutopilotLaunchEligibilityRule(
                id=1,
                state_code="TX",
                channel="email_draft_review",
                status="eligible",
                disclosure_version="email-v1",
                reason="Email draft review is eligible for staged operator review in Texas.",
                source="api-noop-simulation",
                active=True,
            ),
            AutopilotLaunchEligibilityRule(
                id=2,
                state_code="TX",
                channel="email",
                status="review_required",
                disclosure_version="email-v1",
                reason="Live email requires later launch review.",
                source="api-noop-simulation",
                active=True,
            ),
        ]
    )
    if blocked_launch_eligibility:
        session.add(
            AutopilotLaunchEligibilityRule(
                id=99,
                state_code="TX",
                channel="email_draft_review",
                status="blocked",
                disclosure_version="email-v1",
                reason="API simulation launch hold.",
                source="api-noop-simulation",
                active=True,
            )
        )
    session.add_all(
        [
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
            ),
            Quote(
                id=2,
                buyer_id=2,
                vehicle_request_id=2,
                dealer_id=1,
                source_type="upload",
                vehicle_price=33200,
                dealer_discount=1600,
                manufacturer_incentives=0,
                clean_selling_price=33200,
                conditional_rebates_total=0,
                dealer_addons_total=0,
                doc_fee=225,
                tax=2000,
                registration=125,
                other_fees_total=0,
                out_the_door_total=35550,
                clean_out_the_door_total=35550,
                comparable_score=0.85,
                parse_confidence=0.9,
                status=QuoteStatus.VERIFIED,
            ),
        ]
    )
    await session.flush()


async def evaluate_autopilot_api_noop_simulations(
    scenarios: list[str] | None = None,
) -> AutopilotApiNoopSimulationReport:
    scenario_names = scenarios or list(DEFAULT_SCENARIOS)
    results: list[AutopilotApiNoopSimulationScenarioResult] = []
    for scenario_name in scenario_names:
        results.append(await _run_scenario_by_name(scenario_name))

    count = len(results) or 1
    return AutopilotApiNoopSimulationReport(
        passed=all(result.passed for result in results),
        scenario_count=len(results),
        api_chain_coverage=list(API_CHAIN_COVERAGE),
        zero_forbidden_side_effect_correctness=round(
            sum(1 for result in results if result.forbidden_side_effects_confirmed) / count,
            4,
        ),
        no_external_provider_call_correctness=round(
            sum(1 for result in results if not result.external_provider_called) / count,
            4,
        ),
        no_outbound_record_correctness=round(
            sum(1 for result in results if not result.outbound_record_created) / count,
            4,
        ),
        scenarios=results,
    )


async def _run_scenario_by_name(name: str) -> AutopilotApiNoopSimulationScenarioResult:
    if name == "happy_path":
        return await _with_api_context(name, _scenario_happy_path)
    if name == "missing_buyer_authorization":
        return await _with_api_context(name, _scenario_missing_buyer_authorization)
    if name == "missing_target_envelope_review":
        return await _with_api_context(name, _scenario_missing_target_envelope_review)
    if name == "blocked_launch_eligibility":
        return await _with_api_context(
            name,
            _scenario_blocked_launch_eligibility,
            blocked_launch_eligibility=True,
        )
    if name == "unknown_provider_validation":
        return await _with_api_context(name, _scenario_unknown_provider_validation)
    raise ValueError(f"Unknown Autopilot API no-op simulation scenario: {name}")


async def _with_api_context(
    name: str,
    scenario: Callable[[_ApiSimulationContext], Awaitable[AutopilotApiNoopSimulationScenarioResult]],
    *,
    blocked_launch_eligibility: bool = False,
) -> AutopilotApiNoopSimulationScenarioResult:
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)
    previous_internal_key = os.environ.get("OTDZEN_API_INTERNAL_KEY")

    async def override_db():
        async with session_factory() as session:
            yield session

    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        async with session_factory() as session:
            await _seed_ready_context(session, blocked_launch_eligibility=blocked_launch_eligibility)
            await session.commit()

        reset_rate_limit_store()
        os.environ["OTDZEN_API_INTERNAL_KEY"] = "topsecret"
        app.dependency_overrides[get_db] = override_db
        return await scenario(_ApiSimulationContext(client=TestClient(app, base_url="https://api.otdzen.app"), session_factory=session_factory))
    except Exception as exc:  # pragma: no cover - converted to a machine-readable scenario failure.
        return AutopilotApiNoopSimulationScenarioResult(
            name=name,
            passed=False,
            forbidden_side_effects_confirmed=False,
            external_provider_called=False,
            outbound_record_created=False,
            failures=[f"scenario_exception: {type(exc).__name__}: {exc}"],
        )
    finally:
        app.dependency_overrides.clear()
        reset_rate_limit_store()
        if previous_internal_key is None:
            os.environ.pop("OTDZEN_API_INTERNAL_KEY", None)
        else:
            os.environ["OTDZEN_API_INTERNAL_KEY"] = previous_internal_key
        await engine.dispose()


async def _scenario_happy_path(ctx: _ApiSimulationContext) -> AutopilotApiNoopSimulationScenarioResult:
    tracker = _ScenarioTracker("happy_path", ctx)
    ids = await _run_full_noop_chain(tracker)
    final_payload = tracker.last_payload("final_outreach_readiness") or {}
    noop_payload = tracker.last_payload("noop_execution_run") or {}
    return await tracker.result(
        activation_id=ids.get("activation_id"),
        outreach_run_id=ids.get("run_id"),
        target_set_id=ids.get("target_set_id"),
        envelope_set_id=ids.get("envelope_set_id"),
        final_readiness_status=final_payload.get("status"),
        noop_execution_status=noop_payload.get("status"),
        expected_final_status="ready_for_future_execution_review",
        expected_noop_status="completed",
    )


async def _scenario_missing_buyer_authorization(
    ctx: _ApiSimulationContext,
) -> AutopilotApiNoopSimulationScenarioResult:
    tracker = _ScenarioTracker("missing_buyer_authorization", ctx)
    await _call_readiness_and_activation(tracker)
    await tracker.call(
        "prepare_kickoff_draft",
        "POST",
        f"/api/admin/autopilot-activations/{tracker.activation_id}/prepare-kickoff-draft",
        headers=_admin_headers(),
    )
    await tracker.call(
        "request_buyer_authorization",
        "POST",
        f"/api/admin/autopilot-activations/{tracker.activation_id}/request-buyer-authorization",
        headers=_admin_headers(),
    )
    preflight = await tracker.call(
        "final_preflight_without_buyer_authorization",
        "POST",
        f"/api/admin/autopilot-activations/{tracker.activation_id}/run-final-preflight",
        headers=_admin_headers(),
    )
    stage = await tracker.call(
        "stage_without_passed_preflight",
        "POST",
        f"/api/admin/autopilot-activations/{tracker.activation_id}/stage-outreach-run",
        headers=_admin_headers(),
    )
    return await tracker.result(
        final_readiness_status=preflight.get("report", {}).get("status"),
        expected_final_status="authorization_required",
        extra_failures=[] if stage.get("run", {}).get("status") == "blocked" else ["staging did not block missing authorization"],
    )


async def _scenario_missing_target_envelope_review(
    ctx: _ApiSimulationContext,
) -> AutopilotApiNoopSimulationScenarioResult:
    tracker = _ScenarioTracker("missing_target_envelope_review", ctx)
    ids = await _run_full_noop_chain(tracker, approve_target_envelopes=False)
    final_payload = tracker.last_payload("final_outreach_readiness") or {}
    noop_payload = tracker.last_payload("noop_execution_run") or {}
    return await tracker.result(
        activation_id=ids.get("activation_id"),
        outreach_run_id=ids.get("run_id"),
        target_set_id=ids.get("target_set_id"),
        envelope_set_id=ids.get("envelope_set_id"),
        final_readiness_status=final_payload.get("status"),
        noop_execution_status=noop_payload.get("status"),
        expected_final_status="blocked",
        expected_noop_status="blocked",
    )


async def _scenario_blocked_launch_eligibility(
    ctx: _ApiSimulationContext,
) -> AutopilotApiNoopSimulationScenarioResult:
    tracker = _ScenarioTracker("blocked_launch_eligibility", ctx)
    await _call_readiness_and_activation(tracker)
    await tracker.call(
        "prepare_kickoff_draft",
        "POST",
        f"/api/admin/autopilot-activations/{tracker.activation_id}/prepare-kickoff-draft",
        headers=_admin_headers(),
    )
    await tracker.call(
        "request_buyer_authorization",
        "POST",
        f"/api/admin/autopilot-activations/{tracker.activation_id}/request-buyer-authorization",
        headers=_admin_headers(),
    )
    await tracker.call(
        "approve_buyer_authorization",
        "POST",
        "/api/vehicle-requests/1/autopilot-authorization/approve",
        headers=_buyer_headers(1),
    )
    preflight = await tracker.call(
        "final_preflight_blocked_by_launch_eligibility",
        "POST",
        f"/api/admin/autopilot-activations/{tracker.activation_id}/run-final-preflight",
        headers=_admin_headers(),
    )
    stage = await tracker.call(
        "stage_blocked_launch_eligibility",
        "POST",
        f"/api/admin/autopilot-activations/{tracker.activation_id}/stage-outreach-run",
        headers=_admin_headers(),
    )
    blocked_reasons = preflight.get("report", {}).get("blocked_reasons_json") or []
    extra = []
    if not any("Blocked by launch policy" in str(reason) for reason in blocked_reasons):
        extra.append("launch eligibility block reason missing from preflight")
    if stage.get("run", {}).get("status") != "blocked":
        extra.append("staging did not persist a blocked launch-eligibility run")
    return await tracker.result(
        activation_id=tracker.activation_id,
        final_readiness_status=preflight.get("report", {}).get("status"),
        expected_final_status="blocked",
        extra_failures=extra,
    )


async def _scenario_unknown_provider_validation(
    ctx: _ApiSimulationContext,
) -> AutopilotApiNoopSimulationScenarioResult:
    tracker = _ScenarioTracker("unknown_provider_validation", ctx)
    ids = await _run_full_noop_chain(tracker)
    envelope_set = await tracker.call(
        "fetch_target_envelope_set",
        "GET",
        f"/api/admin/autopilot-target-envelope-sets/{ids['envelope_set_id']}",
        headers=_admin_headers(),
    )
    envelope = (envelope_set.get("envelopes") or [{}])[0]
    provider_payload = await tracker.call(
        "validate_unknown_execution_provider",
        "POST",
        "/api/admin/autopilot-execution-providers/validate",
        headers=_admin_headers(),
        json={
            "provider_name": "sendgrid",
            "target_envelope_id": envelope.get("id"),
            "channel": envelope.get("channel"),
            "template_id": envelope.get("template_id"),
            "template_version": envelope.get("template_version"),
            "draft_fingerprint": envelope.get("draft_fingerprint"),
            "policy_decision": envelope.get("policy_decision_json") or {},
            "launch_eligibility_status": envelope.get("launch_eligibility_status"),
            "dealer_id": envelope.get("dealer_id"),
            "dealer_name": envelope.get("dealer_name"),
            "metadata": {"simulation": "api_noop"},
        },
    )
    return await tracker.result(
        activation_id=ids.get("activation_id"),
        outreach_run_id=ids.get("run_id"),
        target_set_id=ids.get("target_set_id"),
        envelope_set_id=ids.get("envelope_set_id"),
        final_readiness_status=(tracker.last_payload("final_outreach_readiness") or {}).get("status"),
        noop_execution_status=(tracker.last_payload("noop_execution_run") or {}).get("status"),
        provider_validation_status=provider_payload.get("status"),
        expected_final_status="ready_for_future_execution_review",
        expected_noop_status="completed",
        expected_provider_status="blocked",
    )


class _ScenarioTracker:
    def __init__(self, name: str, ctx: _ApiSimulationContext) -> None:
        self.name = name
        self.ctx = ctx
        self.steps: list[AutopilotApiNoopSimulationStep] = []
        self.payloads: dict[str, dict[str, Any]] = {}
        self.failures: list[str] = []
        self.activation_id: int | None = None

    async def call(
        self,
        name: str,
        method: str,
        path: str,
        *,
        headers: dict[str, str] | None = None,
        json: dict[str, Any] | None = None,
        expected_status_code: int = 200,
    ) -> dict[str, Any]:
        async with self.ctx.session_factory() as session:
            before = await _channel_record_counts(session)

        response = self.ctx.client.request(method, path, headers=headers, json=json)

        async with self.ctx.session_factory() as session:
            after = await _channel_record_counts(session)

        try:
            payload = response.json()
        except ValueError:
            payload = {"text": response.text}
        delta = _delta_counts(before, after)
        side_effects_all_zero = _all_zero(delta)
        response_status = _response_status(payload)
        external_provider_called = _payload_has_true(payload, "external_provider_called")
        outbound_record_created = _payload_has_true(payload, "outbound_record_created") or _payload_has_true(
            payload,
            "outbound_records_created",
        )
        notes = []
        if response.status_code != expected_status_code:
            notes.append(f"expected HTTP {expected_status_code}, got {response.status_code}")
        if not side_effects_all_zero:
            notes.append("forbidden outbound/channel table count changed")
        passed = response.status_code == expected_status_code and side_effects_all_zero
        step = AutopilotApiNoopSimulationStep(
            name=name,
            method=method,
            path=path,
            status_code=response.status_code,
            expected_status_code=expected_status_code,
            passed=passed,
            response_status=response_status,
            response_ready=_response_ready(payload),
            side_effect_delta=delta,
            side_effects_all_zero=side_effects_all_zero,
            external_provider_called=external_provider_called,
            outbound_record_created=outbound_record_created,
            notes=notes,
        )
        self.steps.append(step)
        self.payloads[name] = payload
        if not passed:
            self.failures.extend([f"{name}: {note}" for note in notes])
        if name == "request_autopilot" and response.status_code == 200:
            activation = payload.get("activation") if isinstance(payload.get("activation"), dict) else {}
            self.activation_id = _int_or_none(activation.get("id"))
        return payload

    def last_payload(self, name: str) -> dict[str, Any] | None:
        return self.payloads.get(name)

    async def result(
        self,
        *,
        activation_id: int | None = None,
        outreach_run_id: int | None = None,
        target_set_id: int | None = None,
        envelope_set_id: int | None = None,
        final_readiness_status: str | None = None,
        noop_execution_status: str | None = None,
        provider_validation_status: str | None = None,
        expected_final_status: str | None = None,
        expected_noop_status: str | None = None,
        expected_provider_status: str | None = None,
        extra_failures: list[str] | None = None,
    ) -> AutopilotApiNoopSimulationScenarioResult:
        async with self.ctx.session_factory() as session:
            before = await _initial_counts(session)
            after = await _channel_record_counts(session)
        delta = _delta_counts(before, after)
        failures = list(self.failures)
        if expected_final_status is not None and final_readiness_status != expected_final_status:
            failures.append(f"final_readiness_status: expected {expected_final_status}, got {final_readiness_status}")
        if expected_noop_status is not None and noop_execution_status != expected_noop_status:
            failures.append(f"noop_execution_status: expected {expected_noop_status}, got {noop_execution_status}")
        if expected_provider_status is not None and provider_validation_status != expected_provider_status:
            failures.append(
                f"provider_validation_status: expected {expected_provider_status}, got {provider_validation_status}"
            )
        if not _all_zero(delta):
            failures.append("scenario changed forbidden outbound/channel table counts")
        if extra_failures:
            failures.extend(extra_failures)
        external_provider_called = any(step.external_provider_called for step in self.steps)
        outbound_record_created = any(step.outbound_record_created for step in self.steps)
        if external_provider_called:
            failures.append("scenario reported an external provider call")
        if outbound_record_created:
            failures.append("scenario reported outbound record creation")
        return AutopilotApiNoopSimulationScenarioResult(
            name=self.name,
            passed=not failures,
            activation_id=activation_id or self.activation_id,
            outreach_run_id=outreach_run_id,
            target_set_id=target_set_id,
            envelope_set_id=envelope_set_id,
            final_readiness_status=final_readiness_status,
            noop_execution_status=noop_execution_status,
            provider_validation_status=provider_validation_status,
            forbidden_counts_before=before,
            forbidden_counts_after=after,
            forbidden_count_delta=delta,
            forbidden_side_effects_confirmed=_all_zero(delta) and all(step.side_effects_all_zero for step in self.steps),
            external_provider_called=external_provider_called,
            outbound_record_created=outbound_record_created,
            failures=failures,
            steps=self.steps,
        )


async def _initial_counts(session: AsyncSession) -> dict[str, int]:
    # The seed never creates outbound/channel rows; this keeps the report explicit.
    return {key: 0 for key in await _channel_record_counts(session)}


async def _call_readiness_and_activation(tracker: _ScenarioTracker) -> None:
    await tracker.call(
        "buyer_autopilot_readiness",
        "GET",
        "/api/vehicle-requests/1/autopilot-readiness",
        headers=_buyer_headers(1),
    )
    activation = await tracker.call(
        "request_autopilot",
        "POST",
        "/api/vehicle-requests/1/request-autopilot",
        headers=_buyer_headers(1),
    )
    tracker.activation_id = _int_or_none((activation.get("activation") or {}).get("id"))
    await tracker.call(
        "buyer_autopilot_activation",
        "GET",
        "/api/vehicle-requests/1/autopilot-activation",
        headers=_buyer_headers(1),
    )


async def _run_full_noop_chain(
    tracker: _ScenarioTracker,
    *,
    approve_target_envelopes: bool = True,
) -> dict[str, int]:
    await _call_readiness_and_activation(tracker)
    activation_id = tracker.activation_id
    await tracker.call(
        "prepare_kickoff_plan",
        "POST",
        f"/api/admin/autopilot-activations/{activation_id}/prepare-kickoff-plan",
        headers=_admin_headers(),
    )
    await tracker.call(
        "prepare_kickoff_draft",
        "POST",
        f"/api/admin/autopilot-activations/{activation_id}/prepare-kickoff-draft",
        headers=_admin_headers(),
    )
    await tracker.call(
        "request_buyer_authorization",
        "POST",
        f"/api/admin/autopilot-activations/{activation_id}/request-buyer-authorization",
        headers=_admin_headers(),
    )
    await tracker.call(
        "buyer_authorization_status",
        "GET",
        "/api/vehicle-requests/1/autopilot-authorization",
        headers=_buyer_headers(1),
    )
    await tracker.call(
        "approve_buyer_authorization",
        "POST",
        "/api/vehicle-requests/1/autopilot-authorization/approve",
        headers=_buyer_headers(1),
    )
    preflight = await tracker.call(
        "final_preflight",
        "POST",
        f"/api/admin/autopilot-activations/{activation_id}/run-final-preflight",
        headers=_admin_headers(),
    )
    if preflight.get("report", {}).get("status") != "passed":
        return {"activation_id": int(activation_id or 0)}

    stage = await tracker.call(
        "stage_outreach_run",
        "POST",
        f"/api/admin/autopilot-activations/{activation_id}/stage-outreach-run",
        headers=_admin_headers(),
    )
    run_id = _int_or_none(stage.get("run", {}).get("id"))
    target_set = await tracker.call(
        "build_target_set",
        "POST",
        f"/api/admin/autopilot-outreach-runs/{run_id}/dealer-target-set/build",
        headers=_admin_headers(),
    )
    target_set_id = _int_or_none(target_set.get("id"))
    await tracker.call(
        "request_target_set_review",
        "POST",
        f"/api/admin/autopilot-dealer-target-sets/{target_set_id}/request-buyer-review",
        headers=_admin_headers(),
    )
    await tracker.call(
        "buyer_target_set_review",
        "GET",
        "/api/vehicle-requests/1/autopilot-target-set-review",
        headers=_buyer_headers(1),
    )
    await tracker.call(
        "approve_target_set_review",
        "POST",
        "/api/vehicle-requests/1/autopilot-target-set-review/approve",
        headers=_buyer_headers(1),
    )
    envelope_set = await tracker.call(
        "prepare_target_envelopes",
        "POST",
        f"/api/admin/autopilot-dealer-target-sets/{target_set_id}/target-envelopes/prepare",
        headers=_admin_headers(),
    )
    envelope_set_id = _int_or_none(envelope_set.get("id"))
    await tracker.call(
        "request_target_envelope_review",
        "POST",
        f"/api/admin/autopilot-target-envelope-sets/{envelope_set_id}/request-buyer-review",
        headers=_admin_headers(),
    )
    await tracker.call(
        "buyer_target_envelope_review",
        "GET",
        "/api/vehicle-requests/1/autopilot-target-envelope-review",
        headers=_buyer_headers(1),
    )
    if approve_target_envelopes:
        await tracker.call(
            "approve_target_envelope_review",
            "POST",
            "/api/vehicle-requests/1/autopilot-target-envelope-review/approve",
            headers=_buyer_headers(1),
        )
    await tracker.call(
        "final_outreach_readiness",
        "GET",
        f"/api/admin/autopilot-outreach-runs/{run_id}/final-outreach-readiness",
        headers=_admin_headers(),
    )
    await tracker.call(
        "execution_provider_registry",
        "GET",
        "/api/admin/autopilot-execution-providers",
        headers=_admin_headers(),
    )
    await tracker.call(
        "noop_execution_run",
        "POST",
        f"/api/admin/autopilot-outreach-runs/{run_id}/noop-execution/run",
        headers=_admin_headers(),
    )
    return {
        "activation_id": int(activation_id or 0),
        "run_id": int(run_id or 0),
        "target_set_id": int(target_set_id or 0),
        "envelope_set_id": int(envelope_set_id or 0),
    }


def _response_status(payload: dict[str, Any]) -> str | None:
    if not isinstance(payload, dict):
        return None
    for key in ("status", "authorization_status", "review_status", "buyer_review_status"):
        if payload.get(key) is not None:
            return str(payload.get(key))
    for key in ("report", "run", "result", "activation"):
        value = payload.get(key)
        if isinstance(value, dict) and value.get("status") is not None:
            return str(value.get("status"))
    plan = payload.get("kickoff_plan_json")
    if isinstance(plan, dict):
        authorization = plan.get("autopilot_authorization")
        if isinstance(authorization, dict) and authorization.get("status") is not None:
            return str(authorization.get("status"))
    return None


def _response_ready(payload: dict[str, Any]) -> bool | None:
    if not isinstance(payload, dict):
        return None
    if isinstance(payload.get("ready"), bool):
        return bool(payload["ready"])
    for key in ("activation", "report", "run"):
        value = payload.get(key)
        if isinstance(value, dict) and isinstance(value.get("ready"), bool):
            return bool(value["ready"])
    return None


def _payload_has_true(payload: Any, key: str) -> bool:
    if isinstance(payload, dict):
        return any(
            value is True
            for current_key, value in payload.items()
            if current_key == key
        ) or any(_payload_has_true(value, key) for value in payload.values())
    if isinstance(payload, list):
        return any(_payload_has_true(item, key) for item in payload)
    return False


def _int_or_none(value: Any) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the Autopilot API-chain no-op simulation evaluator.")
    parser.add_argument(
        "--scenario",
        action="append",
        dest="scenarios",
        choices=DEFAULT_SCENARIOS,
        help="Scenario to run. Repeat to run a subset; defaults to all scenarios.",
    )
    args = parser.parse_args()
    report = asyncio.run(evaluate_autopilot_api_noop_simulations(args.scenarios))
    print(json.dumps(report.model_dump(mode="json"), indent=2, sort_keys=True))
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
