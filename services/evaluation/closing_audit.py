from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from packages.core.enums import FinanceMode, QuoteStatus
from packages.db.models import Quote, VehicleRequest
from services.closing.audit import audit_closing_terms


class ConfidenceBand(BaseModel):
    min: float = Field(ge=0, le=1)
    max: float = Field(ge=0, le=1)


class ExpectedClosingDrift(BaseModel):
    drift_type: str
    severity: str | None = None
    requires_approval: bool | None = None
    approval_gate_type: str | None = None


class ClosingQuoteFixture(BaseModel):
    clean_out_the_door_total: float = 55750
    out_the_door_total: float = 55750
    manufacturer_incentives: float = 0
    doc_fee: float = 150
    tax: float = 3215
    registration: float = 85


class ClosingGoldenFixture(BaseModel):
    name: str
    input_text: str
    finance_mode: str = "cash"
    target_otd: float = 55750
    verified_quote: ClosingQuoteFixture | None = Field(default_factory=ClosingQuoteFixture)
    expected_status: str
    expected_material_drift: bool
    expected_confidence_band: ConfidenceBand
    expected_detected_terms: dict[str, float | int | None] = Field(default_factory=dict)
    expected_drifts: list[ExpectedClosingDrift] = Field(default_factory=list)
    absent_drift_types: list[str] = Field(default_factory=list)


class ClosingEvaluationCaseResult(BaseModel):
    name: str
    passed: bool
    status_correct: bool
    material_drift_correct: bool
    drift_detection_correctness: float
    approval_gate_correctness: float
    confidence_calibration_sane: bool
    detected_amount_correctness: float
    failures: list[str] = Field(default_factory=list)


class ClosingEvaluationReport(BaseModel):
    passed: bool
    fixture_count: int
    status_correctness: float
    material_drift_correctness: float
    drift_detection_correctness: float
    approval_gate_correctness: float
    confidence_calibration_correctness: float
    detected_amount_correctness: float
    cases: list[ClosingEvaluationCaseResult]


def default_fixture_path() -> Path:
    return Path.cwd() / "tests" / "fixtures" / "closing" / "golden_closing_audits.json"


def load_closing_fixtures(path: Path | None = None) -> list[ClosingGoldenFixture]:
    fixture_path = path or default_fixture_path()
    payload = json.loads(fixture_path.read_text(encoding="utf-8"))
    if not isinstance(payload, list):
        raise ValueError("Closing fixture file must contain a JSON array")
    return [ClosingGoldenFixture.model_validate(item) for item in payload]


async def evaluate_closing_fixtures(path: Path | None = None) -> ClosingEvaluationReport:
    fixtures = load_closing_fixtures(path)
    cases = [await evaluate_closing_fixture(fixture) for fixture in fixtures]
    count = len(cases) or 1
    return ClosingEvaluationReport(
        passed=all(case.passed for case in cases),
        fixture_count=len(cases),
        status_correctness=round(sum(1 for case in cases if case.status_correct) / count, 4),
        material_drift_correctness=round(sum(1 for case in cases if case.material_drift_correct) / count, 4),
        drift_detection_correctness=round(sum(case.drift_detection_correctness for case in cases) / count, 4),
        approval_gate_correctness=round(sum(case.approval_gate_correctness for case in cases) / count, 4),
        confidence_calibration_correctness=round(sum(1 for case in cases if case.confidence_calibration_sane) / count, 4),
        detected_amount_correctness=round(sum(case.detected_amount_correctness for case in cases) / count, 4),
        cases=cases,
    )


async def evaluate_closing_fixture(fixture: ClosingGoldenFixture) -> ClosingEvaluationCaseResult:
    failures: list[str] = []
    vehicle_request = VehicleRequest(
        buyer_id=1,
        target_otd=fixture.target_otd,
        finance_mode=FinanceMode(fixture.finance_mode),
    )
    quote = None
    if fixture.verified_quote is not None:
        quote = Quote(
            id=1,
            conversation_id=1,
            buyer_id=1,
            vehicle_request_id=1,
            dealer_id=1,
            vehicle_price=50000,
            dealer_discount=0,
            manufacturer_incentives=fixture.verified_quote.manufacturer_incentives,
            dealer_addons_total=0,
            doc_fee=fixture.verified_quote.doc_fee,
            tax=fixture.verified_quote.tax,
            registration=fixture.verified_quote.registration,
            other_fees_total=0,
            out_the_door_total=fixture.verified_quote.out_the_door_total,
            clean_out_the_door_total=fixture.verified_quote.clean_out_the_door_total,
            comparable_score=0.9,
            parse_confidence=0.9,
            status=QuoteStatus.VERIFIED,
        )

    result = await audit_closing_terms(
        vehicle_request=vehicle_request,
        raw_text=fixture.input_text,
        latest_quote=quote,
    )
    status_value = result.status.value if hasattr(result.status, "value") else str(result.status)
    status_correct = status_value == fixture.expected_status
    if not status_correct:
        failures.append(f"status: expected {fixture.expected_status}, got {status_value}")

    material_correct = result.material_drift == fixture.expected_material_drift
    if not material_correct:
        failures.append(f"material_drift: expected {fixture.expected_material_drift}, got {result.material_drift}")

    actual_drifts = {item.drift_type: item for item in result.drift_items}
    drift_matches = []
    approval_matches = []
    for expected in fixture.expected_drifts:
        actual = actual_drifts.get(expected.drift_type)
        matched = actual is not None
        drift_matches.append(matched)
        if not matched:
            failures.append(f"drift_type missing: {expected.drift_type}")
            approval_matches.append(False)
            continue
        if expected.severity is not None and actual.severity != expected.severity:
            failures.append(f"{expected.drift_type}.severity: expected {expected.severity}, got {actual.severity}")
            matched = False
        if expected.requires_approval is not None and actual.requires_approval != expected.requires_approval:
            failures.append(
                f"{expected.drift_type}.requires_approval: expected {expected.requires_approval}, got {actual.requires_approval}"
            )
            matched = False
        gate_matched = True
        if expected.approval_gate_type is not None and actual.approval_gate_type != expected.approval_gate_type:
            failures.append(
                f"{expected.drift_type}.approval_gate_type: expected {expected.approval_gate_type}, got {actual.approval_gate_type}"
            )
            gate_matched = False
        approval_matches.append(gate_matched)
        drift_matches[-1] = matched

    for absent in fixture.absent_drift_types:
        if absent in actual_drifts:
            failures.append(f"drift_type should be absent: {absent}")
            drift_matches.append(False)

    confidence_sane = fixture.expected_confidence_band.min <= result.confidence_score <= fixture.expected_confidence_band.max
    if not confidence_sane:
        failures.append(
            "confidence_score: expected "
            f"{fixture.expected_confidence_band.min}-{fixture.expected_confidence_band.max}, got {result.confidence_score}"
        )

    amount_matches = []
    for key, expected_value in fixture.expected_detected_terms.items():
        actual_value = result.detected_terms.get(key)
        matched = _money_equal(actual_value, expected_value)
        amount_matches.append(matched)
        if not matched:
            failures.append(f"detected_terms.{key}: expected {expected_value}, got {actual_value}")

    return ClosingEvaluationCaseResult(
        name=fixture.name,
        passed=not failures,
        status_correct=status_correct,
        material_drift_correct=material_correct,
        drift_detection_correctness=_ratio(sum(1 for match in drift_matches if match), len(drift_matches)),
        approval_gate_correctness=_ratio(sum(1 for match in approval_matches if match), len(approval_matches)),
        confidence_calibration_sane=confidence_sane,
        detected_amount_correctness=_ratio(sum(1 for match in amount_matches if match), len(amount_matches)),
        failures=failures,
    )


def _money_equal(actual: Any, expected: Any, tolerance: float = 0.01) -> bool:
    if actual is None or expected is None:
        return actual is expected
    return abs(float(actual) - float(expected)) <= tolerance


def _ratio(numerator: int, denominator: int) -> float:
    if denominator == 0:
        return 1.0
    return round(numerator / denominator, 4)


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate deterministic closing audits against golden fixtures.")
    parser.add_argument("--fixtures", type=Path, default=default_fixture_path())
    args = parser.parse_args()
    report = asyncio.run(evaluate_closing_fixtures(args.fixtures))
    print(json.dumps(report.model_dump(mode="json"), indent=2, sort_keys=True))
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
