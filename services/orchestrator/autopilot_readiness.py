from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from packages.core.enums import FinanceMode
from packages.db.models import Buyer, VehicleRequest


@dataclass(frozen=True)
class AutopilotReadinessSignals:
    new_vehicle_pilot: bool = False
    quote_count: int = 0
    artifact_count: int = 0
    public_audit_imported: bool = False
    conversation_count: int = 0
    matching_dealer_count: int = 0
    pending_approval_count: int = 0
    policy_ready: bool = True
    activation_requested: bool = False


def _enum_value(value: Any) -> str:
    return value.value if hasattr(value, "value") else str(value)


def _complete(key: str, label: str, message: str, *, required: bool = True, value: Any | None = None) -> dict[str, Any]:
    return {
        "key": key,
        "label": label,
        "status": "complete",
        "required": required,
        "message": message,
        "value": value,
    }


def _missing(key: str, label: str, message: str, *, required: bool = True, value: Any | None = None) -> dict[str, Any]:
    return {
        "key": key,
        "label": label,
        "status": "missing" if required else "warning",
        "required": required,
        "message": message,
        "value": value,
    }


def evaluate_autopilot_readiness(
    *,
    vehicle_request: VehicleRequest,
    buyer: Buyer,
    signals: AutopilotReadinessSignals,
) -> dict[str, Any]:
    checklist: list[dict[str, Any]] = []

    vehicle_ready = all(
        bool(getattr(vehicle_request, field, None))
        for field in ("year_range", "make", "model", "trim")
    )
    checklist.append(
        _complete(
            "vehicle_identity",
            "Vehicle identity",
            "Year, make, model, and trim are defined.",
        )
        if vehicle_ready
        else _missing(
            "vehicle_identity",
            "Vehicle identity",
            "Add the year, make, model, and trim before requesting Autopilot.",
        )
    )

    checklist.append(
        _complete(
            "target_otd",
            "Target OTD",
            "Target out-the-door price is set.",
            value=vehicle_request.target_otd,
        )
        if (vehicle_request.target_otd or 0) > 0
        else _missing("target_otd", "Target OTD", "Set a target OTD before requesting Autopilot.")
    )

    walkaway = getattr(vehicle_request, "walk_away_otd", None)
    checklist.append(
        _complete("walkaway_otd", "Walk-away OTD", "Walk-away limit is set.", value=walkaway)
        if walkaway is not None and walkaway > 0
        else _missing(
            "walkaway_otd",
            "Walk-away OTD",
            "Add a walk-away OTD so Autopilot knows where to stop.",
        )
    )

    finance_mode = _enum_value(vehicle_request.finance_mode).lower()
    checklist.append(
        _complete("finance_mode", "Payment mode", f"Payment mode is {finance_mode}.")
        if finance_mode and finance_mode != FinanceMode.UNDECIDED.value
        else _missing(
            "finance_mode",
            "Payment mode",
            "Choose cash, finance, or lease before requesting Autopilot.",
        )
    )

    search_ready = bool(vehicle_request.purchase_state) and bool(vehicle_request.radius_miles)
    checklist.append(
        _complete("search_area", "Search area", "Dealer search area is defined.")
        if search_ready
        else _missing(
            "search_area",
            "Search area",
            "Set a purchase state and search radius before requesting Autopilot.",
        )
    )

    quote_context_ready = signals.new_vehicle_pilot or signals.quote_count > 0 or signals.artifact_count > 0 or signals.public_audit_imported
    checklist.append(
        _complete(
            "quote_or_public_audit_context",
            "Quote context",
            "Pilot intake can start without an existing dealer quote." if signals.new_vehicle_pilot else "A quote, upload, or imported public audit is attached.",
        )
        if quote_context_ready
        else _missing(
            "quote_or_public_audit_context",
            "Quote context",
            "Attach a dealer quote or public quote audit before requesting Autopilot.",
        )
    )

    dealer_context_ready = signals.conversation_count > 0 or signals.matching_dealer_count > 0
    checklist.append(
        _complete(
            "dealer_or_sourcing_context",
            "Dealer context",
            "Dealer coverage or an existing dealer thread is available.",
        )
        if dealer_context_ready
        else _missing(
            "dealer_or_sourcing_context",
            "Dealer context",
            "Add dealer coverage or rerun sourcing so Autopilot has safe dealer targets.",
        )
    )

    buyer_contact_ready = bool((buyer.email or "").strip())
    checklist.append(
        _complete(
            "buyer_contact_authorization",
            "Buyer contact",
            "Buyer account email is available for control and approvals.",
        )
        if buyer_contact_ready
        else _missing(
            "buyer_contact_authorization",
            "Buyer contact",
            "Buyer account contact details are required before requesting Autopilot.",
        )
    )

    checklist.append(
        _complete(
            "approval_gate_understanding",
            "Approval gates",
            "Sensitive money, credit, title, trade, contract, and signature actions remain approval-gated.",
        )
    )

    checklist.append(
        _complete(
            "policy_channel_readiness",
            "Policy channel readiness",
            "Outbound actions must still pass policy middleware before any draft or delivery.",
        )
        if signals.policy_ready
        else _missing(
            "policy_channel_readiness",
            "Policy channel readiness",
            "Policy middleware is not ready for outbound action review.",
        )
    )

    blocking_reasons = [
        item["message"]
        for item in checklist
        if item["required"] and item["status"] != "complete"
    ]
    warnings: list[str] = []
    if signals.pending_approval_count > 0:
        warnings.append(
            f"{signals.pending_approval_count} approval gate(s) are still pending. Autopilot intent will not resolve them automatically."
        )
    if signals.quote_count == 0 and signals.public_audit_imported:
        warnings.append("Imported public audit context is present, but no dealer-verified quote has been marked verified yet.")

    ready = not blocking_reasons
    status = "requested" if ready and signals.activation_requested else "ready" if ready else "needs_input"
    recommended_next_action = (
        "Autopilot intent is already recorded. AI policy checks and buyer approval gates must clear before any outbound action."
        if status == "requested"
        else "Request Autopilot when you are ready. This records intent only and does not contact dealers."
        if ready
        else blocking_reasons[0]
    )

    return {
        "vehicle_request_id": vehicle_request.id,
        "ready": ready,
        "status": status,
        "checklist": checklist,
        "blocking_reasons": blocking_reasons,
        "warnings": warnings,
        "recommended_next_action": recommended_next_action,
        "activation_requested": signals.activation_requested,
    }
