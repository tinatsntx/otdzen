import asyncio
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

import services.api.main as api_main
from packages.core.time import utc_now
from packages.db.database import Base, get_db
from packages.db.models import AuditEvent, LaunchInterest, LaunchInterestEvidenceSnapshot, LaunchInterestReleaseCandidateBundle, ProductEvent
from services.api.main import app


def _client() -> TestClient:
    return TestClient(app, base_url="https://api.otdzen.app")


def _operator_headers(role: str = "operator") -> dict[str, str]:
    return {
        "x-otdzen-internal-key": "topsecret",
        "x-otdzen-operator-email": "operator@otdzen.app",
        "x-otdzen-operator-name": "Operator",
        "x-otdzen-operator-role": role,
    }


def _buyer_headers() -> dict[str, str]:
    return {
        "x-otdzen-internal-key": "topsecret",
        "x-otdzen-buyer-id": "1",
        "x-otdzen-buyer-email": "buyer@example.com",
        "x-otdzen-buyer-name": "Buyer Example",
    }


async def _engine_session():
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    return engine, session_factory


def _payload(**overrides):
    payload = {
        "email": "Buyer@Example.com",
        "package_id": "autopilot_buy",
        "zip_or_state": "75201",
        "vehicle_year_make_model": "2026 Toyota Camry XSE",
        "timing": "This month",
        "source": "pytest",
    }
    payload.update(overrides)
    return payload


def _contains_exact_scalar(value, target: str) -> bool:
    if isinstance(value, dict):
        return any(
            _contains_exact_scalar(item, target)
            for item in value.values()
        )
    if isinstance(value, (list, tuple)):
        return any(_contains_exact_scalar(item, target) for item in value)
    return value == target


def test_launch_interest_public_route_persists_and_records_safe_event(monkeypatch):
    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            app.dependency_overrides[get_db] = override_db
            response = _client().post("/api/launch-interest", json=_payload())

            assert response.status_code == 200
            payload = response.json()
            assert payload["package_id"] == "autopilot_buy"
            assert payload["status"] == "recorded"
            assert payload["duplicate"] is False
            assert payload["recorded"] is True
            assert payload["no_payment_collected"] is True
            assert payload["no_subscription_started"] is True
            assert payload["no_checkout_started"] is True
            assert "No payment was collected" in payload["message"]

            async with session_factory() as session:
                interest = (await session.execute(select(LaunchInterest))).scalar_one()
                assert interest.email == "buyer@example.com"
                assert interest.normalized_email == "buyer@example.com"
                assert interest.package_id == "autopilot_buy"
                assert interest.zip_or_state == "75201"
                assert interest.vehicle_year_make_model == "2026 Toyota Camry XSE"
                assert interest.timing == "This month"

                event = (await session.execute(select(ProductEvent))).scalar_one()
                assert event.event_name == "launch_interest_submitted"
                assert event.entity_type == "launch_interest"
                assert event.entity_id == str(interest.id)
                assert event.properties_json == {
                    "package_id": "autopilot_buy",
                    "location_kind": "zip",
                    "vehicle_context_provided": True,
                    "timing_provided": True,
                    "duplicate": False,
                    "form_version": "founding-access-v1",
                }
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_launch_interest_is_idempotent_by_email_and_package(monkeypatch):
    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            app.dependency_overrides[get_db] = override_db
            client = _client()

            first = client.post("/api/launch-interest", json=_payload(email=" Buyer@Example.com "))
            async with session_factory() as session:
                original_updated_at = (await session.execute(select(LaunchInterest))).scalar_one().updated_at
            second = client.post(
                "/api/launch-interest",
                json=_payload(
                    email="buyer@example.com",
                    zip_or_state="TX",
                    vehicle_year_make_model="2026 Honda CR-V",
                    timing="60 days",
                    source="unverified-resubmission",
                ),
            )
            third = client.post(
                "/api/launch-interest",
                json=_payload(
                    email="buyer@example.com",
                    zip_or_state="TX",
                    vehicle_year_make_model="2026 Honda CR-V",
                    timing="60 days",
                ),
            )

            assert first.status_code == 200
            assert second.status_code == 200
            assert third.status_code == 200
            assert first.json() == second.json() == third.json()
            assert first.json()["id"] is None
            assert first.json()["created_at"] is None
            assert first.json()["updated_at"] is None
            assert first.json()["status"] == "recorded"
            assert first.json()["duplicate"] is False

            async with session_factory() as session:
                interests = (await session.execute(select(LaunchInterest))).scalars().all()
                assert len(interests) == 1
                assert interests[0].zip_or_state == "75201"
                assert interests[0].vehicle_year_make_model == "2026 Toyota Camry XSE"
                assert interests[0].timing == "This month"
                assert interests[0].source == "pytest"
                assert interests[0].metadata_json == {"form_version": "founding-access-v1"}
                assert interests[0].updated_at == original_updated_at
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_launch_interest_rejects_unknown_package_and_malformed_email(monkeypatch):
    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            app.dependency_overrides[get_db] = override_db
            client = _client()

            bad_package = client.post("/api/launch-interest", json=_payload(package_id="monthly_subscription"))
            bad_email = client.post("/api/launch-interest", json=_payload(email="not-an-email"))

            assert bad_package.status_code == 400
            assert bad_package.json()["detail"] == "Package is not available for founding access"
            assert bad_email.status_code == 422
            assert bad_email.json()["detail"] == "Valid email is required"

            async with session_factory() as session:
                interests = (await session.execute(select(LaunchInterest))).scalars().all()
                assert interests == []
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_launch_interest_unique_race_preserves_existing_record_and_confirmation(monkeypatch):
    async def scenario():
        engine, factory = await _engine_session()

        class RacingSession(AsyncSession):
            hidden_existing = False

            async def execute(self, statement, *args, **kwargs):
                # Model another transaction winning after the endpoint's first
                # lookup: the real INSERT then hits SQLite's unique constraint.
                if not self.hidden_existing:
                    self.hidden_existing = True
                    return await super().execute(select(LaunchInterest).where(LaunchInterest.id == -1))
                return await super().execute(statement, *args, **kwargs)

        racing_factory = async_sessionmaker(engine, class_=RacingSession, expire_on_commit=False)

        async def override_db():
            async with racing_factory() as db:
                yield db

        try:
            async with factory() as db:
                original = LaunchInterest(email="buyer@example.com", normalized_email="buyer@example.com", package_id="autopilot_buy",
                                          zip_or_state="75201", vehicle_year_make_model="Original vehicle", source="original",
                                          metadata_json={"verified_context": True})
                db.add(original)
                await db.commit()
                original_updated_at = original.updated_at
            app.dependency_overrides[get_db] = override_db
            client = _client()
            response = client.post("/api/launch-interest", json=_payload(zip_or_state="CA", source="unverified"))
            assert response.status_code == 200
            assert response.json()["status"] == "recorded"
            assert response.json()["duplicate"] is False
            assert response.json()["id"] is None
            assert response.json()["created_at"] is None
            assert response.json()["updated_at"] is None
            async with factory() as db:
                stored = (await db.execute(select(LaunchInterest))).scalar_one()
                assert stored.zip_or_state == "75201"
                assert stored.vehicle_year_make_model == "Original vehicle"
                assert stored.source == "original"
                assert stored.metadata_json == {"verified_context": True}
                assert stored.updated_at == original_updated_at
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()
    asyncio.run(scenario())


def test_launch_interest_honeypot_accepts_without_recording(monkeypatch):
    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            app.dependency_overrides[get_db] = override_db
            response = _client().post("/api/launch-interest", json=_payload(website="https://bot.example"))

            assert response.status_code == 200
            payload = response.json()
            assert payload["recorded"] is False
            assert payload["no_payment_collected"] is True
            assert payload["no_subscription_started"] is True

            async with session_factory() as session:
                interests = (await session.execute(select(LaunchInterest))).scalars().all()
                events = (await session.execute(select(ProductEvent))).scalars().all()
                assert interests == []
                assert events == []
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_launch_interest_product_event_failure_does_not_block_confirmation(monkeypatch):
    async def fail_record_product_event(*_args, **_kwargs):
        raise RuntimeError("analytics unavailable")

    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setattr(api_main, "record_product_event", fail_record_product_event)
            app.dependency_overrides[get_db] = override_db
            response = _client().post("/api/launch-interest", json=_payload())

            assert response.status_code == 200
            assert response.json()["status"] == "recorded"

            async with session_factory() as session:
                interest = (await session.execute(select(LaunchInterest))).scalar_one()
                assert interest.package_id == "autopilot_buy"
                events = (await session.execute(select(ProductEvent))).scalars().all()
                assert events == []
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_admin_launch_interest_summary_is_operator_only_and_privacy_safe(monkeypatch):
    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        now = utc_now()

        try:
            async with session_factory() as session:
                session.add_all(
                    [
                        LaunchInterest(
                            email="buyer@example.com",
                            normalized_email="buyer@example.com",
                            package_id="autopilot_buy",
                            zip_or_state="75201",
                            vehicle_year_make_model="2026 Toyota Camry XSE",
                            timing="This month",
                            source="homepage",
                            metadata_json={"form_version": "founding-access-v1"},
                            created_at=now - timedelta(hours=3),
                            updated_at=now - timedelta(hours=3),
                        ),
                        LaunchInterest(
                            email="second@example.com",
                            normalized_email="second@example.com",
                            package_id="deal_check_pass",
                            zip_or_state="TX",
                            vehicle_year_make_model=None,
                            timing=None,
                            source="homepage",
                            metadata_json={"form_version": "founding-access-v1"},
                            created_at=now - timedelta(hours=2),
                            updated_at=now - timedelta(hours=2),
                        ),
                        LaunchInterest(
                            email="third@example.com",
                            normalized_email="third@example.com",
                            package_id="autopilot_buy",
                            zip_or_state="ca",
                            vehicle_year_make_model="Honda CR-V",
                            timing="60 days",
                            source="homepage",
                            metadata_json={
                                "form_version": "founding-access-v1",
                                "last_duplicate_submission_at": now.isoformat(),
                            },
                            created_at=now - timedelta(hours=1),
                            updated_at=now,
                        ),
                    ]
                )
                await session.commit()

            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            app.dependency_overrides[get_db] = override_db
            client = _client()

            blocked_without_operator = client.get(
                "/api/admin/launch-interest/summary",
                headers={"x-otdzen-internal-key": "topsecret"},
            )
            blocked_buyer = client.get("/api/admin/launch-interest/summary", headers=_buyer_headers())
            assert blocked_without_operator.status_code == 403
            assert blocked_buyer.status_code == 403

            response = client.get("/api/admin/launch-interest/summary", headers=_operator_headers())
            assert response.status_code == 200
            payload = response.json()

            assert payload["total_count"] == 3
            assert payload["by_package"] == {"autopilot_buy": 2, "deal_check_pass": 1}
            assert payload["by_state"] == {"CA": 1, "TX": 1, "ZIP 752**": 1}
            assert payload["by_timing"] == {"60 days": 1, "Not specified": 1, "This month": 1}
            assert payload["with_vehicle_count"] == 2
            assert payload["idempotent_update_count"] == 1
            assert payload["no_payment_collected"] is True
            assert payload["no_subscription_started"] is True
            assert payload["no_checkout_session_created"] is True
            assert payload["no_outbound_email_campaign_started"] is True

            recent = payload["recent_submissions"]
            assert [item["masked_email"] for item in recent] == [
                "t***@example.com",
                "s***@example.com",
                "b***@example.com",
            ]
            assert "third@example.com" not in str(payload)
            assert "buyer@example.com" not in str(payload)
            assert recent[0]["state"] == "CA"
            assert recent[0]["zip_prefix"] is None
            assert recent[0]["vehicle_year"] is None
            assert recent[0]["vehicle_make"] == "Honda"
            assert recent[0]["vehicle_model"] == "CR-V"
            assert recent[0]["duplicate_update_recorded"] is True
            assert recent[2]["state"] is None
            assert recent[2]["zip_prefix"] == "752**"
            assert recent[2]["vehicle_year"] == 2026
            assert recent[2]["vehicle_make"] == "Toyota"
            assert recent[2]["vehicle_model"] == "Camry XSE"

            async with session_factory() as session:
                events = (await session.execute(select(ProductEvent))).scalars().all()
                assert events == []
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_admin_launch_interest_summary_redacts_operator_free_text(monkeypatch):
    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            async with session_factory() as session:
                session.add(
                    LaunchInterest(
                        email="privacy@example.com",
                        normalized_email="privacy@example.com",
                        package_id="autopilot_buy",
                        zip_or_state="75201",
                        vehicle_year_make_model=(
                            "2026 Toyota Camry privacy@example.com 214-555-0199 75201"
                        ),
                        timing="Call privacy@example.com at 214-555-0199 in 75201",
                        source="homepage privacy@example.com 214-555-0199 75201",
                        metadata_json={"form_version": "founding-access-v1"},
                    )
                )
                await session.commit()

            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            app.dependency_overrides[get_db] = override_db
            response = _client().get("/api/admin/launch-interest/summary", headers=_operator_headers())

            assert response.status_code == 200
            payload = response.json()
            payload_text = str(payload)
            assert "privacy@example.com" not in payload_text
            assert "214-555-0199" not in payload_text
            assert "75201" not in payload_text
            assert payload["by_timing"] == {"Provided": 1}
            assert payload["by_state"] == {"ZIP 752**": 1}
            assert payload["with_vehicle_count"] == 1
            recent = payload["recent_submissions"][0]
            assert recent["masked_email"] == "p***@example.com"
            assert recent["timing"] == "Provided"
            assert recent["source"] == "homepage [redacted email] [redacted phone] [redacted ZIP]"
            assert recent["vehicle_year"] == 2026
            assert recent["vehicle_make"] == "Toyota"
            assert recent["vehicle_model"] == "Camry"
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_admin_launch_interest_summary_returns_empty_shape(monkeypatch):
    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        try:
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            app.dependency_overrides[get_db] = override_db
            response = _client().get("/api/admin/launch-interest/summary", headers=_operator_headers("admin"))

            assert response.status_code == 200
            payload = response.json()
            assert payload["total_count"] == 0
            assert payload["by_package"] == {}
            assert payload["by_state"] == {}
            assert payload["by_timing"] == {}
            assert payload["with_vehicle_count"] == 0
            assert payload["idempotent_update_count"] == 0
            assert payload["recent_submissions"] == []
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_admin_launch_interest_invite_approval_requires_launch_ready(monkeypatch):
    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        now = utc_now()

        try:
            async with session_factory() as session:
                ready = LaunchInterest(
                    email="ready@example.com",
                    normalized_email="ready@example.com",
                    package_id="autopilot_buy",
                    zip_or_state="TX",
                    vehicle_year_make_model="2026 Toyota Camry",
                    timing="This month",
                    source="homepage",
                    status="reviewed",
                    reviewed_at=now - timedelta(minutes=10),
                    metadata_json={"form_version": "founding-access-v1"},
                    created_at=now - timedelta(minutes=10),
                    updated_at=now - timedelta(minutes=10),
                )
                archived = LaunchInterest(
                    email="archived-approval@example.com",
                    normalized_email="archived-approval@example.com",
                    package_id="autopilot_buy",
                    zip_or_state="TX",
                    vehicle_year_make_model="2026 Toyota Camry",
                    timing="This month",
                    source="homepage",
                    status="archived",
                    reviewed_at=now - timedelta(minutes=9),
                    metadata_json={"form_version": "founding-access-v1"},
                    created_at=now - timedelta(minutes=9),
                    updated_at=now - timedelta(minutes=9),
                )
                waitlisted = LaunchInterest(
                    email="waitlisted-approval@example.com",
                    normalized_email="waitlisted-approval@example.com",
                    package_id="autopilot_buy",
                    zip_or_state="TX",
                    vehicle_year_make_model="2026 Toyota Camry",
                    timing="This month",
                    source="homepage",
                    status="waitlisted",
                    reviewed_at=now - timedelta(minutes=8),
                    metadata_json={"form_version": "founding-access-v1"},
                    created_at=now - timedelta(minutes=8),
                    updated_at=now - timedelta(minutes=8),
                )
                invited = LaunchInterest(
                    email="invited-approval@example.com",
                    normalized_email="invited-approval@example.com",
                    package_id="autopilot_buy",
                    zip_or_state="TX",
                    vehicle_year_make_model="2026 Toyota Camry",
                    timing="This month",
                    source="homepage",
                    status="invited",
                    reviewed_at=now - timedelta(minutes=7),
                    metadata_json={"form_version": "founding-access-v1"},
                    created_at=now - timedelta(minutes=7),
                    updated_at=now - timedelta(minutes=7),
                )
                incomplete = LaunchInterest(
                    email="incomplete-approval@example.com",
                    normalized_email="incomplete-approval@example.com",
                    package_id="",
                    zip_or_state="North Texas",
                    vehicle_year_make_model=None,
                    timing=None,
                    source="homepage",
                    status="new",
                    metadata_json={"form_version": "founding-access-v1"},
                    created_at=now - timedelta(minutes=6),
                    updated_at=now - timedelta(minutes=6),
                )
                session.add_all([ready, archived, waitlisted, invited, incomplete])
                await session.commit()
                ids = {
                    "ready": ready.id,
                    "archived": archived.id,
                    "waitlisted": waitlisted.id,
                    "invited": invited.id,
                    "incomplete": incomplete.id,
                }

            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            app.dependency_overrides[get_db] = override_db
            client = _client()

            ready_response = client.patch(
                f"/api/admin/launch-interest/{ids['ready']}",
                headers=_operator_headers(),
                json={
                    "invite_approval_status": "approved_for_future_send",
                    "invite_approval_note": "Ready preview approved for a future-send milestone only.",
                },
            )
            assert ready_response.status_code == 200
            ready_payload = ready_response.json()
            assert ready_payload["launch_ready"] is True
            assert ready_payload["invite_approval_status"] == "approved_for_future_send"
            assert ready_payload["invite_approval_future_send_only"] is True
            assert ready_payload["invite_approval_no_send_triggered"] is True
            assert ready_payload["invite_approval_no_notification_created"] is True

            for key in ("archived", "waitlisted", "invited", "incomplete"):
                response = client.patch(
                    f"/api/admin/launch-interest/{ids[key]}",
                    headers=_operator_headers(),
                    json={
                        "invite_approval_status": "approved_for_future_send",
                        "invite_approval_note": f"{key} rows must not be future-send approved.",
                    },
                )
                assert response.status_code == 422
                assert response.json()["detail"] == "Invite approval requires a launch-ready reviewed interest"

            revision_response = client.patch(
                f"/api/admin/launch-interest/{ids['incomplete']}",
                headers=_operator_headers(),
                json={
                    "invite_approval_status": "needs_revision",
                    "invite_approval_note": "Needs package, state, vehicle, timing, and review before approval.",
                },
            )
            assert revision_response.status_code == 200
            assert revision_response.json()["invite_approval_status"] == "needs_revision"

            blocked_response = client.patch(
                f"/api/admin/launch-interest/{ids['archived']}",
                headers=_operator_headers(),
                json={
                    "invite_approval_status": "blocked",
                    "invite_approval_note": "Archived record stays blocked from any future send.",
                },
            )
            assert blocked_response.status_code == 200
            assert blocked_response.json()["invite_approval_status"] == "blocked"

            async with session_factory() as session:
                persisted = {
                    interest.normalized_email: interest
                    for interest in (await session.execute(select(LaunchInterest))).scalars().all()
                }
                assert persisted["ready@example.com"].invite_approval_status == "approved_for_future_send"
                assert persisted["archived-approval@example.com"].invite_approval_status == "blocked"
                assert persisted["waitlisted-approval@example.com"].invite_approval_status == "not_reviewed"
                assert persisted["invited-approval@example.com"].invite_approval_status == "not_reviewed"
                assert persisted["incomplete-approval@example.com"].invite_approval_status == "needs_revision"
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_admin_launch_interest_evidence_snapshots_are_operator_only_immutable_and_privacy_safe(monkeypatch):
    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        now = utc_now()
        internal_note = "Raw internal dispatch note must never leak."
        approval_note = "Raw approval note must stay out of immutable evidence."

        try:
            async with session_factory() as session:
                ready = LaunchInterest(
                    email="snapshot@example.com",
                    normalized_email="snapshot@example.com",
                    package_id="autopilot_buy",
                    zip_or_state="TX",
                    vehicle_year_make_model="2026 Toyota Camry",
                    timing="This month",
                    source="homepage",
                    status="reviewed",
                    internal_note=internal_note,
                    reviewed_at=now - timedelta(minutes=10),
                    invite_approval_status="approved_for_future_send",
                    invite_approval_note=approval_note,
                    invite_approval_reviewed_at=now - timedelta(minutes=9),
                    invite_approval_reviewed_by="Operator Reviewer",
                    metadata_json={"form_version": "founding-access-v1"},
                    created_at=now - timedelta(minutes=10),
                    updated_at=now - timedelta(minutes=10),
                )
                not_ready = LaunchInterest(
                    email="not-ready-snapshot@example.com",
                    normalized_email="not-ready-snapshot@example.com",
                    package_id="",
                    zip_or_state="75201",
                    vehicle_year_make_model=None,
                    timing=None,
                    source="homepage",
                    status="new",
                    metadata_json={"form_version": "founding-access-v1"},
                    created_at=now - timedelta(minutes=8),
                    updated_at=now - timedelta(minutes=8),
                )
                archived = LaunchInterest(
                    email="archived-snapshot@example.com",
                    normalized_email="archived-snapshot@example.com",
                    package_id="autopilot_buy",
                    zip_or_state="TX",
                    vehicle_year_make_model="2026 Toyota Camry",
                    timing="This month",
                    source="homepage",
                    status="archived",
                    reviewed_at=now - timedelta(minutes=7),
                    metadata_json={"form_version": "founding-access-v1"},
                    created_at=now - timedelta(minutes=7),
                    updated_at=now - timedelta(minutes=7),
                )
                blocked = LaunchInterest(
                    email="blocked-snapshot@example.com",
                    normalized_email="blocked-snapshot@example.com",
                    package_id="autopilot_buy",
                    zip_or_state="TX",
                    vehicle_year_make_model="2026 Toyota Camry",
                    timing="This month",
                    source="homepage",
                    status="reviewed",
                    reviewed_at=now - timedelta(minutes=6),
                    invite_approval_status="blocked",
                    invite_approval_note="Blocked note must not leak.",
                    invite_approval_reviewed_at=now - timedelta(minutes=5),
                    invite_approval_reviewed_by="Operator Reviewer",
                    metadata_json={"form_version": "founding-access-v1"},
                    created_at=now - timedelta(minutes=6),
                    updated_at=now - timedelta(minutes=6),
                )
                session.add_all([ready, not_ready, archived, blocked])
                await session.commit()
                ids = {
                    "ready": ready.id,
                    "not_ready": not_ready.id,
                    "archived": archived.id,
                    "blocked": blocked.id,
                }

            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            app.dependency_overrides[get_db] = override_db
            client = _client()

            blocked_without_operator = client.get(
                "/api/admin/launch-interest-evidence-snapshots",
                headers={"x-otdzen-internal-key": "topsecret"},
            )
            blocked_buyer_list = client.get(
                "/api/admin/launch-interest-evidence-snapshots",
                headers=_buyer_headers(),
            )
            blocked_buyer_create = client.post(
                f"/api/admin/launch-interest/{ids['ready']}/evidence-snapshots",
                headers=_buyer_headers(),
            )
            assert blocked_without_operator.status_code == 403
            assert blocked_buyer_list.status_code == 403
            assert blocked_buyer_create.status_code == 403

            created_response = client.post(
                f"/api/admin/launch-interest/{ids['ready']}/evidence-snapshots",
                headers=_operator_headers(),
            )
            assert created_response.status_code == 200
            created_payload = created_response.json()
            assert created_payload["snapshot_version"] == "founding-access-invite-evidence-snapshot-v1"
            assert created_payload["snapshot_key"].startswith(f"launch-interest-evidence-{ids['ready']}-")
            assert len(created_payload["fingerprint"]) == 64
            assert created_payload["current_fingerprint"] == created_payload["fingerprint"]
            assert created_payload["state_fingerprint_match"] is True
            assert created_payload["stale_readiness"] is False
            assert created_payload["status"] == "reviewed"
            assert created_payload["launch_ready"] is True
            assert created_payload["launch_readiness_score"] == 100
            assert created_payload["invite_approval_status"] == "approved_for_future_send"
            assert created_payload["read_only"] is True
            assert created_payload["immutable"] is True
            assert created_payload["privacy_safe"] is True
            assert created_payload["no_email_draft_created"] is True
            assert created_payload["no_invite_sent"] is True
            assert created_payload["no_email_provider_called"] is True
            assert created_payload["no_notification_created"] is True
            assert created_payload["no_queue_execution"] is True
            assert created_payload["no_checkout_started"] is True
            assert created_payload["no_payment_collected"] is True
            assert created_payload["no_subscription_started"] is True
            assert created_payload["no_dealer_outreach_started"] is True
            assert created_payload["no_stripe_runtime_used"] is True
            assert created_payload["safety_boundaries_json"]["copy"] == "Immutable no-send evidence snapshot."
            assert created_payload["approval_snapshot_json"]["approval_note_present"] is True
            assert created_payload["approval_snapshot_json"]["approval_note_length"] == len(approval_note)
            assert created_payload["snapshot_payload_json"]["prep_pack_snapshot"]["package_interest"] == "Autopilot Buy"
            assert "invite_template_snapshot" in created_payload["snapshot_payload_json"]
            created_text = str(created_payload)
            assert "snapshot@example.com" not in created_text
            assert not _contains_exact_scalar(created_payload, "75201")
            assert internal_note not in created_text
            assert approval_note not in created_text

            duplicate_response = client.post(
                f"/api/admin/launch-interest/{ids['ready']}/evidence-snapshots",
                headers=_operator_headers(),
            )
            assert duplicate_response.status_code == 200
            duplicate_payload = duplicate_response.json()
            assert duplicate_payload["id"] == created_payload["id"]
            assert duplicate_payload["fingerprint"] == created_payload["fingerprint"]

            list_response = client.get(
                f"/api/admin/launch-interest-evidence-snapshots?launch_interest_id={ids['ready']}",
                headers=_operator_headers(),
            )
            assert list_response.status_code == 200
            list_payload = list_response.json()
            assert list_payload["read_only"] is True
            assert list_payload["immutable"] is True
            assert list_payload["privacy_safe"] is True
            assert list_payload["non_executing"] is True
            assert list_payload["no_outbound_actions"] is True
            assert list_payload["no_checkout_started"] is True
            assert list_payload["no_payment_collected"] is True
            assert list_payload["no_dealer_outreach_started"] is True
            assert [snapshot["id"] for snapshot in list_payload["snapshots"]] == [created_payload["id"]]

            detail_response = client.get(
                f"/api/admin/launch-interest-evidence-snapshots/{created_payload['id']}",
                headers=_operator_headers(),
            )
            assert detail_response.status_code == 200
            assert detail_response.json()["fingerprint"] == created_payload["fingerprint"]

            async with session_factory() as session:
                ready_interest = await session.get(LaunchInterest, ids["ready"])
                assert ready_interest is not None
                ready_interest.status = "waitlisted"
                ready_interest.invite_approval_status = "needs_revision"
                ready_interest.updated_at = now + timedelta(minutes=5)
                await session.commit()

            stale_detail = client.get(
                f"/api/admin/launch-interest-evidence-snapshots/{created_payload['id']}",
                headers=_operator_headers(),
            )
            assert stale_detail.status_code == 200
            stale_payload = stale_detail.json()
            assert stale_payload["fingerprint"] == created_payload["fingerprint"]
            assert stale_payload["current_fingerprint"] != created_payload["fingerprint"]
            assert stale_payload["state_fingerprint_match"] is False
            assert stale_payload["stale_readiness"] is True
            assert stale_payload["status"] == "reviewed"

            refreshed_response = client.post(
                f"/api/admin/launch-interest/{ids['ready']}/evidence-snapshots",
                headers=_operator_headers(),
            )
            assert refreshed_response.status_code == 200
            refreshed_payload = refreshed_response.json()
            assert refreshed_payload["id"] != created_payload["id"]
            assert refreshed_payload["fingerprint"] != created_payload["fingerprint"]
            assert refreshed_payload["status"] == "waitlisted"
            assert refreshed_payload["launch_ready"] is False
            assert refreshed_payload["invite_approval_status"] == "needs_revision"
            assert refreshed_payload["state_fingerprint_match"] is True
            assert refreshed_payload["stale_readiness"] is False

            edge_payloads = {}
            for key in ("not_ready", "archived", "blocked"):
                response = client.post(
                    f"/api/admin/launch-interest/{ids[key]}/evidence-snapshots",
                    headers=_operator_headers(),
                )
                assert response.status_code == 200
                edge_payloads[key] = response.json()
                assert edge_payloads[key]["immutable"] is True
                assert edge_payloads[key]["privacy_safe"] is True
                assert edge_payloads[key]["no_invite_sent"] is True
                assert edge_payloads[key]["no_email_provider_called"] is True
                assert edge_payloads[key]["no_checkout_started"] is True
                assert edge_payloads[key]["no_payment_collected"] is True
                assert edge_payloads[key]["no_dealer_outreach_started"] is True

            assert edge_payloads["not_ready"]["launch_ready"] is False
            assert edge_payloads["not_ready"]["status"] == "new"
            assert edge_payloads["archived"]["launch_ready"] is False
            assert edge_payloads["archived"]["status"] == "archived"
            assert edge_payloads["blocked"]["invite_approval_status"] == "blocked"
            assert "Blocked note must not leak." not in str(edge_payloads["blocked"])

            async with session_factory() as session:
                snapshots = (
                    await session.execute(select(LaunchInterestEvidenceSnapshot).order_by(LaunchInterestEvidenceSnapshot.id))
                ).scalars().all()
                assert len(snapshots) == 5
                assert snapshots[0].fingerprint == created_payload["fingerprint"]
                assert snapshots[0].status == "reviewed"
                assert snapshots[1].status == "waitlisted"

                audits = (await session.execute(select(AuditEvent).order_by(AuditEvent.id))).scalars().all()
                assert [audit.event_type for audit in audits] == [
                    "launch_interest.evidence_snapshot_created",
                    "launch_interest.evidence_snapshot_created",
                    "launch_interest.evidence_snapshot_created",
                    "launch_interest.evidence_snapshot_created",
                    "launch_interest.evidence_snapshot_created",
                ]
                audit_payload_text = str([audit.payload_json for audit in audits])
                assert "snapshot@example.com" not in audit_payload_text
                assert "75201" not in audit_payload_text
                assert internal_note not in audit_payload_text
                assert approval_note not in audit_payload_text
                assert "Blocked note must not leak." not in audit_payload_text
                first_audit = audits[0].payload_json
                assert first_audit["ui_copy"] == "Immutable no-send evidence snapshot."
                assert first_audit["read_only"] is True
                assert first_audit["immutable"] is True
                assert first_audit["privacy_safe"] is True
                assert first_audit["raw_email_included"] is False
                assert first_audit["full_zip_included"] is False
                assert first_audit["internal_note_text_included"] is False
                assert first_audit["approval_note_text_included"] is False
                assert first_audit["email_draft_created"] is False
                assert first_audit["invite_sent"] is False
                assert first_audit["email_provider_called"] is False
                assert first_audit["notification_created"] is False
                assert first_audit["queue_executed"] is False
                assert first_audit["checkout_started"] is False
                assert first_audit["payment_collected"] is False
                assert first_audit["subscription_started"] is False
                assert first_audit["dealer_outreach_started"] is False
                assert first_audit["stripe_runtime_used"] is False
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_admin_launch_interest_release_candidate_bundles_are_operator_only_immutable_and_privacy_safe(monkeypatch):
    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        now = utc_now()
        internal_note = "Raw bundle internal note must never leak."
        approval_note = "Raw bundle approval note must stay private."

        try:
            async with session_factory() as session:
                ready = LaunchInterest(
                    email="bundle@example.com",
                    normalized_email="bundle@example.com",
                    package_id="autopilot_buy",
                    zip_or_state="TX",
                    vehicle_year_make_model="2026 Toyota Camry",
                    timing="This month",
                    source="homepage",
                    status="reviewed",
                    internal_note=internal_note,
                    reviewed_at=now - timedelta(minutes=10),
                    invite_approval_status="approved_for_future_send",
                    invite_approval_note=approval_note,
                    invite_approval_reviewed_at=now - timedelta(minutes=9),
                    invite_approval_reviewed_by="Operator Reviewer",
                    metadata_json={"form_version": "founding-access-v1"},
                    created_at=now - timedelta(minutes=10),
                    updated_at=now - timedelta(minutes=10),
                )
                blocked = LaunchInterest(
                    email="blocked-bundle@example.com",
                    normalized_email="blocked-bundle@example.com",
                    package_id="autopilot_buy",
                    zip_or_state="TX",
                    vehicle_year_make_model="2026 Toyota Camry",
                    timing="This month",
                    source="homepage",
                    status="reviewed",
                    reviewed_at=now - timedelta(minutes=8),
                    invite_approval_status="blocked",
                    invite_approval_note="Blocked bundle note must not leak.",
                    invite_approval_reviewed_at=now - timedelta(minutes=7),
                    invite_approval_reviewed_by="Operator Reviewer",
                    metadata_json={"form_version": "founding-access-v1"},
                    created_at=now - timedelta(minutes=8),
                    updated_at=now - timedelta(minutes=8),
                )
                archived = LaunchInterest(
                    email="archived-bundle@example.com",
                    normalized_email="archived-bundle@example.com",
                    package_id="autopilot_buy",
                    zip_or_state="75201",
                    vehicle_year_make_model="2026 Toyota Camry",
                    timing="This month",
                    source="homepage",
                    status="archived",
                    reviewed_at=now - timedelta(minutes=6),
                    metadata_json={"form_version": "founding-access-v1"},
                    created_at=now - timedelta(minutes=6),
                    updated_at=now - timedelta(minutes=6),
                )
                session.add_all([ready, blocked, archived])
                await session.commit()
                ids = {"ready": ready.id, "blocked": blocked.id, "archived": archived.id}

            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            app.dependency_overrides[get_db] = override_db
            client = _client()

            blocked_without_operator = client.get(
                "/api/admin/launch-interest-release-candidate-bundles",
                headers={"x-otdzen-internal-key": "topsecret"},
            )
            blocked_buyer_list = client.get(
                "/api/admin/launch-interest-release-candidate-bundles",
                headers=_buyer_headers(),
            )
            blocked_buyer_create = client.post(
                f"/api/admin/launch-interest/{ids['ready']}/release-candidate-bundles",
                headers=_buyer_headers(),
            )
            assert blocked_without_operator.status_code == 403
            assert blocked_buyer_list.status_code == 403
            assert blocked_buyer_create.status_code == 403

            missing_evidence_response = client.post(
                f"/api/admin/launch-interest/{ids['ready']}/release-candidate-bundles",
                headers=_operator_headers(),
            )
            assert missing_evidence_response.status_code == 200
            missing_evidence_payload = missing_evidence_response.json()
            assert missing_evidence_payload["bundle_version"] == "founding-access-release-candidate-bundle-v1"
            assert missing_evidence_payload["status"] == "needs_review"
            assert missing_evidence_payload["evidence_snapshot_ids"] == []
            assert "Missing immutable evidence snapshot." in missing_evidence_payload["blockers_json"]
            assert missing_evidence_payload["no_invite_sent"] is True
            assert missing_evidence_payload["no_payment_collected"] is True
            assert missing_evidence_payload["no_dealer_outreach_started"] is True

            snapshot_response = client.post(
                f"/api/admin/launch-interest/{ids['ready']}/evidence-snapshots",
                headers=_operator_headers(),
            )
            assert snapshot_response.status_code == 200
            snapshot_payload = snapshot_response.json()

            created_response = client.post(
                f"/api/admin/launch-interest/{ids['ready']}/release-candidate-bundles",
                headers=_operator_headers(),
            )
            assert created_response.status_code == 200
            created_payload = created_response.json()
            assert created_payload["id"] != missing_evidence_payload["id"]
            assert created_payload["bundle_key"].startswith(f"launch-interest-release-candidate-{ids['ready']}-")
            assert len(created_payload["fingerprint"]) == 64
            assert created_payload["current_fingerprint"] == created_payload["fingerprint"]
            assert created_payload["state_fingerprint_match"] is True
            assert created_payload["stale_readiness"] is False
            assert created_payload["stale_snapshot"] is False
            assert created_payload["status"] == "ready_for_launch_review"
            assert created_payload["launch_ready"] is True
            assert created_payload["readiness_score"] == 100
            assert created_payload["approval_status"] == "approved_for_future_send"
            assert created_payload["evidence_snapshot_ids"] == [snapshot_payload["id"]]
            assert created_payload["evidence_snapshot_refs_json"][0]["fingerprint"] == snapshot_payload["fingerprint"]
            assert created_payload["release_gate_snapshot_json"]["ready_for_launch_review"] is True
            assert created_payload["blockers_json"] == []
            assert created_payload["read_only"] is True
            assert created_payload["immutable"] is True
            assert created_payload["privacy_safe"] is True
            assert created_payload["no_email_draft_created"] is True
            assert created_payload["no_invite_sent"] is True
            assert created_payload["no_email_provider_called"] is True
            assert created_payload["no_notification_created"] is True
            assert created_payload["no_queue_execution"] is True
            assert created_payload["no_checkout_started"] is True
            assert created_payload["no_payment_collected"] is True
            assert created_payload["no_subscription_started"] is True
            assert created_payload["no_dealer_outreach_started"] is True
            assert created_payload["no_stripe_runtime_used"] is True
            assert created_payload["safety_boundaries_json"]["copy"] == "Release candidate bundle"
            assert created_payload["safety_boundaries_json"]["no_send_copy"] == "No Send Capability"
            assert created_payload["safety_boundaries_json"]["no_payment_copy"] == "No Payment Capability"
            assert created_payload["safety_boundaries_json"]["no_dealer_copy"] == "No Dealer Outreach Capability"
            created_text = str(created_payload)
            assert "bundle@example.com" not in created_text
            assert internal_note not in created_text
            assert approval_note not in created_text

            duplicate_response = client.post(
                f"/api/admin/launch-interest/{ids['ready']}/release-candidate-bundles",
                headers=_operator_headers(),
            )
            assert duplicate_response.status_code == 200
            duplicate_payload = duplicate_response.json()
            assert duplicate_payload["id"] == created_payload["id"]
            assert duplicate_payload["fingerprint"] == created_payload["fingerprint"]

            list_response = client.get(
                f"/api/admin/launch-interest-release-candidate-bundles?launch_interest_id={ids['ready']}",
                headers=_operator_headers(),
            )
            assert list_response.status_code == 200
            list_payload = list_response.json()
            assert list_payload["read_only"] is True
            assert list_payload["immutable"] is True
            assert list_payload["privacy_safe"] is True
            assert list_payload["non_executing"] is True
            assert list_payload["no_outbound_actions"] is True
            assert list_payload["no_invite_sent"] is True
            assert list_payload["no_email_generation"] is True
            assert list_payload["no_notification_creation"] is True
            assert list_payload["no_checkout_started"] is True
            assert list_payload["no_payment_collected"] is True
            assert list_payload["no_dealer_outreach_started"] is True
            assert list_payload["no_stripe_runtime_used"] is True
            assert [bundle["id"] for bundle in list_payload["bundles"]] == [
                created_payload["id"],
                missing_evidence_payload["id"],
            ]

            detail_response = client.get(
                f"/api/admin/launch-interest-release-candidate-bundles/{created_payload['id']}",
                headers=_operator_headers(),
            )
            assert detail_response.status_code == 200
            assert detail_response.json()["fingerprint"] == created_payload["fingerprint"]

            async with session_factory() as session:
                ready_interest = await session.get(LaunchInterest, ids["ready"])
                assert ready_interest is not None
                ready_interest.status = "waitlisted"
                ready_interest.invite_approval_status = "needs_revision"
                ready_interest.updated_at = now + timedelta(minutes=5)
                await session.commit()

            stale_detail = client.get(
                f"/api/admin/launch-interest-release-candidate-bundles/{created_payload['id']}",
                headers=_operator_headers(),
            )
            assert stale_detail.status_code == 200
            stale_payload = stale_detail.json()
            assert stale_payload["fingerprint"] == created_payload["fingerprint"]
            assert stale_payload["current_fingerprint"] != created_payload["fingerprint"]
            assert stale_payload["state_fingerprint_match"] is False
            assert stale_payload["stale_readiness"] is True
            assert stale_payload["stale_snapshot"] is True

            refreshed_snapshot_response = client.post(
                f"/api/admin/launch-interest/{ids['ready']}/evidence-snapshots",
                headers=_operator_headers(),
            )
            assert refreshed_snapshot_response.status_code == 200
            refreshed_bundle_response = client.post(
                f"/api/admin/launch-interest/{ids['ready']}/release-candidate-bundles",
                headers=_operator_headers(),
            )
            assert refreshed_bundle_response.status_code == 200
            refreshed_bundle = refreshed_bundle_response.json()
            assert refreshed_bundle["id"] != created_payload["id"]
            assert refreshed_bundle["fingerprint"] != created_payload["fingerprint"]
            assert refreshed_bundle["status"] == "needs_review"
            assert refreshed_bundle["approval_status"] == "needs_revision"
            assert refreshed_bundle["state_fingerprint_match"] is True

            for key in ("blocked", "archived"):
                snapshot = client.post(
                    f"/api/admin/launch-interest/{ids[key]}/evidence-snapshots",
                    headers=_operator_headers(),
                )
                assert snapshot.status_code == 200
                bundle = client.post(
                    f"/api/admin/launch-interest/{ids[key]}/release-candidate-bundles",
                    headers=_operator_headers(),
                )
                assert bundle.status_code == 200
                payload = bundle.json()
                assert payload["status"] == "blocked"
                assert payload["immutable"] is True
                assert payload["privacy_safe"] is True
                assert payload["no_invite_sent"] is True
                assert payload["no_checkout_started"] is True
                assert payload["no_payment_collected"] is True
                assert payload["no_dealer_outreach_started"] is True
                assert "Blocked bundle note must not leak." not in str(payload)
                assert "75201" not in str(payload)

            async with session_factory() as session:
                bundles = (
                    await session.execute(
                        select(LaunchInterestReleaseCandidateBundle).order_by(LaunchInterestReleaseCandidateBundle.id)
                    )
                ).scalars().all()
                assert len(bundles) == 5
                assert bundles[0].status == "needs_review"
                assert bundles[1].status == "ready_for_launch_review"
                assert bundles[2].status == "needs_review"
                assert bundles[3].status == "blocked"
                assert bundles[4].status == "blocked"

                bundle_audits = (
                    await session.execute(
                        select(AuditEvent)
                        .where(AuditEvent.event_type == "launch_interest.release_candidate_bundle_created")
                        .order_by(AuditEvent.id)
                    )
                ).scalars().all()
                assert len(bundle_audits) == 5
                audit_payload_text = str([audit.payload_json for audit in bundle_audits])
                assert "bundle@example.com" not in audit_payload_text
                assert "blocked-bundle@example.com" not in audit_payload_text
                assert "archived-bundle@example.com" not in audit_payload_text
                assert "75201" not in audit_payload_text
                assert internal_note not in audit_payload_text
                assert approval_note not in audit_payload_text
                assert "Blocked bundle note must not leak." not in audit_payload_text
                ready_audit = bundle_audits[1].payload_json
                assert ready_audit["ui_copy"] == "Release candidate bundle"
                assert ready_audit["review_copy"] == "Immutable review artifact"
                assert ready_audit["ready_copy"] == "Ready for Launch Review"
                assert ready_audit["read_only"] is True
                assert ready_audit["immutable"] is True
                assert ready_audit["privacy_safe"] is True
                assert ready_audit["raw_email_included"] is False
                assert ready_audit["full_zip_included"] is False
                assert ready_audit["internal_note_text_included"] is False
                assert ready_audit["approval_note_text_included"] is False
                assert ready_audit["email_draft_created"] is False
                assert ready_audit["invite_sent"] is False
                assert ready_audit["email_provider_called"] is False
                assert ready_audit["notification_created"] is False
                assert ready_audit["queue_executed"] is False
                assert ready_audit["checkout_started"] is False
                assert ready_audit["payment_collected"] is False
                assert ready_audit["subscription_started"] is False
                assert ready_audit["dealer_outreach_started"] is False
                assert ready_audit["stripe_runtime_used"] is False
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_admin_launch_interest_queue_filters_and_updates_with_safe_events(monkeypatch):
    async def scenario():
        engine, session_factory = await _engine_session()

        async def override_db():
            async with session_factory() as session:
                yield session

        now = utc_now()

        try:
            async with session_factory() as session:
                session.add_all(
                    [
                        LaunchInterest(
                            email="queue@example.com",
                            normalized_email="queue@example.com",
                            package_id="autopilot_buy",
                            zip_or_state="TX",
                            vehicle_year_make_model="2026 Toyota Camry",
                            timing="This month",
                            source="homepage",
                            metadata_json={"form_version": "founding-access-v1"},
                            created_at=now - timedelta(hours=3),
                            updated_at=now - timedelta(hours=3),
                        ),
                        LaunchInterest(
                            email="reviewed@example.com",
                            normalized_email="reviewed@example.com",
                            package_id="deal_check_pass",
                            zip_or_state="CA",
                            vehicle_year_make_model=None,
                            timing="60 days",
                            source="homepage",
                            status="reviewed",
                            internal_note="Already reviewed",
                            reviewed_at=now - timedelta(hours=2),
                            metadata_json={"form_version": "founding-access-v1"},
                            created_at=now - timedelta(hours=2),
                            updated_at=now - timedelta(hours=2),
                        ),
                        LaunchInterest(
                            email="invited@example.com",
                            normalized_email="invited@example.com",
                            package_id="autopilot_buy",
                            zip_or_state="TX",
                            vehicle_year_make_model="Honda CR-V",
                            timing="90 days",
                            source="homepage",
                            status="invited",
                            reviewed_at=now - timedelta(hours=1),
                            metadata_json={"form_version": "founding-access-v1"},
                            created_at=now - timedelta(hours=1),
                            updated_at=now - timedelta(hours=1),
                        ),
                        LaunchInterest(
                            email="waitlisted@example.com",
                            normalized_email="waitlisted@example.com",
                            package_id="autopilot_buy",
                            zip_or_state="TX",
                            vehicle_year_make_model="2026 Toyota Camry",
                            timing="30 days",
                            source="homepage",
                            status="waitlisted",
                            reviewed_at=now - timedelta(minutes=45),
                            metadata_json={"form_version": "founding-access-v1"},
                            created_at=now - timedelta(minutes=45),
                            updated_at=now - timedelta(minutes=45),
                        ),
                        LaunchInterest(
                            email="archived@example.com",
                            normalized_email="archived@example.com",
                            package_id="autopilot_buy",
                            zip_or_state="TX",
                            vehicle_year_make_model="2026 Toyota Camry",
                            timing="30 days",
                            source="homepage",
                            status="archived",
                            reviewed_at=now - timedelta(minutes=30),
                            metadata_json={"form_version": "founding-access-v1"},
                            created_at=now - timedelta(minutes=30),
                            updated_at=now - timedelta(minutes=30),
                        ),
                        LaunchInterest(
                            email="edge@example.com",
                            normalized_email="edge@example.com",
                            package_id="",
                            zip_or_state="North Texas",
                            vehicle_year_make_model=None,
                            timing=None,
                            source="homepage",
                            metadata_json={"form_version": "founding-access-v1"},
                            created_at=now - timedelta(minutes=15),
                            updated_at=now - timedelta(minutes=15),
                        ),
                    ]
                )
                await session.commit()

            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            app.dependency_overrides[get_db] = override_db
            client = _client()

            blocked_without_operator = client.get(
                "/api/admin/launch-interest",
                headers={"x-otdzen-internal-key": "topsecret"},
            )
            blocked_buyer = client.get("/api/admin/launch-interest", headers=_buyer_headers())
            assert blocked_without_operator.status_code == 403
            assert blocked_buyer.status_code == 403

            filtered = client.get(
                "/api/admin/launch-interest?status=new&package_id=autopilot_buy&state=TX&timing=This%20month",
                headers=_operator_headers(),
            )
            assert filtered.status_code == 200
            payload = filtered.json()
            assert payload["total_count"] == 1
            assert payload["no_payment_collected"] is True
            assert payload["no_subscription_started"] is True
            assert payload["no_checkout_session_created"] is True
            assert payload["no_outbound_email_started"] is True
            assert payload["no_dealer_outreach_started"] is True
            item = payload["submissions"][0]
            assert item["status"] == "new"
            assert item["masked_email"] == "q***@example.com"
            assert item["location_label"] == "TX"
            assert item["internal_note"] is None
            assert item["reviewed_at"] is None
            assert item["invite_approval_status"] == "not_reviewed"
            assert item["invite_approval_note"] is None
            assert item["invite_approval_reviewed_at"] is None
            assert item["invite_approval_reviewer"] is None
            assert item["invite_approval_future_send_only"] is True
            assert item["invite_approval_no_send_triggered"] is True
            assert item["invite_approval_no_notification_created"] is True
            assert item["launch_ready"] is False
            assert item["launch_readiness_score"] == 80
            assert item["launch_readiness_reasons"] == [
                "Package selected",
                "State supplied",
                "Vehicle supplied",
                "Timing supplied",
                "Review status still new",
            ]
            prep_pack = item["launch_prep_pack"]
            assert prep_pack["invite_prep_summary"] == (
                "Not launch-ready yet: Autopilot Buy interest in TX needs manual review "
                "of the readiness reasons before any access decision."
            )
            assert prep_pack["package_interest"] == "Autopilot Buy"
            assert prep_pack["buyer_context"] == "Masked contact q***@example.com; location TX; review status New."
            assert prep_pack["vehicle_timing_signals"] == [
                "Vehicle supplied: 2026 Toyota Camry",
                "Timing supplied: This month",
            ]
            assert prep_pack["readiness_reasons"] == item["launch_readiness_reasons"]
            assert prep_pack["recommended_manual_next_step"] == (
                "Complete the missing readiness context before any manual launch-access decision."
            )
            assert "No email draft generated" in prep_pack["no_send_safety_status"]
            assert "no invite sent" in prep_pack["no_send_safety_status"]
            assert "no checkout started" in prep_pack["no_send_safety_status"]
            assert "no dealer outreach started" in prep_pack["no_send_safety_status"]
            assert prep_pack["no_email_draft_generated"] is True
            assert prep_pack["no_invite_sent"] is True
            assert prep_pack["no_checkout_started"] is True
            assert prep_pack["no_dealer_outreach_started"] is True
            invite_template = item["launch_invite_template"]
            assert invite_template["invite_subject"] == "OTDZEN founding access: manual review needed"
            assert invite_template["invite_preview"] == (
                "This record is not ready for an invite preview. Review the readiness reasons before using invite "
                "content. No payment has been collected, no subscription has started, and no dealer outreach has started."
            )
            assert "Autopilot Buy" in invite_template["package_summary"]
            assert "launch readiness score 80/100" in invite_template["package_summary"]
            assert invite_template["what_happens_next"] == (
                "Complete the missing readiness context before any manual launch-access decision."
            )
            assert "No send capability exists" in invite_template["safety_boundary"]
            assert "no email draft exists" in invite_template["safety_boundary"]
            assert "no email provider integration exists" in invite_template["safety_boundary"]
            assert "no notification record exists" in invite_template["safety_boundary"]
            assert "no queue execution occurs" in invite_template["safety_boundary"]
            assert "no Stripe runtime is used" in invite_template["safety_boundary"]
            assert invite_template["template_inputs"] == [
                "Package: Autopilot Buy",
                "State: TX",
                "Location: TX",
                "Timing supplied: This month",
                "Vehicle supplied: 2026 Toyota Camry",
                "Review status: New",
                "Launch readiness score: 80/100",
            ]
            assert invite_template["read_only"] is True
            assert invite_template["preview_only"] is True
            assert invite_template["non_editing"] is True
            assert invite_template["non_sending"] is True
            assert invite_template["non_executing"] is True
            assert invite_template["no_send_capability_exists"] is True
            assert invite_template["no_email_draft_created"] is True
            assert invite_template["no_email_provider_integration"] is True
            assert invite_template["no_email_generation_job_created"] is True
            assert invite_template["no_notification_record_created"] is True
            assert invite_template["no_queue_execution"] is True
            assert invite_template["no_invite_sent"] is True
            assert invite_template["no_checkout_started"] is True
            assert invite_template["no_payment_collected"] is True
            assert invite_template["no_subscription_started"] is True
            assert invite_template["no_dealer_outreach_started"] is True
            assert invite_template["no_stripe_runtime_used"] is True
            assert "queue@example.com" not in str(payload)
            assert "75201" not in str(payload)

            note = "Manual invite candidate. No outbound email sent."
            approval_note = "Preview can be approved for a future-send milestone after final operator review."
            updated = client.patch(
                f"/api/admin/launch-interest/{item['id']}",
                headers=_operator_headers(),
                json={
                    "status": "reviewed",
                    "internal_note": note,
                    "invite_approval_status": "approved_for_future_send",
                    "invite_approval_note": approval_note,
                },
            )
            assert updated.status_code == 200
            updated_payload = updated.json()
            assert updated_payload["status"] == "reviewed"
            assert updated_payload["internal_note"] == note
            assert updated_payload["reviewed_at"] is not None
            assert updated_payload["invite_approval_status"] == "approved_for_future_send"
            assert updated_payload["invite_approval_note"] == approval_note
            assert updated_payload["invite_approval_reviewed_at"] is not None
            assert updated_payload["invite_approval_reviewer"] == "Operator"
            assert updated_payload["invite_approval_future_send_only"] is True
            assert updated_payload["invite_approval_no_send_triggered"] is True
            assert updated_payload["invite_approval_no_notification_created"] is True
            assert updated_payload["masked_email"] == "q***@example.com"
            assert updated_payload["launch_ready"] is True
            assert updated_payload["launch_readiness_score"] == 100
            assert updated_payload["launch_readiness_reasons"] == [
                "Package selected",
                "State supplied",
                "Vehicle supplied",
                "Timing supplied",
                "Review status is reviewed",
            ]
            updated_prep_pack = updated_payload["launch_prep_pack"]
            assert updated_prep_pack["invite_prep_summary"] == (
                "Ready for manual launch-access review: Autopilot Buy interest in TX "
                "has package, location, vehicle, timing, and reviewed status."
            )
            assert updated_prep_pack["readiness_reasons"] == updated_payload["launch_readiness_reasons"]
            assert updated_prep_pack["recommended_manual_next_step"] == (
                "Manually review buyer context and decide whether to grant launch access outside OTDZEN automation."
            )
            assert updated_prep_pack["no_email_draft_generated"] is True
            assert updated_prep_pack["no_invite_sent"] is True
            assert updated_prep_pack["no_checkout_started"] is True
            assert updated_prep_pack["no_dealer_outreach_started"] is True
            assert note not in str(updated_prep_pack)
            updated_invite_template = updated_payload["launch_invite_template"]
            assert updated_invite_template["invite_subject"] == "OTDZEN founding access: Autopilot Buy next step"
            assert updated_invite_template["invite_preview"] == (
                "Hi, this is OTDZEN. Your Autopilot Buy interest is ready for a manual launch-access review. "
                "We have vehicle supplied: 2026 Toyota Camry, timing supplied: This month, and state TX. "
                "No payment has been collected, no subscription has started, and no dealer outreach has started."
            )
            assert "launch readiness score 100/100" in updated_invite_template["package_summary"]
            assert updated_invite_template["what_happens_next"] == (
                "Operator may manually decide whether to grant launch access. The buyer stays in control of any "
                "future workspace, checkout, or Autopilot step."
            )
            assert updated_invite_template["read_only"] is True
            assert updated_invite_template["preview_only"] is True
            assert updated_invite_template["non_editing"] is True
            assert updated_invite_template["non_sending"] is True
            assert updated_invite_template["non_executing"] is True
            assert updated_invite_template["no_email_draft_created"] is True
            assert updated_invite_template["no_email_provider_integration"] is True
            assert updated_invite_template["no_email_generation_job_created"] is True
            assert updated_invite_template["no_notification_record_created"] is True
            assert updated_invite_template["no_queue_execution"] is True
            assert updated_invite_template["no_invite_sent"] is True
            assert updated_invite_template["no_checkout_started"] is True
            assert updated_invite_template["no_payment_collected"] is True
            assert updated_invite_template["no_subscription_started"] is True
            assert updated_invite_template["no_dealer_outreach_started"] is True
            assert updated_invite_template["no_stripe_runtime_used"] is True
            assert note not in str(updated_invite_template)
            assert approval_note not in str(updated_invite_template)
            assert "queue@example.com" not in str(updated_payload)
            assert "75201" not in str(updated_payload)

            duplicate_approval = client.patch(
                f"/api/admin/launch-interest/{item['id']}",
                headers=_operator_headers(),
                json={
                    "status": "reviewed",
                    "internal_note": note,
                    "invite_approval_status": "approved_for_future_send",
                    "invite_approval_note": approval_note,
                },
            )
            assert duplicate_approval.status_code == 200

            prioritized = client.get("/api/admin/launch-interest", headers=_operator_headers())
            assert prioritized.status_code == 200
            prioritized_payload = prioritized.json()
            assert prioritized_payload["submissions"][0]["id"] == item["id"]
            assert prioritized_payload["submissions"][0]["launch_ready"] is True
            invited_item = next(
                submission for submission in prioritized_payload["submissions"] if submission["status"] == "invited"
            )
            assert invited_item["launch_ready"] is False
            assert "Already invited" in invited_item["launch_readiness_reasons"]
            assert invited_item["launch_prep_pack"]["recommended_manual_next_step"] == (
                "Already invited; do not re-enter the launch invite queue."
            )
            assert invited_item["launch_invite_template"]["invite_subject"] == "OTDZEN founding access: already invited"
            assert invited_item["launch_invite_template"]["what_happens_next"] == (
                "Already invited; do not resend or execute an invite from OTDZEN automation."
            )
            waitlisted_item = next(
                submission for submission in prioritized_payload["submissions"] if submission["status"] == "waitlisted"
            )
            archived_item = next(
                submission for submission in prioritized_payload["submissions"] if submission["status"] == "archived"
            )
            edge_item = next(
                submission for submission in prioritized_payload["submissions"] if submission["masked_email"] == "e***@example.com"
            )
            assert waitlisted_item["launch_ready"] is False
            assert archived_item["launch_ready"] is False
            assert "Manually waitlisted" in waitlisted_item["launch_readiness_reasons"]
            assert "Archived submissions are not launch ready" in archived_item["launch_readiness_reasons"]
            assert waitlisted_item["launch_prep_pack"]["recommended_manual_next_step"] == (
                "Keep waitlisted until an operator changes status after manual review."
            )
            assert archived_item["launch_prep_pack"]["recommended_manual_next_step"] == (
                "Archived; no launch access follow-up."
            )
            assert waitlisted_item["launch_invite_template"]["invite_subject"] == "OTDZEN founding access: waitlist review"
            assert archived_item["launch_invite_template"]["invite_subject"] == "OTDZEN founding access: archived"
            assert edge_item["launch_prep_pack"]["package_interest"] == "Unknown package"
            assert edge_item["launch_prep_pack"]["vehicle_timing_signals"] == [
                "Vehicle missing",
                "Timing missing",
            ]
            assert edge_item["launch_readiness_reasons"] == [
                "Package missing",
                "State missing",
                "Vehicle missing",
                "Timing missing",
                "Review status still new",
            ]
            assert edge_item["launch_invite_template"]["invite_subject"] == "OTDZEN founding access: manual review needed"
            assert "Unknown package" in edge_item["launch_invite_template"]["package_summary"]
            assert edge_item["launch_invite_template"]["template_inputs"] == [
                "Package: Unknown package",
                "State: State missing",
                "Location: Provided",
                "Timing missing",
                "Vehicle missing",
                "Review status: New",
                "Launch readiness score: 0/100",
            ]

            bad_status = client.patch(
                f"/api/admin/launch-interest/{item['id']}",
                headers=_operator_headers(),
                json={"status": "prospect"},
            )
            assert bad_status.status_code == 422

            bad_approval = client.patch(
                f"/api/admin/launch-interest/{item['id']}",
                headers=_operator_headers(),
                json={"invite_approval_status": "send_now"},
            )
            assert bad_approval.status_code == 422

            large_note = client.patch(
                f"/api/admin/launch-interest/{item['id']}",
                headers=_operator_headers(),
                json={"internal_note": "x" * 2001},
            )
            assert large_note.status_code == 422

            large_approval_note = client.patch(
                f"/api/admin/launch-interest/{item['id']}",
                headers=_operator_headers(),
                json={"invite_approval_note": "x" * 1001},
            )
            assert large_approval_note.status_code == 422

            async with session_factory() as session:
                interest = await session.get(LaunchInterest, item["id"])
                assert interest is not None
                assert interest.status == "reviewed"
                assert interest.internal_note == note
                assert interest.reviewed_at is not None
                assert interest.invite_approval_status == "approved_for_future_send"
                assert interest.invite_approval_note == approval_note
                assert interest.invite_approval_reviewed_at is not None
                assert interest.invite_approval_reviewed_by == "Operator"

                audits = (await session.execute(select(AuditEvent).order_by(AuditEvent.id))).scalars().all()
                assert [audit.event_type for audit in audits] == [
                    "launch_interest.status_changed",
                    "launch_interest.note_changed",
                    "launch_interest.invite_approval_changed",
                ]
                audit_payload_text = str([audit.payload_json for audit in audits])
                assert "queue@example.com" not in audit_payload_text
                assert "75201" not in audit_payload_text
                assert note not in audit_payload_text
                assert approval_note not in audit_payload_text
                assert "next_note_length" in audit_payload_text
                assert "next_invite_approval_note_length" in audit_payload_text
                invite_approval_audit = audits[-1]
                assert invite_approval_audit.payload_json["previous_invite_approval_status"] == "not_reviewed"
                assert invite_approval_audit.payload_json["next_invite_approval_status"] == "approved_for_future_send"
                assert invite_approval_audit.payload_json["invite_sent"] is False
                assert invite_approval_audit.payload_json["email_draft_created"] is False
                assert invite_approval_audit.payload_json["email_provider_called"] is False
                assert invite_approval_audit.payload_json["notification_created"] is False
                assert invite_approval_audit.payload_json["queue_executed"] is False

                events = (await session.execute(select(ProductEvent))).scalars().all()
                assert len(events) == 1
                event = events[0]
                assert event.event_name == "launch_interest_operator_updated"
                assert event.entity_type == "launch_interest"
                assert event.entity_id == str(item["id"])
                assert event.properties_json == {
                    "package_id": "autopilot_buy",
                    "previous_status": "new",
                    "status": "reviewed",
                    "status_changed": True,
                    "note_changed": True,
                    "note_present": True,
                    "reviewed_at_recorded": True,
                    "invite_approval_changed": True,
                    "invite_approval_status": "approved_for_future_send",
                    "invite_approval_note_present": True,
                    "invite_approval_reviewed_at_recorded": True,
                    "invite_sent": False,
                    "email_draft_created": False,
                    "email_provider_called": False,
                    "notification_created": False,
                    "queue_executed": False,
                    "payment_collected": False,
                    "checkout_session_created": False,
                    "subscription_started": False,
                    "dealer_outreach_started": False,
                }
                event_text = str(event.properties_json)
                assert "queue@example.com" not in event_text
                assert "75201" not in event_text
                assert note not in event_text
                assert approval_note not in event_text
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())
