from __future__ import annotations

from dataclasses import dataclass

from services.pricing.modules.incentive_engine import evaluate_incentives
from services.pricing.modules.types import MsrpResolutionData, StatePricingComputation, TargetPriceComputation


FORMULA_VERSION = "pricing-2026-03-31-v1"


@dataclass(frozen=True)
class TargetPriceEngineInput:
    msrp_resolution: MsrpResolutionData | None
    state_pricing: StatePricingComputation
    request_target_otd_cents: int | None = None
    walk_away_otd_cents: int | None = None
    target_mode: str | None = None
    pricing_mode: str | None = None
    planned_discount_cents: int | None = None
    verified_oem_incentives_total_cents: int = 0
    conditional_incentives_total_cents: int = 0
    buyer_accepted_addons_cents: int = 0
    quote_anchor_selling_price_cents: int | None = None


def _default_target_mode(input_data: TargetPriceEngineInput) -> str:
    if input_data.target_mode:
        return input_data.target_mode
    if input_data.request_target_otd_cents is not None:
        return "buyer_defined"
    if input_data.quote_anchor_selling_price_cents is not None:
        return "quote_evidence_driven"
    if input_data.msrp_resolution and input_data.msrp_resolution.vin_specific:
        return "vin_verified"
    return "provisional"


def _default_pricing_mode(input_data: TargetPriceEngineInput, target_mode: str) -> str:
    if input_data.pricing_mode:
        return input_data.pricing_mode
    if target_mode == "buyer_defined":
        return "buyer_defined"
    if target_mode == "quote_evidence_driven":
        return "quote_evidence_driven"
    return "provisional"


def compute_target_price(input_data: TargetPriceEngineInput) -> TargetPriceComputation:
    target_mode = _default_target_mode(input_data)
    pricing_mode = _default_pricing_mode(input_data, target_mode)
    explanation: list[str] = []
    missing_inputs = list(input_data.state_pricing.missing_inputs)

    incentives = evaluate_incentives(
        verified_oem_incentives_total_cents=input_data.verified_oem_incentives_total_cents,
        conditional_incentives_total_cents=input_data.conditional_incentives_total_cents,
    )

    target_selling_price_cents = None
    planned_discount_cents = input_data.planned_discount_cents or 0
    sticker_anchor_cents = input_data.msrp_resolution.monroney_total_price_cents if input_data.msrp_resolution else None

    if target_mode == "buyer_defined":
        explanation.append("Buyer-defined walk-away target remains the top-level constraint.")
        if input_data.request_target_otd_cents is None:
            missing_inputs.append("target_otd")
        elif input_data.state_pricing.fees_high_total_cents is not None:
            target_selling_price_cents = max(
                input_data.request_target_otd_cents
                - input_data.state_pricing.fees_high_total_cents
                - input_data.buyer_accepted_addons_cents,
                0,
            )
            explanation.append("Target selling price was backed out from the buyer OTD using the conservative fee stack.")
    elif target_mode == "quote_evidence_driven" and input_data.quote_anchor_selling_price_cents is not None:
        target_selling_price_cents = max(
            input_data.quote_anchor_selling_price_cents - input_data.conditional_incentives_total_cents,
            0,
        )
        explanation.append("Comparable quote evidence is the target-selling anchor.")
    elif sticker_anchor_cents is not None:
        target_selling_price_cents = max(
            sticker_anchor_cents
            - input_data.verified_oem_incentives_total_cents
            - planned_discount_cents,
            0,
        )
        explanation.append("Sticker total minus verified incentives and explicit discount assumptions is the pricing anchor.")
    else:
        missing_inputs.append("monroney_total_price")
        explanation.append("MSRP basis is still provisional, so no authoritative selling target can be computed.")

    target_otd_cents = None
    target_otd_low_cents = None
    target_otd_high_cents = None
    if target_mode == "buyer_defined" and input_data.request_target_otd_cents is not None:
        target_otd_cents = input_data.request_target_otd_cents
        target_otd_low_cents = input_data.request_target_otd_cents
        target_otd_high_cents = input_data.request_target_otd_cents

    if target_selling_price_cents is not None:
        if (
            input_data.state_pricing.fees_low_total_cents is not None
            and input_data.state_pricing.fees_high_total_cents is not None
        ):
            target_otd_low_cents = (
                target_selling_price_cents
                + input_data.state_pricing.fees_low_total_cents
                + input_data.buyer_accepted_addons_cents
            )
            target_otd_high_cents = (
                target_selling_price_cents
                + input_data.state_pricing.fees_high_total_cents
                + input_data.buyer_accepted_addons_cents
            )
            if input_data.state_pricing.fees_low_total_cents == input_data.state_pricing.fees_high_total_cents:
                target_otd_cents = target_otd_low_cents
                explanation.append("All official taxes and fees needed for a single-point OTD are available.")
            else:
                explanation.append("The target OTD is bounded because one or more official fee components still vary by location or registration status.")
        elif target_mode != "buyer_defined":
            explanation.append("Official fees are incomplete, so OTD stays provisional until location/doc-fee inputs are resolved.")

    confidence = "low"
    if target_otd_cents is not None and target_mode in {"quote_evidence_driven", "vin_verified"}:
        confidence = "high"
    elif target_selling_price_cents is not None and (target_otd_low_cents is not None or target_otd_cents is not None):
        confidence = "medium"
    elif target_mode == "buyer_defined":
        confidence = "medium" if target_selling_price_cents is not None else "low"

    source_refs = tuple(input_data.state_pricing.source_refs) + tuple(input_data.msrp_resolution.source_refs if input_data.msrp_resolution else ())

    return TargetPriceComputation(
        pricing_mode=pricing_mode,
        target_mode=target_mode,
        target_selling_price_cents=target_selling_price_cents,
        target_otd_cents=target_otd_cents,
        target_otd_low_cents=target_otd_low_cents,
        target_otd_high_cents=target_otd_high_cents,
        verified_oem_incentives_total_cents=input_data.verified_oem_incentives_total_cents,
        conditional_incentives_total_cents=input_data.conditional_incentives_total_cents,
        dealer_doc_fee_assumed_cents=input_data.state_pricing.dealer_doc_fee_assumed_cents,
        title_fee_cents=input_data.state_pricing.title_fee_cents,
        registration_fee_cents=input_data.state_pricing.registration_fee_cents,
        state_tax_cents=input_data.state_pricing.state_tax_cents,
        local_tax_cents=input_data.state_pricing.local_tax_cents,
        mandatory_non_tax_fees_cents=input_data.state_pricing.mandatory_non_tax_fees_cents,
        buyer_accepted_addons_cents=input_data.buyer_accepted_addons_cents,
        formula_version=FORMULA_VERSION,
        confidence=confidence,
        missing_inputs=tuple(dict.fromkeys(missing_inputs)),
        source_refs=source_refs,
        explanation=tuple(explanation + list(input_data.state_pricing.explanation)),
        incentive_evaluations=incentives,
    )
