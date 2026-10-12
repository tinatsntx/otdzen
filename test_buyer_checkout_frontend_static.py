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


def test_autopilot_buy_is_sold_only_through_the_dedicated_activation_checkout():
    pricing = (REPO_ROOT / "packages/core/launch_pricing.json").read_text(encoding="utf-8")
    launch_pricing = (REPO_ROOT / "apps/web/src/lib/launch-pricing.ts").read_text(encoding="utf-8")
    component = (REPO_ROOT / "apps/web/src/components/PackageCheckoutButton.tsx").read_text(encoding="utf-8")

    assert '"id": "autopilot_buy"' in pricing
    assert '"availability": "available"' in pricing
    assert '"cta_label": "Apply for the $99 Texas pilot"' in pricing
    assert '"autopilot_buy"' in pricing  # stays in blocked_current_phase for generic checkout
    assert "dedicated pilot activation checkout" in pricing
    assert 'availability: "available" | "waitlist" | "later"' in launch_pricing
    assert '"autopilot_buy"' not in component


def test_founding_access_waitlist_form_only_renders_for_waitlisted_packages():
    waitlist = (REPO_ROOT / "apps/web/src/components/FoundingAccessForm.tsx").read_text(encoding="utf-8")

    assert 'pricingPackage.availability === "waitlist"' in waitlist
    assert "No payment is collected." in waitlist
    assert "No dealer outreach starts from this form." in waitlist
    assert "Autopilot Buy is still waitlist-only" not in waitlist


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


def test_stale_pilot_terms_prompt_current_acceptance():
    readiness = (REPO_ROOT / "apps/web/src/components/AutopilotReadinessPanel.tsx").read_text(encoding="utf-8")
    assert '"pilot_contract_version_stale"' in readiness
    assert "The Texas pilot terms changed. Review and accept the current terms before paying." in readiness
    assert "An earlier payment session was closed. Start payment again to use the accepted terms." in readiness


def test_existing_stale_pilot_engagement_can_accept_current_terms():
    panel = (REPO_ROOT / "apps/web/src/components/PilotProgressPanel.tsx").read_text(encoding="utf-8")
    assert "engagement.contract_current" in panel
    assert "engagement.scope.purchase_within_days" in panel
    assert "Accept current terms and continue" in panel
    assert 'onClick={() => act("accept")}' in panel
    assert 'disabled={busy || !confirmed} onClick={() => act("accept")}>Accept current terms' in panel
    assert "I reviewed the current proposed scope above" in panel


def test_autopilot_payment_display_uses_collected_status():
    panel = (REPO_ROOT / "apps/web/src/components/AutopilotReadinessPanel.tsx").read_text(encoding="utf-8")
    assert 'payment?.status === "paid"' in panel
    assert 'const paid = payment.status === "paid";' in panel
    assert 'const paid = payment.eligible_for_live_outreach;' not in panel
