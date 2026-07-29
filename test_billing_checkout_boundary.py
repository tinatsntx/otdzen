from pathlib import Path

import services.evaluation.billing_checkout_boundary as billing_boundary
from services.evaluation.billing_checkout_boundary import (
    EXPECTED_CHECKOUT_PACKAGE_IDS,
    EXPECTED_PLANNED_BILLING_PROVIDER,
    EXPECTED_PRICING_PACKAGES,
    EXPECTED_RENDER_ROLLOUT_MODE,
    EXPECTED_STRIPE_API_VERSION,
    PACKAGE_CHECKOUT_MODE_KEY,
    PACKAGE_CHECKOUT_ROUTE,
    PACKAGE_CHECKOUT_WEBHOOK_ROUTE,
    PURCHASE_DETAIL_ROUTE,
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


def test_billing_checkout_boundary_records_live_safety_contract():
    report = evaluate_billing_checkout_boundary(REPO_ROOT)
    checks = {check.name: check for check in report.checks}

    pricing = checks["launch_pricing_catalog"]
    assert pricing.details["planned_billing_provider"] == EXPECTED_PLANNED_BILLING_PROVIDER
    assert {
        package_id: details["price_cents"]
        for package_id, details in pricing.details["packages"].items()
    } == EXPECTED_PRICING_PACKAGES
    assert pricing.details["generic_checkout_package_ids"] == sorted(EXPECTED_CHECKOUT_PACKAGE_IDS)

    checkout = checks["server_authoritative_checkout"]
    assert checkout.details["api_routes"] == {
        PACKAGE_CHECKOUT_ROUTE: ["POST"],
        PURCHASE_DETAIL_ROUTE: ["GET"],
        PACKAGE_CHECKOUT_WEBHOOK_ROUTE: ["POST"],
    }

    rollout = checks["limited_live_checkout_rollout"]
    assert rollout.details["package_checkout_mode"] == {
        ".env.example": "disabled",
        "render.yaml": "live",
    }
    assert rollout.details["entitlement_enforcement"] == {
        ".env.example": "false",
        "render.yaml": "true",
    }
    assert rollout.details["checkout_rollout_mode"] == {
        ".env.example": "public",
        "render.yaml": EXPECTED_RENDER_ROLLOUT_MODE,
    }
    assert PACKAGE_CHECKOUT_MODE_KEY

    webhook = checks["signed_idempotent_webhooks"]
    assert webhook.details["webhook_route"] == PACKAGE_CHECKOUT_WEBHOOK_ROUTE
    assert checks["purchase_snapshot_entitlement_safety"].passed
    assert EXPECTED_STRIPE_API_VERSION == "2026-02-25.clover"


def test_billing_checkout_boundary_rejects_an_unsafe_rollout(monkeypatch):
    monkeypatch.setattr(
        billing_boundary,
        "_environment_value",
        lambda _path, _key, _failures: "public",
    )

    check = billing_boundary._check_limited_live_checkout_rollout(REPO_ROOT)

    assert not check.passed
    assert any(PACKAGE_CHECKOUT_MODE_KEY in failure for failure in check.failures)
