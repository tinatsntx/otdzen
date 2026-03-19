import asyncio
from datetime import datetime

from sqlalchemy import select

from packages.core.enums import (
    ConversationChannel,
    ConversationState,
    FeeLineType,
    FinanceMode,
    GateStatus,
    GateType,
    MessageDirection,
    QuoteStatus,
    RequestStatus,
)
from packages.db.database import AsyncSessionLocal
from packages.db.models import (
    ApprovalGate,
    Artifact,
    Conversation,
    Dealer,
    EmailDeliveryEvent,
    FeeLine,
    Message,
    MessageAttachment,
    Quote,
    VehicleRequest,
    Buyer,
)
from services.ingest.artifacts import prepare_artifact


async def seed_data() -> None:
    async with AsyncSessionLocal() as db:
        existing_request = await db.execute(select(VehicleRequest).where(VehicleRequest.id == 1))
        if existing_request.scalar_one_or_none() is not None:
            return

        buyer = Buyer(
            id=1,
            email="demo@buyer.com",
            legal_name="Demo Buyer",
            home_state="TX",
            active=True,
            subscription_tier="pro",
        )
        dealer = Dealer(
            id=1,
            rooftop_name="City Toyota",
            group_name="City Auto Group",
            state="TX",
            city="Austin",
            franchise_brand="Toyota",
            primary_domain="citytoyota.com",
            contact_name="Internet Sales",
            contact_email="sales@citytoyota.com",
            response_score=0.95,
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
            msrp_cap=62000.0,
            target_otd=39800.0,
            finance_mode=FinanceMode.CASH,
            radius_miles=150,
            status=RequestStatus.COUNTER_RECOMMENDED,
            notes="Seeded messaging demo thread",
        )
        conversation = Conversation(
            id=1,
            buyer_id=1,
            dealer_id=1,
            vehicle_request_id=1,
            channel=ConversationChannel.EMAIL,
            state=ConversationState.COUNTERING,
            subject_line="OTD request: 2026 Toyota 4Runner",
            thread_token="request-1-dealer-1",
            external_thread_key="provider-seed-1",
            dealer_email="sales@citytoyota.com",
            disclosure_version="email-v1-2026-03",
            last_message_at=datetime.utcnow(),
        )
        outbound_message = Message(
            id=1,
            conversation_id=1,
            provider="sendgrid",
            provider_message_id="provider-seed-1",
            internet_message_id="seed-outbound-1@reply.otdzen.com",
            direction=MessageDirection.OUTBOUND,
            channel=ConversationChannel.EMAIL,
            subject="OTD request: 2026 Toyota 4Runner",
            body_text=(
                "Hello Internet Sales Team,\n\n"
                "OTDZEN is requesting your best itemized out-the-door quote for a 2026 Toyota 4Runner TRD Pro.\n\n"
                "---\n"
                "This message was sent by OTDZEN Buying Desk, an AI-assisted vehicle buying agent."
            ),
            from_address="quotes@otdzen.com",
            to_address="sales@citytoyota.com",
            delivery_status="delivered",
            parse_status="not_applicable",
            policy_status="allowed",
            sent_at=datetime.utcnow(),
        )
        inbound_message = Message(
            id=2,
            conversation_id=1,
            provider="sendgrid",
            direction=MessageDirection.INBOUND,
            channel=ConversationChannel.EMAIL,
            subject="Re: OTD request: 2026 Toyota 4Runner",
            body_text=(
                "MSRP is $54,900. Selling price is $52,300. Doc fee is $150. Tax is $3,215. "
                "Registration is $85. Optional protection package is $699. OTD is $56,449."
            ),
            from_address="sales@citytoyota.com",
            to_address="dealer+1@reply.otdzen.com",
            internet_message_id="dealer-seed-1@citytoyota.com",
            external_message_id="dealer-seed-1@citytoyota.com",
            in_reply_to="seed-outbound-1@reply.otdzen.com",
            references_raw="seed-outbound-1@reply.otdzen.com",
            delivery_status="received",
            parse_status="parsed",
            policy_status="ingested",
            received_at=datetime.utcnow(),
        )
        quote = Quote(
            id=1,
            conversation_id=1,
            dealer_id=1,
            source_message_id=2,
            vehicle_price=52300.0,
            dealer_discount=2600.0,
            manufacturer_incentives=0.0,
            dealer_addons_total=699.0,
            doc_fee=150.0,
            tax=3215.0,
            registration=85.0,
            other_fees_total=0.0,
            out_the_door_total=56449.0,
            clean_out_the_door_total=55750.0,
            comparable_score=0.91,
            parse_confidence=0.96,
            status=QuoteStatus.VERIFIED,
        )
        db.add_all([buyer, dealer, vehicle_request, conversation, outbound_message, inbound_message, quote])
        await db.flush()

        db.add_all(
            [
                FeeLine(
                    quote_id=1,
                    line_type=FeeLineType.ADDON,
                    label="Protection package",
                    amount=699.0,
                    is_mandatory=False,
                    is_suspicious=True,
                ),
                FeeLine(
                    quote_id=1,
                    line_type=FeeLineType.DOC,
                    label="Doc fee",
                    amount=150.0,
                    is_mandatory=True,
                    is_suspicious=False,
                ),
                FeeLine(
                    quote_id=1,
                    line_type=FeeLineType.TAX,
                    label="Sales tax",
                    amount=3215.0,
                    is_mandatory=True,
                    is_suspicious=False,
                ),
                FeeLine(
                    quote_id=1,
                    line_type=FeeLineType.REGISTRATION,
                    label="Registration",
                    amount=85.0,
                    is_mandatory=True,
                    is_suspicious=False,
                ),
            ]
        )

        prepared_artifact = prepare_artifact(
            filename="city-toyota-quote.txt",
            content_type="text/plain",
            blob_bytes=inbound_message.body_text.encode("utf-8"),
        )
        inbound_artifact = Artifact(
            id=prepared_artifact.artifact_id,
            vehicle_request_id=1,
            conversation_id=1,
            filename=prepared_artifact.filename,
            content_type=prepared_artifact.content_type,
            size_bytes=prepared_artifact.size_bytes,
            sha256=prepared_artifact.sha256,
            extracted_text=prepared_artifact.extracted_text,
            uploaded_by_email="system",
            blob_bytes=prepared_artifact.blob_bytes,
        )
        db.add(inbound_artifact)
        await db.flush()

        db.add(
            MessageAttachment(
                message_id=2,
                artifact_id=inbound_artifact.id,
                filename=inbound_artifact.filename,
                content_type=inbound_artifact.content_type,
                size_bytes=inbound_artifact.size_bytes,
                storage_path=inbound_artifact.id,
                sha256=inbound_artifact.sha256,
            )
        )
        db.add(
            EmailDeliveryEvent(
                message_id=1,
                provider="sendgrid",
                event_type="delivered",
                provider_event_id="evt-seed-1",
                occurred_at=datetime.utcnow(),
                payload_json={"event": "delivered", "message_id": "1"},
            )
        )
        db.add(
            ApprovalGate(
                buyer_id=1,
                conversation_id=1,
                message_id=None,
                gate_type=GateType.IDENTITY_RELEASE,
                summary="Buyer approval required before sending any identity documents.",
                status=GateStatus.PENDING,
            )
        )

        await db.commit()


if __name__ == "__main__":
    asyncio.run(seed_data())
