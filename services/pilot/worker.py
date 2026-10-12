from datetime import timedelta

from sqlalchemy import select
from packages.core.time import utc_now
from packages.db.models import AutopilotActivationPayment, AutopilotOutreachRun, PilotEngagement, PilotRefund, PilotAction, Quote
from services.pilot.evidence import quote_evidence, usable_offers
from services.pilot.lifecycle import locked_engagement, synchronize_payment
from services.billing.autopilot_activation import payment_on_hold
from services.pilot.reports import complete_report
from services.pilot.refunds import process_refund

STALE_SENDING_MINUTES = 15


async def sweep_stale_sending_actions(db) -> int:
    """Requeue PilotAction rows stuck in 'sending' past the claim window.

    A crash after provider acceptance is indistinguishable from a lost send, so
    stale actions become 'unknown' and pause the engagement for reconciliation
    rather than being silently retried or marked failed.
    """
    cutoff = utc_now() - timedelta(minutes=STALE_SENDING_MINUTES)
    stale = (await db.execute(
        select(PilotAction).where(
            PilotAction.status == "sending",
            PilotAction.attempted_at <= cutoff,
        )
    )).scalars().all()
    for action in stale:
        action.status = "unknown"
        action.failure_code = "uncertain_send_requires_reconciliation"
        engagement = await db.get(PilotEngagement, action.engagement_id)
        if engagement is not None and not engagement.cancelled_at and not engagement.completed_at:
            engagement.status, engagement.exception_code = "paused", "uncertain_send_requires_reconciliation"
    return len(stale)


async def run_pilot_delivery_iteration(db) -> dict:
    swept = 0
    async with db.begin():
        swept = await sweep_stale_sending_actions(db)
    async with db.begin():
        ids = list((await db.execute(select(PilotEngagement.id).where(PilotEngagement.completed_at.is_(None)).order_by(PilotEngagement.id).limit(50))).scalars())
    completed = 0
    for engagement_id in ids:
        async with db.begin():
            row = await locked_engagement(db, engagement_id)
            if row.completed_at:
                continue
            await synchronize_payment(db, row)
            if row.exception_code in {"pilot_contract_payment_review_required",
                                      "checkout_expiration_requires_review"}:
                continue
            now = utc_now()
            if row.cancelled_at or (row.delivery_due_at and now >= row.delivery_due_at):
                await complete_report(db, row, now=now)
                completed += 1
            elif row.collection_due_at and now >= row.collection_due_at and row.status == "collecting":
                offers = usable_offers(await quote_evidence(db, row, now=now))
                row.counter_dealer_ids = [offer["dealer_id"] for offer in offers[:row.contract_snapshot["maximum_counter_dealers"]]]
                row.status = "countering"
    async with db.begin():
        refund_ids = list((await db.execute(select(PilotRefund.id).where(PilotRefund.status.in_(["pending", "processing"])).limit(20))).scalars())
    for refund_id in refund_ids:
        await process_refund(db, refund_id)
    return {"engagements_seen": len(ids), "reports_completed": completed, "refunds_examined": len(refund_ids), "stale_sending_swept": swept}


async def pilot_target_may_progress(db, run, target, now):
    row = (await db.execute(select(PilotEngagement).where(PilotEngagement.activation_request_id == run.activation_request_id))).scalar_one_or_none()
    if row is None:
        return True
    payment = await db.get(AutopilotActivationPayment, row.payment_id) if row.payment_id else None
    if (not payment or payment.status != "paid" or payment.refunded_at is not None
            or payment.credit_issued_at is not None or payment_on_hold(payment)):
        return False
    if row.status == "collecting" and not row.cancelled_at and not row.completed_at and row.collection_due_at and now < row.collection_due_at:
        has_quote = (await db.execute(select(Quote.id).where(Quote.vehicle_request_id == row.vehicle_request_id, Quote.buyer_id == row.buyer_id, Quote.dealer_id == target.dealer_id))).first()
        reminder = (await db.execute(select(PilotAction.id).where(PilotAction.engagement_id == row.id, PilotAction.dealer_id == target.dealer_id, PilotAction.kind == "follow_up"))).first()
        return not has_quote and not reminder
    if row.status != "countering" or row.cancelled_at or row.completed_at or not row.delivery_due_at or now >= row.delivery_due_at:
        return False
    if target.dealer_id not in row.counter_dealer_ids:
        return False
    counter = (await db.execute(select(PilotAction.id).where(PilotAction.engagement_id == row.id,
        PilotAction.dealer_id == target.dealer_id, PilotAction.kind == "counter",
        PilotAction.status.in_(["sent", "sending", "unknown"])))).first()
    return not bool(counter)


async def pilot_payment_allows_progress(db, run) -> bool:
    row = (await db.execute(select(PilotEngagement).where(
        PilotEngagement.activation_request_id == run.activation_request_id
    ))).scalar_one_or_none()
    if row is None:
        return True
    payment = await db.get(AutopilotActivationPayment, row.payment_id) if row.payment_id else None
    return bool(payment and payment.status == "paid" and payment.refunded_at is None
        and payment.credit_issued_at is None and not payment_on_hold(payment))


async def run_pilot_kickoffs(db, transport):
    from services.orchestrator.autopilot_dispatch_executor import execute_autopilot_run
    async with db.begin():
        ids = list((await db.execute(select(AutopilotOutreachRun.id).join(PilotEngagement,
            PilotEngagement.activation_request_id == AutopilotOutreachRun.activation_request_id)
            .where(PilotEngagement.status == "collecting", PilotEngagement.cancelled_at.is_(None),
                PilotEngagement.authorized_at.is_not(None), PilotEngagement.delivery_due_at > utc_now(),
                AutopilotOutreachRun.status.in_(["staged", "partially_sent"]), AutopilotOutreachRun.cancelled_at.is_(None))
            .order_by(AutopilotOutreachRun.id).limit(5))).scalars())
    for run_id in ids:
        async with db.begin():
            run = await db.get(AutopilotOutreachRun, run_id)
            payment = (await db.execute(select(AutopilotActivationPayment).where(
                AutopilotActivationPayment.activation_request_id == run.activation_request_id
            ))).scalar_one_or_none()
            review_required = payment_on_hold(payment)
        if review_required:
            continue
        await execute_autopilot_run(db, outreach_run_id=run_id, transport=transport)
