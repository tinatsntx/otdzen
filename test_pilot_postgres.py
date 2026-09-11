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


def test_postgres_buyer_deletion_with_foreign_keys():
    url = os.getenv("PILOT_TEST_POSTGRES_URL", "")
    if not url:
        pytest.skip("PILOT_TEST_POSTGRES_URL not supplied; CI provides isolated PostgreSQL")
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
        pytest.skip("PILOT_TEST_POSTGRES_URL not supplied; CI provides isolated PostgreSQL")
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
