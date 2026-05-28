import asyncio
from pathlib import Path

from packages.core.enums import FeeLineType
from services.evaluation.quote_parser import evaluate_quote_fixtures, load_quote_fixtures, normalized_quote_from_parse
from services.ingest.parser import parse_quote_text


FIXTURE_PATH = Path("tests/fixtures/quotes/golden_quotes.json")


def test_golden_quote_evaluation_harness_passes_all_fixtures():
    report = asyncio.run(evaluate_quote_fixtures(FIXTURE_PATH))

    assert report.passed is True
    assert report.fixture_count == 10
    assert report.field_extraction_correctness == 1
    assert report.total_otd_correctness == 1
    assert report.fee_line_classification_correctness == 1
    assert report.suspicious_fee_detection_correctness == 1
    assert report.needs_clarification_correctness == 1
    assert report.schema_validity == 1


def test_parser_strict_schema_and_missing_total_clarification():
    fixture = next(item for item in load_quote_fixtures(FIXTURE_PATH) if item.name == "missing_total_otd")
    parsed = asyncio.run(parse_quote_text(fixture.input_text))
    normalized = normalized_quote_from_parse(parsed)

    assert normalized.total_otd == fixture.expected.total_otd
    assert normalized.needs_clarification is True
    assert normalized.confidence_score < 0.9
    assert normalized.model_dump().keys() == {
        "msrp",
        "sale_price",
        "dealer_discount",
        "incentives",
        "dealer_add_ons",
        "doc_fee",
        "tax",
        "title_registration",
        "other_fees",
        "total_otd",
        "confidence_score",
        "needs_clarification",
        "clarification_reason",
        "fee_lines",
    }


def test_parser_keeps_dealer_fees_separate_from_tax_title_registration():
    fixture = next(item for item in load_quote_fixtures(FIXTURE_PATH) if item.name == "tax_title_registration_separated")
    parsed = asyncio.run(parse_quote_text(fixture.input_text))
    normalized = normalized_quote_from_parse(parsed)

    assert normalized.doc_fee == 225
    assert normalized.tax == 2600
    assert normalized.title_registration == 210
    assert normalized.dealer_add_ons == 0


def test_parser_flags_finance_conditioned_incentives_without_treating_them_as_unconditional():
    fixture = next(item for item in load_quote_fixtures(FIXTURE_PATH) if item.name == "finance_conditioned_rebate")
    parsed = asyncio.run(parse_quote_text(fixture.input_text))

    assert parsed.manufacturer_incentives == 0
    assert parsed.is_ambiguous is True
    assert any(fee.type == FeeLineType.FINANCE_CONDITION and fee.is_suspicious for fee in parsed.fees)


def test_parser_flags_ambiguous_package_high_doc_fee_and_low_confidence_non_itemized_quotes():
    protection = asyncio.run(parse_quote_text(
        next(item for item in load_quote_fixtures(FIXTURE_PATH) if item.name == "ambiguous_protection_package").input_text
    ))
    high_doc = asyncio.run(parse_quote_text(
        next(item for item in load_quote_fixtures(FIXTURE_PATH) if item.name == "high_doc_fee").input_text
    ))
    non_itemized = asyncio.run(parse_quote_text(
        next(item for item in load_quote_fixtures(FIXTURE_PATH) if item.name == "non_itemized_worksheet").input_text
    ))

    assert any("Protection package" in fee.label and fee.is_suspicious for fee in protection.fees)
    assert any(fee.type == FeeLineType.DOC and fee.is_suspicious for fee in high_doc.fees)
    assert non_itemized.parse_confidence < 0.5
    assert non_itemized.is_ambiguous is True
