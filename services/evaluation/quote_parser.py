from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from packages.core.enums import FeeLineType
from packages.schemas.core import FeeLineOut, QuoteParseResult
from services.ingest.parser import parse_quote_text, summarize_quote_components


class ConfidenceBand(BaseModel):
    min: float = Field(ge=0, le=1)
    max: float = Field(ge=0, le=1)


class ExpectedFeeLine(BaseModel):
    fee_type: str
    label_contains: str | None = None
    amount: float | None = None
    is_mandatory: bool | None = None
    is_suspicious: bool | None = None


class ExpectedNormalizedQuote(BaseModel):
    msrp: float | None = None
    sale_price: float | None = None
    dealer_discount: float = 0
    incentives: float = 0
    dealer_add_ons: float = 0
    doc_fee: float = 0
    tax: float = 0
    title_registration: float = 0
    other_fees: float = 0
    total_otd: float = 0


class QuoteGoldenFixture(BaseModel):
    name: str
    input_text: str
    expected: ExpectedNormalizedQuote
    expected_fee_lines: list[ExpectedFeeLine] = Field(default_factory=list)
    expected_suspicious_flags: list[str] = Field(default_factory=list)
    expected_confidence_band: ConfidenceBand
    expected_needs_clarification: bool
    expected_clarification_reason: str | None = None
    expected_vin: str | None = None
    expected_valid_until: str | None = None
    expected_conditions_contain: list[str] = Field(default_factory=list)


class StrictNormalizedFeeLine(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str
    amount: float
    fee_type: str
    is_mandatory: bool
    is_suspicious: bool


class StrictNormalizedQuote(BaseModel):
    model_config = ConfigDict(extra="forbid")

    msrp: float | None
    sale_price: float | None
    dealer_discount: float
    incentives: float
    dealer_add_ons: float
    doc_fee: float
    tax: float
    title_registration: float
    other_fees: float
    total_otd: float
    confidence_score: float
    needs_clarification: bool
    clarification_reason: str | None
    fee_lines: list[StrictNormalizedFeeLine]


class QuoteEvaluationCaseResult(BaseModel):
    name: str
    passed: bool
    field_extraction_correctness: float
    total_otd_correct: bool
    fee_line_classification_correctness: float
    suspicious_fee_detection_correctness: float
    confidence_calibration_sane: bool
    needs_clarification_correct: bool
    schema_valid: bool
    failures: list[str] = Field(default_factory=list)


class QuoteEvaluationReport(BaseModel):
    passed: bool
    fixture_count: int
    field_extraction_correctness: float
    total_otd_correctness: float
    fee_line_classification_correctness: float
    suspicious_fee_detection_correctness: float
    confidence_calibration_correctness: float
    needs_clarification_correctness: float
    schema_validity: float
    cases: list[QuoteEvaluationCaseResult]


def default_fixture_path() -> Path:
    return Path.cwd() / "tests" / "fixtures" / "quotes" / "golden_quotes.json"


def load_quote_fixtures(path: Path | None = None) -> list[QuoteGoldenFixture]:
    fixture_path = path or default_fixture_path()
    payload = json.loads(fixture_path.read_text(encoding="utf-8"))
    if not isinstance(payload, list):
        raise ValueError("Quote fixture file must contain a JSON array")
    return [QuoteGoldenFixture.model_validate(item) for item in payload]


def normalized_quote_from_parse(parsed: QuoteParseResult) -> StrictNormalizedQuote:
    totals = summarize_quote_components(parsed)
    clarification_reason = None
    if parsed.is_ambiguous:
        clarification_reason = "Quote needs clarification before buyer-visible comparison."
    return StrictNormalizedQuote(
        msrp=parsed.msrp,
        sale_price=parsed.vehicle_price,
        dealer_discount=parsed.dealer_discount,
        incentives=parsed.manufacturer_incentives,
        dealer_add_ons=totals.dealer_addons_total,
        doc_fee=totals.doc_fee,
        tax=totals.tax,
        title_registration=totals.registration,
        other_fees=totals.other_fees_total,
        total_otd=parsed.out_the_door_total,
        confidence_score=parsed.parse_confidence,
        needs_clarification=parsed.is_ambiguous,
        clarification_reason=clarification_reason,
        fee_lines=[
            StrictNormalizedFeeLine(
                label=fee.label,
                amount=fee.amount,
                fee_type=_fee_type_value(fee),
                is_mandatory=fee.is_mandatory,
                is_suspicious=fee.is_suspicious,
            )
            for fee in parsed.fees
        ],
    )


async def evaluate_quote_fixtures(path: Path | None = None) -> QuoteEvaluationReport:
    fixtures = load_quote_fixtures(path)
    cases = [await evaluate_quote_fixture(fixture) for fixture in fixtures]
    count = len(cases) or 1
    return QuoteEvaluationReport(
        passed=all(case.passed for case in cases),
        fixture_count=len(cases),
        field_extraction_correctness=round(sum(case.field_extraction_correctness for case in cases) / count, 4),
        total_otd_correctness=round(sum(1 for case in cases if case.total_otd_correct) / count, 4),
        fee_line_classification_correctness=round(sum(case.fee_line_classification_correctness for case in cases) / count, 4),
        suspicious_fee_detection_correctness=round(sum(case.suspicious_fee_detection_correctness for case in cases) / count, 4),
        confidence_calibration_correctness=round(sum(1 for case in cases if case.confidence_calibration_sane) / count, 4),
        needs_clarification_correctness=round(sum(1 for case in cases if case.needs_clarification_correct) / count, 4),
        schema_validity=round(sum(1 for case in cases if case.schema_valid) / count, 4),
        cases=cases,
    )


async def evaluate_quote_fixture(fixture: QuoteGoldenFixture) -> QuoteEvaluationCaseResult:
    failures: list[str] = []
    parsed = await parse_quote_text(fixture.input_text)
    normalized = normalized_quote_from_parse(parsed)
    schema_valid = True
    actual = normalized.model_dump()

    field_names = [
        "msrp",
        "sale_price",
        "dealer_discount",
        "incentives",
        "dealer_add_ons",
        "doc_fee",
        "tax",
        "title_registration",
        "other_fees",
    ]
    correct_fields = 0
    expected_fields = fixture.expected.model_dump()
    for field_name in field_names:
        if _money_equal(actual[field_name], expected_fields[field_name]):
            correct_fields += 1
        else:
            failures.append(
                f"{field_name}: expected {expected_fields[field_name]!r}, got {actual[field_name]!r}"
            )

    total_otd_correct = _money_equal(normalized.total_otd, fixture.expected.total_otd)
    if not total_otd_correct:
        failures.append(f"total_otd: expected {fixture.expected.total_otd}, got {normalized.total_otd}")

    fee_line_matches = [_fee_line_matches(normalized.fee_lines, expected) for expected in fixture.expected_fee_lines]
    fee_line_correctness = _ratio(sum(1 for matched in fee_line_matches if matched), len(fee_line_matches))
    if not all(fee_line_matches):
        failures.append("fee_line_classification: one or more expected fee lines were not matched")

    suspicious_matches = [
        any(flag.lower() in line.label.lower() for line in normalized.fee_lines if line.is_suspicious)
        for flag in fixture.expected_suspicious_flags
    ]
    suspicious_correctness = _ratio(sum(1 for matched in suspicious_matches if matched), len(suspicious_matches))
    if not all(suspicious_matches):
        failures.append("suspicious_flags: one or more expected suspicious labels were not flagged")

    confidence_sane = fixture.expected_confidence_band.min <= normalized.confidence_score <= fixture.expected_confidence_band.max
    if not confidence_sane:
        failures.append(
            "confidence_score: expected "
            f"{fixture.expected_confidence_band.min}-{fixture.expected_confidence_band.max}, got {normalized.confidence_score}"
        )

    clarification_correct = normalized.needs_clarification == fixture.expected_needs_clarification
    if not clarification_correct:
        failures.append(
            f"needs_clarification: expected {fixture.expected_needs_clarification}, got {normalized.needs_clarification}"
        )

    if fixture.expected_clarification_reason and fixture.expected_clarification_reason not in (
        normalized.clarification_reason or ""
    ):
        failures.append("clarification_reason: expected configured text was not present")

    if fixture.expected_vin is not None:
        if (parsed.vin or "") != fixture.expected_vin:
            failures.append(f"vin: expected {fixture.expected_vin!r}, got {parsed.vin!r}")
    if fixture.expected_valid_until is not None:
        if (parsed.valid_until or "") != fixture.expected_valid_until:
            failures.append(
                f"valid_until: expected {fixture.expected_valid_until!r}, got {parsed.valid_until!r}"
            )
    for expected_condition in fixture.expected_conditions_contain:
        if not any(
            expected_condition.lower() in condition.lower()
            for condition in parsed.conditions
        ):
            failures.append(
                f"conditions: expected a condition containing {expected_condition!r}"
            )

    return QuoteEvaluationCaseResult(
        name=fixture.name,
        passed=not failures and schema_valid,
        field_extraction_correctness=round(correct_fields / len(field_names), 4),
        total_otd_correct=total_otd_correct,
        fee_line_classification_correctness=fee_line_correctness,
        suspicious_fee_detection_correctness=suspicious_correctness,
        confidence_calibration_sane=confidence_sane,
        needs_clarification_correct=clarification_correct,
        schema_valid=schema_valid,
        failures=failures,
    )


def _fee_type_value(fee: FeeLineOut) -> str:
    raw_type = fee.type
    if isinstance(raw_type, FeeLineType):
        return raw_type.value
    return str(raw_type)


def _fee_line_matches(lines: list[StrictNormalizedFeeLine], expected: ExpectedFeeLine) -> bool:
    for line in lines:
        if line.fee_type != expected.fee_type:
            continue
        if expected.label_contains and expected.label_contains.lower() not in line.label.lower():
            continue
        if expected.amount is not None and not _money_equal(line.amount, expected.amount):
            continue
        if expected.is_mandatory is not None and line.is_mandatory != expected.is_mandatory:
            continue
        if expected.is_suspicious is not None and line.is_suspicious != expected.is_suspicious:
            continue
        return True
    return False


def _money_equal(actual: Any, expected: Any, tolerance: float = 0.01) -> bool:
    if actual is None or expected is None:
        return actual is expected
    return abs(float(actual) - float(expected)) <= tolerance


def _ratio(numerator: int, denominator: int) -> float:
    if denominator == 0:
        return 1.0
    return round(numerator / denominator, 4)


def main() -> int:
    parser = argparse.ArgumentParser(description="Evaluate deterministic quote parsing against golden fixtures.")
    parser.add_argument("--fixtures", type=Path, default=default_fixture_path())
    args = parser.parse_args()
    report = asyncio.run(evaluate_quote_fixtures(args.fixtures))
    print(json.dumps(report.model_dump(mode="json"), indent=2, sort_keys=True))
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
