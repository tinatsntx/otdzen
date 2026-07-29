"""Compatibility entrypoint for the collapsed Autopilot API flow evaluation.

Pass 2.3 replaced the operator-built, multi-gate no-op ceremony with the
buyer-only pay -> review plan -> approve -> stub-dispatch flow. Keep the old
module importable for CI callers while delegating its evaluation to the
authoritative flow evaluator.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Sequence

from services.evaluation.autopilot_api_flow import (
    API_CHAIN_COVERAGE,
    DEFAULT_SCENARIOS,
    EXPECTED_DISPATCH_DELTA,
    AutopilotApiFlowReport,
    AutopilotApiFlowScenarioResult,
    AutopilotApiFlowStep,
    evaluate_autopilot_api_flow,
)


AutopilotApiNoopSimulationStep = AutopilotApiFlowStep
AutopilotApiNoopSimulationScenarioResult = AutopilotApiFlowScenarioResult
AutopilotApiNoopSimulationReport = AutopilotApiFlowReport


async def evaluate_autopilot_api_noop_simulations(
    scenarios: Sequence[str] | None = None,
) -> AutopilotApiFlowReport:
    """Run the current buyer-only flow through stub transport.

    The legacy function name remains for downstream automation compatibility;
    its semantics intentionally follow ``autopilot_api_flow``.
    """

    return await evaluate_autopilot_api_flow(
        list(scenarios) if scenarios is not None else None
    )


def main() -> int:
    report = asyncio.run(evaluate_autopilot_api_noop_simulations())
    print(json.dumps(report.model_dump(mode="json"), indent=2, sort_keys=True))
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
