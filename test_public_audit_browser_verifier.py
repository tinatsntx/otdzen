"""Guard: the browser verifier must assert the approved recovery copy.

The public-audit timeout path shows quoteAuditCopy.networkFailure, so the
fixed-mode verifier in tools/verify_public_audit_browser.py must assert that
exact copy (parsed from marketingCopy.ts), not stale internal wording.
"""
import re
from pathlib import Path

ROOT = Path(__file__).parent


def test_browser_verifier_asserts_approved_network_failure_copy():
    copy = (ROOT / "apps/web/src/content/marketingCopy.ts").read_text()
    match = re.search(r'networkFailure:\s*"([^"]+)"', copy)
    assert match, "networkFailure copy not found in marketingCopy.ts"
    script = (ROOT / "tools/verify_public_audit_browser.py").read_text()
    assert match.group(1) in script
    assert "'took too long' in" not in script
