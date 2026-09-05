"""Synthetic approved runtime only. No provider credentials or network sends."""
import asyncio
from datetime import timedelta

from sqlalchemy import select

import test_autopilot_dispatch_executor as fixture
from packages.core.enums import FinanceMode, MessageDirection, QuoteStatus
from packages.core.time import utc_now
from packages.db.models import PilotEngagement, PilotAction, PilotReport, Quote, VehicleIdentitySnapshot
from services.pilot.contract import contract, digest
from services.pilot.lifecycle import frozen_scope
from services.pilot.worker import run_pilot_delivery_iteration
from services.orchestrator.autopilot_loop import run_autopilot_loop_iteration


async def seed(db, count=10):
    ids = await fixture._seed_approved_run(db)
    vehicle = await db.get(fixture.VehicleRequest, ids["vehicle_request_id"])
    vehicle.trim, vehicle.drivetrain, vehicle.finance_mode, vehicle.radius_miles = "LE", "FWD", FinanceMode.CASH, 100
    vehicle.registration_state = "TX"
    run = await db.get(fixture.AutopilotOutreachRun, ids["run_id"])
    run.expires_at = utc_now() + timedelta(days=10)
    original_target = await db.get(fixture.AutopilotDealerTarget, ids["target_id"])
    original_envelope = await db.get(fixture.AutopilotTargetEnvelope, ids["envelope_id"])
    target_set = await db.get(fixture.AutopilotDealerTargetSet, original_target.target_set_id)
    envelope_set = await db.get(fixture.AutopilotTargetEnvelopeSet, original_envelope.envelope_set_id)
    targets, envelopes, dealers = [], [], []
    for n in range(count):
        if n == 0:
            dealer = await db.get(fixture.Dealer, ids["dealer_id"])
            target, envelope = original_target, original_envelope
        else:
            dealer = fixture.Dealer(rooftop_name=f"Synthetic Toyota {n}", state="TX", city="Austin", franchise_brand="Toyota",
                primary_domain=f"dealer{n}.example", contact_email=f"sales@dealer{n}.example", active=True)
            db.add(dealer)
            await db.flush()
            target = fixture.AutopilotDealerTarget(target_set_id=target_set.id, dealer_id=dealer.id, dealer_name=dealer.rooftop_name,
                channel=original_target.channel, recommended_order=n+1, status="included", outcome_status="not_started")
            db.add(target)
            await db.flush()
            values = {c.name: getattr(original_envelope, c.name) for c in original_envelope.__table__.columns
                if c.name not in {"id", "target_id", "dealer_id", "dealer_name"}}
            envelope = fixture.AutopilotTargetEnvelope(**values, target_id=target.id, dealer_id=dealer.id, dealer_name=dealer.rooftop_name)
            db.add(envelope)
        contact = fixture.DealerContactPoint(dealer_id=dealer.id, channel="email", contact_value=dealer.contact_email,
            is_active=True, last_verified_at=utc_now(), discovery_source="dealer_website",
            metadata_json={"source_url": f"https://{dealer.primary_domain}/contact"})
        db.add(contact)
        await db.flush()
        target.contact_point_id = contact.id
        targets.append(target)
        envelopes.append(envelope)
        dealers.append(dealer)
    target_set.target_count = target_set.included_target_count = count
    envelope_set.envelope_count = envelope_set.prepared_count = count
    activation = await db.get(fixture.AutopilotActivationRequest, ids["activation_id"])
    scope = fixture.approval_scope_from_records(activation=activation, run=run, target_set=target_set, envelope_set=envelope_set,
        target_otd=vehicle.target_otd, walk_away_otd=vehicle.walk_away_otd,
        envelopes=tuple(fixture.approval_envelope_from_records(envelope=e, target=t, recipient_reference=d.contact_email,
            final_disclosed_body=fixture.ensure_disclosure(e.body_preview)) for e,t,d in zip(envelopes,targets,dealers)))
    gate = await db.get(fixture.ApprovalGate, run.approval_gate_id)
    gate.metadata_json = {**gate.metadata_json, **fixture.build_autopilot_approval_digest(scope).gate_metadata}
    record = await db.get(fixture.AutopilotApprovalDigest, ids["approval_digest_id"])
    for key, value in fixture.autopilot_approval_digest_record_values(approval_gate=gate, scope=scope).items():
        setattr(record, key, value)
    config = contract()
    frozen = frozen_scope(vehicle, purchase_within_days=30)
    row = PilotEngagement(buyer_id=vehicle.buyer_id, vehicle_request_id=vehicle.id, activation_request_id=activation.id,
        payment_id=ids["payment_id"], contract_version=config["version"], contract_snapshot=config,
        scope_snapshot=frozen, scope_sha256=digest(frozen), status="collecting", active_slot=1,
        authorized_at=utc_now(), authorized_dealer_ids=[d.id for d in dealers], approval_gate_id=gate.id,
        collection_due_at=utc_now()+timedelta(days=3), delivery_due_at=utc_now()+timedelta(days=5), started_at=utc_now())
    db.add(row)
    await db.commit()
    return ids, row, targets


def test_ten_dealer_runtime_single_counter_round_and_durable_report():
    async def scenario():
        engine, factory = await fixture._session_factory()
        try:
            async with factory() as db:
                ids, row, targets = await seed(db)
                transport = fixture.StubEmailTransport()
                result = await fixture.execute_autopilot_run(db, outreach_run_id=ids["run_id"], transport=transport, kill_switch_enabled=lambda: False)
                assert result.status == "sent", result.blocked_reason
                assert len(transport.sent_requests) == 10
                for dispatch, target in zip(result.dispatches[:3], targets[:3]):
                    inbound = fixture.Message(buyer_id=row.buyer_id, conversation_id=dispatch.conversation_id, direction=MessageDirection.INBOUND,
                        channel="EMAIL", body_text="Itemized written offer. Please review the total.", received_at=utc_now(),
                        autopilot_outreach_run_id=ids["run_id"], autopilot_dealer_target_id=target.id)
                    identity = VehicleIdentitySnapshot(vehicle_request_id=row.vehicle_request_id, vin=f"SYNTHETIC{target.id:08}",
                        year=2026, make="Toyota", model="Camry", trim_label="LE", drivetrain="FWD", unresolved_fields_json=[])
                    db.add_all([inbound, identity])
                    await db.flush()
                    db.add(Quote(buyer_id=row.buyer_id, vehicle_request_id=row.vehicle_request_id, dealer_id=target.dealer_id,
                        conversation_id=dispatch.conversation_id, source_message_id=inbound.id, vehicle_identity_snapshot_id=identity.id,
                        autopilot_outreach_run_id=ids["run_id"], autopilot_dealer_target_id=target.id,
                        status=QuoteStatus.VERIFIED, needs_clarification=False, out_the_door_total=33000+target.id,
                        vehicle_price=30000, tax=2000, registration=100, doc_fee=100, created_at=utc_now()))
                await db.commit()
                collecting = await run_autopilot_loop_iteration(db, transport=transport, kill_switch_enabled=lambda: False, business_hours_open=lambda _: True)
                assert collecting.touches_sent == 0
                row = await db.get(PilotEngagement, row.id)
                row.collection_due_at = utc_now() - timedelta(seconds=1)
                await db.commit()
                await run_pilot_delivery_iteration(db)
                counters = await run_autopilot_loop_iteration(db, transport=transport, kill_switch_enabled=lambda: False, business_hours_open=lambda _: True)
                assert counters.touches_sent == 3, counters
                replay = await run_autopilot_loop_iteration(db, transport=transport, kill_switch_enabled=lambda: False, business_hours_open=lambda _: True)
                assert replay.touches_sent == 0
                assert len(transport.sent_requests) == 13
                row = await db.get(PilotEngagement, row.id)
                row.delivery_due_at = utc_now() - timedelta(seconds=1)
                await db.commit()
                await run_pilot_delivery_iteration(db)
                report = (await db.execute(select(PilotReport))).scalar_one()
                assert report.snapshot["usable_quote_count"] == 3
                assert len(report.snapshot["actions"]) == 13
                assert row.active_slot is None
        finally:
            await engine.dispose()
    asyncio.run(scenario())


def test_deferred_quote_does_not_hide_later_opt_out():
    async def scenario():
        engine, factory = await fixture._session_factory()
        try:
            async with factory() as db:
                ids, row, targets = await seed(db, count=1)
                transport = fixture.StubEmailTransport()
                result = await fixture.execute_autopilot_run(db, outreach_run_id=ids["run_id"], transport=transport, kill_switch_enabled=lambda: False)
                dispatch = result.dispatches[0]
                for body in ("Here is our quote; please review.", "Please stop contacting this dealership. Unsubscribe."):
                    db.add(fixture.Message(buyer_id=row.buyer_id, conversation_id=dispatch.conversation_id, direction=MessageDirection.INBOUND,
                        channel="EMAIL", body_text=body, received_at=utc_now(),
                        autopilot_outreach_run_id=ids["run_id"], autopilot_dealer_target_id=targets[0].id))
                await db.commit()
                result = await run_autopilot_loop_iteration(db, transport=transport, kill_switch_enabled=lambda: False, business_hours_open=lambda _: True)
                assert result.touches_sent == 0 and result.targets_terminal == 1
                assert len(transport.sent_requests) == 1
                assert (await db.execute(select(fixture.DealerSuppression))).scalar_one().reason_code == "dealer_opt_out"
        finally:
            await engine.dispose()
    asyncio.run(scenario())
