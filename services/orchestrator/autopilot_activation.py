from __future__ import annotations

from typing import Any

from packages.core.enums import FinanceMode
from packages.db.models import VehicleRequest


AUTOPILOT_ACTIVATION_STATUSES = {
    "requested",
    "ready_for_operator_review",
    "blocked_missing_requirements",
    "kickoff_plan_prepared",
    "cancelled",
}

FORBIDDEN_KICKOFF_SIDE_EFFECTS = [
    "bootstrap_conversations",
    "send_email",
    "submit_webforms",
    "send_sms",
    "place_voice_calls",
    "start_live_chat",
    "start_contact_discovery",
    "create_outbound_messages",
]

POLICY_REMINDERS = [
    "Every outbound draft must pass policy middleware before it can be queued.",
    "Credit, deposit, title, trade, contract, payment, and signature actions require explicit buyer approval.",
    "Autopilot activation is non-binding and cannot start dealer contact by itself.",
    "Production email, SMS, webform, voice, live chat, and contact-discovery side effects stay disabled for this kickoff plan.",
]

BUYER_APPROVAL_REMINDERS = [
    "Do not submit a credit application or authorize a credit pull.",
    "Do not authorize a deposit, payment, wire, card charge, or ACH transfer.",
    "Do not accept a purchase order, contract, final worksheet, or signature request.",
    "Do not make title, registration, lienholder, or trade-transfer commitments.",
]


def build_autopilot_kickoff_plan(
    *,
    vehicle_request: VehicleRequest,
    readiness_snapshot: dict[str, Any] | None,
) -> dict[str, Any]:
    snapshot = readiness_snapshot or {}
    checklist = snapshot.get("checklist") if isinstance(snapshot.get("checklist"), list) else []
    missing_items = [
        {
            "key": item.get("key"),
            "label": item.get("label"),
            "message": item.get("message"),
        }
        for item in checklist
        if isinstance(item, dict) and item.get("required") and item.get("status") != "complete"
    ]
    finance_mode = _enum_value(vehicle_request.finance_mode).lower()
    recommended_first_channel = "email_draft_review"
    if missing_items:
        recommended_next_internal_action = "Resolve readiness blockers before drafting any dealer contact."
    else:
        recommended_next_internal_action = "Operator reviews dealer set and prepares only policy-checked draft strategy."

    return {
        "plan_only": True,
        "outreach_triggered": False,
        "recommended_dealer_set_source": "readiness_snapshot_or_existing_request_coverage",
        "recommended_first_channel": recommended_first_channel,
        "recommended_next_internal_action": recommended_next_internal_action,
        "readiness_checklist_snapshot": [
            {
                "key": item.get("key"),
                "status": item.get("status"),
                "required": item.get("required", True),
            }
            for item in checklist
            if isinstance(item, dict)
        ],
        "missing_data": missing_items,
        "request_context": {
            "vehicle_request_id": vehicle_request.id,
            "make": vehicle_request.make,
            "model": vehicle_request.model,
            "trim": vehicle_request.trim,
            "year_range": vehicle_request.year_range,
            "purchase_state": vehicle_request.purchase_state,
            "search_city": vehicle_request.search_city,
            "radius_miles": vehicle_request.radius_miles,
            "finance_mode": finance_mode or FinanceMode.UNDECIDED.value,
            "target_otd": vehicle_request.target_otd,
            "walk_away_otd": vehicle_request.walk_away_otd,
        },
        "policy_reminders": POLICY_REMINDERS,
        "buyer_approval_reminders": BUYER_APPROVAL_REMINDERS,
        "forbidden_actions": FORBIDDEN_KICKOFF_SIDE_EFFECTS,
    }


def _enum_value(value: Any) -> str:
    return value.value if hasattr(value, "value") else str(value or "")
