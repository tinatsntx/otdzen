from pathlib import Path

from services.evaluation.live_email_provider_design_gate import evaluate_live_email_provider_design_gate


REPO_ROOT = Path(__file__).resolve().parent


def test_live_email_provider_design_gate_passes_current_repo():
    report = evaluate_live_email_provider_design_gate(REPO_ROOT)

    assert report.passed, {
        check.name: check.failures
        for check in report.checks
        if not check.passed
    }


def test_live_email_provider_design_gate_keeps_autopilot_email_providers_blocked():
    report = evaluate_live_email_provider_design_gate(REPO_ROOT)
    boundary_check = next(check for check in report.checks if check.name == "autopilot_email_provider_boundary")

    assert boundary_check.passed
    assert boundary_check.details["registry"]["approved_registered_provider_names"] == ["noop"]
    assert set(boundary_check.details["blocked_results"]) == {"private_email", "sendgrid"}
    for provider_name, result in boundary_check.details["blocked_results"].items():
        assert result["adapter"] == "blocked", provider_name
        assert result["status"] == "blocked", provider_name
        assert result["allowed"] is False, provider_name
        assert result["external_provider_called"] is False, provider_name
        assert result["outbound_record_created"] is False, provider_name


def test_live_email_provider_design_gate_does_not_require_provider_secrets_in_ci():
    report = evaluate_live_email_provider_design_gate(REPO_ROOT)
    config_check = next(check for check in report.checks if check.name == "configuration_and_secret_boundary")

    assert config_check.passed
    assert config_check.details["ci_secret_hits"] == {
        ".github/workflows/ci.yml": [],
        ".github/workflows/pre-live-release-gate.yml": [],
    }
    assert config_check.details["render_provider_values"] == ["sendgrid", "sendgrid"]
