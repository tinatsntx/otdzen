import asyncio
from datetime import timedelta
from pathlib import Path
import subprocess

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from packages.core.enums import FinanceMode, RequestStatus
from packages.core.time import utc_now
from packages.db.database import Base, get_db
from packages.db.models import (
    Buyer,
    ContactDiscoveryAttempt,
    ContactEvidence,
    Conversation,
    Dealer,
    DealerContactPoint,
    Message,
    VehicleRequest,
    WebchatTranscript,
)
from services.api.main import app, run_contact_discovery_queue_iteration
from services.messaging.webchat_discovery.extraction import choose_best_email, extract_emails_from_text
from services.messaging.webchat_discovery import runner as discovery_runner
from services.messaging.webchat_discovery.models import (
    BrowserArtifact,
    BrowserDiscoveryResult,
    DiscoveredEmail,
    TranscriptEntry,
)
from services.policy.middleware import policy_service


def _client() -> TestClient:
    return TestClient(app, base_url="https://api.otdzen.app")


def _buyer_headers() -> dict[str, str]:
    return {
        "x-otdzen-internal-key": "topsecret",
        "x-otdzen-buyer-id": "1",
        "x-otdzen-buyer-email": "buyer@example.com",
        "x-otdzen-buyer-name": "Buyer Example",
    }


async def _seed_contact_discovery_request(session, *, existing_dealer_email: str | None = None) -> None:
    buyer = Buyer(
        id=1,
        email="buyer@example.com",
        legal_name="Buyer Example",
        home_state="TX",
        active=True,
    )
    dealer = Dealer(
        id=1,
        rooftop_name="City Toyota",
        group_name="City Auto",
        state="TX",
        city="Austin",
        franchise_brand="Toyota",
        primary_domain="citytoyota.com",
        contact_email=existing_dealer_email,
        response_score=0.9,
        active=True,
    )
    vehicle_request = VehicleRequest(
        id=1,
        buyer_id=1,
        purchase_state="TX",
        make="Toyota",
        model="4Runner",
        trim="TRD Pro",
        year_range="2026",
        drivetrain="4WD",
        msrp_cap=62000,
        target_otd=39800,
        finance_mode=FinanceMode.CASH,
        radius_miles=250,
        status=RequestStatus.AWAITING_QUOTES,
    )
    session.add_all([buyer, dealer, vehicle_request])
    await session.flush()


def test_extract_contact_discovery_email_candidates():
    text = "Email our internet manager at john.smith at citytoyota dot com or sales@citytoyota.com."
    emails = extract_emails_from_text(text)
    assert "john.smith@citytoyota.com" in emails
    assert "sales@citytoyota.com" in emails
    assert choose_best_email(emails, dealer_domain="citytoyota.com").endswith("@citytoyota.com")


def test_choose_best_email_rejects_privacy_only_addresses():
    assert choose_best_email(["privacy@dealer.example"], dealer_domain="dealer.example") is None
    assert (
        choose_best_email(["privacy@dealer.example", "sales@dealer.example"], dealer_domain="dealer.example")
        == "sales@dealer.example"
    )


def test_failed_chromium_install_can_retry(monkeypatch):
    attempts: list[list[str]] = []

    def fake_run(*args, **kwargs):
        attempts.append(list(args[0]))
        if len(attempts) == 1:
            raise subprocess.CalledProcessError(1, args[0])
        return None

    monkeypatch.setattr(discovery_runner.subprocess, "run", fake_run)
    monkeypatch.setattr(discovery_runner, "_browser_install_attempted", False)
    monkeypatch.setenv("OTDZEN_PLAYWRIGHT_AUTO_INSTALL", "true")

    try:
        discovery_runner._install_chromium_browser()

        assert attempts == [
            [discovery_runner.sys.executable, "-m", "playwright", "install", "chromium-headless-shell"],
            [discovery_runner.sys.executable, "-m", "playwright", "install", "chromium"],
        ]
        assert discovery_runner._browser_install_attempted is True

        discovery_runner._install_chromium_browser()
        assert len(attempts) == 2

        discovery_runner._install_chromium_browser(force=True)
        assert len(attempts) == 4
    finally:
        monkeypatch.setattr(discovery_runner, "_browser_install_attempted", False)


def test_launch_failure_requires_install_when_browser_binary_is_missing():
    missing_browser_error = RuntimeError(
        "BrowserType.launch: Executable doesn't exist at /opt/render/.cache/ms-playwright/chromium_headless_shell"
    )
    assert discovery_runner._launch_failure_requires_browser_install(missing_browser_error) is True


def test_chat_navigation_candidates_recover_from_clicklane_redirect():
    candidates = discovery_runner._chat_navigation_candidates(
        "https://parkplacelexusplano.com",
        "https://www.parkplacelexusplano.com/clicklane.htm",
    )

    assert candidates[0] == "https://www.parkplacelexusplano.com/clicklane.htm"
    assert "https://www.parkplacelexusplano.com/" in candidates
    assert "https://parkplacelexusplano.com/" in candidates
    assert "https://www.parkplacelexusplano.com/contact-us" in candidates


def test_chat_navigation_candidates_preserve_https_recovery_after_http_fallback():
    candidates = discovery_runner._chat_navigation_candidates(
        "https://parkplacelexusgrapevine.com",
        "http://www.parkplacelexusgrapevine.com/",
    )

    assert candidates[0] == "http://www.parkplacelexusgrapevine.com/"
    assert "https://www.parkplacelexusgrapevine.com/" in candidates
    assert "https://parkplacelexusgrapevine.com/" in candidates


def test_playwright_auto_install_defaults_to_disabled(monkeypatch):
    monkeypatch.delenv("OTDZEN_PLAYWRIGHT_AUTO_INSTALL", raising=False)
    assert discovery_runner._playwright_auto_install_enabled() is False
    monkeypatch.setenv("OTDZEN_PLAYWRIGHT_AUTO_INSTALL", "true")
    assert discovery_runner._playwright_auto_install_enabled() is True


def test_browser_context_defaults_use_stealth_profile():
    kwargs = discovery_runner._browser_context_kwargs()
    assert kwargs["user_agent"] == discovery_runner.STEALTH_USER_AGENT
    assert kwargs["locale"] == "en-US"
    assert kwargs["timezone_id"] == "America/Chicago"
    assert kwargs["viewport"] == {"width": 1440, "height": 900}
    assert kwargs["ignore_https_errors"] is True


def test_stealth_init_script_masks_window_webdriver_and_vendor_headless_checks():
    script = discovery_runner.STEALTH_INIT_SCRIPT
    assert "Object.defineProperty(window, 'webdriver'" in script
    assert "window.ggFramework.checkHeadless = () => false;" in script


def test_shadow_launcher_matching_requires_chat_semantics():
    runner_source = Path(discovery_runner.__file__).read_text(encoding="utf-8")
    assert "const hasChatSemantic = (" in runner_source
    assert "(['button', 'a'].includes(element.tagName.toLowerCase()) || role === 'button' || role === 'switch') &&" in runner_source


def test_goto_with_http_fallback_for_https_transport_errors():
    class FakePage:
        def __init__(self) -> None:
            self.calls: list[str] = []
            self.url: str | None = None

        async def goto(self, url: str, wait_until: str = "domcontentloaded") -> None:
            self.calls.append(url)
            if url.startswith("https://"):
                raise RuntimeError(f"Page.goto: net::ERR_SSL_VERSION_OR_CIPHER_MISMATCH at {url}")
            self.url = url

    page = FakePage()
    final_url = asyncio.run(
        discovery_runner._goto_with_scheme_fallback(page, "https://dealer.example", dealer_domain="dealer.example")
    )

    assert page.calls == ["https://dealer.example", "http://dealer.example"]
    assert final_url == "http://dealer.example"


def test_goto_with_timeout_reuses_partially_loaded_page():
    class FakeLocator:
        async def inner_text(self, timeout: int = 0) -> str:
            return "Dealer homepage"

    class FakePage:
        def __init__(self) -> None:
            self.calls: list[str] = []
            self.url: str | None = "https://www.parkplacelexusgrapevine.com/"

        async def goto(self, url: str, wait_until: str = "domcontentloaded") -> None:
            self.calls.append(url)
            raise RuntimeError(f"Page.goto: Timeout 30000ms exceeded at {url}")

        async def evaluate(self, script: str) -> str:
            return "interactive"

        def locator(self, selector: str) -> FakeLocator:
            assert selector == "body"
            return FakeLocator()

    page = FakePage()
    final_url = asyncio.run(
        discovery_runner._goto_with_scheme_fallback(
            page,
            "https://parkplacelexusgrapevine.com",
            dealer_domain="parkplacelexusgrapevine.com",
        )
    )

    assert page.calls == ["https://parkplacelexusgrapevine.com"]
    assert final_url == "https://www.parkplacelexusgrapevine.com/"


def test_contact_discovery_url_safety_requires_dealer_https_public_host():
    assert (
        discovery_runner.contact_discovery_url_safety_reason(
            "https://citytoyota.com/contact",
            "citytoyota.com",
        )
        is None
    )
    assert (
        discovery_runner.contact_discovery_url_safety_reason(
            "http://citytoyota.com/contact",
            "citytoyota.com",
        )
        == "only HTTPS dealer URLs are allowed"
    )
    assert (
        discovery_runner.contact_discovery_url_safety_reason(
            "https://127.0.0.1:8080/admin",
            "citytoyota.com",
        )
        == "non-standard URL ports are not allowed"
    )
    assert (
        discovery_runner.contact_discovery_url_safety_reason(
            "https://metadata.google.internal/computeMetadata/v1",
            "citytoyota.com",
        )
        == "local or metadata hosts are not allowed"
    )
    assert (
        discovery_runner.contact_discovery_url_safety_reason(
            "https://attacker.example/collect",
            "citytoyota.com",
        )
        == "URL host must match the selected dealer domain"
    )


def test_contact_discovery_policy_blocks_direct_buyer_email_alias():
    decision = asyncio.run(
        policy_service.evaluate_contact_discovery(
            message_body="Hi, I am OTDZEN, an automated purchase assistant authorized by a buyer.",
            dealer_domain="citytoyota.com",
            has_active_buyer_request=True,
            alias_email="buyer@example.com",
            buyer_email="buyer@example.com",
        )
    )
    assert decision.allowed is False
    assert "buyer_direct_email_disallowed" in decision.reasons


def test_contact_discovery_webchat_result_bootstraps_email(monkeypatch):
    async def scenario():
        engine = create_async_engine(
            "sqlite+aiosqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        async def override_db():
            async with session_factory() as session:
                yield session

        async def fake_run_contact_discovery_browser(**kwargs):
            return BrowserDiscoveryResult(
                status="found_email",
                discovery_channel="webchat",
                final_url="https://citytoyota.com/chat",
                chat_widget_origin="https://chat.citytoyota.com/widget",
                contact_email=DiscoveredEmail(
                    value="internet@citytoyota.com",
                    label="internet_sales",
                    confidence=0.94,
                    source_type="chat_response",
                    source_url="https://citytoyota.com/chat",
                ),
                transcript_entries=[
                    TranscriptEntry(role="otdzen", text="Hello from OTDZEN"),
                    TranscriptEntry(
                        role="dealer",
                        text="Please email internet@citytoyota.com for a written quote.",
                        extracted_emails=["internet@citytoyota.com"],
                    ),
                ],
                artifacts=[
                    BrowserArtifact(
                        filename="contact-discovery-final.png",
                        content_type="image/png",
                        blob_bytes=b"png-bytes",
                        evidence_type="contact_discovery_final_screenshot",
                    )
                ],
                metrics_json={"frame_count": 1},
            )

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                await _seed_contact_discovery_request(session)
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setenv("EMAIL_FROM", "quotes@otdzen.com")
            monkeypatch.setattr("services.api.main.run_contact_discovery_browser", fake_run_contact_discovery_browser)
            client = _client()
            response = client.post(
                "/api/contact-discovery/dealers/1/run",
                headers=_buyer_headers(),
                json={"vehicle_request_id": 1, "auto_send_email": False},
            )
            assert response.status_code == 200
            payload = response.json()
            assert payload["attempt"]["status"] == "found_email"
            assert payload["contact_point"]["contact_value"] == "internet@citytoyota.com"
            assert payload["conversation"]["dealer_email"] == "internet@citytoyota.com"
            assert payload["draft_message"]["to_address"] == "internet@citytoyota.com"
            assert payload["auto_sent"] is False

            async with session_factory() as session:
                attempt = (await session.execute(select(ContactDiscoveryAttempt))).scalar_one()
                assert attempt.status == "found_email"
                transcripts = (await session.execute(select(WebchatTranscript).order_by(WebchatTranscript.id.asc()))).scalars().all()
                assert len(transcripts) == 2
                assert transcripts[1].extracted_emails_json == ["internet@citytoyota.com"]

                conversations = (await session.execute(select(Conversation))).scalars().all()
                assert len(conversations) == 1
                messages = (await session.execute(select(Message))).scalars().all()
                assert len(messages) == 1
                evidence = (await session.execute(select(ContactEvidence))).scalars().all()
                assert len(evidence) >= 2
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_contact_discovery_route_rejects_buyer_supplied_cross_domain_entry_url(monkeypatch):
    async def scenario():
        engine = create_async_engine(
            "sqlite+aiosqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        async def override_db():
            async with session_factory() as session:
                yield session

        async def should_not_run_browser(**_kwargs):
            raise AssertionError("Browser runner should not execute for an unsafe entry URL")

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                await _seed_contact_discovery_request(session)
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setattr("services.api.main.run_contact_discovery_browser", should_not_run_browser)
            client = _client()
            response = client.post(
                "/api/contact-discovery/dealers/1/run",
                headers=_buyer_headers(),
                json={
                    "vehicle_request_id": 1,
                    "entry_url": "https://attacker.example/collect",
                    "auto_send_email": False,
                },
            )

            assert response.status_code == 400
            assert response.json()["detail"] == (
                "Contact discovery entry URL is not allowed: URL host must match the selected dealer domain"
            )
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_contact_discovery_queue_iteration_runs_pending_chat_first_candidate(monkeypatch):
    async def scenario():
        engine = create_async_engine(
            "sqlite+aiosqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        async def fake_execute_contact_discovery_run(db, **kwargs):
            dealer = kwargs["dealer"]
            vehicle_request = kwargs["vehicle_request"]
            await db.flush()
            return {
                "attempt": {
                    "status": "chat_engaged",
                    "bootstrap_status": "chat_only",
                },
                "contact_point": None,
                "conversation": None,
                "draft_message": None,
                "auto_sent": False,
                "send_error": None,
                "reused_cooldown": False,
            }

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                await _seed_contact_discovery_request(session, existing_dealer_email="sales@citytoyota.com")
                request = await session.get(VehicleRequest, 1)
                if request is not None:
                    request.status = RequestStatus.SOURCING
                await session.commit()

            monkeypatch.setenv("OTDZEN_CONTACT_DISCOVERY_CHAT_FIRST", "true")
            monkeypatch.setenv("OTDZEN_ENABLE_AI_DEALER_INVENTORY", "false")
            monkeypatch.setattr("services.api.main.execute_contact_discovery_run", fake_execute_contact_discovery_run)

            async with session_factory() as session:
                result = await run_contact_discovery_queue_iteration(session, request=None, max_runs=1)

            assert result["queued_candidates"] == 1
            assert result["runs_started"] == 1
            assert result["failures"] == 0
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_contact_discovery_queue_iteration_counts_failed_attempt_statuses(monkeypatch):
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        async def fake_execute_contact_discovery_run(db, request, buyer, vehicle_request, dealer, run_request):
            return {
                "attempt": {
                    "status": "no_widget",
                    "bootstrap_status": "not_bootstrapped",
                },
                "contact_point": None,
                "conversation": None,
                "draft_message": None,
                "auto_sent": False,
                "send_error": None,
                "reused_cooldown": False,
            }

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                await _seed_contact_discovery_request(session, existing_dealer_email="sales@citytoyota.com")
                request = await session.get(VehicleRequest, 1)
                if request is not None:
                    request.status = RequestStatus.SOURCING
                await session.commit()

            monkeypatch.setenv("OTDZEN_CONTACT_DISCOVERY_CHAT_FIRST", "true")
            monkeypatch.setenv("OTDZEN_ENABLE_AI_DEALER_INVENTORY", "false")
            monkeypatch.setattr("services.api.main.execute_contact_discovery_run", fake_execute_contact_discovery_run)

            async with session_factory() as session:
                result = await run_contact_discovery_queue_iteration(session, request=None, max_runs=1)

            assert result["queued_candidates"] == 1
            assert result["runs_started"] == 1
            assert result["failures"] == 1
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_contact_discovery_low_trust_email_stays_discovered_only(monkeypatch):
    async def scenario():
        engine = create_async_engine(
            "sqlite+aiosqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        async def override_db():
            async with session_factory() as session:
                yield session

        async def fake_run_contact_discovery_browser(**kwargs):
            return BrowserDiscoveryResult(
                status="found_email",
                discovery_channel="webchat",
                final_url="https://citytoyota.com/chat",
                chat_widget_origin="https://chat.citytoyota.com/widget",
                contact_email=DiscoveredEmail(
                    value="citytoyota.sales@gmail.com",
                    label="sales",
                    confidence=0.82,
                    source_type="chat_response",
                    source_url="https://citytoyota.com/chat",
                ),
                transcript_entries=[
                    TranscriptEntry(role="otdzen", text="Hello from OTDZEN"),
                    TranscriptEntry(
                        role="dealer",
                        text="Use citytoyota.sales@gmail.com for questions.",
                        extracted_emails=["citytoyota.sales@gmail.com"],
                    ),
                ],
                artifacts=[
                    BrowserArtifact(
                        filename="contact-discovery-final.png",
                        content_type="image/png",
                        blob_bytes=b"png-bytes",
                        evidence_type="contact_discovery_final_screenshot",
                    )
                ],
                metrics_json={"frame_count": 1},
            )

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                await _seed_contact_discovery_request(session)
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setenv("EMAIL_FROM", "quotes@otdzen.com")
            monkeypatch.setattr("services.api.main.run_contact_discovery_browser", fake_run_contact_discovery_browser)
            client = _client()
            response = client.post(
                "/api/contact-discovery/dealers/1/run",
                headers=_buyer_headers(),
                json={"vehicle_request_id": 1, "auto_send_email": False},
            )
            assert response.status_code == 200
            payload = response.json()
            assert payload["attempt"]["status"] == "found_email"
            assert payload["attempt"]["bootstrap_status"] == "discovered_only"
            assert payload["conversation"] is None
            assert payload["draft_message"] is None

            blocked = client.post(
                f"/api/contact-discovery/{payload['attempt']['id']}/bootstrap-email",
                headers=_buyer_headers(),
            )
            assert blocked.status_code == 409

            async with session_factory() as session:
                attempt = (await session.execute(select(ContactDiscoveryAttempt))).scalar_one()
                assert attempt.bootstrap_status == "discovered_only"
                assert attempt.trust_score is not None
                conversations = (await session.execute(select(Conversation))).scalars().all()
                assert conversations == []
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_contact_discovery_persists_phone_contact_point_without_email(monkeypatch):
    async def scenario():
        engine = create_async_engine(
            "sqlite+aiosqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        async def override_db():
            async with session_factory() as session:
                yield session

        async def fake_run_contact_discovery_browser(**kwargs):
            return BrowserDiscoveryResult(
                status="no_widget",
                discovery_channel="page_scan",
                final_url="https://citytoyota.com/contact",
                failure_reason="Live chat launcher was not available for interaction",
                transcript_entries=[],
                artifacts=[
                    BrowserArtifact(
                        filename="contact-discovery-final.png",
                        content_type="image/png",
                        blob_bytes=b"png-bytes",
                        evidence_type="contact_discovery_final_screenshot",
                    )
                ],
                metrics_json={
                    "page_scan_phones": ["214-555-1212"],
                    "workflow_summary": {
                        "phones": ["214-555-1212"],
                        "handoff_recommended": "sms",
                    },
                },
            )

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                await _seed_contact_discovery_request(session)
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setenv("EMAIL_FROM", "quotes@otdzen.com")
            monkeypatch.setattr("services.api.main.run_contact_discovery_browser", fake_run_contact_discovery_browser)
            client = _client()
            response = client.post(
                "/api/contact-discovery/dealers/1/run",
                headers=_buyer_headers(),
                json={"vehicle_request_id": 1, "auto_send_email": False},
            )
            assert response.status_code == 200
            payload = response.json()
            assert payload["attempt"]["status"] == "no_widget"
            assert payload["attempt"]["bootstrap_status"] == "sms_ready"
            assert payload["contact_point"]["channel"] == "sms"
            assert payload["contact_point"]["contact_value"] == "+12145551212"
            assert payload["conversation"] is None
            assert payload["draft_message"] is None

            async with session_factory() as session:
                points = (
                    await session.execute(
                        select(DealerContactPoint)
                        .where(DealerContactPoint.dealer_id == 1)
                        .order_by(DealerContactPoint.id.asc())
                    )
                ).scalars().all()
                assert any(point.channel == "sms" and point.contact_value == "+12145551212" for point in points)
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_contact_discovery_duplicate_discovery_reuses_existing_conversation(monkeypatch):
    async def scenario():
        engine = create_async_engine(
            "sqlite+aiosqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)
        runner_calls = {"count": 0}

        async def override_db():
            async with session_factory() as session:
                yield session

        async def fake_run_contact_discovery_browser(**kwargs):
            runner_calls["count"] += 1
            return BrowserDiscoveryResult(
                status="found_email",
                discovery_channel="webchat",
                final_url="https://citytoyota.com/chat",
                chat_widget_origin="https://chat.citytoyota.com/widget",
                contact_email=DiscoveredEmail(
                    value="internet@citytoyota.com",
                    label="internet_sales",
                    confidence=0.94,
                    source_type="chat_response",
                    source_url="https://citytoyota.com/chat",
                ),
                transcript_entries=[
                    TranscriptEntry(role="otdzen", text="Hello from OTDZEN"),
                    TranscriptEntry(
                        role="dealer",
                        text="Please email internet@citytoyota.com for a written quote.",
                        extracted_emails=["internet@citytoyota.com"],
                    ),
                ],
                artifacts=[
                    BrowserArtifact(
                        filename="contact-discovery-final.png",
                        content_type="image/png",
                        blob_bytes=b"png-bytes",
                        evidence_type="contact_discovery_final_screenshot",
                    )
                ],
                metrics_json={"frame_count": 1},
            )

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                await _seed_contact_discovery_request(session)
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setenv("EMAIL_FROM", "quotes@otdzen.com")
            monkeypatch.setattr("services.api.main.run_contact_discovery_browser", fake_run_contact_discovery_browser)
            client = _client()

            first = client.post(
                "/api/contact-discovery/dealers/1/run",
                headers=_buyer_headers(),
                json={"vehicle_request_id": 1, "auto_send_email": False},
            )
            second = client.post(
                "/api/contact-discovery/dealers/1/run",
                headers=_buyer_headers(),
                json={"vehicle_request_id": 1, "auto_send_email": False},
            )
            assert first.status_code == 200
            assert second.status_code == 200
            assert runner_calls["count"] == 1

            async with session_factory() as session:
                conversations = (await session.execute(select(Conversation))).scalars().all()
                messages = (await session.execute(select(Message))).scalars().all()
                attempts = (
                    await session.execute(select(ContactDiscoveryAttempt).order_by(ContactDiscoveryAttempt.id.asc()))
                ).scalars().all()
                assert len(conversations) == 1
                assert len(messages) == 1
                assert len(attempts) == 2
                assert attempts[-1].bootstrap_status in {"bootstrapped_existing_contact", "existing_conversation_reused"}
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_contact_discovery_respects_recent_captcha_cooldown(monkeypatch):
    async def scenario():
        engine = create_async_engine(
            "sqlite+aiosqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        async def override_db():
            async with session_factory() as session:
                yield session

        async def should_not_run_browser(**kwargs):
            raise AssertionError("Browser runner should not execute during cooldown reuse")

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                await _seed_contact_discovery_request(session)
                session.add(
                    ContactDiscoveryAttempt(
                        id=1,
                        buyer_id=1,
                        vehicle_request_id=1,
                        dealer_id=1,
                        discovery_channel="webchat",
                        status="captcha_blocked",
                        entry_url="https://citytoyota.com",
                        final_url="https://citytoyota.com/contact",
                        failure_reason="captcha encountered",
                        started_at=utc_now() - timedelta(minutes=10),
                        finished_at=utc_now() - timedelta(minutes=5),
                        metrics_json={"frame_count": 1},
                    )
                )
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setattr("services.api.main.run_contact_discovery_browser", should_not_run_browser)
            client = _client()
            response = client.post(
                "/api/contact-discovery/dealers/1/run",
                headers=_buyer_headers(),
                json={"vehicle_request_id": 1},
            )
            assert response.status_code == 200
            payload = response.json()
            assert payload["attempt"]["id"] == 1
            assert payload["reused_cooldown"] is True
            assert payload["attempt"]["cooldown_until"] is not None
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())
