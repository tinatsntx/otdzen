from pathlib import Path

from services.evaluation.billing_checkout_boundary import (
    EXPECTED_PLANNED_BILLING_PROVIDER,
    EXPECTED_STRIPE_API_VERSION,
    EXPECTED_PRICING_PACKAGES,
    evaluate_billing_checkout_boundary,
)


REPO_ROOT = Path(__file__).resolve().parent


def test_billing_checkout_boundary_gate_passes_current_repo():
    report = evaluate_billing_checkout_boundary(REPO_ROOT)

    assert report.passed, {
        check.name: check.failures
        for check in report.checks
        if not check.passed
    }


def test_billing_checkout_boundary_records_public_plan_and_autopilot_activation_gate():
    report = evaluate_billing_checkout_boundary(REPO_ROOT)
    checks = {check.name: check for check in report.checks}

    pricing_check = checks["launch_pricing_catalog"]
    assert pricing_check.details["planned_billing_provider"] == EXPECTED_PLANNED_BILLING_PROVIDER
    assert {
        package_id: details["price_cents"]
        for package_id, details in pricing_check.details["packages"].items()
    } == EXPECTED_PRICING_PACKAGES

    future_contract_check = checks["future_stripe_checkout_contract"]
    assert future_contract_check.details["phase"] == "design_gate_only"
    assert future_contract_check.details["provider"] == EXPECTED_PLANNED_BILLING_PROVIDER
    assert future_contract_check.details["stripe_api_version"] == EXPECTED_STRIPE_API_VERSION
    assert future_contract_check.details["recommended_surface"] == "checkout_sessions"
    assert future_contract_check.details["mode"] == "payment"
    assert "checkout session creation" in future_contract_check.details["blocked_current_phase"]
    assert "entitlement enforcement" in future_contract_check.details["blocked_current_phase"]

    dependency_check = checks["current_phase_provider_dependencies"]
    assert not dependency_check.failures

    runtime_check = checks["current_phase_runtime_surface"]
    assert runtime_check.details["api_route_hits"] == []
    assert runtime_check.details["next_route_hits"] == []
    assert runtime_check.details["runtime_hits"] == {}
    assert "/api/identity/verification-session" in runtime_check.details["approved_autopilot_api_routes"]
    assert "/api/buyer/sms-consent" in runtime_check.details["approved_autopilot_api_routes"]
    assert "/api/webhooks/sms" in runtime_check.details["approved_autopilot_api_routes"]
    assert "/api/vehicle-requests/{request_id}/autopilot-payment-gate/checkout" in runtime_check.details["approved_autopilot_api_routes"]
    assert "services/identity/stripe_identity.py" in runtime_check.details["approved_autopilot_runtime_files"]
    assert "services/billing/autopilot_activation.py" in runtime_check.details["approved_autopilot_runtime_hits"]
    assert "OTDZEN_STRIPE_SECRET_KEY" in runtime_check.details["approved_autopilot_env_hits"][".env.example"]
