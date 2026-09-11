from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent


def test_buyer_account_page_uses_current_profile_and_canonical_launch_pricing():
    account_page = (REPO_ROOT / "apps/web/src/app/app/account/page.tsx").read_text(encoding="utf-8")

    assert 'fetchApiJsonStrict<BuyerProfile>("/api/auth/me")' in account_page
    assert "@/lib/launch-pricing" in account_page
    assert "launchPricing" in account_page
    assert "publicLaunchPricingPackages" in account_page
    assert "future_checkout_contract.approval_invariant" in account_page
    assert "profile.plan_label" in account_page
    assert "profile.plan_limits" in account_page
    assert "/checkout" not in account_page
    assert "$19/mo" not in account_page
    assert "$19/month" not in account_page
    assert "subscription_tier" not in account_page


def test_buyer_shell_exposes_account_entry_points():
    sidebar = (REPO_ROOT / "apps/web/src/components/WorkspaceSidebar.tsx").read_text(encoding="utf-8")
    topbar = (REPO_ROOT / "apps/web/src/components/WorkspaceTopBar.tsx").read_text(encoding="utf-8")

    assert '{ href: "/app/account", label: "Account"' in sidebar
    assert 'href="/app/account"' in topbar
    assert 'pathname.startsWith("/app/account")' in topbar
