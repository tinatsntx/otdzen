from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent


def test_paid_package_ctas_use_authenticated_generic_checkout_without_touching_autopilot():
    component = (REPO_ROOT / "apps/web/src/components/PackageCheckoutButton.tsx").read_text(encoding="utf-8")
    home = (REPO_ROOT / "apps/web/src/app/page.tsx").read_text(encoding="utf-8")
    account = (REPO_ROOT / "apps/web/src/app/app/account/page.tsx").read_text(encoding="utf-8")
    resume = (REPO_ROOT / "apps/web/src/components/PackageCheckoutResume.tsx").read_text(encoding="utf-8")

    assert '"deal_check_pass", "closing_shield_only"' in component
    assert '"autopilot_buy"' not in component
    assert 'fetch("/api/checkout-sessions"' in component
    assert "idempotency_key" in component
    assert "sessionStorage" in component
    assert "clearLatestCheckoutAttempt" in component
    assert "isSafeStripeCheckoutUrl" in component
    assert "<PackageCheckoutButton pricingPackage={tier} fullWidth />" in home
    assert '<PackageCheckoutButton pricingPackage={pricingPackage} size="sm" fullWidth />' in account
    assert "<PackageCheckoutResume packages={publicLaunchPricingPackages} />" in account
    assert "Continue your checkout" in resume


def test_autopilot_is_waitlist_only_while_public_checkout_copy_names_live_packages():
    pricing = (REPO_ROOT / "packages/core/launch_pricing.json").read_text(encoding="utf-8")
    launch_pricing = (REPO_ROOT / "apps/web/src/lib/launch-pricing.ts").read_text(encoding="utf-8")
    waitlist = (REPO_ROOT / "apps/web/src/components/FoundingAccessForm.tsx").read_text(encoding="utf-8")

    assert '"availability": "waitlist"' in pricing
    assert '"cta_label": "Join the Autopilot waitlist"' in pricing
    assert 'availability: "available" | "waitlist" | "later"' in launch_pricing
    assert 'pricingPackage.availability === "waitlist"' in waitlist
    assert "Deal Check Pass and Closing Shield Only are available through one-time checkout." in waitlist
    assert "Autopilot Buy is still waitlist-only" in waitlist
    assert "No dealer outreach starts from this form." in waitlist
    assert "No checkout is active yet" not in waitlist


def test_checkout_ui_surfaces_unavailable_and_return_status_without_claiming_enabled_checkout():
    checkout = (REPO_ROOT / "apps/web/src/components/PackageCheckoutButton.tsx").read_text(encoding="utf-8")
    status = (REPO_ROOT / "apps/web/src/components/PurchaseCheckoutStatus.tsx").read_text(encoding="utf-8")

    assert 'response.status === 401' in checkout
    assert 'status === 503' in checkout
    assert 'role="alert"' in checkout
    assert "Your card has not been charged." in checkout
    assert 'fetch(`/api/purchases/${purchaseId}`' in status
    assert 'checkout === "success"' in status
    assert 'checkout === "cancelled"' in status
    assert "Payment confirmed." in status
    assert 'checkout === "cancelled"' in status
    assert "clearLatestCheckoutAttempt();" in status
    assert '"paid", "refunded", "failed", "expired"' in status
