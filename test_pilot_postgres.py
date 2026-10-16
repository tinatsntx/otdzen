"""Concurrency proof against an explicitly isolated local/CI PostgreSQL database."""
import asyncio
import os
import uuid
from urllib.parse import urlsplit

import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from packages.db.database import Base
from packages.db.models import PilotAction
from services.pilot.lifecycle import PilotBlocked, locked_engagement, reserve_action
from test_pilot_lifecycle import engagement


@pytest.mark.parametrize("status", ["pending", "processing"])
@pytest.mark.parametrize("reason", ["payment_review_refund", "cancelled_before_outreach", "confirmed_duplicate_charge"])
def test_postgres_refund_worker_waits_for_confirmed_payment(monkeypatch, status, reason):
    url = os.getenv("PILOT_TEST_POSTGRES_URL", "")
    if not url:
        pytest.skip("PILOT_TEST_POSTGRES_URL not supplied; requires isolated local pilot_test PostgreSQL")
    parsed = urlsplit(url.replace("postgresql+asyncpg", "postgresql"))
    if parsed.hostname not in {"localhost", "127.0.0.1"} or parsed.path != "/pilot_test":
        pytest.fail("Refusing refund test outside local pilot_test database")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_MODE", "test")

    async def run():
        from sqlalchemy import event
        from packages.db.models import (Buyer, VehicleRequest, AutopilotActivationRequest,
            AutopilotActivationPayment, PilotEngagement, PilotRefund, BuyerNotificationDelivery)
        from services.pilot.contract import contract, digest
        from services.pilot.refunds import process_refund

        schema = "refund_worker_" + uuid.uuid4().hex
        admin = create_async_engine(url)
        async with admin.begin() as conn:
            await conn.execute(text(f'CREATE SCHEMA "{schema}"'))
        engine = create_async_engine(url, connect_args={"server_settings": {"search_path": schema}})
        factory = async_sessionmaker(engine, expire_on_commit=False)
        calls = []
        duplicate = reason == "confirmed_duplicate_charge"
        intent = "pi_duplicate" if duplicate else "pi_original"

        class Client:
            async def create(self, **kwargs):
                calls.append(("create", kwargs))
                return await self.receipt()

            async def retrieve(self, reference):
                calls.append(("retrieve", reference))
                return await self.receipt()

            async def receipt(self):
                # The claim transaction must release both locks before HTTP.
                async with factory() as probe:
                    for model in (AutopilotActivationPayment, PilotRefund):
                        await probe.execute(select(model).where(model.id == 1).with_for_update(nowait=True))
                return {"object": "refund", "id": "re_worker", "payment_intent": intent,
                    "amount": 9900, "currency": "usd", "status": "succeeded"}

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            async with factory() as db:
                db.add(Buyer(id=1, home_state="TX", email="worker-race@example.test"))
                await db.flush()
                db.add(VehicleRequest(id=1, buyer_id=1))
                await db.flush()
                db.add(AutopilotActivationRequest(id=1, buyer_id=1, vehicle_request_id=1, status="requested"))
                await db.flush()
                db.add(AutopilotActivationPayment(id=1, activation_request_id=1, buyer_id=1,
                    vehicle_request_id=1, idempotency_key="worker-race", provider="stripe", status="paid",
                    mode="test", amount_cents=9900, currency="usd", payment_intent_id="pi_original"))
                await db.flush()
                db.add(PilotEngagement(id=1, activation_request_id=1, buyer_id=1, vehicle_request_id=1,
                    payment_id=1, contract_version=contract()["version"], contract_snapshot=contract(),
                    scope_snapshot={}, scope_sha256=digest({})))
                await db.flush()
                db.add(PilotRefund(id=1, engagement_id=1, payment_id=1,
                    provider_payment_intent_id=intent, reason=reason, status=status, amount_cents=9900,
                    provider_refund_id="re_worker" if status == "processing" else None,
                    idempotency_key="worker-refund"))
                await db.commit()

            async with factory() as worker, factory() as confirmer:
                cached = await worker.get(AutopilotActivationPayment, 1)
                await worker.commit()
                payment = await confirmer.get(AutopilotActivationPayment, 1, with_for_update=True)
                payment.status = "refunded"
                await confirmer.flush()  # Uncommitted; an unlocked read would still see paid.
                attempted = asyncio.Event()
                worker_pid = None

                def payment_read(state):
                    nonlocal worker_pid
                    if state.is_select and AutopilotActivationPayment.__table__ in state.statement.get_final_froms():
                        worker_pid = state.session.connection().connection.driver_connection.get_server_pid()
                        attempted.set()

                event.listen(worker.sync_session, "do_orm_execute", payment_read)
                task = asyncio.create_task(process_refund(worker, 1, client=Client()))
                try:
                    await asyncio.wait_for(attempted.wait(), timeout=10)
                    # Observe an actual PostgreSQL lock wait, rather than relying on timing.
                    async def blocked():
                        async with admin.connect() as conn:
                            while not task.done():
                                blockers = (await conn.execute(text(
                                    "SELECT cardinality(pg_blocking_pids(:pid))"), {"pid": worker_pid})).scalar_one()
                                if blockers:
                                    return True
                                await asyncio.sleep(0.01)
                        return False

                    assert await asyncio.wait_for(blocked(), timeout=10), "worker did not wait for payment lock"
                    assert not calls and cached.status == "paid"
                    await confirmer.commit()
                    assert await asyncio.wait_for(task, timeout=10) == "succeeded"
                finally:
                    event.remove(worker.sync_session, "do_orm_execute", payment_read)
                    await confirmer.rollback()
                    if not task.done():
                        task.cancel()
                    await asyncio.gather(task, return_exceptions=True)
                assert cached.status == "refunded"
                assert await process_refund(worker, 1, client=Client()) == "succeeded"
            async with factory() as db:
                refund = await db.get(PilotRefund, 1)
                assert refund.status == "succeeded" and refund.failure_code is None
                assert refund.attempts == int(duplicate and status == "pending")
                assert len(calls) == int(duplicate)
                if duplicate:
                    assert calls[0][0] == ("create" if status == "pending" else "retrieve")
                    if status == "pending":
                        assert calls[0][1]["payment_intent"] == "pi_duplicate"
                        assert calls[0][1]["idempotency_key"] == "worker-refund"
                notices = (await db.execute(select(BuyerNotificationDelivery).where(
                    BuyerNotificationDelivery.notification_type == "refund_issued"))).scalars().all()
                assert len(notices) == int(not duplicate)
                assert (await db.get(AutopilotActivationPayment, 1)).status == "refunded"
        finally:
            await engine.dispose()
            async with admin.begin() as conn:
                await conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
            await admin.dispose()

    asyncio.run(run())


@pytest.mark.parametrize("worker_locked", [False, True])
def test_postgres_reviewed_refund_webhooks_record_one_row_and_notice(monkeypatch, worker_locked):
    url = os.getenv("PILOT_TEST_POSTGRES_URL", "")
    if not url:
        pytest.skip("PILOT_TEST_POSTGRES_URL not supplied; requires isolated local pilot_test PostgreSQL")
    parsed = urlsplit(url.replace("postgresql+asyncpg", "postgresql"))
    if parsed.hostname not in {"localhost", "127.0.0.1"} or parsed.path != "/pilot_test":
        pytest.fail("Refusing refund test outside local pilot_test database")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_MODE", "test")

    async def run():
        from packages.db.models import (Buyer, VehicleRequest, AutopilotActivationRequest,
            AutopilotActivationPayment, PilotEngagement, PilotRefund, BuyerNotificationDelivery, AuditEvent)
        from services.billing.autopilot_activation import apply_stripe_autopilot_activation_webhook_event
        from services.pilot.contract import contract, digest
        from test_pilot_checkout_expiry_matrix import _reviewed_refund_event
        schema = "refund_race_" + uuid.uuid4().hex
        admin = create_async_engine(url)
        async with admin.begin() as conn:
            await conn.execute(text(f'CREATE SCHEMA "{schema}"'))
        engine = create_async_engine(url, connect_args={"server_settings": {"search_path": schema}})
        factory = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            async with factory() as db:
                db.add(Buyer(id=1, home_state="TX", email="refund-race@example.test"))
                await db.flush()
                db.add(VehicleRequest(id=1, buyer_id=1))
                await db.flush()
                db.add(AutopilotActivationRequest(id=1, buyer_id=1, vehicle_request_id=1, status="requested"))
                await db.flush()
                payment = AutopilotActivationPayment(id=1, activation_request_id=1, buyer_id=1,
                    vehicle_request_id=1, idempotency_key="refund-race", provider="stripe", status="paid",
                    mode="test", amount_cents=9900, currency="usd", beta_policy_version=contract()["version"],
                    payment_intent_id="pi_test_review_record",
                    metadata_json={"pilot_contract_payment_review_required": "pilot_contract_version_stale"},
                    refund_credit_basis_json={"provider_payment_intent_id": "pi_test_review_record"})
                db.add(payment)
                await db.flush()
                db.add(PilotEngagement(id=1, activation_request_id=1, buyer_id=1, vehicle_request_id=1,
                    payment_id=1, contract_version=contract()["version"], contract_snapshot=contract(),
                    scope_snapshot={}, scope_sha256=digest({})))
                await db.flush()
                if worker_locked:
                    db.add(PilotRefund(id=1, engagement_id=1, payment_id=1,
                        provider_payment_intent_id="pi_test_review_record", reason="payment_review_refund",
                        status="processing", amount_cents=9900, idempotency_key="pilot-refund:1"))
                await db.commit()

            async def deliver(event):
                async with factory() as db:
                    result = await apply_stripe_autopilot_activation_webhook_event(db, event)
                    await db.commit()
                    assert result["processed"] is True

            charge = _reviewed_refund_event("evt_pg_review_charge", charge=True)
            refund = _reviewed_refund_event("evt_pg_review_refund")
            if worker_locked:
                from sqlalchemy import event, update
                async with factory() as db, factory() as worker:
                    await db.get(AutopilotActivationPayment, 1, with_for_update=True)
                    await worker.execute(select(PilotRefund).where(PilotRefund.id == 1).with_for_update())
                    attempted = asyncio.Event()

                    def payment_update(state):
                        if state.is_update:
                            attempted.set()

                    event.listen(worker.sync_session, "do_orm_execute", payment_update)
                    try:
                        task = asyncio.create_task(worker.execute(update(AutopilotActivationPayment).where(
                            AutopilotActivationPayment.id == 1).values(
                            updated_at=AutopilotActivationPayment.updated_at)))
                        await asyncio.wait_for(attempted.wait(), timeout=10)
                        result = await asyncio.wait_for(apply_stripe_autopilot_activation_webhook_event(db, refund), timeout=10)
                        assert result["reason"] == "reviewed_refund_recording_deferred"
                        assert result["processed"] is False
                        await db.commit()
                        await asyncio.wait_for(task, timeout=10)
                        await worker.commit()
                    finally:
                        event.remove(worker.sync_session, "do_orm_execute", payment_update)
                await deliver(refund)
            else:
                await asyncio.gather(*(deliver(event) for event in (charge, refund, charge, refund)))
            async with factory() as db:
                recorded = (await db.execute(select(PilotRefund))).scalar_one()
                deliveries = (await db.execute(select(BuyerNotificationDelivery))).scalars().all()
                assert recorded.status == "succeeded" and recorded.provider_refund_id == "re_test_review_record"
                assert len(deliveries) == 1
                assert deliveries[0].notification_type == "refund_issued" and deliveries[0].buyer_id == 1
                assert deliveries[0].source_entity_id == str(recorded.id)
                assert (await db.get(AutopilotActivationPayment, 1)).status == "refunded"
                audit = (await db.execute(select(AuditEvent).where(
                    AuditEvent.event_type == "autopilot.activation_payment_reviewed_refund_confirmed"))).scalar_one()
                assert audit.payload_json["pilot_refund_recorded"] is True
        finally:
            await engine.dispose()
            async with admin.begin() as conn:
                await conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
            await admin.dispose()

    asyncio.run(run())


def test_postgres_package_refund_paid_race(monkeypatch):
    url = os.getenv("PILOT_TEST_POSTGRES_URL", "")
    if not url:
        pytest.skip("PILOT_TEST_POSTGRES_URL not supplied; requires isolated local pilot_test PostgreSQL")
    parsed = urlsplit(url.replace("postgresql+asyncpg", "postgresql"))
    if parsed.hostname not in {"localhost", "127.0.0.1"} or parsed.path != "/pilot_test":
        pytest.fail("Refusing checkout test outside local pilot_test database")
    monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_MODE", "mock")

    async def run():
        from packages.db.models import Buyer, Purchase, PurchaseProviderEvent
        from services.billing.checkout import create_checkout_session, apply_stripe_checkout_event
        from test_purchase_checkout import _checkout_event

        schema = "checkout_race_" + uuid.uuid4().hex
        admin = create_async_engine(url)
        async with admin.begin() as conn:
            await conn.execute(text(f'CREATE SCHEMA "{schema}"'))
        engine = create_async_engine(url, connect_args={"server_settings": {"search_path": schema}})
        factory = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            async with factory() as db:
                db.add(Buyer(id=1, home_state="TX", email="race@example.test"))
                await db.commit()
                created = await create_checkout_session(db, buyer_id=1, buyer_email="race@example.test",
                    package_id="deal_check_pass", idempotency_key="postgres-refund-race")
                purchase = created["purchase"]
                await db.commit()
            paid = _checkout_event(purchase, event_id="evt_pg_paid")
            refund = {"id": "evt_pg_refund", "type": "charge.refunded", "livemode": False,
                "data": {"object": {"id": "ch_pg_refund", "object": "charge", "livemode": False,
                    "payment_intent": paid["data"]["object"]["payment_intent"],
                    "amount": 1900, "amount_refunded": 1900, "currency": "usd"}}}

            async def deliver(event):
                async with factory() as db:
                    await apply_stripe_checkout_event(db, event)
                    await db.commit()

            # Concurrent signed-event handler calls, including duplicate IDs.
            await asyncio.gather(deliver(refund), deliver(paid), deliver(refund), deliver(paid))
            await deliver(_checkout_event(purchase, event_id="evt_pg_late_paid"))
            async with factory() as db:
                row = await db.get(Purchase, purchase.id)
                assert row.status == "refunded" and row.entitlement_status == "revoked"
                events = (await db.execute(select(PurchaseProviderEvent))).scalars().all()
                assert len(events) == 3
                assert all(e.status == "processed" and e.purchase_id == purchase.id for e in events)
        finally:
            await engine.dispose()
            async with admin.begin() as conn:
                await conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
            await admin.dispose()

    asyncio.run(run())


def test_postgres_paid_webhook_waits_for_scope_edit_and_refreshes_cached_request(monkeypatch):
    url = os.getenv("PILOT_TEST_POSTGRES_URL", "")
    if not url:
        pytest.skip("PILOT_TEST_POSTGRES_URL not supplied; CI provides isolated PostgreSQL")
    parsed = urlsplit(url.replace("postgresql+asyncpg", "postgresql"))
    if parsed.hostname not in {"localhost", "127.0.0.1"} or parsed.path != "/pilot_test":
        pytest.fail("Refusing scope test outside local pilot_test database")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STRIPE_MODE", "test")

    async def run():
        from sqlalchemy import event
        from packages.core.enums import FinanceMode
        from packages.db.models import (Buyer, VehicleRequest, AutopilotActivationRequest,
            AutopilotActivationPayment, PilotEngagement, Purchase)
        from services.billing.autopilot_activation import apply_stripe_autopilot_activation_webhook_event
        from services.pilot.contract import contract, digest
        from services.pilot.lifecycle import frozen_scope
        from test_pilot_checkout_expiry_matrix import _scope_paid_event
        schema = "scope_race_" + uuid.uuid4().hex
        admin = create_async_engine(url)
        async with admin.begin() as conn:
            await conn.execute(text(f'CREATE SCHEMA "{schema}"'))
        engine = create_async_engine(url, connect_args={"server_settings": {"search_path": schema}})
        factory = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            async with factory() as db:
                db.add(Buyer(id=1, home_state="TX", email="scope-race@example.test"))
                await db.flush()
                vehicle = VehicleRequest(id=1, buyer_id=1, make="Toyota", model="Camry", trim="LE",
                    purchase_state="TX", search_city="Austin", radius_miles=100, target_otd=32000,
                    walk_away_otd=36000, finance_mode=FinanceMode.CASH)
                db.add(vehicle)
                await db.flush()
                await db.refresh(vehicle)
                scope = frozen_scope(vehicle, purchase_within_days=30)
                db.add(AutopilotActivationRequest(id=1, buyer_id=1, vehicle_request_id=1, status="requested"))
                await db.flush()
                payment = AutopilotActivationPayment(id=1, activation_request_id=1, buyer_id=1,
                    vehicle_request_id=1, idempotency_key="scope-race", provider="stripe", status="checkout_created",
                    mode="test", amount_cents=9900, currency="usd", beta_policy_version=contract()["version"],
                    checkout_session_id="cs_test_scope", payment_intent_id="pi_test_scope",
                    metadata_json={"pilot_contract": contract(), "pilot_contract_sha256": digest(contract()),
                        "pilot_engagement_id": 1, "pilot_scope": scope})
                db.add(payment)
                await db.flush()
                db.add(PilotEngagement(id=1, activation_request_id=1, buyer_id=1, vehicle_request_id=1,
                    payment_id=1, contract_version=contract()["version"], contract_snapshot=contract(),
                    scope_snapshot=scope, scope_sha256=digest(scope), active_slot=1))
                await db.commit()
                paid = _scope_paid_event(payment, "checkout.session.completed", "evt_pg_scope_paid")
            async with factory() as db, factory() as editor:
                cached = await db.get(VehicleRequest, 1)
                edited = await editor.get(VehicleRequest, 1)
                edited.trim = "XLE"
                await editor.flush()  # The editor now holds the request's PostgreSQL row lock.
                attempted = asyncio.Event()

                def request_lock(state):
                    if (getattr(state.statement, "_for_update_arg", None) is not None
                            and "vehicle_requests" in str(state.statement)):
                        attempted.set()

                event.listen(db.sync_session, "do_orm_execute", request_lock)
                try:
                    task = asyncio.create_task(apply_stripe_autopilot_activation_webhook_event(db, paid))
                    await asyncio.wait_for(attempted.wait(), timeout=10)
                    assert not task.done() and cached.trim == "LE"
                    await editor.commit()
                    result = await asyncio.wait_for(task, timeout=10)
                finally:
                    event.remove(db.sync_session, "do_orm_execute", request_lock)
                assert result["reason"] == "pilot_scope_changed_during_checkout_refund_review"
                assert cached.trim == "XLE"
                payment = result["payment"]
                assert payment.status == "paid" and payment.metadata_json["pilot_contract_payment_review_required"]
                assert (await db.get(PilotEngagement, 1)).active_slot is None
                assert not (await db.execute(select(Purchase))).scalars().all()
                await db.commit()
        finally:
            await engine.dispose()
            async with admin.begin() as conn:
                await conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
            await admin.dispose()

    asyncio.run(run())


def test_postgres_buyer_deletion_with_foreign_keys():
    url = os.getenv("PILOT_TEST_POSTGRES_URL", "")
    if not url:
        pytest.skip("PILOT_TEST_POSTGRES_URL not supplied; requires isolated local pilot_test PostgreSQL")
    parsed = urlsplit(url.replace("postgresql+asyncpg", "postgresql"))
    if parsed.hostname not in {"localhost", "127.0.0.1"} or parsed.path != "/pilot_test":
        pytest.fail("Refusing deletion test outside local pilot_test database")

    async def run():
        from test_account_lifecycle import _assert_deletion_preserves_other_buyer

        schema = "account_delete_test_" + uuid.uuid4().hex
        admin = create_async_engine(url)
        async with admin.begin() as conn:
            await conn.execute(text(f'CREATE SCHEMA "{schema}"'))
        engine = create_async_engine(url, connect_args={"server_settings": {"search_path": schema}})
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            await _assert_deletion_preserves_other_buyer(async_sessionmaker(engine, expire_on_commit=False))
        finally:
            await engine.dispose()
            async with admin.begin() as conn:
                await conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
            await admin.dispose()
    asyncio.run(run())


def test_postgres_concurrent_lifetime_slot_reservations():
    url = os.getenv("PILOT_TEST_POSTGRES_URL", "")
    if not url:
        pytest.skip("PILOT_TEST_POSTGRES_URL not supplied; requires isolated local pilot_test PostgreSQL")
    parsed = urlsplit(url.replace("postgresql+asyncpg", "postgresql"))
    if parsed.hostname not in {"localhost", "127.0.0.1"} or parsed.path != "/pilot_test":
        pytest.fail("Refusing concurrency test outside local pilot_test database")

    async def run():
        from packages.core.enums import FinanceMode
        from packages.core.time import utc_now
        from packages.db.models import Buyer, VehicleRequest, Dealer, DealerContactPoint
        schema = "pilot_test_" + uuid.uuid4().hex
        admin = create_async_engine(url)
        async with admin.begin() as conn:
            await conn.execute(text(f'CREATE SCHEMA "{schema}"'))
        engine = create_async_engine(url, connect_args={"server_settings": {"search_path": schema}}, pool_size=12)
        factory = async_sessionmaker(engine, expire_on_commit=False)
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            async with factory() as db:
                buyer = Buyer(id=1, home_state="TX", email="synthetic@example.test")
                request = VehicleRequest(id=1, buyer_id=1, make="Toyota", model="Camry", year_range="2026", trim="LE", drivetrain="FWD", purchase_state="TX", search_city="Austin", radius_miles=100, target_otd=32000, walk_away_otd=36000, finance_mode=FinanceMode.CASH)
                db.add(buyer)
                await db.flush()
                db.add(request)
                for i in range(1, 12):
                    db.add(Dealer(id=i, rooftop_name=f"Synthetic {i}", state="TX", city="Austin", franchise_brand="Toyota", primary_domain=f"dealer{i}.example"))
                    await db.flush()
                    db.add(DealerContactPoint(dealer_id=i, channel="email", contact_value=f"sales@dealer{i}.example", discovery_source="dealer_website", is_active=True, last_verified_at=utc_now(), metadata_json={"source_url":f"https://dealer{i}.example/contact"}))
                await db.commit()
                row, _ = await engagement(db, buyer, request)
                row.authorized_dealer_ids = list(range(1, 12))  # Prove cap even with a malformed oversized set.
                row_id = row.id
                await db.commit()

            async def claim(dealer_id):
                async with factory() as db:
                    async with db.begin():
                        row = await locked_engagement(db, row_id)
                        try:
                            action = await reserve_action(db, row, dealer_id=dealer_id, kind="kickoff", estimated_cost_cents=10)
                            return action.id
                        except PilotBlocked:
                            return None
            result = await asyncio.gather(*(claim(i) for i in range(1, 12)))
            assert sum(value is not None for value in result) == 10
            async with factory() as db:
                actions = (await db.execute(select(PilotAction))).scalars().all()
                assert len(actions) == len({action.dealer_id for action in actions}) == 10
                dealer_id = actions[0].dealer_id
            duplicates = await asyncio.gather(*(claim(dealer_id) for _ in range(8)))
            assert len(set(duplicates)) == 1
        finally:
            await engine.dispose()
            async with admin.begin() as conn:
                await conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
            await admin.dispose()
    asyncio.run(run())
