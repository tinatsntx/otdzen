from __future__ import annotations

from dataclasses import dataclass

from services.pricing.modules.source_reconciliation import detect_msrp_mismatches
from services.pricing.modules.types import MsrpResolutionData, VehicleIdentityResolution


SOURCE_RANKS = {
    "oem_window_sticker": 1,
    "oem_inventory": 2,
    "dealer_window_sticker": 3,
    "dealer_listing": 3,
    "dealer_quote": 3,
    "trim_estimate": 4,
}


@dataclass(frozen=True)
class MsrpResolverInput:
    identity: VehicleIdentityResolution | None
    base_msrp_cents: int | None = None
    factory_options_total_cents: int | None = None
    destination_charge_cents: int | None = None
    monroney_total_price_cents: int | None = None
    credit_program_msrp_cents: int | None = None
    displayed_dealer_msrp_cents: int | None = None
    dealer_addons_total_cents: int | None = None
    source_type_hint: str | None = None
    fallback_trim_estimate_cents: int | None = None


def _normalize_source_type(input_data: MsrpResolverInput) -> str:
    if input_data.source_type_hint and input_data.source_type_hint in SOURCE_RANKS:
        return input_data.source_type_hint
    if input_data.base_msrp_cents is not None or input_data.destination_charge_cents is not None:
        return "oem_window_sticker" if input_data.identity and input_data.identity.vin else "trim_estimate"
    if input_data.displayed_dealer_msrp_cents is not None:
        return "dealer_listing" if input_data.identity and input_data.identity.vin else "trim_estimate"
    return "trim_estimate"


def resolve_msrp(input_data: MsrpResolverInput) -> MsrpResolutionData:
    source_type = _normalize_source_type(input_data)
    source_rank = SOURCE_RANKS[source_type]

    base_msrp_cents = input_data.base_msrp_cents
    factory_options_total_cents = input_data.factory_options_total_cents or 0 if input_data.base_msrp_cents is not None else input_data.factory_options_total_cents
    destination_charge_cents = input_data.destination_charge_cents or 0 if input_data.base_msrp_cents is not None else input_data.destination_charge_cents

    monroney_total_price_cents = input_data.monroney_total_price_cents
    if monroney_total_price_cents is None and base_msrp_cents is not None:
        monroney_total_price_cents = base_msrp_cents + (factory_options_total_cents or 0) + (destination_charge_cents or 0)

    credit_program_msrp_cents = input_data.credit_program_msrp_cents
    if credit_program_msrp_cents is None and base_msrp_cents is not None:
        credit_program_msrp_cents = base_msrp_cents + (factory_options_total_cents or 0)

    displayed_dealer_msrp_cents = input_data.displayed_dealer_msrp_cents
    if displayed_dealer_msrp_cents is None and source_type == "trim_estimate":
        displayed_dealer_msrp_cents = input_data.fallback_trim_estimate_cents

    if monroney_total_price_cents is None:
        monroney_total_price_cents = input_data.fallback_trim_estimate_cents or displayed_dealer_msrp_cents

    if base_msrp_cents is None and monroney_total_price_cents is not None and source_type == "trim_estimate":
        base_msrp_cents = monroney_total_price_cents
        factory_options_total_cents = factory_options_total_cents or 0
        destination_charge_cents = destination_charge_cents or 0
        if credit_program_msrp_cents is None:
            credit_program_msrp_cents = base_msrp_cents

    vin_specific = bool(input_data.identity and input_data.identity.vin and source_type != "trim_estimate")
    confidence = "low"
    if vin_specific and source_rank <= 2 and monroney_total_price_cents is not None:
        confidence = "high"
    elif monroney_total_price_cents is not None or displayed_dealer_msrp_cents is not None:
        confidence = "medium"
    if not input_data.identity or not input_data.identity.vin:
        confidence = "low" if source_type == "trim_estimate" else "medium"

    mismatches = detect_msrp_mismatches(
        identity=input_data.identity,
        base_msrp_cents=base_msrp_cents,
        factory_options_total_cents=factory_options_total_cents,
        destination_charge_cents=destination_charge_cents,
        monroney_total_price_cents=monroney_total_price_cents,
        displayed_dealer_msrp_cents=displayed_dealer_msrp_cents,
        dealer_addons_total_cents=input_data.dealer_addons_total_cents,
    )
    if mismatches and confidence == "high":
        confidence = "medium"

    raw_refs: list[dict[str, str | int | bool | None]] = [
        {
            "source_type": source_type,
            "source_rank": source_rank,
            "vin_specific": vin_specific,
        }
    ]
    if input_data.source_type_hint:
        raw_refs.append({"source_hint": input_data.source_type_hint})

    return MsrpResolutionData(
        base_msrp_cents=base_msrp_cents,
        factory_options_total_cents=factory_options_total_cents,
        destination_charge_cents=destination_charge_cents,
        monroney_total_price_cents=monroney_total_price_cents,
        credit_program_msrp_cents=credit_program_msrp_cents,
        displayed_dealer_msrp_cents=displayed_dealer_msrp_cents,
        source_rank=source_rank,
        source_type=source_type,
        vin_specific=vin_specific,
        confidence=confidence,
        mismatches=mismatches,
        raw_source_refs=tuple(raw_refs),
    )

