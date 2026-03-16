import asyncio
from sqlalchemy import select
from packages.db.database import AsyncSessionLocal
from packages.db.models import (
    Buyer, VehicleRequest, Dealer, InventoryUnit, Conversation, Message, Quote, FeeLine,
    FinanceMode, RequestStatus, ConversationChannel, ConversationState, MessageDirection,
    QuoteStatus, FeeLineType
)

async def seed_data():
    async with AsyncSessionLocal() as db:
        # Create Buyer
        buyer = await db.get(Buyer, 1)
        if not buyer:
            buyer = Buyer(id=1, email="demo@buyer.com", legal_name="Demo Buyer")
            db.add(buyer)
            await db.commit()

        # Create Vehicle Request
        req = VehicleRequest(
            buyer_id=buyer.id,
            make="Toyota",
            model="4Runner",
            trim="TRD Pro",
            year_range="2024",
            drivetrain="4WD",
            msrp_cap=56000.0,
            target_otd=55000.0,
            finance_mode=FinanceMode.CASH,
            radius_miles=50,
            status=RequestStatus.NEGOTIATING if hasattr(RequestStatus, "NEGOTIATING") else RequestStatus.AWAITING_RESPONSE
        )
        db.add(req)
        await db.commit()
        await db.refresh(req)

        # Create Dealer
        dealer = Dealer(
            rooftop_name="City Toyota",
            group_name="City Auto Group",
            state="TX",
            city="Austin",
            franchise_brand="Toyota",
            primary_domain="citytoyota.com",
            response_score=0.95
        )
        db.add(dealer)
        await db.commit()
        await db.refresh(dealer)

        # Create Inventory Unit
        unit = InventoryUnit(
            dealer_id=dealer.id,
            vin="4T1B11HTXLU509XXX",
            stock_number="CT-9901",
            msrp=54900.0,
            advertised_price=54900.0,
            listing_url="https://citytoyota.com/inventory/1"
        )
        db.add(unit)
        await db.commit()
        await db.refresh(unit)

        # Create Conversation
        conv = Conversation(
            buyer_id=buyer.id,
            dealer_id=dealer.id,
            vehicle_request_id=req.id,
            channel=ConversationChannel.EMAIL,
            state=ConversationState.AWAITING_BUYER
        )
        db.add(conv)
        await db.commit()
        await db.refresh(conv)

        # Create Messages
        msg1 = Message(
            conversation_id=conv.id,
            direction=MessageDirection.OUTBOUND,
            channel=ConversationChannel.EMAIL,
            subject="Looking for 4Runner TRD Pro Out-The-Door quote",
            body_text="Hi, I'm ready to buy a 2024 TRD Pro this week. Please send me your best cash out-the-door price. No forced addons."
        )
        db.add(msg1)
        await db.commit()
        await db.refresh(msg1)

        msg2 = Message(
            conversation_id=conv.id,
            direction=MessageDirection.INBOUND,
            channel=ConversationChannel.EMAIL,
            subject="Re: Looking for 4Runner TRD Pro Out-The-Door quote",
            body_text="Thanks for reaching out! We have one left. MSRP is $54,900. With our standard protection package ($899) and taxes/fees, you are looking at $59,120 OTD. Let me know if you want to put a deposit down."
        )
        db.add(msg2)
        await db.commit()
        await db.refresh(msg2)

        # Create Quote
        quote = Quote(
            conversation_id=conv.id,
            dealer_id=dealer.id,
            inventory_unit_id=unit.id,
            source_message_id=msg2.id,
            vehicle_price=54900.0,
            dealer_discount=0.0,
            manufacturer_incentives=0.0,
            dealer_addons_total=899.0,
            doc_fee=150.0,
            tax=3086.0,
            registration=85.0,
            other_fees_total=0.0,
            out_the_door_total=59120.0,
            comparable_score=54900.0,
            parse_confidence=0.98,
            status=QuoteStatus.VERIFIED
        )
        db.add(quote)
        await db.commit()
        await db.refresh(quote)

        # Add Fee Lines
        fees = [
            FeeLine(quote_id=quote.id, line_type=FeeLineType.ADDON, label="Protection Package", amount=899.0, is_mandatory=True, is_suspicious=True),
            FeeLine(quote_id=quote.id, line_type=FeeLineType.DOC, label="Doc Fee", amount=150.0, is_mandatory=True, is_suspicious=False),
            FeeLine(quote_id=quote.id, line_type=FeeLineType.TAX, label="Sales Tax", amount=3086.0, is_mandatory=True, is_suspicious=False),
            FeeLine(quote_id=quote.id, line_type=FeeLineType.REGISTRATION, label="Registration", amount=85.0, is_mandatory=True, is_suspicious=False),
        ]
        for f in fees:
            db.add(f)
        await db.commit()
        
        from packages.db.models import ApprovalGate, GateType, GateStatus
        gate = ApprovalGate(
            buyer_id=buyer.id,
            conversation_id=conv.id,
            gate_type=GateType.IDENTITY_RELEASE,
            summary="City Toyota requires your identity released to proceed with the draft counter-offer.",
            status=GateStatus.PENDING
        )
        db.add(gate)
        await db.commit()

        print(f"✅ Successfully seeded database. VehicleRequest ID: {req.id}")

if __name__ == "__main__":
    asyncio.run(seed_data())
