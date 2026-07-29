from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent


def _read(relative_path: str) -> str:
    return (REPO_ROOT / relative_path).read_text(encoding="utf-8")


def test_web_api_proxy_allows_buyer_approval_and_public_audit_handoff_routes():
    route = _read("apps/web/src/app/api/[...path]/route.ts")

    assert r"/^approvals\/\d+\/approve$/" in route
    assert r"/^approvals\/\d+\/reject$/" in route
    assert r"/^public\/quote-audit\/[^/]+$/" in route


def test_launch_interest_bypasses_web_session_gate_but_still_uses_api_proxy():
    middleware = _read("apps/web/src/proxy.ts")
    route = _read("apps/web/src/app/api/[...path]/route.ts")

    assert 'pathname === "/api/launch-interest"' in middleware
    assert r"/^launch-interest$/" in route


def test_buyer_funnel_failures_are_visible_instead_of_console_only():
    approval = _read("apps/web/src/components/ApprovalCard.tsx")
    founding_access = _read("apps/web/src/components/FoundingAccessForm.tsx")
    request_import = _read("apps/web/src/app/app/requests/new/page.tsx")

    assert 'const [errorMessage, setErrorMessage]' in approval
    assert 'role="alert"' in approval
    assert "Your approval decision could not be saved." in approval
    assert 'role="alert"' in founding_access
    assert "Founding access request could not be recorded." in founding_access
    assert "{publicAuditError}" in request_import
    assert "Imported audit could not be loaded." in request_import
