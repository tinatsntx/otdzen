"""Durable pilot attempt reservation around the existing policy-checked executor."""
from __future__ import annotations

from sqlalchemy import select
from packages.core.time import utc_now
from packages.db.models import AutopilotDispatch, AutopilotOutreachRun, AutopilotTargetEnvelope, AutopilotDealerTarget, PilotEngagement, PilotAction, VehicleRequest
from services.pilot.contract import digest
from services.pilot.lifecycle import PilotBlocked, eligibility, frozen_scope, launch_blockers, locked_engagement, reserve_action


async def dispatch_with_reservation(db, *, executor, outreach_run_id, target_envelope_id, transport, **kwargs):
    from services.orchestrator.autopilot_dispatch_executor import AutopilotDispatchBlocked

    action_id = None
    replay = None
    async with db.begin():
        row = (await db.execute(select(PilotEngagement).join(AutopilotOutreachRun,
            AutopilotOutreachRun.activation_request_id == PilotEngagement.activation_request_id)
            .where(AutopilotOutreachRun.id == outreach_run_id))).scalar_one_or_none()
        if row:
            row = await locked_engagement(db, row.id)
            try:
                from packages.db.models import AutopilotActivationPayment
                from services.billing.autopilot_activation import payment_hold_reason
                payment = await db.get(AutopilotActivationPayment, row.payment_id) if row.payment_id else None
                hold_reason = payment_hold_reason(payment)
                if hold_reason:
                    raise PilotBlocked(hold_reason)
                if not payment or payment.status != "paid" or payment.refunded_at or payment.credit_issued_at:
                    raise PilotBlocked("activation_payment_not_paid")
                if not transport.network_delivery and (not payment or payment.mode != "mock"):
                    raise PilotBlocked("stub_cannot_fulfill_provider_paid_engagement")
                if transport.network_delivery and await launch_blockers(db):
                    raise PilotBlocked("pilot_launch_review_required")
                vehicle = await db.get(VehicleRequest, row.vehicle_request_id)
                scope = frozen_scope(vehicle, purchase_within_days=row.scope_snapshot["purchase_within_days"], new_vehicle=row.scope_snapshot["new_vehicle"])
                if digest(scope) != row.scope_sha256:
                    raise PilotBlocked("scope_changed_fresh_authorization_required")
                envelope = await db.get(AutopilotTargetEnvelope, target_envelope_id)
                target = await db.get(AutopilotDealerTarget, envelope.target_id) if envelope else None
                if not target:
                    raise PilotBlocked("target_not_found")
                if envelope.channel not in {"email", "email_draft_review", "webform"}:
                    raise PilotBlocked("dispatch_channel_not_supported")
                if envelope.channel == "webform":
                    raise PilotBlocked("pilot_email_only")
                from packages.db.models import Buyer
                buyer = await db.get(Buyer, row.buyer_id)
                ready = await eligibility(db, buyer, vehicle, purchase_within_days=row.scope_snapshot["purchase_within_days"])
                verified_contacts = {(d["dealer_id"], d["contact_point_id"]) for d in ready["dealers"]}
                if not ready["eligible"] or (target.dealer_id, target.contact_point_id) not in verified_contacts:
                    raise PilotBlocked("pilot_verified_contact_and_scope_required")
                kind = kwargs.get("touch_kind", "kickoff")
                kind = "follow_up" if kind in {"tag_reply", "clarification"} else kind
                if kind == "counter":
                    from packages.db.models import Quote
                    from services.pilot.evidence import assess_quote
                    quote = await db.get(Quote, kwargs.get("source_quote_id")) if kwargs.get("source_quote_id") else None
                    if not quote or quote.dealer_id != target.dealer_id or not (await assess_quote(db, row, quote))["usable"]:
                        raise PilotBlocked("usable_comparable_counter_evidence_required")
                action = await reserve_action(db, row, dealer_id=target.dealer_id, kind=kind, estimated_cost_cents=10)
                if action.status == "sent":
                    previous = await db.get(AutopilotDispatch, action.dispatch_id)
                    if not previous or previous.target_envelope_id != target_envelope_id or previous.touch_sequence != kwargs.get("touch_sequence", 0):
                        raise PilotBlocked("pilot_action_already_sent")
                    from services.orchestrator.autopilot_dispatch_executor import _result_from_dispatch
                    replay = _result_from_dispatch(previous, replayed=True)
                if action.status in {"sending", "unknown"}:
                    raise PilotBlocked("uncertain_send_requires_reconciliation")
                if action.status == "cancelled" or (not replay and action.attempts >= row.contract_snapshot["maximum_retryable_attempts"]):
                    raise PilotBlocked("action_limit_reached")
                if action.status != "sent":
                    action.status = "sending"
                    action.attempts += 1
                    action.attempted_at = utc_now()
                action_id = action.id
                engagement_id = row.id
            except PilotBlocked as exc:
                # Persist a budget pause rather than rolling it back with the
                # exception. No provider call has happened in this transaction.
                error = str(exc)
            else:
                error = None
        else:
            error = None
    if error:
        raise AutopilotDispatchBlocked(error)
    if replay:
        return replay
    from services.pilot.metering import ai_metered_scope, drain_events, reconcile_action_usage
    scope = ai_metered_scope()
    try:
        with scope:
            result = await executor(db, outreach_run_id=outreach_run_id, target_envelope_id=target_envelope_id, transport=transport, **kwargs)
    except Exception as exc:
        if action_id:
            async with db.begin():
                row = await locked_engagement(db, engagement_id)
                action = await db.get(PilotAction, action_id)
                if isinstance(exc, AutopilotDispatchBlocked):
                    if exc.reason_code.startswith("execution_provider_failed:"):
                        action.status = "retryable" if action.attempts < 3 else "failed"
                        action.failure_code = "provider_rejected_send"
                        if action.status == "failed":
                            row.status, row.exception_code = "paused", "provider_attempt_limit"
                    else:
                        action.status = "reserved"
                        action.attempts = max(0, action.attempts - 1)
                        action.failure_code = "policy_or_dispatch_blocked"
                else:
                    action.status = "unknown"
                    action.failure_code = "uncertain_send_requires_reconciliation"
                    row.status, row.exception_code = "paused", action.failure_code
        raise
    if action_id:
        async with db.begin():
            row = await locked_engagement(db, engagement_id)
            action = await db.get(PilotAction, action_id)
            action.dispatch_id = result.dispatch_id
            action.status = "sent" if result.status == "sent" else "unknown"
            if result.status == "sent":
                row.first_outreach_at = row.first_outreach_at or utc_now()
            else:
                row.status, row.exception_code = "paused", "uncertain_send_requires_reconciliation"
            # Reconcile measured AI usage into PilotUsage and release the
            # action's cost reserve. Without metered events the reserve stays
            # until operator billing reconciliation.
            await reconcile_action_usage(
                db, engagement=row, action=action, events=drain_events(scope)
            )
    return result
