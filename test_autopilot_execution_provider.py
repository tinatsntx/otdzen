import asyncio
from datetime import timedelta

from sqlalchemy import select

import pytest

from packages.core.enums import FinanceMode, RequestStatus
from packages.core.time import utc_now
from packages.db.models import (
    AuditEvent,
    AutopilotActivationRequest,
    AutopilotExecutionProviderApprovalEvidence,
    AutopilotOutreachRun,
    AutopilotPreflightReport,
    AutopilotPreLiveReleaseCandidateSnapshot,
    Buyer,
    ContactDiscoveryAttempt,
    Conversation,
    EmailDeliveryEvent,
    MaskedNumberBinding,
    Message,
    SmsBridgeState,
    VehicleRequest,
    VoiceCallAttempt,
    WebchatTranscript,
    WebformAttempt,
)
from packages.schemas.core import (
    AutopilotExecutionProviderApprovalEvidenceListOut,
    AutopilotExecutionProviderApprovalEvidenceOut,
    AutopilotExecutionProviderApprovalPacketListOut,
    AutopilotExecutionProviderApprovalPacketOut,
    AutopilotExecutionProviderApprovalValidationListOut,
    AutopilotExecutionProviderApprovalValidationOut,
    AutopilotExecutionProviderResultOut,
    AutopilotPreLiveReleaseCandidateSnapshotDriftOut,
    AutopilotPreLiveReleaseCandidateSnapshotListOut,
    AutopilotPreLiveReleaseCandidateSnapshotOut,
    AutopilotPreLiveRunbookOut,
)
from services.api.security import reset_rate_limit_store
from services.orchestrator.execution_provider import (
    EXECUTION_PROVIDER_BLOCKED,
    EXECUTION_PROVIDER_CONTRACT_VERSION,
    EXECUTION_PROVIDER_NOOP,
    EXECUTION_PROVIDER_STATUS_BLOCKED,
    EXECUTION_PROVIDER_STATUS_MISSING_CONTEXT,
    EXECUTION_PROVIDER_STATUS_READY,
    ExecutionProviderCapabilities,
    ExecutionProviderRequest,
    NoopExecutionProvider,
    execute_execution_provider,
    list_execution_provider_capabilities,
    validate_execution_provider_registry,
)
from services.orchestrator import execution_provider as execution_provider_module
from services.orchestrator import voice_escalation as voice_escalation_module
from services.orchestrator.execution_provider_manifest import (
    EXECUTION_PROVIDER_APPROVAL_APPROVED,
    EXECUTION_PROVIDER_APPROVAL_BLOCKED,
    EXECUTION_PROVIDER_APPROVAL_PACKET_VERSION,
    EXECUTION_PROVIDER_APPROVAL_VALIDATION_VERSION,
    EXECUTION_PROVIDER_MANIFEST_VERSION,
    get_execution_provider_approval_packet,
    get_execution_provider_manifest_entry,
    list_execution_provider_approval_packets,
    list_execution_provider_approval_validations,
    list_execution_provider_manifest_entries,
    validate_execution_provider_approval_packet,
    validate_registered_execution_providers,
)
from test_autopilot_activation_queue import _admin_headers, _buyer_headers, _client, _run_with_db, _seed_ready_context
from test_autopilot_authorization import _prepare_paid_outreach_plan


@pytest.fixture(autouse=True)
def _isolate_rate_limit_store():
    reset_rate_limit_store()
    yield
    reset_rate_limit_store()


def _valid_request(provider_name: str = EXECUTION_PROVIDER_NOOP) -> ExecutionProviderRequest:
    return ExecutionProviderRequest(
        provider_name=provider_name,
        target_envelope_id=101,
        channel="email_draft_review",
        template_id="otdzen.autopilot.itemized_quote_request",
        template_version="v1",
        draft_fingerprint="abc123def4567890",
        policy_decision={"allowed": True, "reason": "allowed"},
        launch_eligibility_status="eligible",
        dealer_id=7,
        dealer_name="Example Toyota",
    )


async def _channel_record_counts(session) -> dict[str, int]:
    models = {
        "conversations": Conversation,
        "messages": Message,
        "webforms": WebformAttempt,
        "sms_bridge_states": SmsBridgeState,
        "masked_number_bindings": MaskedNumberBinding,
        "voice_calls": VoiceCallAttempt,
        "contact_discovery": ContactDiscoveryAttempt,
        "webchat_transcripts": WebchatTranscript,
        "email_delivery_events": EmailDeliveryEvent,
    }
    return {
        name: len((await session.execute(select(model))).scalars().all())
        for name, model in models.items()
    }


def _prepare_final_ready_context(client) -> tuple[int, int, int, int]:
    plan = _prepare_paid_outreach_plan(client, approve=True)
    revalidation = client.post(
        f"/api/admin/autopilot-outreach-runs/{plan.run_id}/revalidate",
        headers=_admin_headers(),
    )
    assert revalidation.status_code == 200, revalidation.text
    assert revalidation.json()["result"]["status"] == "passed"
    return (
        plan.activation_id,
        plan.run_id,
        plan.target_set_id,
        plan.envelope_set_id,
    )


def test_execution_provider_registry_lists_noop_and_manifest_approved_providers():
    capabilities = list_execution_provider_capabilities()

    names = [provider["name"] for provider in capabilities]
    assert names == ["noop", "private_email", "sendgrid", "webform"]
    noop = capabilities[0]
    assert noop["name"] == EXECUTION_PROVIDER_NOOP
    assert noop["contract_version"] == EXECUTION_PROVIDER_CONTRACT_VERSION
    assert noop["registered"] is True
    assert noop["enabled"] is True
    assert noop["adapter_kind"] == "noop_rehearsal"
    assert noop["supported_channels"] == ["email_draft_review"]
    assert noop["live_outbound_enabled"] is False
    assert noop["external_provider_enabled"] is False
    assert noop["creates_outbound_records"] is False
    assert "policy_decision" in noop["required_inputs"]
    assert "launch_eligibility_status" in noop["required_inputs"]
    assert "Conversation" in noop["forbidden_side_effects"]
    assert "Message" in noop["forbidden_side_effects"]
    assert "EmailDeliveryEvent" in noop["forbidden_side_effects"]
    assert "payment_authorization" in noop["forbidden_side_effects"]

    for provider in capabilities[1:]:
        assert provider["registered"] is True
        assert provider["adapter_kind"].startswith("live_")
        assert provider["live_outbound_enabled"] is True
        assert provider["external_provider_enabled"] is True
        assert provider["creates_outbound_records"] is True


def test_execution_provider_manifest_approves_wave_two_adapters_only():
    entries = {entry["name"]: entry for entry in list_execution_provider_manifest_entries()}

    assert entries[EXECUTION_PROVIDER_NOOP]["approval_status"] == EXECUTION_PROVIDER_APPROVAL_APPROVED
    assert entries[EXECUTION_PROVIDER_NOOP]["registration_approved"] is True
    assert entries[EXECUTION_PROVIDER_NOOP]["approved_channels"] == ["email_draft_review"]
    for provider_name, channel in [
        ("sendgrid", "email"),
        ("private_email", "email"),
        ("webform", "webform"),
    ]:
        assert entries[provider_name]["approval_status"] == EXECUTION_PROVIDER_APPROVAL_APPROVED
        assert entries[provider_name]["registration_approved"] is True
        assert entries[provider_name]["approved_channels"] == [channel]
        assert entries[provider_name]["live_outbound_enabled"] is True
        assert entries[provider_name]["external_provider_enabled"] is True
        assert entries[provider_name]["creates_outbound_records"] is True
    for provider_name in ["twilio_sms", "voice"]:
        assert entries[provider_name]["approval_status"] == EXECUTION_PROVIDER_APPROVAL_BLOCKED
        assert entries[provider_name]["registration_approved"] is False
        assert entries[provider_name]["approved_channels"] == []

    assert get_execution_provider_manifest_entry("noop").registration_approved is True
    assert get_execution_provider_manifest_entry("unknown_provider") is None


def test_execution_provider_approval_packets_cover_live_providers_and_remain_read_only():
    packets = {packet["provider_name"]: packet for packet in list_execution_provider_approval_packets()}

    assert set(packets) == {"private_email", "sendgrid", "twilio_sms", "voice", "webform"}
    for provider_name, packet in packets.items():
        parsed = AutopilotExecutionProviderApprovalPacketOut.model_validate(packet)
        assert parsed.packet_version == EXECUTION_PROVIDER_APPROVAL_PACKET_VERSION
        assert parsed.manifest_version == EXECUTION_PROVIDER_MANIFEST_VERSION
        assert parsed.provider_name == provider_name
        assert parsed.approval_status == EXECUTION_PROVIDER_APPROVAL_BLOCKED
        assert parsed.registration_approved is False
        assert parsed.read_only is True
        assert parsed.non_executing is True
        assert parsed.live_outbound_enabled is False
        assert parsed.external_provider_enabled is False
        assert parsed.creates_outbound_records is False
        assert parsed.required_evidence
        assert all(item.required is True for item in parsed.required_evidence)
        assert all(item.status == "required" for item in parsed.required_evidence)
        expected_manifest_status = (
            EXECUTION_PROVIDER_APPROVAL_APPROVED
            if provider_name in {"sendgrid", "private_email", "webform"}
            else EXECUTION_PROVIDER_APPROVAL_BLOCKED
        )
        assert parsed.manifest_entry["approval_status"] == expected_manifest_status

    assert get_execution_provider_approval_packet("sendgrid").provider_name == "sendgrid"
    assert get_execution_provider_approval_packet("unknown_provider") is None


def test_execution_provider_approval_validations_score_missing_review_evidence():
    validations = {
        validation["provider_name"]: AutopilotExecutionProviderApprovalValidationOut.model_validate(validation)
        for validation in list_execution_provider_approval_validations()
    }

    assert set(validations) == {"private_email", "sendgrid", "twilio_sms", "voice", "webform"}
    for provider_name, validation in validations.items():
        assert validation.validation_version == EXECUTION_PROVIDER_APPROVAL_VALIDATION_VERSION
        assert validation.manifest_version == EXECUTION_PROVIDER_MANIFEST_VERSION
        assert validation.packet_version == EXECUTION_PROVIDER_APPROVAL_PACKET_VERSION
        assert validation.provider_name == provider_name
        assert validation.approval_status == EXECUTION_PROVIDER_APPROVAL_BLOCKED
        assert validation.approved_for_registration is False
        assert validation.ready_for_approval_review is False
        assert validation.evidence_score == 0
        assert validation.evidence_score_max == len(validation.required_evidence)
        assert validation.evidence_score_percent == 0
        assert validation.missing_required_count == len(validation.required_evidence)
        assert validation.read_only is True
        assert validation.non_executing is True
        assert validation.live_outbound_enabled is False
        assert validation.external_provider_enabled is False
        assert validation.creates_outbound_records is False
        assert validation.external_provider_called is False
        assert validation.outbound_record_created is False

        keys = {item.key for item in validation.required_evidence}
        assert "counsel_compliance_review" in keys
        assert "channel_specific_controls" in keys
        assert "policy_middleware_regression_proof" in keys
        assert "no_outbound_side_effect_regression" in keys
        assert "evaluation_ci_gate" in keys
        assert all(item.required and item.blocking and not item.passed for item in validation.required_evidence)
        assert any("remains blocked_pending_review" in blocker for blocker in validation.blockers)
        assert any("Missing required evidence" in blocker for blocker in validation.blockers)

    assert validate_execution_provider_approval_packet("sendgrid").provider_name == "sendgrid"
    assert validate_execution_provider_approval_packet("noop") is None
    assert validate_execution_provider_approval_packet("unknown_provider") is None


def test_execution_provider_approval_evidence_scores_without_approving_provider():
    validation = validate_execution_provider_approval_packet(
        "sendgrid",
        [
            {
                "id": 1,
                "provider_name": "sendgrid",
                "checklist_key": "counsel_compliance_review",
                "status": "accepted",
                "note": "Counsel reviewed channel boundaries.",
                "source_ref": "LEGAL-42",
                "reviewer": "Admin <admin@otdzen.app>",
                "reviewer_operator_id": None,
                "created_at": "2026-05-29T20:25:00",
                "updated_at": "2026-05-29T20:25:00",
            }
        ],
    )

    assert validation is not None
    payload = AutopilotExecutionProviderApprovalValidationOut.model_validate(validation.to_payload())
    counsel = next(item for item in payload.required_evidence if item.key == "counsel_compliance_review")
    assert counsel.status == "satisfied"
    assert counsel.passed is True
    assert counsel.blocking is False
    assert counsel.source == "approval_evidence"
    assert counsel.evidence[0].source_ref == "LEGAL-42"
    assert payload.evidence_score == 1
    assert payload.missing_required_count == len(payload.required_evidence) - 1
    assert payload.approved_for_registration is False
    assert payload.ready_for_approval_review is False
    assert payload.live_outbound_enabled is False
    assert payload.external_provider_called is False
    assert payload.outbound_record_created is False


def test_registered_execution_provider_manifest_validation_matches_manifest():
    validation = validate_execution_provider_registry()

    assert validation["passed"] is True
    assert validation["manifest_version"] == EXECUTION_PROVIDER_MANIFEST_VERSION
    assert sorted(validation["registered_provider_names"]) == [
        "noop",
        "private_email",
        "sendgrid",
        "webform",
    ]
    assert sorted(validation["approved_registered_provider_names"]) == [
        "noop",
        "private_email",
        "sendgrid",
        "webform",
    ]
    assert validation["blocked_registered_provider_names"] == []
    assert validation["failures"] == []


def test_noop_provider_returns_strict_simulated_result_without_side_effects():
    payload = execute_execution_provider(_valid_request()).to_payload()
    parsed = AutopilotExecutionProviderResultOut.model_validate(payload)

    assert parsed.provider_name == EXECUTION_PROVIDER_NOOP
    assert parsed.provider_contract_version == EXECUTION_PROVIDER_CONTRACT_VERSION
    assert parsed.adapter == EXECUTION_PROVIDER_NOOP
    assert parsed.status == EXECUTION_PROVIDER_STATUS_READY
    assert parsed.allowed is True
    assert parsed.provider_registered is True
    assert parsed.provider_enabled is True
    assert parsed.live_outbound_enabled is False
    assert parsed.external_provider_enabled is False
    assert parsed.creates_outbound_records is False
    assert parsed.external_provider_called is False
    assert parsed.outbound_record_created is False
    assert parsed.forbidden_side_effects_confirmed is True
    assert parsed.required_inputs_missing == []
    assert parsed.would_prepare_channel == "email_draft_review"
    assert parsed.would_reference_template_id == "otdzen.autopilot.itemized_quote_request"
    assert parsed.would_reference_fingerprint == "abc123def4567890"
    assert parsed.audit_payload["policy_allowed"] is True
    assert parsed.audit_payload["external_provider_called"] is False
    assert parsed.audit_payload["outbound_record_created"] is False


def test_noop_provider_missing_context_stays_simulated_and_not_allowed():
    request = ExecutionProviderRequest(
        provider_name=EXECUTION_PROVIDER_NOOP,
        target_envelope_id=101,
        channel="email_draft_review",
        template_id="otdzen.autopilot.itemized_quote_request",
        policy_decision={"allowed": True},
        launch_eligibility_status="eligible",
    )

    payload = execute_execution_provider(request).to_payload()

    assert payload["adapter"] == EXECUTION_PROVIDER_NOOP
    assert payload["status"] == EXECUTION_PROVIDER_STATUS_MISSING_CONTEXT
    assert payload["allowed"] is False
    assert payload["external_provider_called"] is False
    assert payload["outbound_record_created"] is False
    assert payload["required_inputs_missing"] == ["template_version", "draft_fingerprint"]


@pytest.mark.parametrize("provider_name", ["sendgrid", "private_email", "webform"])
def test_live_provider_rehearsal_is_blocked_and_redirected(provider_name):
    payload = execute_execution_provider(_valid_request(provider_name=provider_name)).to_payload()

    # Manifest-approved providers resolve in the registry but never send
    # through the rehearsal path — live dispatch runs through the DB-backed
    # executor/transport.
    assert payload["adapter"].startswith("live_")
    assert payload["status"] == EXECUTION_PROVIDER_STATUS_BLOCKED
    assert payload["allowed"] is False
    assert payload["provider_registered"] is True
    assert payload["live_outbound_enabled"] is True
    assert payload["external_provider_called"] is False
    assert payload["outbound_record_created"] is False
    assert payload["forbidden_side_effects_confirmed"] is True
    assert payload["audit_payload"]["live_transport_path_required"] is True


@pytest.mark.parametrize("provider_name", ["twilio_sms", "voice", ""])
def test_unregistered_or_disallowed_execution_provider_is_blocked(provider_name):
    payload = execute_execution_provider(_valid_request(provider_name=provider_name)).to_payload()

    assert payload["adapter"] == EXECUTION_PROVIDER_BLOCKED
    assert payload["status"] == EXECUTION_PROVIDER_STATUS_BLOCKED
    assert payload["allowed"] is False
    assert payload["provider_registered"] is False
    assert payload["provider_enabled"] is False
    assert payload["live_outbound_enabled"] is False
    assert payload["external_provider_enabled"] is False
    assert payload["creates_outbound_records"] is False
    assert payload["external_provider_called"] is False
    assert payload["outbound_record_created"] is False
    assert payload["forbidden_side_effects_confirmed"] is True
    assert payload["audit_payload"]["blocked_unknown_or_live_provider"] is True


def test_voice_contact_escalation_worker_respects_blocked_provider_manifest(monkeypatch):
    async def should_not_load_candidates(*_args, **_kwargs):
        raise AssertionError("Blocked voice provider should stop before loading candidates")

    monkeypatch.setenv("OTDZEN_ENABLE_VOICE_CONTACT_ESCALATION", "true")
    monkeypatch.setattr(voice_escalation_module, "twilio_voice_enabled", lambda: True)
    monkeypatch.setattr(voice_escalation_module, "twilio_voice_outbound_configured", lambda: True)
    monkeypatch.setattr(voice_escalation_module, "voice_business_hours_open", lambda: True)
    monkeypatch.setattr(
        voice_escalation_module,
        "load_voice_contact_escalation_candidates",
        should_not_load_candidates,
    )

    result = asyncio.run(voice_escalation_module.run_voice_contact_escalation_iteration(object()))

    assert result == {
        "queued_candidates": 0,
        "calls_started": 0,
        "failures": 0,
        "skipped_reason": "voice_provider_not_approved",
    }


def test_manifest_blocks_registered_provider_with_capability_drift(monkeypatch):
    class AccidentalSendgridProvider:
        capabilities = ExecutionProviderCapabilities(
            name="sendgrid",
            adapter_kind="live_email_provider",
            registered=True,
            enabled=True,
            supported_channels=("email",),
            live_outbound_enabled=False,
            external_provider_enabled=False,
            creates_outbound_records=False,
        )

        def execute(self, _request):  # pragma: no cover - the guardrail must keep this unreachable.
            raise AssertionError("Drifted live provider should never execute")

    monkeypatch.setitem(
        execution_provider_module.REGISTERED_EXECUTION_PROVIDERS,
        "sendgrid",
        AccidentalSendgridProvider(),
    )

    validation = validate_registered_execution_providers(execution_provider_module.REGISTERED_EXECUTION_PROVIDERS)
    assert validation.passed is False
    assert "sendgrid" in validation.blocked_registered_provider_names
    assert any("flag does not match" in failure for failure in validation.failures)

    capabilities = list_execution_provider_capabilities()
    assert "sendgrid" not in {provider["name"] for provider in capabilities}

    payload = execute_execution_provider(_valid_request(provider_name="sendgrid")).to_payload()
    assert payload["adapter"] == EXECUTION_PROVIDER_BLOCKED
    assert payload["status"] == EXECUTION_PROVIDER_STATUS_BLOCKED
    assert payload["external_provider_called"] is False
    assert payload["outbound_record_created"] is False


def test_manifest_blocks_noop_if_capabilities_drift():
    class DriftedNoopProvider(NoopExecutionProvider):
        capabilities = ExecutionProviderCapabilities(
            name=EXECUTION_PROVIDER_NOOP,
            adapter_kind="noop_rehearsal",
            registered=True,
            enabled=True,
            supported_channels=("email_draft_review", "email"),
            live_outbound_enabled=False,
            external_provider_enabled=False,
            creates_outbound_records=False,
        )

    registry = {EXECUTION_PROVIDER_NOOP: DriftedNoopProvider()}
    validation = validate_registered_execution_providers(registry)

    assert validation.passed is False
    assert validation.blocked_registered_provider_names == (EXECUTION_PROVIDER_NOOP,)
    assert any("unapproved channels" in failure for failure in validation.failures)


def test_execution_provider_registry_endpoint_is_operator_only(monkeypatch):
    monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
    client = _client()

    unauthenticated = client.get("/api/admin/autopilot-execution-providers")
    buyer = client.get("/api/admin/autopilot-execution-providers", headers={"x-otdzen-internal-key": "topsecret"})
    operator = client.get("/api/admin/autopilot-execution-providers", headers=_admin_headers())

    assert unauthenticated.status_code == 403
    assert buyer.status_code == 403
    assert operator.status_code == 200, operator.text
    payload = operator.json()
    assert payload["contract_version"] == EXECUTION_PROVIDER_CONTRACT_VERSION
    assert payload["registered_provider_names"] == [
        "noop",
        "private_email",
        "sendgrid",
        "webform",
    ]
    assert payload["validation_only"] is True
    # Manifest-approved live providers expose their capability flags; actual
    # sends still run through the dispatch executor's canary/kill-switch gates.
    assert payload["live_outbound_enabled"] is True
    assert payload["external_provider_enabled"] is True
    assert payload["creates_outbound_records"] is True
    assert payload["providers"][0]["name"] == EXECUTION_PROVIDER_NOOP


def test_execution_provider_approval_packet_endpoints_are_operator_only(monkeypatch):
    monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
    client = _client()

    unauthenticated = client.get("/api/admin/autopilot-execution-providers/approval-packets")
    buyer = client.get(
        "/api/admin/autopilot-execution-providers/approval-packets",
        headers={"x-otdzen-internal-key": "topsecret"},
    )
    operator = client.get("/api/admin/autopilot-execution-providers/approval-packets", headers=_admin_headers())

    assert unauthenticated.status_code == 403
    assert buyer.status_code == 403
    assert operator.status_code == 200, operator.text
    payload = AutopilotExecutionProviderApprovalPacketListOut.model_validate(operator.json())
    assert payload.packet_version == EXECUTION_PROVIDER_APPROVAL_PACKET_VERSION
    assert payload.manifest_version == EXECUTION_PROVIDER_MANIFEST_VERSION
    assert payload.read_only is True
    assert payload.non_executing is True
    assert payload.live_outbound_enabled is False
    assert payload.external_provider_enabled is False
    assert payload.creates_outbound_records is False
    assert payload.approved_provider_names == []
    assert set(payload.blocked_provider_names) == {"private_email", "sendgrid", "twilio_sms", "voice", "webform"}
    assert [packet.provider_name for packet in payload.packets] == sorted(payload.blocked_provider_names)


def test_execution_provider_approval_packet_detail_endpoint_is_read_only_and_404s_unknown(monkeypatch):
    monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
    client = _client()

    response = client.get("/api/admin/autopilot-execution-providers/approval-packets/sendgrid", headers=_admin_headers())
    missing = client.get(
        "/api/admin/autopilot-execution-providers/approval-packets/unknown_provider",
        headers=_admin_headers(),
    )

    assert response.status_code == 200, response.text
    payload = AutopilotExecutionProviderApprovalPacketOut.model_validate(response.json())
    assert payload.provider_name == "sendgrid"
    assert payload.channel_family == "email"
    assert payload.approval_status == EXECUTION_PROVIDER_APPROVAL_BLOCKED
    assert payload.registration_approved is False
    assert payload.read_only is True
    assert payload.non_executing is True
    assert payload.live_outbound_enabled is False
    assert payload.external_provider_enabled is False
    assert payload.creates_outbound_records is False
    assert "SendGrid" in payload.provider_label
    assert missing.status_code == 404


def test_execution_provider_approval_validation_endpoints_are_operator_only(monkeypatch):
    async def scenario(_session_factory):
        client = _client()

        unauthenticated = client.get("/api/admin/autopilot-execution-providers/approval-checklist-validations")
        buyer = client.get(
            "/api/admin/autopilot-execution-providers/approval-checklist-validations",
            headers={"x-otdzen-internal-key": "topsecret"},
        )
        operator = client.get(
            "/api/admin/autopilot-execution-providers/approval-checklist-validations",
            headers=_admin_headers(),
        )

        assert unauthenticated.status_code == 403
        assert buyer.status_code == 403
        assert operator.status_code == 200, operator.text
        payload = AutopilotExecutionProviderApprovalValidationListOut.model_validate(operator.json())
        assert payload.validation_version == EXECUTION_PROVIDER_APPROVAL_VALIDATION_VERSION
        assert payload.read_only is True
        assert payload.non_executing is True
        assert payload.live_outbound_enabled is False
        assert payload.external_provider_enabled is False
        assert payload.creates_outbound_records is False
        assert payload.external_provider_called is False
        assert payload.outbound_record_created is False
        assert [validation.provider_name for validation in payload.validations] == [
            "private_email",
            "sendgrid",
            "twilio_sms",
            "voice",
            "webform",
        ]

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_execution_provider_approval_validation_detail_endpoint_scores_blockers(monkeypatch):
    async def scenario(_session_factory):
        client = _client()

        response = client.get(
            "/api/admin/autopilot-execution-providers/approval-packets/sendgrid/validation",
            headers=_admin_headers(),
        )
        missing = client.get(
            "/api/admin/autopilot-execution-providers/approval-packets/noop/validation",
            headers=_admin_headers(),
        )

        assert response.status_code == 200, response.text
        payload = AutopilotExecutionProviderApprovalValidationOut.model_validate(response.json())
        assert payload.provider_name == "sendgrid"
        assert payload.approved_for_registration is False
        assert payload.ready_for_approval_review is False
        assert payload.evidence_score == 0
        assert payload.missing_required_count == len(payload.required_evidence)
        assert payload.external_provider_called is False
        assert payload.outbound_record_created is False
        assert any(item.key == "counsel_compliance_review" for item in payload.required_evidence)
        assert any(item.key == "evaluation_ci_gate" for item in payload.required_evidence)
        assert any("Missing required evidence" in blocker for blocker in payload.blockers)
        assert missing.status_code == 404

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_execution_provider_approval_evidence_endpoints_are_operator_only(monkeypatch):
    monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
    client = _client()

    unauthenticated_get = client.get("/api/admin/autopilot-execution-providers/approval-evidence?provider_name=sendgrid")
    unauthenticated_post = client.post(
        "/api/admin/autopilot-execution-providers/approval-evidence",
        json={
            "provider_name": "sendgrid",
            "checklist_key": "counsel_compliance_review",
            "status": "accepted",
        },
    )
    buyer_post = client.post(
        "/api/admin/autopilot-execution-providers/approval-evidence",
        headers={"x-otdzen-internal-key": "topsecret"},
        json={
            "provider_name": "sendgrid",
            "checklist_key": "counsel_compliance_review",
            "status": "accepted",
        },
    )

    assert unauthenticated_get.status_code == 403
    assert unauthenticated_post.status_code == 403
    assert buyer_post.status_code == 403


def test_execution_provider_approval_evidence_records_score_and_keep_provider_blocked(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        create_response = client.post(
            "/api/admin/autopilot-execution-providers/approval-evidence",
            headers=_admin_headers(),
            json={
                "provider_name": "sendgrid",
                "checklist_key": "counsel_compliance_review",
                "status": "accepted",
                "note": "Counsel approved review boundaries; no provider was enabled.",
                "source_ref": "LEGAL-42",
            },
        )
        assert create_response.status_code == 200, create_response.text
        evidence = AutopilotExecutionProviderApprovalEvidenceOut.model_validate(create_response.json())
        assert evidence.provider_name == "sendgrid"
        assert evidence.checklist_key == "counsel_compliance_review"
        assert evidence.status == "accepted"
        assert evidence.source_ref == "LEGAL-42"
        assert evidence.external_provider_called is False
        assert evidence.outbound_record_created is False

        list_response = client.get(
            "/api/admin/autopilot-execution-providers/approval-evidence?provider_name=sendgrid",
            headers=_admin_headers(),
        )
        assert list_response.status_code == 200, list_response.text
        evidence_list = AutopilotExecutionProviderApprovalEvidenceListOut.model_validate(list_response.json())
        assert evidence_list.provider_name == "sendgrid"
        assert len(evidence_list.evidence) == 1
        assert evidence_list.live_outbound_enabled is False
        assert evidence_list.external_provider_called is False
        assert evidence_list.outbound_record_created is False

        validation_response = client.get(
            "/api/admin/autopilot-execution-providers/approval-packets/sendgrid/validation",
            headers=_admin_headers(),
        )
        assert validation_response.status_code == 200, validation_response.text
        validation = AutopilotExecutionProviderApprovalValidationOut.model_validate(validation_response.json())
        counsel = next(item for item in validation.required_evidence if item.key == "counsel_compliance_review")
        assert counsel.passed is True
        assert counsel.status == "satisfied"
        assert validation.evidence_score == 1
        assert validation.approved_for_registration is False
        assert validation.ready_for_approval_review is False
        assert validation.external_provider_called is False
        assert validation.outbound_record_created is False
        assert any("remains blocked_pending_review" in blocker for blocker in validation.blockers)

        blocked_execute = client.post(
            "/api/admin/autopilot-execution-providers/validate",
            headers=_admin_headers(),
            json={"provider_name": "sendgrid"},
        )
        assert blocked_execute.status_code == 200, blocked_execute.text
        assert blocked_execute.json()["status"] == EXECUTION_PROVIDER_STATUS_BLOCKED
        assert blocked_execute.json()["external_provider_called"] is False
        assert blocked_execute.json()["outbound_record_created"] is False

        noop_evidence = client.post(
            "/api/admin/autopilot-execution-providers/approval-evidence",
            headers=_admin_headers(),
            json={
                "provider_name": "noop",
                "checklist_key": "counsel_compliance_review",
                "status": "accepted",
            },
        )
        invalid_key = client.post(
            "/api/admin/autopilot-execution-providers/approval-evidence",
            headers=_admin_headers(),
            json={
                "provider_name": "sendgrid",
                "checklist_key": "not_a_required_check",
                "status": "accepted",
            },
        )
        invalid_status = client.post(
            "/api/admin/autopilot-execution-providers/approval-evidence",
            headers=_admin_headers(),
            json={
                "provider_name": "sendgrid",
                "checklist_key": "counsel_compliance_review",
                "status": "enabled",
            },
        )
        assert noop_evidence.status_code == 404
        assert invalid_key.status_code == 400
        assert invalid_status.status_code == 400

        async with session_factory() as session:
            rows = (await session.execute(select(AutopilotExecutionProviderApprovalEvidence))).scalars().all()
            after_counts = await _channel_record_counts(session)
        assert len(rows) == 1
        assert before_counts == after_counts

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_execution_provider_approval_packet_endpoints_do_not_create_outbound_records(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        list_response = client.get("/api/admin/autopilot-execution-providers/approval-packets", headers=_admin_headers())
        detail_response = client.get(
            "/api/admin/autopilot-execution-providers/approval-packets/webform",
            headers=_admin_headers(),
        )
        validation_response = client.get(
            "/api/admin/autopilot-execution-providers/approval-packets/webform/validation",
            headers=_admin_headers(),
        )

        assert list_response.status_code == 200, list_response.text
        assert detail_response.status_code == 200, detail_response.text
        assert validation_response.status_code == 200, validation_response.text
        assert list_response.json()["live_outbound_enabled"] is False
        assert detail_response.json()["external_provider_enabled"] is False
        assert detail_response.json()["creates_outbound_records"] is False
        assert validation_response.json()["external_provider_called"] is False
        assert validation_response.json()["outbound_record_created"] is False

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
        assert before_counts == after_counts

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_execution_provider_validate_endpoint_blocks_live_names_and_keeps_noop_simulated(monkeypatch):
    monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
    client = _client()

    noop = client.post(
        "/api/admin/autopilot-execution-providers/validate",
        headers=_admin_headers(),
        json={
            "provider_name": "noop",
            "target_envelope_id": 101,
            "channel": "email_draft_review",
            "template_id": "otdzen.autopilot.itemized_quote_request",
            "template_version": "v1",
            "draft_fingerprint": "abc123def4567890",
            "policy_decision": {"allowed": True},
            "launch_eligibility_status": "eligible",
        },
    )

    assert noop.status_code == 200, noop.text
    noop_payload = noop.json()
    assert noop_payload["provider_name"] == EXECUTION_PROVIDER_NOOP
    assert noop_payload["status"] == EXECUTION_PROVIDER_STATUS_READY
    assert noop_payload["allowed"] is True
    assert noop_payload["external_provider_called"] is False
    assert noop_payload["outbound_record_created"] is False

    for provider_name in ["sendgrid", "webform"]:
        redirected = client.post(
            "/api/admin/autopilot-execution-providers/validate",
            headers=_admin_headers(),
            json={"provider_name": provider_name},
        )
        assert redirected.status_code == 200, redirected.text
        payload = redirected.json()
        assert payload["provider_name"] == provider_name
        assert payload["adapter"].startswith("live_")
        assert payload["status"] == EXECUTION_PROVIDER_STATUS_BLOCKED
        assert payload["allowed"] is False
        assert payload["provider_registered"] is True
        assert payload["external_provider_called"] is False
        assert payload["outbound_record_created"] is False
        assert payload["audit_payload"]["live_transport_path_required"] is True

    for provider_name in ["twilio_sms", "voice", "unknown_provider"]:
        blocked = client.post(
            "/api/admin/autopilot-execution-providers/validate",
            headers=_admin_headers(),
            json={"provider_name": provider_name},
        )
        assert blocked.status_code == 200, blocked.text
        payload = blocked.json()
        assert payload["provider_name"] == provider_name
        assert payload["adapter"] == EXECUTION_PROVIDER_BLOCKED
        assert payload["status"] == EXECUTION_PROVIDER_STATUS_BLOCKED
        assert payload["allowed"] is False
        assert payload["provider_registered"] is False
        assert payload["external_provider_called"] is False
        assert payload["outbound_record_created"] is False


def test_execution_provider_validate_endpoint_requires_operator(monkeypatch):
    monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
    client = _client()

    unauthenticated = client.post("/api/admin/autopilot-execution-providers/validate", json={"provider_name": "noop"})
    buyer = client.post(
        "/api/admin/autopilot-execution-providers/validate",
        headers={"x-otdzen-internal-key": "topsecret"},
        json={"provider_name": "noop"},
    )

    assert unauthenticated.status_code == 403
    assert buyer.status_code == 403


def test_pre_live_runbook_endpoint_is_operator_only_and_read_only(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        unauthenticated = client.get("/api/admin/autopilot-pre-live-runbook")
        buyer = client.get("/api/admin/autopilot-pre-live-runbook", headers=_buyer_headers(1))
        operator = client.get("/api/admin/autopilot-pre-live-runbook", headers=_admin_headers())

        assert unauthenticated.status_code == 403
        assert buyer.status_code == 403
        assert operator.status_code == 200, operator.text
        payload = AutopilotPreLiveRunbookOut.model_validate(operator.json())
        assert payload.read_only is True
        assert payload.non_executing is True
        assert payload.ready_for_go_review is False
        assert payload.live_outbound_enabled is False
        assert payload.external_provider_called is False
        assert payload.outbound_record_created is False
        assert payload.blockers

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
        assert before_counts == after_counts

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_pre_live_runbook_blocks_safely_after_combined_plan_noop_rehearsal(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        activation_id, run_id, _target_set_id, _envelope_set_id = _prepare_final_ready_context(client)
        noop_response = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/noop-execution/run",
            headers=_admin_headers(),
        )
        assert noop_response.status_code == 200, noop_response.text

        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        response = client.get(
            f"/api/admin/autopilot-pre-live-runbook?outreach_run_id={run_id}",
            headers=_admin_headers(),
        )

        assert response.status_code == 200, response.text
        payload = AutopilotPreLiveRunbookOut.model_validate(response.json())
        section_keys = {section.key for section in payload.sections}
        assert payload.status == "blocked"
        assert payload.ready_for_go_review is False
        assert payload.activation_request_id == activation_id
        assert payload.staged_run_id == run_id
        assert payload.read_only is True
        assert payload.non_executing is True
        assert payload.live_outbound_enabled is False
        assert payload.external_provider_enabled is False
        assert payload.creates_outbound_records is False
        assert payload.external_provider_called is False
        assert payload.outbound_record_created is False
        assert payload.outreach_triggered is False
        assert payload.forbidden_side_effects_confirmed is True
        assert payload.blockers
        assert {
            "execution_provider_registry",
            "live_provider_approvals",
            "provider_approval_evidence",
            "evaluation_gates",
            "launch_eligibility",
            "final_readiness",
            "buyer_approval_gates",
            "no_outbound_proof",
        }.issubset(section_keys)

        provider_section = next(section for section in payload.sections if section.key == "execution_provider_registry")
        provider_details = provider_section.items[0].details
        assert provider_details["registered_provider_names"] == [
            "noop",
            "private_email",
            "sendgrid",
            "webform",
        ]
        assert provider_details["live_outbound_enabled"] is True

        live_provider_section = next(section for section in payload.sections if section.key == "live_provider_approvals")
        live_details = live_provider_section.items[0].details
        assert live_details["approved_provider_names"] == []
        assert set(live_details["blocked_provider_names"]) == {"private_email", "sendgrid", "twilio_sms", "voice", "webform"}

        evidence_section = next(section for section in payload.sections if section.key == "provider_approval_evidence")
        assert evidence_section.blocking is False
        assert evidence_section.status == "warning"
        final_readiness_section = next(
            section for section in payload.sections if section.key == "final_readiness"
        )
        no_outbound_section = next(
            section for section in payload.sections if section.key == "no_outbound_proof"
        )
        assert final_readiness_section.status == "blocked"
        assert no_outbound_section.status == "blocked"
        assert payload.warnings

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
        assert before_counts == after_counts

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_pre_live_runbook_blocks_missing_noop_rehearsal(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        _activation_id, run_id, _target_set_id, _envelope_set_id = _prepare_final_ready_context(client)
        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        response = client.get(
            f"/api/admin/autopilot-pre-live-runbook?outreach_run_id={run_id}",
            headers=_admin_headers(),
        )

        assert response.status_code == 200, response.text
        payload = AutopilotPreLiveRunbookOut.model_validate(response.json())
        assert payload.ready_for_go_review is False
        assert payload.status == "blocked"
        assert any("no-op execution rehearsal" in blocker.lower() for blocker in payload.blockers)
        no_outbound = next(section for section in payload.sections if section.key == "no_outbound_proof")
        noop_item = next(item for item in no_outbound.items if item.key == "noop_execution_report_completed")
        assert noop_item.status == "missing"
        assert noop_item.blocking is True

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
        assert before_counts == after_counts

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_pre_live_surfaces_hide_internal_context_and_snapshots(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        _activation_id, live_run_id, _target_set_id, _envelope_set_id = _prepare_final_ready_context(client)

        async with session_factory() as session:
            requested_at = utc_now() + timedelta(minutes=1)
            session.add_all(
                [
                    Buyer(
                        id=3,
                        email="qa-pre-live@internal.example",
                        legal_name="QA Internal Buyer",
                        home_state="TX",
                        active=True,
                    ),
                    VehicleRequest(
                        id=3,
                        buyer_id=3,
                        purchase_state="TX",
                        search_city="Dallas",
                        make="Toyota",
                        model="Sienna",
                        trim="Limited",
                        year_range="2026",
                        drivetrain="AWD",
                        msrp_cap=56000,
                        target_otd=54000,
                        walk_away_otd=55500,
                        finance_mode=FinanceMode.CASH,
                        radius_miles=100,
                        status=RequestStatus.AWAITING_QUOTES,
                    ),
                    AutopilotActivationRequest(
                        id=99,
                        buyer_id=3,
                        vehicle_request_id=3,
                        requested_by_buyer_id=3,
                        status="ready_for_operator_review",
                        requested_at=requested_at,
                        readiness_snapshot_json={
                            "ready": True,
                            "blocking_reasons": [],
                            "warnings": [],
                            "outreach_triggered": False,
                        },
                    ),
                    AutopilotPreflightReport(
                        id=99,
                        buyer_id=3,
                        vehicle_request_id=3,
                        activation_request_id=99,
                        status="passed",
                        recommended_first_channel="email_draft_review",
                        readiness_snapshot_json={"ready": True},
                        kickoff_draft_snapshot_json={"draft_status": "prepared"},
                        authorization_snapshot_json={"authorization_status": "approved_no_outreach_started"},
                        channel_health_snapshot_json={"channel_count": 1},
                        policy_decision_json={"allowed": True},
                        forbidden_side_effects_confirmed=True,
                        side_effect_counts_json={"all_zero": True, "delta": {}},
                        created_at=requested_at,
                    ),
                    AutopilotOutreachRun(
                        id=99,
                        buyer_id=3,
                        vehicle_request_id=3,
                        activation_request_id=99,
                        preflight_report_id=99,
                        status="staged",
                        idempotency_key="autopilot-outreach-run:99:99:staged",
                        recommended_first_channel="email_draft_review",
                        kickoff_draft_snapshot_json={"draft_status": "prepared"},
                        preflight_snapshot_json={"status": "passed"},
                        authorization_snapshot_json={"authorization_status": "approved_no_outreach_started"},
                        dealer_channel_plan_json={"execution_enabled": False},
                        policy_decision_json={"allowed": True},
                        forbidden_side_effects_confirmed=True,
                        side_effect_counts_json={"all_zero": True, "delta": {}},
                        staged_at=requested_at,
                        created_at=requested_at,
                    ),
                    AutopilotPreLiveReleaseCandidateSnapshot(
                        id=99,
                        snapshot_key="pre-live-rc-hidden-internal",
                        status="blocked",
                        ready_for_go_review=False,
                        activation_request_id=99,
                        outreach_run_id=99,
                        vehicle_request_id=3,
                        runbook_generated_at=requested_at,
                        snapshot_payload_json={
                            "status": "blocked",
                            "ready_for_go_review": False,
                            "activation_request_id": 99,
                            "staged_run_id": 99,
                            "vehicle_request_id": 3,
                        },
                        provider_registry_json={},
                        approval_evidence_summary_json={},
                        ci_eval_gate_summary_json={},
                        final_readiness_snapshot_json={},
                        noop_rehearsal_snapshot_json={},
                        no_outbound_proof_json={},
                        launch_eligibility_snapshot_json={},
                        blockers_json=["hidden internal snapshot"],
                        warnings_json=[],
                        fingerprint="0" * 64,
                        read_only=True,
                        immutable=True,
                        live_outbound_enabled=False,
                        external_provider_called=False,
                        outbound_record_created=False,
                        outreach_triggered=False,
                        forbidden_side_effects_confirmed=True,
                        created_at=requested_at,
                    ),
                ]
            )
            await session.commit()
            before_snapshot_count = len(
                (await session.execute(select(AutopilotPreLiveReleaseCandidateSnapshot))).scalars().all()
            )

        default_runbook = client.get("/api/admin/autopilot-pre-live-runbook", headers=_admin_headers())
        explicit_hidden_runbook = client.get(
            "/api/admin/autopilot-pre-live-runbook?outreach_run_id=99",
            headers=_admin_headers(),
        )
        listed = client.get("/api/admin/autopilot-pre-live-release-candidate-snapshots", headers=_admin_headers())
        hidden_detail = client.get(
            "/api/admin/autopilot-pre-live-release-candidate-snapshots/99",
            headers=_admin_headers(),
        )
        hidden_drift = client.get(
            "/api/admin/autopilot-pre-live-release-candidate-snapshots/drift-check?snapshot_id=99",
            headers=_admin_headers(),
        )
        hidden_create = client.post(
            "/api/admin/autopilot-pre-live-release-candidate-snapshots?outreach_run_id=99",
            headers=_admin_headers(),
            json={},
        )

        assert default_runbook.status_code == 200, default_runbook.text
        default_payload = AutopilotPreLiveRunbookOut.model_validate(default_runbook.json())
        assert default_payload.staged_run_id == live_run_id
        assert explicit_hidden_runbook.status_code == 404
        assert listed.status_code == 200, listed.text
        listed_payload = AutopilotPreLiveReleaseCandidateSnapshotListOut.model_validate(listed.json())
        assert 99 not in [snapshot.id for snapshot in listed_payload.snapshots]
        assert hidden_detail.status_code == 404
        assert hidden_drift.status_code == 404
        assert hidden_create.status_code == 404

        async with session_factory() as session:
            after_snapshot_count = len(
                (await session.execute(select(AutopilotPreLiveReleaseCandidateSnapshot))).scalars().all()
            )
        assert after_snapshot_count == before_snapshot_count

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_pre_live_release_candidate_snapshot_is_operator_only_and_immutable(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        _activation_id, run_id, _target_set_id, _envelope_set_id = _prepare_final_ready_context(client)
        noop_response = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/noop-execution/run",
            headers=_admin_headers(),
        )
        assert noop_response.status_code == 200, noop_response.text

        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        unauthenticated = client.post(
            f"/api/admin/autopilot-pre-live-release-candidate-snapshots?outreach_run_id={run_id}",
            json={},
        )
        buyer = client.post(
            f"/api/admin/autopilot-pre-live-release-candidate-snapshots?outreach_run_id={run_id}",
            headers=_buyer_headers(1),
            json={},
        )
        created = client.post(
            f"/api/admin/autopilot-pre-live-release-candidate-snapshots?outreach_run_id={run_id}",
            headers=_admin_headers(),
            json={},
        )

        assert unauthenticated.status_code == 403
        assert buyer.status_code == 403
        assert created.status_code == 200, created.text
        payload = AutopilotPreLiveReleaseCandidateSnapshotOut.model_validate(created.json())
        assert payload.snapshot_version == "autopilot-pre-live-rc-snapshot-v1"
        assert payload.status == "blocked"
        assert payload.ready_for_go_review is False
        assert payload.immutable is True
        assert payload.read_only is True
        assert len(payload.fingerprint) == 64
        assert payload.outreach_run_id == run_id
        assert payload.staged_run_id == run_id
        assert payload.external_provider_called is False
        assert payload.outbound_record_created is False
        assert payload.live_outbound_enabled is False
        assert payload.outreach_triggered is False
        assert payload.forbidden_side_effects_confirmed is True
        assert payload.provider_registry_json["registered_provider_names"] == [
            "noop",
            "private_email",
            "sendgrid",
            "webform",
        ]
        assert payload.ci_eval_gate_summary_json["gate_count"] >= 1
        assert payload.noop_rehearsal_snapshot_json["item"]["status"] == "blocked"
        assert payload.no_outbound_proof_json["section"]["status"] == "blocked"

        mutate = client.patch(
            f"/api/admin/autopilot-pre-live-release-candidate-snapshots/{payload.id}",
            headers=_admin_headers(),
            json={"status": "mutated"},
        )
        assert mutate.status_code in {404, 405}

        detail = client.get(
            f"/api/admin/autopilot-pre-live-release-candidate-snapshots/{payload.id}",
            headers=_admin_headers(),
        )
        assert detail.status_code == 200, detail.text
        detail_payload = AutopilotPreLiveReleaseCandidateSnapshotOut.model_validate(detail.json())
        assert detail_payload.fingerprint == payload.fingerprint
        assert detail_payload.status == payload.status

        listed = client.get(
            f"/api/admin/autopilot-pre-live-release-candidate-snapshots?outreach_run_id={run_id}",
            headers=_admin_headers(),
        )
        assert listed.status_code == 200, listed.text
        list_payload = AutopilotPreLiveReleaseCandidateSnapshotListOut.model_validate(listed.json())
        assert [snapshot.id for snapshot in list_payload.snapshots] == [payload.id]
        assert list_payload.non_executing is True
        assert list_payload.outbound_record_created is False

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            records = (await session.execute(select(AutopilotPreLiveReleaseCandidateSnapshot))).scalars().all()
            audit_events = (
                await session.execute(
                    select(AuditEvent).where(
                        AuditEvent.event_type == "autopilot.pre_live_release_candidate_snapshot_created"
                    )
                )
            ).scalars().all()
        assert before_counts == after_counts
        assert len(records) == 1
        assert records[0].fingerprint == payload.fingerprint
        assert len(audit_events) == 1
        assert audit_events[0].payload_json["outbound_record_created"] is False

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_pre_live_release_candidate_snapshot_captures_blocked_runbook_without_outbound(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        _activation_id, run_id, _target_set_id, _envelope_set_id = _prepare_final_ready_context(client)
        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        created = client.post(
            f"/api/admin/autopilot-pre-live-release-candidate-snapshots?outreach_run_id={run_id}",
            headers=_admin_headers(),
            json={},
        )

        assert created.status_code == 200, created.text
        payload = AutopilotPreLiveReleaseCandidateSnapshotOut.model_validate(created.json())
        assert payload.status == "blocked"
        assert payload.ready_for_go_review is False
        assert payload.immutable is True
        assert any("no-op execution rehearsal" in blocker.lower() for blocker in payload.blockers)
        assert payload.noop_rehearsal_snapshot_json["item"]["status"] == "missing"
        assert payload.external_provider_called is False
        assert payload.outbound_record_created is False

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
        assert before_counts == after_counts

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_pre_live_release_candidate_snapshot_drift_is_operator_only_and_blocked_without_state_change(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        _activation_id, run_id, _target_set_id, _envelope_set_id = _prepare_final_ready_context(client)
        noop_response = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/noop-execution/run",
            headers=_admin_headers(),
        )
        assert noop_response.status_code == 200, noop_response.text
        created = client.post(
            f"/api/admin/autopilot-pre-live-release-candidate-snapshots?outreach_run_id={run_id}",
            headers=_admin_headers(),
            json={},
        )
        assert created.status_code == 200, created.text
        snapshot = AutopilotPreLiveReleaseCandidateSnapshotOut.model_validate(created.json())

        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)
            before_audit_count = len(
                (
                    await session.execute(
                        select(AuditEvent).where(
                            AuditEvent.event_type == "autopilot.pre_live_release_candidate_snapshot_created"
                        )
                    )
                )
                .scalars()
                .all()
            )

        unauthenticated = client.get(
            f"/api/admin/autopilot-pre-live-release-candidate-snapshots/drift-check?outreach_run_id={run_id}",
        )
        buyer = client.get(
            f"/api/admin/autopilot-pre-live-release-candidate-snapshots/drift-check?outreach_run_id={run_id}",
            headers=_buyer_headers(1),
        )
        checked = client.get(
            f"/api/admin/autopilot-pre-live-release-candidate-snapshots/drift-check?snapshot_id={snapshot.id}",
            headers=_admin_headers(),
        )

        assert unauthenticated.status_code == 403
        assert buyer.status_code == 403
        assert checked.status_code == 200, checked.text
        drift = AutopilotPreLiveReleaseCandidateSnapshotDriftOut.model_validate(checked.json())
        assert drift.drift_check_version == "autopilot-pre-live-rc-snapshot-drift-v1"
        assert drift.status == "blocked"
        assert drift.drift_detected is True
        assert drift.snapshot_id == snapshot.id
        assert drift.snapshot_fingerprint == snapshot.fingerprint
        assert drift.state_fingerprint_match is True
        assert drift.snapshot_state_fingerprint == drift.current_state_fingerprint
        assert drift.external_provider_called is False
        assert drift.outbound_record_created is False
        assert drift.live_outbound_enabled is False
        assert {item.key for item in drift.items} >= {
            "snapshot_fingerprint",
            "state_fingerprint",
            "runbook_verdict",
            "provider_registry",
            "approval_evidence",
            "ci_eval_gates",
            "launch_eligibility",
            "final_readiness",
            "noop_rehearsal",
            "no_outbound_proof",
            "blockers_warnings",
        }
        state_item = next(item for item in drift.items if item.key == "state_fingerprint")
        assert state_item.status == "unchanged"

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
            after_audit_count = len(
                (
                    await session.execute(
                        select(AuditEvent).where(
                            AuditEvent.event_type == "autopilot.pre_live_release_candidate_snapshot_created"
                        )
                    )
                )
                .scalars()
                .all()
            )
        assert before_counts == after_counts
        assert before_audit_count == after_audit_count

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_pre_live_release_candidate_snapshot_drift_reports_stale_blocked_and_changed(monkeypatch):
    async def scenario(session_factory):
        client = _client()
        _activation_id, run_id, _target_set_id, _envelope_set_id = _prepare_final_ready_context(client)
        async with session_factory() as session:
            before_counts = await _channel_record_counts(session)

        stale = client.get(
            f"/api/admin/autopilot-pre-live-release-candidate-snapshots/drift-check?outreach_run_id={run_id}",
            headers=_admin_headers(),
        )
        assert stale.status_code == 200, stale.text
        stale_payload = AutopilotPreLiveReleaseCandidateSnapshotDriftOut.model_validate(stale.json())
        assert stale_payload.status == "stale"
        assert stale_payload.snapshot_id is None
        assert stale_payload.drift_detected is True

        created = client.post(
            f"/api/admin/autopilot-pre-live-release-candidate-snapshots?outreach_run_id={run_id}",
            headers=_admin_headers(),
            json={},
        )
        assert created.status_code == 200, created.text
        snapshot = AutopilotPreLiveReleaseCandidateSnapshotOut.model_validate(created.json())
        assert snapshot.status == "blocked"

        blocked = client.get(
            f"/api/admin/autopilot-pre-live-release-candidate-snapshots/drift-check?snapshot_id={snapshot.id}",
            headers=_admin_headers(),
        )
        assert blocked.status_code == 200, blocked.text
        blocked_payload = AutopilotPreLiveReleaseCandidateSnapshotDriftOut.model_validate(blocked.json())
        assert blocked_payload.status == "blocked"
        assert blocked_payload.state_fingerprint_match is True
        assert any("no-op execution rehearsal" in blocker.lower() for blocker in blocked_payload.blockers)

        noop_response = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/noop-execution/run",
            headers=_admin_headers(),
        )
        assert noop_response.status_code == 200, noop_response.text

        changed = client.get(
            f"/api/admin/autopilot-pre-live-release-candidate-snapshots/drift-check?snapshot_id={snapshot.id}",
            headers=_admin_headers(),
        )
        assert changed.status_code == 200, changed.text
        changed_payload = AutopilotPreLiveReleaseCandidateSnapshotDriftOut.model_validate(changed.json())
        assert changed_payload.status == "blocked"
        assert changed_payload.drift_detected is True
        assert changed_payload.state_fingerprint_match is False
        assert next(item for item in changed_payload.items if item.key == "noop_rehearsal").status == "changed"
        assert next(item for item in changed_payload.items if item.key == "runbook_verdict").status == "unchanged"
        assert changed_payload.external_provider_called is False
        assert changed_payload.outbound_record_created is False

        async with session_factory() as session:
            after_counts = await _channel_record_counts(session)
        assert before_counts == after_counts

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_noop_execution_report_embeds_provider_contract_metadata(monkeypatch):
    async def scenario(_session_factory):
        client = _client()
        _activation_id, run_id, _target_set_id, _envelope_set_id = _prepare_final_ready_context(client)

        response = client.post(
            f"/api/admin/autopilot-outreach-runs/{run_id}/noop-execution/run",
            headers=_admin_headers(),
        )

        assert response.status_code == 200, response.text
        payload = response.json()
        assert payload["adapter_name"] == EXECUTION_PROVIDER_NOOP
        assert payload["final_readiness_snapshot_json"]["execution_provider_contract_version"] == EXECUTION_PROVIDER_CONTRACT_VERSION
        assert payload["final_readiness_snapshot_json"]["registered_execution_providers"][0]["name"] == EXECUTION_PROVIDER_NOOP
        item_result = payload["items"][0]["simulated_provider_result_json"]
        parsed = AutopilotExecutionProviderResultOut.model_validate(item_result)
        assert parsed.provider_contract_version == EXECUTION_PROVIDER_CONTRACT_VERSION
        assert parsed.provider_registered is True
        assert parsed.status == EXECUTION_PROVIDER_STATUS_READY
        assert parsed.external_provider_called is False
        assert parsed.outbound_record_created is False

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))
