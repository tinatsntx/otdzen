from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
import hashlib
import inspect
import math
from typing import Callable
from zoneinfo import ZoneInfo

from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.enums import (
    ConversationChannel,
    ConversationState,
    MessageDirection,
)
from packages.core.time import utc_now
from packages.db.models import (
    ApprovalGate,
    AutopilotActivationPayment,
    AutopilotActivationRequest,
    AutopilotApprovalDigest,
    AutopilotDealerTarget,
    AutopilotDealerTargetSet,
    AutopilotDispatch,
    AutopilotDispatchCapBucket,
    AutopilotDispatchCapReservation,
    AutopilotOutreachRun,
    AutopilotPreflightReport,
    AutopilotTargetEnvelope,
    AutopilotTargetEnvelopeSet,
    Buyer,
    Conversation,
    Dealer,
    DealerContactPoint,
    DealerSuppression,
    EmailDeliveryEvent,
    Message,
    VehicleRequest,
    WebformAttempt,
    WebformRecipe,
)
from services.billing.autopilot_activation import (
    AUTOPILOT_BETA_POLICY_VERSION,
    DEFAULT_AUTOPILOT_BETA_AMOUNT_CENTS,
    PAYMENT_STATUS_PAID,
    autopilot_stripe_config,
    is_internal_comp_activation_payment,
)
from services.api.internal_records import is_internal_comp_buyer_record
from services.messaging.templates import (
    DISCLOSURE_FOOTER,
    ensure_disclosure,
)
from services.messaging.buyer_notifications import (
    enqueue_run_completion_notification,
)
from services.orchestrator.live_execution_providers import (
    AutopilotExecutionTransport,
    LiveExecutionDeliveryUnknown,
    LiveExecutionProviderError,
    LiveExecutionReceipt,
    LiveExecutionRequest,
    StubEmailReceipt,
    StubEmailRequest,
    StubEmailTransport,
)
from services.orchestrator.autopilot_approval_digest import (
    AUTOPILOT_DISPATCH_APPROVAL_KIND,
    AutopilotApprovalDigestError,
    approval_envelope_from_records,
    approval_scope_from_records,
    validate_persisted_autopilot_approval_digest,
)
from services.policy.launch_eligibility import (
    AUTOPILOT_DRAFT_REVIEW_DISCLOSURE_VERSION,
)
from services.policy.middleware import (
    OUTBOUND_MESSAGE_POLICY_VERSION,
    policy_service,
)


AUTOPILOT_DEALER_DAILY_CAP = 3
AUTOPILOT_REQUEST_DAILY_CAP = 25
AUTOPILOT_GLOBAL_DAILY_CAP = 500
AUTOPILOT_MAX_TOTAL_TOUCHES_PER_DEALER = 3
AUTOPILOT_BUSINESS_TIME_ZONE = "America/Chicago"
AUTOPILOT_STATE_TIME_ZONES = {
    **{state: "America/Los_Angeles" for state in {"CA", "NV", "OR", "WA"}},
    **{
        state: "America/Denver"
        for state in {"AZ", "CO", "ID", "MT", "NM", "UT", "WY"}
    },
    **{
        state: "America/Chicago"
        for state in {
            "AL", "AR", "IA", "IL", "KS", "LA", "MN", "MO", "MS",
            "ND", "NE", "OK", "SD", "TN", "TX", "WI",
        }
    },
    "AK": "America/Anchorage",
    "HI": "Pacific/Honolulu",
}
AUTOPILOT_DISPATCH_DISCLOSURE_VERSION = (
    AUTOPILOT_DRAFT_REVIEW_DISCLOSURE_VERSION
)
class AutopilotDispatchBlocked(RuntimeError):
    def __init__(self, reason_code: str):
        super().__init__(reason_code)
        self.reason_code = reason_code


@dataclass(frozen=True)
class AutopilotDispatchResult:
    status: str
    dispatch_id: int
    outreach_run_id: int
    target_envelope_id: int
    conversation_id: int
    message_id: int
    replayed: bool
    redacted_receipt: dict[str, object]


@dataclass(frozen=True)
class AutopilotRunDispatchResult:
    status: str
    outreach_run_id: int
    dispatches: tuple[AutopilotDispatchResult, ...]
    blocked_reason: str | None = None


@dataclass(frozen=True)
class _CapSpec:
    scope: str
    bucket_key: str
    limit_value: int
    dealer_id: int | None = None
    vehicle_request_id: int | None = None


def _sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _status(value: object) -> str:
    if hasattr(value, "value"):
        return str(getattr(value, "value")).strip().lower()
    return str(value or "").strip().lower()


def _normalized_email(value: object) -> str:
    return str(value or "").strip().lower()


def _canonical_channel(value: object) -> str:
    channel = _status(value)
    return "email" if channel == "email_draft_review" else channel


def _normalized_destination(value: object, *, channel: str) -> str:
    if channel == "email":
        return _normalized_email(value)
    return str(value or "").strip()


def _blocked(reason_code: str) -> None:
    raise AutopilotDispatchBlocked(reason_code)


def _metadata(record: object) -> dict[str, object]:
    value = getattr(record, "metadata_json", None)
    return value if isinstance(value, dict) else {}


def _approved_gate(
    gate: ApprovalGate | None,
    *,
    kind: str,
    buyer_id: int,
    vehicle_request_id: int,
    reference_key: str,
    reference_id: int,
) -> bool:
    if gate is None:
        return False
    metadata = _metadata(gate)
    return bool(
        _status(gate.status) == "approved"
        and _status(gate.gate_type) == "outbound_message"
        and gate.resolved_at is not None
        and gate.decided_at is not None
        and gate.buyer_id == buyer_id
        and gate.vehicle_request_id == vehicle_request_id
        and metadata.get("kind") == kind
        and int(metadata.get(reference_key) or 0) == reference_id
    )


async def _locked_scope_gate(
    db: AsyncSession,
    *,
    kind: str,
    buyer_id: int,
    vehicle_request_id: int,
    reference_key: str,
    reference_id: int,
    missing_reason: str,
) -> ApprovalGate:
    result = await db.execute(
        select(ApprovalGate)
        .where(
            ApprovalGate.buyer_id == buyer_id,
            ApprovalGate.vehicle_request_id == vehicle_request_id,
        )
        .order_by(ApprovalGate.created_at.desc(), ApprovalGate.id.desc())
        .with_for_update()
    )
    for gate in result.scalars().all():
        if _approved_gate(
            gate,
            kind=kind,
            buyer_id=buyer_id,
            vehicle_request_id=vehicle_request_id,
            reference_key=reference_key,
            reference_id=reference_id,
        ):
            return gate
    _blocked(missing_reason)


async def _locked_by_id(
    db: AsyncSession,
    model: type,
    record_id: int,
    *,
    missing_reason: str,
):
    result = await db.execute(
        select(model)
        .where(model.id == record_id)
        .with_for_update()
    )
    record = result.scalar_one_or_none()
    if record is None:
        _blocked(missing_reason)
    return record


def _validate_payment(
    payment: AutopilotActivationPayment | None,
    *,
    activation: AutopilotActivationRequest,
    run: AutopilotOutreachRun,
    buyer: Buyer,
) -> None:
    if payment is None:
        _blocked("activation_payment_missing")
    assert payment is not None
    if (
        payment.activation_request_id != activation.id
        or payment.buyer_id != activation.buyer_id
        or payment.vehicle_request_id != activation.vehicle_request_id
        or run.activation_request_id != activation.id
        or run.buyer_id != activation.buyer_id
        or run.vehicle_request_id != activation.vehicle_request_id
    ):
        _blocked("activation_payment_scope_mismatch")
    if _status(payment.status) != PAYMENT_STATUS_PAID or payment.paid_at is None:
        _blocked("activation_payment_not_paid")
    if (payment.metadata_json or {}).get("pilot_contract_payment_review_required"):
        _blocked("pilot_contract_payment_review_required")
    stripe_terms_valid = bool(
        payment.provider == "stripe"
        and _status(payment.mode) in {"mock", "test", "live"}
        and payment.amount_cents == DEFAULT_AUTOPILOT_BETA_AMOUNT_CENTS
        and _status(payment.currency) == "usd"
        and payment.beta_policy_version == AUTOPILOT_BETA_POLICY_VERSION
    )
    comp_terms_valid = bool(
        is_internal_comp_buyer_record(buyer)
        and buyer.id == activation.buyer_id
        and is_internal_comp_activation_payment(payment)
    )
    if not stripe_terms_valid and not comp_terms_valid:
        _blocked("activation_payment_terms_mismatch")
    if (
        payment.refunded_at is not None
        or payment.credit_issued_at is not None
    ):
        _blocked("activation_payment_revoked")
    refund_status = _status(payment.refund_credit_eligibility_status)
    if "refund" in refund_status or "credit_issued" in refund_status:
        _blocked("activation_payment_revoked")


async def _approval_scope_from_locked_records(
    db: AsyncSession,
    *,
    activation: AutopilotActivationRequest,
    run: AutopilotOutreachRun,
    target_set: AutopilotDealerTargetSet,
    envelope_set: AutopilotTargetEnvelopeSet,
) -> tuple[
    object,
    dict[int, AutopilotTargetEnvelope],
    dict[int, AutopilotDealerTarget],
    dict[int, str],
]:
    vehicle_request = await _locked_by_id(
        db,
        VehicleRequest,
        run.vehicle_request_id,
        missing_reason="vehicle_request_missing",
    )
    envelopes_result = await db.execute(
        select(AutopilotTargetEnvelope)
        .where(
            AutopilotTargetEnvelope.envelope_set_id == envelope_set.id,
        )
        .order_by(AutopilotTargetEnvelope.id.asc())
        .with_for_update()
    )
    envelopes = list(envelopes_result.scalars().all())
    prepared_envelopes = [
        envelope for envelope in envelopes if _status(envelope.status) == "prepared"
    ]
    if not prepared_envelopes:
        _blocked("prepared_target_envelopes_missing")

    target_ids = sorted({envelope.target_id for envelope in prepared_envelopes})
    targets_result = await db.execute(
        select(AutopilotDealerTarget)
        .where(AutopilotDealerTarget.id.in_(target_ids))
        .order_by(AutopilotDealerTarget.id.asc())
        .with_for_update()
    )
    targets = {target.id: target for target in targets_result.scalars().all()}
    if set(target_ids) != set(targets):
        _blocked("dealer_target_missing")

    contact_ids = sorted(
        {
            target.contact_point_id
            for target in targets.values()
            if target.contact_point_id is not None
        }
    )
    contacts_result = await db.execute(
        select(DealerContactPoint)
        .where(DealerContactPoint.id.in_(contact_ids))
        .order_by(DealerContactPoint.id.asc())
        .with_for_update()
    )
    contacts = {
        contact.id: contact for contact in contacts_result.scalars().all()
    }
    dealer_ids = sorted(
        {
            target.dealer_id
            for target in targets.values()
            if target.dealer_id is not None
        }
    )
    dealers_result = await db.execute(
        select(Dealer)
        .where(Dealer.id.in_(dealer_ids))
        .order_by(Dealer.id.asc())
        .with_for_update()
    )
    dealers = {dealer.id: dealer for dealer in dealers_result.scalars().all()}

    approval_envelopes = []
    destinations: dict[int, str] = {}
    for envelope in prepared_envelopes:
        target = targets[envelope.target_id]
        channel = _canonical_channel(envelope.channel)
        if channel not in {"email", "webform"}:
            _blocked("dispatch_channel_not_supported")
        if target.contact_point_id is not None:
            contact = contacts.get(target.contact_point_id)
            raw_destination = (
                (
                    contact.contact_value
                    if channel == "email"
                    else contact.endpoint_url
                )
                if contact is not None
                else None
            )
            destination = _normalized_destination(
                raw_destination,
                channel=channel,
            )
            contact_valid = bool(
                contact is not None
                and contact.is_active is True
                and contact.dealer_id == target.dealer_id
                and _canonical_channel(contact.channel) == channel
                and destination
            )
        elif channel == "email":
            dealer = dealers.get(target.dealer_id)
            destination = _normalized_destination(
                dealer.contact_email if dealer is not None else None,
                channel=channel,
            )
            contact_valid = bool(
                dealer is not None
                and dealer.active is True
                and destination
            )
        else:
            destination = ""
            contact_valid = False
        if not contact_valid:
            _blocked(f"approved_{channel}_contact_missing_or_stale")
        destinations[envelope.id] = destination
        try:
            approval_envelopes.append(
                approval_envelope_from_records(
                    envelope=envelope,
                    target=target,
                    recipient_reference=destination,
                    final_disclosed_body=ensure_disclosure(
                        envelope.body_preview
                    ),
                )
            )
        except AutopilotApprovalDigestError as exc:
            _blocked(f"approval_scope_invalid:{exc}")

    try:
        scope = approval_scope_from_records(
            activation=activation,
            run=run,
            target_set=target_set,
            envelope_set=envelope_set,
            envelopes=approval_envelopes,
            target_otd=vehicle_request.target_otd,
            walk_away_otd=vehicle_request.walk_away_otd,
        )
    except AutopilotApprovalDigestError as exc:
        _blocked(f"approval_scope_invalid:{exc}")
    return (
        scope,
        {envelope.id: envelope for envelope in prepared_envelopes},
        targets,
        destinations,
    )


async def _suppression_exists(
    db: AsyncSession,
    *,
    buyer_id: int,
    dealer_id: int,
    recipient_hash: str,
    channel: str,
    now: datetime,
) -> bool:
    result = await db.execute(
        select(DealerSuppression.id)
        .where(
            DealerSuppression.active.is_(True),
            DealerSuppression.revoked_at.is_(None),
            DealerSuppression.starts_at <= now,
            or_(
                DealerSuppression.expires_at.is_(None),
                DealerSuppression.expires_at > now,
            ),
            or_(
                DealerSuppression.channel.is_(None),
                DealerSuppression.channel == channel,
            ),
            or_(
                and_(
                    DealerSuppression.scope == "global",
                    DealerSuppression.buyer_id.is_(None),
                ),
                and_(
                    DealerSuppression.scope == "buyer",
                    DealerSuppression.buyer_id == buyer_id,
                ),
            ),
            or_(
                DealerSuppression.dealer_id == dealer_id,
                DealerSuppression.contact_hash == recipient_hash,
            ),
        )
        .order_by(DealerSuppression.id.asc())
        .with_for_update()
        .limit(1)
    )
    return result.scalar_one_or_none() is not None


async def _locked_webform_recipe(
    db: AsyncSession,
    *,
    dealer: Dealer,
    target: AutopilotDealerTarget,
    target_url: str,
) -> WebformRecipe:
    if target.contact_point_id is None:
        _blocked("approved_webform_contact_missing_or_stale")
    result = await db.execute(
        select(WebformRecipe)
        .where(
            WebformRecipe.active.is_(True),
            WebformRecipe.form_url == target_url,
            or_(
                WebformRecipe.dealer_id == dealer.id,
                and_(
                    WebformRecipe.dealer_id.is_(None),
                    WebformRecipe.dealer_domain == dealer.primary_domain,
                ),
            ),
        )
        .order_by(WebformRecipe.dealer_id.desc(), WebformRecipe.id.desc())
        .with_for_update()
        .limit(1)
    )
    recipe = result.scalar_one_or_none()
    if recipe is None:
        _blocked("approved_webform_recipe_missing_or_stale")
    return recipe


def _cap_specs(
    *,
    dealer_id: int,
    vehicle_request_id: int,
) -> tuple[_CapSpec, ...]:
    # Global first gives every worker the same lock order.
    return (
        _CapSpec(
            scope="global",
            bucket_key="global",
            limit_value=AUTOPILOT_GLOBAL_DAILY_CAP,
        ),
        _CapSpec(
            scope="request",
            bucket_key=str(vehicle_request_id),
            vehicle_request_id=vehicle_request_id,
            limit_value=AUTOPILOT_REQUEST_DAILY_CAP,
        ),
        _CapSpec(
            scope="dealer",
            bucket_key=str(dealer_id),
            dealer_id=dealer_id,
            limit_value=AUTOPILOT_DEALER_DAILY_CAP,
        ),
    )


async def _lock_cap_bucket(
    db: AsyncSession,
    *,
    bucket_date: date,
    spec: _CapSpec,
) -> AutopilotDispatchCapBucket:
    values = {
        "bucket_date": bucket_date,
        "scope": spec.scope,
        "bucket_key": spec.bucket_key,
        "dealer_id": spec.dealer_id,
        "vehicle_request_id": spec.vehicle_request_id,
        "limit_value": spec.limit_value,
    }
    dialect_name = db.get_bind().dialect.name
    if dialect_name == "postgresql":
        statement = postgresql_insert(
            AutopilotDispatchCapBucket
        ).values(**values)
    elif dialect_name == "sqlite":
        statement = sqlite_insert(AutopilotDispatchCapBucket).values(**values)
    else:
        _blocked("unsupported_dispatch_database")
    await db.execute(
        statement.on_conflict_do_nothing(
            index_elements=["bucket_date", "scope", "bucket_key"],
        )
    )
    result = await db.execute(
        select(AutopilotDispatchCapBucket)
        .where(
            AutopilotDispatchCapBucket.bucket_date == bucket_date,
            AutopilotDispatchCapBucket.scope == spec.scope,
            AutopilotDispatchCapBucket.bucket_key == spec.bucket_key,
        )
        .with_for_update()
    )
    bucket = result.scalar_one_or_none()
    if bucket is None:
        _blocked("dispatch_cap_bucket_unavailable")
    if (
        bucket.limit_value != spec.limit_value
        or bucket.dealer_id != spec.dealer_id
        or bucket.vehicle_request_id != spec.vehicle_request_id
    ):
        _blocked("dispatch_cap_bucket_mismatch")
    return bucket


async def _lock_available_cap_buckets(
    db: AsyncSession,
    *,
    now: datetime,
    dealer_id: int,
    vehicle_request_id: int,
) -> list[tuple[AutopilotDispatchCapBucket, int]]:
    locked: list[tuple[AutopilotDispatchCapBucket, int]] = []
    for spec in _cap_specs(
        dealer_id=dealer_id,
        vehicle_request_id=vehicle_request_id,
    ):
        bucket = await _lock_cap_bucket(
            db,
            bucket_date=now.date(),
            spec=spec,
        )
        count_result = await db.execute(
            select(func.count(AutopilotDispatchCapReservation.id)).where(
                AutopilotDispatchCapReservation.cap_bucket_id == bucket.id,
            )
        )
        reserved_count = int(count_result.scalar_one())
        if reserved_count >= bucket.limit_value:
            _blocked(f"dispatch_{spec.scope}_daily_cap_reached")
        locked.append((bucket, reserved_count + 1))
    return locked


def _dispatch_idempotency_key(
    *,
    run_id: int,
    envelope_id: int,
    approval_digest: str,
    touch_sequence: int,
    touch_kind: str,
) -> str:
    raw = (
        f"{run_id}:{envelope_id}:{touch_sequence}:{touch_kind}:"
        f"{approval_digest}"
    )
    return (
        f"autopilot_dispatch:{run_id}:{envelope_id}:{touch_sequence}:"
        f"{_sha256_text(raw)[:24]}"
    )


def autopilot_business_hours_open(
    now: datetime,
    dealer_state: str | None = None,
) -> bool:
    """Weekday 09:00-17:00 in the dealer's state-based timezone."""

    if now.tzinfo is None:
        now = now.replace(tzinfo=ZoneInfo("UTC"))
    time_zone = AUTOPILOT_STATE_TIME_ZONES.get(
        str(dealer_state or "").strip().upper(),
        "America/New_York",
    )
    local_now = now.astimezone(ZoneInfo(time_zone))
    return local_now.weekday() < 5 and 9 <= local_now.hour < 17


def _policy_payload(decision: object) -> dict[str, object]:
    return {
        "allowed": getattr(decision, "allowed", None) is True,
        "severity": str(getattr(decision, "severity", "") or ""),
        "gate_required": getattr(decision, "gate_required", None),
        "reasons": list(getattr(decision, "reasons", None) or []),
        "policy_version": OUTBOUND_MESSAGE_POLICY_VERSION,
    }


def _redacted_receipt(
    *,
    receipt: LiveExecutionReceipt,
    recipient: str,
    subject: str,
    body_text: str,
) -> dict[str, object]:
    payload: dict[str, object] = {
        "provider": receipt.provider,
        "status": receipt.status,
        "provider_message_id_sha256": _sha256_text(
            receipt.provider_message_id
        ),
        "recipient_sha256": _sha256_text(recipient),
        "subject_sha256": _sha256_text(subject),
        "body_sha256": _sha256_text(body_text),
        "raw_contact_value_included": False,
        "raw_message_subject_included": False,
        "raw_message_body_included": False,
        "raw_provider_receipt_included": False,
        "external_provider_called": receipt.external_provider_called,
    }
    if receipt.internet_message_id:
        payload["internet_message_id_sha256"] = _sha256_text(
            receipt.internet_message_id
        )
    if receipt.metadata:
        payload["provider_metadata"] = dict(receipt.metadata)
    return payload


def _result_from_dispatch(
    dispatch: AutopilotDispatch,
    *,
    replayed: bool,
) -> AutopilotDispatchResult:
    if (
        dispatch.id is None
        or dispatch.conversation_id is None
        or dispatch.message_id is None
    ):
        _blocked("persisted_dispatch_incomplete")
    return AutopilotDispatchResult(
        status=dispatch.status,
        dispatch_id=dispatch.id,
        outreach_run_id=dispatch.outreach_run_id,
        target_envelope_id=dispatch.target_envelope_id,
        conversation_id=dispatch.conversation_id,
        message_id=dispatch.message_id,
        replayed=replayed,
        redacted_receipt=dict(dispatch.redacted_provider_receipt_json or {}),
    )


async def execute_autopilot_dispatch(db: AsyncSession, *, outreach_run_id: int, target_envelope_id: int, transport: AutopilotExecutionTransport, **kwargs) -> AutopilotDispatchResult:
    from services.pilot.dispatch import dispatch_with_reservation
    return await dispatch_with_reservation(db, executor=_execute_autopilot_dispatch,
        outreach_run_id=outreach_run_id, target_envelope_id=target_envelope_id, transport=transport, **kwargs)


async def _execute_autopilot_dispatch(
    db: AsyncSession,
    *,
    outreach_run_id: int,
    target_envelope_id: int,
    transport: AutopilotExecutionTransport,
    kill_switch_enabled: Callable[[], bool] | None = None,
    touch_kind: str = "kickoff",
    touch_sequence: int = 0,
    negotiation_touch_id: int | None = None,
    subject_override: str | None = None,
    body_override: str | None = None,
    source_message_id: int | None = None,
    source_quote_id: int | None = None,
    proposed_otd: float | None = None,
    business_hours_open: Callable[[datetime], bool] | None = None,
) -> AutopilotDispatchResult:
    """Validate and fulfill one digest-scoped outbound action."""

    if not isinstance(transport, AutopilotExecutionTransport):
        _blocked("autopilot_execution_transport_invalid")
    touch_kind = _status(touch_kind)
    is_negotiation_touch = touch_kind != "kickoff"
    if touch_sequence < 0:
        _blocked("invalid_touch_sequence")
    if is_negotiation_touch:
        if (
            touch_sequence < 1
            or negotiation_touch_id is None
            or not subject_override
            or not body_override
            or touch_kind
            not in {"follow_up", "tag_reply", "counter", "hold_notice"}
        ):
            _blocked("invalid_negotiation_touch")
    elif (
        touch_sequence != 0
        or negotiation_touch_id is not None
        or subject_override is not None
        or body_override is not None
    ):
        _blocked("invalid_kickoff_touch")
    kill_switch = kill_switch_enabled

    async with db.begin():
        run = await _locked_by_id(
            db,
            AutopilotOutreachRun,
            outreach_run_id,
            missing_reason="outreach_run_missing",
        )
        activation = await _locked_by_id(
            db,
            AutopilotActivationRequest,
            run.activation_request_id,
            missing_reason="activation_request_missing",
        )
        if _status(activation.status) == "cancelled":
            _blocked("activation_cancelled")
        if run.cancelled_at is not None:
            _blocked("outreach_run_cancelled")
        if _status(run.status) not in {"staged", "sent", "partially_sent"}:
            _blocked("outreach_run_not_staged")
        if (
            _status(run.status) != "sent"
            and run.expires_at is not None
            and run.expires_at <= utc_now()
        ):
            _blocked("outreach_run_expired")
        if run.forbidden_side_effects_confirmed is not True:
            _blocked("outreach_run_safety_proof_missing")
        preflight = await _locked_by_id(
            db,
            AutopilotPreflightReport,
            run.preflight_report_id,
            missing_reason="autopilot_preflight_missing",
        )
        if (
            preflight.activation_request_id != activation.id
            or preflight.buyer_id != run.buyer_id
            or preflight.vehicle_request_id != run.vehicle_request_id
            or _status(preflight.status) != "passed"
            or preflight.forbidden_side_effects_confirmed is not True
        ):
            _blocked("autopilot_preflight_not_passed")
        payment_result = await db.execute(
            select(AutopilotActivationPayment)
            .where(
                AutopilotActivationPayment.activation_request_id
                == activation.id,
            )
            .with_for_update()
        )
        payment = payment_result.scalar_one_or_none()
        payment_buyer = await _locked_by_id(
            db,
            Buyer,
            activation.buyer_id,
            missing_reason="activation_buyer_missing",
        )
        _validate_payment(
            payment,
            activation=activation,
            run=run,
            buyer=payment_buyer,
        )
        assert payment is not None

        envelope = await _locked_by_id(
            db,
            AutopilotTargetEnvelope,
            target_envelope_id,
            missing_reason="target_envelope_missing",
        )
        envelope_set = await _locked_by_id(
            db,
            AutopilotTargetEnvelopeSet,
            envelope.envelope_set_id,
            missing_reason="target_envelope_set_missing",
        )
        target_set = await _locked_by_id(
            db,
            AutopilotDealerTargetSet,
            envelope_set.target_set_id,
            missing_reason="dealer_target_set_missing",
        )
        if (
            envelope_set.outreach_run_id != run.id
            or target_set.outreach_run_id != run.id
            or envelope_set.activation_request_id != activation.id
            or target_set.activation_request_id != activation.id
        ):
            _blocked("dispatch_record_graph_mismatch")
        if (
            _status(target_set.status) != "ready"
            or _status(envelope_set.status) != "prepared"
            or target_set.forbidden_side_effects_confirmed is not True
            or envelope_set.forbidden_side_effects_confirmed is not True
        ):
            _blocked("approved_dispatch_plan_not_ready")

        (
            approval_scope,
            envelopes,
            targets,
            destinations,
        ) = await _approval_scope_from_locked_records(
            db,
            activation=activation,
            run=run,
            target_set=target_set,
            envelope_set=envelope_set,
        )
        current_envelope = envelopes.get(envelope.id)
        if current_envelope is None:
            _blocked("target_envelope_not_prepared")
        target = targets[current_envelope.target_id]

        gate = await _locked_scope_gate(
            db,
            kind=AUTOPILOT_DISPATCH_APPROVAL_KIND,
            buyer_id=run.buyer_id,
            vehicle_request_id=run.vehicle_request_id,
            reference_key="envelope_set_id",
            reference_id=envelope_set.id,
            missing_reason="outreach_plan_not_approved",
        )
        if run.approval_gate_id != gate.id:
            _blocked("outreach_plan_gate_mismatch")
        authorization_snapshot = (
            run.authorization_snapshot_json
            if isinstance(run.authorization_snapshot_json, dict)
            else {}
        )
        if (
            int(authorization_snapshot.get("approval_gate_id") or 0)
            != gate.id
            or _status(
                authorization_snapshot.get("authorization_status")
                or authorization_snapshot.get("status")
            )
            != "approved"
        ):
            _blocked("outreach_plan_approval_snapshot_mismatch")
        digest_result = await db.execute(
            select(AutopilotApprovalDigest)
            .where(AutopilotApprovalDigest.approval_gate_id == gate.id)
            .with_for_update()
        )
        persisted_digest = digest_result.scalar_one_or_none()
        digest_validation = validate_persisted_autopilot_approval_digest(
            approval_gate=gate,
            approval_digest_record=persisted_digest,
            current_scope=approval_scope,
        )
        if not digest_validation.valid or persisted_digest is None:
            _blocked(
                "approval_digest_invalid:"
                + ",".join(digest_validation.reasons)
            )

        existing_result = await db.execute(
            select(AutopilotDispatch)
            .where(
                AutopilotDispatch.outreach_run_id == run.id,
                AutopilotDispatch.target_envelope_id == current_envelope.id,
                AutopilotDispatch.touch_sequence == touch_sequence,
            )
            .with_for_update()
        )
        existing = existing_result.scalar_one_or_none()
        if existing is not None:
            if existing.status == "sent":
                return _result_from_dispatch(existing, replayed=True)
            _blocked(f"dispatch_already_{existing.status}")

        channel = _canonical_channel(current_envelope.channel)
        if channel not in {"email", "webform"}:
            _blocked("dispatch_channel_not_supported")
        if channel not in transport.supported_channels:
            _blocked("transport_channel_mismatch")
        dealer = await _locked_by_id(
            db,
            Dealer,
            current_envelope.dealer_id,
            missing_reason="dealer_missing",
        )
        if (
            dealer.active is not True
            or dealer.do_not_call is True
            or target.dealer_id != dealer.id
        ):
            _blocked("dealer_not_dispatchable")

        recipient = destinations[current_envelope.id]
        subject = str(
            subject_override
            if is_negotiation_touch
            else current_envelope.subject_preview
            or ""
        ).strip()
        body_text = ensure_disclosure(
            body_override
            if is_negotiation_touch
            else current_envelope.body_preview
        )
        if DISCLOSURE_FOOTER not in body_text:
            _blocked("current_disclosure_footer_missing")
        if is_negotiation_touch:
            if business_hours_open is None:
                business_hours_open = lambda when: (
                    autopilot_business_hours_open(when, dealer.state)
                )
            business_hours_value = business_hours_open(utc_now())
            if inspect.isawaitable(business_hours_value):
                _blocked("invalid_business_hours_callback")
            if business_hours_value is not True:
                _blocked("outside_autopilot_business_hours")
            sent_touch_count_result = await db.execute(
                select(func.count(AutopilotDispatch.id)).where(
                    AutopilotDispatch.outreach_run_id == run.id,
                    AutopilotDispatch.target_envelope_id
                    == current_envelope.id,
                    AutopilotDispatch.status == "sent",
                )
            )
            if (
                int(sent_touch_count_result.scalar_one())
                >= AUTOPILOT_MAX_TOTAL_TOUCHES_PER_DEALER
            ):
                _blocked("dealer_touch_cap_reached")
            if touch_kind == "counter":
                if proposed_otd is None or not math.isfinite(proposed_otd):
                    _blocked("counter_amount_invalid")
                target_cents = round(float(approval_scope.target_otd) * 100)
                walk_away_cents = round(
                    float(approval_scope.walk_away_otd) * 100
                )
                proposed_cents = round(float(proposed_otd) * 100)
                if not (
                    target_cents <= proposed_cents <= walk_away_cents
                ):
                    _blocked("counter_outside_approved_envelope")
            elif proposed_otd is not None:
                _blocked("counter_amount_on_non_counter_touch")

        fresh_policy = await policy_service.evaluate_outbound_message(
            subject=subject,
            body=body_text,
            channel=channel,
        )
        if (
            fresh_policy.allowed is not True
            or fresh_policy.gate_required is not None
            or fresh_policy.requires_buyer_approval is True
        ):
            _blocked(
                "fresh_policy_blocked:"
                + ",".join(fresh_policy.reasons or ["policy_blocked"])
            )

        vehicle_request = await _locked_by_id(
            db,
            VehicleRequest,
            run.vehicle_request_id,
            missing_reason="vehicle_request_missing",
        )
        launch_snapshot = (
            current_envelope.metadata_json.get("launch_eligibility")
            if isinstance(current_envelope.metadata_json, dict)
            else None
        )
        if (
            _status(current_envelope.launch_eligibility_status) != "eligible"
            or not isinstance(launch_snapshot, dict)
            or launch_snapshot.get("allowed") is not True
            or _status(launch_snapshot.get("status")) != "eligible"
        ):
            _blocked("dispatch_launch_eligibility_blocked")

        recipient_hash = _sha256_text(recipient)
        if await _suppression_exists(
            db,
            buyer_id=run.buyer_id,
            dealer_id=dealer.id,
            recipient_hash=recipient_hash,
            channel=channel,
            now=utc_now(),
        ):
            _blocked("dealer_or_contact_suppressed")

        webform_recipe = (
            await _locked_webform_recipe(
                db,
                dealer=dealer,
                target=target,
                target_url=recipient,
            )
            if channel == "webform"
            else None
        )

        now = utc_now()
        cap_buckets = await _lock_available_cap_buckets(
            db,
            now=now,
            dealer_id=dealer.id,
            vehicle_request_id=run.vehicle_request_id,
        )
        dispatch = AutopilotDispatch(
            buyer_id=run.buyer_id,
            vehicle_request_id=run.vehicle_request_id,
            outreach_run_id=run.id,
            target_envelope_id=current_envelope.id,
            approval_digest_id=persisted_digest.id,
            approval_gate_id=gate.id,
            dealer_id=dealer.id,
            payment_source_type="autopilot_activation_payment",
            activation_payment_id=payment.id,
            purchase_id=None,
            channel=channel,
            status="claimed",
            negotiation_touch_id=negotiation_touch_id,
            touch_kind=touch_kind,
            touch_sequence=touch_sequence,
            source_message_id=source_message_id,
            source_quote_id=source_quote_id,
            proposed_otd=proposed_otd,
            idempotency_key=_dispatch_idempotency_key(
                run_id=run.id,
                envelope_id=current_envelope.id,
                approval_digest=persisted_digest.approval_digest,
                touch_sequence=touch_sequence,
                touch_kind=touch_kind,
            ),
            attempt_count=1,
            claim_token_hash=_sha256_text(
                f"{run.id}:{current_envelope.id}:{now.isoformat()}"
            ),
            disclosure_version=AUTOPILOT_DISPATCH_DISCLOSURE_VERSION,
            composed_payload_digest=_sha256_text(
                f"{recipient}\n{subject}\n{body_text}"
            ),
            provider_name=transport.provider,
            claimed_at=now,
        )
        db.add(dispatch)
        await db.flush()
        for bucket, slot_number in cap_buckets:
            db.add(
                AutopilotDispatchCapReservation(
                    dispatch_id=dispatch.id,
                    cap_bucket_id=bucket.id,
                    scope=bucket.scope,
                    slot_number=slot_number,
                    reserved_at=now,
                )
            )

        conversation_result = await db.execute(
            select(Conversation)
            .join(Message, Message.conversation_id == Conversation.id)
            .where(
                Conversation.buyer_id == run.buyer_id,
                Conversation.vehicle_request_id == run.vehicle_request_id,
                Conversation.dealer_id == dealer.id,
                Conversation.channel == ConversationChannel(channel),
                Message.autopilot_outreach_run_id == run.id,
                Message.autopilot_dealer_target_id == target.id,
            )
            .order_by(Conversation.id.desc())
            .with_for_update()
            .limit(1)
        )
        conversation = conversation_result.scalar_one_or_none()
        if conversation is None:
            conversation = Conversation(
                buyer_id=run.buyer_id,
                dealer_id=dealer.id,
                vehicle_request_id=run.vehicle_request_id,
                channel=ConversationChannel(channel),
                state=ConversationState.DRAFTING,
                subject_line=subject,
                dealer_email=recipient if channel == "email" else None,
                channel_strategy=f"autopilot_{transport.provider}_dispatch",
                preferred_record_channel=channel,
                disclosure_version=AUTOPILOT_DISPATCH_DISCLOSURE_VERSION,
            )
            db.add(conversation)
            await db.flush()

        message = Message(
            conversation_id=conversation.id,
            autopilot_outreach_run_id=run.id,
            autopilot_dealer_target_id=target.id,
            buyer_id=run.buyer_id,
            provider=transport.provider,
            direction=MessageDirection.OUTBOUND,
            channel=ConversationChannel(channel),
            subject=subject,
            body_text=body_text,
            body_html=None,
            to_address=recipient,
            external_to=recipient,
            raw_payload={
                "autopilot_dispatch": {
                    "dispatch_id": dispatch.id,
                    "negotiation_touch_id": negotiation_touch_id,
                    "touch_kind": touch_kind,
                    "touch_sequence": touch_sequence,
                    "approval_digest_id": persisted_digest.id,
                    "provider": transport.provider,
                    "raw_provider_receipt_included": False,
                }
            },
            delivery_status="sending",
            parse_status="not_applicable",
            policy_decision_json=_policy_payload(fresh_policy),
            policy_status="allowed",
            requires_buyer_approval=False,
            approval_gate_id=gate.id,
            intent=(
                "autopilot_initial_outreach"
                if not is_negotiation_touch
                else f"autopilot_{touch_kind}"
            ),
        )
        db.add(message)
        await db.flush()
        webform_attempt: WebformAttempt | None = None
        if channel == "webform":
            assert webform_recipe is not None
            webform_attempt = WebformAttempt(
                conversation_id=conversation.id,
                dealer_id=dealer.id,
                dealer_contact_point_id=target.contact_point_id,
                webform_recipe_id=webform_recipe.id,
                provider=transport.provider,
                status="sending",
                request_payload_json={
                    "autopilot_dispatch_id": dispatch.id,
                    "target_url_sha256": _sha256_text(recipient),
                    "subject_sha256": _sha256_text(subject),
                    "body_sha256": _sha256_text(body_text),
                    "recipe_id": webform_recipe.id,
                    "raw_contact_value_included": False,
                    "raw_message_subject_included": False,
                    "raw_message_body_included": False,
                    "raw_form_fields_included": False,
                },
                result_json={},
            )
            db.add(webform_attempt)
            await db.flush()
        dispatch.conversation_id = conversation.id
        dispatch.message_id = message.id
        dispatch.status = "sending"
        dispatch.sending_at = utc_now()
        run.status = "executing"
        await db.flush()

        # This is intentionally the last gate before the only transport call.
        if run.cancelled_at is not None:
            _blocked("outreach_run_cancelled")
        if is_negotiation_touch:
            final_business_hours_value = business_hours_open(utc_now())
            if inspect.isawaitable(final_business_hours_value):
                _blocked("invalid_business_hours_callback")
            if final_business_hours_value is not True:
                _blocked("outside_autopilot_business_hours")
        final_config = autopilot_stripe_config()
        kill_switch_value = (
            final_config.global_kill_switch
            if transport.network_delivery or kill_switch is None
            else kill_switch()
        )
        if inspect.isawaitable(kill_switch_value):
            _blocked("invalid_kill_switch_callback")
        if kill_switch_value is not False:
            _blocked("autopilot_global_kill_switch_enabled")
        if transport.network_delivery:
            if final_config.live_outreach_enabled is not True:
                _blocked("autopilot_live_outreach_disabled")
            if final_config.channel_live_flags.get(channel) is not True:
                _blocked(f"autopilot_{channel}_live_disabled")
            if (
                final_config.gate_enabled is not True
                and final_config.internal_canary_enabled is not True
            ):
                _blocked("autopilot_internal_canary_required")

        if (
            transport.network_delivery
            or final_config.internal_canary_enabled
        ):
            purchase_state = str(
                vehicle_request.purchase_state or ""
            ).strip().upper()
            allowed_states = {
                str(state).strip().upper()
                for state in final_config.allowed_states
                if str(state).strip()
            }
            allowed_channels = {
                _canonical_channel(allowed_channel)
                for allowed_channel in final_config.allowed_channels
                if _canonical_channel(allowed_channel)
            }
            if (
                not allowed_states
                or purchase_state not in allowed_states
            ):
                _blocked("dispatch_state_not_allowlisted")
            if (
                not allowed_channels
                or channel not in allowed_channels
            ):
                _blocked("dispatch_channel_not_allowlisted")

        if final_config.internal_canary_enabled:
            normalized_recipient = _normalized_destination(
                recipient,
                channel=channel,
            )
            allowed_recipients = {
                normalized
                for target in final_config.internal_canary_targets
                if (
                    normalized := _normalized_destination(
                        target,
                        channel=channel,
                    )
                )
            }
            if (
                not normalized_recipient
                or normalized_recipient not in allowed_recipients
            ):
                _blocked("dispatch_recipient_not_allowlisted")

        if await _suppression_exists(
            db,
            buyer_id=run.buyer_id,
            dealer_id=dealer.id,
            recipient_hash=recipient_hash,
            channel=channel,
            now=utc_now(),
        ):
            _blocked("dealer_or_contact_suppressed")

        try:
            receipt = await transport.deliver(
                LiveExecutionRequest(
                    idempotency_key=dispatch.idempotency_key,
                    channel=channel,
                    destination=recipient,
                    subject=subject,
                    body_text=body_text,
                    conversation_id=conversation.id,
                    message_id=message.id,
                    dealer_id=dealer.id,
                    vehicle_request_id=run.vehicle_request_id,
                    webform_target_url=(
                        recipient if channel == "webform" else None
                    ),
                    webform_recipe_json=(
                        dict(webform_recipe.recipe_json or {})
                        if webform_recipe is not None
                        else {}
                    ),
                    webform_attempt_id=(
                        webform_attempt.id
                        if webform_attempt is not None
                        else None
                    ),
                )
            )
            if (
                receipt.provider != transport.provider
                or not receipt.provider_message_id
                or receipt.external_provider_called
                is not transport.network_delivery
                or (
                    channel == "email"
                    and receipt.status not in {"sent", "queued"}
                )
                or (
                    channel == "webform"
                    and receipt.status != "submitted"
                )
            ):
                raise LiveExecutionDeliveryUnknown(
                    "execution_provider_receipt_invalid"
                )
        except LiveExecutionDeliveryUnknown:
            unknown_at = utc_now()
            redacted_unknown_receipt = {
                "provider": transport.provider,
                "status": "delivery_unknown",
                "recipient_sha256": _sha256_text(recipient),
                "subject_sha256": _sha256_text(subject),
                "body_sha256": _sha256_text(body_text),
                "raw_contact_value_included": False,
                "raw_message_subject_included": False,
                "raw_message_body_included": False,
                "raw_provider_receipt_included": False,
                "external_provider_called": bool(
                    transport.network_delivery
                ),
                "failure_code": "provider_delivery_outcome_unknown",
            }
            dispatch.status = "delivery_unknown"
            dispatch.last_error_code = "provider_delivery_outcome_unknown"
            dispatch.redacted_provider_receipt_json = (
                redacted_unknown_receipt
            )
            dispatch.lease_expires_at = None
            message.delivery_status = "delivery_unknown"
            message.raw_payload = {
                **dict(message.raw_payload or {}),
                "delivery_outcome": "unknown",
            }
            if webform_attempt is not None:
                webform_attempt.status = "delivery_unknown"
                webform_attempt.result_json = redacted_unknown_receipt
            run.status = "failed"
            run.side_effect_counts_json = {
                **dict(run.side_effect_counts_json or {}),
                "dispatches_sent": 0,
                "conversations_created_or_reused": 1,
                "messages_created": 1,
                "delivery_events_created": 0,
                "webform_attempts_created": int(
                    webform_attempt is not None
                ),
                "external_provider_calls": int(
                    transport.network_delivery
                ),
                "stub_transport_calls": 0,
                "delivery_unknown": 1,
            }
            run.updated_at = unknown_at
            await db.flush()
            return _result_from_dispatch(dispatch, replayed=False)
        except LiveExecutionProviderError as exc:
            _blocked(f"execution_provider_failed:{exc}")

        sent_at = utc_now()
        redacted_receipt = _redacted_receipt(
            receipt=receipt,
            recipient=recipient,
            subject=subject,
            body_text=body_text,
        )
        message.provider_message_id = receipt.provider_message_id
        message.external_message_id = receipt.provider_message_id
        message.internet_message_id = receipt.internet_message_id
        message.delivery_status = receipt.status
        message.sent_at = sent_at
        conversation.state = ConversationState.AWAITING_DEALER
        conversation.last_message_at = sent_at
        conversation.policy_snapshot_json = _policy_payload(fresh_policy)
        if not is_negotiation_touch:
            target.outbound_message_id = message.id
            target.outreach_sent_at = sent_at
            target.outcome_status = "outreach_sent"
        target.metadata_json = {
            **dict(target.metadata_json or {}),
            "autopilot_dispatch_id": dispatch.id,
            "latest_autopilot_dispatch_id": dispatch.id,
        }
        dispatch.status = "sent"
        dispatch.provider_message_id_hash = _sha256_text(
            receipt.provider_message_id
        )
        dispatch.redacted_provider_receipt_json = redacted_receipt
        dispatch.sent_at = sent_at
        dispatch.lease_expires_at = None
        if channel == "email":
            db.add(
                EmailDeliveryEvent(
                    message_id=message.id,
                    provider=transport.provider,
                    event_type=receipt.status,
                    provider_event_id=receipt.provider_message_id,
                    occurred_at=sent_at,
                    payload_json=redacted_receipt,
                )
            )
        else:
            assert webform_attempt is not None
            webform_attempt.status = receipt.status
            webform_attempt.result_json = redacted_receipt
            webform_attempt.submitted_at = sent_at

        sent_count_result = await db.execute(
            select(func.count(AutopilotDispatch.id)).where(
                AutopilotDispatch.outreach_run_id == run.id,
                AutopilotDispatch.status == "sent",
                AutopilotDispatch.touch_sequence == 0,
                AutopilotDispatch.target_envelope_id.in_(
                    sorted(envelopes),
                ),
            )
        )
        sent_count = int(sent_count_result.scalar_one())
        # The just-flushed row is visible to this transaction.
        run.status = (
            "sent" if sent_count >= len(envelopes) else "partially_sent"
        )
        run.side_effect_counts_json = {
            **dict(run.side_effect_counts_json or {}),
            "dispatches_sent": sent_count,
            "conversations_created_or_reused": 1,
            "messages_created": sent_count,
            "delivery_events_created": (
                sent_count if channel == "email" else 0
            ),
            "webform_attempts_created": (
                sent_count if channel == "webform" else 0
            ),
            "external_provider_calls": (
                sent_count if transport.network_delivery else 0
            ),
            "stub_transport_calls": (
                sent_count if transport.network_delivery is False else 0
            ),
        }
        await db.flush()
        result = _result_from_dispatch(dispatch, replayed=False)

    return result


async def execute_autopilot_run(
    db: AsyncSession,
    *,
    outreach_run_id: int,
    transport: AutopilotExecutionTransport,
    kill_switch_enabled: Callable[[], bool] | None = None,
) -> AutopilotRunDispatchResult:
    """Fulfill every prepared envelope, stopping safely on the first block."""

    async with db.begin():
        envelope_ids_result = await db.execute(
            select(AutopilotTargetEnvelope.id)
            .join(
                AutopilotTargetEnvelopeSet,
                AutopilotTargetEnvelopeSet.id
                == AutopilotTargetEnvelope.envelope_set_id,
            )
            .where(
                AutopilotTargetEnvelopeSet.outreach_run_id == outreach_run_id,
                AutopilotTargetEnvelope.status == "prepared",
            )
            .order_by(AutopilotTargetEnvelope.id.asc())
        )
        envelope_ids = list(envelope_ids_result.scalars().all())
    if not envelope_ids:
        _blocked("prepared_target_envelopes_missing")

    dispatches: list[AutopilotDispatchResult] = []
    for envelope_id in envelope_ids:
        try:
            dispatch_result = await execute_autopilot_dispatch(
                db,
                outreach_run_id=outreach_run_id,
                target_envelope_id=envelope_id,
                transport=transport,
                kill_switch_enabled=kill_switch_enabled,
            )
            dispatches.append(dispatch_result)
            if dispatch_result.status != "sent":
                terminal_run = await db.get(
                    AutopilotOutreachRun,
                    outreach_run_id,
                )
                if terminal_run is not None:
                    await enqueue_run_completion_notification(
                        db,
                        outreach_run=terminal_run,
                    )
                    await db.commit()
                return AutopilotRunDispatchResult(
                    status="failed",
                    outreach_run_id=outreach_run_id,
                    dispatches=tuple(dispatches),
                    blocked_reason="provider_delivery_outcome_unknown",
                )
        except AutopilotDispatchBlocked as exc:
            if dispatches:
                terminal_run = await db.get(
                    AutopilotOutreachRun,
                    outreach_run_id,
                )
                if (
                    terminal_run is not None
                    and terminal_run.status == "partially_sent"
                ):
                    await enqueue_run_completion_notification(
                        db,
                        outreach_run=terminal_run,
                    )
                    await db.commit()
            return AutopilotRunDispatchResult(
                status="partially_sent" if dispatches else "blocked",
                outreach_run_id=outreach_run_id,
                dispatches=tuple(dispatches),
                blocked_reason=exc.reason_code,
            )

    terminal_run = await db.get(AutopilotOutreachRun, outreach_run_id)
    if terminal_run is not None:
        await enqueue_run_completion_notification(
            db,
            outreach_run=terminal_run,
        )
        await db.commit()
    return AutopilotRunDispatchResult(
        status="sent",
        outreach_run_id=outreach_run_id,
        dispatches=tuple(dispatches),
    )


async def execute_autopilot_stub_dispatch(
    db: AsyncSession,
    *,
    outreach_run_id: int,
    target_envelope_id: int,
    transport: StubEmailTransport,
    kill_switch_enabled: Callable[[], bool] | None = None,
    touch_kind: str = "kickoff",
    touch_sequence: int = 0,
    negotiation_touch_id: int | None = None,
    subject_override: str | None = None,
    body_override: str | None = None,
    source_message_id: int | None = None,
    source_quote_id: int | None = None,
    proposed_otd: float | None = None,
    business_hours_open: Callable[[datetime], bool] | None = None,
) -> AutopilotDispatchResult:
    if type(transport) is not StubEmailTransport:
        _blocked("stub_transport_required")
    return await execute_autopilot_dispatch(
        db,
        outreach_run_id=outreach_run_id,
        target_envelope_id=target_envelope_id,
        transport=transport,
        kill_switch_enabled=kill_switch_enabled,
        touch_kind=touch_kind,
        touch_sequence=touch_sequence,
        negotiation_touch_id=negotiation_touch_id,
        subject_override=subject_override,
        body_override=body_override,
        source_message_id=source_message_id,
        source_quote_id=source_quote_id,
        proposed_otd=proposed_otd,
        business_hours_open=business_hours_open,
    )


async def execute_autopilot_stub_run(
    db: AsyncSession,
    *,
    outreach_run_id: int,
    transport: StubEmailTransport,
    kill_switch_enabled: Callable[[], bool] | None = None,
) -> AutopilotRunDispatchResult:
    if type(transport) is not StubEmailTransport:
        _blocked("stub_transport_required")
    return await execute_autopilot_run(
        db,
        outreach_run_id=outreach_run_id,
        transport=transport,
        kill_switch_enabled=kill_switch_enabled,
    )


__all__ = [
    "AUTOPILOT_DEALER_DAILY_CAP",
    "AUTOPILOT_DISPATCH_DISCLOSURE_VERSION",
    "AUTOPILOT_GLOBAL_DAILY_CAP",
    "AUTOPILOT_MAX_TOTAL_TOUCHES_PER_DEALER",
    "AUTOPILOT_REQUEST_DAILY_CAP",
    "AutopilotDispatchBlocked",
    "AutopilotDispatchResult",
    "AutopilotRunDispatchResult",
    "StubEmailReceipt",
    "StubEmailRequest",
    "StubEmailTransport",
    "autopilot_business_hours_open",
    "execute_autopilot_dispatch",
    "execute_autopilot_run",
    "execute_autopilot_stub_dispatch",
    "execute_autopilot_stub_run",
]
