from __future__ import annotations

from typing import Any

from packages.core.enums import FinanceMode
from packages.db.models import VehicleRequest
from services.messaging.template_registry import (
    AUTOPILOT_KICKOFF_TEMPLATE_ID,
    build_autopilot_kickoff_template_inputs_summary,
    build_draft_fingerprint,
    get_template,
)
from services.messaging.templates import disclosure_footer, ensure_disclosure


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
        recommended_next_internal_action = "Automation reviews the dealer set and prepares only policy-checked draft strategy."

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


def vehicle_request_label(vehicle_request: VehicleRequest) -> str:
    return " ".join(
        part
        for part in (
            str(vehicle_request.year_range or "").strip(),
            str(vehicle_request.make or "").strip(),
            str(vehicle_request.model or "").strip(),
            str(vehicle_request.trim or "").strip(),
        )
        if part
    )


def build_autopilot_kickoff_draft(
    *,
    vehicle_request: VehicleRequest,
    dealer_set_summary: dict[str, Any],
    prepared_at: str,
    activation_request_id: int | None = None,
) -> dict[str, Any]:
    request_label = vehicle_request_label(vehicle_request)
    missing_context = kickoff_draft_missing_context(vehicle_request=vehicle_request, dealer_set_summary=dealer_set_summary)
    base_packet: dict[str, Any] = {
        "draft_status": "missing_context" if missing_context else "prepared",
        "prepared_at": prepared_at,
        "subject": "",
        "body_text": "",
        "webform_message_preview": "",
        "dealer_set_summary": dealer_set_summary,
        "recommended_first_channel": "email_draft_review",
        "policy_decision_json": {},
        "blocking_reasons": missing_context,
        "disclosure_text": disclosure_footer(),
        "forbidden_side_effects_confirmed": True,
    }
    if missing_context:
        return with_autopilot_kickoff_template_metadata(
            base_packet,
            vehicle_request=vehicle_request,
            dealer_set_summary=dealer_set_summary,
            activation_request_id=activation_request_id,
        )

    subject = f"OTD quote request: {request_label}"
    body_lines = [
        "Hello Internet Sales Team,",
        "",
        f"OTDZEN is requesting a written, itemized out-the-door quote for {request_label}.",
        "Please include the VIN or stock number if it is not already listed.",
        "",
        "Please break out each of these lines:",
        "- Selling price before taxes and fees",
        "- Dealer discount",
        "- Manufacturer incentives or rebates, with any conditions separated",
        "- Doc fee",
        "- Dealer-installed products, accessories, protection packages, or add-ons",
        "- Taxes",
        "- Title and registration",
        "- Any other mandatory fees",
        "- Final total out-the-door amount",
        "",
        "For any dealer-installed product or add-on, please state whether it is optional, mandatory, taxable, and removable.",
        "If any incentive depends on dealer financing, lease structure, trade allowance, or another condition, please separate it from the clean OTD total.",
        "",
        "Thank you for keeping the quote written and itemized.",
    ]
    body_text = ensure_disclosure("\n".join(body_lines))
    webform_message_preview = ensure_disclosure(
        "OTDZEN is requesting a written, itemized out-the-door quote for "
        f"{request_label}. Please include VIN or stock number, selling price, dealer discount, manufacturer incentives, "
        "doc fee, dealer-installed products/add-ons, taxes, title/registration, other mandatory fees, and final OTD total. "
        "Please state whether add-ons are optional, mandatory, taxable, and removable."
    )

    return with_autopilot_kickoff_template_metadata(
        {
            **base_packet,
            "subject": subject,
            "body_text": body_text,
            "webform_message_preview": webform_message_preview,
        },
        vehicle_request=vehicle_request,
        dealer_set_summary=dealer_set_summary,
        activation_request_id=activation_request_id,
    )


def with_autopilot_kickoff_template_metadata(
    packet: dict[str, Any],
    *,
    vehicle_request: VehicleRequest,
    dealer_set_summary: dict[str, Any],
    activation_request_id: int | None = None,
) -> dict[str, Any]:
    template = get_template(AUTOPILOT_KICKOFF_TEMPLATE_ID)
    metadata = template.metadata()
    packet_with_metadata = {
        **packet,
        **metadata,
        "template_inputs_summary": build_autopilot_kickoff_template_inputs_summary(
            vehicle_request=vehicle_request,
            dealer_set_summary=dealer_set_summary,
            activation_request_id=activation_request_id,
        ),
    }
    packet_with_metadata["draft_fingerprint"] = build_draft_fingerprint(
        template_id=packet_with_metadata["template_id"],
        template_version=packet_with_metadata["template_version"],
        subject=packet_with_metadata.get("subject"),
        body_text=packet_with_metadata.get("body_text"),
        webform_message_preview=packet_with_metadata.get("webform_message_preview"),
        disclosure_text=packet_with_metadata.get("disclosure_text"),
        recommended_first_channel=packet_with_metadata.get("recommended_first_channel"),
    )
    return packet_with_metadata


def kickoff_draft_missing_context(
    *,
    vehicle_request: VehicleRequest,
    dealer_set_summary: dict[str, Any],
) -> list[str]:
    missing: list[str] = []
    for field_name, label in (
        ("year_range", "vehicle year"),
        ("make", "vehicle make"),
        ("model", "vehicle model"),
        ("trim", "vehicle trim"),
    ):
        if not str(getattr(vehicle_request, field_name, "") or "").strip():
            missing.append(f"Missing {label}.")
    if int(dealer_set_summary.get("available_dealer_count") or 0) <= 0:
        missing.append("No non-internal dealer context is available for this request.")
    return missing


def _enum_value(value: Any) -> str:
    return value.value if hasattr(value, "value") else str(value or "")
