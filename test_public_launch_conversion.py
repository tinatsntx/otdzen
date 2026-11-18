from pathlib import Path
import shutil

import pytest

from services.evaluation import public_launch_conversion
from services.evaluation.public_launch_conversion import evaluate_public_launch_conversion


REPO_ROOT = Path(__file__).resolve().parent


APPROVED_DESCRIPTION = (
    "Upload your dealer quotes, catch added fees, and compare them on the clean out-the-door number. "
    "Then get counter suggestions you send yourself."
)
COPY_SURFACES = [
    ("hero copy", "apps/web/src/content/marketingCopy.ts", "Counter with confidence."),
    ("rendered hero", "apps/web/src/app/page.tsx", "{homePageCopy.hero.headline}"),
    ("light logo", "apps/web/public/otdzen-logo-horizontal-light.svg", "SEE THE REAL PRICE."),
    ("reverse logo", "apps/web/public/otdzen-logo-horizontal-reverse.svg", "SEE THE REAL PRICE."),
    ("home description", "apps/web/src/app/page.tsx", APPROVED_DESCRIPTION),
    ("layout description", "apps/web/src/app/layout.tsx", APPROVED_DESCRIPTION),
    ("layout image alt", "apps/web/src/app/layout.tsx", 'alt: "' + APPROVED_DESCRIPTION + '"'),
    ("SEO description", "apps/web/src/lib/seo.ts", APPROVED_DESCRIPTION),
    ("SEO image alt", "apps/web/src/lib/seo.ts", "alt: description"),
    ("structured description", "apps/web/src/lib/structured-data.ts", APPROVED_DESCRIPTION),
    ("manifest description", "apps/web/public/site.webmanifest", APPROVED_DESCRIPTION),
    ("footer", "apps/web/src/components/MarketingFooter.tsx", APPROVED_DESCRIPTION),
]


@pytest.fixture
def public_copy_repo(tmp_path):
    for relative in {item[1] for item in COPY_SURFACES}:
        target = tmp_path / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO_ROOT / relative, target)
    return tmp_path


@pytest.mark.parametrize("word", ["HaGgLiNg", "nEgOtIaTiNg", "Autopilot", "AUTO-PILOT"])
@pytest.mark.parametrize("surface,relative,anchor", COPY_SURFACES, ids=[item[0] for item in COPY_SURFACES])
def test_public_copy_guard_rejects_claim_stems_on_each_surface(public_copy_repo, surface, relative, anchor, word):
    path = public_copy_repo / relative
    text = path.read_text()
    assert anchor in text
    if surface == "rendered hero":
        replacement = anchor + f"<span>{word}</span>"
    elif surface == "layout image alt":
        replacement = 'alt: "' + APPROVED_DESCRIPTION + f' {word}"'
    elif surface == "SEO image alt":
        replacement = f'alt: "{word}"'
    else:
        replacement = anchor + " " + word
    path.write_text(text.replace(anchor, replacement, 1))
    check = public_launch_conversion._check_homepage_sales_rewrite_copy(public_copy_repo)
    assert not check.passed
    assert any("contains forbidden copy" in failure and word in failure for failure in check.failures)


@pytest.mark.parametrize("control", ["source identifiers", "page titles", "SVG internals", "article descriptions", "gated disclosure"])
def test_public_copy_guard_ignores_non_claims_and_preserves_disclosures(public_copy_repo, control):
    web = public_copy_repo / "apps" / "web"
    if control == "source identifiers":
        for relative in ("src/app/page.tsx", "src/app/layout.tsx", "src/lib/seo.ts", "src/lib/structured-data.ts", "src/components/MarketingFooter.tsx"):
            path = web / relative
            path.write_text(path.read_text() + '\nimport { AutoPilotWidget } from "./negotiating";\nconst hagglingId = "Autopilot";\n// description: "Negotiation"\n')
        path = web / "src/components/MarketingFooter.tsx"
        path.write_text(path.read_text().replace('className="border-t', 'className="Autopilot negotiating haggling border-t', 1))
    elif control == "page titles":
        for relative in ("src/app/page.tsx", "src/app/layout.tsx", "src/lib/seo.ts"):
            path = web / relative
            path.write_text(path.read_text().replace("OTDZEN - AI Car Buying Negotiation for Clean Out-the-Door Quotes", "AUTOPILOT HAGGLING NEGOTIATION"))
    elif control == "SVG internals":
        for variant in ("light", "reverse"):
            path = web / "public" / f"otdzen-logo-horizontal-{variant}.svg"
            path.write_text(path.read_text().replace("</svg>", '<defs id="Autopilot"><style>.negotiating { fill: red; }</style><text>Haggling</text></defs><g display="none"><text>Negotiation</text></g><text style="visibility: hidden">Autopilot</text></svg>'))
    elif control == "article descriptions":
        path = web / "src/lib/structured-data.ts"
        path.write_text(path.read_text().replace("OTDZEN buyer guides covering", "Negotiating and haggling: buyer guides covering", 1))
    else:
        path = web / "src/app/page.tsx"
        path.write_text(path.read_text().replace("</section>", "</section><p>Autopilot Buy is apply-only and not yet open.</p>", 1))
    check = public_launch_conversion._check_homepage_sales_rewrite_copy(public_copy_repo)
    assert check.passed, check.failures
    assert check.details["guarded_surface_count"] == 9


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
