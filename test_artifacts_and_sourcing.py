import asyncio
from datetime import timedelta
from types import SimpleNamespace

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from packages.core.enums import (
    ConversationChannel,
    ConversationState,
    MessageDirection,
    FeeLineType,
    FinanceMode,
    QuoteStatus,
    RequestStatus,
)
from packages.core.time import utc_now
from packages.db.database import Base
from packages.db.models import (
    AuditEvent,
    Buyer,
    ContactDiscoveryAttempt,
    Conversation,
    Dealer,
    DealerContactPoint,
    FeeLine,
    InventoryUnit,
    MaskedNumberBinding,
    Message,
    Quote,
    SmsBridgeState,
    VehicleRequest,
    VoiceCallAttempt,
)
from packages.schemas.core import FeeLineOut, QuoteParseResult
from services.ingest.artifacts import prepare_artifact
from services.ingest.persistence import persist_quote_parse
from services.orchestrator.dealer_discovery import DiscoveredDealerCandidate, SearchResult, dealer_discovery_service
from services.orchestrator.inventory import dealer_inventory_research_service
from services.orchestrator.sourcing import (
    bootstrap_sms_conversation_for_request_dealer,
    load_pending_contact_discovery_candidates,
    source_dealers_for_request,
)
from services.orchestrator.voice_escalation import run_voice_contact_escalation_iteration


def test_prepare_artifact_extracts_html_text():
    prepared = prepare_artifact(
        filename="dealer-quote.html",
        content_type="text/html",
        blob_bytes=(
            b"<html><body><h1>Dealer Quote</h1><p>Vehicle Price: $42,000</p>"
            b"<p>OTD is $45,500</p></body></html>"
        ),
    )

    assert prepared.artifact_id.startswith("artifact_")
    assert prepared.filename == "dealer-quote.html"
    assert prepared.size_bytes > 0
    assert prepared.extracted_text is not None
    assert "Vehicle Price: $42,000" in prepared.extracted_text
    assert "OTD is $45,500" in prepared.extracted_text


def test_persist_quote_parse_supersedes_existing_quote_and_updates_request():
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                buyer = Buyer(id=1, email="buyer@example.com", legal_name="Buyer")
                dealer = Dealer(
                    rooftop_name="Austin Honda",
                    group_name="Austin Auto Group",
                    state="TX",
                    city="Austin",
                    franchise_brand="Honda",
                    primary_domain="austinhonda.com",
                    contact_email="internet.sales@austinhonda.com",
                    response_score=0.8,
                    active=True,
                )
                request = VehicleRequest(
                    buyer_id=1,
                    purchase_state="TX",
                    make="Honda",
                    model="CR-V",
                    trim="Sport Touring",
                    year_range="2025",
                    drivetrain="AWD",
                    msrp_cap=42000,
                    target_otd=41000,
                    finance_mode=FinanceMode.CASH,
                    radius_miles=50,
                    status=RequestStatus.AWAITING_QUOTES,
                )
                session.add_all([buyer, dealer, request])
                await session.flush()

                conversation = Conversation(
                    buyer_id=buyer.id,
                    dealer_id=dealer.id,
                    vehicle_request_id=request.id,
                    channel=ConversationChannel.EMAIL,
                    state=ConversationState.AWAITING_DEALER,
                )
                session.add(conversation)
                await session.flush()

                old_quote = Quote(
                    conversation_id=conversation.id,
                    dealer_id=dealer.id,
                    source_message_id=None,
                    vehicle_price=43000,
                    dealer_discount=0,
                    manufacturer_incentives=0,
                    dealer_addons_total=999,
                    doc_fee=150,
                    tax=2000,
                    registration=85,
                    other_fees_total=0,
                    out_the_door_total=46234,
                    comparable_score=0.5,
                    parse_confidence=0.4,
                    status=QuoteStatus.DRAFT,
                )
                session.add(old_quote)
                await session.flush()

                parsed = QuoteParseResult(
                    comparable_score=0.92,
                    parse_confidence=0.88,
                    out_the_door_total=40435,
                    vehicle_price=38400,
                    dealer_discount=500,
                    manufacturer_incentives=0,
                    fees=[
                        FeeLineOut(
                            type=FeeLineType.DOC,
                            label="Doc fee",
                            amount=150,
                            is_mandatory=True,
                            is_suspicious=False,
                        ),
                        FeeLineOut(
                            type=FeeLineType.TAX,
                            label="Sales tax",
                            amount=2385,
                            is_mandatory=True,
                            is_suspicious=False,
                        ),
                    ],
                    is_ambiguous=False,
                )

                created = await persist_quote_parse(
                    session,
                    conversation=conversation,
                    parsed=parsed,
                    source_artifact_id="artifact_123",
                )
                await session.commit()

                refreshed_old_quote = await session.get(Quote, old_quote.id)
                refreshed_request = await session.get(VehicleRequest, request.id)
                fee_result = await session.execute(select(FeeLine).where(FeeLine.quote_id == created.id))

                assert refreshed_old_quote is not None
                assert refreshed_old_quote.status == QuoteStatus.SUPERSEDED
                assert created.status == QuoteStatus.VERIFIED
                assert refreshed_request is not None
                assert refreshed_request.status == RequestStatus.QUOTE_VERIFIED
                assert len(fee_result.scalars().all()) == 2
        finally:
            await engine.dispose()

    asyncio.run(scenario())


def test_source_dealers_uses_existing_registry_contacts(monkeypatch):
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                buyer = Buyer(id=1, email="buyer@example.com", legal_name="Buyer")
                request = VehicleRequest(
                    buyer_id=1,
                    purchase_state="TX",
                    make="Honda",
                    model="CR-V",
                    trim="Sport Touring",
                    year_range="2025",
                    drivetrain="AWD",
                    msrp_cap=42000,
                    target_otd=41000,
                    finance_mode=FinanceMode.CASH,
                    radius_miles=50,
                    status=RequestStatus.SOURCING,
                )
                session.add_all(
                    [
                        buyer,
                        request,
                        Dealer(
                            rooftop_name="Austin Honda",
                            group_name="Austin Auto Group",
                            state="TX",
                            city="Austin",
                            franchise_brand="Honda of Austin",
                            primary_domain="austinhonda.com",
                            contact_email="internet.sales@austinhonda.com",
                            response_score=0.9,
                            active=True,
                        ),
                        Dealer(
                            rooftop_name="Round Rock Honda",
                            group_name="Round Rock Auto",
                            state="TX",
                            city="Round Rock",
                            franchise_brand="Honda",
                            primary_domain="roundrockhonda.com",
                            contact_email=None,
                            response_score=0.95,
                            active=True,
                        ),
                        Dealer(
                            rooftop_name="Austin Toyota",
                            group_name="Austin Auto Group",
                            state="TX",
                            city="Austin",
                            franchise_brand="Toyota",
                            primary_domain="austintoyota.com",
                            contact_email="internet.sales@austintoyota.com",
                            response_score=0.99,
                            active=True,
                        ),
                        Dealer(
                            rooftop_name="Los Angeles Honda",
                            group_name="West Coast Auto",
                            state="CA",
                            city="Los Angeles",
                            franchise_brand="Honda",
                            primary_domain="lahonda.com",
                            contact_email="internet.sales@lahonda.com",
                            response_score=0.99,
                            active=True,
                        ),
                        Dealer(
                            rooftop_name="Closed Honda",
                            group_name="Closed Group",
                            state="TX",
                            city="Austin",
                            franchise_brand="Honda",
                            primary_domain="closedhonda.com",
                            contact_email="internet.sales@closedhonda.com",
                            response_score=0.7,
                            active=False,
                        ),
                    ]
                )
                await session.commit()

                bootstrapped_count = await source_dealers_for_request(request, session)

                dealer_result = await session.execute(select(Dealer))
                conversation_result = await session.execute(select(Conversation))
                message_result = await session.execute(select(Message))
                refreshed_request = await session.get(VehicleRequest, request.id)
                conversations = conversation_result.scalars().all()
                first_conversation = conversations[0]
                dealer = await session.get(Dealer, first_conversation.dealer_id)

                assert len(dealer_result.scalars().all()) == 5
                assert first_conversation is not None
                assert len(conversations) == 1
                assert len(message_result.scalars().all()) == 1
                assert bootstrapped_count == 1
                assert refreshed_request is not None
                assert refreshed_request.status == RequestStatus.AWAITING_QUOTES
                assert dealer is not None
                assert dealer.state == "TX"
        finally:
            await engine.dispose()

    monkeypatch.setenv("OTDZEN_ENABLE_AI_DEALER_INVENTORY", "false")
    monkeypatch.setenv("OTDZEN_DISABLE_DEALER_DISCOVERY", "true")
    asyncio.run(scenario())


def test_source_dealers_prefers_local_market_before_statewide(monkeypatch):
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                buyer = Buyer(id=1, email="buyer@example.com", legal_name="Buyer")
                request = VehicleRequest(
                    buyer_id=1,
                    purchase_state="TX",
                    search_city="Dallas",
                    make="Honda",
                    model="Accord",
                    trim="Hybrid Touring",
                    year_range="2026",
                    drivetrain="FWD",
                    msrp_cap=43000,
                    target_otd=41500,
                    finance_mode=FinanceMode.CASH,
                    radius_miles=100,
                    status=RequestStatus.SOURCING,
                )
                session.add_all(
                    [
                        buyer,
                        request,
                        Dealer(
                            rooftop_name="Austin Honda",
                            group_name="Austin Auto Group",
                            state="TX",
                            city="Austin",
                            franchise_brand="Honda",
                            primary_domain="austinhonda.com",
                            contact_email="internet.sales@austinhonda.com",
                            response_score=0.95,
                            active=True,
                        ),
                        Dealer(
                            rooftop_name="Plano Honda",
                            group_name="North Texas Auto",
                            state="TX",
                            city="Plano",
                            franchise_brand="Honda of Plano",
                            primary_domain="planohonda.com",
                            contact_email="internet.sales@planohonda.com",
                            response_score=0.7,
                            active=True,
                        ),
                    ]
                )
                await session.commit()

                bootstrapped_count = await source_dealers_for_request(request, session)

                conversation_result = await session.execute(select(Conversation).order_by(Conversation.id.asc()))
                conversations = conversation_result.scalars().all()
                assert bootstrapped_count == 1
                assert len(conversations) == 1

                dealer = await session.get(Dealer, conversations[0].dealer_id)
                assert dealer is not None
                assert dealer.city == "Plano"
        finally:
            await engine.dispose()

    monkeypatch.setenv("OTDZEN_ENABLE_AI_DEALER_INVENTORY", "false")
    monkeypatch.setenv("OTDZEN_DISABLE_DEALER_DISCOVERY", "true")
    asyncio.run(scenario())


def test_source_dealers_supplements_local_market_roster_when_gap_exists(monkeypatch):
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        async def fake_discover_for_request(request_arg, db, *, max_dealers):
            dealer = Dealer(
                rooftop_name="Plano Honda",
                group_name="North Texas Auto",
                state="TX",
                city="Plano",
                franchise_brand="Honda of Plano",
                primary_domain="planohonda.com",
                contact_email="internet.sales@planohonda.com",
                response_score=0.82,
                active=True,
            )
            db.add(dealer)
            await db.flush()
            return [dealer]

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                buyer = Buyer(id=1, email="buyer@example.com", legal_name="Buyer")
                request = VehicleRequest(
                    buyer_id=1,
                    purchase_state="TX",
                    search_city="Dallas",
                    make="Honda",
                    model="Accord",
                    trim="Hybrid Touring",
                    year_range="2026",
                    drivetrain="FWD",
                    msrp_cap=43000,
                    target_otd=41500,
                    finance_mode=FinanceMode.CASH,
                    radius_miles=100,
                    status=RequestStatus.SOURCING,
                )
                session.add_all(
                    [
                        buyer,
                        request,
                        Dealer(
                            rooftop_name="Dallas Honda",
                            group_name="Dallas Auto Group",
                            state="TX",
                            city="Dallas",
                            franchise_brand="Honda",
                            primary_domain="dallashonda.com",
                            contact_email="internet.sales@dallashonda.com",
                            response_score=0.95,
                            active=True,
                        ),
                        Dealer(
                            rooftop_name="Austin Honda",
                            group_name="Austin Auto Group",
                            state="TX",
                            city="Austin",
                            franchise_brand="Honda",
                            primary_domain="austinhonda.com",
                            contact_email="internet.sales@austinhonda.com",
                            response_score=0.7,
                            active=True,
                        ),
                    ]
                )
                await session.commit()

                monkeypatch.setattr(dealer_discovery_service, "discover_for_request", fake_discover_for_request)
                bootstrapped_count = await source_dealers_for_request(request, session)
                await session.commit()

                conversation_result = await session.execute(
                    select(Conversation).where(Conversation.vehicle_request_id == request.id).order_by(Conversation.id.asc())
                )
                audit_result = await session.execute(
                    select(AuditEvent)
                    .where(
                        AuditEvent.entity_type == "vehicle_request",
                        AuditEvent.entity_id == str(request.id),
                    )
                    .order_by(AuditEvent.id.asc())
                )
                conversations = conversation_result.scalars().all()
                events = audit_result.scalars().all()

                assert bootstrapped_count == 2
                assert len(conversations) == 2
                dealer_cities: set[str] = set()
                for conversation in conversations:
                    dealer = await session.get(Dealer, conversation.dealer_id)
                    if dealer is not None:
                        dealer_cities.add(dealer.city)
                assert dealer_cities == {"Dallas", "Plano"}
                assert any(
                    event.event_type == "dealer_discovery.seeded"
                    and event.payload_json.get("discovery_reason") == "local_coverage_gap"
                    for event in events
                )
        finally:
            await engine.dispose()

    monkeypatch.setenv("OTDZEN_ENABLE_AI_DEALER_INVENTORY", "false")
    monkeypatch.setenv("OTDZEN_DISABLE_DEALER_DISCOVERY", "true")
    asyncio.run(scenario())


def test_source_dealers_chat_first_queues_website_discovery_before_direct_email(monkeypatch):
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                buyer = Buyer(id=1, email="buyer@example.com", legal_name="Buyer")
                request = VehicleRequest(
                    buyer_id=1,
                    purchase_state="TX",
                    search_city="Dallas",
                    make="Honda",
                    model="Accord",
                    trim="Hybrid Touring",
                    year_range="2026",
                    drivetrain="FWD",
                    msrp_cap=43000,
                    target_otd=41500,
                    finance_mode=FinanceMode.CASH,
                    radius_miles=100,
                    status=RequestStatus.SOURCING,
                )
                dealer = Dealer(
                    rooftop_name="Plano Honda",
                    group_name="North Texas Auto",
                    state="TX",
                    city="Plano",
                    franchise_brand="Honda of Plano",
                    primary_domain="planohonda.com",
                    contact_email="internet.sales@planohonda.com",
                    response_score=0.7,
                    active=True,
                )
                session.add_all([buyer, request, dealer])
                await session.commit()

                bootstrapped_count = await source_dealers_for_request(request, session)
                await session.commit()

                conversation_result = await session.execute(select(Conversation))
                audit_result = await session.execute(
                    select(AuditEvent)
                    .where(
                        AuditEvent.entity_type == "vehicle_request",
                        AuditEvent.entity_id == str(request.id),
                    )
                    .order_by(AuditEvent.id.asc())
                )
                refreshed_request = await session.get(VehicleRequest, request.id)

                assert bootstrapped_count == 0
                assert conversation_result.scalars().all() == []
                assert refreshed_request is not None
                assert refreshed_request.status == RequestStatus.SOURCING
                assert any(
                    event.event_type == "dealer_sourcing.contact_discovery_queued"
                    and event.payload_json.get("queued_count") == 1
                    for event in audit_result.scalars().all()
                )
        finally:
            await engine.dispose()

    monkeypatch.setenv("OTDZEN_CONTACT_DISCOVERY_CHAT_FIRST", "true")
    monkeypatch.setenv("OTDZEN_ENABLE_AI_DEALER_INVENTORY", "false")
    monkeypatch.setenv("OTDZEN_DISABLE_DEALER_DISCOVERY", "true")
    asyncio.run(scenario())


def test_source_dealers_chat_first_queues_before_unverified_dealer_record_email(monkeypatch):
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                buyer = Buyer(id=1, email="buyer@example.com", legal_name="Buyer")
                request = VehicleRequest(
                    buyer_id=1,
                    purchase_state="TX",
                    search_city="Dallas",
                    make="Honda",
                    model="Accord",
                    trim="Hybrid Touring",
                    year_range="2026",
                    drivetrain="FWD",
                    msrp_cap=43000,
                    target_otd=41500,
                    finance_mode=FinanceMode.CASH,
                    radius_miles=100,
                    status=RequestStatus.SOURCING,
                )
                dealer = Dealer(
                    rooftop_name="Plano Honda",
                    group_name="North Texas Auto",
                    state="TX",
                    city="Plano",
                    franchise_brand="Honda of Plano",
                    primary_domain="planohonda.com",
                    contact_email="sales@planohonda.com",
                    response_score=0.7,
                    active=True,
                )
                session.add_all([buyer, request, dealer])
                await session.flush()
                session.add(
                    DealerContactPoint(
                        dealer_id=dealer.id,
                        channel="email",
                        label="primary_email",
                        contact_value="sales@planohonda.com",
                        contact_role="internet_sales",
                        route_priority=10,
                        score=0.6,
                        discovery_source="dealer_record",
                        metadata_json={"source_field": "dealers.contact_email"},
                        is_active=True,
                    )
                )
                await session.commit()

                bootstrapped_count = await source_dealers_for_request(request, session)
                await session.commit()

                conversations = (await session.execute(select(Conversation))).scalars().all()
                events = (
                    await session.execute(
                        select(AuditEvent)
                        .where(
                            AuditEvent.entity_type == "vehicle_request",
                            AuditEvent.entity_id == str(request.id),
                        )
                        .order_by(AuditEvent.id.asc())
                    )
                ).scalars().all()

                assert bootstrapped_count == 0
                assert conversations == []
                assert any(
                    event.event_type == "dealer_sourcing.contact_discovery_queued"
                    and event.payload_json.get("queued_count") == 1
                    for event in events
                )
        finally:
            await engine.dispose()

    monkeypatch.setenv("OTDZEN_CONTACT_DISCOVERY_CHAT_FIRST", "true")
    monkeypatch.setenv("OTDZEN_ENABLE_AI_DEALER_INVENTORY", "false")
    monkeypatch.setenv("OTDZEN_DISABLE_DEALER_DISCOVERY", "true")
    asyncio.run(scenario())


def test_source_dealers_includes_website_only_dealers_for_contact_discovery(monkeypatch):
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                buyer = Buyer(id=1, email="buyer@example.com", legal_name="Buyer")
                request = VehicleRequest(
                    buyer_id=1,
                    purchase_state="TX",
                    search_city="Dallas",
                    make="Honda",
                    model="Accord",
                    trim="Hybrid Touring",
                    year_range="2026",
                    drivetrain="FWD",
                    msrp_cap=43000,
                    target_otd=41500,
                    finance_mode=FinanceMode.CASH,
                    radius_miles=100,
                    status=RequestStatus.SOURCING,
                )
                dealer = Dealer(
                    rooftop_name="Plano Honda",
                    group_name="North Texas Auto",
                    state="TX",
                    city="Plano",
                    franchise_brand="Honda of Plano",
                    primary_domain="planohonda.com",
                    contact_email=None,
                    response_score=0.7,
                    active=True,
                )
                session.add_all([buyer, request, dealer])
                await session.commit()

                bootstrapped_count = await source_dealers_for_request(request, session)
                await session.commit()

                conversations = (await session.execute(select(Conversation))).scalars().all()
                events = (
                    await session.execute(
                        select(AuditEvent)
                        .where(
                            AuditEvent.entity_type == "vehicle_request",
                            AuditEvent.entity_id == str(request.id),
                        )
                        .order_by(AuditEvent.id.asc())
                    )
                ).scalars().all()

                assert bootstrapped_count == 0
                assert conversations == []
                assert any(
                    event.event_type == "dealer_sourcing.contact_discovery_queued"
                    and event.payload_json.get("dealers", [{}])[0].get("dealer_name") == "Plano Honda"
                    for event in events
                )
        finally:
            await engine.dispose()

    monkeypatch.setenv("OTDZEN_CONTACT_DISCOVERY_CHAT_FIRST", "true")
    monkeypatch.setenv("OTDZEN_ENABLE_AI_DEALER_INVENTORY", "false")
    monkeypatch.setenv("OTDZEN_DISABLE_DEALER_DISCOVERY", "true")
    asyncio.run(scenario())


def test_source_dealers_chat_first_keeps_queue_after_no_widget(monkeypatch):
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                buyer = Buyer(id=1, email="buyer@example.com", legal_name="Buyer")
                request = VehicleRequest(
                    buyer_id=1,
                    purchase_state="TX",
                    search_city="Dallas",
                    make="Honda",
                    model="Accord",
                    trim="Hybrid Touring",
                    year_range="2026",
                    drivetrain="FWD",
                    msrp_cap=43000,
                    target_otd=41500,
                    finance_mode=FinanceMode.CASH,
                    radius_miles=100,
                    status=RequestStatus.SOURCING,
                )
                dealer = Dealer(
                    rooftop_name="Plano Honda",
                    group_name="North Texas Auto",
                    state="TX",
                    city="Plano",
                    franchise_brand="Honda of Plano",
                    primary_domain="planohonda.com",
                    contact_email="internet.sales@planohonda.com",
                    response_score=0.7,
                    active=True,
                )
                session.add_all([buyer, request, dealer])
                await session.flush()
                session.add(
                    ContactDiscoveryAttempt(
                        buyer_id=buyer.id,
                        vehicle_request_id=request.id,
                        dealer_id=dealer.id,
                        discovery_channel="webchat",
                        status="no_widget",
                        entry_url="https://planohonda.com",
                        final_url="https://planohonda.com",
                        started_at=utc_now(),
                        finished_at=utc_now(),
                        artifact_bundle_id="contact-discovery-test",
                        bootstrap_status="not_bootstrapped",
                    )
                )
                await session.commit()

                bootstrapped_count = await source_dealers_for_request(request, session)
                await session.commit()

                conversation_result = await session.execute(select(Conversation).order_by(Conversation.id.asc()))
                conversations = conversation_result.scalars().all()
                audit_result = await session.execute(
                    select(AuditEvent)
                    .where(
                        AuditEvent.entity_type == "vehicle_request",
                        AuditEvent.entity_id == str(request.id),
                    )
                    .order_by(AuditEvent.id.asc())
                )
                refreshed_request = await session.get(VehicleRequest, request.id)

                assert bootstrapped_count == 0
                assert len(conversations) == 0
                assert refreshed_request is not None
                assert refreshed_request.status == RequestStatus.SOURCING
                assert any(
                    event.event_type == "dealer_sourcing.contact_discovery_queued"
                    and event.payload_json.get("queued_count") == 1
                    for event in audit_result.scalars().all()
                )
        finally:
            await engine.dispose()

    monkeypatch.setenv("OTDZEN_CONTACT_DISCOVERY_CHAT_FIRST", "true")
    monkeypatch.setenv("OTDZEN_CONTACT_DISCOVERY_EMAIL_FALLBACK", "true")
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "AC123")
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "twilio-auth-token")
    monkeypatch.setenv("TWILIO_MESSAGING_SERVICE_SID", "MG123")
    monkeypatch.setenv("TWILIO_MASKED_NUMBER_POOL", "+15551230001")
    monkeypatch.setenv("OTDZEN_ENABLE_AI_DEALER_INVENTORY", "false")
    monkeypatch.setenv("OTDZEN_DISABLE_DEALER_DISCOVERY", "true")
    asyncio.run(scenario())


def test_voice_escalation_calls_quiet_thread_with_captured_phone(monkeypatch):
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)
        created_calls: list[dict[str, object]] = []

        def fake_send_outbound_voice_call(*, to_number: str, attempt_id: int):
            created_calls.append({"to_number": to_number, "attempt_id": attempt_id})
            return SimpleNamespace(
                provider_call_id="CA-VOICE-1",
                request_payload={"to": to_number, "attempt_id": attempt_id},
                response_payload={"sid": "CA-VOICE-1", "status": "queued"},
            )

        monkeypatch.setattr(
            "services.orchestrator.voice_escalation.send_outbound_voice_call",
            fake_send_outbound_voice_call,
        )
        monkeypatch.setattr("services.orchestrator.voice_escalation.voice_business_hours_open", lambda: True)
        monkeypatch.setattr("services.orchestrator.voice_escalation.voice_contact_escalation_provider_approved", lambda: True)

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                buyer = Buyer(id=1, email="buyer@example.com", legal_name="Buyer")
                request = VehicleRequest(
                    id=1,
                    buyer_id=1,
                    purchase_state="TX",
                    search_city="Dallas",
                    make="Honda",
                    model="Accord",
                    trim="Hybrid Touring",
                    year_range="2026",
                    drivetrain="FWD",
                    msrp_cap=43000,
                    target_otd=41500,
                    finance_mode=FinanceMode.CASH,
                    radius_miles=100,
                    status=RequestStatus.AWAITING_QUOTES,
                )
                dealer = Dealer(
                    id=1,
                    rooftop_name="Plano Honda",
                    group_name="North Texas Auto",
                    state="TX",
                    city="Plano",
                    franchise_brand="Honda",
                    primary_domain="planohonda.com",
                    contact_email="sales@planohonda.com",
                    response_score=0.7,
                    active=True,
                )
                conversation = Conversation(
                    id=1,
                    buyer_id=buyer.id,
                    dealer_id=dealer.id,
                    vehicle_request_id=request.id,
                    channel=ConversationChannel.SMS,
                    state=ConversationState.AWAITING_DEALER,
                    subject_line="Existing SMS outreach",
                    dealer_email="sales@planohonda.com",
                    last_message_at=utc_now() - timedelta(minutes=20),
                )
                phone_point = DealerContactPoint(
                    dealer_id=dealer.id,
                    channel="sms",
                    label="website_sales_phone",
                    contact_value="+12145551212",
                    contact_role="sales",
                    route_priority=15,
                    score=0.78,
                    discovery_source="page_scan_phone",
                    metadata_json={"bootstrap_eligible": True},
                    is_active=True,
                )
                session.add_all([buyer, request, dealer, conversation, phone_point])
                await session.commit()

                result = await run_voice_contact_escalation_iteration(session, max_runs=2)
                await session.commit()

                attempts = (await session.execute(select(VoiceCallAttempt))).scalars().all()
                events = (await session.execute(select(AuditEvent))).scalars().all()

                assert result["queued_candidates"] == 1
                assert result["calls_started"] == 1
                assert created_calls == [{"to_number": "+12145551212", "attempt_id": attempts[0].id}]
                assert attempts[0].twilio_call_sid == "CA-VOICE-1"
                assert attempts[0].conversation_id == conversation.id
                assert attempts[0].purpose == "contact_acquisition"
                assert any(event.event_type == "voice_contact_escalation.started" for event in events)
        finally:
            await engine.dispose()

    monkeypatch.setenv("OTDZEN_ENABLE_VOICE_CONTACT_ESCALATION", "true")
    monkeypatch.setenv("OTDZEN_VOICE_ESCALATION_DELAY_SECONDS", "900")
    monkeypatch.setenv("OTDZEN_VOICE_ESCALATION_MAX_ATTEMPTS", "1")
    monkeypatch.setenv("TWILIO_VOICE_ENABLED", "true")
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "AC123")
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "twilio-auth-token")
    monkeypatch.setenv("TWILIO_PHONE_NUMBER", "+14695574929")
    asyncio.run(scenario())


def test_voice_escalation_creates_conversation_for_phone_only_discovery(monkeypatch):
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        def fake_send_outbound_voice_call(*, to_number: str, attempt_id: int):
            return SimpleNamespace(
                provider_call_id="CA-VOICE-2",
                request_payload={"to": to_number, "attempt_id": attempt_id},
                response_payload={"sid": "CA-VOICE-2", "status": "queued"},
            )

        monkeypatch.setattr(
            "services.orchestrator.voice_escalation.send_outbound_voice_call",
            fake_send_outbound_voice_call,
        )
        monkeypatch.setattr("services.orchestrator.voice_escalation.voice_business_hours_open", lambda: True)
        monkeypatch.setattr("services.orchestrator.voice_escalation.voice_contact_escalation_provider_approved", lambda: True)

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                buyer = Buyer(id=1, email="buyer@example.com", legal_name="Buyer")
                request = VehicleRequest(
                    id=1,
                    buyer_id=1,
                    purchase_state="TX",
                    search_city="Dallas",
                    make="Honda",
                    model="Accord",
                    trim="Hybrid Touring",
                    year_range="2026",
                    drivetrain="FWD",
                    msrp_cap=43000,
                    target_otd=41500,
                    finance_mode=FinanceMode.CASH,
                    radius_miles=100,
                    status=RequestStatus.SOURCING,
                )
                dealer = Dealer(
                    id=1,
                    rooftop_name="Plano Honda",
                    group_name="North Texas Auto",
                    state="TX",
                    city="Plano",
                    franchise_brand="Honda",
                    primary_domain="planohonda.com",
                    contact_email=None,
                    response_score=0.7,
                    active=True,
                )
                session.add_all([buyer, request, dealer])
                await session.flush()
                phone_point = DealerContactPoint(
                    dealer_id=dealer.id,
                    channel="sms",
                    label="website_sales_phone",
                    contact_value="+12145551212",
                    contact_role="sales",
                    route_priority=15,
                    score=0.78,
                    discovery_source="page_scan_phone",
                    metadata_json={"bootstrap_eligible": True},
                    is_active=True,
                )
                session.add(phone_point)
                await session.flush()
                session.add(
                    ContactDiscoveryAttempt(
                        buyer_id=buyer.id,
                        vehicle_request_id=request.id,
                        dealer_id=dealer.id,
                        discovery_channel="page_scan",
                        status="no_widget",
                        entry_url="https://planohonda.com",
                        final_url="https://planohonda.com",
                        started_at=utc_now() - timedelta(minutes=25),
                        finished_at=utc_now() - timedelta(minutes=20),
                        bootstrap_status="sms_ready",
                        contact_point_id=phone_point.id,
                    )
                )
                await session.commit()

                result = await run_voice_contact_escalation_iteration(session, max_runs=2)
                await session.commit()

                conversations = (await session.execute(select(Conversation))).scalars().all()
                attempts = (await session.execute(select(VoiceCallAttempt))).scalars().all()

                assert result["calls_started"] == 1
                assert len(conversations) == 1
                assert conversations[0].channel == ConversationChannel.VOICE
                assert conversations[0].channel_strategy == "voice_contact_acquisition"
                assert attempts[0].conversation_id == conversations[0].id
                assert attempts[0].target_phone == "+12145551212"
        finally:
            await engine.dispose()

    monkeypatch.setenv("OTDZEN_ENABLE_VOICE_CONTACT_ESCALATION", "true")
    monkeypatch.setenv("OTDZEN_VOICE_ESCALATION_DELAY_SECONDS", "900")
    monkeypatch.setenv("TWILIO_VOICE_ENABLED", "true")
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "AC123")
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "twilio-auth-token")
    monkeypatch.setenv("TWILIO_PHONE_NUMBER", "+14695574929")
    asyncio.run(scenario())


def test_source_dealers_chat_first_falls_back_to_direct_email_after_captcha_blocked(monkeypatch):
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                buyer = Buyer(id=1, email="buyer@example.com", legal_name="Buyer")
                request = VehicleRequest(
                    buyer_id=1,
                    purchase_state="TX",
                    search_city="Dallas",
                    make="Honda",
                    model="Accord",
                    trim="Hybrid Touring",
                    year_range="2026",
                    drivetrain="FWD",
                    msrp_cap=43000,
                    target_otd=41500,
                    finance_mode=FinanceMode.CASH,
                    radius_miles=100,
                    status=RequestStatus.SOURCING,
                )
                dealer = Dealer(
                    rooftop_name="Plano Honda",
                    group_name="North Texas Auto",
                    state="TX",
                    city="Plano",
                    franchise_brand="Honda of Plano",
                    primary_domain="planohonda.com",
                    contact_email="internet.sales@planohonda.com",
                    response_score=0.7,
                    active=True,
                )
                session.add_all([buyer, request, dealer])
                await session.flush()
                session.add(
                    ContactDiscoveryAttempt(
                        buyer_id=buyer.id,
                        vehicle_request_id=request.id,
                        dealer_id=dealer.id,
                        discovery_channel="webchat",
                        status="captcha_blocked",
                        entry_url="https://planohonda.com",
                        final_url="https://planohonda.com",
                        started_at=utc_now(),
                        finished_at=utc_now(),
                        artifact_bundle_id="contact-discovery-test-1",
                        bootstrap_status="not_bootstrapped",
                    )
                )
                session.add(
                    ContactDiscoveryAttempt(
                        buyer_id=buyer.id,
                        vehicle_request_id=request.id,
                        dealer_id=dealer.id,
                        discovery_channel="webchat",
                        status="captcha_blocked",
                        entry_url="https://planohonda.com",
                        final_url="https://planohonda.com",
                        started_at=utc_now(),
                        finished_at=utc_now(),
                        artifact_bundle_id="contact-discovery-test-2",
                        bootstrap_status="not_bootstrapped",
                    )
                )
                session.add(
                    ContactDiscoveryAttempt(
                        buyer_id=buyer.id,
                        vehicle_request_id=request.id,
                        dealer_id=dealer.id,
                        discovery_channel="webchat",
                        status="captcha_blocked",
                        entry_url="https://planohonda.com",
                        final_url="https://planohonda.com",
                        started_at=utc_now(),
                        finished_at=utc_now(),
                        artifact_bundle_id="contact-discovery-test-3",
                        bootstrap_status="not_bootstrapped",
                    )
                )
                await session.commit()

                bootstrapped_count = await source_dealers_for_request(request, session)
                await session.commit()

                conversation_result = await session.execute(select(Conversation).order_by(Conversation.id.asc()))
                conversations = conversation_result.scalars().all()
                refreshed_request = await session.get(VehicleRequest, request.id)

                assert bootstrapped_count == 1
                assert len(conversations) == 1
                assert conversations[0].dealer_email == "internet.sales@planohonda.com"
                assert refreshed_request is not None
                assert refreshed_request.status == RequestStatus.AWAITING_QUOTES
        finally:
            await engine.dispose()

    monkeypatch.setenv("OTDZEN_CONTACT_DISCOVERY_CHAT_FIRST", "true")
    monkeypatch.setenv("OTDZEN_CONTACT_DISCOVERY_EMAIL_FALLBACK", "true")
    monkeypatch.setenv("OTDZEN_CONTACT_DISCOVERY_MIN_ATTEMPTS_BEFORE_EMAIL_FALLBACK", "3")
    monkeypatch.setenv("OTDZEN_ENABLE_AI_DEALER_INVENTORY", "false")
    monkeypatch.setenv("OTDZEN_DISABLE_DEALER_DISCOVERY", "true")
    asyncio.run(scenario())


def test_source_dealers_chat_first_uses_sms_fallback_before_direct_email(monkeypatch):
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                buyer = Buyer(id=1, email="buyer@example.com", legal_name="Buyer")
                request = VehicleRequest(
                    buyer_id=1,
                    purchase_state="TX",
                    search_city="Dallas",
                    make="Honda",
                    model="Accord",
                    trim="Hybrid Touring",
                    year_range="2026",
                    drivetrain="FWD",
                    msrp_cap=43000,
                    target_otd=41500,
                    finance_mode=FinanceMode.CASH,
                    radius_miles=100,
                    status=RequestStatus.SOURCING,
                )
                dealer = Dealer(
                    rooftop_name="Plano Honda",
                    group_name="North Texas Auto",
                    state="TX",
                    city="Plano",
                    franchise_brand="Honda of Plano",
                    primary_domain="planohonda.com",
                    contact_email="internet.sales@planohonda.com",
                    response_score=0.7,
                    active=True,
                )
                session.add_all([buyer, request, dealer])
                await session.flush()
                session.add(
                    ContactDiscoveryAttempt(
                        buyer_id=buyer.id,
                        vehicle_request_id=request.id,
                        dealer_id=dealer.id,
                        discovery_channel="page_scan",
                        status="no_widget",
                        entry_url="https://planohonda.com",
                        final_url="https://planohonda.com",
                        started_at=utc_now(),
                        finished_at=utc_now(),
                        artifact_bundle_id="contact-discovery-test",
                        bootstrap_status="sms_ready",
                    )
                )
                session.add(
                    DealerContactPoint(
                        dealer_id=dealer.id,
                        channel="sms",
                        label="website_sales_phone",
                        contact_value="+12145551212",
                        contact_role="sales",
                        route_priority=15,
                        score=0.78,
                        discovery_source="page_scan_phone",
                        metadata_json={"bootstrap_eligible": True},
                        is_active=True,
                    )
                )
                await session.commit()

                bootstrapped_count = await source_dealers_for_request(request, session)
                await session.commit()

                conversations = (await session.execute(select(Conversation).order_by(Conversation.id.asc()))).scalars().all()
                messages = (await session.execute(select(Message).order_by(Message.id.asc()))).scalars().all()
                bindings = (await session.execute(select(MaskedNumberBinding).order_by(MaskedNumberBinding.id.asc()))).scalars().all()
                states = (await session.execute(select(SmsBridgeState).order_by(SmsBridgeState.id.asc()))).scalars().all()

                assert bootstrapped_count == 1
                assert len(conversations) == 1
                assert conversations[0].channel == ConversationChannel.SMS
                assert len(messages) == 1
                assert messages[0].channel == ConversationChannel.SMS
                assert messages[0].to_address == "+12145551212"
                assert "direct salesperson or internet-sales email" in (messages[0].body_text or "")
                assert len(bindings) == 1
                assert bindings[0].external_number == "+12145551212"
                assert len(states) == 1
                assert states[0].dealer_phone == "+12145551212"
                assert request.status == RequestStatus.AWAITING_QUOTES
        finally:
            await engine.dispose()

    monkeypatch.setenv("OTDZEN_CONTACT_DISCOVERY_CHAT_FIRST", "true")
    monkeypatch.setenv("OTDZEN_CONTACT_DISCOVERY_EMAIL_FALLBACK", "true")
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "AC123")
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "twilio-auth-token")
    monkeypatch.setenv("TWILIO_MESSAGING_SERVICE_SID", "MG123")
    monkeypatch.setenv("TWILIO_MASKED_NUMBER_POOL", "+15551230001")
    monkeypatch.setenv("OTDZEN_ENABLE_AI_DEALER_INVENTORY", "false")
    monkeypatch.setenv("OTDZEN_DISABLE_DEALER_DISCOVERY", "true")
    asyncio.run(scenario())


def test_source_dealers_falls_back_to_email_when_sms_pool_is_exhausted(monkeypatch):
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                buyer = Buyer(id=1, email="buyer@example.com", legal_name="Buyer")
                request = VehicleRequest(
                    buyer_id=1,
                    purchase_state="TX",
                    search_city="Dallas",
                    make="Honda",
                    model="Accord",
                    trim="Hybrid Touring",
                    year_range="2026",
                    drivetrain="FWD",
                    msrp_cap=43000,
                    target_otd=41500,
                    finance_mode=FinanceMode.CASH,
                    radius_miles=100,
                    status=RequestStatus.SOURCING,
                )
                target_dealer = Dealer(
                    rooftop_name="Plano Honda",
                    group_name="North Texas Auto",
                    state="TX",
                    city="Plano",
                    franchise_brand="Honda",
                    primary_domain="planohonda.com",
                    contact_email="internet.sales@planohonda.com",
                    response_score=0.99,
                    active=True,
                )
                session.add_all([buyer, request, target_dealer])
                await session.flush()

                sms_contact = DealerContactPoint(
                    dealer_id=target_dealer.id,
                    channel="sms",
                    label="website_sales_phone",
                    contact_value="+12145551212",
                    contact_role="sales",
                    route_priority=15,
                    score=0.78,
                    discovery_source="page_scan_phone",
                    metadata_json={"bootstrap_eligible": True},
                    is_active=True,
                )
                session.add(sms_contact)
                await session.flush()
                session.add(
                    ContactDiscoveryAttempt(
                        buyer_id=buyer.id,
                        vehicle_request_id=request.id,
                        dealer_id=target_dealer.id,
                        discovery_channel="page_scan",
                        status="no_widget",
                        entry_url="https://planohonda.com",
                        final_url="https://planohonda.com",
                        started_at=utc_now(),
                        finished_at=utc_now(),
                        artifact_bundle_id="contact-discovery-test",
                        bootstrap_status="sms_ready",
                        contact_point_id=sms_contact.id,
                    )
                )
                await session.commit()

                async def fail_sms_bootstrap(*args, **kwargs):
                    raise RuntimeError("No masked numbers are currently available")

                monkeypatch.setattr(
                    "services.orchestrator.sourcing.bootstrap_sms_conversation_for_request_dealer",
                    fail_sms_bootstrap,
                )
                async def no_discovery(*_args, **_kwargs):
                    return []

                monkeypatch.setattr(dealer_discovery_service, "discover_for_request", no_discovery)

                bootstrapped_count = await source_dealers_for_request(request, session)
                await session.commit()

                conversations = (
                    await session.execute(
                        select(Conversation)
                        .where(Conversation.vehicle_request_id == request.id)
                        .order_by(Conversation.id.asc())
                    )
                ).scalars().all()
                messages = (
                    await session.execute(
                        select(Message)
                        .join(Conversation, Conversation.id == Message.conversation_id)
                        .where(Conversation.vehicle_request_id == request.id)
                        .order_by(Message.id.asc())
                    )
                ).scalars().all()
                events = (
                    await session.execute(
                        select(AuditEvent)
                        .where(
                            AuditEvent.entity_type == "vehicle_request",
                            AuditEvent.entity_id == str(request.id),
                        )
                        .order_by(AuditEvent.id.asc())
                    )
                ).scalars().all()

                assert bootstrapped_count == 1
                assert len(conversations) == 1
                assert conversations[0].channel == ConversationChannel.EMAIL
                assert len(messages) == 1
                assert messages[0].channel == ConversationChannel.EMAIL
                assert messages[0].to_address == "internet.sales@planohonda.com"
                assert any(event.event_type == "dealer_sourcing.sms_unavailable" for event in events)
                assert request.status == RequestStatus.AWAITING_QUOTES
        finally:
            await engine.dispose()

    monkeypatch.setenv("OTDZEN_CONTACT_DISCOVERY_CHAT_FIRST", "true")
    monkeypatch.setenv("OTDZEN_CONTACT_DISCOVERY_EMAIL_FALLBACK", "true")
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "AC123")
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "twilio-auth-token")
    monkeypatch.setenv("TWILIO_MESSAGING_SERVICE_SID", "MG123")
    monkeypatch.setenv("TWILIO_MASKED_NUMBER_POOL", "+15551230001")
    monkeypatch.setenv("OTDZEN_ENABLE_AI_DEALER_INVENTORY", "false")
    monkeypatch.setenv("OTDZEN_DISABLE_DEALER_DISCOVERY", "true")
    asyncio.run(scenario())


def test_source_dealers_converts_partial_sms_conversation_to_email_on_fallback(monkeypatch):
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                buyer = Buyer(id=1, email="buyer@example.com", legal_name="Buyer")
                request = VehicleRequest(
                    buyer_id=1,
                    purchase_state="TX",
                    search_city="Dallas",
                    make="Honda",
                    model="Accord",
                    trim="Hybrid Touring",
                    year_range="2026",
                    drivetrain="FWD",
                    msrp_cap=43000,
                    target_otd=41500,
                    finance_mode=FinanceMode.CASH,
                    radius_miles=100,
                    status=RequestStatus.SOURCING,
                )
                target_dealer = Dealer(
                    rooftop_name="Plano Honda",
                    group_name="North Texas Auto",
                    state="TX",
                    city="Plano",
                    franchise_brand="Honda",
                    primary_domain="planohonda.com",
                    contact_email="internet.sales@planohonda.com",
                    response_score=0.99,
                    active=True,
                )
                session.add_all([buyer, request, target_dealer])
                await session.flush()

                sms_contact = DealerContactPoint(
                    dealer_id=target_dealer.id,
                    channel="sms",
                    label="website_sales_phone",
                    contact_value="+12145551212",
                    contact_role="sales",
                    route_priority=15,
                    score=0.78,
                    discovery_source="page_scan_phone",
                    metadata_json={"bootstrap_eligible": True},
                    is_active=True,
                )
                session.add(sms_contact)
                await session.flush()
                session.add(
                    ContactDiscoveryAttempt(
                        buyer_id=buyer.id,
                        vehicle_request_id=request.id,
                        dealer_id=target_dealer.id,
                        discovery_channel="page_scan",
                        status="no_widget",
                        entry_url="https://planohonda.com",
                        final_url="https://planohonda.com",
                        started_at=utc_now(),
                        finished_at=utc_now(),
                        artifact_bundle_id="contact-discovery-test",
                        bootstrap_status="sms_ready",
                        contact_point_id=sms_contact.id,
                    )
                )
                await session.commit()

                async def fail_after_sms_conversation_created(
                    current_request,
                    dealer,
                    db,
                    *,
                    contact_point=None,
                    dealer_phone=None,
                    inventory_unit=None,
                ):
                    conv, _msg, _created = await bootstrap_sms_conversation_for_request_dealer(
                        current_request,
                        dealer,
                        db,
                        contact_point=contact_point,
                        dealer_phone=dealer_phone,
                        inventory_unit=inventory_unit,
                    )
                    assert conv.channel == ConversationChannel.SMS
                    raise RuntimeError("No masked numbers are currently available")

                monkeypatch.setattr(
                    "services.orchestrator.sourcing.bootstrap_sms_conversation_for_request_dealer",
                    fail_after_sms_conversation_created,
                )

                async def no_discovery(*_args, **_kwargs):
                    return []

                monkeypatch.setattr(dealer_discovery_service, "discover_for_request", no_discovery)

                bootstrapped_count = await source_dealers_for_request(request, session)
                await session.commit()

                conversations = (
                    await session.execute(
                        select(Conversation)
                        .where(Conversation.vehicle_request_id == request.id)
                        .order_by(Conversation.id.asc())
                    )
                ).scalars().all()
                messages = (
                    await session.execute(
                        select(Message)
                        .join(Conversation, Conversation.id == Message.conversation_id)
                        .where(Conversation.vehicle_request_id == request.id)
                        .order_by(Message.id.asc())
                    )
                ).scalars().all()

                assert bootstrapped_count == 1
                assert len(conversations) == 1
                assert conversations[0].channel == ConversationChannel.EMAIL
                assert conversations[0].channel_strategy is None
                assert conversations[0].masked_number_binding_id is None
                assert len(messages) == 2
                assert [message.channel for message in messages] == [
                    ConversationChannel.SMS,
                    ConversationChannel.EMAIL,
                ]
                assert messages[-1].to_address == "internet.sales@planohonda.com"
        finally:
            await engine.dispose()

    monkeypatch.setenv("OTDZEN_CONTACT_DISCOVERY_CHAT_FIRST", "true")
    monkeypatch.setenv("OTDZEN_CONTACT_DISCOVERY_EMAIL_FALLBACK", "true")
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "AC123")
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "twilio-auth-token")
    monkeypatch.setenv("TWILIO_MESSAGING_SERVICE_SID", "MG123")
    monkeypatch.setenv("TWILIO_MASKED_NUMBER_POOL", "+15551230001")
    monkeypatch.setenv("OTDZEN_ENABLE_AI_DEALER_INVENTORY", "false")
    monkeypatch.setenv("OTDZEN_DISABLE_DEALER_DISCOVERY", "true")
    asyncio.run(scenario())


def test_source_dealers_chat_first_keeps_queue_before_captcha_fallback_threshold(monkeypatch):
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                buyer = Buyer(id=1, email="buyer@example.com", legal_name="Buyer")
                request = VehicleRequest(
                    buyer_id=1,
                    purchase_state="TX",
                    search_city="Dallas",
                    make="Honda",
                    model="Accord",
                    trim="Hybrid Touring",
                    year_range="2026",
                    drivetrain="FWD",
                    msrp_cap=43000,
                    target_otd=41500,
                    finance_mode=FinanceMode.CASH,
                    radius_miles=100,
                    status=RequestStatus.SOURCING,
                )
                dealer = Dealer(
                    rooftop_name="Plano Honda",
                    group_name="North Texas Auto",
                    state="TX",
                    city="Plano",
                    franchise_brand="Honda of Plano",
                    primary_domain="planohonda.com",
                    contact_email="internet.sales@planohonda.com",
                    response_score=0.7,
                    active=True,
                )
                session.add_all([buyer, request, dealer])
                await session.flush()
                session.add(
                    ContactDiscoveryAttempt(
                        buyer_id=buyer.id,
                        vehicle_request_id=request.id,
                        dealer_id=dealer.id,
                        discovery_channel="webchat",
                        status="captcha_blocked",
                        entry_url="https://planohonda.com",
                        final_url="https://planohonda.com",
                        started_at=utc_now(),
                        finished_at=utc_now(),
                        artifact_bundle_id="contact-discovery-test",
                        bootstrap_status="not_bootstrapped",
                    )
                )
                await session.commit()

                bootstrapped_count = await source_dealers_for_request(request, session)
                await session.commit()

                conversation_result = await session.execute(select(Conversation).order_by(Conversation.id.asc()))
                conversations = conversation_result.scalars().all()
                refreshed_request = await session.get(VehicleRequest, request.id)

                assert bootstrapped_count == 0
                assert conversations == []
                assert refreshed_request is not None
                assert refreshed_request.status == RequestStatus.SOURCING
        finally:
            await engine.dispose()

    monkeypatch.setenv("OTDZEN_CONTACT_DISCOVERY_CHAT_FIRST", "true")
    monkeypatch.setenv("OTDZEN_CONTACT_DISCOVERY_EMAIL_FALLBACK", "true")
    monkeypatch.setenv("OTDZEN_CONTACT_DISCOVERY_MIN_ATTEMPTS_BEFORE_EMAIL_FALLBACK", "3")
    monkeypatch.setenv("OTDZEN_ENABLE_AI_DEALER_INVENTORY", "false")
    monkeypatch.setenv("OTDZEN_DISABLE_DEALER_DISCOVERY", "true")
    asyncio.run(scenario())


def test_source_dealers_continues_incremental_bootstrap_after_awaiting_quotes(monkeypatch):
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                buyer = Buyer(id=1, email="buyer@example.com", legal_name="Buyer")
                request = VehicleRequest(
                    buyer_id=1,
                    purchase_state="TX",
                    search_city="Dallas",
                    make="Honda",
                    model="Accord",
                    trim="Hybrid Touring",
                    year_range="2026",
                    drivetrain="FWD",
                    msrp_cap=43000,
                    target_otd=41500,
                    finance_mode=FinanceMode.CASH,
                    radius_miles=100,
                    status=RequestStatus.AWAITING_QUOTES,
                )
                dallas = Dealer(
                    rooftop_name="Dallas Honda",
                    group_name="Dallas Auto Group",
                    state="TX",
                    city="Dallas",
                    franchise_brand="Honda",
                    primary_domain="dallashonda.com",
                    contact_email="internet.sales@dallashonda.com",
                    response_score=0.95,
                    active=True,
                )
                plano = Dealer(
                    rooftop_name="Plano Honda",
                    group_name="North Texas Auto",
                    state="TX",
                    city="Plano",
                    franchise_brand="Honda of Plano",
                    primary_domain="planohonda.com",
                    contact_email="internet.sales@planohonda.com",
                    response_score=0.9,
                    active=True,
                )
                session.add_all([buyer, request, dallas, plano])
                await session.flush()

                existing_conversation = Conversation(
                    buyer_id=buyer.id,
                    dealer_id=dallas.id,
                    vehicle_request_id=request.id,
                    channel=ConversationChannel.EMAIL,
                    state=ConversationState.AWAITING_DEALER,
                    subject_line="Existing outreach",
                    dealer_email="internet.sales@dallashonda.com",
                    last_message_at=utc_now(),
                )
                session.add(existing_conversation)
                await session.commit()

                bootstrapped_count = await source_dealers_for_request(request, session)
                await session.commit()

                conversation_result = await session.execute(
                    select(Conversation).where(Conversation.vehicle_request_id == request.id).order_by(Conversation.id.asc())
                )
                conversations = conversation_result.scalars().all()
                assert bootstrapped_count == 1
                assert len(conversations) == 2
                assert request.status == RequestStatus.AWAITING_QUOTES

                dealer_cities: set[str] = set()
                for conversation in conversations:
                    dealer = await session.get(Dealer, conversation.dealer_id)
                    if dealer is not None:
                        dealer_cities.add(dealer.city)
                assert dealer_cities == {"Dallas", "Plano"}
        finally:
            await engine.dispose()

    monkeypatch.setenv("OTDZEN_ENABLE_AI_DEALER_INVENTORY", "false")
    monkeypatch.setenv("OTDZEN_DISABLE_DEALER_DISCOVERY", "true")
    asyncio.run(scenario())


def test_contact_discovery_queue_includes_awaiting_quotes_requests_with_open_slots(monkeypatch):
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                buyer = Buyer(id=1, email="buyer@example.com", legal_name="Buyer")
                request = VehicleRequest(
                    buyer_id=1,
                    purchase_state="TX",
                    search_city="Dallas",
                    make="Honda",
                    model="Accord",
                    trim="Hybrid Touring",
                    year_range="2026",
                    drivetrain="FWD",
                    msrp_cap=43000,
                    target_otd=41500,
                    finance_mode=FinanceMode.CASH,
                    radius_miles=100,
                    status=RequestStatus.AWAITING_QUOTES,
                )
                dallas = Dealer(
                    rooftop_name="Dallas Honda",
                    group_name="Dallas Auto Group",
                    state="TX",
                    city="Dallas",
                    franchise_brand="Honda",
                    primary_domain="dallashonda.com",
                    contact_email="internet.sales@dallashonda.com",
                    response_score=0.95,
                    active=True,
                )
                plano = Dealer(
                    rooftop_name="Plano Honda",
                    group_name="North Texas Auto",
                    state="TX",
                    city="Plano",
                    franchise_brand="Honda of Plano",
                    primary_domain="planohonda.com",
                    contact_email="internet.sales@planohonda.com",
                    response_score=0.9,
                    active=True,
                )
                session.add_all([buyer, request, dallas, plano])
                await session.flush()
                session.add(
                    Conversation(
                        buyer_id=buyer.id,
                        dealer_id=dallas.id,
                        vehicle_request_id=request.id,
                        channel=ConversationChannel.EMAIL,
                        state=ConversationState.AWAITING_DEALER,
                        subject_line="Existing outreach",
                        dealer_email="internet.sales@dallashonda.com",
                        last_message_at=utc_now(),
                    )
                )
                await session.commit()

                candidates = await load_pending_contact_discovery_candidates(session, max_candidates=5)
                assert len(candidates) == 1
                assert candidates[0].vehicle_request.id == request.id
                assert candidates[0].dealer.city == "Plano"
        finally:
            await engine.dispose()

    monkeypatch.setenv("OTDZEN_CONTACT_DISCOVERY_CHAT_FIRST", "true")
    monkeypatch.setenv("OTDZEN_ENABLE_AI_DEALER_INVENTORY", "false")
    monkeypatch.setenv("OTDZEN_DISABLE_DEALER_DISCOVERY", "true")
    asyncio.run(scenario())


def test_contact_discovery_queue_retries_soft_chat_failures_even_with_existing_conversation(monkeypatch):
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                buyer = Buyer(id=1, email="buyer@example.com", legal_name="Buyer")
                request = VehicleRequest(
                    buyer_id=1,
                    purchase_state="TX",
                    search_city="Dallas",
                    make="Honda",
                    model="Accord",
                    trim="Hybrid Touring",
                    year_range="2026",
                    drivetrain="FWD",
                    msrp_cap=43000,
                    target_otd=41500,
                    finance_mode=FinanceMode.CASH,
                    radius_miles=100,
                    status=RequestStatus.AWAITING_QUOTES,
                )
                dealer = Dealer(
                    rooftop_name="Plano Honda",
                    group_name="North Texas Auto",
                    state="TX",
                    city="Plano",
                    franchise_brand="Honda of Plano",
                    primary_domain="planohonda.com",
                    contact_email="internet.sales@planohonda.com",
                    response_score=0.9,
                    active=True,
                )
                session.add_all([buyer, request, dealer])
                await session.flush()
                session.add(
                    Conversation(
                        buyer_id=buyer.id,
                        dealer_id=dealer.id,
                        vehicle_request_id=request.id,
                        channel=ConversationChannel.EMAIL,
                        state=ConversationState.AWAITING_DEALER,
                        subject_line="Existing outreach",
                        dealer_email="internet.sales@planohonda.com",
                        last_message_at=utc_now(),
                    )
                )
                session.add(
                    ContactDiscoveryAttempt(
                        buyer_id=buyer.id,
                        vehicle_request_id=request.id,
                        dealer_id=dealer.id,
                        discovery_channel="webchat",
                        status="no_widget",
                        entry_url="https://planohonda.com",
                        final_url="https://planohonda.com",
                        started_at=utc_now() - timedelta(minutes=45),
                        finished_at=utc_now() - timedelta(minutes=30),
                        artifact_bundle_id="contact-discovery-test",
                        bootstrap_status="not_bootstrapped",
                    )
                )
                await session.commit()

                candidates = await load_pending_contact_discovery_candidates(session, max_candidates=5)
                assert len(candidates) == 1
                assert candidates[0].vehicle_request.id == request.id
                assert candidates[0].dealer.id == dealer.id
        finally:
            await engine.dispose()

    monkeypatch.setenv("OTDZEN_CONTACT_DISCOVERY_CHAT_FIRST", "true")
    monkeypatch.setenv("OTDZEN_ENABLE_AI_DEALER_INVENTORY", "false")
    monkeypatch.setenv("OTDZEN_DISABLE_DEALER_DISCOVERY", "true")
    asyncio.run(scenario())


def test_source_dealers_uses_city_centered_radius_within_state(monkeypatch):
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                buyer = Buyer(id=1, email="buyer@example.com", legal_name="Buyer")
                request = VehicleRequest(
                    buyer_id=1,
                    purchase_state="TX",
                    search_city="San Antonio",
                    make="Honda",
                    model="Accord",
                    trim="Hybrid Touring",
                    year_range="2026",
                    drivetrain="FWD",
                    msrp_cap=43000,
                    target_otd=41500,
                    finance_mode=FinanceMode.CASH,
                    radius_miles=100,
                    status=RequestStatus.SOURCING,
                )
                session.add_all(
                    [
                        buyer,
                        request,
                        Dealer(
                            rooftop_name="Austin Honda",
                            group_name="Austin Auto Group",
                            state="TX",
                            city="Austin",
                            franchise_brand="Honda",
                            primary_domain="austinhonda.com",
                            contact_email="internet.sales@austinhonda.com",
                            response_score=0.95,
                            active=True,
                        ),
                        Dealer(
                            rooftop_name="Dallas Honda",
                            group_name="North Texas Auto",
                            state="TX",
                            city="Dallas",
                            franchise_brand="Honda",
                            primary_domain="dallashonda.com",
                            contact_email="internet.sales@dallashonda.com",
                            response_score=0.99,
                            active=True,
                        ),
                    ]
                )
                await session.commit()

                bootstrapped_count = await source_dealers_for_request(request, session)

                conversation_result = await session.execute(select(Conversation).order_by(Conversation.id.asc()))
                conversations = conversation_result.scalars().all()
                assert bootstrapped_count == 1
                assert len(conversations) == 1

                dealer = await session.get(Dealer, conversations[0].dealer_id)
                assert dealer is not None
                assert dealer.city == "Austin"
        finally:
            await engine.dispose()

    monkeypatch.setenv("OTDZEN_ENABLE_AI_DEALER_INVENTORY", "false")
    monkeypatch.setenv("OTDZEN_DISABLE_DEALER_DISCOVERY", "true")
    asyncio.run(scenario())


def test_source_dealers_retargets_existing_conversation_when_discovery_finds_better_email(monkeypatch):
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                buyer = Buyer(id=1, email="buyer@example.com", legal_name="Buyer")
                dealer = Dealer(
                    rooftop_name="Planet Ford 59",
                    group_name="Planet Ford",
                    state="TX",
                    city="Humble",
                    franchise_brand="Ford",
                    primary_domain="planetford59.com",
                    contact_email="sales@planetford59.com",
                    response_score=0.8,
                    active=True,
                )
                request = VehicleRequest(
                    buyer_id=1,
                    purchase_state="TX",
                    make="Ford",
                    model="Escape",
                    trim="ST-Line",
                    year_range="2026",
                    drivetrain="AWD",
                    msrp_cap=36000,
                    target_otd=34795,
                    finance_mode=FinanceMode.CASH,
                    radius_miles=100,
                    status=RequestStatus.SOURCING,
                )
                session.add_all([buyer, dealer, request])
                await session.flush()

                conversation = Conversation(
                    buyer_id=buyer.id,
                    dealer_id=dealer.id,
                    vehicle_request_id=request.id,
                    channel=ConversationChannel.EMAIL,
                    state=ConversationState.AWAITING_DEALER,
                    subject_line="Old subject",
                    dealer_email="mobileservice@planetford59.com",
                    last_message_at=None,
                )
                session.add(conversation)
                await session.flush()

                session.add(
                    Message(
                        conversation_id=conversation.id,
                        direction=MessageDirection.OUTBOUND,
                        channel=ConversationChannel.EMAIL,
                        provider="sendgrid",
                        subject="Old subject",
                        body_text="old body",
                        to_address="mobileservice@planetford59.com",
                        delivery_status="queued",
                        parse_status="not_applicable",
                        sent_at=None,
                    )
                )
                await session.commit()

                bootstrapped_count = await source_dealers_for_request(request, session)
                await session.commit()

                refreshed_conversation = await session.get(Conversation, conversation.id)
                message_result = await session.execute(
                    select(Message).where(Message.conversation_id == conversation.id).order_by(Message.id.asc())
                )
                messages = message_result.scalars().all()

                assert bootstrapped_count == 1
                assert refreshed_conversation is not None
                assert refreshed_conversation.dealer_email == "sales@planetford59.com"
                assert refreshed_conversation.state == ConversationState.DRAFTING
                assert len(messages) == 2
                assert messages[-1].to_address == "sales@planetford59.com"
                assert messages[-1].delivery_status == "draft"
        finally:
            await engine.dispose()

    monkeypatch.setenv("OTDZEN_ENABLE_AI_DEALER_INVENTORY", "false")
    asyncio.run(scenario())


def test_source_dealers_marks_request_as_needing_coverage_when_no_contacts_exist(monkeypatch):
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                buyer = Buyer(id=1, email="buyer@example.com", legal_name="Buyer", home_state="TX")
                request = VehicleRequest(
                    buyer_id=1,
                    purchase_state="TX",
                    make="Subaru",
                    model="Outback",
                    trim="Touring XT",
                    year_range="2025",
                    drivetrain="AWD",
                    msrp_cap=45000,
                    target_otd=43000,
                    finance_mode=FinanceMode.CASH,
                    radius_miles=100,
                    status=RequestStatus.SOURCING,
                )
                session.add_all([buyer, request])
                await session.commit()

                bootstrapped_count = await source_dealers_for_request(request, session)
                refreshed_request = await session.get(VehicleRequest, request.id)

                assert bootstrapped_count == 0
                assert refreshed_request is not None
                assert refreshed_request.status == RequestStatus.NO_DEALER_COVERAGE
        finally:
            await engine.dispose()

    monkeypatch.setenv("OTDZEN_DISABLE_DEALER_DISCOVERY", "true")
    asyncio.run(scenario())


def test_source_dealers_discovers_contacts_when_registry_is_empty(monkeypatch):
    async def fake_discover_for_request(request: VehicleRequest, db, **_kwargs):
        dealer = Dealer(
            rooftop_name="Austin Subaru",
            group_name="Austin Subaru",
            state="TX",
            city="Austin",
            franchise_brand=request.make,
            primary_domain="austinsubaru.com",
            contact_email="internet.sales@austinsubaru.com",
            response_score=0.4,
            active=True,
        )
        db.add(dealer)
        await db.flush()
        return [dealer]

    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                buyer = Buyer(id=1, email="buyer@example.com", legal_name="Buyer", home_state="TX")
                request = VehicleRequest(
                    buyer_id=1,
                    purchase_state="TX",
                    make="Subaru",
                    model="Outback",
                    trim="Touring XT",
                    year_range="2025",
                    drivetrain="AWD",
                    msrp_cap=45000,
                    target_otd=43000,
                    finance_mode=FinanceMode.CASH,
                    radius_miles=100,
                    status=RequestStatus.SOURCING,
                )
                session.add_all([buyer, request])
                await session.commit()

                bootstrapped_count = await source_dealers_for_request(request, session)
                await session.commit()

                conversation_result = await session.execute(select(Conversation))
                audit_result = await session.execute(
                    select(AuditEvent)
                    .where(
                        AuditEvent.entity_type == "vehicle_request",
                        AuditEvent.entity_id == str(request.id),
                    )
                    .order_by(AuditEvent.id.asc())
                )
                refreshed_request = await session.get(VehicleRequest, request.id)

                assert bootstrapped_count == 1
                assert refreshed_request is not None
                assert refreshed_request.status == RequestStatus.AWAITING_QUOTES
                assert len(conversation_result.scalars().all()) == 1
                assert any(
                    event.event_type == "dealer_discovery.seeded"
                    and event.payload_json.get("discovered_count") == 1
                    for event in audit_result.scalars().all()
                )
        finally:
            await engine.dispose()

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setattr(dealer_discovery_service, "discover_for_request", fake_discover_for_request)
    monkeypatch.setenv("OTDZEN_ENABLE_AI_DEALER_INVENTORY", "false")
    asyncio.run(scenario())


def test_source_dealers_falls_back_to_public_web_discovery_without_openai(monkeypatch):
    async def fake_openai_discovery(**_kwargs):
        return []

    async def fake_public_web_discovery(**_kwargs):
        return [
            DiscoveredDealerCandidate(
                rooftop_name="Austin Honda",
                group_name="Austin Honda",
                city="Austin",
                state="TX",
                primary_domain="austinhonda.example",
                contact_email="internet.sales@austinhonda.example",
            )
        ]

    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                buyer = Buyer(id=1, email="buyer@example.com", legal_name="Buyer", home_state="TX")
                request = VehicleRequest(
                    buyer_id=1,
                    purchase_state="TX",
                    make="Honda",
                    model="Accord",
                    trim="Hybrid Touring",
                    year_range="2026",
                    drivetrain="FWD",
                    msrp_cap=43000,
                    target_otd=41500,
                    finance_mode=FinanceMode.CASH,
                    radius_miles=100,
                    status=RequestStatus.SOURCING,
                )
                session.add_all([buyer, request])
                await session.commit()

                bootstrapped_count = await source_dealers_for_request(request, session)
                await session.commit()

                dealer_result = await session.execute(select(Dealer))
                conversation_result = await session.execute(select(Conversation))
                dealers = dealer_result.scalars().all()
                conversations = conversation_result.scalars().all()

                assert bootstrapped_count == 1
                assert len(dealers) == 1
                assert dealers[0].contact_email == "internet.sales@austinhonda.example"
                assert len(conversations) == 1
                assert conversations[0].dealer_email == "internet.sales@austinhonda.example"
        finally:
            await engine.dispose()

    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(dealer_discovery_service, "_discover_with_openai", fake_openai_discovery)
    monkeypatch.setattr(dealer_discovery_service, "_discover_with_public_web", fake_public_web_discovery)
    monkeypatch.setenv("OTDZEN_ENABLE_AI_DEALER_INVENTORY", "false")
    asyncio.run(scenario())


def test_source_dealers_still_uses_public_web_when_ai_discovery_is_disabled(monkeypatch):
    async def fake_openai_discovery(**_kwargs):
        raise AssertionError("AI discovery should not run when disabled")

    async def fake_public_web_discovery(**_kwargs):
        return [
            DiscoveredDealerCandidate(
                rooftop_name="Dallas Honda",
                group_name="Dallas Honda",
                city="Dallas",
                state="TX",
                primary_domain="dallashonda.example",
                contact_email="sales@dallashonda.example",
            )
        ]

    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                buyer = Buyer(id=1, email="buyer@example.com", legal_name="Buyer", home_state="TX")
                request = VehicleRequest(
                    buyer_id=1,
                    purchase_state="TX",
                    make="Honda",
                    model="Accord",
                    trim="Hybrid Touring",
                    year_range="2026",
                    drivetrain="FWD",
                    msrp_cap=43000,
                    target_otd=41500,
                    finance_mode=FinanceMode.CASH,
                    radius_miles=100,
                    status=RequestStatus.SOURCING,
                )
                session.add_all([buyer, request])
                await session.commit()

                bootstrapped_count = await source_dealers_for_request(request, session)
                await session.commit()

                conversation_result = await session.execute(select(Conversation))
                conversations = conversation_result.scalars().all()

                assert bootstrapped_count == 1
                assert len(conversations) == 1
                assert conversations[0].dealer_email == "sales@dallashonda.example"
        finally:
            await engine.dispose()

    monkeypatch.setenv("OTDZEN_ENABLE_AI_DEALER_DISCOVERY", "false")
    monkeypatch.setattr(dealer_discovery_service, "_discover_with_openai", fake_openai_discovery)
    monkeypatch.setattr(dealer_discovery_service, "_discover_with_public_web", fake_public_web_discovery)
    monkeypatch.setenv("OTDZEN_ENABLE_AI_DEALER_INVENTORY", "false")
    asyncio.run(scenario())


def test_public_web_candidate_guesses_sales_email_when_site_blocks_scraping(monkeypatch):
    def fake_fetch_text(_url: str) -> str:
        raise RuntimeError("blocked")

    monkeypatch.setattr(dealer_discovery_service, "_fetch_text", fake_fetch_text)
    candidate = dealer_discovery_service._candidate_from_search_result_sync(
        SearchResult(
            url="https://www.hondacarsofmckinney.com/",
            title="Honda Cars of McKinney - New & Used Honda Dealership in McKinney, TX",
            snippet="Visit Honda Cars of McKinney in McKinney, TX for new Honda inventory and sales support.",
        ),
        "Honda",
        "TX",
        "Texas",
    )

    assert candidate is not None
    assert candidate.rooftop_name == "Honda Cars of McKinney"
    assert candidate.city == "McKinney"
    assert candidate.state == "TX"
    assert candidate.primary_domain == "hondacarsofmckinney.com"
    assert candidate.contact_email == "sales@hondacarsofmckinney.com"


def test_public_web_candidate_infers_city_from_rooftop_name_when_search_result_has_no_location(monkeypatch):
    def fake_fetch_text(_url: str) -> str:
        raise RuntimeError("blocked")

    monkeypatch.setattr(dealer_discovery_service, "_fetch_text", fake_fetch_text)
    candidate = dealer_discovery_service._candidate_from_search_result_sync(
        SearchResult(
            url="https://www.roundrockhonda.com/",
            title="New & Used Honda Dealership Round Rock TX - Round Rock Honda",
            snippet="Browse new Honda inventory and schedule service online.",
        ),
        "Honda",
        "TX",
        "Texas",
    )

    assert candidate is not None
    assert candidate.rooftop_name == "Round Rock Honda"
    assert candidate.city == "Round Rock"
    assert candidate.state == "TX"
    assert candidate.contact_email == "sales@roundrockhonda.com"


def test_public_web_candidate_infers_city_from_domain_when_title_is_sparse(monkeypatch):
    def fake_fetch_text(_url: str) -> str:
        raise RuntimeError("blocked")

    monkeypatch.setattr(dealer_discovery_service, "_fetch_text", fake_fetch_text)
    candidate = dealer_discovery_service._candidate_from_search_result_sync(
        SearchResult(
            url="https://www.johneaglehondaofdallas.com/",
            title="John Eagle Honda of Dallas | Honda Dallas",
            snippet="Shop new Honda vehicles and used cars online.",
        ),
        "Honda",
        "TX",
        "Texas",
    )

    assert candidate is not None
    assert candidate.rooftop_name == "John Eagle Honda of Dallas"
    assert candidate.city == "Dallas"
    assert candidate.state == "TX"
    assert candidate.contact_email == "sales@johneaglehondaofdallas.com"


def test_public_web_candidate_still_guesses_email_when_legacy_enable_flag_is_false(monkeypatch):
    def fake_fetch_text(_url: str) -> str:
        raise RuntimeError("blocked")

    monkeypatch.setenv("OTDZEN_ENABLE_GUESSED_DEALER_EMAILS", "false")
    monkeypatch.delenv("OTDZEN_DISABLE_GUESSED_DEALER_EMAILS", raising=False)
    monkeypatch.setattr(dealer_discovery_service, "_fetch_text", fake_fetch_text)
    candidate = dealer_discovery_service._candidate_from_search_result_sync(
        SearchResult(
            url="https://www.hondacarsofmckinney.com/",
            title="Honda Cars of McKinney - New & Used Honda Dealership in McKinney, TX",
            snippet="Visit Honda Cars of McKinney in McKinney, TX for new Honda inventory and sales support.",
        ),
        "Honda",
        "TX",
        "Texas",
    )

    assert candidate is not None
    assert candidate.contact_email == "sales@hondacarsofmckinney.com"


def test_public_web_candidate_rejects_service_mailbox_and_uses_sales_contact_page(monkeypatch):
    def fake_fetch_text(url: str) -> str:
        if url == "https://planetford59.com/":
            return """
                <html>
                  <head><title>Planet Ford 59 | Ford dealership in Humble, TX</title></head>
                  <body>Contact us at mobileservice@planetford59.com for mobile service.</body>
                </html>
            """
        if url == "https://planetford59.com/contact-us":
            return "<html><body>Email our internet sales team at sales@planetford59.com.</body></html>"
        raise RuntimeError(f"unexpected url {url}")

    monkeypatch.setattr(dealer_discovery_service, "_fetch_text", fake_fetch_text)
    candidate = dealer_discovery_service._candidate_from_search_result_sync(
        SearchResult(
            url="https://planetford59.com/",
            title="Planet Ford 59 | Ford dealership in Humble, TX",
            snippet="Shop new Ford vehicles in Humble, TX.",
        ),
        "Ford",
        "TX",
        "Texas",
    )

    assert candidate is not None
    assert candidate.contact_email == "sales@planetford59.com"


def test_public_web_candidate_falls_back_to_guessed_sales_when_only_service_email_exists(monkeypatch):
    def fake_fetch_text(url: str) -> str:
        if url == "https://planetford59.com/":
            return """
                <html>
                  <head><title>Planet Ford 59 | Ford dealership in Humble, TX</title></head>
                  <body>Contact us at mobileservice@planetford59.com for mobile service.</body>
                </html>
            """
        if url == "https://planetford59.com/contact-us":
            return "<html><body>No sales email listed here.</body></html>"
        raise RuntimeError(f"unexpected url {url}")

    monkeypatch.setattr(dealer_discovery_service, "_fetch_text", fake_fetch_text)
    candidate = dealer_discovery_service._candidate_from_search_result_sync(
        SearchResult(
            url="https://planetford59.com/",
            title="Planet Ford 59 | Ford dealership in Humble, TX",
            snippet="Shop new Ford vehicles in Humble, TX.",
        ),
        "Ford",
        "TX",
        "Texas",
    )

    assert candidate is not None
    assert candidate.contact_email == "sales@planetford59.com"


def test_public_web_discovery_caps_slow_scrapes_and_dedupes_domains(monkeypatch):
    slow_calls: list[str] = []

    def fake_search(_query: str, _limit: int) -> list[SearchResult]:
        return [
            SearchResult(
                url="https://dealer-one.example/",
                title="Dealer One Honda",
                snippet="Texas Honda dealer inventory.",
            ),
            SearchResult(
                url="https://dealer-two.example/",
                title="Dealer Two Honda",
                snippet="Texas Honda dealer inventory.",
            ),
        ]

    def fake_quick(*_args, **_kwargs):
        return None

    def fake_slow(result: SearchResult, *_args, **_kwargs):
        slow_calls.append(result.url)
        if result.url.endswith("dealer-one.example/"):
            return DiscoveredDealerCandidate(
                rooftop_name="Dealer One Honda",
                group_name="Dealer One Honda",
                city="Austin",
                state="TX",
                primary_domain="dealer-one.example",
                contact_email="sales@dealer-one.example",
            )
        return None

    async def scenario():
        request = VehicleRequest(
            id=1,
            buyer_id=1,
            purchase_state="TX",
            make="Honda",
            model="Accord",
            trim="Hybrid Touring",
            year_range="2026",
            drivetrain="FWD",
            msrp_cap=43000,
            target_otd=41500,
            finance_mode=FinanceMode.CASH,
            radius_miles=100,
            status=RequestStatus.SOURCING,
        )
        discovered = await dealer_discovery_service._discover_with_public_web(
            request=request,
            purchase_state="TX",
            state_name="Texas",
            max_dealers=3,
        )

        assert len(discovered) == 1
        assert discovered[0].primary_domain == "dealer-one.example"
        assert slow_calls == ["https://dealer-one.example/"]

    monkeypatch.setenv("OTDZEN_PUBLIC_WEB_SLOW_RESULT_LIMIT", "1")
    monkeypatch.setattr(dealer_discovery_service, "_duckduckgo_search_sync", fake_search)
    monkeypatch.setattr(dealer_discovery_service, "_candidate_from_search_result_quick", fake_quick)
    monkeypatch.setattr(dealer_discovery_service, "_candidate_from_search_result_sync", fake_slow)
    asyncio.run(scenario())


def test_source_dealers_prefers_exact_inventory_and_records_request_activity(monkeypatch):
    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                buyer = Buyer(id=1, email="buyer@example.com", legal_name="Buyer", home_state="TX")
                request = VehicleRequest(
                    buyer_id=1,
                    purchase_state="TX",
                    make="Honda",
                    model="CR-V",
                    trim="Sport Touring",
                    year_range="2025",
                    drivetrain="AWD",
                    msrp_cap=42000,
                    target_otd=41000,
                    finance_mode=FinanceMode.CASH,
                    radius_miles=100,
                    status=RequestStatus.SOURCING,
                )
                inventory_dealer = Dealer(
                    rooftop_name="Plano Honda",
                    group_name="North Texas Auto",
                    state="TX",
                    city="Plano",
                    franchise_brand="Honda",
                    primary_domain="planohonda.com",
                    contact_email="internet.sales@planohonda.com",
                    response_score=0.7,
                    active=True,
                )
                fallback_dealer = Dealer(
                    rooftop_name="Austin Honda",
                    group_name="Austin Auto Group",
                    state="TX",
                    city="Austin",
                    franchise_brand="Honda",
                    primary_domain="austinhonda.com",
                    contact_email="internet.sales@austinhonda.com",
                    response_score=0.95,
                    active=True,
                )
                session.add_all([buyer, request, inventory_dealer, fallback_dealer])
                await session.flush()

                session.add(
                    InventoryUnit(
                        dealer_id=inventory_dealer.id,
                        year_range="2025",
                        make="Honda",
                        model="CR-V",
                        trim="Sport Touring",
                        drivetrain="AWD",
                        vin="2HKRS6H90SH123456",
                        stock_number="PH-101",
                        msrp=39895,
                        advertised_price=39495,
                        listing_url="https://planohonda.com/new/2HKRS6H90SH123456",
                        availability_status="in_stock",
                        source="seeded_test",
                    )
                )
                await session.commit()

                bootstrapped_count = await source_dealers_for_request(request, session)
                await session.commit()

                conversation_result = await session.execute(
                    select(Conversation).where(Conversation.vehicle_request_id == request.id).order_by(Conversation.id.asc())
                )
                message_result = await session.execute(
                    select(Message).join(Conversation, Conversation.id == Message.conversation_id).order_by(Message.id.asc())
                )
                audit_result = await session.execute(
                    select(AuditEvent)
                    .where(
                        AuditEvent.entity_type == "vehicle_request",
                        AuditEvent.entity_id == str(request.id),
                    )
                    .order_by(AuditEvent.id.asc())
                )
                conversations = conversation_result.scalars().all()
                messages = message_result.scalars().all()
                events = audit_result.scalars().all()

                assert bootstrapped_count == 2
                assert len(conversations) == 2
                assert conversations[0].dealer_id == inventory_dealer.id
                assert "VIN 2HKRS6H90SH123456" in messages[0].body_text
                assert any(event.event_type == "dealer_sourcing.coverage_evaluated" for event in events)
                assert any(
                    event.event_type == "dealer_sourcing.dealer_bootstrapped"
                    and event.payload_json.get("inventory_vin") == "2HKRS6H90SH123456"
                    for event in events
                )
        finally:
            await engine.dispose()

    monkeypatch.setenv("OTDZEN_ENABLE_AI_DEALER_INVENTORY", "false")
    asyncio.run(scenario())


def test_source_dealers_uses_cached_inventory_during_bootstrap(monkeypatch):
    async def fail_sync_inventory(*_args, **_kwargs):
        raise AssertionError("bootstrap should not trigger live inventory research")

    async def scenario():
        engine = create_async_engine("sqlite+aiosqlite:///:memory:")
        session_factory = async_sessionmaker(bind=engine, expire_on_commit=False)

        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)

            async with session_factory() as session:
                buyer = Buyer(id=1, email="buyer@example.com", legal_name="Buyer", home_state="TX")
                request = VehicleRequest(
                    buyer_id=1,
                    purchase_state="TX",
                    make="Honda",
                    model="CR-V",
                    trim="Sport Touring",
                    year_range="2025",
                    drivetrain="AWD",
                    msrp_cap=42000,
                    target_otd=41000,
                    finance_mode=FinanceMode.CASH,
                    radius_miles=100,
                    status=RequestStatus.SOURCING,
                )
                dealer = Dealer(
                    rooftop_name="Plano Honda",
                    group_name="North Texas Auto",
                    state="TX",
                    city="Plano",
                    franchise_brand="Honda",
                    primary_domain="planohonda.com",
                    contact_email="internet.sales@planohonda.com",
                    response_score=0.8,
                    active=True,
                )
                session.add_all([buyer, request, dealer])
                await session.flush()

                session.add(
                    InventoryUnit(
                        dealer_id=dealer.id,
                        year_range="2025",
                        make="Honda",
                        model="CR-V",
                        trim="Sport Touring",
                        drivetrain="AWD",
                        vin="2HKRS6H90SH123456",
                        stock_number="PH-101",
                        msrp=39895,
                        advertised_price=39495,
                        listing_url="https://planohonda.com/new/2HKRS6H90SH123456",
                        availability_status="in_stock",
                        source="seeded_test",
                    )
                )
                await session.commit()

                bootstrapped_count = await source_dealers_for_request(request, session)
                await session.commit()

                assert bootstrapped_count == 1
        finally:
            await engine.dispose()

    monkeypatch.setattr(dealer_inventory_research_service, "sync_inventory_for_request", fail_sync_inventory)
    asyncio.run(scenario())


def test_dealer_discovery_prioritizes_search_city_queries(monkeypatch):
    async def scenario():
        request = VehicleRequest(
            purchase_state="TX",
            search_city="Dallas",
            make="Lexus",
            model="LX",
            trim="600 Luxury",
            year_range="2026",
            radius_miles=100,
        )
        observed_queries: list[str] = []

        def fake_search(query: str, limit: int) -> list[SearchResult]:
            observed_queries.append(query)
            return []

        monkeypatch.setenv("OTDZEN_ENABLE_AI_DEALER_DISCOVERY", "false")
        monkeypatch.setattr(dealer_discovery_service, "_duckduckgo_search_sync", fake_search)

        discovered = await dealer_discovery_service._discover_with_public_web(
            request=request,
            purchase_state="TX",
            state_name="Texas",
            max_dealers=5,
        )

        assert discovered == []
        assert observed_queries[:3] == [
            "Lexus dealer Dallas Texas",
            "Lexus dealership near Dallas Texas",
            "Lexus internet sales Dallas Texas",
        ]

    asyncio.run(scenario())
