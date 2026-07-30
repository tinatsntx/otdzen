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


def test_live_email_provider_design_gate_separates_code_and_production_eligibility():
    report = evaluate_live_email_provider_design_gate(REPO_ROOT)
    boundary_check = next(check for check in report.checks if check.name == "autopilot_email_provider_boundary")

    assert boundary_check.passed
    assert boundary_check.details["registry"]["approved_registered_provider_names"] == ["noop"]
    assert set(boundary_check.details["code_eligible_entries"]) == {
        "private_email",
        "sendgrid",
    }
    for provider_name, entry in boundary_check.details[
        "code_eligible_entries"
    ].items():
        assert entry["approval_status"] == "approved", provider_name
        assert entry["approved_channels"] == ["email"], provider_name
        assert entry["live_outbound_enabled"] is True, provider_name
        assert entry["external_provider_enabled"] is True, provider_name
        assert entry["creates_outbound_records"] is True, provider_name
    assert all(
        boundary_check.details["operational_blockers"][provider_name]
        for provider_name in ("private_email", "sendgrid")
    )


def test_live_email_provider_design_gate_does_not_require_provider_secrets_in_ci():
    report = evaluate_live_email_provider_design_gate(REPO_ROOT)
    config_check = next(check for check in report.checks if check.name == "configuration_and_secret_boundary")

    assert config_check.passed
    assert config_check.details["ci_secret_hits"] == {
        ".github/workflows/ci.yml": [],
        ".github/workflows/pre-live-release-gate.yml": [],
    }
    assert config_check.details["render_provider_values"] == ["sendgrid", "sendgrid"]
