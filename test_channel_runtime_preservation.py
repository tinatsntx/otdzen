from pathlib import Path

from services.evaluation.channel_runtime_preservation import (
    LIVE_PROVIDER_NAMES,
    PRESERVED_CHANNEL_SURFACES,
    evaluate_channel_runtime_preservation,
)


REPO_ROOT = Path(__file__).resolve().parent


def test_channel_runtime_preservation_smoke_passes_current_repo():
    report = evaluate_channel_runtime_preservation(REPO_ROOT)

    assert report.passed, {
        check.name: check.failures
        for check in report.checks
        if not check.passed
    }


def test_channel_runtime_preservation_blocks_live_execution_providers():
    report = evaluate_channel_runtime_preservation(REPO_ROOT)
    provider_check = next(check for check in report.checks if check.name == "execution_provider_boundary")
    blocked_results = provider_check.details["blocked_results"]

    assert set(blocked_results) == LIVE_PROVIDER_NAMES
    for provider_result in blocked_results.values():
        assert provider_result == {
            "adapter": "blocked",
            "status": "blocked",
            "allowed": False,
            "external_provider_called": False,
            "outbound_record_created": False,
        }


def test_channel_runtime_preservation_reports_explicit_surface_manifest():
    report = evaluate_channel_runtime_preservation(REPO_ROOT)
    surface_check = next(check for check in report.checks if check.name == "preserved_surface_manifest")
    surfaces = surface_check.details["surfaces"]

    assert set(surfaces) == set(PRESERVED_CHANNEL_SURFACES)
    for surface_name, surface in surfaces.items():
        assert surface["summary"], surface_name
        assert surface["models"], surface_name
        assert surface["routes"], surface_name
        assert surface["source_files"], surface_name

    assert "Conversation" in surfaces["dealer_conversations_and_messages"]["models"]
    assert "Message" in surfaces["dealer_conversations_and_messages"]["models"]
    assert "/api/conversations/{conversation_id}/send-next" in surfaces["dealer_conversations_and_messages"]["routes"]
    assert "SourcingJob" in surfaces["dealer_outreach_and_inventory_sourcing"]["models"]
    assert "OutreachHook" in surfaces["dealer_outreach_and_inventory_sourcing"]["models"]
    assert (
        "/api/conversations/bootstrap-with-inventory-hook"
        in surfaces["dealer_outreach_and_inventory_sourcing"]["routes"]
    )
    assert "/api/contact-discovery/{attempt_id}/transcript" in surfaces["live_chat_and_contact_discovery"]["routes"]
    assert "/ws/twilio/conversation-relay" in surfaces["voice"]["routes"]
