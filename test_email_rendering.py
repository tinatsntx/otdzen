import asyncio
import json
from pathlib import Path

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from packages.core.enums import ConversationChannel, ConversationState, FinanceMode, MessageDirection, RequestStatus
from packages.db.database import Base
from packages.db.models import Buyer, Conversation, Dealer, InventoryUnit, Message, VehicleRequest
from services.messaging.adapter import ArchiveResult, SendGridProvider, build_outbound_email_message
from services.messaging.email_threading import build_outbound_thread_headers
from services.messaging.models import EmailArchiveConfig, EmailBranding, EmailIdentity
from services.messaging.templates import (
    render_agent_identity_response,
    render_clarification_request,
    render_initial_quote_request,
)
from services.messaging.threading import match_conversation_for_inbound


SNAPSHOT_DIR = Path("tests/fixtures/email_snapshots")


def _configure_email_env(monkeypatch) -> None:
    monkeypatch.setenv("EMAIL_FROM", "quotes@otdzen.com")
    monkeypatch.setenv("EMAIL_FROM_NAME", "OTDZEN Buying Desk")
    monkeypatch.setenv("EMAIL_REPLY_TO", "quotes@otdzen.com")
    monkeypatch.setenv("MAIL_REPLY_TO_NAME", "OTDZEN Buying Desk")
    monkeypatch.setenv("EMAIL_BRAND_PRIMARY_COLOR", "#0F172A")
    monkeypatch.setenv("EMAIL_BRAND_ACCENT_COLOR", "#12B5CB")
    monkeypatch.setenv("EMAIL_TEMPLATE_VERSION", "email-v2-2026-04")


def _sample_request() -> VehicleRequest:
    return VehicleRequest(
        id=7,
        buyer_id=1,
        purchase_state="TX",
        make="Honda",
        model="Accord",
        trim="EX-L Hybrid",
        year_range="2026",
        drivetrain="FWD",
        msrp_cap=41000,
        target_otd=36850,
        finance_mode=FinanceMode.CASH,
        radius_miles=250,
        status=RequestStatus.AWAITING_QUOTES,
    )


def _sample_inventory() -> InventoryUnit:
    return InventoryUnit(
        id=3,
        dealer_id=11,
        year_range="2026",
        make="Honda",
        model="Accord",
        trim="EX-L Hybrid",
        vin="1HGCY2F59TA000111",
        stock_number="A4512",
        advertised_price=36495,
        listing_url="https://dealer.example/accord",
        availability_status="available",
    )


def _snapshot(name: str) -> str:
    return (SNAPSHOT_DIR / name).read_text(encoding="utf-8").replace("\r\n", "\n").strip()


def _normalize(value: str) -> str:
    return value.replace("\r\n", "\n").strip()


def test_render_initial_quote_request_snapshots(monkeypatch):
    _configure_email_env(monkeypatch)
    rendered = render_initial_quote_request(_sample_request(), inventory_unit=_sample_inventory())

    assert rendered.template_name == "dealer_quote_request_initial"
    assert _normalize(rendered.body_text) == _snapshot("initial_quote_request.txt")
    assert _normalize(rendered.body_html or "") == _snapshot("initial_quote_request.html")


def test_render_initial_quote_request_includes_buyer_preferences(monkeypatch):
    _configure_email_env(monkeypatch)
    request = _sample_request()
    request.color_preferences = ["Black", "Palomino"]
    request.option_constraints = ["Luxury trim only", "No dealer add-ons"]
    request.notes = "Need the buyer-facing quote to stay fully itemized."

    rendered = render_initial_quote_request(request, inventory_unit=_sample_inventory())

    assert "Preferred colors: Black, Palomino" in rendered.body_text
    assert "Required details or constraints: Luxury trim only, No dealer add-ons" in rendered.body_text
    assert "Buyer notes: Need the buyer-facing quote to stay fully itemized." in rendered.body_text
    assert "Preferred colors: Black, Palomino" in (rendered.body_html or "")
    assert "No dealer add-ons" in (rendered.body_html or "")


def test_render_clarification_request_snapshots(monkeypatch):
    _configure_email_env(monkeypatch)
    rendered = render_clarification_request(
        _sample_request(),
        missing_items=["doc fee", "mandatory add-ons"],
        thread_subject="OTD request: 2026 Honda Accord VIN 1HGCY2F59TA000111",
    )

    assert rendered.template_name == "dealer_clarification_request"
    assert _normalize(rendered.body_text) == _snapshot("clarification_request.txt")
    assert _normalize(rendered.body_html or "") == _snapshot("clarification_request.html")


def test_render_agent_identity_response_contains_real_buyer_confirmation(monkeypatch):
    _configure_email_env(monkeypatch)
    rendered = render_agent_identity_response(
        _sample_request(),
        thread_subject="OTD request: 2026 Honda Accord VIN 1HGCY2F59TA000111",
    )

    assert rendered.template_name == "dealer_identity_disclosure_reply"
    assert "Yes, there is a real buyer behind this request" in rendered.body_text
    assert "authorized AI-assisted purchase agent" in rendered.body_text
    assert "written itemized out-the-door quote" in rendered.body_text
    assert "real buyer behind this request" in (rendered.body_html or "")


def test_build_outbound_email_message_mime_snapshots(monkeypatch):
    _configure_email_env(monkeypatch)
    identity = EmailIdentity.from_env()
    request = _sample_request()
    initial = render_initial_quote_request(request, inventory_unit=_sample_inventory())
    reply = render_clarification_request(
        request,
        missing_items=["doc fee", "mandatory add-ons"],
        thread_subject=initial.subject,
    )

    initial_message = build_outbound_email_message(
        provider="sendgrid",
        from_email=identity.from_email,
        from_name=identity.from_name,
        to_address="sales@dealer.example",
        subject=initial.subject,
        body_text=initial.body_text,
        body_html=initial.body_html,
        reply_to_email=identity.reply_to_email,
        reply_to_name=identity.reply_to_name,
        in_reply_to=None,
        references=None,
        trace_headers={"X-OTDZEN-Conversation-ID": "7", "X-OTDZEN-Message-ID": "10", "X-OTDZEN-Comms-Provider": "sendgrid"},
        message_id_domain="reply.otdzen.com",
        message_id_header="<initial-snapshot@reply.otdzen.com>",
        deterministic_boundaries=True,
    )
    reply_message = build_outbound_email_message(
        provider="sendgrid",
        from_email=identity.from_email,
        from_name=identity.from_name,
        to_address="sales@dealer.example",
        subject=reply.subject,
        body_text=reply.body_text,
        body_html=reply.body_html,
        reply_to_email=identity.reply_to_email,
        reply_to_name=identity.reply_to_name,
        in_reply_to="<dealer-41@reply.otdzen.com>",
        references="<seed-1@reply.otdzen.com> <dealer-41@reply.otdzen.com>",
        trace_headers={"X-OTDZEN-Conversation-ID": "7", "X-OTDZEN-Message-ID": "11", "X-OTDZEN-Comms-Provider": "sendgrid"},
        message_id_domain="reply.otdzen.com",
        message_id_header="<reply-snapshot@reply.otdzen.com>",
        deterministic_boundaries=True,
    )

    assert _normalize(initial_message.message.as_string()) == _snapshot("initial_quote_request.eml")
    assert _normalize(reply_message.message.as_string()) == _snapshot("clarification_request.eml")


def test_thread_headers_prefer_existing_subject_and_canonicalize_references():
    headers = build_outbound_thread_headers(
        subject="Clarification requested: 2026 Honda Accord",
        parent_subject="OTD request: 2026 Honda Accord",
        parent_message_id="dealer-42@reply.otdzen.com",
        previous_references="<seed-1@reply.otdzen.com>",
    )

    assert headers.subject == "OTD request: 2026 Honda Accord"
    assert headers.in_reply_to == "<dealer-42@reply.otdzen.com>"
    assert headers.references == "<seed-1@reply.otdzen.com> <dealer-42@reply.otdzen.com>"


def test_thread_headers_do_not_inject_re_prefix_for_same_subject_thread():
    headers = build_outbound_thread_headers(
        subject="OTD request: 2026 Honda Accord",
        parent_subject="OTD request: 2026 Honda Accord",
        parent_message_id="dealer-42@reply.otdzen.com",
        previous_references="<seed-1@reply.otdzen.com>",
    )

    assert headers.subject == "OTD request: 2026 Honda Accord"
    assert headers.in_reply_to == "<dealer-42@reply.otdzen.com>"
    assert headers.references == "<seed-1@reply.otdzen.com> <dealer-42@reply.otdzen.com>"


def test_match_conversation_for_inbound_accepts_bracket_variants():
    async def scenario():
        engine = create_async_engine(
            "sqlite+aiosqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                session.add(
                    Buyer(id=1, email="buyer@example.com", legal_name="Buyer", home_state="TX", active=True)
                )
                session.add(
                    Dealer(
                        id=1,
                        rooftop_name="City Honda",
                        group_name="City Auto",
                        state="TX",
                        city="Austin",
                        franchise_brand="Honda",
                        primary_domain="cityhonda.com",
                        contact_email="sales@cityhonda.com",
                        response_score=0.9,
                        active=True,
                    )
                )
                session.add(
                    VehicleRequest(
                        id=1,
                        buyer_id=1,
                        purchase_state="TX",
                        make="Honda",
                        model="Accord",
                        trim="EX-L Hybrid",
                        year_range="2026",
                        drivetrain="FWD",
                        msrp_cap=41000,
                        target_otd=36850,
                        finance_mode=FinanceMode.CASH,
                        radius_miles=250,
                        status=RequestStatus.AWAITING_QUOTES,
                    )
                )
                session.add(
                    Conversation(
                        id=1,
                        buyer_id=1,
                        dealer_id=1,
                        vehicle_request_id=1,
                        channel=ConversationChannel.EMAIL,
                        state=ConversationState.AWAITING_DEALER,
                        subject_line="OTD request: 2026 Honda Accord",
                        dealer_email="sales@cityhonda.com",
                        disclosure_version="email-v2-2026-04",
                    )
                )
                session.add(
                    Message(
                        id=1,
                        conversation_id=1,
                        direction=MessageDirection.OUTBOUND,
                        channel=ConversationChannel.EMAIL,
                        subject="OTD request: 2026 Honda Accord",
                        body_text="Please send your itemized OTD quote.",
                        internet_message_id="<otdzen-1@reply.otdzen.com>",
                        external_message_id="<otdzen-1@reply.otdzen.com>",
                    )
                )
                await session.commit()

            async with session_factory() as session:
                conversation = await match_conversation_for_inbound(
                    session,
                    {
                        "from": "City Honda <sales@cityhonda.com>",
                        "to": "quotes@otdzen.com",
                        "subject": "Re: OTD request: 2026 Honda Accord",
                        "in_reply_to": "otdzen-1@reply.otdzen.com",
                    },
                )
                assert conversation is not None
                assert conversation.id == 1
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_sendgrid_archive_mode_bcc(monkeypatch):
    _configure_email_env(monkeypatch)
    monkeypatch.setenv("SENDGRID_API_KEY", "sg-test")
    monkeypatch.setenv("MAIL_ARCHIVE_MODE", "bcc")
    monkeypatch.setenv("MAIL_ARCHIVE_BCC_EMAIL", "archive@otdzen.com")

    captured: dict[str, object] = {}

    class FakeResponse:
        def __init__(self) -> None:
            self.headers = {"X-Message-Id": "provider-1"}

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def getcode(self):
            return 202

        def read(self):
            return b""

    def fake_urlopen(request, timeout=30):
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        return FakeResponse()

    monkeypatch.setattr("services.messaging.adapter.urllib.request.urlopen", fake_urlopen)

    provider = SendGridProvider()
    result = asyncio.run(
        provider.send_outbound(
            to_address="sales@dealer.example",
            subject="OTD request: 2026 Honda Accord",
            body_text="Please send your itemized quote.",
            conversation_id=7,
            message_id=11,
            dealer_id=3,
            vehicle_request_id=19,
        )
    )

    payload = captured["payload"]
    assert payload["personalizations"][0]["bcc"][0]["email"] == "archive@otdzen.com"
    assert any(item["type"] == "text/html" for item in payload["content"])
    assert result.archive_mode == "bcc"
    assert result.archive_success is True


def test_sendgrid_archive_mode_imap_append(monkeypatch):
    _configure_email_env(monkeypatch)
    monkeypatch.setenv("SENDGRID_API_KEY", "sg-test")
    monkeypatch.setenv("MAIL_ARCHIVE_MODE", "imap_append")

    class FakeResponse:
        def __init__(self) -> None:
            self.headers = {"X-Message-Id": "provider-2"}

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def getcode(self):
            return 202

        def read(self):
            return b""

    monkeypatch.setattr("services.messaging.adapter.urllib.request.urlopen", lambda request, timeout=30: FakeResponse())
    monkeypatch.setattr(
        "services.messaging.adapter.append_to_imap_mailbox",
        lambda **kwargs: ArchiveResult(mode="imap_append", attempted=True, success=True, detail="Sent"),
    )

    provider = SendGridProvider()
    result = asyncio.run(
        provider.send_outbound(
            to_address="sales@dealer.example",
            subject="OTD request: 2026 Honda Accord",
            body_text="Please send your itemized quote.",
            conversation_id=7,
            message_id=11,
            dealer_id=3,
            vehicle_request_id=19,
        )
    )

    assert result.archive_mode == "imap_append"
    assert result.archive_success is True
    assert result.archive_details == "Sent"
    assert result.internet_message_id.startswith("<")


def test_email_config_validation(monkeypatch):
    _configure_email_env(monkeypatch)
    monkeypatch.setenv("EMAIL_BASE_URL", "https://otdzen.com")
    monkeypatch.setenv("MAIL_ARCHIVE_MODE", "bcc")
    monkeypatch.setenv("MAIL_ARCHIVE_BCC_EMAIL", "archive@otdzen.com")

    identity = EmailIdentity.from_env()
    branding = EmailBranding.from_env()
    archive = EmailArchiveConfig.from_env()

    assert identity.from_email == "quotes@otdzen.com"
    assert branding.template_version == "email-v2-2026-04"
    assert archive.mode == "bcc"
    assert archive.bcc_email == "archive@otdzen.com"
