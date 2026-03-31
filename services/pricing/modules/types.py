from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class OfficialSourceRefData:
    source_category: str
    authority_name: str
    source_url: str
    source_title: str
    jurisdiction: str | None = None
    effective_from: str | None = None
    effective_to: str | None = None
    last_verified_at: datetime | None = None
    notes: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_category": self.source_category,
            "authority_name": self.authority_name,
            "source_url": self.source_url,
            "source_title": self.source_title,
            "jurisdiction": self.jurisdiction,
            "effective_from": self.effective_from,
            "effective_to": self.effective_to,
            "last_verified_at": self.last_verified_at.isoformat() if self.last_verified_at else None,
            "notes": self.notes,
        }


@dataclass(frozen=True)
class VehicleIdentityResolution:
    vin: str | None
    stock_number: str | None
    year: int | None
    make: str | None
    model: str | None
    trim_label: str | None
    body_class: str | None
    drivetrain: str | None
    fuel_type: str | None
    manufacturer_name: str | None
    vpic_decoded: bool
    vpic_payload: dict[str, Any]
    fueleconomy_vehicle_id: str | None
    confidence: str
    unresolved_fields: tuple[str, ...] = ()
    source_refs: tuple[OfficialSourceRefData, ...] = ()


@dataclass(frozen=True)
class MsrpResolutionData:
    base_msrp_cents: int | None
    factory_options_total_cents: int | None
    destination_charge_cents: int | None
    monroney_total_price_cents: int | None
    credit_program_msrp_cents: int | None
    displayed_dealer_msrp_cents: int | None
    source_rank: int
    source_type: str
    vin_specific: bool
    confidence: str
    mismatches: tuple[str, ...] = ()
    raw_source_refs: tuple[dict[str, Any] | str, ...] = ()
    source_refs: tuple[OfficialSourceRefData, ...] = ()


@dataclass(frozen=True)
class IncentiveEvaluationData:
    incentive_id: str
    incentive_type: str
    label: str
    amount_cents: int | None
    eligible: bool | None
    eligibility_reason: str | None
    source_type: str
    verified: bool
    effective_from: str | None = None
    effective_to: str | None = None


@dataclass(frozen=True)
class StatePricingComputation:
    state_code: str
    title_fee_cents: int | None
    registration_fee_cents: int | None
    state_tax_cents: int | None
    local_tax_cents: int | None
    mandatory_non_tax_fees_cents: int | None
    dealer_doc_fee_assumed_cents: int | None
    fees_low_total_cents: int | None
    fees_high_total_cents: int | None
    missing_inputs: tuple[str, ...] = ()
    missing_location_precision: bool = False
    explanation: tuple[str, ...] = ()
    source_refs: tuple[OfficialSourceRefData, ...] = ()


@dataclass(frozen=True)
class TargetPriceComputation:
    pricing_mode: str
    target_mode: str
    target_selling_price_cents: int | None
    target_otd_cents: int | None
    target_otd_low_cents: int | None
    target_otd_high_cents: int | None
    verified_oem_incentives_total_cents: int
    conditional_incentives_total_cents: int
    dealer_doc_fee_assumed_cents: int | None
    title_fee_cents: int | None
    registration_fee_cents: int | None
    state_tax_cents: int | None
    local_tax_cents: int | None
    mandatory_non_tax_fees_cents: int | None
    buyer_accepted_addons_cents: int
    formula_version: str
    confidence: str
    missing_inputs: tuple[str, ...] = ()
    source_refs: tuple[OfficialSourceRefData, ...] = ()
    explanation: tuple[str, ...] = ()
    incentive_evaluations: tuple[IncentiveEvaluationData, ...] = ()


@dataclass(frozen=True)
class QuoteComparabilityEvaluation:
    comparability_status: str
    reason_codes: tuple[str, ...] = ()
    clean_selling_price_cents: int | None = None

