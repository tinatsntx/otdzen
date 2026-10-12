from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.enums import MessageDirection, QuoteStatus
from packages.core.time import utc_now
from packages.db.models import (
    AutopilotActivationPayment,
    AutopilotDealerTarget,
    AutopilotOutreachRun,
    AutopilotTargetEnvelope,
    AutopilotTargetEnvelopeSet,
    ContactDiscoveryAttempt,
    Conversation,
    Dealer,
    DealerEventTag,
    EmailDeliveryEvent,
    Message,
    Quote,
    SmsBridgeState,
    VehicleRequest,
    VoiceCallAttempt,
    WebformAttempt,
)
from services.billing.autopilot_activation import PAYMENT_LIVE_ELIGIBLE_STATUSES, autopilot_stripe_config


AUTOPILOT_QUOTE_YIELD_SUMMARY_VERSION = "autopilot-quote-yield-summary-v1"
DEFAULT_AUTOPILOT_OUTCOME_WINDOW_HOURS = 720
BOUNCE_EVENT_TYPES = {"bounce", "bounced", "blocked", "deferred", "dropped"}
BLOCKED_WEBFORM_STATUSES = {"blocked", "failed", "error", "policy_blocked"}
FAILED_CHAT_STATUSES = {"failed", "unavailable", "blocked", "timeout"}
SMS_BLOCKED_STATES = {"blocked", "opted_out", "opt_out", "failed"}
VOICE_BLOCKED_STATUSES = {"blocked", "no_consent", "no_answer", "failed", "canceled", "busy"}
USABLE_QUOTE_STATUSES = {QuoteStatus.PARSED.value, QuoteStatus.VERIFIED.value}


def _value(value: Any) -> str:
    text = str(getattr(value, "value", value) or "").strip()
    return text or "unknown"


def _metric_seed() -> dict[str, Any]:
    return {
        "dealer_targets_attempted": 0,
        "first_response_count": 0,
        "itemized_quote_count": 0,
        "usable_quote_count": 0,
        "no_response_after_deadline_count": 0,
        "bounced_email_count": 0,
        "blocked_webform_count": 0,
        "chat_failed_or_unavailable_count": 0,
        "sms_opt_out_or_blocked_count": 0,
        "voice_blocked_no_consent_or_no_answer_count": 0,
        "refund_or_credit_eligible_count": 0,
        "first_response_hours_total": 0.0,
        "first_response_hours_count": 0,
        "clean_otd_delta_total": 0.0,
        "clean_otd_delta_count": 0,
    }


def _add_metric(target: dict[str, Any], source: dict[str, Any]) -> None:
    for key, value in source.items():
        if isinstance(value, (int, float)):
            target[key] = target.get(key, 0) + value


def _finalize_metric(metric: dict[str, Any]) -> dict[str, Any]:
    result = dict(metric)
    response_count = result.pop("first_response_hours_count", 0)
    response_total = result.pop("first_response_hours_total", 0.0)
    delta_count = result.pop("clean_otd_delta_count", 0)
    delta_total = result.pop("clean_otd_delta_total", 0.0)
    attempted = result.get("dealer_targets_attempted", 0) or 0
    result["first_response_rate"] = result.get("first_response_count", 0) / attempted if attempted else 0.0
    result["quote_yield_rate"] = result.get("itemized_quote_count", 0) / attempted if attempted else 0.0
    result["usable_quote_yield_rate"] = result.get("usable_quote_count", 0) / attempted if attempted else 0.0
    result["average_first_response_hours"] = response_total / response_count if response_count else None
    result["average_clean_otd_delta_vs_first_comparable"] = delta_total / delta_count if delta_count else None
    return result


def _group_key(value: Any) -> str:
    text = str(value or "").strip()
    return text or "unknown"


def _hours_between(start: datetime | None, end: datetime | None) -> float | None:
    if start is None or end is None or end < start:
        return None
    return (end - start).total_seconds() / 3600


def _usable_quote(quote: Quote) -> bool:
    status = _value(quote.status)
    return (
        status in USABLE_QUOTE_STATUSES
        and quote.out_the_door_total is not None
        and quote.clean_out_the_door_total is not None
        and not bool(quote.needs_clarification)
    )


async def build_autopilot_quote_yield_summary(
    db: AsyncSession,
    *,
    since_hours: int = DEFAULT_AUTOPILOT_OUTCOME_WINDOW_HOURS,
) -> dict[str, Any]:
    config = autopilot_stripe_config()
    until = utc_now()
    since = until - timedelta(hours=max(1, min(int(since_hours or DEFAULT_AUTOPILOT_OUTCOME_WINDOW_HOURS), 2160)))

    rows_result = await db.execute(
        select(
            AutopilotTargetEnvelope,
            AutopilotTargetEnvelopeSet,
            AutopilotOutreachRun,
            VehicleRequest,
            Dealer,
            AutopilotDealerTarget,
        )
        .join(AutopilotTargetEnvelopeSet, AutopilotTargetEnvelope.envelope_set_id == AutopilotTargetEnvelopeSet.id)
        .join(AutopilotOutreachRun, AutopilotTargetEnvelopeSet.outreach_run_id == AutopilotOutreachRun.id)
        .join(VehicleRequest, AutopilotOutreachRun.vehicle_request_id == VehicleRequest.id)
        .outerjoin(Dealer, AutopilotTargetEnvelope.dealer_id == Dealer.id)
        .outerjoin(AutopilotDealerTarget, AutopilotTargetEnvelope.target_id == AutopilotDealerTarget.id)
        .where(AutopilotTargetEnvelope.created_at >= since)
        .order_by(AutopilotTargetEnvelope.created_at.asc(), AutopilotTargetEnvelope.id.asc())
    )
    rows = rows_result.all()

    request_ids = {int(run.vehicle_request_id) for _envelope, _set, run, _request, _dealer, _target in rows}
    dealer_ids = {int(envelope.dealer_id) for envelope, *_rest in rows if envelope.dealer_id is not None}
    activation_ids = {int(run.activation_request_id) for _envelope, _set, run, _request, _dealer, _target in rows}
    run_ids = {int(run.id) for _envelope, _set, run, _request, _dealer, _target in rows}
    target_ids = {int(target.id) for _envelope, _set, _run, _request, _dealer, target in rows if target is not None}

    conversations_by_pair: dict[tuple[int, int], list[Conversation]] = defaultdict(list)
    conversations: list[Conversation] = []
    if request_ids and dealer_ids:
        conversation_result = await db.execute(
            select(Conversation).where(
                Conversation.vehicle_request_id.in_(request_ids),
                Conversation.dealer_id.in_(dealer_ids),
            )
        )
        conversations = conversation_result.scalars().all()
        for conversation in conversations:
            if conversation.vehicle_request_id is not None and conversation.dealer_id is not None:
                conversations_by_pair[(int(conversation.vehicle_request_id), int(conversation.dealer_id))].append(conversation)

    conversation_ids = {int(conversation.id) for conversation in conversations}
    messages_by_conversation: dict[int, list[Message]] = defaultdict(list)
    messages_by_target: dict[int, list[Message]] = defaultdict(list)
    messages_by_run: dict[int, list[Message]] = defaultdict(list)
    quotes_by_conversation: dict[int, list[Quote]] = defaultdict(list)
    quotes_by_target: dict[int, list[Quote]] = defaultdict(list)
    quotes_by_run: dict[int, list[Quote]] = defaultdict(list)
    tags_by_conversation: dict[int, list[DealerEventTag]] = defaultdict(list)
    email_events_by_message: dict[int, list[EmailDeliveryEvent]] = defaultdict(list)
    webforms_by_conversation: dict[int, list[WebformAttempt]] = defaultdict(list)
    sms_by_conversation: dict[int, list[SmsBridgeState]] = defaultdict(list)
    voice_by_conversation: dict[int, list[VoiceCallAttempt]] = defaultdict(list)
    chat_by_pair: dict[tuple[int, int], list[ContactDiscoveryAttempt]] = defaultdict(list)

    message_conditions = []
    if conversation_ids:
        message_conditions.append(Message.conversation_id.in_(conversation_ids))
    if target_ids:
        message_conditions.append(Message.autopilot_dealer_target_id.in_(target_ids))
    if run_ids:
        message_conditions.append(Message.autopilot_outreach_run_id.in_(run_ids))
    if message_conditions:
        message_result = await db.execute(select(Message).where(or_(*message_conditions)))
        messages = message_result.scalars().all()
        for message in messages:
            if message.conversation_id is not None:
                messages_by_conversation[int(message.conversation_id)].append(message)
            if message.autopilot_dealer_target_id is not None:
                messages_by_target[int(message.autopilot_dealer_target_id)].append(message)
            if message.autopilot_outreach_run_id is not None:
                messages_by_run[int(message.autopilot_outreach_run_id)].append(message)

        message_ids = {int(message.id) for message in messages}
        if message_ids:
            email_event_result = await db.execute(select(EmailDeliveryEvent).where(EmailDeliveryEvent.message_id.in_(message_ids)))
            for event in email_event_result.scalars().all():
                email_events_by_message[int(event.message_id)].append(event)

    quote_conditions = []
    if conversation_ids:
        quote_conditions.append(Quote.conversation_id.in_(conversation_ids))
    if target_ids:
        quote_conditions.append(Quote.autopilot_dealer_target_id.in_(target_ids))
    if run_ids:
        quote_conditions.append(Quote.autopilot_outreach_run_id.in_(run_ids))
    if quote_conditions:
        quote_result = await db.execute(select(Quote).where(or_(*quote_conditions)))
        for quote in quote_result.scalars().all():
            if quote.conversation_id is not None:
                quotes_by_conversation[int(quote.conversation_id)].append(quote)
            if quote.autopilot_dealer_target_id is not None:
                quotes_by_target[int(quote.autopilot_dealer_target_id)].append(quote)
            if quote.autopilot_outreach_run_id is not None:
                quotes_by_run[int(quote.autopilot_outreach_run_id)].append(quote)

    if conversation_ids:
        tag_result = await db.execute(select(DealerEventTag).where(DealerEventTag.conversation_id.in_(conversation_ids)))
        for tag in tag_result.scalars().all():
            tags_by_conversation[int(tag.conversation_id)].append(tag)

        webform_result = await db.execute(select(WebformAttempt).where(WebformAttempt.conversation_id.in_(conversation_ids)))
        for attempt in webform_result.scalars().all():
            if attempt.conversation_id is not None:
                webforms_by_conversation[int(attempt.conversation_id)].append(attempt)

        sms_result = await db.execute(select(SmsBridgeState).where(SmsBridgeState.conversation_id.in_(conversation_ids)))
        for state in sms_result.scalars().all():
            sms_by_conversation[int(state.conversation_id)].append(state)

        voice_result = await db.execute(select(VoiceCallAttempt).where(VoiceCallAttempt.conversation_id.in_(conversation_ids)))
        for attempt in voice_result.scalars().all():
            if attempt.conversation_id is not None:
                voice_by_conversation[int(attempt.conversation_id)].append(attempt)

    if request_ids and dealer_ids:
        chat_result = await db.execute(
            select(ContactDiscoveryAttempt).where(
                ContactDiscoveryAttempt.vehicle_request_id.in_(request_ids),
                ContactDiscoveryAttempt.dealer_id.in_(dealer_ids),
            )
        )
        for attempt in chat_result.scalars().all():
            chat_by_pair[(int(attempt.vehicle_request_id), int(attempt.dealer_id))].append(attempt)

    payments_by_activation: dict[int, AutopilotActivationPayment] = {}
    if activation_ids:
        payment_result = await db.execute(
            select(AutopilotActivationPayment).where(AutopilotActivationPayment.activation_request_id.in_(activation_ids))
        )
        payments_by_activation = {int(payment.activation_request_id): payment for payment in payment_result.scalars().all()}

    totals = _metric_seed()
    channel_attempts: Counter[str] = Counter()
    quote_count_per_run: Counter[str] = Counter()
    dealer_tactic_tags: Counter[str] = Counter()
    refund_eligible_payment_ids: set[int] = set()
    groups: dict[str, dict[str, dict[str, Any]]] = {
        "channel": defaultdict(_metric_seed),
        "state": defaultdict(_metric_seed),
        "make": defaultdict(_metric_seed),
        "dealer_group": defaultdict(_metric_seed),
        "route_strategy": defaultdict(_metric_seed),
    }

    for envelope, _envelope_set, run, vehicle_request, dealer, target in rows:
        target_id = int(target.id) if target is not None else int(envelope.target_id)
        created_at = (
            target.outreach_sent_at
            if target is not None and target.outreach_sent_at
            else envelope.created_at or run.created_at or since
        )
        channel = _group_key(
            target.route_channel_snapshot if target is not None and target.route_channel_snapshot else envelope.channel
        )
        state = _group_key(
            target.request_state_snapshot
            if target is not None and target.request_state_snapshot
            else vehicle_request.purchase_state or vehicle_request.registration_state
        )
        make = _group_key(target.make_snapshot if target is not None and target.make_snapshot else vehicle_request.make)
        dealer_group = _group_key(
            target.dealer_group_snapshot
            if target is not None and target.dealer_group_snapshot
            else dealer.group_name if dealer is not None else envelope.dealer_name
        )
        target_metadata = target.metadata_json if target is not None and isinstance(target.metadata_json, dict) else {}
        route_strategy = _group_key(
            target.route_strategy_type_snapshot if target is not None and target.route_strategy_type_snapshot else None
            or target_metadata.get("route_strategy")
            or target_metadata.get("strategy_type")
            or target_metadata.get("route_strategy_type")
            or "staged_target"
        )
        conversation_list = conversations_by_pair.get((int(run.vehicle_request_id), int(envelope.dealer_id or 0)), [])
        conversation_ids_for_envelope = [int(conversation.id) for conversation in conversation_list]
        candidate_messages = {
            int(message.id): message
            for message in [
                *messages_by_target.get(target_id, []),
                *messages_by_run.get(int(run.id), []),
                *[
                    message
                    for conversation_id in conversation_ids_for_envelope
                    for message in messages_by_conversation.get(conversation_id, [])
                ],
            ]
            if message.id is not None
        }
        candidate_quotes = {
            int(quote.id): quote
            for quote in [
                *quotes_by_target.get(target_id, []),
                *quotes_by_run.get(int(run.id), []),
                *[
                    quote
                    for conversation_id in conversation_ids_for_envelope
                    for quote in quotes_by_conversation.get(conversation_id, [])
                ],
            ]
            if quote.id is not None
        }
        inbound_messages = [
            message
            for message in candidate_messages.values()
            if _value(message.direction) == MessageDirection.INBOUND.value
            and (message.received_at or message.created_at or since) >= created_at
        ]
        quotes = [quote for quote in candidate_quotes.values() if (quote.created_at or since) >= created_at]
        message_ids_for_envelope = {
            int(message.id)
            for message in candidate_messages.values()
            if (message.created_at or since) >= created_at
        }
        bounced_email_count = sum(
            1
            for message_id in message_ids_for_envelope
            for event in email_events_by_message.get(message_id, [])
            if _group_key(event.event_type).lower() in BOUNCE_EVENT_TYPES
        )
        blocked_webform_count = sum(
            1
            for conversation_id in conversation_ids_for_envelope
            for attempt in webforms_by_conversation.get(conversation_id, [])
            if _group_key(attempt.status).lower() in BLOCKED_WEBFORM_STATUSES and (attempt.created_at or since) >= created_at
        )
        chat_failed_count = sum(
            1
            for attempt in chat_by_pair.get((int(run.vehicle_request_id), int(envelope.dealer_id or 0)), [])
            if _group_key(attempt.status).lower() in FAILED_CHAT_STATUSES
            and (attempt.started_at or getattr(attempt, "created_at", None) or since) >= created_at
        )
        sms_blocked_count = sum(
            1
            for conversation_id in conversation_ids_for_envelope
            for state_record in sms_by_conversation.get(conversation_id, [])
            if state_record.opt_out_at or _group_key(state_record.state).lower() in SMS_BLOCKED_STATES
        )
        voice_blocked_count = sum(
            1
            for conversation_id in conversation_ids_for_envelope
            for attempt in voice_by_conversation.get(conversation_id, [])
            if (
                _group_key(attempt.status).lower() in VOICE_BLOCKED_STATUSES
                or _group_key(attempt.call_result).lower() in VOICE_BLOCKED_STATUSES
            )
            and (attempt.created_at or since) >= created_at
        )
        for conversation_id in conversation_ids_for_envelope:
            for tag in tags_by_conversation.get(conversation_id, []):
                if (tag.created_at or since) >= created_at:
                    dealer_tactic_tags.update([_group_key(tag.tag)])

        first_response_at = (
            target.first_response_at
            if target is not None and target.first_response_at
            else min(
                (
                    message.received_at or message.created_at
                    for message in inbound_messages
                    if message.received_at or message.created_at
                ),
                default=None,
            )
        )
        first_response_hours = _hours_between(created_at, first_response_at)
        usable_quotes = [quote for quote in quotes if _usable_quote(quote)]
        clean_values = [
            float(quote.clean_out_the_door_total)
            for quote in sorted(quotes, key=lambda item: item.created_at or since)
            if quote.clean_out_the_door_total is not None
        ]
        clean_delta = (clean_values[0] - min(clean_values)) if clean_values else None
        payment = payments_by_activation.get(int(run.activation_request_id))
        deadline = (
            payment.refund_or_credit_window_ends_at
            if payment is not None and payment.refund_or_credit_window_ends_at is not None
            else created_at + timedelta(hours=config.refund_window_hours)
        )
        refund_eligible = bool(
            payment is not None
            and payment.status in PAYMENT_LIVE_ELIGIBLE_STATUSES
            and not (payment.metadata_json or {}).get("pilot_contract_payment_review_required")
            and deadline <= until
            and first_response_at is None
            and not usable_quotes
        )
        if refund_eligible and payment is not None:
            refund_eligible_payment_ids.add(int(payment.id))

        metric = _metric_seed()
        metric["dealer_targets_attempted"] = 1
        metric["first_response_count"] = 1 if first_response_at is not None else 0
        metric["itemized_quote_count"] = len(quotes) or (
            1 if target is not None and (target.first_quote_id is not None or target.first_quote_at is not None) else 0
        )
        metric["usable_quote_count"] = len(usable_quotes)
        metric["no_response_after_deadline_count"] = 1 if first_response_at is None and deadline <= until else 0
        metric["bounced_email_count"] = bounced_email_count
        metric["blocked_webform_count"] = blocked_webform_count
        metric["chat_failed_or_unavailable_count"] = chat_failed_count
        metric["sms_opt_out_or_blocked_count"] = sms_blocked_count
        metric["voice_blocked_no_consent_or_no_answer_count"] = voice_blocked_count
        metric["refund_or_credit_eligible_count"] = 1 if refund_eligible else 0
        if first_response_hours is not None:
            metric["first_response_hours_total"] = first_response_hours
            metric["first_response_hours_count"] = 1
        if clean_delta is not None:
            metric["clean_otd_delta_total"] = clean_delta
            metric["clean_otd_delta_count"] = 1

        _add_metric(totals, metric)
        channel_attempts.update([channel])
        quote_count_per_run.update({str(run.id): len(quotes)})
        for dimension, value in (
            ("channel", channel),
            ("state", state),
            ("make", make),
            ("dealer_group", dealer_group),
            ("route_strategy", route_strategy),
        ):
            _add_metric(groups[dimension][value], metric)

    finalized_groups = {
        dimension: [
            {"dimension": dimension, "value": value, **_finalize_metric(metric)}
            for value, metric in sorted(value_map.items())
        ]
        for dimension, value_map in groups.items()
    }
    finalized_totals = _finalize_metric(totals)
    finalized_totals["channel_attempts"] = dict(sorted(channel_attempts.items()))
    finalized_totals["quote_count_per_run"] = dict(sorted(quote_count_per_run.items(), key=lambda item: int(item[0])))
    finalized_totals["dealer_tactic_tags"] = dict(sorted(dealer_tactic_tags.items()))
    finalized_totals["refund_or_credit_eligible_payment_ids"] = sorted(refund_eligible_payment_ids)

    return {
        "summary_version": AUTOPILOT_QUOTE_YIELD_SUMMARY_VERSION,
        "since": since,
        "until": until,
        "refund_or_credit_window_hours": config.refund_window_hours,
        **finalized_totals,
        "groups": finalized_groups,
        "methodology": {
            "attempt_source": "staged_autopilot_target_envelopes",
            "response_source": "inbound_messages_after_target_envelope_created",
            "quote_source": "quotes_after_target_envelope_created",
            "refund_or_credit_rule": (
                "authorized_or_paid_activation_with_no_inbound_response_and_no_usable_quote_after_beta_window"
            ),
            "raw_sensitive_payload_stored": False,
            "live_provider_execution_enabled": False,
        },
    }
