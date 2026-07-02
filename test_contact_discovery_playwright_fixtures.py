import asyncio
import os
import threading
from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from packages.core.enums import FinanceMode, RequestStatus
from packages.db.database import Base, get_db
from packages.db.models import Buyer, ContactDiscoveryAttempt, ContactEvidence, Dealer, Message, VehicleRequest, WebchatTranscript
from services.api.main import app
from services.messaging.webchat_discovery.runner import run_contact_discovery_browser


FIXTURE_ROOT = Path(__file__).resolve().parent / "tests" / "fixtures" / "contact_discovery"


def _client() -> TestClient:
    return TestClient(app, base_url="https://api.otdzen.app")


def _buyer_headers() -> dict[str, str]:
    return {
        "x-otdzen-internal-key": "topsecret",
        "x-otdzen-buyer-id": "1",
        "x-otdzen-buyer-email": "buyer@example.com",
        "x-otdzen-buyer-name": "Buyer Example",
    }


async def _seed_contact_discovery_request(session) -> None:
    session.add(
        Buyer(
            id=1,
            email="buyer@example.com",
            legal_name="Buyer Example",
            home_state="TX",
            active=True,
        )
    )
    session.add(
        Dealer(
            id=1,
            rooftop_name="City Toyota",
            group_name="City Auto",
            state="TX",
            city="Austin",
            franchise_brand="Toyota",
            primary_domain="citytoyota.com",
            response_score=0.9,
            active=True,
        )
    )
    session.add(
        VehicleRequest(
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
    )
    await session.flush()


@contextmanager
def fixture_server():
    handler = partial(SimpleHTTPRequestHandler, directory=str(FIXTURE_ROOT))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    previous_local_fixture_setting = os.environ.get("OTDZEN_CONTACT_DISCOVERY_ALLOW_LOCAL_FIXTURES")
    os.environ["OTDZEN_CONTACT_DISCOVERY_ALLOW_LOCAL_FIXTURES"] = "true"
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        if previous_local_fixture_setting is None:
            os.environ.pop("OTDZEN_CONTACT_DISCOVERY_ALLOW_LOCAL_FIXTURES", None)
        else:
            os.environ["OTDZEN_CONTACT_DISCOVERY_ALLOW_LOCAL_FIXTURES"] = previous_local_fixture_setting
        server.shutdown()
        thread.join()
        server.server_close()


def _run_browser(
    base_url: str,
    fixture_path: str,
    *,
    widget_wait_seconds: float = 1.2,
    enable_rep_chat: bool = False,
    max_chat_turns: int | None = None,
):
    return asyncio.run(
        run_contact_discovery_browser(
            entry_url=f"{base_url}/{fixture_path}",
            dealer_domain="citytoyota.com",
            prompt_text="Please share the best direct sales or internet department email.",
            alias_name="OTDZEN Buyer Desk",
            alias_email="quotes@otdzen.com",
            alias_phone=None,
            timeout_seconds=1.5,
            widget_wait_seconds=widget_wait_seconds,
            enable_chat_fallback=True,
            enable_rep_chat=enable_rep_chat,
            max_chat_turns=max_chat_turns,
        )
    )


def test_page_scan_returns_without_opening_chat_when_visible_email_exists():
    with fixture_server() as base_url:
        result = _run_browser(base_url, "visible-email/index.html", widget_wait_seconds=0.8)
    assert result.status == "found_email"
    assert result.discovery_channel == "page_scan"
    assert result.contact_email is not None
    assert result.contact_email.value == "sales@citytoyota.com"
    assert result.metrics_json["chat_opened"] is False
    assert result.metrics_json["outbound_message_count"] == 0
    assert len(result.artifacts) >= 2


def test_page_scan_collects_phone_when_no_widget_is_available():
    with fixture_server() as base_url:
        result = _run_browser(base_url, "page-phone-no-widget/index.html", widget_wait_seconds=0.8)
    assert result.status == "no_widget"
    summary = result.metrics_json["workflow_summary"]
    assert summary["handoff_recommended"] == "sms"
    assert "+12145551212" in summary["phones"]
    assert result.metrics_json["page_scan_phone_count"] == 1


@pytest.mark.parametrize(
    ("fixture_path", "widget_wait_seconds", "expected_outbound", "expected_follow_up"),
    [
        ("iframe-chat/index.html", 1.2, 1, 0),
        ("delayed-widget/index.html", 3.6, 1, 0),
        ("embedded-chat/index.html", 1.2, 2, 1),
        ("gubagoo-chat/index.html", 1.2, 1, 0),
        ("shadow-launcher/index.html", 1.2, 1, 0),
    ],
)
def test_runner_finds_email_across_supported_widget_patterns(
    fixture_path: str,
    widget_wait_seconds: float,
    expected_outbound: int,
    expected_follow_up: int,
):
    with fixture_server() as base_url:
        result = _run_browser(base_url, fixture_path, widget_wait_seconds=widget_wait_seconds)
    assert result.status == "found_email"
    assert result.discovery_channel == "webchat"
    assert result.contact_email is not None
    assert result.contact_email.value.endswith("@citytoyota.com")
    assert result.metrics_json["outbound_message_count"] == expected_outbound
    assert result.metrics_json["follow_up_count"] == expected_follow_up
    assert result.metrics_json["outbound_message_count"] <= 2
    assert result.metrics_json["follow_up_count"] <= 1
    assert len(result.transcript_entries) >= 2
    assert len(result.artifacts) >= 4


@pytest.mark.parametrize(
    ("fixture_path", "widget_wait_seconds", "expected_status", "expected_outbound"),
    [
        ("deadends/captcha/index.html", 0.8, "captcha_blocked", 0),
        ("deadends/login/index.html", 0.8, "requires_login", 0),
        ("deadends/no-agent/index.html", 1.2, "no_agent_available", 0),
        ("deadends/form/index.html", 1.2, "redirected_to_form", 0),
        ("deadends/no-widget/index.html", 0.8, "no_widget", 0),
        ("deadends/load-timeout/index.html", 1.2, "widget_load_timeout", 0),
        ("deadends/anti-bot/index.html", 0.8, "anti_bot_suspected", 0),
        ("deadends/no-email/index.html", 1.2, "email_not_provided", 2),
    ],
)
def test_runner_sets_canonical_failure_codes_for_dead_end_fixtures(
    fixture_path: str,
    widget_wait_seconds: float,
    expected_status: str,
    expected_outbound: int,
):
    with fixture_server() as base_url:
        result = _run_browser(base_url, fixture_path, widget_wait_seconds=widget_wait_seconds)
    assert result.status == expected_status
    assert result.metrics_json["outbound_message_count"] == expected_outbound
    if expected_status in {"captcha_blocked", "requires_login"}:
        assert result.metrics_json["outbound_message_count"] == 0


def test_runner_rep_chat_workflow_captures_structured_quote_signals_without_email():
    with fixture_server() as base_url:
        result = _run_browser(
            base_url,
            "quote-details-no-email/index.html",
            widget_wait_seconds=1.2,
            enable_rep_chat=True,
            max_chat_turns=3,
        )
    assert result.status == "chat_engaged"
    assert result.discovery_channel == "webchat"
    assert result.contact_email is None
    assert result.metrics_json["outbound_message_count"] == 3
    assert result.metrics_json["dealer_reply_count"] == 3
    summary = result.metrics_json["workflow_summary"]
    assert summary["handoff_recommended"] == "manual_chat_review"
    assert summary["stock_numbers"] == ["4412"]
    assert "214-555-1212" in summary["phones"]
    assert summary["quote_signals_present"] is True
    assert len(result.transcript_entries) == 6
    assert any(artifact.evidence_type == "contact_discovery_workflow_json" for artifact in result.artifacts)


def test_real_runner_persists_artifacts_and_transcripts_for_embedded_fixture(monkeypatch):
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

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                await _seed_contact_discovery_request(session)
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setenv("EMAIL_FROM", "quotes@otdzen.com")
            monkeypatch.setenv("OTDZEN_ENABLE_WEBCHAT_DISCOVERY_FALLBACK", "true")
            with fixture_server() as base_url:
                client = _client()
                response = client.post(
                    "/api/contact-discovery/dealers/1/run",
                    headers=_buyer_headers(),
                    json={
                        "vehicle_request_id": 1,
                        "entry_url": f"{base_url}/embedded-chat/index.html",
                        "auto_send_email": False,
                    },
                )
            assert response.status_code == 200
            payload = response.json()
            assert payload["attempt"]["status"] == "found_email"
            assert payload["attempt"]["bootstrap_status"] == "bootstrapped"
            assert payload["contact_point"]["contact_value"] == "internet@citytoyota.com"

            async with session_factory() as session:
                attempt = (await session.execute(select(ContactDiscoveryAttempt))).scalar_one()
                transcripts = (
                    await session.execute(
                        select(WebchatTranscript).order_by(WebchatTranscript.sequence_no.asc(), WebchatTranscript.id.asc())
                    )
                ).scalars().all()
                evidence = (await session.execute(select(ContactEvidence))).scalars().all()
                messages = (await session.execute(select(Message))).scalars().all()
                assert attempt.status == "found_email"
                assert len(transcripts) == 4
                assert len(evidence) >= 4
                assert len(messages) == 1
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())


def test_api_persists_chat_only_rep_chat_attempt(monkeypatch):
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

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                await _seed_contact_discovery_request(session)
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            monkeypatch.setenv("EMAIL_FROM", "quotes@otdzen.com")
            monkeypatch.setenv("OTDZEN_ENABLE_WEBCHAT_DISCOVERY_FALLBACK", "true")
            monkeypatch.setenv("OTDZEN_ENABLE_WEBCHAT_REP_CHAT", "true")
            monkeypatch.setenv("OTDZEN_CONTACT_DISCOVERY_MAX_CHAT_TURNS", "3")
            with fixture_server() as base_url:
                client = _client()
                response = client.post(
                    "/api/contact-discovery/dealers/1/run",
                    headers=_buyer_headers(),
                    json={
                        "vehicle_request_id": 1,
                        "entry_url": f"{base_url}/quote-details-no-email/index.html",
                        "auto_send_email": False,
                    },
                )
            assert response.status_code == 200
            payload = response.json()
            assert payload["attempt"]["status"] == "chat_engaged"
            assert payload["attempt"]["bootstrap_status"] == "chat_only"
            assert payload["contact_point"] is None
            assert payload["conversation"] is None
            assert payload["draft_message"] is None

            async with session_factory() as session:
                attempt = (await session.execute(select(ContactDiscoveryAttempt))).scalar_one()
                transcripts = (
                    await session.execute(
                        select(WebchatTranscript).order_by(WebchatTranscript.sequence_no.asc(), WebchatTranscript.id.asc())
                    )
                ).scalars().all()
                evidence = (await session.execute(select(ContactEvidence))).scalars().all()
                messages = (await session.execute(select(Message))).scalars().all()
                assert attempt.status == "chat_engaged"
                assert attempt.bootstrap_status == "chat_only"
                assert len(transcripts) == 6
                assert len(messages) == 0
                assert any(item.evidence_type == "contact_discovery_workflow_json" for item in evidence)
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())
