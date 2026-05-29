import asyncio
import json
import subprocess
import sys

import pytest

from services.evaluation.autopilot_api_noop_simulation import (
    API_CHAIN_COVERAGE,
    DEFAULT_SCENARIOS,
    evaluate_autopilot_api_noop_simulations,
)


@pytest.fixture(scope="module")
def api_noop_report():
    return asyncio.run(evaluate_autopilot_api_noop_simulations())


def test_api_noop_simulation_covers_full_chain_and_regressions(api_noop_report):
    assert api_noop_report.passed is True
    assert api_noop_report.scenario_count == len(DEFAULT_SCENARIOS)
    assert [scenario.name for scenario in api_noop_report.scenarios] == list(DEFAULT_SCENARIOS)
    assert api_noop_report.api_chain_coverage == list(API_CHAIN_COVERAGE)
    assert api_noop_report.zero_forbidden_side_effect_correctness == 1.0
    assert api_noop_report.no_external_provider_call_correctness == 1.0
    assert api_noop_report.no_outbound_record_correctness == 1.0


def test_api_noop_simulation_proves_zero_outbound_for_every_step(api_noop_report):
    for scenario in api_noop_report.scenarios:
        assert scenario.passed is True
        assert scenario.forbidden_side_effects_confirmed is True
        assert scenario.forbidden_count_delta
        assert all(delta == 0 for delta in scenario.forbidden_count_delta.values())
        assert scenario.external_provider_called is False
        assert scenario.outbound_record_created is False
        assert scenario.failures == []
        assert scenario.steps
        for step in scenario.steps:
            assert step.passed is True
            assert step.side_effects_all_zero is True
            assert all(delta == 0 for delta in step.side_effect_delta.values())
            assert step.external_provider_called is False
            assert step.outbound_record_created is False


def test_api_noop_simulation_expected_blocking_scenarios(api_noop_report):
    scenarios = {scenario.name: scenario for scenario in api_noop_report.scenarios}

    happy = scenarios["happy_path"]
    assert happy.final_readiness_status == "ready_for_future_execution_review"
    assert happy.noop_execution_status == "completed"

    missing_authorization = scenarios["missing_buyer_authorization"]
    assert missing_authorization.final_readiness_status == "authorization_required"
    assert any(step.name == "stage_without_passed_preflight" for step in missing_authorization.steps)

    missing_envelope_review = scenarios["missing_target_envelope_review"]
    assert missing_envelope_review.final_readiness_status == "blocked"
    assert missing_envelope_review.noop_execution_status == "blocked"

    blocked_launch = scenarios["blocked_launch_eligibility"]
    assert blocked_launch.final_readiness_status == "blocked"
    assert any(step.name == "stage_blocked_launch_eligibility" for step in blocked_launch.steps)

    unknown_provider = scenarios["unknown_provider_validation"]
    assert unknown_provider.final_readiness_status == "ready_for_future_execution_review"
    assert unknown_provider.noop_execution_status == "completed"
    assert unknown_provider.provider_validation_status == "blocked"


def test_api_noop_simulation_cli_outputs_passing_report():
    result = subprocess.run(
        [sys.executable, "-m", "services.evaluation.autopilot_api_noop_simulation"],
        check=True,
        capture_output=True,
        text=True,
    )
    payload = json.loads(result.stdout)
    assert payload["passed"] is True
    assert payload["scenario_count"] == len(DEFAULT_SCENARIOS)
    assert payload["zero_forbidden_side_effect_correctness"] == 1.0
    assert payload["no_external_provider_call_correctness"] == 1.0
    assert payload["no_outbound_record_correctness"] == 1.0
