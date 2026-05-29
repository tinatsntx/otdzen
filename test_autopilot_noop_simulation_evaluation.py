import asyncio
import json
import subprocess
import sys
from pathlib import Path

from pydantic import ValidationError

from services.evaluation.autopilot_noop_simulation import (
    NOOP_ITEM_BLOCKED,
    NOOP_ITEM_MISSING_CONTEXT,
    READY_FOR_FUTURE_EXECUTION_REVIEW,
    AutopilotNoopSimulationFixture,
    AutopilotNoopSimulationEvaluationReport,
    evaluate_autopilot_noop_simulations,
    load_autopilot_noop_simulation_fixtures,
)
from services.orchestrator.execution_provider import EXECUTION_PROVIDER_STATUS_BLOCKED


FIXTURE_PATH = Path("tests/fixtures/autopilot/noop_simulations.json")


def _case_by_name(report: AutopilotNoopSimulationEvaluationReport, name: str):
    return next(case for case in report.cases if case.name == name)


def test_autopilot_noop_simulation_golden_fixtures_pass():
    report = asyncio.run(evaluate_autopilot_noop_simulations(FIXTURE_PATH))

    assert report.passed is True
    assert report.fixture_count == 8
    assert report.final_readiness_correctness == 1.0
    assert report.report_status_correctness == 1.0
    assert report.item_status_correctness == 1.0
    assert report.provider_status_correctness == 1.0
    assert report.blocking_reason_correctness == 1.0
    assert report.side_effect_correctness == 1.0
    assert report.no_external_call_correctness == 1.0
    assert report.no_outbound_record_correctness == 1.0


def test_autopilot_noop_simulation_unknown_provider_is_blocked_without_external_calls():
    report = asyncio.run(evaluate_autopilot_noop_simulations(FIXTURE_PATH))
    case = _case_by_name(report, "unknown provider is blocked after ready chain")

    assert case.final_readiness_status == READY_FOR_FUTURE_EXECUTION_REVIEW
    assert case.ready is True
    assert case.report_status == "blocked"
    assert case.items[0].item_status == NOOP_ITEM_BLOCKED
    assert case.items[0].provider_status == EXECUTION_PROVIDER_STATUS_BLOCKED
    assert case.items[0].provider_registered is False
    assert case.items[0].external_provider_called is False
    assert case.items[0].outbound_record_created is False


def test_autopilot_noop_simulation_missing_dealer_context_is_missing_context():
    report = asyncio.run(evaluate_autopilot_noop_simulations(FIXTURE_PATH))
    case = _case_by_name(report, "missing dealer context requires clarification")

    assert case.final_readiness_status == "missing_context"
    assert case.report_status == "missing_context"
    assert case.items[0].item_status == NOOP_ITEM_MISSING_CONTEXT
    assert any("Missing dealer context" in reason for reason in case.blocking_reasons)
    assert case.items[0].external_provider_called is False
    assert case.items[0].outbound_record_created is False


def test_autopilot_noop_simulation_detects_nonzero_side_effect_delta():
    report = asyncio.run(evaluate_autopilot_noop_simulations(FIXTURE_PATH))
    case = _case_by_name(report, "forbidden side effect delta blocks rehearsal")

    assert case.side_effects_all_zero is False
    assert case.ready is False
    assert case.report_status == "blocked"
    assert case.items[0].item_status == NOOP_ITEM_BLOCKED
    assert any("Forbidden side-effect delta" in reason for reason in case.blocking_reasons)
    assert case.items[0].external_provider_called is False
    assert case.items[0].outbound_record_created is False


def test_autopilot_noop_simulation_fixtures_are_strictly_typed():
    fixtures = load_autopilot_noop_simulation_fixtures(FIXTURE_PATH)
    assert {fixture.name for fixture in fixtures} >= {
        "happy path noop rehearsal",
        "missing buyer approvals block rehearsal",
        "blocked launch eligibility blocks rehearsal",
        "unknown provider is blocked after ready chain",
        "expired run is not executable",
        "cancelled run is not executable",
        "missing dealer context requires clarification",
        "forbidden side effect delta blocks rehearsal",
    }

    payload = fixtures[0].model_dump()
    payload["unexpected"] = True
    try:
        AutopilotNoopSimulationFixture.model_validate(payload)
    except ValidationError:
        pass
    else:
        raise AssertionError("Autopilot no-op simulation fixtures must reject extra fields")


def test_autopilot_noop_simulation_cli_outputs_passing_report():
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "services.evaluation.autopilot_noop_simulation",
            "--fixtures",
            str(FIXTURE_PATH),
        ],
        check=False,
        cwd=Path.cwd(),
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr or result.stdout
    payload = json.loads(result.stdout)
    assert payload["passed"] is True
    assert payload["fixture_count"] == 8
    assert payload["no_external_call_correctness"] == 1.0
    assert payload["no_outbound_record_correctness"] == 1.0
