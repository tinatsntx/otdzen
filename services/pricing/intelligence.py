from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.db.models import (
    Conversation,
    InventoryUnit,
    MsrpResolution,
    OfficialSourceRef,
    Quote,
    TargetPriceSnapshot,
    VehicleIdentitySnapshot,
    VehicleRequest,
)
from services.pricing.clean_otd import quote_financials_from_models
from services.pricing.money import cents_to_float, money_to_cents
from services.pricing.modules.identity_resolver import identity_resolver
from services.pricing.modules.msrp_resolver import MsrpResolverInput, resolve_msrp
from services.pricing.modules.source_reconciliation import evaluate_quote_comparability
from services.pricing.modules.state_pricing import StatePricingInput, compute_state_pricing
from services.pricing.modules.target_price_engine import TargetPriceEngineInput, compute_target_price
from services.pricing.modules.types import (
    IncentiveEvaluationData,
    MsrpResolutionData,
    OfficialSourceRefData,
    StatePricingComputation,
    TargetPriceComputation,
    VehicleIdentityResolution,
)


def _source_refs_to_json(source_refs: tuple[OfficialSourceRefData, ...] | list[OfficialSourceRefData]) -> list[dict[str, Any]]:
    return [source_ref.to_dict() for source_ref in source_refs]


def _money_or_none(cents: int | None) -> float | None:
    return cents_to_float(cents) if cents is not None else None


def _money_to_optional_cents(value: float | int | None) -> int | None:
    if value is None:
        return None
    return money_to_cents(value)


def _identity_resolution_to_payload(snapshot: VehicleIdentitySnapshot) -> dict[str, Any]:
    return {
        "id": snapshot.id,
        "vehicle_request_id": snapshot.vehicle_request_id,
        "inventory_unit_id": snapshot.inventory_unit_id,
        "vin": snapshot.vin,
        "stock_number": snapshot.stock_number,
        "year": snapshot.year,
        "make": snapshot.make,
        "model": snapshot.model,
        "trim_label": snapshot.trim_label,
        "body_class": snapshot.body_class,
        "drivetrain": snapshot.drivetrain,
        "fuel_type": snapshot.fuel_type,
        "manufacturer_name": snapshot.manufacturer_name,
        "vpic_decoded": bool(snapshot.vpic_decoded),
        "vpic_payload_json": snapshot.vpic_payload_json or {},
        "fueleconomy_vehicle_id": snapshot.fueleconomy_vehicle_id,
        "confidence": snapshot.confidence,
        "unresolved_fields_json": list(snapshot.unresolved_fields_json or []),
        "created_at": snapshot.created_at,
    }


def _msrp_resolution_to_payload(record: MsrpResolution) -> dict[str, Any]:
    return {
        "id": record.id,
        "vehicle_identity_snapshot_id": record.vehicle_identity_snapshot_id,
        "base_msrp": record.base_msrp,
        "factory_options_total": record.factory_options_total,
        "destination_charge": record.destination_charge,
        "monroney_total_price": record.monroney_total_price,
        "credit_program_msrp": record.credit_program_msrp,
        "displayed_dealer_msrp": record.displayed_dealer_msrp,
        "source_rank": record.source_rank,
        "source_type": record.source_type,
        "vin_specific": bool(record.vin_specific),
        "confidence": record.confidence,
        "mismatches_json": list(record.mismatches_json or []),
        "raw_source_refs_json": list(record.raw_source_refs_json or []),
        "created_at": record.created_at,
    }


def _state_pricing_to_payload(state_pricing: StatePricingComputation) -> dict[str, Any]:
    return {
        "state_code": state_pricing.state_code,
        "title_fee": _money_or_none(state_pricing.title_fee_cents),
        "registration_fee": _money_or_none(state_pricing.registration_fee_cents),
        "state_tax": _money_or_none(state_pricing.state_tax_cents),
        "local_tax": _money_or_none(state_pricing.local_tax_cents),
        "mandatory_non_tax_fees": _money_or_none(state_pricing.mandatory_non_tax_fees_cents),
        "dealer_doc_fee_assumed": _money_or_none(state_pricing.dealer_doc_fee_assumed_cents),
        "fees_low_total": _money_or_none(state_pricing.fees_low_total_cents),
        "fees_high_total": _money_or_none(state_pricing.fees_high_total_cents),
        "missing_inputs": list(state_pricing.missing_inputs),
        "missing_location_precision": state_pricing.missing_location_precision,
        "explanation": list(state_pricing.explanation),
        "source_refs": _source_refs_to_json(state_pricing.source_refs),
    }


def _target_snapshot_to_payload(snapshot: TargetPriceSnapshot) -> dict[str, Any]:
    return {
        "id": snapshot.id,
        "vehicle_request_id": snapshot.vehicle_request_id,
        "inventory_unit_id": snapshot.inventory_unit_id,
        "msrp_resolution_id": snapshot.msrp_resolution_id,
        "pricing_mode": snapshot.pricing_mode,
        "target_mode": snapshot.target_mode,
        "target_selling_price": snapshot.target_selling_price,
        "target_otd": snapshot.target_otd,
        "target_otd_low": snapshot.target_otd_low,
        "target_otd_high": snapshot.target_otd_high,
        "verified_oem_incentives_total": snapshot.verified_oem_incentives_total,
        "conditional_incentives_total": snapshot.conditional_incentives_total,
        "dealer_doc_fee_assumed": snapshot.dealer_doc_fee_assumed,
        "title_fee": snapshot.title_fee,
        "registration_fee": snapshot.registration_fee,
        "state_tax": snapshot.state_tax,
        "local_tax": snapshot.local_tax,
        "mandatory_non_tax_fees": snapshot.mandatory_non_tax_fees,
        "buyer_accepted_addons": snapshot.buyer_accepted_addons,
        "formula_version": snapshot.formula_version,
        "confidence": snapshot.confidence,
        "missing_inputs_json": list(snapshot.missing_inputs_json or []),
        "source_refs_json": list(snapshot.source_refs_json or []),
        "created_at": snapshot.created_at,
    }


def _incentives_to_payload(incentives: tuple[IncentiveEvaluationData, ...]) -> list[dict[str, Any]]:
    return [
        {
            "incentive_id": incentive.incentive_id,
            "incentive_type": incentive.incentive_type,
            "label": incentive.label,
            "amount": _money_or_none(incentive.amount_cents),
            "eligible": incentive.eligible,
            "eligibility_reason": incentive.eligibility_reason,
            "source_type": incentive.source_type,
            "verified": incentive.verified,
            "effective_from": incentive.effective_from,
            "effective_to": incentive.effective_to,
        }
        for incentive in incentives
    ]


async def _persist_source_refs(db: AsyncSession, source_refs: list[OfficialSourceRefData] | tuple[OfficialSourceRefData, ...]) -> None:
    for source_ref in source_refs:
        existing = await db.execute(
            select(OfficialSourceRef).where(OfficialSourceRef.source_url == source_ref.source_url)
        )
        record = existing.scalar_one_or_none()
        if record is not None:
            continue
        db.add(
            OfficialSourceRef(
                source_category=source_ref.source_category,
                authority_name=source_ref.authority_name,
                source_url=source_ref.source_url,
                source_title=source_ref.source_title,
                jurisdiction=source_ref.jurisdiction,
                effective_from=source_ref.effective_from,
                effective_to=source_ref.effective_to,
                last_verified_at=source_ref.last_verified_at,
                notes=source_ref.notes,
            )
        )
    await db.flush()


async def _load_request_and_inventory(
    db: AsyncSession,
    *,
    vehicle_request_id: int | None,
    inventory_unit_id: int | None,
) -> tuple[VehicleRequest | None, InventoryUnit | None]:
    vehicle_request = await db.get(VehicleRequest, vehicle_request_id) if vehicle_request_id else None
    inventory_unit = await db.get(InventoryUnit, inventory_unit_id) if inventory_unit_id else None
    return vehicle_request, inventory_unit


async def resolve_vehicle_snapshot(
    db: AsyncSession,
    *,
    vehicle_request_id: int | None = None,
    inventory_unit_id: int | None = None,
    vin: str | None = None,
    stock_number: str | None = None,
    year: int | None = None,
    make: str | None = None,
    model: str | None = None,
    trim_label: str | None = None,
    drivetrain: str | None = None,
    listing_url: str | None = None,
) -> tuple[VehicleIdentitySnapshot, VehicleIdentityResolution]:
    vehicle_request, inventory_unit = await _load_request_and_inventory(
        db,
        vehicle_request_id=vehicle_request_id,
        inventory_unit_id=inventory_unit_id,
    )
    resolved = await identity_resolver.resolve(
        vin=vin or (inventory_unit.vin if inventory_unit else None),
        stock_number=stock_number or (inventory_unit.stock_number if inventory_unit else None),
        year=year or (int(vehicle_request.year_range) if vehicle_request and str(vehicle_request.year_range).isdigit() else None),
        make=make or (inventory_unit.make if inventory_unit else None) or (vehicle_request.make if vehicle_request else None),
        model=model or (inventory_unit.model if inventory_unit else None) or (vehicle_request.model if vehicle_request else None),
        trim_label=trim_label or (inventory_unit.trim if inventory_unit else None) or (vehicle_request.trim if vehicle_request else None),
        drivetrain=drivetrain or (inventory_unit.drivetrain if inventory_unit else None) or (vehicle_request.drivetrain if vehicle_request else None),
        listing_url=listing_url or (inventory_unit.listing_url if inventory_unit else None),
    )
    await _persist_source_refs(db, resolved.source_refs)
    snapshot = VehicleIdentitySnapshot(
        vehicle_request_id=vehicle_request.id if vehicle_request else None,
        inventory_unit_id=inventory_unit.id if inventory_unit else None,
        vin=resolved.vin,
        stock_number=resolved.stock_number,
        year=resolved.year,
        make=resolved.make,
        model=resolved.model,
        trim_label=resolved.trim_label,
        body_class=resolved.body_class,
        drivetrain=resolved.drivetrain,
        fuel_type=resolved.fuel_type,
        manufacturer_name=resolved.manufacturer_name,
        vpic_decoded=resolved.vpic_decoded,
        vpic_payload_json=resolved.vpic_payload,
        fueleconomy_vehicle_id=resolved.fueleconomy_vehicle_id,
        confidence=resolved.confidence,
        unresolved_fields_json=list(resolved.unresolved_fields),
    )
    db.add(snapshot)
    await db.flush()
    return snapshot, resolved


async def resolve_vehicle_payload(db: AsyncSession, **kwargs: Any) -> dict[str, Any]:
    snapshot, resolved = await resolve_vehicle_snapshot(db, **kwargs)
    return {
        "identity_snapshot": _identity_resolution_to_payload(snapshot),
        "source_refs": _source_refs_to_json(resolved.source_refs),
    }


async def resolve_msrp_snapshot(
    db: AsyncSession,
    *,
    vehicle_request_id: int | None = None,
    inventory_unit_id: int | None = None,
    vehicle_identity_snapshot_id: int | None = None,
    vin: str | None = None,
    year: int | None = None,
    make: str | None = None,
    model: str | None = None,
    trim_label: str | None = None,
    base_msrp: float | None = None,
    factory_options_total: float | None = None,
    destination_charge: float | None = None,
    monroney_total_price: float | None = None,
    credit_program_msrp: float | None = None,
    displayed_dealer_msrp: float | None = None,
    dealer_addons_total: float | None = None,
    source_type_hint: str | None = None,
) -> tuple[MsrpResolution, MsrpResolutionData]:
    inventory_unit = await db.get(InventoryUnit, inventory_unit_id) if inventory_unit_id else None
    identity_snapshot = await db.get(VehicleIdentitySnapshot, vehicle_identity_snapshot_id) if vehicle_identity_snapshot_id else None
    identity_resolution = None
    if identity_snapshot is not None:
        identity_resolution = VehicleIdentityResolution(
            vin=identity_snapshot.vin,
            stock_number=identity_snapshot.stock_number,
            year=identity_snapshot.year,
            make=identity_snapshot.make,
            model=identity_snapshot.model,
            trim_label=identity_snapshot.trim_label,
            body_class=identity_snapshot.body_class,
            drivetrain=identity_snapshot.drivetrain,
            fuel_type=identity_snapshot.fuel_type,
            manufacturer_name=identity_snapshot.manufacturer_name,
            vpic_decoded=bool(identity_snapshot.vpic_decoded),
            vpic_payload=identity_snapshot.vpic_payload_json or {},
            fueleconomy_vehicle_id=identity_snapshot.fueleconomy_vehicle_id,
            confidence=identity_snapshot.confidence,
            unresolved_fields=tuple(identity_snapshot.unresolved_fields_json or []),
            source_refs=(),
        )
    elif any(value is not None for value in [vin, year, make, model, trim_label, inventory_unit_id, vehicle_request_id]):
        identity_snapshot, identity_resolution = await resolve_vehicle_snapshot(
            db,
            vehicle_request_id=vehicle_request_id,
            inventory_unit_id=inventory_unit_id,
            vin=vin,
            year=year,
            make=make,
            model=model,
            trim_label=trim_label,
        )

    resolved = resolve_msrp(
        MsrpResolverInput(
            identity=identity_resolution,
            base_msrp_cents=_money_to_optional_cents(base_msrp if base_msrp is not None else (inventory_unit.base_msrp if inventory_unit else None)),
            factory_options_total_cents=_money_to_optional_cents(
                factory_options_total if factory_options_total is not None else (inventory_unit.factory_options_total if inventory_unit else None)
            ),
            destination_charge_cents=_money_to_optional_cents(
                destination_charge if destination_charge is not None else (inventory_unit.destination_charge if inventory_unit else None)
            ),
            monroney_total_price_cents=_money_to_optional_cents(
                monroney_total_price if monroney_total_price is not None else (inventory_unit.monroney_total_price if inventory_unit else None)
            ),
            credit_program_msrp_cents=_money_to_optional_cents(
                credit_program_msrp if credit_program_msrp is not None else (inventory_unit.credit_program_msrp if inventory_unit else None)
            ),
            displayed_dealer_msrp_cents=_money_to_optional_cents(
                displayed_dealer_msrp if displayed_dealer_msrp is not None else (inventory_unit.displayed_dealer_msrp if inventory_unit else None)
            ),
            dealer_addons_total_cents=_money_to_optional_cents(dealer_addons_total),
            source_type_hint=source_type_hint or (inventory_unit.msrp_source_type if inventory_unit else None),
            fallback_trim_estimate_cents=_money_to_optional_cents(
                monroney_total_price
                if monroney_total_price is not None
                else (inventory_unit.msrp if inventory_unit else None)
            ),
        )
    )
    await _persist_source_refs(db, resolved.source_refs)

    record = MsrpResolution(
        vehicle_identity_snapshot_id=identity_snapshot.id if identity_snapshot else None,
        base_msrp=_money_or_none(resolved.base_msrp_cents),
        factory_options_total=_money_or_none(resolved.factory_options_total_cents),
        destination_charge=_money_or_none(resolved.destination_charge_cents),
        monroney_total_price=_money_or_none(resolved.monroney_total_price_cents),
        credit_program_msrp=_money_or_none(resolved.credit_program_msrp_cents),
        displayed_dealer_msrp=_money_or_none(resolved.displayed_dealer_msrp_cents),
        source_rank=resolved.source_rank,
        source_type=resolved.source_type,
        vin_specific=resolved.vin_specific,
        confidence=resolved.confidence,
        mismatches_json=list(resolved.mismatches),
        raw_source_refs_json=list(resolved.raw_source_refs),
    )
    db.add(record)
    await db.flush()

    if inventory_unit is not None:
        inventory_unit.base_msrp = record.base_msrp
        inventory_unit.factory_options_total = record.factory_options_total
        inventory_unit.destination_charge = record.destination_charge
        inventory_unit.monroney_total_price = record.monroney_total_price
        inventory_unit.credit_program_msrp = record.credit_program_msrp
        inventory_unit.displayed_dealer_msrp = record.displayed_dealer_msrp
        inventory_unit.msrp_source_rank = record.source_rank
        inventory_unit.msrp_source_type = record.source_type
        inventory_unit.msrp_vin_specific = record.vin_specific
        inventory_unit.msrp_confidence = record.confidence
        inventory_unit.msrp_last_verified_at = record.created_at
        await db.flush()

    return record, resolved


async def resolve_msrp_payload(db: AsyncSession, **kwargs: Any) -> dict[str, Any]:
    record, resolved = await resolve_msrp_snapshot(db, **kwargs)
    return {
        "msrp_resolution": _msrp_resolution_to_payload(record),
        "source_refs": _source_refs_to_json(resolved.source_refs),
    }


async def compute_target_snapshot(
    db: AsyncSession,
    *,
    vehicle_request_id: int | None = None,
    inventory_unit_id: int | None = None,
    quote_id: int | None = None,
    msrp_resolution_id: int | None = None,
    vehicle_identity_snapshot_id: int | None = None,
    registration_state: str | None = None,
    registration_county: str | None = None,
    registration_zip: str | None = None,
    target_otd: float | None = None,
    walk_away_otd: float | None = None,
    pricing_mode: str | None = None,
    target_mode: str | None = None,
    planned_discount: float | None = None,
    verified_oem_incentives_total: float = 0,
    conditional_incentives_total: float = 0,
    dealer_doc_fee: float | None = None,
    buyer_accepted_addons: float = 0,
    mandatory_non_tax_fees: float | None = None,
    local_tax_rate: float | None = None,
    is_initial_registration: bool | None = None,
    vehicle_weight_lbs: int | None = None,
    is_zero_emission: bool | None = None,
    quote_anchor_selling_price_cents: int | None = None,
) -> tuple[TargetPriceSnapshot, TargetPriceComputation, StatePricingComputation]:
    vehicle_request = await db.get(VehicleRequest, vehicle_request_id) if vehicle_request_id else None
    inventory_unit = await db.get(InventoryUnit, inventory_unit_id) if inventory_unit_id else None
    quote = await db.get(Quote, quote_id) if quote_id else None
    msrp_resolution_record = await db.get(MsrpResolution, msrp_resolution_id) if msrp_resolution_id else None

    if msrp_resolution_record is None and any([vehicle_request_id, inventory_unit_id, vehicle_identity_snapshot_id]):
        msrp_resolution_record, _ = await resolve_msrp_snapshot(
            db,
            vehicle_request_id=vehicle_request_id,
            inventory_unit_id=inventory_unit_id,
            vehicle_identity_snapshot_id=vehicle_identity_snapshot_id,
        )

    msrp_resolution = None
    if msrp_resolution_record is not None:
        msrp_resolution = MsrpResolutionData(
            base_msrp_cents=money_to_cents(msrp_resolution_record.base_msrp),
            factory_options_total_cents=money_to_cents(msrp_resolution_record.factory_options_total),
            destination_charge_cents=money_to_cents(msrp_resolution_record.destination_charge),
            monroney_total_price_cents=money_to_cents(msrp_resolution_record.monroney_total_price),
            credit_program_msrp_cents=money_to_cents(msrp_resolution_record.credit_program_msrp),
            displayed_dealer_msrp_cents=money_to_cents(msrp_resolution_record.displayed_dealer_msrp),
            source_rank=msrp_resolution_record.source_rank,
            source_type=msrp_resolution_record.source_type,
            vin_specific=bool(msrp_resolution_record.vin_specific),
            confidence=msrp_resolution_record.confidence,
            mismatches=tuple(msrp_resolution_record.mismatches_json or []),
            raw_source_refs=tuple(msrp_resolution_record.raw_source_refs_json or []),
            source_refs=(),
        )

    effective_state = (registration_state or "").strip().upper()
    if not effective_state and vehicle_request is not None:
        effective_state = (vehicle_request.registration_state or "").strip().upper()
    if not effective_state and vehicle_request is not None:
        effective_state = (vehicle_request.purchase_state or "").strip().upper()
    if not effective_state:
        raise ValueError("registration_state or purchase_state is required for target pricing")

    effective_zero_emission = is_zero_emission
    if effective_zero_emission is None and vehicle_identity_snapshot_id:
        identity_snapshot = await db.get(VehicleIdentitySnapshot, vehicle_identity_snapshot_id)
        if identity_snapshot and identity_snapshot.fuel_type:
            effective_zero_emission = "electric" in identity_snapshot.fuel_type.casefold() or "fuel cell" in identity_snapshot.fuel_type.casefold()

    if quote is not None and quote_anchor_selling_price_cents is None and quote.clean_selling_price is not None:
        quote_anchor_selling_price_cents = money_to_cents(quote.clean_selling_price)

    estimated_taxable_base_cents = quote_anchor_selling_price_cents
    if estimated_taxable_base_cents is None and msrp_resolution is not None and msrp_resolution.monroney_total_price_cents is not None:
        estimated_taxable_base_cents = max(
            msrp_resolution.monroney_total_price_cents
            - money_to_cents(verified_oem_incentives_total)
            - (_money_to_optional_cents(planned_discount) or 0),
            0,
        )
    if estimated_taxable_base_cents is None:
        estimated_taxable_base_cents = 0

    state_pricing = compute_state_pricing(
        StatePricingInput(
            state_code=effective_state,
            taxable_base_cents=estimated_taxable_base_cents,
            registration_county=registration_county or (vehicle_request.registration_county if vehicle_request else None),
            registration_zip=registration_zip or (vehicle_request.registration_zip if vehicle_request else None),
            local_tax_rate=local_tax_rate,
            dealer_doc_fee_cents=_money_to_optional_cents(dealer_doc_fee if dealer_doc_fee is not None else (quote.doc_fee if quote else None)),
            mandatory_non_tax_fees_cents=money_to_cents(
                mandatory_non_tax_fees if mandatory_non_tax_fees is not None else (quote.other_fees_total if quote else None)
            ),
            vehicle_weight_lbs=vehicle_weight_lbs,
            is_initial_registration=is_initial_registration,
            is_zero_emission=effective_zero_emission,
        )
    )
    await _persist_source_refs(db, state_pricing.source_refs)

    computation = compute_target_price(
        TargetPriceEngineInput(
            msrp_resolution=msrp_resolution,
            state_pricing=state_pricing,
            request_target_otd_cents=_money_to_optional_cents(
                target_otd if target_otd is not None else (vehicle_request.target_otd if vehicle_request else None)
            ),
            walk_away_otd_cents=_money_to_optional_cents(
                walk_away_otd if walk_away_otd is not None else (vehicle_request.walk_away_otd if vehicle_request else None)
            ),
            target_mode=target_mode or (vehicle_request.target_mode if vehicle_request else None),
            pricing_mode=pricing_mode or (vehicle_request.pricing_mode if vehicle_request else None),
            planned_discount_cents=_money_to_optional_cents(planned_discount),
            verified_oem_incentives_total_cents=money_to_cents(verified_oem_incentives_total),
            conditional_incentives_total_cents=money_to_cents(conditional_incentives_total),
            buyer_accepted_addons_cents=money_to_cents(buyer_accepted_addons),
            quote_anchor_selling_price_cents=quote_anchor_selling_price_cents,
        )
    )

    snapshot = TargetPriceSnapshot(
        vehicle_request_id=vehicle_request.id if vehicle_request else None,
        inventory_unit_id=inventory_unit.id if inventory_unit else None,
        msrp_resolution_id=msrp_resolution_record.id if msrp_resolution_record else None,
        pricing_mode=computation.pricing_mode,
        target_mode=computation.target_mode,
        target_selling_price=_money_or_none(computation.target_selling_price_cents),
        target_otd=_money_or_none(computation.target_otd_cents),
        target_otd_low=_money_or_none(computation.target_otd_low_cents),
        target_otd_high=_money_or_none(computation.target_otd_high_cents),
        verified_oem_incentives_total=_money_or_none(computation.verified_oem_incentives_total_cents),
        conditional_incentives_total=_money_or_none(computation.conditional_incentives_total_cents),
        dealer_doc_fee_assumed=_money_or_none(computation.dealer_doc_fee_assumed_cents),
        title_fee=_money_or_none(computation.title_fee_cents),
        registration_fee=_money_or_none(computation.registration_fee_cents),
        state_tax=_money_or_none(computation.state_tax_cents),
        local_tax=_money_or_none(computation.local_tax_cents),
        mandatory_non_tax_fees=_money_or_none(computation.mandatory_non_tax_fees_cents),
        buyer_accepted_addons=_money_or_none(computation.buyer_accepted_addons_cents),
        formula_version=computation.formula_version,
        confidence=computation.confidence,
        missing_inputs_json=list(computation.missing_inputs),
        source_refs_json=_source_refs_to_json(computation.source_refs),
    )
    db.add(snapshot)
    await db.flush()

    if vehicle_request is not None:
        vehicle_request.pricing_mode = computation.pricing_mode
        vehicle_request.target_mode = computation.target_mode
        vehicle_request.pricing_confidence = computation.confidence
        vehicle_request.registration_state = effective_state
        if registration_county is not None:
            vehicle_request.registration_county = registration_county
        if registration_zip is not None:
            vehicle_request.registration_zip = registration_zip
        await db.flush()

    return snapshot, computation, state_pricing


async def compute_target_payload(db: AsyncSession, **kwargs: Any) -> dict[str, Any]:
    snapshot, computation, state_pricing = await compute_target_snapshot(db, **kwargs)
    return {
        "target_price_snapshot": _target_snapshot_to_payload(snapshot),
        "state_pricing": _state_pricing_to_payload(state_pricing),
        "incentives": _incentives_to_payload(computation.incentive_evaluations),
        "source_refs": _source_refs_to_json(computation.source_refs),
        "explanation": list(computation.explanation),
    }


async def build_request_price_plan(db: AsyncSession, vehicle_request: VehicleRequest) -> dict[str, Any]:
    latest_quote_result = await db.execute(
        select(Quote)
        .join(Conversation, Conversation.id == Quote.conversation_id)
        .where(Conversation.vehicle_request_id == vehicle_request.id)
        .order_by(Quote.id.desc())
        .limit(1)
    )
    latest_quote = latest_quote_result.scalar_one_or_none()
    inventory_unit_id = latest_quote.inventory_unit_id if latest_quote and latest_quote.inventory_unit_id else None
    if inventory_unit_id is None:
        inventory_match_result = await db.execute(
            select(InventoryUnit)
            .where(
                InventoryUnit.make == vehicle_request.make,
                InventoryUnit.model == vehicle_request.model,
                InventoryUnit.trim == vehicle_request.trim,
            )
            .order_by(InventoryUnit.last_seen_at.desc(), InventoryUnit.id.desc())
            .limit(1)
        )
        inventory_match = inventory_match_result.scalar_one_or_none()
        inventory_unit_id = inventory_match.id if inventory_match is not None else None
    identity_snapshot, _ = await resolve_vehicle_snapshot(
        db,
        vehicle_request_id=vehicle_request.id,
        inventory_unit_id=inventory_unit_id,
    )
    msrp_record, _ = await resolve_msrp_snapshot(
        db,
        vehicle_request_id=vehicle_request.id,
        inventory_unit_id=inventory_unit_id,
        vehicle_identity_snapshot_id=identity_snapshot.id,
    )

    quote_anchor = money_to_cents(latest_quote.clean_selling_price) if latest_quote and latest_quote.clean_selling_price is not None else None
    target_snapshot, target_computation, state_pricing = await compute_target_snapshot(
        db,
        vehicle_request_id=vehicle_request.id,
        inventory_unit_id=inventory_unit_id,
        quote_id=latest_quote.id if latest_quote else None,
        msrp_resolution_id=msrp_record.id,
        vehicle_identity_snapshot_id=identity_snapshot.id,
        quote_anchor_selling_price_cents=quote_anchor,
    )

    return {
        "vehicle_request_id": vehicle_request.id,
        "vehicle_identity_snapshot": _identity_resolution_to_payload(identity_snapshot),
        "msrp_resolution": _msrp_resolution_to_payload(msrp_record),
        "target_price_snapshot": _target_snapshot_to_payload(target_snapshot),
        "state_pricing": _state_pricing_to_payload(state_pricing),
        "incentives": _incentives_to_payload(target_computation.incentive_evaluations),
        "source_refs": _source_refs_to_json(target_computation.source_refs),
        "latest_quote_id": latest_quote.id if latest_quote else None,
        "explanation": list(target_computation.explanation),
    }


async def recompute_quote_target(db: AsyncSession, quote: Quote) -> dict[str, Any]:
    conversation = await db.get(Conversation, quote.conversation_id)
    if conversation is None:
        raise ValueError("Quote conversation not found")
    vehicle_request = await db.get(VehicleRequest, conversation.vehicle_request_id)
    if vehicle_request is None:
        raise ValueError("Vehicle request not found")

    from packages.db.models import FeeLine  # local import to avoid widening the top-level import list

    fee_rows = await db.execute(select(FeeLine).where(FeeLine.quote_id == quote.id).order_by(FeeLine.id.asc()))
    fees = fee_rows.scalars().all()
    financials = quote_financials_from_models(quote, fees)

    identity_snapshot, identity_resolution = await resolve_vehicle_snapshot(
        db,
        vehicle_request_id=vehicle_request.id,
        inventory_unit_id=quote.inventory_unit_id,
    )
    msrp_record, msrp_resolution = await resolve_msrp_snapshot(
        db,
        vehicle_request_id=vehicle_request.id,
        inventory_unit_id=quote.inventory_unit_id,
        vehicle_identity_snapshot_id=identity_snapshot.id,
        dealer_addons_total=quote.dealer_addons_total,
        displayed_dealer_msrp=None,
    )
    comparability = evaluate_quote_comparability(
        quote=quote,
        financials=financials,
        identity=identity_resolution,
        msrp_resolution=msrp_resolution,
    )
    quote.clean_selling_price = _money_or_none(comparability.clean_selling_price_cents)
    quote.vehicle_identity_snapshot_id = identity_snapshot.id
    quote.source_ranked_msrp_resolution_id = msrp_record.id
    quote.comparability_status = comparability.comparability_status
    quote.non_comparable_reason_codes_json = list(comparability.reason_codes)
    await db.flush()

    target_snapshot, target_computation, state_pricing = await compute_target_snapshot(
        db,
        vehicle_request_id=vehicle_request.id,
        inventory_unit_id=quote.inventory_unit_id,
        quote_id=quote.id,
        msrp_resolution_id=msrp_record.id,
        vehicle_identity_snapshot_id=identity_snapshot.id,
        pricing_mode="quote_evidence_driven",
        target_mode="quote_evidence_driven",
        quote_anchor_selling_price_cents=comparability.clean_selling_price_cents,
        verified_oem_incentives_total=quote.manufacturer_incentives or 0,
        conditional_incentives_total=quote.conditional_rebates_total or 0,
        dealer_doc_fee=quote.doc_fee,
        mandatory_non_tax_fees=quote.other_fees_total,
        buyer_accepted_addons=quote.dealer_addons_total if quote.dealer_addons_total and quote.dealer_addons_total > 0 else 0,
    )
    quote.target_price_snapshot_id = target_snapshot.id
    await db.flush()

    return {
        "quote_id": quote.id,
        "comparability_status": comparability.comparability_status,
        "reason_codes": list(comparability.reason_codes),
        "clean_selling_price": _money_or_none(comparability.clean_selling_price_cents),
        "vehicle_identity_snapshot": _identity_resolution_to_payload(identity_snapshot),
        "msrp_resolution": _msrp_resolution_to_payload(msrp_record),
        "target_price_snapshot": _target_snapshot_to_payload(target_snapshot),
        "state_pricing": _state_pricing_to_payload(state_pricing),
        "incentives": _incentives_to_payload(target_computation.incentive_evaluations),
        "source_refs": _source_refs_to_json(target_computation.source_refs),
        "explanation": list(target_computation.explanation),
    }
