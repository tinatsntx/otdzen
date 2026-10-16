from __future__ import annotations

import os
from datetime import timedelta
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.enums import GateStatus
from packages.core.time import utc_now
from packages.db.models import (
    ApprovalGate, AutopilotActivationPayment, AutopilotActivationRequest,
    AutopilotOutreachRun, Buyer, Dealer, DealerContactPoint, VehicleRequest,
    PilotAction, PilotEngagement, PilotLaunchReview, PilotRefund,
    AutopilotApprovalDigest, AutopilotTargetEnvelope, AutopilotTargetEnvelopeSet,
)
from services.billing.autopilot_activation import payment_hold_reason, payment_on_hold
from services.orchestrator.sourcing import dealer_within_search_area, brand_matches_make
from services.pilot.contract import business_deadline, contract, digest


class PilotBlocked(ValueError):
    pass


def enum_value(value):
    return str(getattr(value, "value", value))


def frozen_scope(request: VehicleRequest, *, purchase_within_days: int, new_vehicle: bool = True) -> dict:
    return {key: getattr(request, key) for key in (
        "make", "model", "year_range", "trim", "drivetrain", "color_preferences",
        "option_constraints", "purchase_state", "search_city", "registration_zip",
        "registration_state", "radius_miles", "target_otd", "walk_away_otd",
    )} | {"finance_mode": enum_value(request.finance_mode), "new_vehicle": new_vehicle,
          "purchase_within_days": purchase_within_days, "trade_negotiation": False}


async def launch_blockers(db: AsyncSession) -> list[str]:
    reasons = []
    if os.getenv("OTDZEN_PILOT_ENABLED", "false").lower() != "true":
        reasons.append("pilot_disabled")
    reviews = (await db.execute(select(PilotLaunchReview).where(
        PilotLaunchReview.contract_sha256 == digest(contract()),
        PilotLaunchReview.revoked_at.is_(None),
        PilotLaunchReview.determination == "approved",
        PilotLaunchReview.reviewed_at <= utc_now(),
    ))).scalars().all()
    kinds = {review.kind for review in reviews if review.reviewer.strip() and review.evidence_artifact_id}
    for kind in ("qualified_texas_legal", "operational_acceptance"):
        if kind not in kinds:
            reasons.append(f"{kind}_required")
    from services.pilot.readiness import worker_readiness
    reasons.extend(worker_readiness()["reasons"])
    return reasons


async def eligibility(db: AsyncSession, buyer: Buyer, request: VehicleRequest, *, purchase_within_days: int, new_vehicle: bool = True) -> dict:
    c = contract()
    reasons = []
    if not new_vehicle:
        reasons.append("new_vehicles_only")
    if (buyer.home_state or "").upper() != "TX" or (request.purchase_state or "").upper() != "TX":
        reasons.append("texas_buyer_and_dealers_required")
    if enum_value(request.finance_mode) not in {"cash", "finance"}:
        reasons.append("cash_or_finance_only_no_lease")
    if not 1 <= purchase_within_days <= c["purchase_timeframe_days_max"]:
        reasons.append("purchase_timeframe_required")
    if not request.radius_miles or not 1 <= request.radius_miles <= c["maximum_radius_miles"]:
        reasons.append("approved_radius_required_max_250")
    if not all(str(getattr(request, key) or "").strip() for key in ("make", "model", "year_range", "trim", "drivetrain", "search_city")):
        reasons.append("complete_configuration_and_search_city_required")
    year = str(request.year_range or "")
    if len(year) != 4 or not year.isdigit():
        reasons.append("one_model_year_required")
    if not request.target_otd or not request.walk_away_otd or not 0 < request.target_otd <= request.walk_away_otd:
        reasons.append("counteroffer_bounds_required")
    dealers = []
    pairs = (await db.execute(select(Dealer, DealerContactPoint).join(
        DealerContactPoint, DealerContactPoint.dealer_id == Dealer.id
    ).where(Dealer.active.is_(True), Dealer.state == "TX", DealerContactPoint.channel == "email",
            DealerContactPoint.is_active.is_(True), DealerContactPoint.last_verified_at.is_not(None))
        .order_by(Dealer.id, DealerContactPoint.id))).all()
    seen = set()
    for dealer, contact in pairs:
        metadata = contact.metadata_json or {}
        source_url = str(metadata.get("source_url") or metadata.get("evidence_url") or "")
        source_host = (urlsplit(source_url).hostname or "").lower()
        dealer_host = (dealer.primary_domain or "").lower().removeprefix("www.")
        if not dealer_host or not (source_host == dealer_host or source_host.endswith("." + dealer_host)):
            continue
        if not source_url.startswith("https://") or contact.discovery_source not in {"dealer_website", "operator_verified", "public_dealer_website", "dealer_reply"}:
            continue
        if contact.last_verified_at < utc_now() - timedelta(days=30) or contact.last_verified_at > utc_now():
            continue
        if not contact.contact_value or "@" not in contact.contact_value or any(ch in contact.contact_value for ch in "\r\n"):
            continue
        from hashlib import sha256
        from services.orchestrator.autopilot_dispatch_executor import _suppression_exists
        if await _suppression_exists(db, buyer_id=buyer.id, dealer_id=dealer.id,
            recipient_hash=sha256(contact.contact_value.strip().lower().encode()).hexdigest(), channel="email", now=utc_now()):
            continue
        if dealer.id not in seen and brand_matches_make(dealer.franchise_brand, request.make) and dealer_within_search_area(request, "TX", dealer):
            seen.add(dealer.id)
            dealers.append({"dealer_id": dealer.id, "name": dealer.rooftop_name,
                            "contact_point_id": contact.id, "source_url": source_url})
    if not dealers:
        reasons.append("no_verified_dealer_coverage")
    return {"eligible": not reasons, "reasons": reasons, "dealers": dealers[:c["maximum_dealers"]],
            "coverage_is_not_inventory_confirmation": True, "launch_blockers": await launch_blockers(db),
            "contract": c, "contract_sha256": digest(c)}


async def locked_engagement(db: AsyncSession, engagement_id: int, buyer_id: int | None = None) -> PilotEngagement:
    query = select(PilotEngagement).where(PilotEngagement.id == engagement_id)
    if buyer_id is not None:
        query = query.where(PilotEngagement.buyer_id == buyer_id)
    existing = (await db.execute(query)).scalar_one_or_none()
    if existing is None:
        raise PilotBlocked("engagement_not_found")
    # Match executor lock ordering so cancellation waits for an in-flight send
    # without holding its payment lock while waiting for the run.
    await db.execute(select(AutopilotOutreachRun.id).where(
        AutopilotOutreachRun.activation_request_id == existing.activation_request_id
    ).order_by(AutopilotOutreachRun.id).with_for_update())
    await db.execute(select(AutopilotActivationPayment.id).where(
        AutopilotActivationPayment.activation_request_id == existing.activation_request_id
    ).with_for_update())
    row = (await db.execute(query.with_for_update().execution_options(populate_existing=True))).scalar_one_or_none()
    if row is None:
        raise PilotBlocked("engagement_not_found")
    return row


async def accept_contract(db: AsyncSession, buyer: Buyer, request: VehicleRequest, *, contract_sha256: str, purchase_within_days: int, new_vehicle: bool = True) -> PilotEngagement:
    if buyer.id != request.buyer_id:
        raise PilotBlocked("request_not_found")
    existing = (await db.execute(select(PilotEngagement).where(
        PilotEngagement.vehicle_request_id == request.id))).scalar_one_or_none()
    if existing:
        existing = await locked_engagement(db, existing.id, buyer.id)
    # Dispatch locks run, payment and engagement before VehicleRequest.
    locked_request = (await db.execute(select(VehicleRequest).where(
        VehicleRequest.id == request.id).with_for_update()
        .execution_options(populate_existing=True))).scalar_one_or_none()
    if locked_request is None or locked_request.buyer_id != buyer.id:
        raise PilotBlocked("request_not_found")
    request = locked_request
    c = contract()
    if digest(c) != contract_sha256:
        raise PilotBlocked("contract_changed_review_again")
    ready = await eligibility(db, buyer, request, purchase_within_days=purchase_within_days, new_vehicle=new_vehicle)
    if not ready["eligible"]:
        raise PilotBlocked(",".join(ready["reasons"]))
    scope = frozen_scope(request, purchase_within_days=purchase_within_days, new_vehicle=new_vehicle)
    if existing is None:
        # Another acceptance may have committed while we waited for the
        # vehicle lock. Never acquire its run lock under this vehicle lock.
        appeared = (await db.execute(select(PilotEngagement).where(
            PilotEngagement.vehicle_request_id == request.id))).scalar_one_or_none()
        if appeared:
            if (appeared.buyer_id == buyer.id and not appeared.cancelled_at
                    and appeared.contract_version == c["version"]
                    and digest(appeared.contract_snapshot) == digest(c)
                    and appeared.scope_sha256 == digest(scope)):
                return appeared
            raise PilotBlocked("contract_accept_retry")
    if existing:
        payment = (await db.execute(select(AutopilotActivationPayment).where(
            AutopilotActivationPayment.activation_request_id == existing.activation_request_id
        ).with_for_update())).scalar_one_or_none()
        same_terms = existing.contract_version == c["version"] and digest(existing.contract_snapshot) == digest(c)
        if existing.scope_sha256 == digest(scope) and same_terms and not existing.cancelled_at:
            return existing
        if (existing.started_at or existing.first_outreach_at or existing.completed_at or existing.cancelled_at
                or (payment and payment.status in {"paid", "captured", "authorized", "refunded", "credit_issued"})):
            raise PilotBlocked("new_engagement_required")
        # Close the old Stripe link before replacing the accepted terms. A
        # checkout still open for the old snapshot must never pay against the
        # newly accepted engagement.
        if payment and payment.status == "checkout_created" and payment.checkout_session_id:
            from services.billing.autopilot_activation import _invalidate_blocked_checkout, autopilot_stripe_config
            await _invalidate_blocked_checkout(db, payment, autopilot_stripe_config())
            if payment.status != "expired":
                raise PilotBlocked("checkout_expiration_requires_review")
        # The old digest remains in the existing approval/audit records. The
        # paid scope may not change silently; terminate old outreach runs first.
        await stop_runs(db, existing)
        existing.contract_version = c["version"]
        existing.contract_snapshot = c
        existing.scope_snapshot = scope
        existing.scope_sha256 = digest(scope)
        existing.accepted_at = utc_now()
        existing.authorized_at = None
        existing.approval_gate_id = None
        existing.authorized_dealer_ids = []
        existing.started_at = existing.collection_due_at = existing.delivery_due_at = None
        existing.status = "awaiting_payment"
        return existing
    activation = (await db.execute(select(AutopilotActivationRequest).where(AutopilotActivationRequest.vehicle_request_id == request.id))).scalar_one_or_none()
    if activation is None:
        activation = AutopilotActivationRequest(buyer_id=buyer.id, vehicle_request_id=request.id, status="requested")
        db.add(activation)
        await db.flush()
    elif activation.buyer_id != buyer.id:
        raise PilotBlocked("activation_scope_mismatch")
    # Existing paid entitlements cannot be re-contracted implicitly.
    historical_payment = (await db.execute(select(AutopilotActivationPayment).where(
        AutopilotActivationPayment.activation_request_id == activation.id,
        AutopilotActivationPayment.status.in_(["paid", "authorized", "captured", "refunded"]),
    ))).scalar_one_or_none()
    if historical_payment:
        raise PilotBlocked("historical_payment_requires_explicit_migration_review")
    row = PilotEngagement(buyer_id=buyer.id, vehicle_request_id=request.id, activation_request_id=activation.id,
                          contract_version=c["version"], contract_snapshot=c, scope_snapshot=scope, scope_sha256=digest(scope))
    db.add(row)
    await db.flush()
    return row


async def synchronize_payment(db: AsyncSession, row: PilotEngagement) -> None:
    payment = (await db.execute(select(AutopilotActivationPayment).where(
        AutopilotActivationPayment.activation_request_id == row.activation_request_id
    ).with_for_update())).scalar_one_or_none()
    if payment is None:
        return
    if payment.buyer_id != row.buyer_id or payment.vehicle_request_id != row.vehicle_request_id:
        raise PilotBlocked("payment_scope_mismatch")
    row.payment_id = payment.id
    from services.pilot.benefits import synchronize_benefits
    await synchronize_benefits(db, row, payment)
    hold_reason = payment_hold_reason(payment)
    if hold_reason:
        if not row.cancelled_at and not row.completed_at:
            row.status, row.exception_code = "paused", hold_reason
        return
    if row.exception_code in {"pilot_contract_payment_review_required",
                              "checkout_expiration_requires_review", "pilot_refund_queued"}:
        row.exception_code = None
        if (row.status == "paused" and row.started_at and row.authorized_at
                and payment.status in {"paid", "captured"}):
            row.status = "collecting"
    if payment.status in {"refunded", "credit_issued"}:
        row.active_slot = None
        if not row.cancelled_at and not row.completed_at:
            row.status, row.exception_code = "paused", "activation_payment_revoked"
        return
    if row.cancelled_at or row.completed_at:
        return
    if payment.status not in {"paid", "captured"}:
        return
    if payment.amount_cents != row.contract_snapshot["price_cents"] or payment.currency != "usd":
        row.status, row.exception_code = "paused", "payment_amount_mismatch"
        return
    if row.authorized_at and not row.started_at:
        row.started_at = max(row.authorized_at, payment.paid_at or utc_now())
        row.collection_due_at = business_deadline(row.started_at, row.contract_snapshot["collection_business_days"])
        row.delivery_due_at = business_deadline(row.started_at, row.contract_snapshot["delivery_business_days"])
        row.status = "collecting"
    elif not row.authorized_at:
        row.status = "awaiting_authorization"


async def bind_authorization(db: AsyncSession, row: PilotEngagement, gate_id: int, dealer_ids: list[int]) -> None:
    payment = (await db.execute(select(AutopilotActivationPayment).where(
        AutopilotActivationPayment.activation_request_id == row.activation_request_id
    ))).scalar_one_or_none()
    hold_reason = payment_hold_reason(payment)
    if hold_reason:
        raise PilotBlocked(hold_reason)
    if row.cancelled_at or row.completed_at or row.first_outreach_at:
        raise PilotBlocked("authorization_scope_frozen")
    gate = await db.get(ApprovalGate, gate_id)
    if not gate or gate.buyer_id != row.buyer_id or gate.vehicle_request_id != row.vehicle_request_id or gate.status != GateStatus.APPROVED:
        raise PilotBlocked("approved_buyer_outreach_gate_required")
    run = (await db.execute(select(AutopilotOutreachRun).where(
        AutopilotOutreachRun.activation_request_id == row.activation_request_id,
        AutopilotOutreachRun.approval_gate_id == gate_id,
        AutopilotOutreachRun.cancelled_at.is_(None),
    ))).scalar_one_or_none()
    approval = (await db.execute(select(AutopilotApprovalDigest).where(AutopilotApprovalDigest.approval_gate_id == gate_id))).scalar_one_or_none()
    if not run or not approval or not gate.decided_at or gate.decided_at < row.accepted_at:
        raise PilotBlocked("fresh_digest_bound_outreach_approval_required")
    envelopes = (await db.execute(select(AutopilotTargetEnvelope).join(AutopilotTargetEnvelopeSet,
        AutopilotTargetEnvelopeSet.id == AutopilotTargetEnvelope.envelope_set_id)
        .where(AutopilotTargetEnvelopeSet.outreach_run_id == run.id))).scalars().all()
    if any(e.channel not in {"email", "email_draft_review"} for e in envelopes) or set(dealer_ids) != {e.dealer_id for e in envelopes}:
        raise PilotBlocked("approved_email_dealer_set_mismatch")
    if not dealer_ids or len(set(dealer_ids)) != len(dealer_ids) or len(dealer_ids) > row.contract_snapshot["maximum_dealers"]:
        raise PilotBlocked("invalid_dealer_set")
    row.approval_gate_id = gate_id
    row.authorized_dealer_ids = sorted(dealer_ids)
    row.authorized_at = utc_now()
    await synchronize_payment(db, row)


async def checkout_blockers(db: AsyncSession, activation_id: int, payment: AutopilotActivationPayment,
                            *, reserve: bool = True) -> list[str]:
    # Checkout creation holds the payment row before this engagement lock.
    await db.execute(select(AutopilotOutreachRun.id).where(
        AutopilotOutreachRun.activation_request_id == activation_id
    ).order_by(AutopilotOutreachRun.id).with_for_update())
    await db.execute(select(AutopilotActivationPayment.id).where(
        AutopilotActivationPayment.id == payment.id
    ).with_for_update())
    row = (await db.execute(select(PilotEngagement).where(PilotEngagement.activation_request_id == activation_id).with_for_update())).scalar_one_or_none()
    contract_reason = engagement_contract_blocker(row, payment)
    if row is None:
        return [contract_reason]
    blockers = [contract_reason] if contract_reason else []
    blockers.extend(await launch_blockers(db))
    if (row.cancelled_at or row.completed_at) and contract_reason != "engagement_closed":
        blockers.append("engagement_closed")
    request = await db.get(VehicleRequest, row.vehicle_request_id)
    buyer = await db.get(Buyer, row.buyer_id)
    ready = await eligibility(db, buyer, request, purchase_within_days=row.scope_snapshot["purchase_within_days"], new_vehicle=row.scope_snapshot["new_vehicle"])
    blockers.extend(ready["reasons"])
    current_scope = frozen_scope(request, purchase_within_days=row.scope_snapshot["purchase_within_days"], new_vehicle=row.scope_snapshot["new_vehicle"])
    if digest(current_scope) != row.scope_sha256:
        blockers.append("scope_changed_review_again")
    if payment.amount_cents != row.contract_snapshot["price_cents"] or payment.currency != row.contract_snapshot["currency"]:
        blockers.append("purchased_price_mismatch")
    occupied = (await db.execute(select(PilotEngagement.id).where(PilotEngagement.active_slot == 1, PilotEngagement.id != row.id))).first()
    if occupied:
        blockers.append("pilot_capacity_full")
    if not blockers and reserve:
        # Unique active_slot is the final concurrent-checkout capacity guard.
        row.active_slot = 1
        row.payment_id = payment.id
        payment.metadata_json = {**dict(payment.metadata_json or {}), "pilot_contract": row.contract_snapshot,
                                 "pilot_scope": row.scope_snapshot, "pilot_contract_sha256": digest(row.contract_snapshot),
                                 "pilot_engagement_id": row.id}
        await db.flush()
    return blockers


def engagement_contract_blocker(row: PilotEngagement | None, payment: AutopilotActivationPayment) -> str | None:
    if row is None or row.accepted_at is None:
        return "pilot_contract_acceptance_required"
    if (row.activation_request_id != payment.activation_request_id or row.buyer_id != payment.buyer_id
            or row.vehicle_request_id != payment.vehicle_request_id):
        return "pilot_contract_acceptance_required"
    current = contract()
    if row.contract_version != current["version"] or digest(row.contract_snapshot) != digest(current):
        return "pilot_contract_version_stale"
    if row.cancelled_at or row.completed_at:
        return "engagement_closed"
    return None


def paid_engagement_contract_blocker(row: PilotEngagement | None, payment: AutopilotActivationPayment) -> str | None:
    """Check settled payments against the terms frozen when checkout was reserved."""
    metadata = payment.metadata_json if isinstance(payment.metadata_json, dict) else {}
    bound = metadata.get("pilot_contract")
    bound_digest = metadata.get("pilot_contract_sha256")
    if bound is None and bound_digest is None:
        reason = engagement_contract_blocker(row, payment)
        return None if reason == "engagement_closed" else reason
    if not isinstance(bound, dict) or not isinstance(bound_digest, str):
        return "pilot_contract_version_stale"
    if row is None or row.accepted_at is None or (row.activation_request_id, row.buyer_id, row.vehicle_request_id) != (
            payment.activation_request_id, payment.buyer_id, payment.vehicle_request_id):
        return "pilot_contract_acceptance_required"
    if metadata.get("pilot_engagement_id") != row.id or digest(bound) != bound_digest or digest(row.contract_snapshot) != bound_digest or row.contract_version != bound.get("version"):
        return "pilot_contract_version_stale"
    return None


async def paid_engagement_scope_blocker(db: AsyncSession, row: PilotEngagement | None,
                                       payment: AutopilotActivationPayment) -> str | None:
    """Recheck checkout's scope under payment, engagement, then request locks."""
    if row is None:
        return None  # The contract check handles missing engagements.
    request = (await db.execute(select(VehicleRequest).where(
        VehicleRequest.id == row.vehicle_request_id,
        VehicleRequest.buyer_id == payment.buyer_id).with_for_update()
        .execution_options(populate_existing=True))).scalar_one_or_none()
    if request is None:
        return "pilot_scope_changed_during_checkout"
    snapshot = row.scope_snapshot
    if (not isinstance(snapshot, dict)
            or type(snapshot.get("purchase_within_days")) is not int
            or type(snapshot.get("new_vehicle")) is not bool):
        return "pilot_scope_changed_during_checkout"
    current = frozen_scope(request,
        purchase_within_days=snapshot["purchase_within_days"],
        new_vehicle=snapshot["new_vehicle"])
    metadata = payment.metadata_json if isinstance(payment.metadata_json, dict) else {}
    if digest(current) != row.scope_sha256 or ("pilot_scope" in metadata
            and digest(metadata["pilot_scope"]) != row.scope_sha256):
        return "pilot_scope_changed_during_checkout"
    return None


async def stop_runs(db: AsyncSession, row: PilotEngagement) -> None:
    runs = (await db.execute(select(AutopilotOutreachRun).where(
        AutopilotOutreachRun.activation_request_id == row.activation_request_id).with_for_update())).scalars().all()
    for run in runs:
        run.cancelled_at = utc_now()
    actions = (await db.execute(select(PilotAction).where(PilotAction.engagement_id == row.id))).scalars().all()
    released = 0
    for action in actions:
        if action.status in {"reserved", "retryable"}:
            action.status = "cancelled"
            released += int(action.reserved_cost_cents or 0)
            action.reserved_cost_cents = 0
    if released:
        row.reserved_cost_cents = max(0, row.reserved_cost_cents - released)


async def queue_refund(db: AsyncSession, row: PilotEngagement, reason: str) -> PilotRefund | None:
    if reason not in row.contract_snapshot["automatic_refunds"]:
        raise PilotBlocked("refund_requires_review")
    if not row.payment_id:
        return None
    existing = (await db.execute(select(PilotRefund).where(PilotRefund.payment_id == row.payment_id, PilotRefund.reason != "confirmed_duplicate_charge"))).scalar_one_or_none()
    if existing:
        return existing
    payment = await db.get(AutopilotActivationPayment, row.payment_id)
    if not payment or payment_on_hold(payment) or payment.status not in {"paid", "captured"}:
        return None
    refund = PilotRefund(engagement_id=row.id, payment_id=payment.id, reason=reason, amount_cents=payment.amount_cents,
                         provider_payment_intent_id=payment.payment_intent_id,
                         idempotency_key=f"pilot-refund:{payment.id}")
    db.add(refund)
    await db.flush()
    payment.refund_credit_eligibility_status = "refund_queued"
    from services.pilot.benefits import synchronize_benefits
    await synchronize_benefits(db, row, payment)
    return refund


async def cancel(db: AsyncSession, row: PilotEngagement) -> None:
    if row.cancelled_at:
        return
    await synchronize_payment(db, row)
    payment = (await db.execute(select(AutopilotActivationPayment).where(
        AutopilotActivationPayment.activation_request_id == row.activation_request_id
    ).with_for_update())).scalar_one_or_none()
    if payment and payment.status == "checkout_created" and payment.checkout_session_id:
        from services.billing.autopilot_activation import _invalidate_blocked_checkout, autopilot_stripe_config
        await _invalidate_blocked_checkout(db, payment, autopilot_stripe_config())
    row.cancelled_at = utc_now()
    row.status = "cancelled"
    row.active_slot = None
    row.completion_reason = "buyer_cancelled"
    await stop_runs(db, row)
    uncertain = (await db.execute(select(PilotAction.id).where(PilotAction.engagement_id == row.id,
        PilotAction.status.in_(["sending", "unknown"])))).first()
    if not row.first_outreach_at and not uncertain:
        await queue_refund(db, row, "cancelled_before_outreach")
    elif uncertain:
        row.exception_code = "cancellation_send_reconciliation_required"
    from services.messaging.buyer_notifications import enqueue_pilot_cancellation_notification
    await enqueue_pilot_cancellation_notification(db, engagement=row)


async def reserve_action(db: AsyncSession, row: PilotEngagement, *, dealer_id: int, kind: str, estimated_cost_cents: int) -> PilotAction:
    if kind not in {"kickoff", "follow_up", "counter"} or estimated_cost_cents < 0:
        raise PilotBlocked("invalid_action")
    if row.status not in {"collecting", "countering"} or row.cancelled_at or not row.authorized_at:
        raise PilotBlocked("engagement_not_authorized_active")
    now = utc_now()
    if not row.delivery_due_at or now >= row.delivery_due_at:
        raise PilotBlocked("delivery_deadline_reached")
    if dealer_id not in row.authorized_dealer_ids:
        raise PilotBlocked("dealer_not_authorized")
    if kind == "counter" and (not row.collection_due_at or now < row.collection_due_at or dealer_id not in row.counter_dealer_ids):
        raise PilotBlocked("coordinated_counter_round_required")
    existing = (await db.execute(select(PilotAction).where(PilotAction.engagement_id == row.id,
        PilotAction.dealer_id == dealer_id, PilotAction.kind == kind))).scalar_one_or_none()
    if existing:
        return existing
    actions = (await db.execute(select(PilotAction).where(PilotAction.engagement_id == row.id))).scalars().all()
    if dealer_id not in {a.dealer_id for a in actions} and len({a.dealer_id for a in actions}) >= row.contract_snapshot["maximum_dealers"]:
        raise PilotBlocked("dealer_lifetime_cap_reached")
    if kind != "kickoff" and not any(a.dealer_id == dealer_id and a.kind == "kickoff" and a.status == "sent" for a in actions):
        raise PilotBlocked("initial_outreach_not_confirmed")
    if row.actual_cost_cents + row.reserved_cost_cents + estimated_cost_cents > row.contract_snapshot["provider_budget_cents"]:
        row.status, row.exception_code = "paused", "provider_budget_exhausted"
        raise PilotBlocked("provider_budget_exhausted")
    row.reserved_cost_cents += estimated_cost_cents
    action = PilotAction(engagement_id=row.id, dealer_id=dealer_id, kind=kind,
                         reserved_cost_cents=estimated_cost_cents, idempotency_key=f"pilot:{row.id}:{dealer_id}:{kind}")
    db.add(action)
    await db.flush()
    return action
