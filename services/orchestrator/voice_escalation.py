from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.enums import ConversationChannel, ConversationState, MessageDirection, RequestStatus
from packages.core.time import utc_now
from packages.db.models import (
    ContactDiscoveryAttempt,
    Conversation,
    Dealer,
    DealerContactPoint,
    Message,
    Quote,
    VehicleRequest,
    VoiceCallAttempt,
)
from services.api.audit import record_audit_event
from services.messaging.templates import OUTBOUND_TEMPLATE_VERSION
from services.messaging.twilio_gateway import (
    send_outbound_voice_call,
    twilio_voice_enabled,
    twilio_voice_number,
    twilio_voice_outbound_configured,
)
from services.messaging.voice_agent import normalize_voice_phone, voice_business_hours_open, voice_cooldown_seconds
from services.orchestrator.execution_provider_manifest import (
    EXECUTION_PROVIDER_APPROVAL_APPROVED,
    get_execution_provider_manifest_entry,
)


logger = logging.getLogger("otdzen.voice_escalation")

VOICE_ESCALATION_REQUEST_STATUSES = (
    RequestStatus.SOURCING,
    RequestStatus.NO_DEALER_COVERAGE,
    RequestStatus.AWAITING_QUOTES,
    RequestStatus.QUOTE_PARSED,
    RequestStatus.QUOTE_VERIFIED,
    RequestStatus.AWAITING_RESPONSE,
    RequestStatus.LEADERBOARD_UPDATED,
)
VOICE_ACTIVE_STATUSES = {"created", "queued", "initiated", "ringing", "answered", "in-progress", "connecting"}
VOICE_COOLDOWN_RESULTS = {"busy", "no_answer", "no-answer"}


@dataclass(frozen=True)
class VoiceEscalationCandidate:
    vehicle_request: VehicleRequest
    dealer: Dealer
    contact_point: DealerContactPoint
    conversation: Conversation | None
    reason: str
    stale_since: datetime | None


def _env_flag(name: str, *, default: bool) -> bool:
    raw_value = os.getenv(name, "").strip().lower()
    if not raw_value:
        return default
    return raw_value in {"1", "true", "yes", "on"}


def _env_int(name: str, *, default: int, minimum: int) -> int:
    raw_value = os.getenv(name, "").strip()
    if not raw_value:
        return default
    try:
        return max(int(raw_value), minimum)
    except ValueError:
        return default


def voice_contact_escalation_enabled() -> bool:
    return _env_flag("OTDZEN_ENABLE_VOICE_CONTACT_ESCALATION", default=True)


def voice_contact_escalation_delay_seconds() -> int:
    return _env_int("OTDZEN_VOICE_ESCALATION_DELAY_SECONDS", default=900, minimum=60)


def voice_contact_escalation_loop_seconds() -> int:
    return _env_int("OTDZEN_VOICE_ESCALATION_LOOP_SECONDS", default=60, minimum=15)


def voice_contact_escalation_batch_size() -> int:
    return min(_env_int("OTDZEN_VOICE_ESCALATION_BATCH_SIZE", default=2, minimum=1), 10)


def voice_contact_escalation_max_attempts() -> int:
    return min(_env_int("OTDZEN_VOICE_ESCALATION_MAX_ATTEMPTS", default=1, minimum=1), 5)


def voice_contact_escalation_provider_approved() -> bool:
    entry = get_execution_provider_manifest_entry("voice")
    return bool(
        entry is not None
        and entry.approval_status == EXECUTION_PROVIDER_APPROVAL_APPROVED
        and entry.registration_approved
    )


def _dealer_voice_suppressed(dealer: Dealer) -> bool:
    return bool(getattr(dealer, "do_not_call", False) or getattr(dealer, "suppress_voice", False))


def _stale_enough(anchor: datetime | None, *, now: datetime, delay_seconds: int) -> bool:
    if anchor is None:
        return True
    return anchor <= now - timedelta(seconds=delay_seconds)


async def _conversation_has_dealer_response(db: AsyncSession, conversation: Conversation) -> bool:
    inbound_result = await db.execute(
        select(func.count(Message.id)).where(
            Message.conversation_id == conversation.id,
            Message.direction == MessageDirection.INBOUND,
        )
    )
    if int(inbound_result.scalar_one() or 0) > 0:
        return True

    quote_result = await db.execute(
        select(func.count(Quote.id)).where(Quote.conversation_id == conversation.id)
    )
    return int(quote_result.scalar_one() or 0) > 0


async def _best_phone_contact_point(db: AsyncSession, dealer_id: int) -> DealerContactPoint | None:
    result = await db.execute(
        select(DealerContactPoint)
        .where(
            DealerContactPoint.dealer_id == dealer_id,
            DealerContactPoint.channel == "sms",
            DealerContactPoint.is_active.is_(True),
            DealerContactPoint.contact_value.is_not(None),
        )
        .order_by(
            DealerContactPoint.last_verified_at.desc(),
            DealerContactPoint.score.desc(),
            DealerContactPoint.route_priority.asc(),
            DealerContactPoint.id.asc(),
        )
    )
    for point in result.scalars().all():
        if normalize_voice_phone(point.contact_value):
            return point
    return None


async def _existing_conversation(
    db: AsyncSession,
    *,
    request_id: int,
    dealer_id: int,
) -> Conversation | None:
    result = await db.execute(
        select(Conversation)
        .where(
            Conversation.vehicle_request_id == request_id,
            Conversation.dealer_id == dealer_id,
        )
        .order_by(Conversation.id.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def _ensure_voice_conversation(
    db: AsyncSession,
    *,
    vehicle_request: VehicleRequest,
    dealer: Dealer,
) -> Conversation:
    existing = await _existing_conversation(db, request_id=vehicle_request.id, dealer_id=dealer.id)
    if existing is not None:
        return existing

    subject = f"Contact acquisition: {vehicle_request.year_range} {vehicle_request.make} {vehicle_request.model}".strip()
    conversation = Conversation(
        buyer_id=vehicle_request.buyer_id,
        dealer_id=dealer.id,
        vehicle_request_id=vehicle_request.id,
        channel=ConversationChannel.VOICE,
        state=ConversationState.DRAFTING,
        subject_line=subject,
        thread_token=f"request-{vehicle_request.id}-dealer-{dealer.id}",
        external_thread_key=f"request-{vehicle_request.id}-dealer-{dealer.id}",
        dealer_email=(dealer.contact_email or "").strip().lower() or None,
        last_message_at=utc_now(),
        disclosure_version=OUTBOUND_TEMPLATE_VERSION,
        channel_strategy="voice_contact_acquisition",
    )
    db.add(conversation)
    await db.flush()
    return conversation


async def _voice_attempt_count(
    db: AsyncSession,
    *,
    request_id: int,
    dealer_id: int,
) -> int:
    result = await db.execute(
        select(func.count(VoiceCallAttempt.id)).where(
            VoiceCallAttempt.vehicle_request_id == request_id,
            VoiceCallAttempt.dealer_id == dealer_id,
        )
    )
    return int(result.scalar_one() or 0)


async def _latest_voice_attempt(
    db: AsyncSession,
    *,
    request_id: int,
    dealer_id: int,
) -> VoiceCallAttempt | None:
    result = await db.execute(
        select(VoiceCallAttempt)
        .where(
            VoiceCallAttempt.vehicle_request_id == request_id,
            VoiceCallAttempt.dealer_id == dealer_id,
        )
        .order_by(VoiceCallAttempt.created_at.desc(), VoiceCallAttempt.id.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


def _attempt_still_blocks(latest: VoiceCallAttempt | None, *, now: datetime) -> bool:
    if latest is None:
        return False
    status = (latest.status or "").strip().lower()
    result = (latest.call_result or "").strip().lower()
    if status in VOICE_ACTIVE_STATUSES:
        return True
    if status in VOICE_COOLDOWN_RESULTS or result in VOICE_COOLDOWN_RESULTS:
        created_at = latest.created_at
        return bool(created_at and created_at > now - timedelta(seconds=voice_cooldown_seconds()))
    return False


async def _candidate_is_allowed(
    db: AsyncSession,
    candidate: VoiceEscalationCandidate,
    *,
    now: datetime,
) -> bool:
    if _dealer_voice_suppressed(candidate.dealer):
        return False
    if await _voice_attempt_count(
        db,
        request_id=candidate.vehicle_request.id,
        dealer_id=candidate.dealer.id,
    ) >= voice_contact_escalation_max_attempts():
        return False
    latest = await _latest_voice_attempt(
        db,
        request_id=candidate.vehicle_request.id,
        dealer_id=candidate.dealer.id,
    )
    return not _attempt_still_blocks(latest, now=now)


async def load_voice_contact_escalation_candidates(
    db: AsyncSession,
    *,
    max_candidates: int,
    now: datetime | None = None,
) -> list[VoiceEscalationCandidate]:
    if max_candidates <= 0:
        return []

    current_time = now or utc_now()
    delay_seconds = voice_contact_escalation_delay_seconds()
    candidates: list[VoiceEscalationCandidate] = []
    seen: set[tuple[int, int]] = set()

    conversation_result = await db.execute(
        select(Conversation, VehicleRequest, Dealer)
        .join(VehicleRequest, VehicleRequest.id == Conversation.vehicle_request_id)
        .join(Dealer, Dealer.id == Conversation.dealer_id)
        .where(
            VehicleRequest.status.in_(VOICE_ESCALATION_REQUEST_STATUSES),
            Dealer.active.is_(True),
        )
        .order_by(Conversation.id.asc())
    )
    for conversation, vehicle_request, dealer in conversation_result.all():
        if len(candidates) >= max_candidates:
            break
        key = (vehicle_request.id, dealer.id)
        if key in seen:
            continue
        seen.add(key)
        anchor = conversation.last_message_at or vehicle_request.created_at
        if not _stale_enough(anchor, now=current_time, delay_seconds=delay_seconds):
            continue
        if await _conversation_has_dealer_response(db, conversation):
            continue
        contact_point = await _best_phone_contact_point(db, dealer.id)
        if contact_point is None:
            continue
        candidate = VoiceEscalationCandidate(
            vehicle_request=vehicle_request,
            dealer=dealer,
            contact_point=contact_point,
            conversation=conversation,
            reason="quiet_thread_phone_contact_available",
            stale_since=anchor,
        )
        if await _candidate_is_allowed(db, candidate, now=current_time):
            candidates.append(candidate)

    if len(candidates) >= max_candidates:
        return candidates

    discovery_result = await db.execute(
        select(ContactDiscoveryAttempt, VehicleRequest, Dealer, DealerContactPoint)
        .join(VehicleRequest, VehicleRequest.id == ContactDiscoveryAttempt.vehicle_request_id)
        .join(Dealer, Dealer.id == ContactDiscoveryAttempt.dealer_id)
        .join(DealerContactPoint, DealerContactPoint.id == ContactDiscoveryAttempt.contact_point_id)
        .where(
            VehicleRequest.status.in_(VOICE_ESCALATION_REQUEST_STATUSES),
            Dealer.active.is_(True),
            DealerContactPoint.channel == "sms",
            DealerContactPoint.is_active.is_(True),
            DealerContactPoint.contact_value.is_not(None),
        )
        .order_by(ContactDiscoveryAttempt.finished_at.asc(), ContactDiscoveryAttempt.id.asc())
    )
    for attempt, vehicle_request, dealer, contact_point in discovery_result.all():
        if len(candidates) >= max_candidates:
            break
        key = (vehicle_request.id, dealer.id)
        if key in seen:
            continue
        seen.add(key)
        existing = await _existing_conversation(db, request_id=vehicle_request.id, dealer_id=dealer.id)
        if existing is not None:
            continue
        anchor = attempt.finished_at or contact_point.created_at or vehicle_request.created_at
        if not _stale_enough(anchor, now=current_time, delay_seconds=delay_seconds):
            continue
        if not normalize_voice_phone(contact_point.contact_value):
            continue
        candidate = VoiceEscalationCandidate(
            vehicle_request=vehicle_request,
            dealer=dealer,
            contact_point=contact_point,
            conversation=None,
            reason="phone_captured_without_bootstrap",
            stale_since=anchor,
        )
        if await _candidate_is_allowed(db, candidate, now=current_time):
            candidates.append(candidate)

    return candidates


async def start_voice_contact_escalation_call(
    db: AsyncSession,
    *,
    candidate: VoiceEscalationCandidate,
) -> VoiceCallAttempt:
    if not voice_contact_escalation_provider_approved():
        raise RuntimeError("Voice contact escalation provider is not approved")

    target_phone = normalize_voice_phone(candidate.contact_point.contact_value)
    if target_phone is None:
        raise ValueError("Candidate phone contact is not voice-callable")

    conversation = candidate.conversation or await _ensure_voice_conversation(
        db,
        vehicle_request=candidate.vehicle_request,
        dealer=candidate.dealer,
    )
    attempt_number = await _voice_attempt_count(
        db,
        request_id=candidate.vehicle_request.id,
        dealer_id=candidate.dealer.id,
    ) + 1
    from_phone = normalize_voice_phone(twilio_voice_number()) or twilio_voice_number()
    attempt = VoiceCallAttempt(
        conversation_id=conversation.id,
        dealer_id=candidate.dealer.id,
        vehicle_request_id=candidate.vehicle_request.id,
        target_phone=target_phone,
        from_phone=from_phone,
        direction="outbound",
        provider="twilio_voice",
        status="created",
        attempt_number=attempt_number,
        purpose="contact_acquisition",
        raw_event_json={
            "created_by": "voice_contact_escalation",
            "escalation_reason": candidate.reason,
            "contact_point_id": candidate.contact_point.id,
            "stale_since": candidate.stale_since.isoformat() if candidate.stale_since else None,
        },
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    db.add(attempt)
    await db.flush()

    try:
        call_result = send_outbound_voice_call(to_number=target_phone, attempt_id=attempt.id)
    except Exception as exc:
        attempt.status = "failed"
        attempt.call_result = "failed"
        attempt.summary = str(exc)[:500]
        attempt.raw_event_json = {
            **(attempt.raw_event_json or {}),
            "twilio_error": str(exc),
        }
        await record_audit_event(
            db,
            actor_type="system",
            actor_id="voice_contact_escalation",
            event_type="voice_contact_escalation.create_failed",
            entity_type="voice_call_attempt",
            entity_id=str(attempt.id),
            payload={
                "conversation_id": conversation.id,
                "dealer_id": candidate.dealer.id,
                "vehicle_request_id": candidate.vehicle_request.id,
                "target_phone": target_phone,
                "error": str(exc),
            },
        )
        raise

    attempt.twilio_call_sid = call_result.provider_call_id or None
    attempt.status = str(call_result.response_payload.get("status") or "queued").strip().lower() or "queued"
    attempt.started_at = utc_now()
    attempt.raw_event_json = {
        **(attempt.raw_event_json or {}),
        "twilio_request": call_result.request_payload,
        "twilio_response": call_result.response_payload,
    }
    await record_audit_event(
        db,
        actor_type="system",
        actor_id="voice_contact_escalation",
        event_type="voice_contact_escalation.started",
        entity_type="voice_call_attempt",
        entity_id=str(attempt.id),
        payload={
            "conversation_id": conversation.id,
            "dealer_id": candidate.dealer.id,
            "vehicle_request_id": candidate.vehicle_request.id,
            "target_phone": target_phone,
            "from_phone": from_phone,
            "twilio_call_sid": attempt.twilio_call_sid,
            "reason": candidate.reason,
        },
    )
    return attempt


async def run_voice_contact_escalation_iteration(
    db: AsyncSession,
    *,
    max_runs: int | None = None,
) -> dict[str, Any]:
    if not voice_contact_escalation_enabled():
        return {"queued_candidates": 0, "calls_started": 0, "failures": 0, "skipped_reason": "disabled"}
    if not twilio_voice_enabled() or not twilio_voice_outbound_configured():
        return {"queued_candidates": 0, "calls_started": 0, "failures": 0, "skipped_reason": "voice_not_configured"}
    if not voice_contact_escalation_provider_approved():
        return {"queued_candidates": 0, "calls_started": 0, "failures": 0, "skipped_reason": "voice_provider_not_approved"}
    if not voice_business_hours_open():
        return {"queued_candidates": 0, "calls_started": 0, "failures": 0, "skipped_reason": "outside_business_hours"}

    candidates = await load_voice_contact_escalation_candidates(
        db,
        max_candidates=max_runs or voice_contact_escalation_batch_size(),
    )
    calls_started = 0
    failures = 0
    for candidate in candidates:
        try:
            await start_voice_contact_escalation_call(db, candidate=candidate)
            calls_started += 1
            await db.commit()
        except Exception:
            failures += 1
            logger.exception(
                "Automatic voice contact escalation failed for request %s dealer %s",
                candidate.vehicle_request.id,
                candidate.dealer.id,
            )
            await db.commit()

    return {
        "queued_candidates": len(candidates),
        "calls_started": calls_started,
        "failures": failures,
    }
