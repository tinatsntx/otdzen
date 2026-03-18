import asyncio

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from packages.db.database import Base
from packages.db.models import Buyer
from services.api.buyer_accounts import create_buyer_account, reset_buyer_password
from services.api.operator_accounts import verify_operator_password_hash


def test_reset_buyer_password_updates_hash_when_details_match():
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                buyer = await create_buyer_account(
                    session,
                    email="Buyer@Example.com",
                    legal_name="Demo Buyer",
                    password="existing-pass-123",
                    home_state="tx",
                    phone="(312) 555-0101",
                )
                original_hash = buyer.password_hash
                await session.commit()

            async with session_factory() as session:
                buyer = await reset_buyer_password(
                    session,
                    email=" buyer@example.com ",
                    legal_name="  demo buyer ",
                    home_state="TX",
                    phone="3125550101",
                    password="fresh-pass-456",
                )
                assert buyer is not None
                assert buyer.password_hash != original_hash
                assert verify_operator_password_hash("fresh-pass-456", buyer.password_hash) is True
                await session.commit()

            async with session_factory() as session:
                result = await session.execute(select(Buyer).where(Buyer.email == "buyer@example.com"))
                stored = result.scalar_one()
                assert verify_operator_password_hash("fresh-pass-456", stored.password_hash) is True
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_reset_buyer_password_rejects_mismatched_recovery_phone():
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                buyer = await create_buyer_account(
                    session,
                    email="buyer@example.com",
                    legal_name="Demo Buyer",
                    password="existing-pass-123",
                    home_state="IL",
                    phone="773-555-0109",
                )
                original_hash = buyer.password_hash
                await session.commit()

            async with session_factory() as session:
                reset = await reset_buyer_password(
                    session,
                    email="buyer@example.com",
                    legal_name="Demo Buyer",
                    home_state="IL",
                    phone="7735550000",
                    password="fresh-pass-456",
                )
                assert reset is None
                await session.rollback()

            async with session_factory() as session:
                result = await session.execute(select(Buyer).where(Buyer.email == "buyer@example.com"))
                stored = result.scalar_one()
                assert stored.password_hash == original_hash
                assert verify_operator_password_hash("existing-pass-123", stored.password_hash) is True
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_reset_buyer_password_does_not_require_phone_when_account_has_none():
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                await create_buyer_account(
                    session,
                    email="buyer@example.com",
                    legal_name="Demo Buyer",
                    password="existing-pass-123",
                    home_state="WA",
                )
                await session.commit()

            async with session_factory() as session:
                buyer = await reset_buyer_password(
                    session,
                    email="buyer@example.com",
                    legal_name="Demo Buyer",
                    home_state="wa",
                    password="fresh-pass-456",
                )
                assert buyer is not None
                assert verify_operator_password_hash("fresh-pass-456", buyer.password_hash) is True
        finally:
            await engine.dispose()

    asyncio.run(scenario())
