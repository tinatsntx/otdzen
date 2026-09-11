import asyncio

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from packages.core.enums import ConversationChannel, ConversationState, FinanceMode, QuoteStatus
from packages.db.models import (
    Buyer, Conversation, Dealer, PilotEngagement, Quote, VehicleIdentitySnapshot, VehicleRequest,
)
from packages.schemas.core import FeeLineOut, QuoteParseResult
from services.ingest.persistence import persist_quote_parse
from services.pilot.contract import contract, digest
from services.pilot.evidence import assess_quote


async def _scenario(fn):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(__import__("packages.db.database", fromlist=["Base"]).Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as db:
        buyer = Buyer(id=1, email="evidence@example.test", home_state="TX")
        request = VehicleRequest(
            id=1, buyer_id=1, make="Toyota", model="Camry", year_range="2026", trim="LE",
            drivetrain="FWD", purchase_state="TX", registration_state="TX",
            search_city="Austin", radius_miles=100, finance_mode=FinanceMode.CASH,
            target_otd=32000, walk_away_otd=36000, color_preferences=[], option_constraints={},
        )
        dealer = Dealer(id=1, rooftop_name="Evidence Toyota", state="TX", city="Austin",
                        franchise_brand="Toyota", primary_domain="evidencetoyota.example",
                        contact_email="sales@evidencetoyota.example", response_score=0.5, active=True)
        conversation = Conversation(
            id=1, buyer_id=1, dealer_id=1, vehicle_request_id=1,
            channel=ConversationChannel.EMAIL, state=ConversationState.DRAFTING,
            subject_line="OTD request", dealer_email="sales@evidencetoyota.example",
        )
        db.add_all([buyer, dealer, request, conversation])
        await db.commit()
        await fn(db, buyer, request, factory)
    await engine.dispose()


def _parsed(**overrides):
    base = dict(
        comparable_score=0.9,
        parse_confidence=0.9,
        out_the_door_total=32275,
        vehicle_price=30000,
        dealer_discount=0,
        manufacturer_incentives=0,
        fees=[
            FeeLineOut(type="doc", label="Doc fee", amount=225, is_mandatory=True, is_suspicious=False),
            FeeLineOut(type="tax", label="Sales tax", amount=1900, is_mandatory=True, is_suspicious=False),
            FeeLineOut(type="registration", label="Title registration", amount=150, is_mandatory=True, is_suspicious=False),
        ],
        is_ambiguous=False,
    )
    base.update(overrides)
    return QuoteParseResult(**base)


def test_parser_extracts_vin_validity_and_conditions():
    from services.ingest.parser import parse_quote_text

    async def run():
        parsed = await parse_quote_text(
            "2026 Toyota Camry LE\nVIN 1HGCM82633A004352\nSale price $30,000\n"
            "Doc fee $225\nSales tax $1,900\nTitle registration $150\nOut the door $32,275\n"
            "This offer is valid through 06/30/2027.\nPrice requires dealer financing."
        )
        assert parsed.vin == "1HGCM82633A004352"
        assert parsed.valid_until == "2027-06-30"
        assert any("dealer financing" in condition.lower() for condition in parsed.conditions)
    asyncio.run(run())


def test_persisted_quote_writes_evidence_fields_and_supersession(monkeypatch):
    from services.pricing import intelligence

    async def fake_resolve(db, **kwargs):
        snapshot = VehicleIdentitySnapshot(
            vehicle_request_id=kwargs.get("vehicle_request_id"), vin=kwargs.get("vin"),
            year=2026, make="Toyota", model="Camry", trim_label="LE", drivetrain="FWD",
            confidence="high", unresolved_fields_json=[], vpic_decoded=False,
        )
        db.add(snapshot)
        await db.flush()
        return snapshot, None

    monkeypatch.setattr(intelligence, "resolve_vehicle_snapshot", fake_resolve)

    async def check(db, buyer, request, _factory):
        parsed = _parsed(vin="1HGCM82633A004352", valid_until="2027-06-30",
                       conditions=["Price requires dealer financing"])
        quote = await persist_quote_parse(db, conversation=await db.get(Conversation, 1), parsed=parsed)
        assert quote.status == QuoteStatus.VERIFIED
        assert quote.vehicle_identity_snapshot_id is not None
        snapshot = await db.get(VehicleIdentitySnapshot, quote.vehicle_identity_snapshot_id)
        assert snapshot.vin == "1HGCM82633A004352"
        assert quote.raw_parser_output["valid_until"] == "2027-06-30"
        assert quote.raw_parser_output["vin"] == "1HGCM82633A004352"
        assert quote.raw_parser_output["conditions"] == ["Price requires dealer financing"]

        replacement = await persist_quote_parse(
            db, conversation=await db.get(Conversation, 1),
            parsed=_parsed(out_the_door_total=31900, valid_until="2027-07-15"),
        )
        await db.refresh(quote)
        assert quote.status == QuoteStatus.SUPERSEDED
        assert replacement.status == QuoteStatus.VERIFIED
        assert replacement.vehicle_identity_snapshot_id is None

    asyncio.run(_scenario(check))


def test_assess_quote_reads_validity_and_conditions():
    async def check(db, buyer, request, _factory):
        quote = await persist_quote_parse(
            db, conversation=await db.get(Conversation, 1),
            parsed=_parsed(valid_until="2020-01-01"),
        )
        engagement = PilotEngagement(
            buyer_id=1, vehicle_request_id=1, activation_request_id=1,
            contract_version=contract()["version"], contract_snapshot=contract(),
            scope_snapshot={}, scope_sha256=digest({}), authorized_dealer_ids=[1],
        )
        evidence = await assess_quote(db, engagement, quote)
        assert evidence["validity_stated"] is True
        assert evidence["valid_until"] == "2020-01-01"
        assert "expired" in evidence["reasons"]
        assert "attributable_source_missing" in evidence["reasons"]

    asyncio.run(_scenario(check))
