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


def test_zenguide_surfaces_curated_new_car_article_recommendations():
    drawer = (REPO_ROOT / "apps/web/src/components/ZenGuideDrawer.tsx").read_text(encoding="utf-8")
    prompt = (REPO_ROOT / "packages/prompts/zenguide/zenguide_system_v1.md").read_text(encoding="utf-8")
    article_dir = REPO_ROOT / "apps/web/content/articles"
    expected_slugs = [
        "first-time-car-buyer-playbook",
        "how-to-ask-for-an-out-the-door-price-by-email",
        "finance-office-red-flags-rate-markups-and-add-ons",
    ]

    assert "Helpful articles" in drawer
    assert "Do not invent OTDZEN article titles or URLs" in prompt
    for slug in expected_slugs:
        assert slug in drawer
        assert (article_dir / f"{slug}.md").exists()

    assert "used-car-inspection-checklist-before-you-buy" not in drawer
    assert "new-vs-used-car-how-to-decide-with-total-cost-in-mind" not in drawer


def test_zenguide_extended_workflows_have_contextual_ui_entry_points():
    drawer = (REPO_ROOT / "apps/web/src/components/ZenGuideDrawer.tsx").read_text(encoding="utf-8")
    upload = (REPO_ROOT / "apps/web/src/components/ArtifactUploadPanel.tsx").read_text(encoding="utf-8")
    closing = (REPO_ROOT / "apps/web/src/components/ClosingAuditPanel.tsx").read_text(encoding="utf-8")
    approval = (REPO_ROOT / "apps/web/src/components/ApprovalCard.tsx").read_text(encoding="utf-8")
    request_page = (REPO_ROOT / "apps/web/src/app/app/requests/[id]/page.tsx").read_text(encoding="utf-8")
    context_button = (REPO_ROOT / "apps/web/src/components/ZenGuideContextButton.tsx").read_text(encoding="utf-8")

    assert "ZenGuide cards" in drawer
    assert "Fee translator" in drawer
    assert "Offer comparison" in drawer
    assert "If approved:" in drawer
    assert "upload" in drawer
    assert "close_readiness" in drawer
    assert "support" in drawer
    assert "Ask ZenGuide about uploads" in upload
    assert "context_type: \"upload\"" in upload
    assert "context_type: \"close_readiness\"" in closing
    assert "context_type: \"approval_gate\"" in approval
    assert "contextType=\"conversation\"" in request_page
    assert "zenguide:open" in context_button
