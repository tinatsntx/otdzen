from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent


def test_legacy_operator_passcode_uses_signed_expiring_session_token():
    route = (REPO_ROOT / "apps/web/src/app/api/operator-session/route.ts").read_text(encoding="utf-8")
    auth = (REPO_ROOT / "apps/web/src/lib/operator-auth.ts").read_text(encoding="utf-8")

    assert "createLegacyOperatorSession" in route
    assert "createOperatorSessionToken(createLegacyOperatorSession())" in route
    assert "getExpectedOperatorSessionToken" not in route
    assert "export function createLegacyOperatorSession" in auth
    assert "if (token.includes(\".\"))" in auth
    assert "token ===" not in auth
    assert "exp: now + 60 * 60 * 12" in auth


def test_operator_login_fails_closed_and_versioned_sessions_are_forwarded():
    route = (REPO_ROOT / "apps/web/src/app/api/operator-session/route.ts").read_text(encoding="utf-8")
    auth = (REPO_ROOT / "apps/web/src/lib/operator-auth.ts").read_text(encoding="utf-8")
    proxy = (REPO_ROOT / "apps/web/src/lib/api-proxy.ts").read_text(encoding="utf-8")
    server_api = (REPO_ROOT / "apps/web/src/lib/server-api.ts").read_text(encoding="utf-8")

    assert "falling back to local verification" not in route
    assert "authenticateOperatorUser" not in route
    assert "Operator authentication is temporarily unavailable" in route
    assert "if (!isOperatorAuthEnabled())" in route
    assert "buildAccessRedirectPath(nextPath, true)" in route
    assert "sessionVersion" in auth
    assert 'return false;' in auth
    assert "x-otdzen-operator-session-version" in proxy
    assert "x-otdzen-operator-session-version" in server_api
