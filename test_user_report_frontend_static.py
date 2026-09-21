"""Focused buyer entry/required-field wiring checks, matching existing web tests."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "apps/web"


def test_report_entry_is_in_signed_in_buyer_navigation_and_feature_gated():
    topbar = (WEB / "src/components/WorkspaceTopBar.tsx").read_text()
    layout = (WEB / "src/app/app/layout.tsx").read_text()
    assert 'import ReportProblem from "@/components/ReportProblem"' in topbar
    assert 'buyerSessionPresent ? (' in topbar
    assert '{reportingEnabled && <ReportProblem />}' in topbar
    assert 'reportingEnabled={process.env.OTDZEN_USER_REPORTS_ENABLED === "true"}' in layout


def test_report_form_requires_evidence_and_auto_metadata_and_preserves_failed_draft():
    form = (WEB / "src/components/ReportProblem.tsx").read_text()
    assert 'Report a problem</SecondaryButton>' in form
    assert 'name="screenshot"' in form and 'required={!screenshot}' in form
    assert 'name="route" value={route} required readOnly' in form
    assert 'name="appVersion" value={appVersion} required readOnly' in form
    assert 'reportValidationError(route, appVersion, screenshot, note)' in form
    assert 'disabled={sending || reading || Boolean(validationError)}' in form
    assert 'platform: "web"' in form
    assert '"Idempotency-Key": attempt.current.key' in form
    failure = form.split('} catch (cause) {')[-1].split('} finally {')[0]
    assert 'setError(' in failure
    assert 'setNote(' not in failure and 'setScreenshot(' not in failure and 'attempt.current = null' not in failure
    config = (WEB / "next.config.ts").read_text()
    assert 'process.env.OTDZEN_APP_VERSION?.trim() || process.env.RENDER_GIT_COMMIT?.trim() || ""' in config


def test_report_proxy_preserves_idempotency_limits_body_and_checks_origin():
    proxy = (WEB / "src/app/api/user-reports/route.ts").read_text()
    assert 'request.headers.get("origin") !== expectedOrigin' in proxy
    assert 'new URL(process.env.OTDZEN_APP_URL).origin' in proxy
    assert 'headers.set("idempotency-key", request.headers.get("idempotency-key") ?? "")' in proxy
    assert 'size > MAX_REPORT_BODY_BYTES' in proxy
    assert '"cache-control": "no-store"' in proxy
    for source in (WEB / "src").rglob("*.tsx"):
        if '"use client"' in source.read_text()[:300]:
            assert 'process.env.LINEAR_' not in source.read_text()
            assert 'process.env.GITHUB_USER_REPORT_' not in source.read_text()
