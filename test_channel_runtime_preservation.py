from pathlib import Path

from services.evaluation.channel_runtime_preservation import (
    LIVE_PROVIDER_NAMES,
    evaluate_channel_runtime_preservation,
)


REPO_ROOT = Path(__file__).resolve().parent


def test_channel_runtime_preservation_smoke_passes_current_repo():
    report = evaluate_channel_runtime_preservation(REPO_ROOT)

    assert report.passed, {
        check.name: check.failures
        for check in report.checks
        if not check.passed
    }


def test_channel_runtime_preservation_blocks_live_execution_providers():
    report = evaluate_channel_runtime_preservation(REPO_ROOT)
    provider_check = next(check for check in report.checks if check.name == "execution_provider_boundary")
    blocked_results = provider_check.details["blocked_results"]

    assert set(blocked_results) == LIVE_PROVIDER_NAMES
    for provider_result in blocked_results.values():
        assert provider_result == {
            "adapter": "blocked",
            "status": "blocked",
            "allowed": False,
            "external_provider_called": False,
            "outbound_record_created": False,
        }
