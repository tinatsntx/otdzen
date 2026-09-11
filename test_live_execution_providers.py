from __future__ import annotations

import asyncio
from pathlib import Path
import re

import pytest

from services.billing.autopilot_activation import AutopilotStripeConfig
from services.messaging.adapter import OutboundSendResult
from services.messaging.webforms import WebformExecutionResult
from services.orchestrator.execution_provider_manifest import (
    EXECUTION_PROVIDER_APPROVAL_APPROVED,
    ExecutionProviderManifestEntry,
    get_execution_provider_manifest_entry,
)
from services.orchestrator.live_execution_providers import (
    LiveExecutionProviderBlocked,
    LiveExecutionRequest,
    PrivateEmailExecutionTransport,
    SendGridExecutionTransport,
    WebformExecutionTransport,
    resolve_autopilot_execution_transport,
)


def test_render_declares_sendgrid_canary_execution_for_api_and_worker() -> None:
    render_text = Path("render.yaml").read_text(encoding="utf-8")
    declarations = re.findall(
        r"- key: OTDZEN_AUTOPILOT_EXECUTION_PROVIDER\s+value: ([^\s#]+)",
        render_text,
    )

    assert declarations == ["sendgrid", "sendgrid"]
    assert (
        render_text.count(
            "- key: OTDZEN_AUTOPILOT_LIVE_OUTREACH_ENABLED\n"
            '        value: "true"'
        )
        == 2
    )
    assert (
        render_text.count(
            "- key: OTDZEN_AUTOPILOT_GLOBAL_KILL_SWITCH\n"
            '        value: "false"'
        )
        == 2
    )
    assert (
        render_text.count(
            "- key: OTDZEN_AUTOPILOT_INTERNAL_CANARY_ENABLED\n"
            '        value: "true"'
        )
        == 2
    )
    assert (
        render_text.count(
            "- key: OTDZEN_AUTOPILOT_ALLOWED_STATES\n"
            '        value: "TX"'
        )
        == 2
    )


def _request(
    *,
    channel: str = "email",
    destination: str = "sales@dealer.example",
) -> LiveExecutionRequest:
    return LiveExecutionRequest(
        idempotency_key="autopilot:test:1",
        channel=channel,
        destination=destination,
        subject="Itemized OTD quote request",
        body_text="Please provide the full OTD breakdown.\n\nDisclosure",
        conversation_id=11,
        message_id=12,
        dealer_id=13,
        vehicle_request_id=14,
        webform_target_url=(
            destination if channel == "webform" else None
        ),
        webform_recipe_json={
            "mode": "playwright",
            "submit": {"selector": "#submit"},
        },
        webform_attempt_id=15 if channel == "webform" else None,
    )


@pytest.mark.parametrize(
    ("transport_type", "provider_name"),
    [
        (SendGridExecutionTransport, "sendgrid"),
        (PrivateEmailExecutionTransport, "private_email"),
    ],
)
def test_email_execution_transports_delegate_exact_composed_message(
    transport_type,
    provider_name: str,
) -> None:
    class FakeProvider:
        def __init__(self) -> None:
            self.calls: list[dict] = []

        async def send_outbound(self, **kwargs):
            self.calls.append(kwargs)
            return OutboundSendResult(
                provider=provider_name,
                reply_to="reply@otdzen.example",
                provider_message_id=f"{provider_name}-message-1",
                internet_message_id="<message-1@otdzen.example>",
                request_payload={
                    "to": kwargs["to_address"],
                    "body": kwargs["body_text"],
                },
                response_payload={"secret_provider_detail": "not surfaced"},
                status_code=202 if provider_name == "sendgrid" else 250,
                archive_mode="none",
                archive_success=False,
            )

    provider = FakeProvider()
    transport = transport_type(provider)
    request = _request()

    receipt = asyncio.run(transport.deliver(request))

    assert provider.calls == [
        {
            "to_address": request.destination,
            "subject": request.subject,
            "body_text": request.body_text,
            "body_html": None,
            "conversation_id": request.conversation_id,
            "message_id": request.message_id,
            "dealer_id": request.dealer_id,
            "vehicle_request_id": request.vehicle_request_id,
            "in_reply_to": None,
            "references": None,
        }
    ]
    assert receipt.provider == provider_name
    assert receipt.status == "queued"
    assert receipt.external_provider_called is True
    assert receipt.provider_message_id == f"{provider_name}-message-1"
    assert "secret_provider_detail" not in repr(receipt)
    assert request.destination not in repr(receipt)
    assert request.body_text not in repr(receipt)


def test_webform_execution_transport_delegates_exact_approved_body() -> None:
    calls: list[dict] = []

    async def fake_execute(**kwargs):
        calls.append(kwargs)
        return WebformExecutionResult(
            status="submitted",
            result_json={
                "mode": "playwright",
                "final_url": "https://dealer.example/thanks",
                "fields_applied": sorted(kwargs["fields"]),
            },
            screenshot_bytes=b"private-screenshot",
            dom_html="<html>private DOM</html>",
        )

    transport = WebformExecutionTransport(
        executor=fake_execute,
        sender_email="quotes@otdzen.example",
    )
    request = _request(
        channel="webform",
        destination="https://dealer.example/contact",
    )

    receipt = asyncio.run(transport.deliver(request))

    assert len(calls) == 1
    assert calls[0]["target_url"] == request.destination
    assert calls[0]["recipe_json"] == dict(
        request.webform_recipe_json
    )
    assert calls[0]["fields"]["subject"] == request.subject
    assert calls[0]["fields"]["message"] == request.body_text
    assert calls[0]["fields"]["email"] == "quotes@otdzen.example"
    assert receipt.provider == "webform"
    assert receipt.status == "submitted"
    assert receipt.external_provider_called is True
    assert "private-screenshot" not in repr(receipt)
    assert "private DOM" not in repr(receipt)
    assert request.destination not in repr(receipt)


def _config(
    *,
    live: bool = True,
    kill: bool = False,
    email: bool = True,
) -> AutopilotStripeConfig:
    return AutopilotStripeConfig(
        gate_enabled=True,
        mode="mock",
        api_version="2025-06-30.basil",
        secret_key=None,
        webhook_secret=None,
        price_id=None,
        amount_cents=9900,
        currency="usd",
        refund_window_hours=72,
        capture_method="automatic",
        live_outreach_enabled=live,
        global_kill_switch=kill,
        internal_canary_enabled=False,
        internal_canary_targets=(),
        allowed_states=(),
        allowed_channels=("email",),
        channel_live_flags={
            "email": email,
            "webform": False,
            "sms": False,
            "chat": False,
            "voice": False,
        },
    )


def _approved_sendgrid(
    _provider_name: str | None,
) -> ExecutionProviderManifestEntry:
    return ExecutionProviderManifestEntry(
        name="sendgrid",
        approval_status=EXECUTION_PROVIDER_APPROVAL_APPROVED,
        adapter_kind="live_email_provider",
        approved_channels=("email",),
        live_outbound_enabled=True,
        external_provider_enabled=True,
        creates_outbound_records=True,
    )


@pytest.mark.parametrize(
    ("config", "reason"),
    [
        (
            _config(live=False),
            "autopilot_live_outreach_disabled",
        ),
        (
            _config(kill=True),
            "autopilot_global_kill_switch_enabled",
        ),
        (
            _config(email=False),
            "autopilot_email_live_disabled",
        ),
    ],
)
def test_live_transport_resolver_requires_global_and_channel_flags(
    config: AutopilotStripeConfig,
    reason: str,
) -> None:
    with pytest.raises(LiveExecutionProviderBlocked) as caught:
        resolve_autopilot_execution_transport(
            "sendgrid",
            config=config,
            manifest_lookup=_approved_sendgrid,
        )

    assert caught.value.reason_code == reason


def test_live_transport_resolver_requires_manifest_and_exact_capability() -> None:
    class FakeTransport:
        provider = "sendgrid"
        supported_channels = ("email",)
        network_delivery = True

        async def deliver(self, request):  # pragma: no cover
            raise AssertionError(request)

    with pytest.raises(LiveExecutionProviderBlocked) as caught:
        resolve_autopilot_execution_transport(
            "sendgrid",
            config=_config(),
            manifest_lookup=lambda _name: None,
        )
    assert (
        caught.value.reason_code
        == "autopilot_execution_provider_not_approved"
    )

    transport = resolve_autopilot_execution_transport(
        "sendgrid",
        config=_config(),
        provider_factories={
            "sendgrid": FakeTransport,
        },
    )
    assert transport.provider == "sendgrid"
    assert transport.network_delivery is True


@pytest.mark.parametrize(
    ("provider_name", "channel"),
    [
        ("sendgrid", "email"),
        ("private_email", "email"),
        ("webform", "webform"),
    ],
)
def test_wave_two_manifest_is_code_eligible_but_runtime_gated(
    provider_name: str,
    channel: str,
) -> None:
    entry = get_execution_provider_manifest_entry(provider_name)

    assert entry is not None
    assert entry.registration_approved is True
    assert entry.approved_channels == (channel,)
    assert entry.live_outbound_enabled is True
    assert entry.external_provider_enabled is True
    assert entry.creates_outbound_records is True

    with pytest.raises(LiveExecutionProviderBlocked) as caught:
        resolve_autopilot_execution_transport(
            provider_name,
            config=_config(live=False),
        )
    assert caught.value.reason_code == "autopilot_live_outreach_disabled"


def test_live_transport_resolver_blocks_missing_provider_configuration() -> None:
    class UnconfiguredProvider:
        def is_configured(self) -> bool:
            return False

    with pytest.raises(LiveExecutionProviderBlocked) as caught:
        resolve_autopilot_execution_transport(
            "sendgrid",
            config=_config(),
            manifest_lookup=_approved_sendgrid,
            provider_factories={
                "sendgrid": lambda: SendGridExecutionTransport(
                    UnconfiguredProvider()
                ),
            },
        )

    assert caught.value.reason_code == (
        "autopilot_execution_provider_not_configured"
    )
