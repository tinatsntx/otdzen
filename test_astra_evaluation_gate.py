"""Regressions found while reviewing the funded Astra validation receipts."""

import json
import sys

import pytest

from services.evaluation import astra_migration as evaluation


def voice_row(**updates):
    return {
        "case": "voice-inbound-00",
        "repeat": 0,
        "assertions_passed": True,
        "model_completed": True,
        "elapsed_seconds": 2.0,
        **updates,
    }


@pytest.mark.parametrize(
    "case,elapsed,provider_ms",
    [("voice-inbound-00", 3.187, 2953), ("voice-outbound-10", 2.60, 2440)],
)
def test_sdk_success_cannot_hide_client_setup_over_the_deadline(
    case, elapsed, provider_ms
):
    # The inbound values are a saved completed call. Its SDK timer passed while
    # the full application call missed the production wrapper's deadline.
    row = voice_row(
        case=case,
        elapsed_seconds=elapsed,
        provider_events=[{"outcome": "success", "duration_ms": provider_ms}],
    )
    grade = evaluation.grade_receipt(row)
    assert grade["release_checks"]["model_completed"]
    assert grade["release_checks"]["whole_call_deadline"] is False
    assert grade["case_passed"] is False


def test_fast_scripted_fallback_cannot_pass_as_a_model_reply():
    row = voice_row(model_completed=False, synthetic_result="Please send a written quote.")
    assert evaluation.grade_receipt(row)["case_passed"] is False


@pytest.mark.parametrize("elapsed", [None, float("nan"), float("inf"), -1, True])
def test_missing_or_invalid_timing_cannot_pass(elapsed):
    assert evaluation.grade_receipt(voice_row(elapsed_seconds=elapsed))["case_passed"] is False


@pytest.mark.parametrize("total,compatible", [(31900, False), (0, False), (31000, True)])
def test_incomplete_parser_fixture_requires_monetary_baseline_review(total, compatible):
    # All three candidate repetitions passed the old price/ambiguity assertion.
    # Neither candidate variant matched the baseline's incomplete subtotal.
    row = {
        "case": "parser-ambiguous-1",
        "assertions_passed": True,
        "model_completed": True,
        "synthetic_result": {
            "vehicle_price": 31000,
            "out_the_door_total": total,
            "dealer_discount": 0,
            "manufacturer_incentives": 0,
            "is_ambiguous": True,
        },
    }
    assert evaluation.grade_receipt(row)["case_passed"] is compatible
    row["synthetic_result"]["is_ambiguous"] = False
    assert evaluation.grade_receipt(row)["case_passed"] is False


def test_resume_requires_current_evaluator_and_passing_deadline():
    hashes = {"services/messaging/voice_agent.py": "unchanged-provider"}
    row = voice_row(source_hashes=hashes, evaluation_hash="new", case_passed=True)
    assert evaluation.resumable_cases([row], hashes, "new") == {(row["case"], 0)}
    assert evaluation.resumable_cases([row], hashes, "changed-assertions") == set()
    assert evaluation.resumable_cases([row], {}, "new") == set()
    row.pop("evaluation_hash")  # Historical weak assertions are not reusable.
    assert evaluation.resumable_cases([row], hashes, "new") == set()
    row.update(evaluation_hash="new", elapsed_seconds=3.187)
    assert evaluation.resumable_cases([row], hashes, "new") == set()


def test_review_cli_preserves_receipts_and_ledger_without_provider_access(
    tmp_path, monkeypatch, capsys
):
    receipt = tmp_path / "candidate-voice.jsonl"
    rows = [
        voice_row(),
        voice_row(repeat=1, elapsed_seconds=3.187),
        voice_row(repeat=2, model_completed=False),
    ]
    original = "\n".join(json.dumps(row) for row in rows) + "\n"
    receipt.write_text(original, encoding="utf-8")
    ledger = tmp_path / "budget.json"
    ledger.write_text(
        '{"unknown_charges_must_remain_reserved": 5.3994}', encoding="utf-8"
    )
    ledger_before = ledger.read_bytes()

    def forbidden(*args, **kwargs):
        pytest.fail("Review must not load the billing meter or call providers")

    monkeypatch.setattr(evaluation, "Meter", forbidden)
    monkeypatch.setattr(evaluation, "install_meter", forbidden)
    monkeypatch.setattr(evaluation, "run", forbidden)
    monkeypatch.setattr(
        sys, "argv",
        [
            "astra_migration", "--phase", "candidate", "--group", "voice",
            "--review-only", "--output", str(tmp_path),
        ],
    )
    evaluation.main()
    report = json.loads(capsys.readouterr().out)
    assert report["attempted"] == 3 and report["passed"] == 1
    assert report["cases"]["voice-inbound-00"]["failed_checks"] == {
        "whole_call_deadline": 1, "model_completed": 1
    }
    assert receipt.read_text(encoding="utf-8") == original
    assert ledger.read_bytes() == ledger_before
