import asyncio
from datetime import date, datetime
import os
from pathlib import Path
import subprocess
import sys

import pytest
from sqlalchemy import CheckConstraint, UniqueConstraint, create_engine, insert, inspect
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from packages.db.database import Base
from packages.db.models import (
    AUTOPILOT_DISPATCH_CAP_SCOPES,
    AUTOPILOT_DISPATCH_STATUSES,
    AUTOPILOT_NEGOTIATION_STATUSES,
    AUTOPILOT_NEGOTIATION_TOUCH_KINDS,
    AUTOPILOT_NEGOTIATION_TOUCH_STATUSES,
    AUTOPILOT_OUTREACH_RUN_EXECUTION_STATUSES,
    AutopilotApprovalDigest,
    AutopilotDispatch,
    AutopilotDispatchCapBucket,
    AutopilotDispatchCapReservation,
    AutopilotNegotiationTouch,
    AutopilotOutreachRun,
    DealerSuppression,
)

REPO_ROOT = Path(__file__).resolve().parent
SCHEMA_PARITY_MODELS = (
    AutopilotOutreachRun,
    AutopilotApprovalDigest,
    AutopilotNegotiationTouch,
    AutopilotDispatch,
    DealerSuppression,
    AutopilotDispatchCapBucket,
    AutopilotDispatchCapReservation,
)
MIGRATION_INTRODUCED_MODELS = (
    AutopilotApprovalDigest,
    AutopilotNegotiationTouch,
    AutopilotDispatch,
    DealerSuppression,
    AutopilotDispatchCapBucket,
    AutopilotDispatchCapReservation,
)


async def _run_scenario(scenario):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        await scenario(session_factory)
    finally:
        await engine.dispose()


async def _insert_dispatch(
    session_factory,
    *,
    idempotency_key: str,
    outreach_run_id: int,
    target_envelope_id: int,
    payment_source_type: str = "autopilot_activation_payment",
    activation_payment_id: int | None = 1,
    purchase_id: int | None = None,
    status: str = "claimed",
    touch_kind: str = "kickoff",
    touch_sequence: int = 0,
) -> int:
    async with session_factory() as session:
        result = await session.execute(
            insert(AutopilotDispatch).values(
                buyer_id=1,
                vehicle_request_id=1,
                outreach_run_id=outreach_run_id,
                target_envelope_id=target_envelope_id,
                approval_digest_id=1,
                approval_gate_id=1,
                dealer_id=1,
                payment_source_type=payment_source_type,
                activation_payment_id=activation_payment_id,
                purchase_id=purchase_id,
                channel="email",
                status=status,
                touch_kind=touch_kind,
                touch_sequence=touch_sequence,
                idempotency_key=idempotency_key,
                attempt_count=0,
                redacted_provider_receipt_json={},
                claimed_at=datetime(2026, 7, 29, 12, 0, 0),
                created_at=datetime(2026, 7, 29, 12, 0, 0),
                updated_at=datetime(2026, 7, 29, 12, 0, 0),
            )
        )
        await session.commit()
        return int(result.inserted_primary_key[0])


async def _insert_touch(
    session_factory,
    *,
    idempotency_key: str,
    outreach_run_id: int,
    target_envelope_id: int,
    touch_sequence: int,
    touch_kind: str = "follow_up",
    status: str = "scheduled",
) -> int:
    timestamp = datetime(2026, 7, 29, 12, 0, 0)
    async with session_factory() as session:
        result = await session.execute(
            insert(AutopilotNegotiationTouch).values(
                buyer_id=1,
                vehicle_request_id=1,
                outreach_run_id=outreach_run_id,
                target_envelope_id=target_envelope_id,
                target_id=1,
                dealer_id=1,
                conversation_id=1,
                approval_digest_id=1,
                touch_kind=touch_kind,
                touch_sequence=touch_sequence,
                status=status,
                idempotency_key=idempotency_key,
                due_at=timestamp,
                policy_decision_json={},
                decision_summary_json={},
                attempt_count=0,
                scheduled_at=timestamp,
                created_at=timestamp,
                updated_at=timestamp,
            )
        )
        await session.commit()
        return int(result.inserted_primary_key[0])


def test_dispatch_schema_declares_execution_states_and_privacy_boundaries():
    assert AUTOPILOT_OUTREACH_RUN_EXECUTION_STATUSES == {
        "executing",
        "sent",
        "partially_sent",
        "failed",
    }
    assert AUTOPILOT_DISPATCH_STATUSES == {
        "claimed",
        "sending",
        "sent",
        "blocked",
        "failed",
        "delivery_unknown",
    }
    assert AUTOPILOT_DISPATCH_CAP_SCOPES == {"dealer", "request", "global"}
    assert AUTOPILOT_NEGOTIATION_STATUSES == {
        "not_started",
        "active",
        "awaiting_buyer",
        "completed",
        "failed",
        "cancelled",
    }
    assert AUTOPILOT_NEGOTIATION_TOUCH_STATUSES == {
        "scheduled",
        "claimed",
        "drafted",
        "approval_required",
        "sent",
        "skipped",
        "blocked",
        "failed",
    }
    assert AUTOPILOT_NEGOTIATION_TOUCH_KINDS == {
        "follow_up",
        "tag_reply",
        "clarification",
        "counter",
        "hold_notice",
    }

    dispatch_columns = set(AutopilotDispatch.__table__.columns.keys())
    assert {
        "outreach_run_id",
        "target_envelope_id",
        "message_id",
        "conversation_id",
        "dealer_id",
        "vehicle_request_id",
        "buyer_id",
        "activation_payment_id",
        "purchase_id",
        "approval_digest_id",
        "negotiation_touch_id",
        "source_message_id",
        "source_quote_id",
        "proposed_otd",
        "touch_kind",
        "touch_sequence",
        "redacted_provider_receipt_json",
    } <= dispatch_columns

    run_columns = set(AutopilotOutreachRun.__table__.columns.keys())
    assert {
        "negotiation_status",
        "negotiation_started_at",
        "negotiation_completed_at",
        "next_action_at",
    } <= run_columns

    touch_columns = set(AutopilotNegotiationTouch.__table__.columns.keys())
    assert {
        "outreach_run_id",
        "target_envelope_id",
        "target_id",
        "conversation_id",
        "approval_digest_id",
        "source_message_id",
        "source_quote_id",
        "approval_gate_id",
        "message_id",
        "touch_kind",
        "touch_sequence",
        "status",
        "idempotency_key",
        "due_at",
        "composed_payload_digest",
        "policy_decision_json",
        "decision_summary_json",
    } <= touch_columns
    assert "recipient" not in touch_columns
    assert "body_text" not in touch_columns
    assert "provider_receipt" not in touch_columns

    suppression_columns = set(DealerSuppression.__table__.columns.keys())
    assert "contact_hash" in suppression_columns
    assert "redacted_evidence_json" in suppression_columns
    assert "email" not in suppression_columns
    assert "phone" not in suppression_columns
    assert "contact_value" not in suppression_columns

    approval_columns = set(AutopilotApprovalDigest.__table__.columns.keys())
    assert "approval_digest" in approval_columns
    assert "updated_at" not in approval_columns


def test_approval_digest_is_one_per_gate_and_raw_sha256_only():
    async def scenario(session_factory):
        async with session_factory() as session:
            await session.execute(
                insert(AutopilotApprovalDigest).values(
                    buyer_id=1,
                    vehicle_request_id=1,
                    outreach_run_id=1,
                    approval_gate_id=1,
                    approval_digest="a" * 64,
                    digest_algorithm="sha256",
                    schema_version="autopilot-plan-v1",
                    approved_at=datetime(2026, 7, 29, 12, 0, 0),
                    created_at=datetime(2026, 7, 29, 12, 0, 0),
                )
            )
            await session.commit()

        async with session_factory() as session:
            with pytest.raises(IntegrityError):
                await session.execute(
                    insert(AutopilotApprovalDigest).values(
                        buyer_id=1,
                        vehicle_request_id=1,
                        outreach_run_id=1,
                        approval_gate_id=1,
                        approval_digest="b" * 64,
                        digest_algorithm="sha256",
                        schema_version="autopilot-plan-v1",
                        approved_at=datetime(2026, 7, 29, 12, 1, 0),
                        created_at=datetime(2026, 7, 29, 12, 1, 0),
                    )
                )

        async with session_factory() as session:
            with pytest.raises(IntegrityError):
                await session.execute(
                    insert(AutopilotApprovalDigest).values(
                        buyer_id=1,
                        vehicle_request_id=1,
                        outreach_run_id=2,
                        approval_gate_id=2,
                        approval_digest=f"sha256:{'c' * 64}",
                        digest_algorithm="sha256",
                        schema_version="autopilot-plan-v1",
                        approved_at=datetime(2026, 7, 29, 12, 2, 0),
                        created_at=datetime(2026, 7, 29, 12, 2, 0),
                    )
                )

    asyncio.run(_run_scenario(scenario))


def test_dispatch_requires_exactly_one_payment_source():
    async def scenario(session_factory):
        await _insert_dispatch(
            session_factory,
            idempotency_key="dispatch:legacy",
            outreach_run_id=1,
            target_envelope_id=1,
        )
        await _insert_dispatch(
            session_factory,
            idempotency_key="dispatch:purchase",
            outreach_run_id=1,
            target_envelope_id=2,
            payment_source_type="purchase",
            activation_payment_id=None,
            purchase_id=2,
        )

        invalid_sources = (
            ("autopilot_activation_payment", None, None),
            ("autopilot_activation_payment", 3, 3),
            ("purchase", 4, None),
            ("purchase", None, None),
            ("other", 5, None),
        )
        for offset, (
            payment_source_type,
            activation_payment_id,
            purchase_id,
        ) in enumerate(invalid_sources, start=10):
            with pytest.raises(IntegrityError):
                await _insert_dispatch(
                    session_factory,
                    idempotency_key=f"dispatch:invalid:{offset}",
                    outreach_run_id=offset,
                    target_envelope_id=offset,
                    payment_source_type=payment_source_type,
                    activation_payment_id=activation_payment_id,
                    purchase_id=purchase_id,
                )

    asyncio.run(_run_scenario(scenario))


def test_dispatch_idempotency_envelope_and_state_constraints_are_database_backed():
    async def scenario(session_factory):
        await _insert_dispatch(
            session_factory,
            idempotency_key="dispatch:unique",
            outreach_run_id=1,
            target_envelope_id=1,
        )

        with pytest.raises(IntegrityError):
            await _insert_dispatch(
                session_factory,
                idempotency_key="dispatch:unique",
                outreach_run_id=2,
                target_envelope_id=2,
            )

        with pytest.raises(IntegrityError):
            await _insert_dispatch(
                session_factory,
                idempotency_key="dispatch:other-key",
                outreach_run_id=1,
                target_envelope_id=1,
            )

        with pytest.raises(IntegrityError):
            await _insert_dispatch(
                session_factory,
                idempotency_key="dispatch:bad-state",
                outreach_run_id=3,
                target_envelope_id=3,
                status="pending",
            )

    asyncio.run(_run_scenario(scenario))


def test_suppression_scope_and_hashed_target_are_database_backed():
    async def scenario(session_factory):
        async with session_factory() as session:
            await session.execute(
                insert(DealerSuppression).values(
                    suppression_key="a" * 64,
                    scope="global",
                    buyer_id=None,
                    dealer_id=1,
                    contact_hash=None,
                    hash_algorithm=None,
                    channel=None,
                    reason_code="manual_block",
                    source="operator",
                    redacted_evidence_json={},
                    active=True,
                    starts_at=datetime(2026, 7, 29, 0, 0, 0),
                    created_at=datetime(2026, 7, 29, 0, 0, 0),
                )
            )
            await session.execute(
                insert(DealerSuppression).values(
                    suppression_key="b" * 64,
                    scope="buyer",
                    buyer_id=2,
                    dealer_id=None,
                    contact_hash="c" * 64,
                    hash_algorithm="sha256",
                    channel="email",
                    reason_code="unsubscribe",
                    source="dealer_reply",
                    redacted_evidence_json={"event": "unsubscribe"},
                    active=True,
                    starts_at=datetime(2026, 7, 29, 0, 0, 0),
                    created_at=datetime(2026, 7, 29, 0, 0, 0),
                )
            )
            await session.commit()

        invalid_rows = (
            {
                "suppression_key": "d" * 64,
                "scope": "global",
                "buyer_id": 3,
                "dealer_id": 3,
                "contact_hash": None,
                "hash_algorithm": None,
            },
            {
                "suppression_key": "e" * 64,
                "scope": "buyer",
                "buyer_id": None,
                "dealer_id": 3,
                "contact_hash": None,
                "hash_algorithm": None,
            },
            {
                "suppression_key": "f" * 64,
                "scope": "global",
                "buyer_id": None,
                "dealer_id": None,
                "contact_hash": None,
                "hash_algorithm": None,
            },
            {
                "suppression_key": "0" * 64,
                "scope": "buyer",
                "buyer_id": 4,
                "dealer_id": None,
                "contact_hash": "raw@example.com",
                "hash_algorithm": "sha256",
            },
        )
        for row in invalid_rows:
            async with session_factory() as session:
                with pytest.raises(IntegrityError):
                    await session.execute(
                        insert(DealerSuppression).values(
                            **row,
                            channel=None,
                            reason_code="test",
                            source="test",
                            redacted_evidence_json={},
                            active=True,
                            starts_at=datetime(2026, 7, 29, 0, 0, 0),
                            created_at=datetime(2026, 7, 29, 0, 0, 0),
                        )
                    )

    asyncio.run(_run_scenario(scenario))


def test_cap_buckets_and_immutable_slots_prevent_over_reservation_races():
    async def scenario(session_factory):
        async with session_factory() as session:
            dealer_result = await session.execute(
                insert(AutopilotDispatchCapBucket).values(
                    bucket_date=date(2026, 7, 29),
                    scope="dealer",
                    bucket_key="dealer:1",
                    dealer_id=1,
                    vehicle_request_id=None,
                    limit_value=3,
                    created_at=datetime(2026, 7, 29, 0, 0, 0),
                )
            )
            request_result = await session.execute(
                insert(AutopilotDispatchCapBucket).values(
                    bucket_date=date(2026, 7, 29),
                    scope="request",
                    bucket_key="request:1",
                    dealer_id=None,
                    vehicle_request_id=1,
                    limit_value=25,
                    created_at=datetime(2026, 7, 29, 0, 0, 0),
                )
            )
            global_result = await session.execute(
                insert(AutopilotDispatchCapBucket).values(
                    bucket_date=date(2026, 7, 29),
                    scope="global",
                    bucket_key="global",
                    dealer_id=None,
                    vehicle_request_id=None,
                    limit_value=500,
                    created_at=datetime(2026, 7, 29, 0, 0, 0),
                )
            )
            dealer_bucket_id = int(dealer_result.inserted_primary_key[0])
            request_bucket_id = int(request_result.inserted_primary_key[0])
            global_bucket_id = int(global_result.inserted_primary_key[0])
            await session.commit()

        dispatch_id = await _insert_dispatch(
            session_factory,
            idempotency_key="dispatch:cap-test",
            outreach_run_id=1,
            target_envelope_id=1,
        )
        async with session_factory() as session:
            for scope, bucket_id in (
                ("dealer", dealer_bucket_id),
                ("request", request_bucket_id),
                ("global", global_bucket_id),
            ):
                await session.execute(
                    insert(AutopilotDispatchCapReservation).values(
                        dispatch_id=dispatch_id,
                        cap_bucket_id=bucket_id,
                        scope=scope,
                        slot_number=1,
                        reserved_at=datetime(2026, 7, 29, 12, 0, 0),
                    )
                )
            await session.commit()

        second_dispatch_id = await _insert_dispatch(
            session_factory,
            idempotency_key="dispatch:cap-race",
            outreach_run_id=1,
            target_envelope_id=2,
        )
        async with session_factory() as session:
            with pytest.raises(IntegrityError):
                await session.execute(
                    insert(AutopilotDispatchCapReservation).values(
                        dispatch_id=second_dispatch_id,
                        cap_bucket_id=dealer_bucket_id,
                        scope="dealer",
                        slot_number=1,
                        reserved_at=datetime(2026, 7, 29, 12, 1, 0),
                    )
                )

        async with session_factory() as session:
            with pytest.raises(IntegrityError):
                await session.execute(
                    insert(AutopilotDispatchCapReservation).values(
                        dispatch_id=dispatch_id,
                        cap_bucket_id=dealer_bucket_id,
                        scope="dealer",
                        slot_number=2,
                        reserved_at=datetime(2026, 7, 29, 12, 1, 0),
                    )
                )

        async with session_factory() as session:
            with pytest.raises(IntegrityError):
                await session.execute(
                    insert(AutopilotDispatchCapBucket).values(
                        bucket_date=date(2026, 7, 29),
                        scope="dealer",
                        bucket_key="dealer:1",
                        dealer_id=1,
                        vehicle_request_id=None,
                        limit_value=3,
                        created_at=datetime(2026, 7, 29, 12, 2, 0),
                    )
                )

    asyncio.run(_run_scenario(scenario))


def _assert_migrated_tables_match_models(database_path: Path) -> None:
    engine = create_engine(f"sqlite:///{database_path.as_posix()}")
    try:
        inspector = inspect(engine)
        for model in SCHEMA_PARITY_MODELS:
            table = model.__table__
            assert inspector.has_table(table.name)

            migrated_columns = {
                column["name"]: bool(column["nullable"])
                for column in inspector.get_columns(table.name)
            }
            model_columns = {
                column.name: bool(column.nullable)
                for column in table.columns
            }
            assert migrated_columns == model_columns

            migrated_indexes = {
                index["name"] for index in inspector.get_indexes(table.name)
            }
            model_indexes = {index.name for index in table.indexes}
            assert migrated_indexes == model_indexes

            migrated_uniques = {
                constraint["name"]
                for constraint in inspector.get_unique_constraints(table.name)
                if constraint["name"]
            }
            model_uniques = {
                constraint.name
                for constraint in table.constraints
                if isinstance(constraint, UniqueConstraint)
                and constraint.name
            }
            assert migrated_uniques == model_uniques

            migrated_checks = {
                constraint["name"]
                for constraint in inspector.get_check_constraints(table.name)
                if constraint["name"]
            }
            model_checks = {
                constraint.name
                for constraint in table.constraints
                if isinstance(constraint, CheckConstraint)
                and constraint.name
            }
            assert migrated_checks == model_checks

            migrated_foreign_keys = {
                (
                    tuple(foreign_key["constrained_columns"]),
                    foreign_key["referred_table"],
                    tuple(foreign_key["referred_columns"]),
                )
                for foreign_key in inspector.get_foreign_keys(table.name)
            }
            model_foreign_keys = {
                (
                    tuple(column.name for column in constraint.columns),
                    next(iter(constraint.elements)).column.table.name,
                    tuple(element.column.name for element in constraint.elements),
                )
                for constraint in table.foreign_key_constraints
            }
            assert migrated_foreign_keys == model_foreign_keys
    finally:
        engine.dispose()


def test_dispatch_migration_upgrade_downgrade_reupgrade_and_model_parity(
    tmp_path,
):
    database_path = tmp_path / "dispatch-migration.sqlite"
    environment = {
        **os.environ,
        "DATABASE_URL": (
            f"sqlite+aiosqlite:///{database_path.as_posix()}"
        ),
    }
    alembic = [
        sys.executable,
        "-m",
        "alembic",
        "-c",
        str(REPO_ROOT / "alembic.ini"),
    ]

    subprocess.run(
        [*alembic, "upgrade", "head"],
        cwd=REPO_ROOT,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
    )
    _assert_migrated_tables_match_models(database_path)

    subprocess.run(
        [*alembic, "downgrade", "a7d4e9c2b6f1"],
        cwd=REPO_ROOT,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
    )
    downgraded_engine = create_engine(
        f"sqlite:///{database_path.as_posix()}"
    )
    try:
        downgraded_inspector = inspect(downgraded_engine)
        for model in MIGRATION_INTRODUCED_MODELS:
            assert not downgraded_inspector.has_table(model.__tablename__)
    finally:
        downgraded_engine.dispose()

    subprocess.run(
        [*alembic, "upgrade", "head"],
        cwd=REPO_ROOT,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
    )
    _assert_migrated_tables_match_models(database_path)
