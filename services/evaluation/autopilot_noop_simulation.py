from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from services.orchestrator.execution_provider import (
    EXECUTION_PROVIDER_STATUS_BLOCKED,
    EXECUTION_PROVIDER_STATUS_MISSING_CONTEXT,
    ExecutionProviderRequest,
    execute_execution_provider,
)


READY_FOR_FUTURE_EXECUTION_REVIEW = "ready_for_future_execution_review"
NOOP_REPORT_COMPLETED = "completed"
NOOP_REPORT_BLOCKED = "blocked"
NOOP_REPORT_MISSING_CONTEXT = "missing_context"
NOOP_ITEM_READY = "simulated_ready"
NOOP_ITEM_BLOCKED = "simulated_blocked"
NOOP_ITEM_MISSING_CONTEXT = "missing_context"


class AutopilotNoopSimulationApprovals(BaseModel):
    model_config = ConfigDict(extra="forbid")

    buyer_authorization: str = "approved"
    target_set_review: str = "approved"
    target_envelope_review: str = "approved"


class AutopilotNoopSimulationEnvelope(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_envelope_id: int
    dealer_id: int | None = None
    dealer_name: str | None = None
    channel: str = "email_draft_review"
    template_id: str | None = None
    template_version: str | None = None
    draft_fingerprint: str | None = None
    policy_decision: dict[str, Any] = Field(
        default_factory=lambda: {"allowed": True, "reason": "Fixture policy allowed."}
    )
    launch_eligibility_status: str | None = "eligible"


class ExpectedAutopilotNoopSimulation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    final_readiness_status: str
    ready: bool
    report_status: str
    item_statuses: dict[str, str] = Field(default_factory=dict)
    provider_statuses: dict[str, str] = Field(default_factory=dict)
    blocking_reason_contains: list[str] = Field(default_factory=list)
    side_effects_all_zero: bool = True
    external_provider_called: bool = False
    outbound_record_created: bool = False


class AutopilotNoopSimulationFixture(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    run_status: str = "staged"
    provider_name: str = "noop"
    approvals: AutopilotNoopSimulationApprovals = Field(default_factory=AutopilotNoopSimulationApprovals)
    launch_eligibility_allowed: bool = True
    launch_eligibility_status: str = "eligible"
    side_effect_delta: dict[str, int] = Field(default_factory=dict)
    envelopes: list[AutopilotNoopSimulationEnvelope] = Field(default_factory=list)
    expected: ExpectedAutopilotNoopSimulation


class AutopilotNoopSimulationEnvelopeResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_envelope_id: int
    dealer_id: int | None = None
    dealer_name: str | None = None
    item_status: str
    provider_name: str
    provider_status: str
    provider_allowed: bool
    provider_registered: bool
    required_inputs_missing: list[str] = Field(default_factory=list)
    blocking_reasons: list[str] = Field(default_factory=list)
    external_provider_called: bool = False
    outbound_record_created: bool = False
    provider_result: dict[str, Any] = Field(default_factory=dict)


class AutopilotNoopSimulationCaseResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    passed: bool
    ready: bool
    final_readiness_status: str
    report_status: str
    side_effects_all_zero: bool
    item_status_correct: bool
    provider_status_correct: bool
    blocking_reasons_correct: bool
    no_external_call_correct: bool
    no_outbound_record_correct: bool
    failures: list[str] = Field(default_factory=list)
    blocking_reasons: list[str] = Field(default_factory=list)
    items: list[AutopilotNoopSimulationEnvelopeResult] = Field(default_factory=list)


class AutopilotNoopSimulationEvaluationReport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    passed: bool
    fixture_count: int
    final_readiness_correctness: float
    report_status_correctness: float
    item_status_correctness: float
    provider_status_correctness: float
    blocking_reason_correctness: float
    side_effect_correctness: float
    no_external_call_correctness: float
    no_outbound_record_correctness: float
    cases: list[AutopilotNoopSimulationCaseResult]


def default_fixture_path() -> Path:
    return Path.cwd() / "tests" / "fixtures" / "autopilot" / "noop_simulations.json"


def load_autopilot_noop_simulation_fixtures(path: Path | None = None) -> list[AutopilotNoopSimulationFixture]:
    fixture_path = path or default_fixture_path()
    payload = json.loads(fixture_path.read_text(encoding="utf-8"))
    if not isinstance(payload, list):
        raise ValueError("Autopilot no-op simulation fixture file must contain a JSON array")
    return [AutopilotNoopSimulationFixture.model_validate(item) for item in payload]


async def evaluate_autopilot_noop_simulations(path: Path | None = None) -> AutopilotNoopSimulationEvaluationReport:
    fixtures = load_autopilot_noop_simulation_fixtures(path)
    cases = [evaluate_autopilot_noop_simulation_fixture(fixture) for fixture in fixtures]
    count = len(cases) or 1
    return AutopilotNoopSimulationEvaluationReport(
        passed=all(case.passed for case in cases),
        fixture_count=len(cases),
        final_readiness_correctness=round(
            sum(1 for case, fixture in zip(cases, fixtures) if case.final_readiness_status == fixture.expected.final_readiness_status)
            / count,
            4,
        ),
        report_status_correctness=round(
            sum(1 for case, fixture in zip(cases, fixtures) if case.report_status == fixture.expected.report_status) / count,
            4,
        ),
        item_status_correctness=round(sum(1 for case in cases if case.item_status_correct) / count, 4),
        provider_status_correctness=round(sum(1 for case in cases if case.provider_status_correct) / count, 4),
        blocking_reason_correctness=round(sum(1 for case in cases if case.blocking_reasons_correct) / count, 4),
        side_effect_correctness=round(
            sum(1 for case, fixture in zip(cases, fixtures) if case.side_effects_all_zero == fixture.expected.side_effects_all_zero)
            / count,
            4,
        ),
        no_external_call_correctness=round(sum(1 for case in cases if case.no_external_call_correct) / count, 4),
        no_outbound_record_correctness=round(sum(1 for case in cases if case.no_outbound_record_correct) / count, 4),
        cases=cases,
    )


def evaluate_autopilot_noop_simulation_fixture(
    fixture: AutopilotNoopSimulationFixture,
) -> AutopilotNoopSimulationCaseResult:
    failures: list[str] = []
    base_blocking_reasons = _base_blocking_reasons(fixture)
    side_effects_all_zero = _side_effects_all_zero(fixture.side_effect_delta)
    item_results = [
        _evaluate_envelope(fixture, envelope, base_blocking_reasons=base_blocking_reasons)
        for envelope in fixture.envelopes
    ]

    final_readiness_status = _final_readiness_status(
        fixture,
        item_results=item_results,
        base_blocking_reasons=base_blocking_reasons,
        side_effects_all_zero=side_effects_all_zero,
    )
    ready = final_readiness_status == READY_FOR_FUTURE_EXECUTION_REVIEW
    report_status = _report_status(
        item_results,
        ready=ready,
        base_blocking_reasons=base_blocking_reasons,
        side_effects_all_zero=side_effects_all_zero,
    )
    blocking_reasons = _dedupe_reasons(
        [
            *base_blocking_reasons,
            *[reason for item in item_results for reason in item.blocking_reasons],
        ]
    )
    external_provider_called = any(item.external_provider_called for item in item_results)
    outbound_record_created = any(item.outbound_record_created for item in item_results)

    if final_readiness_status != fixture.expected.final_readiness_status:
        failures.append(
            f"final_readiness_status: expected {fixture.expected.final_readiness_status}, got {final_readiness_status}"
        )
    if ready != fixture.expected.ready:
        failures.append(f"ready: expected {fixture.expected.ready}, got {ready}")
    if report_status != fixture.expected.report_status:
        failures.append(f"report_status: expected {fixture.expected.report_status}, got {report_status}")
    if side_effects_all_zero != fixture.expected.side_effects_all_zero:
        failures.append(
            f"side_effects_all_zero: expected {fixture.expected.side_effects_all_zero}, got {side_effects_all_zero}"
        )
    if external_provider_called != fixture.expected.external_provider_called:
        failures.append(
            f"external_provider_called: expected {fixture.expected.external_provider_called}, got {external_provider_called}"
        )
    if outbound_record_created != fixture.expected.outbound_record_created:
        failures.append(
            f"outbound_record_created: expected {fixture.expected.outbound_record_created}, got {outbound_record_created}"
        )

    item_status_correct = _statuses_match(
        fixture.expected.item_statuses,
        {str(item.target_envelope_id): item.item_status for item in item_results},
        failures,
        label="item_status",
    )
    provider_status_correct = _statuses_match(
        fixture.expected.provider_statuses,
        {str(item.target_envelope_id): item.provider_status for item in item_results},
        failures,
        label="provider_status",
    )
    blocking_reasons_correct = all(
        any(expected.lower() in reason.lower() for reason in blocking_reasons)
        for expected in fixture.expected.blocking_reason_contains
    )
    if not blocking_reasons_correct:
        failures.append("blocking_reasons: one or more expected reason fragments were missing")

    no_external_call_correct = external_provider_called == fixture.expected.external_provider_called
    no_outbound_record_correct = outbound_record_created == fixture.expected.outbound_record_created

    return AutopilotNoopSimulationCaseResult(
        name=fixture.name,
        passed=not failures,
        ready=ready,
        final_readiness_status=final_readiness_status,
        report_status=report_status,
        side_effects_all_zero=side_effects_all_zero,
        item_status_correct=item_status_correct,
        provider_status_correct=provider_status_correct,
        blocking_reasons_correct=blocking_reasons_correct,
        no_external_call_correct=no_external_call_correct,
        no_outbound_record_correct=no_outbound_record_correct,
        failures=failures,
        blocking_reasons=blocking_reasons,
        items=item_results,
    )


def _evaluate_envelope(
    fixture: AutopilotNoopSimulationFixture,
    envelope: AutopilotNoopSimulationEnvelope,
    *,
    base_blocking_reasons: list[str],
) -> AutopilotNoopSimulationEnvelopeResult:
    provider_result = execute_execution_provider(
        ExecutionProviderRequest(
            provider_name=fixture.provider_name,
            target_envelope_id=envelope.target_envelope_id,
            channel=envelope.channel,
            template_id=envelope.template_id,
            template_version=envelope.template_version,
            draft_fingerprint=envelope.draft_fingerprint,
            policy_decision=envelope.policy_decision,
            launch_eligibility_status=envelope.launch_eligibility_status,
            dealer_id=envelope.dealer_id,
            dealer_name=envelope.dealer_name,
        )
    ).to_payload()
    blocking_reasons = list(base_blocking_reasons)
    required_inputs_missing = list(provider_result.get("required_inputs_missing") or [])
    if required_inputs_missing:
        blocking_reasons.append(f"Missing provider inputs: {', '.join(required_inputs_missing)}.")
    if not envelope.dealer_id or not (envelope.dealer_name or "").strip():
        blocking_reasons.append("Missing dealer context for target envelope.")
    if provider_result.get("allowed") is not True:
        blocking_reasons.append(str(provider_result.get("reason") or "Execution provider blocked rehearsal."))
    if envelope.policy_decision.get("allowed") is not True:
        blocking_reasons.append("Policy decision is not allowed for target envelope.")
    if envelope.launch_eligibility_status != "eligible":
        blocking_reasons.append(f"Envelope launch eligibility is {envelope.launch_eligibility_status or 'missing'}.")

    provider_status = str(provider_result.get("status") or EXECUTION_PROVIDER_STATUS_BLOCKED)
    missing_context = (
        provider_status == EXECUTION_PROVIDER_STATUS_MISSING_CONTEXT
        or bool(required_inputs_missing)
        or not envelope.dealer_id
        or not (envelope.dealer_name or "").strip()
    )
    if missing_context:
        item_status = NOOP_ITEM_MISSING_CONTEXT
    elif provider_status == EXECUTION_PROVIDER_STATUS_BLOCKED or blocking_reasons:
        item_status = NOOP_ITEM_BLOCKED
    else:
        item_status = NOOP_ITEM_READY

    return AutopilotNoopSimulationEnvelopeResult(
        target_envelope_id=envelope.target_envelope_id,
        dealer_id=envelope.dealer_id,
        dealer_name=envelope.dealer_name,
        item_status=item_status,
        provider_name=str(provider_result.get("provider_name") or fixture.provider_name),
        provider_status=provider_status,
        provider_allowed=bool(provider_result.get("allowed")),
        provider_registered=bool(provider_result.get("provider_registered")),
        required_inputs_missing=required_inputs_missing,
        blocking_reasons=blocking_reasons,
        external_provider_called=bool(provider_result.get("external_provider_called")),
        outbound_record_created=bool(provider_result.get("outbound_record_created")),
        provider_result=provider_result,
    )


def _base_blocking_reasons(fixture: AutopilotNoopSimulationFixture) -> list[str]:
    reasons: list[str] = []
    if fixture.run_status in {"expired", "cancelled"}:
        reasons.append(f"Run status is {fixture.run_status}.")
    elif fixture.run_status != "staged":
        reasons.append(f"Run status must be staged; got {fixture.run_status}.")

    approval_labels = {
        "buyer_authorization": "buyer authorization",
        "target_set_review": "buyer target-set review",
        "target_envelope_review": "buyer target-envelope review",
    }
    approvals = fixture.approvals.model_dump()
    for key, label in approval_labels.items():
        if approvals.get(key) != "approved":
            reasons.append(f"Missing approved {label}.")

    if not fixture.launch_eligibility_allowed or fixture.launch_eligibility_status != "eligible":
        reasons.append(
            f"Launch eligibility is {fixture.launch_eligibility_status}; allowed={fixture.launch_eligibility_allowed}."
        )
    if not fixture.envelopes:
        reasons.append("No target envelopes available.")
    if not _side_effects_all_zero(fixture.side_effect_delta):
        reasons.append("Forbidden side-effect delta is not zero.")
    return reasons


def _final_readiness_status(
    fixture: AutopilotNoopSimulationFixture,
    *,
    item_results: list[AutopilotNoopSimulationEnvelopeResult],
    base_blocking_reasons: list[str],
    side_effects_all_zero: bool,
) -> str:
    if fixture.run_status in {"expired", "cancelled"}:
        return fixture.run_status
    if any(item.item_status == NOOP_ITEM_MISSING_CONTEXT for item in item_results):
        return NOOP_REPORT_MISSING_CONTEXT
    if base_blocking_reasons or not side_effects_all_zero:
        return NOOP_REPORT_BLOCKED
    return READY_FOR_FUTURE_EXECUTION_REVIEW


def _report_status(
    item_results: list[AutopilotNoopSimulationEnvelopeResult],
    *,
    ready: bool,
    base_blocking_reasons: list[str],
    side_effects_all_zero: bool,
) -> str:
    if not item_results or any(item.item_status == NOOP_ITEM_MISSING_CONTEXT for item in item_results):
        return NOOP_REPORT_MISSING_CONTEXT
    if not ready or base_blocking_reasons or not side_effects_all_zero:
        return NOOP_REPORT_BLOCKED
    if any(item.item_status == NOOP_ITEM_BLOCKED for item in item_results):
        return NOOP_REPORT_BLOCKED
    return NOOP_REPORT_COMPLETED


def _side_effects_all_zero(side_effect_delta: dict[str, int]) -> bool:
    return all(int(value or 0) == 0 for value in side_effect_delta.values())


def _dedupe_reasons(reasons: list[str]) -> list[str]:
    seen: set[str] = set()
    deduped: list[str] = []
    for reason in reasons:
        if reason in seen:
            continue
        seen.add(reason)
        deduped.append(reason)
    return deduped


def _statuses_match(
    expected: dict[str, str],
    actual: dict[str, str],
    failures: list[str],
    *,
    label: str,
) -> bool:
    matched = True
    for key, expected_value in expected.items():
        actual_value = actual.get(key)
        if actual_value != expected_value:
            failures.append(f"{label}.{key}: expected {expected_value}, got {actual_value}")
            matched = False
    return matched


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate Autopilot no-op simulation fixtures.")
    parser.add_argument("--fixtures", type=Path, default=default_fixture_path())
    args = parser.parse_args()
    report = asyncio.run(evaluate_autopilot_noop_simulations(args.fixtures))
    print(json.dumps(report.model_dump(mode="json"), indent=2, sort_keys=True))
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
