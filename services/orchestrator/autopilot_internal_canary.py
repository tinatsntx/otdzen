from __future__ import annotations

from dataclasses import dataclass
import hashlib
import os

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.time import utc_now
from packages.db.models import (
    AutopilotActivationPayment,
    AutopilotActivationRequest,
    AutopilotDealerTarget,
    AutopilotDealerTargetSet,
    AutopilotOutreachRun,
    AutopilotTargetEnvelope,
    AutopilotTargetEnvelopeSet,
    Buyer,
    Dealer,
    DealerContactPoint,
    VehicleRequest,
)
from services.api.internal_records import (
    is_internal_comp_buyer_record,
    is_internal_dealer_record,
)
from services.billing.autopilot_activation import (
    autopilot_stripe_config,
    is_internal_comp_activation_payment,
)
from services.orchestrator.autopilot_activation import (
    build_autopilot_kickoff_draft,
)
from services.orchestrator.autopilot_envelopes import (
    AutopilotEnvelopeError,
    build_autopilot_target_envelope_set,
    latest_autopilot_target_envelope_set_for_target_set,
    load_autopilot_target_envelopes,
)
from services.orchestrator.autopilot_targeting import (
    autopilot_targeting_side_effect_counts,
    autopilot_targeting_side_effect_delta,
    load_autopilot_dealer_targets,
)
from services.policy.launch_eligibility import (
    AUTOPILOT_LIVE_DISCLOSURE_VERSION,
    evaluate_autopilot_launch_eligibility,
)


INTERNAL_CANARY_PLAN_VERSION = "autopilot-internal-canary-plan-v1"
INTERNAL_CANARY_DEALER_DOMAIN = "internal-canary.otdzen.com"
INTERNAL_CANARY_DEALER_NAME = "OTDZEN Internal QA Canary"


class AutopilotInternalCanaryError(ValueError):
    def __init__(self, reason_code: str):
        super().__init__(reason_code)
        self.reason_code = reason_code


@dataclass(frozen=True)
class InternalCanaryContact:
    recipient: str
    recipient_sha256: str
    dealer: Dealer
    contact_point: DealerContactPoint
    created: bool


@dataclass(frozen=True)
class InternalCanaryPlanRecords:
    contact: InternalCanaryContact
    target_set: AutopilotDealerTargetSet
    envelope_set: AutopilotTargetEnvelopeSet
    target: AutopilotDealerTarget
    envelope: AutopilotTargetEnvelope
    created: bool
    outbound_side_effect_delta: dict[str, object]


def _normalized_recipient(value: str) -> str:
    normalized = str(value or "").strip().lower()
    if (
        not normalized
        or normalized.count("@") != 1
        or normalized.startswith("@")
        or not normalized.endswith("@otdzen.com")
    ):
        raise AutopilotInternalCanaryError(
            "internal_canary_recipient_not_otdzen_owned"
        )
    return normalized


def _recipient_sha256(recipient: str) -> str:
    return hashlib.sha256(recipient.encode("utf-8")).hexdigest()


def _assert_safe_canary_runtime(recipient: str) -> None:
    config = autopilot_stripe_config()
    if config.internal_canary_enabled is not True:
        raise AutopilotInternalCanaryError("internal_canary_not_enabled")
    allowed_recipients = {
        _normalized_recipient(target)
        for target in config.internal_canary_targets
    }
    if allowed_recipients != {recipient}:
        raise AutopilotInternalCanaryError(
            "internal_canary_recipient_allowlist_mismatch"
        )
    provider = (
        os.getenv("OTDZEN_AUTOPILOT_EXECUTION_PROVIDER", "stub")
        .strip()
        .lower()
        .replace("-", "_")
    )
    if (
        provider != "stub"
        or config.live_outreach_enabled is not False
        or config.global_kill_switch is not True
        or any(config.channel_live_flags.values())
    ):
        raise AutopilotInternalCanaryError(
            "internal_canary_plan_runtime_not_stub_safe"
        )


def _assert_internal_comp_context(
    *,
    activation: AutopilotActivationRequest,
    payment: AutopilotActivationPayment | None,
    buyer: Buyer,
    vehicle_request: VehicleRequest,
) -> None:
    if (
        activation.buyer_id != buyer.id
        or activation.vehicle_request_id != vehicle_request.id
        or vehicle_request.buyer_id != buyer.id
    ):
        raise AutopilotInternalCanaryError(
            "internal_canary_activation_scope_mismatch"
        )
    if buyer.active is not True or not is_internal_comp_buyer_record(buyer):
        raise AutopilotInternalCanaryError(
            "internal_canary_internal_buyer_required"
        )
    if (
        payment is None
        or payment.activation_request_id != activation.id
        or payment.buyer_id != buyer.id
        or payment.vehicle_request_id != vehicle_request.id
        or not is_internal_comp_activation_payment(payment)
    ):
        raise AutopilotInternalCanaryError(
            "internal_canary_paid_comp_required"
        )


async def prepare_internal_canary_contact_and_draft(
    db: AsyncSession,
    *,
    activation: AutopilotActivationRequest,
    payment: AutopilotActivationPayment | None,
    buyer: Buyer,
    vehicle_request: VehicleRequest,
    recipient: str,
) -> InternalCanaryContact:
    normalized_recipient = _normalized_recipient(recipient)
    _assert_safe_canary_runtime(normalized_recipient)
    _assert_internal_comp_context(
        activation=activation,
        payment=payment,
        buyer=buyer,
        vehicle_request=vehicle_request,
    )

    dealer_result = await db.execute(
        select(Dealer)
        .where(
            Dealer.primary_domain == INTERNAL_CANARY_DEALER_DOMAIN,
            Dealer.contact_email == normalized_recipient,
        )
        .order_by(Dealer.id.asc())
        .limit(1)
    )
    dealer = dealer_result.scalar_one_or_none()
    created = dealer is None
    if dealer is None:
        dealer = Dealer(
            rooftop_name=INTERNAL_CANARY_DEALER_NAME,
            group_name=INTERNAL_CANARY_DEALER_NAME,
            state=str(vehicle_request.purchase_state or buyer.home_state or "")
            .strip()
            .upper(),
            city="Internal QA",
            franchise_brand=str(vehicle_request.make or "").strip(),
            primary_domain=INTERNAL_CANARY_DEALER_DOMAIN,
            contact_name="OTDZEN QA Inbox",
            contact_email=normalized_recipient,
            response_score=1.0,
            active=True,
            do_not_call=False,
            suppress_voice=True,
            voice_suppression_reason="Internal email canary only",
            voice_suppression_source=INTERNAL_CANARY_PLAN_VERSION,
            voice_suppressed_at=utc_now(),
        )
        db.add(dealer)
        await db.flush()
    if not is_internal_dealer_record(dealer):
        raise AutopilotInternalCanaryError(
            "internal_canary_dealer_marker_missing"
        )

    contact_result = await db.execute(
        select(DealerContactPoint)
        .where(
            DealerContactPoint.dealer_id == dealer.id,
            DealerContactPoint.channel == "email",
            DealerContactPoint.contact_value == normalized_recipient,
        )
        .order_by(DealerContactPoint.id.asc())
        .limit(1)
    )
    contact_point = contact_result.scalar_one_or_none()
    if contact_point is None:
        created = True
        contact_point = DealerContactPoint(
            dealer_id=dealer.id,
            channel="email",
            label="OTDZEN internal canary inbox",
            contact_value=normalized_recipient,
            contact_role="internal_qa",
            route_priority=1,
            score=1.0,
            discovery_source=INTERNAL_CANARY_PLAN_VERSION,
            metadata_json={
                "internal_canary": True,
                "otdzen_owned": True,
                "recipient_sha256": _recipient_sha256(normalized_recipient),
                "outbound_created": False,
            },
            is_active=True,
            last_verified_at=utc_now(),
        )
        db.add(contact_point)
        await db.flush()
    elif contact_point.is_active is not True:
        raise AutopilotInternalCanaryError(
            "internal_canary_contact_inactive"
        )

    recipient_hash = _recipient_sha256(normalized_recipient)
    plan = (
        dict(activation.kickoff_plan_json)
        if isinstance(activation.kickoff_plan_json, dict)
        else {}
    )
    marker = (
        plan.get("internal_canary_plan")
        if isinstance(plan.get("internal_canary_plan"), dict)
        else {}
    )
    packet = (
        plan.get("kickoff_draft_packet")
        if isinstance(plan.get("kickoff_draft_packet"), dict)
        else {}
    )
    if not (
        marker.get("version") == INTERNAL_CANARY_PLAN_VERSION
        and marker.get("recipient_sha256") == recipient_hash
        and packet.get("draft_status") == "prepared"
    ):
        dealer_summary = {
            "source": INTERNAL_CANARY_PLAN_VERSION,
            "available_dealer_count": 1,
            "matching_dealer_count": 1,
            "conversation_count": 0,
            "internal_canary": True,
            "recipient_sha256": recipient_hash,
            "raw_recipient_included": False,
        }
        packet = build_autopilot_kickoff_draft(
            vehicle_request=vehicle_request,
            dealer_set_summary=dealer_summary,
            prepared_at=utc_now().isoformat(),
            activation_request_id=activation.id,
        )
        if packet.get("draft_status") != "prepared":
            raise AutopilotInternalCanaryError(
                "internal_canary_kickoff_draft_not_ready"
            )
        activation.kickoff_plan_json = {
            **plan,
            "kickoff_draft_packet": packet,
            "internal_canary_plan": {
                "version": INTERNAL_CANARY_PLAN_VERSION,
                "recipient_sha256": recipient_hash,
                "dealer_id": dealer.id,
                "contact_point_id": contact_point.id,
                "raw_recipient_included": False,
                "outbound_created": False,
            },
        }
        activation.updated_at = utc_now()
        await db.flush()

    return InternalCanaryContact(
        recipient=normalized_recipient,
        recipient_sha256=recipient_hash,
        dealer=dealer,
        contact_point=contact_point,
        created=created,
    )


async def prepare_internal_canary_target_plan(
    db: AsyncSession,
    *,
    activation: AutopilotActivationRequest,
    payment: AutopilotActivationPayment | None,
    buyer: Buyer,
    vehicle_request: VehicleRequest,
    run: AutopilotOutreachRun,
    contact: InternalCanaryContact,
    created_by_operator_id: int | None,
) -> InternalCanaryPlanRecords:
    _assert_safe_canary_runtime(contact.recipient)
    _assert_internal_comp_context(
        activation=activation,
        payment=payment,
        buyer=buyer,
        vehicle_request=vehicle_request,
    )
    if (
        run.activation_request_id != activation.id
        or run.buyer_id != buyer.id
        or run.vehicle_request_id != vehicle_request.id
        or run.status != "staged"
    ):
        raise AutopilotInternalCanaryError(
            "internal_canary_run_scope_mismatch"
        )

    before_counts = await autopilot_targeting_side_effect_counts(db)
    target_set_key = (
        f"{INTERNAL_CANARY_PLAN_VERSION}:target-set:{run.id}:"
        f"{contact.recipient_sha256[:24]}"
    )
    target_set_result = await db.execute(
        select(AutopilotDealerTargetSet).where(
            AutopilotDealerTargetSet.idempotency_key == target_set_key
        )
    )
    target_set = target_set_result.scalar_one_or_none()
    created = target_set is None
    if target_set is None:
        launch = await evaluate_autopilot_launch_eligibility(
            db,
            state_code=vehicle_request.purchase_state or buyer.home_state,
            channel="email",
            disclosure_version=AUTOPILOT_LIVE_DISCLOSURE_VERSION,
        )
        if launch.allowed is not True or launch.status != "eligible":
            raise AutopilotInternalCanaryError(
                "internal_canary_email_launch_ineligible"
            )
        target_set = AutopilotDealerTargetSet(
            buyer_id=buyer.id,
            vehicle_request_id=vehicle_request.id,
            activation_request_id=activation.id,
            outreach_run_id=run.id,
            status="ready",
            idempotency_key=target_set_key,
            source=INTERNAL_CANARY_PLAN_VERSION,
            strategy_version=INTERNAL_CANARY_PLAN_VERSION,
            target_count=1,
            included_target_count=1,
            blocked_target_count=0,
            review_required_target_count=0,
            missing_context_target_count=0,
            side_effect_counts_json={
                "all_zero": True,
                "delta": {},
                "internal_canary": True,
            },
            forbidden_side_effects_confirmed=True,
            created_by_operator_id=created_by_operator_id,
        )
        db.add(target_set)
        await db.flush()
        db.add(
            AutopilotDealerTarget(
                target_set_id=target_set.id,
                dealer_id=contact.dealer.id,
                dealer_name=contact.dealer.rooftop_name,
                channel="email",
                recommended_order=1,
                status="included",
                route_priority=1,
                trust_score=1.0,
                launch_eligibility_status=launch.status,
                contact_point_id=contact.contact_point.id,
                request_state_snapshot=vehicle_request.purchase_state,
                dealer_state_snapshot=contact.dealer.state,
                make_snapshot=vehicle_request.make,
                dealer_group_snapshot=contact.dealer.group_name,
                route_strategy_type_snapshot="internal_canary",
                route_channel_snapshot="email",
                contact_evidence_summary_json={
                    "source": INTERNAL_CANARY_PLAN_VERSION,
                    "contact_point_id": contact.contact_point.id,
                    "recipient_sha256": contact.recipient_sha256,
                    "raw_contact_value_included": False,
                },
                blocking_reasons_json=[],
                warnings_json=[],
                metadata_json={
                    "internal_canary": True,
                    "otdzen_owned_recipient": True,
                    "recipient_sha256": contact.recipient_sha256,
                    "launch_eligibility": launch.to_payload(),
                    "outreach_triggered": False,
                    "outbound_records_created": False,
                },
            )
        )
        await db.flush()

    targets = await load_autopilot_dealer_targets(
        db,
        target_set_id=target_set.id,
    )
    if (
        len(targets) != 1
        or targets[0].dealer_id != contact.dealer.id
        or targets[0].contact_point_id != contact.contact_point.id
        or targets[0].channel != "email"
    ):
        raise AutopilotInternalCanaryError(
            "internal_canary_target_set_not_isolated"
        )
    target = targets[0]

    envelope_set = await latest_autopilot_target_envelope_set_for_target_set(
        db,
        target_set_id=target_set.id,
    )
    if envelope_set is None:
        try:
            envelope_set, envelope_created = (
                await build_autopilot_target_envelope_set(
                    db,
                    target_set=target_set,
                    created_by_operator_id=created_by_operator_id,
                    allow_unapproved_target_set=True,
                    require_execution_readiness=False,
                    launch_disclosure_version=AUTOPILOT_LIVE_DISCLOSURE_VERSION,
                )
            )
        except AutopilotEnvelopeError as exc:
            raise AutopilotInternalCanaryError(
                "internal_canary_envelope_preparation_failed"
            ) from exc
        created = created or envelope_created

    envelopes = await load_autopilot_target_envelopes(
        db,
        envelope_set_id=envelope_set.id,
    )
    if (
        envelope_set.status != "prepared"
        or envelope_set.prepared_count != 1
        or len(envelopes) != 1
        or envelopes[0].status != "prepared"
        or envelopes[0].target_id != target.id
        or envelopes[0].dealer_id != contact.dealer.id
        or envelopes[0].channel != "email"
    ):
        raise AutopilotInternalCanaryError(
            "internal_canary_envelope_set_not_isolated"
        )

    after_counts = await autopilot_targeting_side_effect_counts(db)
    side_effect_delta = autopilot_targeting_side_effect_delta(
        before_counts,
        after_counts,
    )
    if side_effect_delta.get("all_zero") is not True:
        raise AutopilotInternalCanaryError(
            "internal_canary_plan_created_outbound_side_effect"
        )
    return InternalCanaryPlanRecords(
        contact=contact,
        target_set=target_set,
        envelope_set=envelope_set,
        target=target,
        envelope=envelopes[0],
        created=created or contact.created,
        outbound_side_effect_delta=side_effect_delta,
    )


__all__ = [
    "AutopilotInternalCanaryError",
    "INTERNAL_CANARY_PLAN_VERSION",
    "InternalCanaryContact",
    "InternalCanaryPlanRecords",
    "prepare_internal_canary_contact_and_draft",
    "prepare_internal_canary_target_plan",
]
