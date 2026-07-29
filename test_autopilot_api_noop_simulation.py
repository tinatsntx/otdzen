from __future__ import annotations

import asyncio
import json
import subprocess
import sys

import pytest

from services.evaluation.autopilot_api_noop_simulation import (
    API_CHAIN_COVERAGE,
    DEFAULT_SCENARIOS,
    EXPECTED_DISPATCH_DELTA,
    evaluate_autopilot_api_noop_simulations,
)


@pytest.fixture(scope="module")
def api_flow_report():
    return asyncio.run(evaluate_autopilot_api_noop_simulations())


def test_legacy_entrypoint_routes_to_collapsed_buyer_flow(api_flow_report):
    assert api_flow_report.passed is True
    assert api_flow_report.scenario_count == len(DEFAULT_SCENARIOS)
    assert api_flow_report.api_chain_coverage == [
        "pay",
        "review_outreach_plan",
        "approve_outreach_plan",
        "stub_dispatch",
    ]
    assert api_flow_report.api_chain_coverage == list(API_CHAIN_COVERAGE)
    assert api_flow_report.exact_dispatch_delta_correctness == 1.0
    assert api_flow_report.digest_drift_block_correctness == 1.0
    assert api_flow_report.no_external_provider_call_correctness == 1.0


def test_legacy_entrypoint_proves_paid_approval_dispatch_and_drift_block(
    api_flow_report,
):
    scenarios = {scenario.name: scenario for scenario in api_flow_report.scenarios}

    happy = scenarios["paid_plan_approval_dispatch"]
    assert [step.name for step in happy.steps] == list(API_CHAIN_COVERAGE)
    assert happy.plan_status == "approved"
    assert happy.approval_digest_count == 1
    assert happy.dispatch_status == "sent"
    assert happy.exact_dispatch_delta == EXPECTED_DISPATCH_DELTA
    assert happy.operator_ceremony_calls == 0
    assert happy.external_provider_called is False
    assert happy.failures == []

    drift = scenarios["approved_plan_drift_blocks_dispatch"]
    assert drift.approval_digest_count == 1
    assert drift.dispatch_status == "blocked"
    assert "approval_digest_mismatch" in str(drift.dispatch_block_reason)
    assert drift.exact_dispatch_delta == {
        key: 0 for key in EXPECTED_DISPATCH_DELTA
    }
    assert drift.operator_ceremony_calls == 0
    assert drift.external_provider_called is False
    assert drift.failures == []


def test_legacy_entrypoint_cli_outputs_current_flow_report():
    result = subprocess.run(
        [sys.executable, "-m", "services.evaluation.autopilot_api_noop_simulation"],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr or result.stdout
    payload = json.loads(result.stdout)
    assert payload["passed"] is True
    assert payload["api_chain_coverage"] == list(API_CHAIN_COVERAGE)
    assert payload["exact_dispatch_delta_correctness"] == 1.0
    assert payload["digest_drift_block_correctness"] == 1.0
    assert payload["no_external_provider_call_correctness"] == 1.0
