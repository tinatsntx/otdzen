"""Read-only operator visibility of provider-confirmed, unrecorded refunds."""
import asyncio
import os
import uuid
from urllib.parse import urlsplit

import httpx
import pytest
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from packages.core.enums import ActorType
from packages.db.database import Base, get_db
from packages.db.models import AuditEvent, Buyer, BuyerNotificationDelivery, PilotRefund
from services.api.main import app
from services.api.security import reset_rate_limit_store


REASONS = ["engagement_missing", "engagement_scope_mismatch", "invalid_payment_intent",
    "refund_scope_mismatch", "refund_amount_mismatch", "provider_reference_conflict", "refund_integrity_error"]
EVENT_TYPE = "autopilot.activation_payment_reviewed_refund_confirmed"


@pytest.mark.parametrize("backend", ["sqlite", "postgres"])
def test_operator_refund_recording_report_is_exact_paginated_and_read_only(monkeypatch, backend):
    monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "refund-report-test-key")
    reset_rate_limit_store()

    async def run():
        admin = None
        schema = "refund_visibility_" + uuid.uuid4().hex
        if backend == "postgres":
            url = os.getenv("PILOT_TEST_POSTGRES_URL", "")
            if not url:
                pytest.skip("PILOT_TEST_POSTGRES_URL not supplied; requires isolated local pilot_test PostgreSQL")
            parsed = urlsplit(url.replace("postgresql+asyncpg", "postgresql"))
            if parsed.hostname not in {"localhost", "127.0.0.1"} or parsed.path != "/pilot_test":
                pytest.fail("Refusing visibility test outside local pilot_test database")
            admin = create_async_engine(url)
            async with admin.begin() as conn:
                await conn.execute(text(f'CREATE SCHEMA "{schema}"'))
            engine = create_async_engine(url, connect_args={"server_settings": {"search_path": schema}})
        else:
            engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        factory = async_sessionmaker(engine, expire_on_commit=False)
        previous_overrides = app.dependency_overrides.copy()

        async def database():
            async with factory() as db:
                yield db

        def forbidden(*_args, **_kwargs):
            pytest.fail("a read-only report attempted a refund or buyer notification")

        monkeypatch.setattr("services.pilot.refunds.StripeRefundClient.create", forbidden)
        monkeypatch.setattr("services.pilot.refunds.StripeRefundClient.retrieve", forbidden)
        monkeypatch.setattr("services.messaging.buyer_notifications.enqueue_refund_notification", forbidden)

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            async with factory() as db:
                db.add_all([Buyer(id=1, email="buyer@example.com"), Buyer(id=2, email="internal@mock.com")])
                await db.flush()

                def audit(flag, reason=None, **changes):
                    return AuditEvent(actor_type=ActorType.SYSTEM, actor_id="stripe", buyer_id=changes.pop("buyer_id", 1),
                        event_type=changes.pop("event_type", EVENT_TYPE),
                        entity_type=changes.pop("entity_type", "autopilot_activation_payment"), entity_id="800",
                        payload_json={"buyer_id": 1, "activation_request_id": 900,
                            "pilot_refund_recorded": flag, "pilot_refund_recording_reason": reason,
                            "webhook_event_id": "evt_report", "payment_intent_id": "pi_private",
                            "unrelated_private_payload": "must not be returned", **changes})

                failures = [audit(False, reason) for reason in REASONS]
                db.add_all(failures)
                await db.flush()
                expected = [row.id for row in reversed(failures)]
                # Noise newer than the failures must not hide older exceptions.
                db.add_all([audit(True) for _ in range(205)])
                db.add_all([audit(flag) for flag in (None, "false", 0, {}, [])])
                missing_flag = audit(False)
                missing_flag.payload_json = {"pilot_refund_recording_reason": "missing flag"}
                db.add_all([missing_flag, audit(False, buyer_id=2),
                    audit(False, event_type="unrelated.event"), audit(False, entity_type="unrelated")])
                await db.commit()
                original_count = (await db.execute(select(func.count()).select_from(AuditEvent))).scalar_one()

            app.dependency_overrides[get_db] = database
            headers = {"x-otdzen-internal-key": "refund-report-test-key",
                "x-otdzen-operator-email": "ops@example.com", "x-otdzen-operator-role": "operator"}
            path = "/api/pilot/operator/refund-recording-failures"
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://api.otdzen.app") as client:
                assert (await client.get(path)).status_code in {401, 403}
                buyer_headers = {"x-otdzen-internal-key": "refund-report-test-key", "x-otdzen-buyer-id": "1"}
                assert (await client.get(path, headers=buyer_headers)).status_code == 403
                response = await client.get(path, headers=headers, params={"limit": 3})
                assert response.status_code == 200, response.text
                first = response.json()
                assert [row["audit_event_id"] for row in first["events"]] == expected[:3]
                assert first["next_before_id"] == expected[2]
                row = first["events"][0]
                assert row == {"audit_event_id": expected[0], "created_at": row["created_at"],
                    "payment_id": "800", "buyer_id": 1, "activation_request_id": 900,
                    "recording_reason": REASONS[-1], "webhook_event_id": "evt_report"}
                assert row["created_at"]
                assert "pi_private" not in response.text and "must not be returned" not in response.text
                headers["x-otdzen-operator-role"] = "admin"
                second = (await client.get(path, headers=headers,
                    params={"before_id": first["next_before_id"], "limit": 100})).json()
                assert [row["audit_event_id"] for row in second["events"]] == expected[3:]
                assert second["next_before_id"] is None
                assert {row["recording_reason"] for row in first["events"] + second["events"]} == set(REASONS)
                empty = (await client.get(path, headers=headers, params={"before_id": 1})).json()
                assert empty == {"events": [], "next_before_id": None}
                for params in ({"limit": 0}, {"limit": 101}, {"before_id": 0}, {"before_id": "bad"}):
                    assert (await client.get(path, headers=headers, params=params)).status_code == 422
            async with factory() as db:
                assert (await db.execute(select(func.count()).select_from(AuditEvent))).scalar_one() == original_count
                for model in (PilotRefund, BuyerNotificationDelivery):
                    assert (await db.execute(select(func.count()).select_from(model))).scalar_one() == 0
        finally:
            app.dependency_overrides.clear()
            app.dependency_overrides.update(previous_overrides)
            reset_rate_limit_store()
            await engine.dispose()
            if admin is not None:
                async with admin.begin() as conn:
                    await conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
                await admin.dispose()

    asyncio.run(run())
