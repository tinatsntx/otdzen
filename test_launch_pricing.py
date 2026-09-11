import json
from pathlib import Path


PRICING_PATH = Path("packages/core/launch_pricing.json")


def test_launch_pricing_defines_founding_one_time_packages():
    payload = json.loads(PRICING_PATH.read_text(encoding="utf-8"))

    assert payload["model"] == "one_time_per_vehicle"
    assert payload["headline"] == "No subscription required."
    assert payload["subheadline"] == "One car, one clear price."
    assert "No dealer kickbacks." in payload["assurances"]
    assert "subscription_tier" in payload["compatibility_note"]
    assert payload["planned_billing_provider"] == "stripe"

    checkout_contract = payload["future_checkout_contract"]
    assert checkout_contract["phase"] == "limited_live"
    assert checkout_contract["provider"] == "stripe"
    assert checkout_contract["stripe_api_version"] == "2026-02-25.clover"
    assert checkout_contract["recommended_surface"] == "checkout_sessions"
    assert checkout_contract["mode"] == "payment"
    assert checkout_contract["blocked_current_phase"] == [
        "autopilot_buy",
        "complex_deal_add_on",
    ]
    assert "Deal Check Pass and Closing Shield Only" in checkout_contract["approval_invariant"]
    assert "dedicated pilot activation checkout" in checkout_contract["approval_invariant"]
    assert "qualified Texas legal" in checkout_contract["approval_invariant"]

    packages = {pricing_package["id"]: pricing_package for pricing_package in payload["packages"]}

    assert packages["free_quote_audit"]["price_cents"] == 0
    assert packages["free_quote_audit"]["buyer_moment"] == "Best when you have one dealer quote and want to know if it is real."
    assert packages["deal_check_pass"]["price_cents"] == 1900
    assert packages["deal_check_pass"]["billing_label"] == "One-time"
    assert packages["deal_check_pass"]["buyer_moment"] == "Best when you want a saved compare board without dealer outreach."
    assert "No dealer outreach" in packages["deal_check_pass"]["included"]
    assert packages["closing_shield_only"]["price_cents"] == 2900
    assert (
        packages["closing_shield_only"]["buyer_moment"]
        == "Best when you are about to sign, pay, apply, or accept final terms."
    )
    assert "No signing, payment, credit submission, title commitment, or trade transfer" in packages[
        "closing_shield_only"
    ]["included"]
    assert packages["autopilot_buy"]["price_cents"] == 9900
    assert packages["autopilot_buy"]["availability"] == "available"
    assert packages["autopilot_buy"]["cta_label"] == "Apply for the $99 Texas pilot"
    assert packages["autopilot_buy"]["href"] == "/auth?mode=create&next=/app/requests/new"
    assert packages["autopilot_buy"]["buyer_moment"] == "Best when you want OTDZEN to run the written dealer negotiation loop."
    assert any("policy-safe" in item for item in packages["autopilot_buy"]["included"])

    add_ons = {add_on["id"]: add_on for add_on in payload["optional_add_ons"]}
    assert add_ons["complex_deal_add_on"]["price_cents"] == 4900
    assert add_ons["complex_deal_add_on"]["availability"] == "later"

    assert checkout_contract["supported_package_ids"] == [
        "deal_check_pass",
        "closing_shield_only",
    ]
