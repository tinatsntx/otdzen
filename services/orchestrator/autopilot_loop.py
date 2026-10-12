from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import re

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.enums import (
    ActorType,
    ConversationState,
    GateStatus,
    GateType,
    MessageDirection,
    QuoteStatus,
)
from packages.core.time import utc_now
from packages.db.models import (
    ApprovalGate,
    AuditEvent,
    AutopilotApprovalDigest,
    AutopilotDealerTarget,
    AutopilotDispatch,
    AutopilotNegotiationTouch,
    AutopilotOutreachRun,
    AutopilotTargetEnvelope,
    AutopilotTargetEnvelopeSet,
    Conversation,
    Dealer,
    DealerEventTag,
    DealerSuppression,
    Message,
    ProductEvent,
    Quote,
    VehicleRequest,
)
from services.messaging.dealer_tags import (
    dealer_tag_definition,
    render_dealer_tag_follow_up,
)
from services.messaging.buyer_notifications import (
    enqueue_pending_approval_notification,
)
from services.orchestrator.autopilot_dispatch_executor import (
    AUTOPILOT_MAX_TOTAL_TOUCHES_PER_DEALER,
    AutopilotDispatchBlocked,
    StubEmailTransport,
    autopilot_business_hours_open,
    execute_autopilot_stub_dispatch,
)
from services.orchestrator.counter import build_counter_reply_plan
from services.policy.middleware import policy_service
from services.orchestrator.live_execution_providers import AutopilotExecutionTransport
from services.orchestrator.autopilot_dispatch_executor import execute_autopilot_dispatch


AUTOPILOT_FOLLOW_UP_AFTER = timedelta(hours=48)
AUTOPILOT_LOOP_ACTIVE_RUN_STATUSES = frozenset({"sent", "partially_sent"})
AUTOPILOT_TERMINAL_TARGET_OUTCOMES = frozenset(
    {
        "target_met",
        "dealer_refused",
        "dealer_opted_out",
        "max_touches",
        "suppressed",
        "failed",
        "cancelled",
    }
)
_OPT_OUT_PATTERN = re.compile(
    r"\b(?:unsubscribe|remove\s+me|opt\s+out|no\s+more\s+emails?|"
    r"stop\s+(?:emailing|contacting)|do\s+not\s+contact)\b",
    re.IGNORECASE,
)
_REFUSAL_PATTERN = re.compile(
    r"\b(?:we\s+will\s+pass|not\s+interested|will\s+not\s+provide|"
    r"cannot\s+provide|decline\s+this\s+request)\b",
    re.IGNORECASE,
)
_ACCEPTANCE_PATTERN = re.compile(
    r"\b(?:accept(?:ed)?|agreed?|deal|works\s+for\s+us)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class AutopilotLoopIterationResult:
    runs_seen: int = 0
    touches_scheduled: int = 0
    touches_sent: int = 0
    approval_gates_created: int = 0
    targets_terminal: int = 0
    deferred_outside_business_hours: int = 0
    blocked: int = 0


@dataclass(frozen=True)
class _SendWork:
    touch_id: int
    run_id: int
    envelope_id: int
    touch_kind: str
    touch_sequence: int
    subject: str
    body_text: str
    source_message_id: int | None
    source_quote_id: int | None
    proposed_otd: float | None
    dealer_state: str | None


def _status(value: object) -> str:
    if hasattr(value, "value"):
        return str(getattr(value, "value")).strip().lower()
    return str(value or "").strip().lower()


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _request_label(request: VehicleRequest) -> str:
    parts = [request.year_range, request.make, request.model]
    return " ".join(str(part).strip() for part in parts if part).strip()


def _event(
    db: AsyncSession,
    *,
    run: AutopilotOutreachRun,
    event_name: str,
    entity_type: str,
    entity_id: int,
    properties: dict[str, object],
) -> None:
    safe_properties = {
        **properties,
        "outreach_run_id": run.id,
        "raw_contact_included": False,
        "raw_message_included": False,
    }
    db.add(
        AuditEvent(
            actor_type=ActorType.SYSTEM,
            actor_id="autopilot_loop",
            buyer_id=run.buyer_id,
            event_type=event_name,
            entity_type=entity_type,
            entity_id=str(entity_id),
            payload_json=safe_properties,
        )
    )
    db.add(
        ProductEvent(
            event_name=event_name.replace(".", "_"),
            actor_type="system",
            buyer_id=run.buyer_id,
            vehicle_request_id=run.vehicle_request_id,
            entity_type=entity_type,
            entity_id=str(entity_id),
            source="autopilot_loop",
            properties_json=safe_properties,
        )
    )


async def _target_envelope(
    db: AsyncSession,
    *,
    run_id: int,
    target_id: int,
) -> AutopilotTargetEnvelope | None:
    result = await db.execute(
        select(AutopilotTargetEnvelope)
        .join(
            AutopilotTargetEnvelopeSet,
            AutopilotTargetEnvelopeSet.id
            == AutopilotTargetEnvelope.envelope_set_id,
        )
        .where(
            AutopilotTargetEnvelopeSet.outreach_run_id == run_id,
            AutopilotTargetEnvelope.target_id == target_id,
            AutopilotTargetEnvelope.status == "prepared",
        )
        .with_for_update()
        .limit(1)
    )
    return result.scalar_one_or_none()


async def _sent_count(
    db: AsyncSession,
    *,
    run_id: int,
    envelope_id: int,
) -> int:
    result = await db.execute(
        select(func.count(AutopilotDispatch.id)).where(
            AutopilotDispatch.outreach_run_id == run_id,
            AutopilotDispatch.target_envelope_id == envelope_id,
            AutopilotDispatch.status == "sent",
        )
    )
    return int(result.scalar_one())


async def _approval_digest_id(
    db: AsyncSession,
    run: AutopilotOutreachRun,
) -> int:
    result = await db.execute(
        select(AutopilotApprovalDigest.id).where(
            AutopilotApprovalDigest.approval_gate_id == run.approval_gate_id
        )
    )
    digest_id = result.scalar_one_or_none()
    if digest_id is None:
        raise AutopilotDispatchBlocked("approval_digest_missing")
    return int(digest_id)


async def _schedule_touch(
    db: AsyncSession,
    *,
    run: AutopilotOutreachRun,
    target: AutopilotDealerTarget,
    envelope: AutopilotTargetEnvelope,
    conversation: Conversation,
    touch_sequence: int,
    due_at: datetime,
) -> tuple[AutopilotNegotiationTouch, bool]:
    existing_result = await db.execute(
        select(AutopilotNegotiationTouch)
        .where(
            AutopilotNegotiationTouch.outreach_run_id == run.id,
            AutopilotNegotiationTouch.target_envelope_id == envelope.id,
            AutopilotNegotiationTouch.touch_sequence == touch_sequence,
        )
        .with_for_update()
    )
    existing = existing_result.scalar_one_or_none()
    if existing is not None:
        return existing, False
    touch = AutopilotNegotiationTouch(
        buyer_id=run.buyer_id,
        vehicle_request_id=run.vehicle_request_id,
        outreach_run_id=run.id,
        target_envelope_id=envelope.id,
        target_id=target.id,
        dealer_id=target.dealer_id,
        conversation_id=conversation.id,
        approval_digest_id=await _approval_digest_id(db, run),
        touch_kind="follow_up",
        touch_sequence=touch_sequence,
        status="scheduled",
        idempotency_key=(
            f"autopilot_touch:{run.id}:{envelope.id}:{touch_sequence}"
        ),
        due_at=due_at,
        scheduled_at=utc_now(),
    )
    db.add(touch)
    await db.flush()
    _event(
        db,
        run=run,
        event_name="autopilot.loop.touch_scheduled",
        entity_type="autopilot_negotiation_touch",
        entity_id=touch.id,
        properties={
            "target_id": target.id,
            "touch_sequence": touch_sequence,
            "touch_kind": "follow_up",
        },
    )
    return touch, True


async def _latest_unhandled_inbound(
    db: AsyncSession,
    *,
    run_id: int,
    target_id: int,
    conversation_id: int,
) -> Message | None:
    handled = select(AutopilotNegotiationTouch.source_message_id).where(
        AutopilotNegotiationTouch.source_message_id.is_not(None)
    )
    result = await db.execute(
        select(Message)
        .where(
            Message.conversation_id == conversation_id,
            Message.direction == MessageDirection.INBOUND,
            Message.autopilot_outreach_run_id == run_id,
            Message.autopilot_dealer_target_id == target_id,
            Message.id.not_in(handled),
        )
        .order_by(Message.received_at.asc(), Message.id.asc())
        .with_for_update()
    )
    messages = list(result.scalars())
    # A deferred quote must never hide a later opt-out or approval request.
    for message in messages:
        if _OPT_OUT_PATTERN.search(message.body_text or ""):
            return message
    for message in messages:
        decision = await policy_service.evaluate_outbound_message(
            subject=message.subject or "Dealer-requested next step", body=message.body_text or "", channel="email"
        )
        if decision.gate_required:
            return message
    return messages[0] if messages else None


async def _quote_for_message(
    db: AsyncSession,
    *,
    message: Message,
    run_id: int,
    target_id: int,
) -> Quote | None:
    result = await db.execute(
        select(Quote)
        .where(
            Quote.source_message_id == message.id,
            Quote.autopilot_outreach_run_id == run_id,
            Quote.autopilot_dealer_target_id == target_id,
            Quote.status == QuoteStatus.VERIFIED,
        )
        .order_by(Quote.id.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def _tag_for_message(
    db: AsyncSession,
    *,
    message_id: int,
) -> str | None:
    result = await db.execute(
        select(DealerEventTag.tag)
        .where(DealerEventTag.message_id == message_id)
        .order_by(DealerEventTag.confidence.desc(), DealerEventTag.id.asc())
    )
    for tag in result.scalars().all():
        definition = dealer_tag_definition(tag)
        if (
            definition is not None
            and definition.email_applicability == "primary"
            and definition.category
            not in {"metadata", "tone", "voice_only", "noop"}
        ):
            return tag
    return None


async def _terminalize(
    db: AsyncSession,
    *,
    run: AutopilotOutreachRun,
    target: AutopilotDealerTarget,
    conversation: Conversation,
    touch: AutopilotNegotiationTouch | None,
    outcome: str,
    now: datetime,
) -> None:
    if target.outcome_status in AUTOPILOT_TERMINAL_TARGET_OUTCOMES:
        return
    target.outcome_status = outcome
    target.metadata_json = {
        **dict(target.metadata_json or {}),
        "autopilot_terminal_at": now.isoformat(),
        "autopilot_terminal_reason": outcome,
    }
    conversation.state = ConversationState.CLOSED
    if touch is not None and touch.status not in {"sent", "approval_required"}:
        touch.status = "skipped"
        touch.terminal_reason_code = outcome
        touch.skipped_at = now
    _event(
        db,
        run=run,
        event_name="autopilot.loop.target_terminal",
        entity_type="autopilot_dealer_target",
        entity_id=target.id,
        properties={"outcome": outcome},
    )


async def _create_sensitive_gate(
    db: AsyncSession,
    *,
    run: AutopilotOutreachRun,
    target: AutopilotDealerTarget,
    conversation: Conversation,
    inbound: Message,
    touch: AutopilotNegotiationTouch,
    gate_type: GateType,
    now: datetime,
) -> ApprovalGate:
    existing_result = await db.execute(
        select(ApprovalGate).where(
            ApprovalGate.buyer_id == run.buyer_id,
            ApprovalGate.vehicle_request_id == run.vehicle_request_id,
            ApprovalGate.conversation_id == conversation.id,
            ApprovalGate.message_id == inbound.id,
            ApprovalGate.status == GateStatus.PENDING,
        )
    )
    gate = existing_result.scalar_one_or_none()
    if gate is None:
        body_digest = _sha256_text(inbound.body_text or "")
        # Stripe Identity (ID+selfie) is re-anchored from the outreach gate to
        # these high-risk handoff steps: an approved deposit, credit, contract,
        # or identity-release action cannot execute until verification passes.
        identity_metadata: dict[str, Any] = {}
        if gate_type in {
            GateType.IDENTITY_RELEASE,
            GateType.DEPOSIT,
            GateType.CREDIT_APP,
            GateType.CONTRACT,
        }:
            from services.identity.stripe_identity import (
                get_identity_verification,
                identity_gate_summary,
            )
            identity_record = await get_identity_verification(
                db,
                buyer_id=run.buyer_id,
                vehicle_request_id=run.vehicle_request_id,
            )
            gate_summary = identity_gate_summary(identity_record)
            identity_metadata = {
                "identity_verification_required": True,
                "identity_release_allowed": gate_summary["identity_release_allowed"],
                "high_risk_blocked_reasons": gate_summary["high_risk_blocked_reasons"],
            }
        gate = ApprovalGate(
            buyer_id=run.buyer_id,
            vehicle_request_id=run.vehicle_request_id,
            conversation_id=conversation.id,
            message_id=inbound.id,
            gate_type=gate_type,
            summary="Buyer approval required for dealer-requested next step",
            metadata_json={
                "kind": "autopilot_negotiation_action",
                "outreach_run_id": run.id,
                "target_id": target.id,
                "negotiation_touch_id": touch.id,
                "source_message_id": inbound.id,
                "source_message_sha256": body_digest,
                "approval_digest_id": touch.approval_digest_id,
                "raw_message_included": False,
                **identity_metadata,
            },
            status=GateStatus.PENDING,
        )
        db.add(gate)
        await db.flush()
        await enqueue_pending_approval_notification(
            db,
            approval_gate=gate,
        )
        _event(
            db,
            run=run,
            event_name="autopilot.loop.approval_required",
            entity_type="approval_gate",
            entity_id=gate.id,
            properties={
                "target_id": target.id,
                "gate_type": gate_type.value,
                "source_message_sha256": body_digest,
            },
        )
    touch.status = "approval_required"
    touch.approval_gate_id = gate.id
    touch.source_message_id = inbound.id
    touch.terminal_reason_code = "buyer_approval_required"
    conversation.state = ConversationState.AWAITING_BUYER
    target.outcome_status = "approval_pending"
    run.negotiation_status = "awaiting_buyer"
    run.next_action_at = None
    return gate


async def _refresh_run_lifecycle(
    db: AsyncSession,
    *,
    run: AutopilotOutreachRun,
    now: datetime,
) -> None:
    target_result = await db.execute(
        select(AutopilotDealerTarget)
        .join(
            AutopilotTargetEnvelope,
            AutopilotTargetEnvelope.target_id == AutopilotDealerTarget.id,
        )
        .join(
            AutopilotTargetEnvelopeSet,
            AutopilotTargetEnvelopeSet.id
            == AutopilotTargetEnvelope.envelope_set_id,
        )
        .where(AutopilotTargetEnvelopeSet.outreach_run_id == run.id)
    )
    targets = list(target_result.scalars().unique().all())
    if any(target.outcome_status == "approval_pending" for target in targets):
        run.negotiation_status = "awaiting_buyer"
        run.next_action_at = None
        return
    if targets and all(
        target.outcome_status in AUTOPILOT_TERMINAL_TARGET_OUTCOMES
        for target in targets
    ):
        run.negotiation_status = "completed"
        run.negotiation_completed_at = now
        run.next_action_at = None
        return
    due_result = await db.execute(
        select(func.min(AutopilotNegotiationTouch.due_at)).where(
            AutopilotNegotiationTouch.outreach_run_id == run.id,
            AutopilotNegotiationTouch.status == "scheduled",
        )
    )
    run.negotiation_status = "active"
    run.next_action_at = due_result.scalar_one_or_none()


async def _prepare_target_work(
    db: AsyncSession,
    *,
    run: AutopilotOutreachRun,
    target: AutopilotDealerTarget,
    envelope: AutopilotTargetEnvelope,
    kickoff: AutopilotDispatch,
    conversation: Conversation,
    now: datetime,
) -> tuple[_SendWork | None, int, int, int]:
    """Return send work plus scheduled/gate/terminal deltas."""

    from services.pilot.worker import pilot_target_may_progress
    pilot_send_allowed = await pilot_target_may_progress(db, run, target, now)

    if target.outcome_status in AUTOPILOT_TERMINAL_TARGET_OUTCOMES:
        return None, 0, 0, 0
    if run.cancelled_at is not None:
        await _terminalize(
            db,
            run=run,
            target=target,
            conversation=conversation,
            touch=None,
            outcome="cancelled",
            now=now,
        )
        return None, 0, 0, 1

    sent_count = await _sent_count(
        db,
        run_id=run.id,
        envelope_id=envelope.id,
    )
    next_sequence = sent_count
    latest_sent_result = await db.execute(
        select(AutopilotDispatch)
        .where(
            AutopilotDispatch.outreach_run_id == run.id,
            AutopilotDispatch.target_envelope_id == envelope.id,
            AutopilotDispatch.status == "sent",
        )
        .order_by(AutopilotDispatch.touch_sequence.desc())
        .limit(1)
    )
    latest_sent = latest_sent_result.scalar_one_or_none() or kickoff
    due_at = (latest_sent.sent_at or now) + AUTOPILOT_FOLLOW_UP_AFTER
    touch, scheduled = await _schedule_touch(
        db,
        run=run,
        target=target,
        envelope=envelope,
        conversation=conversation,
        touch_sequence=next_sequence,
        due_at=due_at,
    )
    if target.outcome_status in {"not_started", "outreach_sent"}:
        target.outcome_status = "awaiting_reply"
    inbound = await _latest_unhandled_inbound(
        db,
        run_id=run.id,
        target_id=target.id,
        conversation_id=conversation.id,
    )
    if inbound is not None:
        target.first_response_message_id = (
            target.first_response_message_id or inbound.id
        )
        target.first_response_at = (
            target.first_response_at or inbound.received_at or now
        )
        touch.source_message_id = inbound.id
        body = inbound.body_text or ""
        if _OPT_OUT_PATTERN.search(body):
            contact_hash = _sha256_text(
                str(inbound.from_address or inbound.external_from or "")
                .strip()
                .lower()
            )
            suppression_key = _sha256_text(
                f"autopilot_opt_out:{run.buyer_id}:{target.dealer_id}:"
                f"{contact_hash}"
            )
            existing_suppression = await db.execute(
                select(DealerSuppression.id).where(
                    DealerSuppression.suppression_key == suppression_key
                )
            )
            if existing_suppression.scalar_one_or_none() is None:
                db.add(
                    DealerSuppression(
                        suppression_key=suppression_key,
                        scope="global",
                        buyer_id=None,
                        dealer_id=target.dealer_id,
                        contact_hash=contact_hash,
                        hash_algorithm="sha256",
                        channel="email",
                        reason_code="dealer_opt_out",
                        source="autopilot_inbound",
                        redacted_evidence_json={
                            "source_message_id": inbound.id,
                            "contact_sha256": contact_hash,
                            "raw_contact_included": False,
                            "raw_message_included": False,
                        },
                        active=True,
                        starts_at=now,
                    )
                )
            await _terminalize(
                db,
                run=run,
                target=target,
                conversation=conversation,
                touch=touch,
                outcome="dealer_opted_out",
                now=now,
            )
            return None, int(scheduled), 0, 1
        if _REFUSAL_PATTERN.search(body):
            await _terminalize(
                db,
                run=run,
                target=target,
                conversation=conversation,
                touch=touch,
                outcome="dealer_refused",
                now=now,
            )
            return None, int(scheduled), 0, 1

        fresh_action_policy = await policy_service.evaluate_outbound_message(
            subject=inbound.subject or "Dealer-requested next step",
            body=body,
            channel="email",
        )
        gate_type_raw = fresh_action_policy.gate_required
        prior_counter_result = await db.execute(
            select(AutopilotDispatch.id).where(
                AutopilotDispatch.outreach_run_id == run.id,
                AutopilotDispatch.target_envelope_id == envelope.id,
                AutopilotDispatch.touch_kind == "counter",
                AutopilotDispatch.status == "sent",
            ).limit(1)
        )
        prior_counter = prior_counter_result.scalar_one_or_none() is not None
        if gate_type_raw or (
            prior_counter and _ACCEPTANCE_PATTERN.search(body)
        ):
            from services.pilot.worker import pilot_payment_allows_progress
            if not await pilot_payment_allows_progress(db, run):
                touch.source_message_id = None
                return None, int(scheduled), 0, 0
            try:
                gate_type = GateType(gate_type_raw or GateType.CONTRACT.value)
            except ValueError:
                gate_type = GateType.OTHER
            await _create_sensitive_gate(
                db,
                run=run,
                target=target,
                conversation=conversation,
                inbound=inbound,
                touch=touch,
                gate_type=gate_type,
                now=now,
            )
            return None, int(scheduled), 1, 0

        if not pilot_send_allowed:
            # Still process opt-outs and sensitive requests immediately, but
            # leave routine quote work available for the coordinated round.
            touch.source_message_id = None
            return None, int(scheduled), 0, 0

        quote = await _quote_for_message(
            db,
            message=inbound,
            run_id=run.id,
            target_id=target.id,
        )
        from packages.db.models import PilotEngagement
        pilot = (await db.execute(select(PilotEngagement).where(
            PilotEngagement.activation_request_id == run.activation_request_id
        ))).scalar_one_or_none()
        if pilot:
            from services.pilot.evidence import quote_evidence, usable_offers
            offers = usable_offers(await quote_evidence(db, pilot, now=now))
            best = next((offer for offer in offers if offer["dealer_id"] == target.dealer_id), None)
            quote = await db.get(Quote, best["quote_id"]) if best else None
            if pilot.status == "countering" and quote is None:
                touch.source_message_id = None
                return None, int(scheduled), 0, 0
        request = await db.get(VehicleRequest, run.vehicle_request_id)
        if request is None:
            raise AutopilotDispatchBlocked("vehicle_request_missing")
        if quote is not None:
            target.first_quote_id = target.first_quote_id or quote.id
            target.first_quote_at = target.first_quote_at or quote.created_at
            approved_target = float(request.target_otd)
            evaluated = float(quote.out_the_door_total or 0)
            if evaluated <= approved_target:
                touch.source_quote_id = quote.id
                await _terminalize(
                    db,
                    run=run,
                    target=target,
                    conversation=conversation,
                    touch=touch,
                    outcome="target_met",
                    now=now,
                )
                return None, int(scheduled), 0, 1
            plan = await build_counter_reply_plan(
                quote,
                request,
                conversation,
                db,
                counter_otd=approved_target,
            )
            if plan.proposed_otd is None:
                raise AutopilotDispatchBlocked("counter_plan_missing_amount")
            touch.touch_kind = "counter"
            touch.source_quote_id = quote.id
            touch.due_at = now
            touch.status = "claimed"
            touch.claimed_at = now
            touch.attempt_count += 1
            touch.composed_payload_digest = _sha256_text(
                f"{plan.rendered_template.subject}\n"
                f"{plan.rendered_template.body_text}"
            )
            dealer = await db.get(Dealer, target.dealer_id)
            return (
                _SendWork(
                    touch_id=touch.id,
                    run_id=run.id,
                    envelope_id=envelope.id,
                    touch_kind="counter",
                    touch_sequence=touch.touch_sequence,
                    subject=plan.rendered_template.subject,
                    body_text=plan.rendered_template.body_text,
                    source_message_id=inbound.id,
                    source_quote_id=quote.id,
                    proposed_otd=plan.proposed_otd,
                    dealer_state=dealer.state if dealer is not None else None,
                ),
                int(scheduled),
                0,
                0,
            )

        tag = await _tag_for_message(db, message_id=inbound.id)
        if tag == "abrupt_refusal_or_thread_drop":
            await _terminalize(
                db,
                run=run,
                target=target,
                conversation=conversation,
                touch=touch,
                outcome="dealer_refused",
                now=now,
            )
            return None, int(scheduled), 0, 1
        if tag:
            rendered = render_dealer_tag_follow_up(
                tag,
                request_label=_request_label(request),
                buyer_state=request.purchase_state,
                raw_text=body,
                thread_subject=conversation.subject_line,
            )
            touch.touch_kind = "tag_reply"
            touch.due_at = now
            touch.status = "claimed"
            touch.claimed_at = now
            touch.attempt_count += 1
            touch.composed_payload_digest = _sha256_text(
                f"{rendered.subject}\n{rendered.body_text}"
            )
            dealer = await db.get(Dealer, target.dealer_id)
            return (
                _SendWork(
                    touch_id=touch.id,
                    run_id=run.id,
                    envelope_id=envelope.id,
                    touch_kind="tag_reply",
                    touch_sequence=touch.touch_sequence,
                    subject=rendered.subject,
                    body_text=rendered.body_text,
                    source_message_id=inbound.id,
                    source_quote_id=None,
                    proposed_otd=None,
                    dealer_state=dealer.state if dealer is not None else None,
                ),
                int(scheduled),
                0,
                0,
            )
        touch.status = "skipped"
        touch.terminal_reason_code = "unclassified_inbound"
        touch.skipped_at = now
        conversation.state = ConversationState.AWAITING_BUYER
        target.outcome_status = "approval_pending"
        run.negotiation_status = "awaiting_buyer"
        return None, int(scheduled), 0, 0

    if not pilot_send_allowed or now < touch.due_at:
        return None, int(scheduled), 0, 0
    if sent_count >= AUTOPILOT_MAX_TOTAL_TOUCHES_PER_DEALER:
        await _terminalize(
            db,
            run=run,
            target=target,
            conversation=conversation,
            touch=touch,
            outcome="max_touches",
            now=now,
        )
        return None, int(scheduled), 0, 1

    request = await db.get(VehicleRequest, run.vehicle_request_id)
    if request is None:
        raise AutopilotDispatchBlocked("vehicle_request_missing")
    rendered = render_dealer_tag_follow_up(
        "dealer_no_response",
        request_label=_request_label(request),
        buyer_state=request.purchase_state,
        raw_text="",
        thread_subject=conversation.subject_line,
    )
    touch.status = "claimed"
    touch.claimed_at = now
    touch.attempt_count += 1
    touch.composed_payload_digest = _sha256_text(
        f"{rendered.subject}\n{rendered.body_text}"
    )
    dealer = await db.get(Dealer, target.dealer_id)
    return (
        _SendWork(
            touch_id=touch.id,
            run_id=run.id,
            envelope_id=envelope.id,
            touch_kind="follow_up",
            touch_sequence=touch.touch_sequence,
            subject=rendered.subject,
            body_text=rendered.body_text,
            source_message_id=None,
            source_quote_id=None,
            proposed_otd=None,
            dealer_state=dealer.state if dealer is not None else None,
        ),
        int(scheduled),
        0,
        0,
    )


async def run_autopilot_loop_iteration(
    db: AsyncSession,
    *,
    transport: AutopilotExecutionTransport,
    now: datetime | None = None,
    kill_switch_enabled=None,
    business_hours_open=None,
    max_runs: int = 25,
) -> AutopilotLoopIterationResult:
    """Advance approved runs through the guarded execution transport."""

    if not isinstance(transport, AutopilotExecutionTransport):
        raise AutopilotDispatchBlocked("autopilot_execution_transport_invalid")
    effective_now = now or utc_now()
    if effective_now.tzinfo is not None:
        effective_now = (
            effective_now.astimezone(timezone.utc).replace(tzinfo=None)
        )
    run_ids_result = await db.execute(
        select(AutopilotOutreachRun.id)
        .where(
            AutopilotOutreachRun.status.in_(AUTOPILOT_LOOP_ACTIVE_RUN_STATUSES),
            AutopilotOutreachRun.negotiation_status.in_(
                {"not_started", "active"}
            ),
            AutopilotOutreachRun.cancelled_at.is_(None),
        )
        .order_by(AutopilotOutreachRun.id.asc())
        .limit(max_runs)
    )
    run_ids = list(run_ids_result.scalars().all())
    await db.rollback()
    aggregate = AutopilotLoopIterationResult(runs_seen=len(run_ids))

    for run_id in run_ids:
        work_items: list[_SendWork] = []
        scheduled_delta = 0
        gate_delta = 0
        terminal_delta = 0
        async with db.begin():
            run_result = await db.execute(
                select(AutopilotOutreachRun)
                .where(AutopilotOutreachRun.id == run_id)
                .with_for_update()
            )
            run = run_result.scalar_one()
            if run.negotiation_started_at is None:
                run.negotiation_started_at = effective_now
            kickoff_result = await db.execute(
                select(AutopilotDispatch)
                .where(
                    AutopilotDispatch.outreach_run_id == run.id,
                    AutopilotDispatch.touch_sequence == 0,
                    AutopilotDispatch.status == "sent",
                )
                .order_by(AutopilotDispatch.target_envelope_id.asc())
                .with_for_update()
            )
            kickoffs = list(kickoff_result.scalars().all())
            for kickoff in kickoffs:
                envelope = await db.get(
                    AutopilotTargetEnvelope,
                    kickoff.target_envelope_id,
                )
                target = (
                    await db.get(AutopilotDealerTarget, envelope.target_id)
                    if envelope is not None
                    else None
                )
                conversation = (
                    await db.get(Conversation, kickoff.conversation_id)
                    if kickoff.conversation_id is not None
                    else None
                )
                if envelope is None or target is None or conversation is None:
                    continue
                work, scheduled, gates, terminals = (
                    await _prepare_target_work(
                        db,
                        run=run,
                        target=target,
                        envelope=envelope,
                        kickoff=kickoff,
                        conversation=conversation,
                        now=effective_now,
                    )
                )
                scheduled_delta += scheduled
                gate_delta += gates
                terminal_delta += terminals
                if work is not None:
                    work_items.append(work)
            await _refresh_run_lifecycle(db, run=run, now=effective_now)

        sent_delta = 0
        blocked_delta = 0
        deferred_delta = 0
        for work in work_items:
            hours_callback = business_hours_open or (
                lambda when, state=work.dealer_state: (
                    autopilot_business_hours_open(when, state)
                )
            )
            if hours_callback(effective_now) is not True:
                async with db.begin():
                    touch = await db.get(
                        AutopilotNegotiationTouch,
                        work.touch_id,
                    )
                    if touch is not None and touch.status == "claimed":
                        touch.status = "scheduled"
                        touch.claimed_at = None
                        touch.attempt_count = max(0, touch.attempt_count - 1)
                deferred_delta += 1
                continue
            try:
                dispatch_result = await execute_autopilot_dispatch(
                    db,
                    outreach_run_id=work.run_id,
                    target_envelope_id=work.envelope_id,
                    transport=transport,
                    kill_switch_enabled=kill_switch_enabled,
                    touch_kind=work.touch_kind,
                    touch_sequence=work.touch_sequence,
                    negotiation_touch_id=work.touch_id,
                    subject_override=work.subject,
                    body_override=work.body_text,
                    source_message_id=work.source_message_id,
                    source_quote_id=work.source_quote_id,
                    proposed_otd=work.proposed_otd,
                    business_hours_open=lambda _: hours_callback(effective_now),
                )
            except AutopilotDispatchBlocked as exc:
                async with db.begin():
                    touch = await db.get(
                        AutopilotNegotiationTouch,
                        work.touch_id,
                    )
                    run = await db.get(AutopilotOutreachRun, work.run_id)
                    if touch is not None:
                        touch.last_error_code = exc.reason_code
                    if (
                        touch is not None
                        and run is not None
                        and exc.reason_code
                        == "dealer_or_contact_suppressed"
                    ):
                        target = await db.get(
                            AutopilotDealerTarget,
                            touch.target_id,
                        )
                        conversation = await db.get(
                            Conversation,
                            touch.conversation_id,
                        )
                        if target is not None and conversation is not None:
                            await _terminalize(
                                db,
                                run=run,
                                target=target,
                                conversation=conversation,
                                touch=touch,
                                outcome="suppressed",
                                now=effective_now,
                            )
                            terminal_delta += 1
                            await _refresh_run_lifecycle(
                                db,
                                run=run,
                                now=effective_now,
                            )
                    elif exc.reason_code.startswith("execution_provider_failed:"):
                        if touch is not None:
                            touch.status = "scheduled"
                            touch.claimed_at = None
                            touch.due_at = effective_now + timedelta(minutes=1)
                        if run is not None:
                            run.negotiation_status = "active"
                    elif (
                        touch is not None
                        and exc.reason_code
                        in {
                            "autopilot_global_kill_switch_enabled",
                            "dispatch_dealer_daily_cap_reached",
                            "dispatch_request_daily_cap_reached",
                            "dispatch_global_daily_cap_reached",
                        }
                    ):
                        touch.status = "scheduled"
                        touch.claimed_at = None
                        touch.blocked_at = effective_now
                        touch.due_at = effective_now + timedelta(hours=1)
                        if run is not None:
                            run.negotiation_status = "active"
                            run.next_action_at = touch.due_at
                    else:
                        if touch is not None:
                            touch.status = "blocked"
                            touch.blocked_at = effective_now
                        if run is not None:
                            run.negotiation_status = "failed"
                blocked_delta += 1
                continue
            async with db.begin():
                touch = await db.get(
                    AutopilotNegotiationTouch,
                    work.touch_id,
                )
                run = await db.get(
                    AutopilotOutreachRun,
                    work.run_id,
                )
                if touch is None or run is None:
                    raise AutopilotDispatchBlocked(
                        "negotiation_touch_missing_after_send"
                    )
                if dispatch_result.status != "sent":
                    touch.status = "blocked"
                    touch.last_error_code = "uncertain_send_requires_reconciliation"
                    touch.blocked_at = effective_now
                    run.negotiation_status = "failed"
                    blocked_delta += 1
                    continue
                touch.status = "sent"
                touch.sent_at = effective_now
                touch.message_id = dispatch_result.message_id
                dispatch = await db.get(
                    AutopilotDispatch,
                    dispatch_result.dispatch_id,
                )
                if dispatch is not None:
                    touch.policy_decision_json = {
                        "dispatch_id": dispatch.id,
                        "approval_digest_id": dispatch.approval_digest_id,
                        "redacted_receipt_only": True,
                    }
                _event(
                    db,
                    run=run,
                    event_name="autopilot.loop.touch_sent",
                    entity_type="autopilot_negotiation_touch",
                    entity_id=touch.id,
                    properties={
                        "touch_kind": touch.touch_kind,
                        "touch_sequence": touch.touch_sequence,
                        "dispatch_id": dispatch_result.dispatch_id,
                    },
                )
                await _refresh_run_lifecycle(
                    db,
                    run=run,
                    now=effective_now,
                )
            sent_delta += 1

        aggregate = AutopilotLoopIterationResult(
            runs_seen=aggregate.runs_seen,
            touches_scheduled=(
                aggregate.touches_scheduled + scheduled_delta
            ),
            touches_sent=aggregate.touches_sent + sent_delta,
            approval_gates_created=(
                aggregate.approval_gates_created + gate_delta
            ),
            targets_terminal=(
                aggregate.targets_terminal + terminal_delta
            ),
            deferred_outside_business_hours=(
                aggregate.deferred_outside_business_hours + deferred_delta
            ),
            blocked=aggregate.blocked + blocked_delta,
        )
    return aggregate


__all__ = [
    "AUTOPILOT_FOLLOW_UP_AFTER",
    "AutopilotLoopIterationResult",
    "run_autopilot_loop_iteration",
]
