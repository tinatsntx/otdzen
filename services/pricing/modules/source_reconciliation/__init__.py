from __future__ import annotations

from packages.db.models import Quote
from services.pricing.clean_otd import QuoteFinancials
from services.pricing.money import money_to_cents
from services.pricing.modules.types import MsrpResolutionData, QuoteComparabilityEvaluation, VehicleIdentityResolution


def detect_msrp_mismatches(
    *,
    identity: VehicleIdentityResolution | None,
    base_msrp_cents: int | None,
    factory_options_total_cents: int | None,
    destination_charge_cents: int | None,
    monroney_total_price_cents: int | None,
    displayed_dealer_msrp_cents: int | None,
    dealer_addons_total_cents: int | None = None,
) -> tuple[str, ...]:
    mismatches: list[str] = []

    reconstructed_total = None
    if base_msrp_cents is not None and factory_options_total_cents is not None and destination_charge_cents is not None:
        reconstructed_total = base_msrp_cents + factory_options_total_cents + destination_charge_cents
        if monroney_total_price_cents is not None and abs(reconstructed_total - monroney_total_price_cents) > 100:
            mismatches.append("monroney_components_do_not_sum")

    if (
        displayed_dealer_msrp_cents is not None
        and monroney_total_price_cents is not None
        and abs(displayed_dealer_msrp_cents - monroney_total_price_cents) > 100
    ):
        mismatches.append("dealer_msrp_mismatch")

    if (
        dealer_addons_total_cents
        and factory_options_total_cents is not None
        and displayed_dealer_msrp_cents is not None
        and monroney_total_price_cents is not None
        and abs(displayed_dealer_msrp_cents - monroney_total_price_cents) <= dealer_addons_total_cents + 100
    ):
        mismatches.append("dealer_addon_in_factory_option_stack")

    if identity is not None and not identity.vin:
        mismatches.append("missing_vin")

    return tuple(dict.fromkeys(mismatches))


def evaluate_quote_comparability(
    *,
    quote: Quote,
    financials: QuoteFinancials,
    identity: VehicleIdentityResolution | None,
    msrp_resolution: MsrpResolutionData | None,
) -> QuoteComparabilityEvaluation:
    reason_codes: list[str] = []

    clean_selling_price_cents = None
    if quote.vehicle_price is not None:
        clean_selling_price_cents = max(
            money_to_cents(quote.vehicle_price)
            - money_to_cents(quote.manufacturer_incentives)
            - financials.optional_addons_cents,
            0,
        )

    if identity is None or not identity.vin:
        reason_codes.append("missing_vin")
    if identity is None or identity.confidence == "low":
        reason_codes.append("vehicle_identity_ambiguous")
    if msrp_resolution is None or msrp_resolution.confidence == "low" or msrp_resolution.source_rank >= 4:
        reason_codes.append("low_confidence_msrp")
    if financials.suspicious_fees_cents > 0:
        reason_codes.append("optional_addons_not_cleanly_separated")
    if money_to_cents(quote.conditional_rebates_total) > 0:
        reason_codes.append("conditional_rebates_present")
    if quote.vehicle_price is None:
        reason_codes.append("missing_vehicle_price")
    if clean_selling_price_cents is None:
        reason_codes.append("missing_clean_selling_price")

    status = "comparable"
    if reason_codes:
        status = "non_comparable" if {"missing_vin", "vehicle_identity_ambiguous", "missing_vehicle_price"} & set(reason_codes) else "provisional"

    return QuoteComparabilityEvaluation(
        comparability_status=status,
        reason_codes=tuple(dict.fromkeys(reason_codes)),
        clean_selling_price_cents=clean_selling_price_cents,
    )
