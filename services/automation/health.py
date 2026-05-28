from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Iterable

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.enums import ConversationState, MessageDirection
from packages.core.time import utc_now
from packages.db.models import (
    ContactDiscoveryAttempt,
    Conversation,
    EmailDeliveryEvent,
    MaskedNumberBinding,
    Message,
    SmsBridgeState,
    VehicleRequest,
    VoiceCallAttempt,
    WebformAttempt,
)
from packages.schemas.core import AutomationChannelHealthOut, AutomationHealthOut


RECENT_WINDOW = timedelta(days=14)
OUTBOUND_STUCK_AFTER = timedelta(hours=2)
DEALER_RESPONSE_STUCK_AFTER = timedelta(hours=48)
CONTACT_DISCOVERY_STUCK_AFTER = timedelta(minutes=30)
WEBFORM_STUCK_AFTER = timedelta(minutes=30)
SMS_WAITING_STUCK_AFTER = timedelta(hours=24)
VOICE_STUCK_AFTER = timedelta(minutes=30)
REPEATED_FAILURE_THRESHOLD = 3

SUCCESS_EVENTS = {"queued", "processed", "delivered", "sent", "received", "opened", "clicked"}
FAILURE_EVENTS = {"failed", "send_failed", "bounced", "bounce", "dropped", "spam_reported", "deferred", "blocked"}
MESSAGE_BLOCKED_STATUSES = {"blocked", "approval_required", "invalid_contact"}
MESSAGE_PENDING_STATUSES = {"draft", "queued", "send_pending", "retrying", "approval_required"}
WEBFORM_SUCCESS_STATUSES = {"submitted", "completed", "succeeded", "success"}
WEBFORM_FAILURE_STATUSES = {"failed", "error", "blocked", "captcha_blocked", "policy_blocked"}
WEBFORM_PENDING_STATUSES = {"prepared", "queued", "running"}
CONTACT_SUCCESS_STATUSES = {"completed", "engaged", "bootstrapped", "discovered_only", "found_email"}
CONTACT_FAILURE_STATUSES = {
    "failed",
    "error",
    "captcha_blocked",
    "requires_login",
    "widget_load_timeout",
    "policy_blocked",
    "blocked",
}
CONTACT_PENDING_STATUSES = {"queued", "running"}
VOICE_SUCCESS_STATUSES = {"completed", "answered", "sent", "captured"}
VOICE_FAILURE_STATUSES = {"failed", "no_answer", "busy", "canceled", "cancelled", "blocked", "policy_blocked"}
VOICE_PENDING_STATUSES = {"created", "queued", "initiated", "ringing", "in-progress", "in_progress"}
SMS_TERMINAL_STATES = {"handoff_completed", "released", "closed", "opted_out", "opt_out"}
SMS_PENDING_STATES = {"awaiting_dealer_sms", "awaiting_email_handoff", "allocated", "active"}


@dataclass(frozen=True)
class ChannelRuntimeConfig:
    email_provider: str = "unknown"
    email_configured: bool | None = None
    email_enabled: bool | None = None
    webform_configured: bool | None = None
    webform_enabled: bool | None = None
    sms_configured: bool | None = None
    sms_enabled: bool | None = None
    voice_configured: bool | None = None
    voice_enabled: bool | None = None
    contact_discovery_configured: bool | None = None
    contact_discovery_enabled: bool | None = None
    live_chat_enabled: bool | None = None


def _value(value: Any) -> str:
    if hasattr(value, "value"):
        return str(value.value)
    return str(value or "")


def _safe_reason(value: Any) -> str | None:
    text = str(value or "").strip()
    if not text:
        return None
    return text[:180]


def _last(values: Iterable[datetime | None]) -> datetime | None:
    present = [value for value in values if value is not None]
    return max(present) if present else None


def _recent(value: datetime | None, now: datetime) -> bool:
    return value is not None and value >= now - RECENT_WINDOW


def _is_older(value: datetime | None, now: datetime, threshold: timedelta) -> bool:
    return value is not None and value <= now - threshold


def _status(value: str | None) -> str:
    return (value or "").strip().lower()


def _configuration_status(configured: bool | None, enabled: bool | None) -> str:
    if enabled is False:
        return "disabled"
    if configured is True or enabled is True:
        return "enabled"
    if configured is False:
        return "missing_configuration"
    return "unknown"


def _channel(
    *,
    channel: str,
    configured: bool | None,
    enabled: bool | None,
    provider: str | None = None,
    last_attempt_at: datetime | None = None,
    last_success_at: datetime | None = None,
    last_failure_at: datetime | None = None,
    recent_success_count: int = 0,
    recent_failure_count: int = 0,
    pending_count: int = 0,
    blocked_count: int = 0,
    policy_blocked_count: int = 0,
    stuck_count: int = 0,
    latest_error_reason: str | None = None,
    recommended_next_action: str = "No action needed right now.",
    stuck_reasons: list[str] | None = None,
) -> AutomationChannelHealthOut:
    return AutomationChannelHealthOut(
        channel=channel,
        configuration_status=_configuration_status(configured, enabled),
        configured=configured,
        enabled=enabled,
        provider=provider,
        last_attempt_at=last_attempt_at,
        last_success_at=last_success_at,
        last_failure_at=last_failure_at,
        recent_success_count=recent_success_count,
        recent_failure_count=recent_failure_count,
        pending_count=pending_count,
        blocked_count=blocked_count,
        policy_blocked_count=policy_blocked_count,
        stuck_count=stuck_count,
        latest_error_reason=latest_error_reason,
        recommended_next_action=recommended_next_action,
        stuck_reasons=stuck_reasons or [],
    )


def _recommended_action(
    *,
    channel: str,
    configured: bool | None,
    enabled: bool | None,
    stuck_count: int,
    policy_blocked_count: int,
    pending_count: int,
    recent_failure_count: int,
    latest_error_reason: str | None,
) -> str:
    if enabled is False:
        return f"{channel.replace('_', ' ').title()} is disabled by configuration; review environment settings before using it."
    if configured is False:
        return f"{channel.replace('_', ' ').title()} is missing provider configuration; keep using other safe channels until configured."
    if policy_blocked_count:
        return "Review the policy decision and buyer approval requirements before taking another outbound action."
    if stuck_count:
        return "Review the stuck records and choose a safe recovery path before retrying automation."
    if recent_failure_count >= REPEATED_FAILURE_THRESHOLD:
        return f"Recent failures are repeating. Inspect the latest error: {latest_error_reason or 'unknown reason'}."
    if pending_count:
        return "Automation is waiting on queued, draft, or in-progress records. Monitor before creating duplicate outreach."
    return "No action needed right now."


async def build_automation_health(
    db: AsyncSession,
    *,
    vehicle_request: VehicleRequest | None = None,
    config: ChannelRuntimeConfig | None = None,
) -> AutomationHealthOut:
    config = config or ChannelRuntimeConfig()
    now = utc_now()
    scope = "request" if vehicle_request is not None else "global"
    conversations = await _load_conversations(db, vehicle_request)
    conversation_ids = [conversation.id for conversation in conversations if conversation.id is not None]
    request_id = vehicle_request.id if vehicle_request is not None else None

    if vehicle_request is not None:
        request_count = 1
    else:
        request_count_result = await db.execute(select(func.count(VehicleRequest.id)))
        request_count = int(request_count_result.scalar_one() or 0)

    channels = [
        await _email_health(db, conversations, conversation_ids, config, now),
        await _webform_health(db, conversation_ids, config, now),
        await _sms_health(db, conversation_ids, config, now),
        await _voice_health(db, request_id, conversation_ids, config, now),
        await _contact_discovery_health(db, request_id, config, now),
    ]
    return AutomationHealthOut(
        scope=scope,
        vehicle_request_id=request_id,
        buyer_id=vehicle_request.buyer_id if vehicle_request is not None else None,
        generated_at=now,
        request_count=request_count,
        channel_count=len(channels),
        total_stuck_count=sum(channel.stuck_count for channel in channels),
        total_policy_blocked_count=sum(channel.policy_blocked_count for channel in channels),
        channels=channels,
    )


async def _load_conversations(
    db: AsyncSession,
    vehicle_request: VehicleRequest | None,
) -> list[Conversation]:
    query = select(Conversation).order_by(Conversation.id.asc())
    if vehicle_request is not None:
        query = query.where(Conversation.vehicle_request_id == vehicle_request.id)
    result = await db.execute(query)
    return list(result.scalars().all())


async def _load_scoped_messages(db: AsyncSession, conversation_ids: list[int]) -> list[Message]:
    if not conversation_ids:
        return []
    result = await db.execute(
        select(Message).where(Message.conversation_id.in_(conversation_ids)).order_by(Message.created_at.asc(), Message.id.asc())
    )
    return list(result.scalars().all())


async def _email_health(
    db: AsyncSession,
    conversations: list[Conversation],
    conversation_ids: list[int],
    config: ChannelRuntimeConfig,
    now: datetime,
) -> AutomationChannelHealthOut:
    messages = await _load_scoped_messages(db, conversation_ids) if conversation_ids else []
    message_ids = [message.id for message in messages if message.id is not None]
    if message_ids:
        event_result = await db.execute(
            select(EmailDeliveryEvent)
            .where(EmailDeliveryEvent.message_id.in_(message_ids))
            .order_by(EmailDeliveryEvent.occurred_at.asc(), EmailDeliveryEvent.id.asc())
        )
        delivery_events = list(event_result.scalars().all())
    else:
        delivery_events = []

    success_times: list[datetime | None] = [
        message.sent_at
        for message in messages
        if _value(message.direction) == MessageDirection.OUTBOUND.value and message.sent_at is not None
    ] + [
        message.received_at
        for message in messages
        if _value(message.direction) == MessageDirection.INBOUND.value and message.received_at is not None
    ]
    failure_events = [event for event in delivery_events if _status(event.event_type) in FAILURE_EVENTS]
    success_events = [event for event in delivery_events if _status(event.event_type) in SUCCESS_EVENTS]
    success_times.extend(event.occurred_at for event in success_events)

    pending_messages = [
        message
        for message in messages
        if _value(message.direction) == MessageDirection.OUTBOUND.value
        and message.sent_at is None
        and _status(message.delivery_status) in MESSAGE_PENDING_STATUSES
    ]
    blocked_messages = [
        message
        for message in messages
        if _status(message.delivery_status) in MESSAGE_BLOCKED_STATUSES or _status(message.policy_status) in MESSAGE_BLOCKED_STATUSES
    ]
    policy_blocked_messages = [
        message
        for message in blocked_messages
        if _status(message.policy_status) in {"blocked", "approval_required"} or bool(message.requires_buyer_approval)
    ]
    stuck_reasons: list[str] = []
    stuck_messages = [
        message
        for message in pending_messages
        if _is_older(message.created_at, now, OUTBOUND_STUCK_AFTER)
    ]
    if stuck_messages:
        stuck_reasons.append("Outbound draft or queued message has been waiting too long.")

    awaiting_conversations = [
        conversation
        for conversation in conversations
        if _status(_value(conversation.state)) == ConversationState.AWAITING_DEALER.value
        and _is_older(conversation.last_message_at or conversation.updated_at or conversation.created_at, now, DEALER_RESPONSE_STUCK_AFTER)
    ]
    if awaiting_conversations:
        stuck_reasons.append("Dealer response has been pending too long.")

    latest_failed_event = failure_events[-1] if failure_events else None
    latest_blocked_message = blocked_messages[-1] if blocked_messages else None
    latest_error_reason = None
    if latest_failed_event is not None:
        payload = latest_failed_event.payload_json if isinstance(latest_failed_event.payload_json, dict) else {}
        latest_error_reason = _safe_reason(payload.get("error") or payload.get("reason") or latest_failed_event.event_type)
    if latest_error_reason is None and latest_blocked_message is not None:
        decision = latest_blocked_message.policy_decision_json if isinstance(latest_blocked_message.policy_decision_json, dict) else {}
        latest_error_reason = _safe_reason(decision.get("reason") or latest_blocked_message.policy_status or latest_blocked_message.delivery_status)

    stuck_count = len(stuck_messages) + len(awaiting_conversations)
    recent_success_count = sum(1 for time in success_times if _recent(time, now))
    recent_failure_count = sum(1 for event in failure_events if _recent(event.occurred_at, now))
    return _channel(
        channel="email",
        provider=config.email_provider,
        configured=config.email_configured,
        enabled=config.email_enabled,
        last_attempt_at=_last([message.created_at for message in messages]),
        last_success_at=_last(success_times),
        last_failure_at=_last([event.occurred_at for event in failure_events]),
        recent_success_count=recent_success_count,
        recent_failure_count=recent_failure_count,
        pending_count=len(pending_messages),
        blocked_count=len(blocked_messages),
        policy_blocked_count=len(policy_blocked_messages),
        stuck_count=stuck_count,
        latest_error_reason=latest_error_reason,
        recommended_next_action=_recommended_action(
            channel="email",
            configured=config.email_configured,
            enabled=config.email_enabled,
            stuck_count=stuck_count,
            policy_blocked_count=len(policy_blocked_messages),
            pending_count=len(pending_messages),
            recent_failure_count=recent_failure_count,
            latest_error_reason=latest_error_reason,
        ),
        stuck_reasons=stuck_reasons,
    )


async def _webform_health(
    db: AsyncSession,
    conversation_ids: list[int],
    config: ChannelRuntimeConfig,
    now: datetime,
) -> AutomationChannelHealthOut:
    if not conversation_ids:
        attempts: list[WebformAttempt] = []
    else:
        result = await db.execute(
            select(WebformAttempt)
            .where(WebformAttempt.conversation_id.in_(conversation_ids))
            .order_by(WebformAttempt.created_at.asc(), WebformAttempt.id.asc())
        )
        attempts = list(result.scalars().all())

    success_attempts = [attempt for attempt in attempts if _status(attempt.status) in WEBFORM_SUCCESS_STATUSES]
    failure_attempts = [attempt for attempt in attempts if _status(attempt.status) in WEBFORM_FAILURE_STATUSES]
    pending_attempts = [attempt for attempt in attempts if _status(attempt.status) in WEBFORM_PENDING_STATUSES]
    policy_blocked = [attempt for attempt in attempts if _status(attempt.status) == "policy_blocked"]
    stuck_attempts = [
        attempt
        for attempt in pending_attempts
        if _is_older(attempt.created_at, now, WEBFORM_STUCK_AFTER)
    ]
    latest_failure = failure_attempts[-1] if failure_attempts else None
    latest_error_reason = None
    if latest_failure is not None:
        payload = latest_failure.result_json if isinstance(latest_failure.result_json, dict) else {}
        latest_error_reason = _safe_reason(payload.get("error") or payload.get("reason") or latest_failure.status)
    stuck_reasons = ["Website form attempt has been prepared or running too long."] if stuck_attempts else []
    return _channel(
        channel="webform",
        provider="playwright",
        configured=config.webform_configured,
        enabled=config.webform_enabled,
        last_attempt_at=_last([attempt.created_at for attempt in attempts]),
        last_success_at=_last([attempt.submitted_at or attempt.created_at for attempt in success_attempts]),
        last_failure_at=_last([attempt.created_at for attempt in failure_attempts]),
        recent_success_count=sum(1 for attempt in success_attempts if _recent(attempt.submitted_at or attempt.created_at, now)),
        recent_failure_count=sum(1 for attempt in failure_attempts if _recent(attempt.created_at, now)),
        pending_count=len(pending_attempts),
        blocked_count=len([attempt for attempt in attempts if _status(attempt.status) in {"blocked", "policy_blocked"}]),
        policy_blocked_count=len(policy_blocked),
        stuck_count=len(stuck_attempts),
        latest_error_reason=latest_error_reason,
        recommended_next_action=_recommended_action(
            channel="webform",
            configured=config.webform_configured,
            enabled=config.webform_enabled,
            stuck_count=len(stuck_attempts),
            policy_blocked_count=len(policy_blocked),
            pending_count=len(pending_attempts),
            recent_failure_count=sum(1 for attempt in failure_attempts if _recent(attempt.created_at, now)),
            latest_error_reason=latest_error_reason,
        ),
        stuck_reasons=stuck_reasons,
    )


async def _sms_health(
    db: AsyncSession,
    conversation_ids: list[int],
    config: ChannelRuntimeConfig,
    now: datetime,
) -> AutomationChannelHealthOut:
    if not conversation_ids:
        states: list[SmsBridgeState] = []
        bindings: list[MaskedNumberBinding] = []
    else:
        state_result = await db.execute(
            select(SmsBridgeState)
            .where(SmsBridgeState.conversation_id.in_(conversation_ids))
            .order_by(SmsBridgeState.updated_at.asc(), SmsBridgeState.id.asc())
        )
        states = list(state_result.scalars().all())
        binding_result = await db.execute(
            select(MaskedNumberBinding)
            .where(MaskedNumberBinding.conversation_id.in_(conversation_ids))
            .order_by(MaskedNumberBinding.allocated_at.asc(), MaskedNumberBinding.id.asc())
        )
        bindings = list(binding_result.scalars().all())

    pending_states = [
        state
        for state in states
        if _status(state.state) in SMS_PENDING_STATES and state.opt_out_at is None and state.handoff_completed_at is None
    ]
    success_states = [state for state in states if state.handoff_completed_at is not None or state.last_inbound_at is not None]
    blocked_states = [state for state in states if state.opt_out_at is not None or _status(state.state) in {"opted_out", "blocked"}]
    active_bindings = [binding for binding in bindings if _status(binding.status) == "active"]
    stuck_states = [
        state
        for state in pending_states
        if _is_older(_last([state.last_inbound_at, state.last_outbound_at, state.updated_at, state.created_at]), now, SMS_WAITING_STUCK_AFTER)
    ]
    latest_error_reason = "Dealer opted out of SMS bridge." if blocked_states else None
    stuck_reasons = ["SMS bridge has been waiting too long without handoff progress."] if stuck_states else []
    if active_bindings and not states:
        stuck_reasons.append("Masked number binding exists without a bridge state record.")
    return _channel(
        channel="sms",
        provider="twilio_sms",
        configured=config.sms_configured,
        enabled=config.sms_enabled,
        last_attempt_at=_last(
            [state.created_at for state in states]
            + [state.updated_at for state in states]
            + [binding.allocated_at for binding in bindings]
        ),
        last_success_at=_last([state.handoff_completed_at or state.last_inbound_at for state in success_states]),
        last_failure_at=_last([state.opt_out_at for state in blocked_states]),
        recent_success_count=sum(1 for state in success_states if _recent(state.handoff_completed_at or state.last_inbound_at, now)),
        recent_failure_count=sum(1 for state in blocked_states if _recent(state.opt_out_at, now)),
        pending_count=len(pending_states) + len(active_bindings),
        blocked_count=len(blocked_states) + len([binding for binding in bindings if _status(binding.status) in {"released", "blocked"}]),
        policy_blocked_count=0,
        stuck_count=len(stuck_states) + (1 if active_bindings and not states else 0),
        latest_error_reason=latest_error_reason,
        recommended_next_action=_recommended_action(
            channel="sms",
            configured=config.sms_configured,
            enabled=config.sms_enabled,
            stuck_count=len(stuck_states),
            policy_blocked_count=0,
            pending_count=len(pending_states) + len(active_bindings),
            recent_failure_count=sum(1 for state in blocked_states if _recent(state.opt_out_at, now)),
            latest_error_reason=latest_error_reason,
        ),
        stuck_reasons=stuck_reasons,
    )


async def _voice_health(
    db: AsyncSession,
    request_id: int | None,
    conversation_ids: list[int],
    config: ChannelRuntimeConfig,
    now: datetime,
) -> AutomationChannelHealthOut:
    query = select(VoiceCallAttempt).order_by(VoiceCallAttempt.created_at.asc(), VoiceCallAttempt.id.asc())
    if request_id is not None:
        query = query.where(VoiceCallAttempt.vehicle_request_id == request_id)
        if conversation_ids:
            query = query.where(
                (VoiceCallAttempt.conversation_id.is_(None)) | (VoiceCallAttempt.conversation_id.in_(conversation_ids))
            )
    result = await db.execute(query)
    attempts = list(result.scalars().all())

    success_attempts = [
        attempt
        for attempt in attempts
        if _status(attempt.status) in VOICE_SUCCESS_STATUSES or _status(attempt.call_result) in VOICE_SUCCESS_STATUSES
    ]
    failure_attempts = [
        attempt
        for attempt in attempts
        if _status(attempt.status) in VOICE_FAILURE_STATUSES or _status(attempt.call_result) in VOICE_FAILURE_STATUSES
    ]
    pending_attempts = [attempt for attempt in attempts if _status(attempt.status) in VOICE_PENDING_STATUSES and attempt.ended_at is None]
    policy_blocked = [
        attempt
        for attempt in attempts
        if _status(attempt.status) == "policy_blocked"
        or _status(attempt.call_result) == "policy_blocked"
        or bool((attempt.raw_event_json or {}).get("policy_blocked"))
    ]
    stuck_attempts = [
        attempt
        for attempt in pending_attempts
        if _is_older(attempt.started_at or attempt.created_at, now, VOICE_STUCK_AFTER)
    ]
    failure_groups: dict[tuple[int | None, str], int] = {}
    for attempt in failure_attempts:
        key = (attempt.dealer_id, attempt.provider or "voice")
        failure_groups[key] = failure_groups.get(key, 0) + 1
    repeated_failure_count = sum(1 for count in failure_groups.values() if count >= REPEATED_FAILURE_THRESHOLD)
    latest_failure = failure_attempts[-1] if failure_attempts else None
    latest_error_reason = None
    if latest_failure is not None:
        payload = latest_failure.structured_result_json if isinstance(latest_failure.structured_result_json, dict) else {}
        latest_error_reason = _safe_reason(
            payload.get("rejection_reason")
            or payload.get("invalid_contact_reason")
            or latest_failure.call_result
            or latest_failure.status
        )
    stuck_reasons = []
    if stuck_attempts:
        stuck_reasons.append("Voice attempt has been active too long.")
    if repeated_failure_count:
        stuck_reasons.append("Repeated voice failures for the same dealer need operator review.")
    return _channel(
        channel="voice",
        provider="twilio_voice",
        configured=config.voice_configured,
        enabled=config.voice_enabled,
        last_attempt_at=_last([attempt.started_at or attempt.created_at for attempt in attempts]),
        last_success_at=_last([attempt.ended_at or attempt.updated_at for attempt in success_attempts]),
        last_failure_at=_last([attempt.ended_at or attempt.updated_at or attempt.created_at for attempt in failure_attempts]),
        recent_success_count=sum(1 for attempt in success_attempts if _recent(attempt.ended_at or attempt.updated_at, now)),
        recent_failure_count=sum(1 for attempt in failure_attempts if _recent(attempt.ended_at or attempt.updated_at or attempt.created_at, now)),
        pending_count=len(pending_attempts),
        blocked_count=len([attempt for attempt in attempts if _status(attempt.status) in {"blocked", "policy_blocked"}]),
        policy_blocked_count=len(policy_blocked),
        stuck_count=len(stuck_attempts) + repeated_failure_count,
        latest_error_reason=latest_error_reason,
        recommended_next_action=_recommended_action(
            channel="voice",
            configured=config.voice_configured,
            enabled=config.voice_enabled,
            stuck_count=len(stuck_attempts) + repeated_failure_count,
            policy_blocked_count=len(policy_blocked),
            pending_count=len(pending_attempts),
            recent_failure_count=sum(1 for attempt in failure_attempts if _recent(attempt.ended_at or attempt.updated_at or attempt.created_at, now)),
            latest_error_reason=latest_error_reason,
        ),
        stuck_reasons=stuck_reasons,
    )


async def _contact_discovery_health(
    db: AsyncSession,
    request_id: int | None,
    config: ChannelRuntimeConfig,
    now: datetime,
) -> AutomationChannelHealthOut:
    query = select(ContactDiscoveryAttempt).order_by(ContactDiscoveryAttempt.started_at.asc(), ContactDiscoveryAttempt.id.asc())
    if request_id is not None:
        query = query.where(ContactDiscoveryAttempt.vehicle_request_id == request_id)
    result = await db.execute(query)
    attempts = list(result.scalars().all())

    success_attempts = [attempt for attempt in attempts if _status(attempt.status) in CONTACT_SUCCESS_STATUSES]
    failure_attempts = [attempt for attempt in attempts if _status(attempt.status) in CONTACT_FAILURE_STATUSES]
    pending_attempts = [attempt for attempt in attempts if _status(attempt.status) in CONTACT_PENDING_STATUSES]
    policy_blocked = [
        attempt
        for attempt in attempts
        if _status(attempt.status) == "policy_blocked"
        or _status(attempt.bootstrap_status) == "policy_blocked"
        or "policy" in _status(attempt.bootstrap_decision_reason)
    ]
    stuck_attempts = [
        attempt
        for attempt in pending_attempts
        if _is_older(attempt.started_at, now, CONTACT_DISCOVERY_STUCK_AFTER)
    ]
    latest_failure = failure_attempts[-1] if failure_attempts else None
    latest_error_reason = None
    if latest_failure is not None:
        latest_error_reason = _safe_reason(latest_failure.failure_reason or latest_failure.bootstrap_decision_reason or latest_failure.status)
    stuck_reasons = ["Contact discovery or live-chat attempt has been running too long."] if stuck_attempts else []
    return _channel(
        channel="contact_discovery",
        provider="browser_live_chat",
        configured=config.contact_discovery_configured,
        enabled=config.contact_discovery_enabled,
        last_attempt_at=_last([attempt.started_at for attempt in attempts]),
        last_success_at=_last([attempt.finished_at or attempt.started_at for attempt in success_attempts]),
        last_failure_at=_last([attempt.finished_at or attempt.started_at for attempt in failure_attempts]),
        recent_success_count=sum(1 for attempt in success_attempts if _recent(attempt.finished_at or attempt.started_at, now)),
        recent_failure_count=sum(1 for attempt in failure_attempts if _recent(attempt.finished_at or attempt.started_at, now)),
        pending_count=len(pending_attempts),
        blocked_count=len([attempt for attempt in attempts if _status(attempt.status) in {"blocked", "policy_blocked"}]),
        policy_blocked_count=len(policy_blocked),
        stuck_count=len(stuck_attempts),
        latest_error_reason=latest_error_reason,
        recommended_next_action=_recommended_action(
            channel="contact_discovery",
            configured=config.contact_discovery_configured,
            enabled=config.contact_discovery_enabled,
            stuck_count=len(stuck_attempts),
            policy_blocked_count=len(policy_blocked),
            pending_count=len(pending_attempts),
            recent_failure_count=sum(1 for attempt in failure_attempts if _recent(attempt.finished_at or attempt.started_at, now)),
            latest_error_reason=latest_error_reason,
        ),
        stuck_reasons=stuck_reasons,
    )
