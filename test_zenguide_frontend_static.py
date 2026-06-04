from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent


def test_zenguide_drawer_is_mounted_in_authenticated_shell():
    layout = (REPO_ROOT / "apps/web/src/app/app/layout.tsx").read_text(encoding="utf-8")
    drawer = (REPO_ROOT / "apps/web/src/components/ZenGuideDrawer.tsx").read_text(encoding="utf-8")

    assert "ZenGuideDrawer" in layout
    assert "Ask ZenGuide" in drawer
    assert "zenguide:open" in drawer
    assert "setOpen(false)" in drawer


def test_zenguide_quote_context_actions_and_policy_states_are_visible():
    drawer = (REPO_ROOT / "apps/web/src/components/ZenGuideDrawer.tsx").read_text(encoding="utf-8")
    compare = (REPO_ROOT / "apps/web/src/components/CompareBoard.tsx").read_text(encoding="utf-8")

    assert "Explain this quote in plain English" in drawer
    assert "Flag suspicious or negotiable fees" in drawer
    assert "ZenGuide drafted this, but it has not been sent" in drawer
    assert "Fee flags" in drawer
    assert "Blocked by policy" in drawer
    assert "Buyer approval required" in drawer
    assert "/app#approval-center" in drawer
    assert "Ask ZenGuide" in compare
    assert "Safe counter" in compare
    assert "zenguide:open" in compare
