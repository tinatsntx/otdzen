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

    packages = {pricing_package["id"]: pricing_package for pricing_package in payload["packages"]}

    assert packages["free_quote_audit"]["price_cents"] == 0
    assert packages["deal_check_pass"]["price_cents"] == 1900
    assert packages["deal_check_pass"]["billing_label"] == "One-time"
    assert "No dealer outreach" in packages["deal_check_pass"]["included"]
    assert packages["closing_shield_only"]["price_cents"] == 2900
    assert "No signing, payment, credit submission, title commitment, or trade transfer" in packages[
        "closing_shield_only"
    ]["included"]
    assert packages["autopilot_buy"]["price_cents"] == 9900
    assert any("policy-safe" in item for item in packages["autopilot_buy"]["included"])

    add_ons = {add_on["id"]: add_on for add_on in payload["optional_add_ons"]}
    assert add_ons["complex_deal_add_on"]["price_cents"] == 4900
    assert add_ons["complex_deal_add_on"]["availability"] == "later"
