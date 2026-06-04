import asyncio
import json

from sqlalchemy import select

from packages.core.enums import ActorType
from packages.db.models import AuditEvent, AutopilotActivationRequest, ProductEvent
from services.messaging.template_registry import AUTOPILOT_KICKOFF_TEMPLATE_ID, AUTOPILOT_KICKOFF_TEMPLATE_VERSION
from test_autopilot_activation_queue import (
    _admin_headers,
    _buyer_headers,
    _client,
    _run_with_db,
    _seed_ready_context,
)
from test_autopilot_authorization import _channel_record_counts
from test_autopilot_final_preflight import _prepare_approved_activation
from test_autopilot_outreach_staging import _run_preflight


def _stage_ready_run(client) -> tuple[int, int]:
    activation_id, _gate_id = _prepare_approved_activation(client)
    preflight = _run_preflight(client, activation_id)
    assert preflight["status"] == "passed"
    response = client.post(
        f"/api/admin/autopilot-activations/{activation_id}/stage-outreach-run",
        headers=_admin_headers(),
    )
    assert response.status_code == 200
    return activation_id, response.json()["run"]["id"]


def test_operator_can_view_complete_evidence_pack_without_outbound_side_effects(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        activation_id, run_id = _stage_ready_run(client)

        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        response = client.get(
            f"/api/admin/autopilot-activations/{activation_id}/evidence-pack",
            headers=_admin_headers(),
        )
        assert response.status_code == 200
        payload = response.json()
        serialized = json.dumps(payload)
        assert payload["activation_request_id"] == activation_id
        assert payload["staged_run_id"] == run_id
        assert payload["vehicle_request_summary"]["status"] == "available"
        assert payload["buyer_summary_safe"]["email_present"] is True
        assert "buyer1@example.com" not in serialized
        assert "sales@austintoyota.example" not in serialized
        assert '"body_text"' not in serialized
        assert '"body_html"' not in serialized
        assert payload["kickoff_draft_summary"]["status"] == "available"
        assert payload["kickoff_draft_summary"]["template_metadata_status"] == "available"
        assert payload["kickoff_draft_summary"]["template_id"] == AUTOPILOT_KICKOFF_TEMPLATE_ID
        assert payload["kickoff_draft_summary"]["template_version"] == AUTOPILOT_KICKOFF_TEMPLATE_VERSION
        assert payload["kickoff_draft_summary"]["draft_fingerprint"].startswith("sha256:")
        assert payload["kickoff_draft_summary"]["policy_alignment_status"] == "policy_checked_current_fingerprint"
        assert len(payload["kickoff_draft_summary"]["draft_excerpt"]) <= 243
        assert payload["final_preflight_summary"]["status"] == "available"
        assert payload["staged_run_summary"]["status"] == "available"
        assert payload["launch_eligibility_summary"]["status"] == "available"
        assert payload["no_outbound_side_effect_summary"]["no_live_outreach_performed"] is True

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            product_events = (await session.execute(select(ProductEvent))).scalars().all()
            audit_events = (await session.execute(select(AuditEvent))).scalars().all()
            assert after_counts == before_counts
            assert "autopilot_evidence_pack_viewed" in [event.event_name for event in product_events]
            assert "autopilot.evidence_pack_viewed" in [event.event_type for event in audit_events]

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_evidence_pack_legacy_draft_metadata_degrades_gracefully(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        activation_id, _run_id = _stage_ready_run(client)

        async with session_factory() as session:
            activation = await session.get(AutopilotActivationRequest, activation_id)
            assert activation is not None
            plan = activation.kickoff_plan_json if isinstance(activation.kickoff_plan_json, dict) else {}
            packet = dict(plan.get("kickoff_draft_packet") or {})
            for key in (
                "template_id",
                "template_version",
                "template_purpose",
                "template_risk_level",
                "requires_policy_check",
                "allowed_channels",
                "template_inputs_summary",
                "draft_fingerprint",
                "policy_checked_at",
                "policy_checked_template_id",
                "policy_checked_template_version",
                "policy_checked_draft_fingerprint",
            ):
                packet.pop(key, None)
            packet["policy_decision_json"] = {"allowed": True, "reason": "legacy policy payload"}
            activation.kickoff_plan_json = {**plan, "kickoff_draft_packet": packet}
            await session.commit()

        response = client.get(
            f"/api/admin/autopilot-activations/{activation_id}/evidence-pack",
            headers=_admin_headers(),
        )
        assert response.status_code == 200
        summary = response.json()["kickoff_draft_summary"]
        assert summary["status"] == "available"
        assert summary["template_metadata_status"] == "missing"
        assert summary["template_metadata_reason"] == "legacy_packet_without_template_metadata"
        assert summary["policy_alignment_status"] == "legacy_packet_without_template_metadata"

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_evidence_pack_missing_sections_degrade_gracefully(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        activation_response = client.post("/api/vehicle-requests/1/request-autopilot", headers=_buyer_headers(1))
        assert activation_response.status_code == 200
        activation_id = activation_response.json()["activation"]["id"]

        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        response = client.get(
            f"/api/admin/autopilot-activations/{activation_id}/evidence-pack",
            headers=_admin_headers(),
        )
        assert response.status_code == 200
        payload = response.json()
        assert payload["kickoff_plan_summary"]["status"] == "available"
        assert payload["kickoff_draft_summary"]["status"] == "available"
        assert payload["authorization_summary"]["status"] == "available"
        assert payload["authorization_summary"]["authorization_status"] == "policy_safe_outreach_ready"
        assert payload["final_preflight_summary"]["status"] == "missing"
        assert payload["staged_run_summary"]["status"] == "missing"
        assert payload["launch_eligibility_summary"]["status"] == "missing"

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            assert after_counts == before_counts

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_evidence_pack_redacts_unsafe_payloads(monkeypatch):
    async def scenario(_session_factory):
        client = _client()
        activation_id, _run_id = _stage_ready_run(client)

        # Inject unsafe event payloads through existing audit/product surfaces; the
        # evidence pack may summarize the event but must not expose the values.
        async with _session_factory() as session:
            session.add_all(
                [
                    AuditEvent(
                        actor_type=ActorType.OPERATOR,
                        actor_id="admin@otdzen.app",
                        buyer_id=1,
                        entity_type="autopilot_activation_request",
                        entity_id=str(activation_id),
                        event_type="autopilot.test_unsafe_payload",
                        payload_json={
                            "token": "super-secret-token",
                            "note": "Call 512-555-1212 or buyer1@example.com, SSN 123-45-6789",
                            "nested": {"webhook_payload": {"password": "p@ssw0rd"}},
                        },
                    ),
                    ProductEvent(
                        event_name="autopilot_test_unsafe_product_payload",
                        actor_type="operator",
                        buyer_id=1,
                        vehicle_request_id=1,
                        entity_type="autopilot_activation_request",
                        entity_id=str(activation_id),
                        source="test",
                        route="/api/admin/autopilot-activations/1/evidence-pack",
                        properties_json={
                            "secret": "product-secret",
                            "summary": "Email buyer1@example.com and phone 512-555-1212",
                        },
                    ),
                ]
            )
            await session.commit()

        response = client.get(
            f"/api/admin/autopilot-activations/{activation_id}/evidence-pack",
            headers=_admin_headers(),
        )
        assert response.status_code == 200
        serialized = json.dumps(response.json())
        assert "super-secret-token" not in serialized
        assert "product-secret" not in serialized
        assert "p@ssw0rd" not in serialized
        assert "123-45-6789" not in serialized
        assert "512-555-1212" not in serialized
        assert "buyer1@example.com" not in serialized
        assert response.json()["privacy_redaction_summary"]["sensitive_fields_redacted"] >= 2
        assert response.json()["privacy_redaction_summary"]["sensitive_strings_redacted"] >= 1

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_evidence_pack_is_operator_protected_and_missing_records_404(monkeypatch):
    async def scenario(_session_factory):
        client = _client()
        activation_id, run_id = _stage_ready_run(client)

        buyer_blocked = client.get(
            f"/api/admin/autopilot-activations/{activation_id}/evidence-pack",
            headers=_buyer_headers(1),
        )
        unauthenticated = client.get(f"/api/admin/autopilot-activations/{activation_id}/evidence-pack")
        missing_activation = client.get("/api/admin/autopilot-activations/999/evidence-pack", headers=_admin_headers())
        run_buyer_blocked = client.get(
            f"/api/admin/autopilot-outreach-runs/{run_id}/evidence-pack",
            headers=_buyer_headers(1),
        )
        missing_run = client.get("/api/admin/autopilot-outreach-runs/999/evidence-pack", headers=_admin_headers())

        assert buyer_blocked.status_code == 403
        assert unauthenticated.status_code in {401, 403}
        assert missing_activation.status_code == 404
        assert run_buyer_blocked.status_code == 403
        assert missing_run.status_code == 404

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_staged_run_evidence_pack_endpoint_uses_requested_run(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        activation_id, run_id = _stage_ready_run(client)

        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        response = client.get(
            f"/api/admin/autopilot-outreach-runs/{run_id}/evidence-pack",
            headers=_admin_headers(),
        )
        assert response.status_code == 200
        payload = response.json()
        assert payload["activation_request_id"] == activation_id
        assert payload["staged_run_id"] == run_id
        assert payload["staged_run_summary"]["id"] == run_id
        assert payload["staged_run_summary"]["execution_enabled"] is False

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            assert after_counts == before_counts

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))
