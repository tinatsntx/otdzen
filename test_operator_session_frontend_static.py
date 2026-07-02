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
