from packages.core.enums import FinanceMode, RequestStatus
from packages.db.models import VehicleRequest
from services.messaging.template_registry import (
    AUTOPILOT_KICKOFF_TEMPLATE_ID,
    AUTOPILOT_KICKOFF_TEMPLATE_VERSION,
    build_draft_fingerprint,
    get_template,
    list_templates,
)
from services.orchestrator.autopilot_activation import build_autopilot_kickoff_draft


def _vehicle_request() -> VehicleRequest:
    return VehicleRequest(
        id=42,
        buyer_id=7,
        purchase_state="TX",
        search_city="Austin",
        make="Toyota",
        model="RAV4",
        trim="XLE",
        year_range="2026",
        drivetrain="AWD",
        msrp_cap=43000,
        target_otd=41000,
        walk_away_otd=42500,
        finance_mode=FinanceMode.CASH,
        radius_miles=100,
        status=RequestStatus.AWAITING_QUOTES,
    )


def _dealer_set_summary() -> dict[str, object]:
    return {
        "dealer_context_present": True,
        "available_dealer_count": 3,
        "in_search_area_dealer_count": 2,
        "eligible_email_dealer_count": 2,
        "contact_discovery_queued": 0,
    }


def test_static_template_registry_contains_autopilot_kickoff_entry():
    template = get_template(AUTOPILOT_KICKOFF_TEMPLATE_ID)

    assert template.template_version == AUTOPILOT_KICKOFF_TEMPLATE_VERSION
    assert template.purpose == "first dealer outreach draft requesting itemized OTD quote"
    assert template.risk_level == "outbound_preparation"
    assert template.requires_policy_check is True
    assert template.allowed_channels == ("email_draft_review", "webform")
    assert template in list_templates()


def test_kickoff_draft_packet_has_template_metadata_and_stable_fingerprint():
    first = build_autopilot_kickoff_draft(
        vehicle_request=_vehicle_request(),
        dealer_set_summary=_dealer_set_summary(),
        prepared_at="2026-05-28T10:00:00+00:00",
        activation_request_id=123,
    )
    second = build_autopilot_kickoff_draft(
        vehicle_request=_vehicle_request(),
        dealer_set_summary=_dealer_set_summary(),
        prepared_at="2026-05-28T10:05:00+00:00",
        activation_request_id=123,
    )

    assert first["template_id"] == AUTOPILOT_KICKOFF_TEMPLATE_ID
    assert first["template_version"] == AUTOPILOT_KICKOFF_TEMPLATE_VERSION
    assert first["template_purpose"] == "first dealer outreach draft requesting itemized OTD quote"
    assert first["template_risk_level"] == "outbound_preparation"
    assert first["requires_policy_check"] is True
    assert first["allowed_channels"] == ["email_draft_review", "webform"]
    assert first["draft_fingerprint"].startswith("sha256:")
    assert first["draft_fingerprint"] == second["draft_fingerprint"]
    assert first["template_inputs_summary"]["activation_request_id"] == 123
    assert first["template_inputs_summary"]["vehicle_request_id"] == 42
    assert first["template_inputs_summary"]["privacy_profile"] == "summary_counts_and_ids_only"


def test_draft_fingerprint_changes_when_template_version_or_draft_text_changes():
    packet = build_autopilot_kickoff_draft(
        vehicle_request=_vehicle_request(),
        dealer_set_summary=_dealer_set_summary(),
        prepared_at="2026-05-28T10:00:00+00:00",
    )

    version_changed = build_draft_fingerprint(
        template_id=packet["template_id"],
        template_version="v2",
        subject=packet["subject"],
        body_text=packet["body_text"],
        webform_message_preview=packet["webform_message_preview"],
        disclosure_text=packet["disclosure_text"],
        recommended_first_channel=packet["recommended_first_channel"],
    )
    body_changed = build_draft_fingerprint(
        template_id=packet["template_id"],
        template_version=packet["template_version"],
        subject=packet["subject"],
        body_text=f"{packet['body_text']}\nPlease confirm stock number.",
        webform_message_preview=packet["webform_message_preview"],
        disclosure_text=packet["disclosure_text"],
        recommended_first_channel=packet["recommended_first_channel"],
    )

    assert version_changed != packet["draft_fingerprint"]
    assert body_changed != packet["draft_fingerprint"]
