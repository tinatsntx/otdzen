from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass, field
import hashlib
import os
from typing import Any, Protocol, runtime_checkable

from services.billing.autopilot_activation import (
    AutopilotStripeConfig,
    autopilot_stripe_config,
)
from services.messaging.adapter import (
    OutboundSendResult,
    PrivateEmailProvider,
    SendGridProvider,
)
from services.messaging.webforms import (
    WebformExecutionResult,
    build_webform_submission_payload,
    execute_webform_recipe,
)
from services.orchestrator.execution_provider_manifest import (
    EXECUTION_PROVIDER_APPROVAL_APPROVED,
    ExecutionProviderManifestEntry,
    get_execution_provider_manifest_entry,
)


AUTOPILOT_EXECUTION_PROVIDER_ENV = "OTDZEN_AUTOPILOT_EXECUTION_PROVIDER"
AUTOPILOT_STUB_PROVIDER_NAMES = frozenset({"stub", "test_stub"})
AUTOPILOT_LIVE_PROVIDER_CHANNELS = {
    "sendgrid": "email",
    "private_email": "email",
    "webform": "webform",
}


class LiveExecutionProviderBlocked(RuntimeError):
    def __init__(self, reason_code: str):
        super().__init__(reason_code)
        self.reason_code = reason_code


class LiveExecutionProviderError(RuntimeError):
    pass


class LiveExecutionDeliveryUnknown(LiveExecutionProviderError):
    """The provider call may have crossed the network boundary."""


@dataclass(frozen=True)
class LiveExecutionRequest:
    idempotency_key: str
    channel: str
    destination: str
    subject: str
    body_text: str
    conversation_id: int
    message_id: int
    dealer_id: int
    vehicle_request_id: int
    body_html: str | None = None
    in_reply_to: str | None = None
    references: str | None = None
    webform_target_url: str | None = None
    webform_recipe_json: Mapping[str, Any] = field(default_factory=dict)
    webform_fields: Mapping[str, Any] = field(default_factory=dict)
    webform_attempt_id: int | None = None


@dataclass(frozen=True)
class LiveExecutionReceipt:
    provider: str
    provider_message_id: str
    status: str
    external_provider_called: bool
    internet_message_id: str | None = None
    metadata: Mapping[str, Any] = field(default_factory=dict)


@runtime_checkable
class AutopilotExecutionTransport(Protocol):
    provider: str
    supported_channels: tuple[str, ...]
    network_delivery: bool

    async def deliver(
        self,
        request: LiveExecutionRequest,
    ) -> LiveExecutionReceipt:
        ...


@dataclass(frozen=True)
class StubEmailRequest:
    idempotency_key: str
    to_address: str
    subject: str
    body_text: str


@dataclass(frozen=True)
class StubEmailReceipt:
    provider: str
    provider_message_id: str
    status: str


class StubEmailTransport:
    """In-memory transport. It cannot call an external provider."""

    provider = "stub"
    supported_channels = ("email",)
    network_delivery = False

    def __init__(self) -> None:
        self.sent_requests: list[StubEmailRequest] = []

    async def send_email(self, request: StubEmailRequest) -> StubEmailReceipt:
        self.sent_requests.append(request)
        raw = (
            f"{request.idempotency_key}:{request.to_address}:"
            f"{request.subject}:{request.body_text}"
        )
        provider_message_id = (
            "stub_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]
        )
        return StubEmailReceipt(
            provider=self.provider,
            provider_message_id=provider_message_id,
            status="sent",
        )

    async def deliver(
        self,
        request: LiveExecutionRequest,
    ) -> LiveExecutionReceipt:
        if _canonical_channel(request.channel) != "email":
            raise LiveExecutionProviderError("stub_email_channel_mismatch")
        receipt = await self.send_email(
            StubEmailRequest(
                idempotency_key=request.idempotency_key,
                to_address=request.destination,
                subject=request.subject,
                body_text=request.body_text,
            )
        )
        return LiveExecutionReceipt(
            provider=receipt.provider,
            provider_message_id=receipt.provider_message_id,
            status=receipt.status,
            external_provider_called=False,
        )


class _EmailExecutionTransport:
    supported_channels = ("email",)
    network_delivery = True

    def __init__(self, provider_client: Any) -> None:
        self._provider_client = provider_client

    async def deliver(
        self,
        request: LiveExecutionRequest,
    ) -> LiveExecutionReceipt:
        if _canonical_channel(request.channel) != "email":
            raise LiveExecutionProviderError(
                f"{self.provider}_email_channel_mismatch"
            )
        try:
            result: OutboundSendResult = (
                await self._provider_client.send_outbound(
                    to_address=request.destination,
                    subject=request.subject,
                    body_text=request.body_text,
                    body_html=request.body_html,
                    conversation_id=request.conversation_id,
                    message_id=request.message_id,
                    dealer_id=request.dealer_id,
                    vehicle_request_id=request.vehicle_request_id,
                    in_reply_to=request.in_reply_to,
                    references=request.references,
                )
            )
        except Exception as exc:
            raise LiveExecutionDeliveryUnknown(
                f"{self.provider}_delivery_outcome_unknown"
            ) from exc
        if result.provider != self.provider:
            raise LiveExecutionDeliveryUnknown(
                f"{self.provider}_receipt_provider_mismatch"
            )
        if not 200 <= int(result.status_code) < 300:
            raise LiveExecutionProviderError(
                f"{self.provider}_delivery_not_accepted"
            )
        provider_message_id = (
            result.provider_message_id or result.internet_message_id
        )
        if not provider_message_id:
            raise LiveExecutionDeliveryUnknown(
                f"{self.provider}_provider_message_id_missing"
            )
        return LiveExecutionReceipt(
            provider=self.provider,
            provider_message_id=provider_message_id,
            internet_message_id=result.internet_message_id,
            status="queued",
            external_provider_called=True,
            metadata={
                "status_code": int(result.status_code),
                "archive_mode": result.archive_mode,
                "archive_success": bool(result.archive_success),
                "reply_to_configured": bool(result.reply_to),
            },
        )


class SendGridExecutionTransport(_EmailExecutionTransport):
    provider = "sendgrid"

    def __init__(self, provider_client: Any | None = None) -> None:
        super().__init__(provider_client or SendGridProvider())


class PrivateEmailExecutionTransport(_EmailExecutionTransport):
    provider = "private_email"

    def __init__(self, provider_client: Any | None = None) -> None:
        super().__init__(provider_client or PrivateEmailProvider())


WebformExecutor = Callable[..., Awaitable[WebformExecutionResult]]


class WebformExecutionTransport:
    provider = "webform"
    supported_channels = ("webform",)
    network_delivery = True

    def __init__(
        self,
        *,
        executor: WebformExecutor | None = None,
        sender_name: str = "OTDZEN Buying Desk",
        sender_email: str | None = None,
        sender_phone: str | None = None,
    ) -> None:
        self._executor = executor or execute_webform_recipe
        self._sender_name = sender_name
        self._sender_email = sender_email
        self._sender_phone = sender_phone

    async def deliver(
        self,
        request: LiveExecutionRequest,
    ) -> LiveExecutionReceipt:
        if _canonical_channel(request.channel) != "webform":
            raise LiveExecutionProviderError("webform_channel_mismatch")
        target_url = str(
            request.webform_target_url or request.destination
        ).strip()
        if not target_url:
            raise LiveExecutionProviderError("webform_target_url_missing")
        if request.webform_attempt_id is None:
            raise LiveExecutionProviderError("webform_attempt_id_missing")
        fields = dict(request.webform_fields)
        if not fields:
            fields = build_webform_submission_payload(
                buyer_name=self._sender_name,
                sender_email=self._sender_email or _default_sender_email(),
                sender_phone=self._sender_phone,
                subject=request.subject,
                message_body=request.body_text,
            )
        else:
            fields["subject"] = request.subject
            fields["message"] = request.body_text

        try:
            execution = await self._executor(
                target_url=target_url,
                recipe_json=dict(request.webform_recipe_json),
                fields=fields,
            )
        except Exception as exc:
            raise LiveExecutionDeliveryUnknown(
                "webform_delivery_outcome_unknown"
            ) from exc
        if execution.status != "submitted":
            raise LiveExecutionProviderError(
                f"webform_not_submitted:{execution.status}"
            )
        final_url = str(execution.result_json.get("final_url") or "")
        provider_message_id = (
            f"webform_{request.webform_attempt_id}_"
            + hashlib.sha256(
                request.idempotency_key.encode("utf-8")
            ).hexdigest()[:24]
        )
        return LiveExecutionReceipt(
            provider=self.provider,
            provider_message_id=provider_message_id,
            status="submitted",
            external_provider_called=True,
            metadata={
                "mode": str(
                    execution.result_json.get("mode") or "playwright"
                ),
                "fields_applied": sorted(
                    str(value)
                    for value in execution.result_json.get(
                        "fields_applied",
                        sorted(fields),
                    )
                ),
                "final_url_sha256": (
                    hashlib.sha256(final_url.encode("utf-8")).hexdigest()
                    if final_url
                    else None
                ),
                "screenshot_captured": execution.screenshot_bytes is not None,
                "dom_captured": execution.dom_html is not None,
                "raw_webform_result_included": False,
            },
        )


def requested_autopilot_execution_provider() -> str:
    return _normalize_provider_name(
        os.getenv(AUTOPILOT_EXECUTION_PROVIDER_ENV, "stub")
    )


def resolve_autopilot_execution_transport(
    provider_name: str | None = None,
    *,
    config: AutopilotStripeConfig | None = None,
    provider_factories: Mapping[
        str,
        Callable[[], AutopilotExecutionTransport],
    ]
    | None = None,
    manifest_lookup: Callable[
        [str | None],
        ExecutionProviderManifestEntry | None,
    ] = get_execution_provider_manifest_entry,
) -> AutopilotExecutionTransport:
    requested = _normalize_provider_name(
        provider_name or requested_autopilot_execution_provider()
    )
    factories = dict(provider_factories or _default_provider_factories())
    if requested in AUTOPILOT_STUB_PROVIDER_NAMES:
        factory = factories.get("stub")
        if factory is None:
            raise LiveExecutionProviderBlocked(
                "autopilot_stub_transport_unavailable"
            )
        return factory()

    channel = AUTOPILOT_LIVE_PROVIDER_CHANNELS.get(requested)
    if channel is None:
        raise LiveExecutionProviderBlocked(
            "autopilot_execution_provider_unknown"
        )
    runtime_config = config or autopilot_stripe_config()
    if runtime_config.live_outreach_enabled is not True:
        raise LiveExecutionProviderBlocked(
            "autopilot_live_outreach_disabled"
        )
    if runtime_config.global_kill_switch is not False:
        raise LiveExecutionProviderBlocked(
            "autopilot_global_kill_switch_enabled"
        )
    if runtime_config.channel_live_flags.get(channel) is not True:
        raise LiveExecutionProviderBlocked(
            f"autopilot_{channel}_live_disabled"
        )
    if (
        runtime_config.allowed_channels
        and channel not in runtime_config.allowed_channels
    ):
        raise LiveExecutionProviderBlocked(
            f"autopilot_{channel}_not_allowlisted"
        )

    entry = manifest_lookup(requested)
    if (
        entry is None
        or entry.approval_status != EXECUTION_PROVIDER_APPROVAL_APPROVED
        or entry.live_outbound_enabled is not True
        or entry.external_provider_enabled is not True
        or entry.creates_outbound_records is not True
        or channel not in entry.approved_channels
    ):
        raise LiveExecutionProviderBlocked(
            "autopilot_execution_provider_not_approved"
        )

    factory = factories.get(requested)
    if factory is None:
        raise LiveExecutionProviderBlocked(
            "autopilot_execution_provider_unavailable"
        )
    transport = factory()
    if (
        _normalize_provider_name(transport.provider) != requested
        or channel not in transport.supported_channels
        or transport.network_delivery is not True
    ):
        raise LiveExecutionProviderBlocked(
            "autopilot_execution_provider_capability_mismatch"
        )
    provider_client = getattr(transport, "_provider_client", None)
    configured_check = getattr(provider_client, "is_configured", None)
    if callable(configured_check) and configured_check() is not True:
        raise LiveExecutionProviderBlocked(
            "autopilot_execution_provider_not_configured"
        )
    return transport


def _default_provider_factories() -> dict[
    str,
    Callable[[], AutopilotExecutionTransport],
]:
    return {
        "stub": StubEmailTransport,
        "sendgrid": SendGridExecutionTransport,
        "private_email": PrivateEmailExecutionTransport,
        "webform": WebformExecutionTransport,
    }


def _normalize_provider_name(value: str | None) -> str:
    normalized = (
        str(value or "").strip().lower().replace("-", "_").replace(" ", "_")
    )
    return normalized or "stub"


def _canonical_channel(value: str | None) -> str:
    normalized = str(value or "").strip().lower()
    return "email" if normalized == "email_draft_review" else normalized


def _default_sender_email() -> str | None:
    return (
        os.getenv("MAIL_FROM_EMAIL", "").strip()
        or os.getenv("EMAIL_FROM", "").strip()
        or os.getenv("OTDZEN_SMTP_FROM_EMAIL", "").strip()
        or None
    )


__all__ = [
    "AUTOPILOT_EXECUTION_PROVIDER_ENV",
    "AUTOPILOT_LIVE_PROVIDER_CHANNELS",
    "AUTOPILOT_STUB_PROVIDER_NAMES",
    "AutopilotExecutionTransport",
    "LiveExecutionProviderBlocked",
    "LiveExecutionDeliveryUnknown",
    "LiveExecutionProviderError",
    "LiveExecutionReceipt",
    "LiveExecutionRequest",
    "PrivateEmailExecutionTransport",
    "SendGridExecutionTransport",
    "StubEmailReceipt",
    "StubEmailRequest",
    "StubEmailTransport",
    "WebformExecutionTransport",
    "requested_autopilot_execution_provider",
    "resolve_autopilot_execution_transport",
]
