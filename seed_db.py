import asyncio
from sqlalchemy import select

from packages.core.enums import (
    ActorType,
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
from packages.core.time import utc_now
from packages.db.database import AsyncSessionLocal
from packages.db.models import (
    ApprovalGate,
    Artifact,
    AuditEvent,
    AuthIdentity,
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
            if await db.get(Buyer, 2) is None:
                db.add(
                    Buyer(
                        id=2,
                        email="second@buyer.com",
                        legal_name="Second Demo Buyer",
                        home_state="TX",
                        active=True,
                        subscription_tier="free",
                    )
                )
            if await db.get(VehicleRequest, 3) is None:
                db.add(
                    VehicleRequest(
                        id=3,
                        buyer_id=2,
                        purchase_state="TX",
                        search_city="Dallas",
                        make="Toyota",
                        model="Camry",
                        trim="SE",
                        year_range="2026",
                        drivetrain="FWD",
                        msrp_cap=38000.0,
                        target_otd=36000.0,
                        walk_away_otd=38250.0,
                        finance_mode=FinanceMode.CASH,
                        radius_miles=100,
                        status=RequestStatus.AWAITING_QUOTES,
                        notes="Cross-buyer seed request for local authorization checks.",
                    )
                )
            if await db.get(ApprovalGate, 2) is None:
                db.add(
                    ApprovalGate(
                        id=2,
                        buyer_id=1,
                        vehicle_request_id=1,
                        conversation_id=2,
                        gate_type=GateType.OUTBOUND_MESSAGE,
                        summary="Previously approved safe outbound draft for demo history.",
                        status=GateStatus.APPROVED,
                        decision_reason="Approved in seed data.",
                        resolved_at=utc_now(),
                        decided_at=utc_now(),
                    )
                )
            if await db.get(ApprovalGate, 3) is None:
                db.add(
                    ApprovalGate(
                        id=3,
                        buyer_id=1,
                        vehicle_request_id=2,
                        conversation_id=3,
                        gate_type=GateType.UNSUPPORTED_SAVINGS_CLAIM,
                        summary="Rejected unsupported savings claim in seed data.",
                        status=GateStatus.REJECTED,
                        decision_reason="Rejected in seed data.",
                        resolved_at=utc_now(),
                        decided_at=utc_now(),
                    )
                )
            await db.commit()
            return

        buyer = Buyer(
            id=1,
            email="demo@buyer.com",
            legal_name="Demo Buyer",
            home_state="TX",
            active=True,
            subscription_tier="pro",
        )
        buyer_2 = Buyer(
            id=2,
            email="second@buyer.com",
            legal_name="Second Demo Buyer",
            home_state="TX",
            active=True,
            subscription_tier="free",
        )
        auth_identity = AuthIdentity(
            buyer_id=1,
            provider="oidc",
            issuer="https://dev-issuer.otdzen.local",
            subject="demo-buyer-subject",
            email="demo@buyer.com",
            email_verified=True,
        )
        auth_identity_2 = AuthIdentity(
            buyer_id=2,
            provider="oidc",
            issuer="https://dev-issuer.otdzen.local",
            subject="second-demo-buyer-subject",
            email="second@buyer.com",
            email_verified=True,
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
        dealer_2 = Dealer(
            id=2,
            rooftop_name="Hill Country Toyota",
            group_name="Hill Country Auto",
            state="TX",
            city="San Antonio",
            franchise_brand="Toyota",
            primary_domain="hillcountrytoyota.example",
            contact_name="Internet Desk",
            contact_email="quotes@hillcountrytoyota.example",
            response_score=0.74,
            active=True,
        )
        dealer_3 = Dealer(
            id=3,
            rooftop_name="North Austin Honda",
            group_name="North Austin Auto",
            state="TX",
            city="Austin",
            franchise_brand="Honda",
            primary_domain="northaustinhonda.example",
            contact_name="Sales Desk",
            contact_email="internet@northaustinhonda.example",
            response_score=0.62,
            active=True,
        )
        dealer_4 = Dealer(
            id=4,
            rooftop_name="Dallas Toyota",
            group_name="Dallas Auto",
            state="TX",
            city="Dallas",
            franchise_brand="Toyota",
            primary_domain="dallastoyota.example",
            contact_name="Internet Desk",
            contact_email="quotes@dallastoyota.example",
            response_score=0.68,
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
        second_request = VehicleRequest(
            id=2,
            buyer_id=1,
            purchase_state="TX",
            search_city="Austin",
            make="Honda",
            model="CR-V",
            trim="Sport Touring",
            year_range="2026",
            drivetrain="AWD",
            msrp_cap=43000.0,
            target_otd=41000.0,
            walk_away_otd=43500.0,
            finance_mode=FinanceMode.UNDECIDED,
            radius_miles=125,
            status=RequestStatus.AWAITING_QUOTES,
            notes="Second seeded request for dashboard and approval-center development.",
        )
        third_request = VehicleRequest(
            id=3,
            buyer_id=2,
            purchase_state="TX",
            search_city="Dallas",
            make="Toyota",
            model="Camry",
            trim="SE",
            year_range="2026",
            drivetrain="FWD",
            msrp_cap=38000.0,
            target_otd=36000.0,
            walk_away_otd=38250.0,
            finance_mode=FinanceMode.CASH,
            radius_miles=100,
            status=RequestStatus.AWAITING_QUOTES,
            notes="Cross-buyer seed request for local authorization checks.",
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
            last_message_at=utc_now(),
        )
        conversation_2 = Conversation(
            id=2,
            buyer_id=1,
            dealer_id=2,
            vehicle_request_id=1,
            channel=ConversationChannel.EMAIL,
            state=ConversationState.AWAITING_BUYER,
            subject_line="OTD request: 2026 Toyota 4Runner",
            thread_token="request-1-dealer-2",
            external_thread_key="provider-seed-2",
            dealer_email="quotes@hillcountrytoyota.example",
            disclosure_version="email-v1-2026-03",
            policy_snapshot_json={"seed": True, "delivery": "stub"},
            last_message_at=utc_now(),
        )
        conversation_3 = Conversation(
            id=3,
            buyer_id=1,
            dealer_id=3,
            vehicle_request_id=2,
            channel=ConversationChannel.EMAIL,
            state=ConversationState.DRAFTING,
            subject_line="OTD request: 2026 Honda CR-V",
            thread_token="request-2-dealer-3",
            dealer_email="internet@northaustinhonda.example",
            disclosure_version="email-v1-2026-03",
            policy_snapshot_json={"seed": True, "delivery": "stub"},
            last_message_at=utc_now(),
        )
        conversation_4 = Conversation(
            id=4,
            buyer_id=2,
            dealer_id=4,
            vehicle_request_id=3,
            channel=ConversationChannel.EMAIL,
            state=ConversationState.AWAITING_DEALER,
            subject_line="OTD request: 2026 Toyota Camry",
            thread_token="request-3-dealer-4",
            dealer_email="quotes@dallastoyota.example",
            disclosure_version="email-v1-2026-03",
            policy_snapshot_json={"seed": True, "delivery": "stub"},
            last_message_at=utc_now(),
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
            sent_at=utc_now(),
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
            received_at=utc_now(),
        )
        second_dealer_message = Message(
            id=3,
            conversation_id=2,
            provider="stub",
            direction=MessageDirection.INBOUND,
            channel=ConversationChannel.EMAIL,
            subject="Re: OTD request: 2026 Toyota 4Runner",
            body_text=(
                "Selling price $51,900. Finance rebate $1,000 only if financed through dealer. "
                "Doc fee $225. Tax $3,180. Title and registration $120. OTD $54,425."
            ),
            from_address="quotes@hillcountrytoyota.example",
            to_address="dealer+2@reply.otdzen.com",
            delivery_status="received",
            parse_status="needs_clarification",
            policy_status="ingested",
            received_at=utc_now(),
        )
        draft_message = Message(
            id=4,
            conversation_id=3,
            provider="stub",
            direction=MessageDirection.OUTBOUND,
            channel=ConversationChannel.EMAIL,
            subject="OTD request: 2026 Honda CR-V",
            body_text="Please send an itemized OTD quote. OTDZEN Buying Desk is acting as an authorized automated purchase agent.",
            to_address="internet@northaustinhonda.example",
            delivery_status="draft",
            parse_status="not_applicable",
            policy_status="pending",
            raw_payload={"seed": True, "delivery_adapter": "stub"},
        )
        second_buyer_message = Message(
            id=5,
            conversation_id=4,
            provider="stub",
            direction=MessageDirection.INBOUND,
            channel=ConversationChannel.EMAIL,
            subject="Re: OTD request: 2026 Toyota Camry",
            body_text="Sale price $35,500. Doc fee $225. Tax $2,250. Registration $180. OTD $38,155.",
            from_address="quotes@dallastoyota.example",
            to_address="dealer+4@reply.otdzen.com",
            delivery_status="received",
            parse_status="parsed",
            policy_status="ingested",
            received_at=utc_now(),
        )
        quote = Quote(
            id=1,
            conversation_id=1,
            buyer_id=1,
            vehicle_request_id=1,
            dealer_id=1,
            source_message_id=2,
            source_type="email",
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
            needs_clarification=False,
            raw_parser_output={"seed": True, "source": "email"},
            status=QuoteStatus.VERIFIED,
        )
        quote_2 = Quote(
            id=2,
            conversation_id=2,
            buyer_id=1,
            vehicle_request_id=1,
            dealer_id=2,
            source_message_id=3,
            source_type="email",
            vehicle_price=51900.0,
            dealer_discount=3000.0,
            manufacturer_incentives=1000.0,
            dealer_addons_total=0.0,
            doc_fee=225.0,
            tax=3180.0,
            registration=120.0,
            other_fees_total=0.0,
            out_the_door_total=54425.0,
            clean_out_the_door_total=54425.0,
            comparable_score=0.62,
            parse_confidence=0.58,
            needs_clarification=True,
            clarification_reason="Finance-conditioned rebate needs buyer review before comparing as cash OTD.",
            raw_parser_output={"seed": True, "finance_conditioned_rebate": True},
            status=QuoteStatus.DRAFT,
        )
        quote_3 = Quote(
            id=3,
            conversation_id=4,
            buyer_id=2,
            vehicle_request_id=3,
            dealer_id=4,
            source_message_id=5,
            source_type="email",
            vehicle_price=35500.0,
            dealer_discount=0.0,
            manufacturer_incentives=0.0,
            dealer_addons_total=0.0,
            doc_fee=225.0,
            tax=2250.0,
            registration=180.0,
            other_fees_total=0.0,
            out_the_door_total=38155.0,
            clean_out_the_door_total=38155.0,
            comparable_score=0.88,
            parse_confidence=0.91,
            needs_clarification=False,
            raw_parser_output={"seed": True, "source": "email"},
            status=QuoteStatus.VERIFIED,
        )
        db.add_all(
            [
                buyer,
                buyer_2,
                auth_identity,
                auth_identity_2,
                dealer,
                dealer_2,
                dealer_3,
                dealer_4,
                vehicle_request,
                second_request,
                third_request,
                conversation,
                conversation_2,
                conversation_3,
                conversation_4,
                outbound_message,
                inbound_message,
                second_dealer_message,
                draft_message,
                second_buyer_message,
                quote,
                quote_2,
                quote_3,
            ]
        )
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
                FeeLine(
                    quote_id=2,
                    line_type=FeeLineType.FINANCE_CONDITION,
                    label="Finance rebate only if financed through dealer",
                    amount=1000.0,
                    is_mandatory=False,
                    is_suspicious=True,
                    needs_clarification=True,
                    raw_text="Finance rebate $1,000 only if financed through dealer.",
                ),
                FeeLine(
                    quote_id=2,
                    line_type=FeeLineType.DOC,
                    label="Doc fee",
                    amount=225.0,
                    is_mandatory=True,
                    is_suspicious=False,
                ),
                FeeLine(
                    quote_id=3,
                    line_type=FeeLineType.DOC,
                    label="Doc fee",
                    amount=225.0,
                    is_mandatory=True,
                    is_suspicious=False,
                ),
                FeeLine(
                    quote_id=3,
                    line_type=FeeLineType.TAX,
                    label="Tax",
                    amount=2250.0,
                    is_mandatory=True,
                    is_suspicious=False,
                ),
                FeeLine(
                    quote_id=3,
                    line_type=FeeLineType.REGISTRATION,
                    label="Registration",
                    amount=180.0,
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
            buyer_id=1,
            vehicle_request_id=1,
            conversation_id=1,
            filename=prepared_artifact.filename,
            content_type=prepared_artifact.content_type,
            size_bytes=prepared_artifact.size_bytes,
            sha256=prepared_artifact.sha256,
            extracted_text=prepared_artifact.extracted_text,
            uploaded_by_email="system",
            storage_key=prepared_artifact.artifact_id,
            artifact_type="quote_text",
            status="parsed",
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
                occurred_at=utc_now(),
                payload_json={"event": "delivered", "message_id": "1"},
            )
        )
        db.add(
            ApprovalGate(
                id=1,
                buyer_id=1,
                vehicle_request_id=1,
                conversation_id=1,
                message_id=None,
                gate_type=GateType.IDENTITY_RELEASE,
                summary="Buyer approval required before sending any identity documents.",
                status=GateStatus.PENDING,
            )
        )
        db.add(
            ApprovalGate(
                id=2,
                buyer_id=1,
                vehicle_request_id=1,
                conversation_id=2,
                gate_type=GateType.OUTBOUND_MESSAGE,
                summary="Previously approved safe outbound draft for demo history.",
                status=GateStatus.APPROVED,
                decision_reason="Approved in seed data.",
                resolved_at=utc_now(),
                decided_at=utc_now(),
            )
        )
        db.add(
            ApprovalGate(
                id=3,
                buyer_id=1,
                vehicle_request_id=2,
                conversation_id=3,
                gate_type=GateType.UNSUPPORTED_SAVINGS_CLAIM,
                summary="Rejected unsupported savings claim in seed data.",
                status=GateStatus.REJECTED,
                decision_reason="Rejected in seed data.",
                resolved_at=utc_now(),
                decided_at=utc_now(),
            )
        )
        db.add(
            AuditEvent(
                actor_type=ActorType.SYSTEM,
                actor_id="seed",
                buyer_id=1,
                event_type="quote_parsed",
                entity_type="quote",
                entity_id="1",
                payload_json={"seed": True, "vehicle_request_id": 1, "suspicious_fee": "Protection package"},
            )
        )
        db.add(
            AuditEvent(
                actor_type=ActorType.SYSTEM,
                actor_id="seed",
                buyer_id=2,
                event_type="vehicle_request_created",
                entity_type="vehicle_request",
                entity_id="3",
                payload_json={"seed": True, "buyer_id": 2},
            )
        )

        await db.commit()


if __name__ == "__main__":
    asyncio.run(seed_data())
