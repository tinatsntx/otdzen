from __future__ import annotations

from services.pricing.modules.types import IncentiveEvaluationData


def evaluate_incentives(
    *,
    verified_oem_incentives_total_cents: int,
    conditional_incentives_total_cents: int,
) -> tuple[IncentiveEvaluationData, ...]:
    evaluations: list[IncentiveEvaluationData] = []

    if verified_oem_incentives_total_cents > 0:
        evaluations.append(
            IncentiveEvaluationData(
                incentive_id="verified-oem-cash",
                incentive_type="oem_customer_cash",
                label="Verified OEM incentive",
                amount_cents=verified_oem_incentives_total_cents,
                eligible=True,
                eligibility_reason="Explicitly provided as a verified OEM incentive amount.",
                source_type="oem",
                verified=True,
            )
        )

    if conditional_incentives_total_cents > 0:
        evaluations.append(
            IncentiveEvaluationData(
                incentive_id="conditional-oem-program",
                incentive_type="oem_finance_conditioned",
                label="Conditional OEM incentive",
                amount_cents=conditional_incentives_total_cents,
                eligible=None,
                eligibility_reason="Eligibility conditions must be verified before counting this toward a hard target.",
                source_type="oem",
                verified=False,
            )
        )

    return tuple(evaluations)

