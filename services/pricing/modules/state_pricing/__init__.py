from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP

from services.pricing.modules.types import OfficialSourceRefData, StatePricingComputation


LAST_VERIFIED_AT = datetime(2026, 3, 31)
ZERO = Decimal("0.00")


@dataclass(frozen=True)
class StatePricingInput:
    state_code: str
    taxable_base_cents: int
    registration_county: str | None = None
    registration_zip: str | None = None
    local_tax_rate: float | None = None
    dealer_doc_fee_cents: int | None = None
    mandatory_non_tax_fees_cents: int = 0
    vehicle_weight_lbs: int | None = None
    is_initial_registration: bool | None = None
    is_zero_emission: bool | None = None


def _rate_cents(base_cents: int, rate: Decimal) -> int:
    taxable = (Decimal(base_cents) / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return int((taxable * rate * 100).to_integral_value(rounding=ROUND_HALF_UP))


def _normalize_county(county: str | None) -> str | None:
    if not county:
        return None
    cleaned = county.strip().lower().replace(" county", "")
    return cleaned or None


def _with_doc_total(component_total_cents: int, dealer_doc_fee_cents: int | None) -> int | None:
    if dealer_doc_fee_cents is None:
        return None
    return component_total_cents + dealer_doc_fee_cents


def _ca_refs() -> tuple[OfficialSourceRefData, ...]:
    return (
        OfficialSourceRefData(
            source_category="registration_fee_rule",
            authority_name="California DMV",
            source_url="https://www.dmv.ca.gov/portal/vehicle-registration/registration-fees/",
            source_title="California DMV registration fees",
            jurisdiction="CA",
            effective_from="2026-01-01",
            last_verified_at=LAST_VERIFIED_AT,
            notes="Original registration fee $76; TIF schedule and VLF percentage published on DMV fee page.",
        ),
        OfficialSourceRefData(
            source_category="sales_tax_rule",
            authority_name="California Department of Tax and Fee Administration",
            source_url="https://www.cdtfa.ca.gov/taxes-and-fees/know-your-rate.htm",
            source_title="California sales and use tax rate guidance",
            jurisdiction="CA",
            effective_from="2026-01-01",
            last_verified_at=LAST_VERIFIED_AT,
            notes="Statewide base rate 7.25%; district tax depends on local jurisdiction.",
        ),
    )


def _tx_refs() -> tuple[OfficialSourceRefData, ...]:
    return (
        OfficialSourceRefData(
            source_category="registration_fee_rule",
            authority_name="Texas Department of Motor Vehicles",
            source_url="https://www.txdmv.gov/motorists/register-your-vehicle",
            source_title="Texas vehicle registration",
            jurisdiction="TX",
            effective_from="2026-01-01",
            last_verified_at=LAST_VERIFIED_AT,
            notes="Base registration fee for cars and light pickups is $50.75; county fees vary.",
        ),
        OfficialSourceRefData(
            source_category="sales_tax_rule",
            authority_name="Texas Comptroller",
            source_url="https://comptroller.texas.gov/taxes/motor-vehicle/sales-use.php",
            source_title="Texas motor vehicle sales and use tax",
            jurisdiction="TX",
            effective_from="2026-01-01",
            last_verified_at=LAST_VERIFIED_AT,
            notes="Motor vehicle sales and use tax is 6.25%.",
        ),
    )


def _fl_refs() -> tuple[OfficialSourceRefData, ...]:
    return (
        OfficialSourceRefData(
            source_category="registration_fee_rule",
            authority_name="Florida Highway Safety and Motor Vehicles",
            source_url="https://www.flhsmv.gov/fees/",
            source_title="Florida title and registration fees",
            jurisdiction="FL",
            effective_from="2026-01-01",
            last_verified_at=LAST_VERIFIED_AT,
            notes="Passenger registration fee depends on weight; initial registration fee may apply; original title fee is published on fee schedule.",
        ),
        OfficialSourceRefData(
            source_category="sales_tax_rule",
            authority_name="Florida Department of Revenue",
            source_url="https://floridarevenue.com/taxes/taxesfees/Pages/sales_tax.aspx",
            source_title="Florida sales and use tax",
            jurisdiction="FL",
            effective_from="2026-01-01",
            last_verified_at=LAST_VERIFIED_AT,
            notes="State sales tax rate is 6%.",
        ),
        OfficialSourceRefData(
            source_category="local_tax_rule",
            authority_name="Florida Department of Revenue",
            source_url="https://floridarevenue.com/taxes/taxesfees/Pages/discretionary.aspx",
            source_title="Florida discretionary sales surtax",
            jurisdiction="FL",
            effective_from="2026-01-01",
            last_verified_at=LAST_VERIFIED_AT,
            notes="County surtax varies and applies only to the first $5,000 of a motor vehicle sale.",
        ),
    )


def _il_refs() -> tuple[OfficialSourceRefData, ...]:
    return (
        OfficialSourceRefData(
            source_category="registration_fee_rule",
            authority_name="Illinois Secretary of State",
            source_url="https://www.ilsos.gov/publications/pdf_publications/vsd522.pdf",
            source_title="Illinois passenger vehicle registration fees",
            jurisdiction="IL",
            effective_from="2026-01-01",
            last_verified_at=LAST_VERIFIED_AT,
            notes="Passenger vehicle registration fee is $151; title fee is maintained separately by Secretary of State.",
        ),
        OfficialSourceRefData(
            source_category="sales_tax_rule",
            authority_name="Illinois Department of Revenue",
            source_url="https://tax.illinois.gov/research/taxrates/use.html",
            source_title="Illinois use tax rates",
            jurisdiction="IL",
            effective_from="2026-01-01",
            last_verified_at=LAST_VERIFIED_AT,
            notes="Base use tax rate is 6.25%; some counties impose additional local vehicle use tax.",
        ),
        OfficialSourceRefData(
            source_category="local_tax_rule",
            authority_name="Illinois Department of Revenue",
            source_url="https://tax.illinois.gov/research/taxinformation/sales/vehicle.html",
            source_title="Illinois vehicle tax guidance",
            jurisdiction="IL",
            effective_from="2026-01-01",
            last_verified_at=LAST_VERIFIED_AT,
            notes="Local private-party motor vehicle use tax depends on location and rate tables.",
        ),
    )


def _ca_transport_improvement_fee(taxable_base_cents: int) -> int:
    vehicle_value = taxable_base_cents / 100
    if vehicle_value >= 60000:
        return 23100
    if vehicle_value >= 35000:
        return 19800
    if vehicle_value >= 25000:
        return 13200
    if vehicle_value >= 5000:
        return 6600
    return 3300


def _ca_compute(input_data: StatePricingInput) -> StatePricingComputation:
    state_tax_cents = _rate_cents(input_data.taxable_base_cents, Decimal("0.0725"))
    title_fee_cents = 2800
    registration_fee_cents = 7600
    mandatory_non_tax_fees_cents = (
        _ca_transport_improvement_fee(input_data.taxable_base_cents)
        + _rate_cents(input_data.taxable_base_cents, Decimal("0.0065"))
        + input_data.mandatory_non_tax_fees_cents
    )
    local_tax_cents = None
    missing_inputs: list[str] = []
    missing_location_precision = False
    explanation = [
        "California uses a 7.25% statewide base rate plus district tax determined by registration location.",
        "TIF and VLF are treated as mandatory non-tax fees for target OTD planning.",
    ]
    fees_low_total = None
    fees_high_total = None

    if input_data.local_tax_rate is not None:
        local_tax_cents = _rate_cents(input_data.taxable_base_cents, Decimal(str(input_data.local_tax_rate)))
        fee_total = (
            title_fee_cents
            + registration_fee_cents
            + mandatory_non_tax_fees_cents
            + state_tax_cents
            + local_tax_cents
        )
        fees_low_total = _with_doc_total(fee_total, input_data.dealer_doc_fee_cents)
        fees_high_total = fees_low_total
    else:
        missing_inputs.append("local_tax_rate")
        missing_location_precision = True

    if input_data.dealer_doc_fee_cents is None:
        missing_inputs.append("dealer_doc_fee")
        fees_low_total = None
        fees_high_total = None

    return StatePricingComputation(
        state_code="CA",
        title_fee_cents=title_fee_cents,
        registration_fee_cents=registration_fee_cents,
        state_tax_cents=state_tax_cents,
        local_tax_cents=local_tax_cents,
        mandatory_non_tax_fees_cents=mandatory_non_tax_fees_cents,
        dealer_doc_fee_assumed_cents=input_data.dealer_doc_fee_cents,
        fees_low_total_cents=fees_low_total,
        fees_high_total_cents=fees_high_total,
        missing_inputs=tuple(dict.fromkeys(missing_inputs)),
        missing_location_precision=missing_location_precision,
        explanation=tuple(explanation),
        source_refs=_ca_refs(),
    )


def _tx_compute(input_data: StatePricingInput) -> StatePricingComputation:
    state_tax_cents = _rate_cents(input_data.taxable_base_cents, Decimal("0.0625"))
    registration_fee_cents = 5075
    local_fee_low_cents = 1225 + input_data.mandatory_non_tax_fees_cents
    local_fee_high_cents = 4375 + input_data.mandatory_non_tax_fees_cents
    title_fee_cents = None
    fees_low_total = None
    fees_high_total = None
    missing_inputs: list[str] = []
    explanation = [
        "Texas motor vehicle sales tax is 6.25%.",
        "Texas title and county registration surcharges vary by county, so the official-fee portion is returned as a bounded range.",
    ]

    if input_data.registration_county:
        title_fee_cents = 2800
        local_fee_low_cents = 1225 + input_data.mandatory_non_tax_fees_cents
        local_fee_high_cents = 1225 + input_data.mandatory_non_tax_fees_cents
        explanation.append("County was supplied, so the model assumes the lower title schedule unless an override is provided later.")

    if input_data.dealer_doc_fee_cents is None:
        missing_inputs.append("dealer_doc_fee")
    else:
        if title_fee_cents is None:
            fees_low_total = (
                2800
                + registration_fee_cents
                + local_fee_low_cents
                + state_tax_cents
                + input_data.dealer_doc_fee_cents
            )
            fees_high_total = (
                3300
                + registration_fee_cents
                + local_fee_high_cents
                + state_tax_cents
                + input_data.dealer_doc_fee_cents
            )
        else:
            fees_low_total = (
                title_fee_cents
                + registration_fee_cents
                + local_fee_low_cents
                + state_tax_cents
                + input_data.dealer_doc_fee_cents
            )
            fees_high_total = fees_low_total

    if not input_data.registration_county:
        missing_inputs.append("registration_county")

    return StatePricingComputation(
        state_code="TX",
        title_fee_cents=title_fee_cents,
        registration_fee_cents=registration_fee_cents,
        state_tax_cents=state_tax_cents,
        local_tax_cents=0,
        mandatory_non_tax_fees_cents=local_fee_low_cents if title_fee_cents is not None else None,
        dealer_doc_fee_assumed_cents=input_data.dealer_doc_fee_cents,
        fees_low_total_cents=fees_low_total,
        fees_high_total_cents=fees_high_total,
        missing_inputs=tuple(dict.fromkeys(missing_inputs)),
        missing_location_precision=not bool(input_data.registration_county),
        explanation=tuple(explanation),
        source_refs=_tx_refs(),
    )


def _fl_registration_fee(weight_lbs: int | None) -> int | None:
    if weight_lbs is None:
        return None
    if weight_lbs <= 2499:
        return 1450
    if weight_lbs <= 3499:
        return 2250
    return 3250


def _fl_compute(input_data: StatePricingInput) -> StatePricingComputation:
    state_tax_cents = _rate_cents(input_data.taxable_base_cents, Decimal("0.06"))
    title_fee_cents = 7725
    registration_fee_cents = _fl_registration_fee(input_data.vehicle_weight_lbs)
    missing_inputs: list[str] = []
    explanation = [
        "Florida state sales tax is 6%.",
        "Discretionary surtax applies only to the first $5,000 of a motor vehicle sale and varies by county.",
    ]

    local_tax_cents = None
    local_tax_low_cents = 0
    local_tax_high_cents = min(input_data.taxable_base_cents, 500000) * 2 // 100
    if input_data.local_tax_rate is not None:
        local_tax_cents = _rate_cents(
            min(input_data.taxable_base_cents, 500000),
            Decimal(str(input_data.local_tax_rate)),
        )
        local_tax_low_cents = local_tax_cents
        local_tax_high_cents = local_tax_cents
    else:
        missing_inputs.append("local_tax_rate")

    initial_low_cents = 0
    initial_high_cents = 0
    if input_data.is_initial_registration is True:
        initial_low_cents = 22500
        initial_high_cents = 22500
    elif input_data.is_initial_registration is False:
        initial_low_cents = 0
        initial_high_cents = 0
    else:
        initial_high_cents = 22500
        missing_inputs.append("is_initial_registration")

    if registration_fee_cents is None:
        missing_inputs.append("vehicle_weight_lbs")
        registration_low_cents = 1450
        registration_high_cents = 3250
    else:
        registration_low_cents = registration_fee_cents
        registration_high_cents = registration_fee_cents

    fees_low_total = None
    fees_high_total = None
    if input_data.dealer_doc_fee_cents is None:
        missing_inputs.append("dealer_doc_fee")
    else:
        fees_low_total = (
            title_fee_cents
            + registration_low_cents
            + initial_low_cents
            + input_data.mandatory_non_tax_fees_cents
            + state_tax_cents
            + local_tax_low_cents
            + input_data.dealer_doc_fee_cents
        )
        fees_high_total = (
            title_fee_cents
            + registration_high_cents
            + initial_high_cents
            + input_data.mandatory_non_tax_fees_cents
            + state_tax_cents
            + local_tax_high_cents
            + input_data.dealer_doc_fee_cents
        )

    return StatePricingComputation(
        state_code="FL",
        title_fee_cents=title_fee_cents,
        registration_fee_cents=registration_fee_cents,
        state_tax_cents=state_tax_cents,
        local_tax_cents=local_tax_cents,
        mandatory_non_tax_fees_cents=input_data.mandatory_non_tax_fees_cents,
        dealer_doc_fee_assumed_cents=input_data.dealer_doc_fee_cents,
        fees_low_total_cents=fees_low_total,
        fees_high_total_cents=fees_high_total,
        missing_inputs=tuple(dict.fromkeys(missing_inputs)),
        missing_location_precision=input_data.local_tax_rate is None,
        explanation=tuple(explanation),
        source_refs=_fl_refs(),
    )


IL_SPECIAL_COUNTY_RATES: dict[str, Decimal] = {
    "cook": Decimal("0.0725"),
    "dupage": Decimal("0.07"),
    "kane": Decimal("0.07"),
    "lake": Decimal("0.07"),
    "mchenry": Decimal("0.07"),
    "will": Decimal("0.07"),
    "madison": Decimal("0.065"),
    "st. clair": Decimal("0.065"),
    "st clair": Decimal("0.065"),
}


def _il_compute(input_data: StatePricingInput) -> StatePricingComputation:
    county_key = _normalize_county(input_data.registration_county)
    local_tax_cents = None
    state_tax_cents = None
    missing_inputs: list[str] = []
    missing_location_precision = False
    explanation = [
        "Illinois base vehicle use tax is 6.25%, with higher location-based rates in some counties.",
        "Illinois registration and title fees are treated separately from sales/use tax.",
    ]

    applied_rate = None
    if input_data.local_tax_rate is not None:
        applied_rate = Decimal(str(input_data.local_tax_rate))
    elif county_key and county_key in IL_SPECIAL_COUNTY_RATES:
        applied_rate = IL_SPECIAL_COUNTY_RATES[county_key]
        explanation.append("A published Illinois county vehicle tax rate was applied from the location rule table.")
    else:
        missing_inputs.append("registration_county")
        missing_location_precision = True

    if applied_rate is not None:
        state_tax_cents = _rate_cents(input_data.taxable_base_cents, applied_rate)
        local_tax_cents = 0

    title_fee_cents = 16500
    registration_fee_cents = 15100 + (10000 if input_data.is_zero_emission else 0)
    fees_low_total = None
    fees_high_total = None

    if input_data.dealer_doc_fee_cents is None:
        missing_inputs.append("dealer_doc_fee")
    elif state_tax_cents is not None:
        fees_low_total = (
            title_fee_cents
            + registration_fee_cents
            + input_data.mandatory_non_tax_fees_cents
            + state_tax_cents
            + input_data.dealer_doc_fee_cents
        )
        fees_high_total = fees_low_total

    return StatePricingComputation(
        state_code="IL",
        title_fee_cents=title_fee_cents,
        registration_fee_cents=registration_fee_cents,
        state_tax_cents=state_tax_cents,
        local_tax_cents=local_tax_cents,
        mandatory_non_tax_fees_cents=input_data.mandatory_non_tax_fees_cents,
        dealer_doc_fee_assumed_cents=input_data.dealer_doc_fee_cents,
        fees_low_total_cents=fees_low_total,
        fees_high_total_cents=fees_high_total,
        missing_inputs=tuple(dict.fromkeys(missing_inputs)),
        missing_location_precision=missing_location_precision,
        explanation=tuple(explanation),
        source_refs=_il_refs(),
    )


def compute_state_pricing(input_data: StatePricingInput) -> StatePricingComputation:
    state_code = (input_data.state_code or "").strip().upper()
    if state_code == "CA":
        return _ca_compute(input_data)
    if state_code == "TX":
        return _tx_compute(input_data)
    if state_code == "FL":
        return _fl_compute(input_data)
    if state_code == "IL":
        return _il_compute(input_data)
    raise ValueError(f"Unsupported pricing state: {state_code}")

