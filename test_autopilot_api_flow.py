from __future__ import annotations

import asyncio
import json
import subprocess
import sys
from pathlib import Path

import pytest

from services.evaluation.autopilot_api_flow import (
    API_CHAIN_COVERAGE,
    DEFAULT_SCENARIOS,
    EXPECTED_DISPATCH_DELTA,
    evaluate_autopilot_api_flow,
)


@pytest.fixture(scope="module")
def api_flow_report():
    return asyncio.run(evaluate_autopilot_api_flow())


def test_paid_plan_approval_dispatch_api_chain_passes(api_flow_report) -> None:
    assert api_flow_report.passed is True
    assert api_flow_report.scenario_count == len(DEFAULT_SCENARIOS)
    assert api_flow_report.api_chain_coverage == list(API_CHAIN_COVERAGE)
    assert api_flow_report.exact_dispatch_delta_correctness == 1.0
    assert api_flow_report.digest_drift_block_correctness == 1.0
    assert api_flow_report.no_external_provider_call_correctness == 1.0

    happy = next(
        scenario
        for scenario in api_flow_report.scenarios
        if scenario.name == "paid_plan_approval_dispatch"
    )
    assert [step.name for step in happy.steps] == list(API_CHAIN_COVERAGE)
    assert happy.approval_digest_count == 1
    assert happy.plan_status == "approved"
    assert happy.dispatch_status == "sent"
    assert happy.exact_dispatch_delta == EXPECTED_DISPATCH_DELTA
    assert happy.operator_ceremony_calls == 0
    assert happy.external_provider_called is False
    assert happy.failures == []


def test_each_collapsed_step_preserves_audit_and_product_events(
    api_flow_report,
) -> None:
    happy = next(
        scenario
        for scenario in api_flow_report.scenarios
        if scenario.name == "paid_plan_approval_dispatch"
    )
    for step in happy.steps:
        assert step.passed is True
        assert step.audit_event_delta >= 1
        assert step.product_event_delta >= 1
        assert step.external_provider_called is False


def test_changed_plan_invalidates_the_old_buyer_approval(
    api_flow_report,
) -> None:
    drift = next(
        scenario
        for scenario in api_flow_report.scenarios
        if scenario.name == "approved_plan_drift_blocks_dispatch"
    )

    assert drift.passed is True
    assert drift.approval_digest_count == 1
    assert drift.dispatch_status == "blocked"
    assert "approval_digest_invalid" in str(drift.dispatch_block_reason)
    assert "approval_digest_mismatch" in str(drift.dispatch_block_reason)
    assert drift.exact_dispatch_delta == {
        key: 0 for key in EXPECTED_DISPATCH_DELTA
    }
    assert drift.operator_ceremony_calls == 0
    assert drift.external_provider_called is False
    assert drift.failures == []


def test_api_flow_evaluator_contains_no_operator_ceremony_route() -> None:
    source = Path(
        "services/evaluation/autopilot_api_flow.py"
    ).read_text(encoding="utf-8")

    assert "/api/admin/" not in source
    for retired_route in (
        "prepare-kickoff",
        "request-buyer-authorization",
        "dealer-target-set/build",
        "request-buyer-review",
        "target-envelopes/prepare",
    ):
        assert retired_route not in source


def test_autopilot_api_flow_cli_outputs_passing_report() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "services.evaluation.autopilot_api_flow"],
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
