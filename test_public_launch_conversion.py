from pathlib import Path

from services.evaluation.public_launch_conversion import evaluate_public_launch_conversion


REPO_ROOT = Path(__file__).resolve().parent


def test_public_launch_conversion_audit_passes_current_repo():
    report = evaluate_public_launch_conversion(REPO_ROOT)

    assert report.passed, {
        check.name: check.failures
        for check in report.checks
        if not check.passed
    }


def test_public_launch_conversion_keeps_clear_post_audit_ctas():
    report = evaluate_public_launch_conversion(REPO_ROOT)
    post_audit_check = next(check for check in report.checks if check.name == "post_audit_conversion_path")

    assert post_audit_check.passed
    assert post_audit_check.details["copy_audit_link_label_count"] >= 2


def test_public_launch_conversion_uses_canonical_pricing_ctas():
    report = evaluate_public_launch_conversion(REPO_ROOT)
    entrypoint_check = next(check for check in report.checks if check.name == "public_marketing_entrypoints")

    assert entrypoint_check.passed
    assert entrypoint_check.details["pricing_ctas"] == {
        "autopilot_buy": {
            "cta_label": "Start Autopilot Buy",
            "href": "/auth?mode=create&next=/app/requests/new",
        },
        "closing_shield_only": {
            "cta_label": "Review paperwork",
            "href": "/auth?mode=create&next=/app",
        },
        "deal_check_pass": {
            "cta_label": "Start deal check",
            "href": "/auth?mode=create&next=/app/requests/new",
        },
        "free_quote_audit": {
            "cta_label": "Audit my quote",
            "href": "/audit",
        },
    }
