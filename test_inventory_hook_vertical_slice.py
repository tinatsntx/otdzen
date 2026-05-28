import asyncio
import json
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from packages.core.enums import FinanceMode, RequestStatus
from packages.db.database import Base, get_db
from packages.db.models import Buyer, Conversation, Dealer, InventoryUnit, Message, OutreachHook, VehicleRequest
from services.api.main import app
from services.inventory.sourcing import DealerVdpExtractor, NhtsaVpicClient, score_inventory_confidence
from services.policy.middleware import policy_service
from services.pricing.market_gap import market_gap_confidence


FIXTURE_DIR = Path(__file__).parent / "tests" / "fixtures" / "inventory"


def test_vpic_client_accepts_valid_vin_and_rejects_malformed_vin():
    client = NhtsaVpicClient()

    valid = client.validate_vin("1GCPACED4TZ302500")
    malformed = client.validate_vin("NOT-A-VIN")

    assert valid.valid is True
    assert valid.vin == "1GCPACED4TZ302500"
    assert malformed.valid is False
    assert "vin_must_be_17_characters" in malformed.reasons


def test_dealer_vdp_extractor_captures_stock_price_doc_fee_and_disclaimer():
    html = (FIXTURE_DIR / "dealer_vdp_chevy_silverado_high_confidence.html").read_text()
    extracted = DealerVdpExtractor().extract_from_html(html)

    assert extracted.vin == "1GCPACED4TZ302500"
    assert extracted.stock_number == "TZ302500"
    assert extracted.year == 2026
    assert extracted.make == "Chevrolet"
    assert extracted.model == "Silverado 1500"
    assert extracted.trim == "LT"
    assert extracted.msrp == 56190
    assert extracted.advertised_price == 52440
    assert extracted.doc_fee == 225
    assert extracted.condition == "new"
    assert extracted.contact_form_present is True
    assert "subject to change" in (extracted.disclaimer_text or "").lower()


def test_dealer_vdp_extractor_flags_conflicting_stock_numbers():
    html = (FIXTURE_DIR / "dealer_vdp_conflicting_stock_numbers.html").read_text()
    extracted = DealerVdpExtractor().extract_from_html(html)

    assert extracted.stock_number == "TZ302500"
    assert "ALT-302500" in extracted.stock_number_candidates
    assert "conflicting_stock_numbers" in extracted.conflict_flags


def test_inventory_confidence_drops_on_conflict_and_stale_snapshot():
    high = score_inventory_confidence(
        vin_valid=True,
        stock_number="TZ302500",
        dealer_domain_match=True,
        advertised_price=52440,
        msrp=56190,
        freshness_hours=4,
        condition="new",
        structured_source=True,
        conflict_flags=[],
    )
    stale_conflicted = score_inventory_confidence(
        vin_valid=True,
        stock_number="TZ302500",
        dealer_domain_match=True,
        advertised_price=52440,
        msrp=56190,
        freshness_hours=72,
        condition="new",
        structured_source=True,
        conflict_flags=["conflicting_stock_numbers"],
    )

    assert high >= 0.8
    assert stale_conflicted < high
    assert stale_conflicted < 0.8


def test_market_gap_confidence_blocks_small_or_stale_comparable_sets():
    assert (
        market_gap_confidence(
            comparable_count=4,
            dealer_count=3,
            max_freshness_hours=6,
            trim_complete=True,
            prices_complete=True,
        )
        == 0
    )
    assert (
        market_gap_confidence(
            comparable_count=5,
            dealer_count=2,
            max_freshness_hours=6,
            trim_complete=True,
            prices_complete=True,
        )
        == 0
    )
    assert (
        market_gap_confidence(
            comparable_count=5,
            dealer_count=3,
            max_freshness_hours=72,
            trim_complete=True,
            prices_complete=True,
        )
        == 0
    )
    assert (
        market_gap_confidence(
            comparable_count=5,
            dealer_count=3,
            max_freshness_hours=6,
            trim_complete=True,
            prices_complete=True,
        )
        >= 0.8
    )


def test_inventory_policy_blocks_search_snippets_and_accusatory_language():
    async def scenario():
        search_snippet_decision = await policy_service.evaluate_inventory_outreach_hook(
            subject="Stock #123",
            body="OTDZEN Buying Desk found this listing.",
            claim_level="stock_vin",
            source_type="search_snippet",
            source_terms_status="unknown",
            source_robots_status="unknown",
            freshness_hours=2,
            buyer_authorized=True,
        )
        accusation_decision = await policy_service.evaluate_inventory_outreach_hook(
            subject="Stock #123",
            body="OTDZEN Buying Desk says your price is deceptive and an FTC violation.",
            claim_level="stock_vin_price",
            source_type="licensed_api",
            source_terms_status="approved",
            source_robots_status="not_applicable",
            freshness_hours=2,
            buyer_authorized=True,
        )

        assert search_snippet_decision.allowed is False
        assert "search_snippet_only_claim_blocked" in search_snippet_decision.reasons
        assert accusation_decision.allowed is False
        assert "no_dealer_deception_accusation" in accusation_decision.reasons

    asyncio.run(scenario())


def test_inventory_hook_api_vertical_slice(monkeypatch):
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
                buyer = Buyer(id=1, email="buyer@example.com", legal_name="Buyer", home_state="TX", active=True)
                dealer = Dealer(
                    id=1,
                    rooftop_name="Classic Chevrolet",
                    group_name="Classic Auto",
                    state="TX",
                    city="Grapevine",
                    franchise_brand="Chevrolet",
                    primary_domain="classicchevrolet.example",
                    contact_email="internet@classicchevrolet.example",
                    response_score=0.9,
                    active=True,
                )
                outside_radius_dealer = Dealer(
                    id=2,
                    rooftop_name="Houston Chevrolet",
                    group_name="Houston Auto",
                    state="TX",
                    city="Houston",
                    franchise_brand="Chevrolet",
                    primary_domain="houstonchevrolet.example",
                    contact_email="internet@houstonchevrolet.example",
                    response_score=0.8,
                    active=True,
                )
                request = VehicleRequest(
                    id=1,
                    buyer_id=1,
                    purchase_state="TX",
                    search_city="Dallas",
                    make="Chevrolet",
                    model="Silverado 1500",
                    trim="LT",
                    year_range="2026",
                    drivetrain="RWD",
                    msrp_cap=57000,
                    target_otd=54000,
                    finance_mode=FinanceMode.CASH,
                    radius_miles=50,
                    status=RequestStatus.SOURCING,
                )
                unit = InventoryUnit(
                    dealer_id=1,
                    year_range="2026",
                    make="Chevrolet",
                    model="Silverado 1500",
                    trim="LT",
                    drivetrain="RWD",
                    vin="1GCPACED4TZ302500",
                    stock_number="TZ302500",
                    msrp=56190,
                    advertised_price=52440,
                    listing_url="https://classicchevrolet.example/new/Chevrolet/2026-Chevrolet-Silverado-1500-TZ302500",
                    availability_status="in_stock",
                    source="marketcheck_seed",
                )
                outside_radius_unit = InventoryUnit(
                    dealer_id=2,
                    year_range="2026",
                    make="Chevrolet",
                    model="Silverado 1500",
                    trim="LT",
                    drivetrain="RWD",
                    vin="1GCPACED4TZ302501",
                    stock_number="HTX302501",
                    msrp=55890,
                    advertised_price=51990,
                    listing_url="https://houstonchevrolet.example/new/Chevrolet/2026-Chevrolet-Silverado-1500-HTX302501",
                    availability_status="in_stock",
                    source="marketcheck_seed",
                )
                session.add_all([buyer, dealer, outside_radius_dealer, request, unit, outside_radius_unit])
                await session.commit()

            app.dependency_overrides[get_db] = override_db
            monkeypatch.setenv("OTDZEN_API_INTERNAL_KEY", "topsecret")
            client = TestClient(app, base_url="https://api.otdzen.app")
            headers = {
                "x-otdzen-internal-key": "topsecret",
                "x-otdzen-buyer-id": "1",
                "x-otdzen-buyer-email": "buyer@example.com",
                "x-otdzen-buyer-name": "Buyer",
            }

            sourcing_response = client.post(
                "/api/vehicle-requests/1/sourcing-jobs",
                headers=headers,
                json={"radius_miles": 50, "sources": ["licensed_api"], "max_candidates": 25, "new_only": True},
            )
            assert sourcing_response.status_code == 200
            assert sourcing_response.json()["created_snapshots"] == 1

            candidates_response = client.get("/api/vehicle-requests/1/inventory-candidates", headers=headers)
            assert candidates_response.status_code == 200
            candidates = candidates_response.json()
            assert len(candidates) == 1
            assert candidates[0]["dealer"]["id"] == 1
            assert candidates[0]["can_use_for_outreach"] is True
            assert candidates[0]["source_badge"] == "licensed API"
            snapshot_id = candidates[0]["inventory_snapshot_id"]

            comparables = json.loads((FIXTURE_DIR / "market_comparables_valid.json").read_text())
            comparable_response = client.post(
                f"/api/inventory-snapshots/{snapshot_id}/market-comparables",
                headers=headers,
                json={"radius_miles": 50, "comparables": comparables},
            )
            assert comparable_response.status_code == 200
            comparable_payload = comparable_response.json()
            assert comparable_payload["allowed_claim_level"] == "market_gap"

            hook_response = client.post(
                "/api/conversations/bootstrap-with-inventory-hook",
                headers=headers,
                json={
                    "vehicle_request_id": 1,
                    "dealer_id": 1,
                    "inventory_snapshot_id": snapshot_id,
                    "market_comparable_set_id": comparable_payload["market_comparable_set_id"],
                    "preferred_hook_type": "market_gap",
                    "create_conversation": True,
                },
            )
            assert hook_response.status_code == 200
            hook_payload = hook_response.json()
            assert hook_payload["policy_status"] == "approved"
            assert hook_payload["conversation_id"] == 1
            assert hook_payload["message_id"] == 1
            assert "Authorized automated purchase agent" in hook_payload["body_text"]

            expected_market = (FIXTURE_DIR / "outreach_hook_expected_market_gap.txt").read_text()
            expected_subject, expected_body_snippet = expected_market.strip().split("\n\n", 1)
            assert hook_payload["subject"] == expected_subject
            assert expected_body_snippet in hook_payload["body_text"]

            async with session_factory() as session:
                conversations = (await session.execute(select(Conversation))).scalars().all()
                messages = (await session.execute(select(Message))).scalars().all()
                hooks = (await session.execute(select(OutreachHook))).scalars().all()

                assert len(conversations) == 1
                assert len(messages) == 1
                assert len(hooks) == 1
                assert messages[0].raw_payload["inventory_snapshot_id"] == snapshot_id
        finally:
            app.dependency_overrides.clear()
            await engine.dispose()

    asyncio.run(scenario())
