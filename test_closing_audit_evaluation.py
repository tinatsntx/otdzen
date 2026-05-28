import asyncio

from services.evaluation.closing_audit import evaluate_closing_fixtures


def test_closing_audit_golden_fixtures_pass():
    report = asyncio.run(evaluate_closing_fixtures())
    assert report.passed is True
    assert report.fixture_count >= 15
    assert report.drift_detection_correctness == 1.0
    assert report.approval_gate_correctness == 1.0
