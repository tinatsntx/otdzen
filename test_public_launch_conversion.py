from pathlib import Path

import pytest

from services.evaluation import public_launch_conversion
from services.evaluation.public_launch_conversion import evaluate_public_launch_conversion


REPO_ROOT = Path(__file__).resolve().parent


@pytest.mark.parametrize("word", ["haggle", "NEGOTIATES", "Autopilot"])
def test_homepage_hero_rejects_automated_negotiation_copy(monkeypatch, word):
    read_text = public_launch_conversion._read_text

    def changed_copy(path, failures):
        text = read_text(path, failures)
        if path.name == "marketingCopy.ts":
            text = text.replace("Counter with confidence.", f"Counter with confidence. {word}", 1)
        return text

    monkeypatch.setattr(public_launch_conversion, "_read_text", changed_copy)
    check = public_launch_conversion._check_homepage_sales_rewrite_copy(REPO_ROOT)
    assert not check.passed
    assert any("homepage hero contains forbidden copy" in failure for failure in check.failures)


def test_homepage_hero_wording_guard_is_scoped_to_hero(monkeypatch):
    read_text = public_launch_conversion._read_text

    def changed_copy(path, failures):
        text = read_text(path, failures)
        if path.name == "marketingCopy.ts":
            text = text.replace('supportingLine: "Not a lead form.', 'supportingLine: "Autopilot negotiates haggle. Not a lead form.', 1)
        return text

    monkeypatch.setattr(public_launch_conversion, "_read_text", changed_copy)
    assert public_launch_conversion._check_homepage_sales_rewrite_copy(REPO_ROOT).passed


def test_clean_number_step_cannot_revert_to_autopilot_counters(monkeypatch):
    read_text = public_launch_conversion._read_text

    def changed_copy(path, failures):
        text = read_text(path, failures)
        if path.name == "marketingCopy.ts":
            text = text.replace('"Counters you send"', '"Autopilot counters"', 1)
        return text

    monkeypatch.setattr(public_launch_conversion, "_read_text", changed_copy)
    check = public_launch_conversion._check_homepage_sales_rewrite_copy(REPO_ROOT)
    assert not check.passed
    assert "Clean Number steps must include Counters you send" in check.failures
    assert "Clean Number steps still promise Autopilot counters" in check.failures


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
    assert post_audit_check.details["save_audit_label_count"] >= 1


def test_public_launch_conversion_covers_mobile_audit_cta_upload_flow():
    report = evaluate_public_launch_conversion(REPO_ROOT)
    mobile_check = next(check for check in report.checks if check.name == "public_audit_mobile_cta_upload_flow")

    assert mobile_check.passed
    assert mobile_check.details["h1_count"] == 1
    assert mobile_check.details["mobile_viewport_markers"] == ["375", "390", "430"]


def test_public_launch_conversion_uses_canonical_pricing_ctas():
    report = evaluate_public_launch_conversion(REPO_ROOT)
    entrypoint_check = next(check for check in report.checks if check.name == "public_marketing_entrypoints")

    assert entrypoint_check.passed
    assert entrypoint_check.details["pricing_ctas"] == {
        "autopilot_buy": {
            "cta_label": "Apply for the $99 Texas pilot",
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


def test_public_launch_conversion_covers_full_public_path():
    report = evaluate_public_launch_conversion(REPO_ROOT)
    path_check = next(check for check in report.checks if check.name == "public_conversion_path_smoke")

    assert path_check.passed
    assert path_check.details["routes"] == [
        "/",
        "/audit",
        "/app/requests/new?public_audit=...",
        "/app/requests/[id]",
    ]


def test_public_launch_conversion_requires_combined_autopilot_plan_prop():
    request_detail = (
        REPO_ROOT
        / "apps"
        / "web"
        / "src"
        / "app"
        / "app"
        / "requests"
        / "[id]"
        / "page.tsx"
    ).read_text(encoding="utf-8")

    assert "autopilot-outreach-plan" in request_detail
    assert "initialOutreachPlan={autopilotOutreachPlan}" in request_detail
    assert "initialAuthorization=" not in request_detail


def test_public_launch_conversion_covers_homepage_sales_rewrite_copy():
    report = evaluate_public_launch_conversion(REPO_ROOT)
    rewrite_check = next(check for check in report.checks if check.name == "homepage_sales_rewrite_copy")

    assert rewrite_check.passed
    assert rewrite_check.details["h1_count"] == 1
    assert rewrite_check.details["deal_check_primary"] is True
    assert rewrite_check.details["render_binding_count"] >= 30
    assert rewrite_check.details["required_marker_count"] >= 20


def test_public_launch_conversion_copy_guardrails_hold():
    report = evaluate_public_launch_conversion(REPO_ROOT)
    guardrail_check = next(check for check in report.checks if check.name == "public_launch_copy_guardrails")

    assert guardrail_check.passed
    assert guardrail_check.details["forbidden_phrase_count"] >= 10
    assert guardrail_check.details["deal_check_required_phrase_count"] == 3


def test_public_launch_conversion_covers_growth_funnel_hardening():
    report = evaluate_public_launch_conversion(REPO_ROOT)
    growth_check = next(check for check in report.checks if check.name == "growth_funnel_hardening")

    assert growth_check.passed
    assert growth_check.details["pricing_package_count"] >= 4
    assert growth_check.details["allowed_growth_property_count"] == 26


def test_public_launch_conversion_covers_meta_pixel_base_code():
    layout = (REPO_ROOT / "apps" / "web" / "src" / "app" / "layout.tsx").read_text(encoding="utf-8")
    component = (REPO_ROOT / "apps" / "web" / "src" / "components" / "MetaPixel.tsx").read_text(encoding="utf-8")
    env_example = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    render_yaml = (REPO_ROOT / "render.yaml").read_text(encoding="utf-8")

    assert "<MetaPixel />" in layout
    assert "NEXT_PUBLIC_META_PIXEL_ID=" in env_example
    assert "NEXT_PUBLIC_META_PIXEL_ID" in render_yaml
    assert "1051729634182882" in render_yaml
    assert 'DEFAULT_META_PIXEL_ID = "1051729634182882"' in component
    assert "connect.facebook.net/en_US/fbevents.js" in component
    assert "fbq('init', '${metaPixelId}')" in component
    assert "fbq('track', 'PageView')" in component
    assert "trackGrowthEvent" not in component


def test_public_launch_conversion_covers_wow_funnel_public_pages():
    report = evaluate_public_launch_conversion(REPO_ROOT)
    wow_check = next(check for check in report.checks if check.name == "wow_funnel_public_pages")

    assert wow_check.passed
    assert wow_check.details["route_count"] == 3
    assert wow_check.details["h1_counts"] == {
        "/sample-teardown": 1,
        "/dealer-fee-checker": 1,
        "/out-the-door-price-calculator": 1,
    }
    assert wow_check.details["analytics_event_count"] == 17


def test_public_launch_conversion_copy_guardrails_ignore_route_segments():
    request_page = REPO_ROOT / "apps" / "web" / "src" / "app" / "app" / "requests" / "new" / "page.tsx"
    assert "/api/vehicle-catalog/models" in request_page.read_text(encoding="utf-8")

    report = evaluate_public_launch_conversion(REPO_ROOT)
    guardrail_check = next(check for check in report.checks if check.name == "public_launch_copy_guardrails")

    assert guardrail_check.passed
    assert not any("/api/vehicle-catalog/models" in failure for failure in guardrail_check.failures)


def test_public_launch_conversion_covers_founding_interest_capture():
    report = evaluate_public_launch_conversion(REPO_ROOT)
    interest_check = next(check for check in report.checks if check.name == "founding_interest_capture")

    assert interest_check.passed
    assert interest_check.details == {
        "route": "/api/launch-interest",
        "event_name": "launch_interest_submitted",
    }


def test_public_launch_conversion_covers_founding_interest_operator_visibility():
    report = evaluate_public_launch_conversion(REPO_ROOT)
    visibility_check = next(check for check in report.checks if check.name == "founding_interest_operator_visibility")

    assert visibility_check.passed
    assert visibility_check.details == {
        "route": "/api/admin/launch-interest/summary",
        "privacy": "masked-email-redacted-location",
    }
