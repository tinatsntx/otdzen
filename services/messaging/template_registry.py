from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
import json
from typing import Any


AUTOPILOT_KICKOFF_TEMPLATE_ID = "autopilot.kickoff_itemized_otd"
AUTOPILOT_KICKOFF_TEMPLATE_VERSION = "v1"


@dataclass(frozen=True)
class DraftTemplate:
    template_id: str
    template_version: str
    purpose: str
    risk_level: str
    requires_policy_check: bool
    allowed_channels: tuple[str, ...]

    def metadata(self) -> dict[str, Any]:
        return {
            "template_id": self.template_id,
            "template_version": self.template_version,
            "template_purpose": self.purpose,
            "template_risk_level": self.risk_level,
            "requires_policy_check": self.requires_policy_check,
            "allowed_channels": list(self.allowed_channels),
        }


AUTOPILOT_KICKOFF_TEMPLATE = DraftTemplate(
    template_id=AUTOPILOT_KICKOFF_TEMPLATE_ID,
    template_version=AUTOPILOT_KICKOFF_TEMPLATE_VERSION,
    purpose="first dealer outreach draft requesting itemized OTD quote",
    risk_level="outbound_preparation",
    requires_policy_check=True,
    allowed_channels=("email_draft_review", "webform"),
)

_TEMPLATE_REGISTRY = {
    AUTOPILOT_KICKOFF_TEMPLATE.template_id: AUTOPILOT_KICKOFF_TEMPLATE,
}


def get_template(template_id: str) -> DraftTemplate:
    try:
        return _TEMPLATE_REGISTRY[template_id]
    except KeyError as exc:
        raise KeyError(f"Unknown draft template: {template_id}") from exc


def list_templates() -> tuple[DraftTemplate, ...]:
    return tuple(_TEMPLATE_REGISTRY.values())


def build_autopilot_kickoff_template_inputs_summary(
    *,
    vehicle_request: Any,
    dealer_set_summary: dict[str, Any],
    activation_request_id: int | None = None,
) -> dict[str, Any]:
    return {
        "privacy_profile": "summary_counts_and_ids_only",
        "vehicle_request_id": getattr(vehicle_request, "id", None),
        "activation_request_id": activation_request_id,
        "vehicle_context": {
            "year_present": bool(str(getattr(vehicle_request, "year_range", "") or "").strip()),
            "make_present": bool(str(getattr(vehicle_request, "make", "") or "").strip()),
            "model_present": bool(str(getattr(vehicle_request, "model", "") or "").strip()),
            "trim_present": bool(str(getattr(vehicle_request, "trim", "") or "").strip()),
            "purchase_state": _safe_short_value(getattr(vehicle_request, "purchase_state", None)),
            "finance_mode": _enum_value(getattr(vehicle_request, "finance_mode", None)),
            "radius_miles": _safe_int(getattr(vehicle_request, "radius_miles", None)),
            "target_otd_present": getattr(vehicle_request, "target_otd", None) is not None,
            "walk_away_otd_present": getattr(vehicle_request, "walk_away_otd", None) is not None,
        },
        "dealer_set_context": {
            "dealer_context_present": bool(dealer_set_summary.get("dealer_context_present")),
            "available_dealer_count": _safe_int(dealer_set_summary.get("available_dealer_count")),
            "in_search_area_dealer_count": _safe_int(dealer_set_summary.get("in_search_area_dealer_count")),
            "eligible_email_dealer_count": _safe_int(dealer_set_summary.get("eligible_email_dealer_count")),
            "contact_discovery_queued": _safe_int(dealer_set_summary.get("contact_discovery_queued")),
        },
        "excluded_fields": [
            "raw_quote_text",
            "uploaded_document_content",
            "email_bodies",
            "sms_bodies",
            "phone_numbers",
            "email_addresses",
            "tokens",
            "secrets",
            "parser_payloads",
            "transcripts",
            "file_blobs",
        ],
    }


def build_draft_fingerprint(
    *,
    template_id: str,
    template_version: str,
    subject: str | None,
    body_text: str | None,
    webform_message_preview: str | None,
    disclosure_text: str | None,
    recommended_first_channel: str | None,
) -> str:
    payload = {
        "template_id": template_id,
        "template_version": template_version,
        "subject": subject or "",
        "body_text": body_text or "",
        "webform_message_preview": webform_message_preview or "",
        "disclosure_text": disclosure_text or "",
        "recommended_first_channel": recommended_first_channel or "",
    }
    serialized = json.dumps(payload, ensure_ascii=True, separators=(",", ":"), sort_keys=True)
    return f"sha256:{sha256(serialized.encode('utf-8')).hexdigest()}"


def _enum_value(value: Any) -> str | None:
    if value is None:
        return None
    return value.value if hasattr(value, "value") else str(value)


def _safe_short_value(value: Any) -> str | None:
    text = str(value or "").strip()
    return text[:32] or None


def _safe_int(value: Any) -> int | None:
    try:
        if value is None:
            return None
        return int(value)
    except (TypeError, ValueError):
        return None
