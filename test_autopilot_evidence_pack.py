import asyncio
from datetime import timedelta
import json

from sqlalchemy import select

from packages.core.enums import (
    ActorType,
    ConversationChannel,
    ConversationState,
    MessageDirection,
    QuoteStatus,
)
from packages.core.time import utc_now
from packages.db.models import (
    AuditEvent,
    AutopilotActivationPayment,
    AutopilotActivationRequest,
    AutopilotApprovalDigest,
    AutopilotDispatch,
    AutopilotOutreachRun,
    AutopilotTargetEnvelope,
    AutopilotTargetEnvelopeSet,
    Conversation,
    EmailDeliveryEvent,
    Message,
    ProductEvent,
    Quote,
)
from services.messaging.template_registry import AUTOPILOT_KICKOFF_TEMPLATE_ID, AUTOPILOT_KICKOFF_TEMPLATE_VERSION
from test_autopilot_activation_queue import (
    _admin_headers,
    _buyer_headers,
    _client,
    _run_with_db,
    _seed_ready_context,
)
from test_autopilot_authorization import (
    _channel_record_counts,
    _prepare_paid_outreach_plan,
)


def _stage_ready_run(client) -> tuple[int, int]:
    plan = _prepare_paid_outreach_plan(client, approve=True)
    response = client.post(
        f"/api/admin/autopilot-outreach-runs/{plan.run_id}/revalidate",
        headers=_admin_headers(),
    )
    assert response.status_code == 200, response.text
    assert response.json()["result"]["status"] == "passed"
    return plan.activation_id, plan.run_id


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
        assert payload["launch_eligibility_summary"]["status"] == "missing"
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


def test_evidence_pack_records_live_delivery_and_inbound_round_trip_without_content(monkeypatch):
    monkeypatch.setenv("OTDZEN_AUTOPILOT_INTERNAL_CANARY_ENABLED", "false")

    async def scenario(session_factory):
        client = _client()
        activation_id, run_id = _stage_ready_run(client)

        async with session_factory() as session:
            run = await session.get(AutopilotOutreachRun, run_id)
            assert run is not None
            envelope = (
                await session.execute(
                    select(AutopilotTargetEnvelope)
                    .join(
                        AutopilotTargetEnvelopeSet,
                        AutopilotTargetEnvelope.envelope_set_id
                        == AutopilotTargetEnvelopeSet.id,
                    )
                    .where(AutopilotTargetEnvelopeSet.outreach_run_id == run_id)
                )
            ).scalars().first()
            digest = (
                await session.execute(
                    select(AutopilotApprovalDigest).where(
                        AutopilotApprovalDigest.outreach_run_id == run_id
                    )
                )
            ).scalar_one()
            payment = (
                await session.execute(
                    select(AutopilotActivationPayment).where(
                        AutopilotActivationPayment.activation_request_id == activation_id
                    )
                )
            ).scalar_one()
            assert envelope is not None
            conversation = Conversation(
                buyer_id=run.buyer_id,
                dealer_id=envelope.dealer_id,
                vehicle_request_id=run.vehicle_request_id,
                channel=ConversationChannel.EMAIL,
                state=ConversationState.AWAITING_DEALER,
                subject_line="Sensitive dealer subject",
                dealer_email="private-dealer@example.test",
                disclosure_version="otdzen-dealer-disclosure-v1",
                policy_snapshot_json={"allowed": True},
            )
            session.add(conversation)
            await session.flush()
            outbound = Message(
                conversation_id=conversation.id,
                autopilot_outreach_run_id=run_id,
                buyer_id=run.buyer_id,
                provider="sendgrid",
                provider_message_id="sensitive-provider-id",
                direction=MessageDirection.OUTBOUND,
                channel=ConversationChannel.EMAIL,
                subject="Sensitive dealer subject",
                body_text="Sensitive kickoff body",
                from_address="quotes@otdzen.com",
                to_address="private-dealer@example.test",
                delivery_status="sent",
                parse_status="not_applicable",
                sent_at=utc_now(),
            )
            session.add(outbound)
            await session.flush()
            dispatch = AutopilotDispatch(
                buyer_id=run.buyer_id,
                vehicle_request_id=run.vehicle_request_id,
                outreach_run_id=run_id,
                target_envelope_id=envelope.id,
                approval_digest_id=digest.id,
                approval_gate_id=digest.approval_gate_id,
                dealer_id=envelope.dealer_id,
                conversation_id=conversation.id,
                message_id=outbound.id,
                payment_source_type="autopilot_activation_payment",
                activation_payment_id=payment.id,
                channel="email",
                status="sent",
                idempotency_key=f"evidence-live-{run_id}",
                attempt_count=1,
                touch_kind="kickoff",
                touch_sequence=0,
                disclosure_version="otdzen-dealer-disclosure-v1",
                provider_name="sendgrid",
                provider_message_id_hash="a" * 64,
                redacted_provider_receipt_json={
                    "provider": "sendgrid",
                    "status": "sent",
                    "provider_message_id_sha256": "a" * 64,
                    "raw_provider_receipt_included": False,
                    "external_provider_called": True,
                },
                sent_at=utc_now(),
            )
            session.add(dispatch)
            await session.flush()
            session.add(
                EmailDeliveryEvent(
                    message_id=outbound.id,
                    provider="sendgrid",
                    event_type="delivered",
                    provider_event_id="redacted-test-event",
                    occurred_at=utc_now(),
                    payload_json={
                        "signature_verified": True,
                        "signature_scheme": "ecdsa_sha256",
                        "raw_payload_included": False,
                    },
                )
            )
            inbound = Message(
                conversation_id=conversation.id,
                autopilot_outreach_run_id=run_id,
                buyer_id=dispatch.buyer_id,
                provider="sendgrid",
                direction=MessageDirection.INBOUND,
                channel=ConversationChannel.EMAIL,
                subject="Sensitive dealer subject",
                body_text="Sensitive quote body 31,250 OTD",
                from_address="private-dealer@example.test",
                to_address="quotes@otdzen.com",
                delivery_status="received",
                parse_status="parsed",
                received_at=utc_now() + timedelta(seconds=1),
            )
            session.add(inbound)
            await session.flush()
            session.add(
                Quote(
                    conversation_id=conversation.id,
                    autopilot_outreach_run_id=run_id,
                    buyer_id=dispatch.buyer_id,
                    vehicle_request_id=dispatch.vehicle_request_id,
                    dealer_id=dispatch.dealer_id,
                    source_message_id=inbound.id,
                    source_type="sendgrid_inbound_parse",
                    out_the_door_total=31_250.0,
                    parse_confidence=0.99,
                    status=QuoteStatus.PARSED,
                )
            )
            await session.commit()

        response = client.get(
            f"/api/admin/autopilot-outreach-runs/{run_id}/evidence-pack",
            headers=_admin_headers(),
        )
        assert response.status_code == 200, response.text
        payload = response.json()
        serialized = json.dumps(payload)
        assert payload["dispatch_execution_summary"]["live_dispatches"] == 1
        assert payload["dispatch_execution_summary"]["providers"] == ["sendgrid"]
        assert payload["delivery_event_summary"]["event_types"]["delivered"] == 1
        assert payload["delivery_event_summary"]["signature_verified_count"] == 1
        assert payload["inbound_round_trip_summary"]["inbound_message_count"] == 1
        assert payload["inbound_round_trip_summary"]["parsed_quote_count"] == 1
        assert payload["inbound_round_trip_summary"]["round_trip_complete"] is True
        assert payload["no_outbound_side_effect_summary"]["no_live_outreach_performed"] is False
        assert "Live dispatch evidence is present" in payload["markdown_summary"]
        assert "Sensitive dealer subject" not in serialized
        assert "Sensitive quote body" not in serialized
        assert "private-dealer@example.test" not in serialized
        assert "quotes@otdzen.com" not in serialized
        assert "redacted-test-event" not in serialized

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
