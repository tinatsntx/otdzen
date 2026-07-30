import asyncio
from sqlalchemy import select

from packages.core.enums import (
    ActorType,
    ClosingAuditStatus,
    ClosingDocumentType,
    ClosingDriftSeverity,
    ClosingDriftType,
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
from packages.core.us_states import US_STATE_CODES
from packages.db.database import AsyncSessionLocal
from packages.db.models import (
    ApprovalGate,
    Artifact,
    AuditEvent,
    AutopilotActivationRequest,
    AutopilotLaunchEligibilityRule,
    AuthIdentity,
    Conversation,
    Dealer,
    EmailDeliveryEvent,
    FeeLine,
    InventoryUnit,
    Message,
    MessageAttachment,
    ProductEvent,
    ZenGuideActionDraft,
    ZenGuideContextSnapshot,
    ZenGuideInsightCard,
    ZenGuideMessage,
    ZenGuideRecommendation,
    ZenGuideSession,
    Quote,
    VehicleRequest,
    Buyer,
    ClosingAudit,
    ClosingDriftItem,
)
from services.ingest.artifacts import prepare_artifact
from services.policy.launch_eligibility import AUTOPILOT_LIVE_DISCLOSURE_VERSION


DEFAULT_AUTOPILOT_LAUNCH_ELIGIBILITY_RULES = [
    {
        "id": 1,
        "state_code": "TX",
        "channel": "email_draft_review",
        "status": "eligible",
        "disclosure_version": "email-v1",
        "reason": "Email draft review is eligible for staged operator review in Texas.",
        "source": "seed",
    },
    {
        "id": 4,
        "state_code": "TX",
        "channel": "sms",
        "status": "review_required",
        "disclosure_version": "sms-v1",
        "reason": "SMS outreach requires opt-in evidence and a later policy-gated launch implementation.",
        "source": "seed",
    },
    {
        "id": 5,
        "state_code": "TX",
        "channel": "voice",
        "status": "review_required",
        "disclosure_version": "voice-v1",
        "reason": "Voice is not eligible for autonomous Autopilot outreach.",
        "source": "seed",
    },
]

DEFAULT_AUTOPILOT_LIVE_ELIGIBILITY_RULES = [
    {
        "state_code": state_code,
        "channel": channel,
        "status": "eligible",
        "disclosure_version": AUTOPILOT_LIVE_DISCLOSURE_VERSION,
        "reason": (
            f"{channel.title()} outreach is eligible for policy-checked Autopilot "
            f"execution in {state_code} with the current disclosure."
        ),
        "source": "seed",
    }
    for state_code in sorted(US_STATE_CODES)
    for channel in ("email", "webform")
]


async def seed_autopilot_launch_eligibility_rules(db) -> None:
    now = utc_now()
    stale_live_seed_result = await db.execute(
        select(AutopilotLaunchEligibilityRule).where(
            AutopilotLaunchEligibilityRule.source == "seed",
            AutopilotLaunchEligibilityRule.state_code == "TX",
            AutopilotLaunchEligibilityRule.channel.in_(("email", "webform")),
            AutopilotLaunchEligibilityRule.active.is_(True),
            AutopilotLaunchEligibilityRule.disclosure_version.in_(("email-v1", "webform-v1")),
        )
    )
    for stale_rule in stale_live_seed_result.scalars().all():
        stale_rule.active = False
        stale_rule.effective_to = stale_rule.effective_to or now
        stale_rule.updated_at = now

    for values in DEFAULT_AUTOPILOT_LAUNCH_ELIGIBILITY_RULES:
        existing = await db.get(AutopilotLaunchEligibilityRule, values["id"])
        if existing is not None:
            continue
        db.add(
            AutopilotLaunchEligibilityRule(
                **values,
                active=True,
                effective_from=now,
                metadata_json={"seed": True, "no_outbound": True},
            )
        )
    for values in DEFAULT_AUTOPILOT_LIVE_ELIGIBILITY_RULES:
        existing_result = await db.execute(
            select(AutopilotLaunchEligibilityRule.id).where(
                AutopilotLaunchEligibilityRule.state_code == values["state_code"],
                AutopilotLaunchEligibilityRule.channel == values["channel"],
                AutopilotLaunchEligibilityRule.disclosure_version == values["disclosure_version"],
                AutopilotLaunchEligibilityRule.active.is_(True),
            )
        )
        if existing_result.scalars().first() is not None:
            continue
        db.add(
            AutopilotLaunchEligibilityRule(
                **values,
                active=True,
                effective_from=now,
                metadata_json={
                    "seed": True,
                    "policy_checked_execution_only": True,
                },
            )
        )


async def seed_closing_audit_data(db) -> None:
    if await db.get(ClosingAudit, 1) is not None:
        return

    request = await db.get(VehicleRequest, 1)
    quote = await db.get(Quote, 1)
    if request is None or quote is None:
        return

    clean_text = "Buyer's order total due on delivery $55,750. Doc fee $150. Tax $3,215. Registration $85."
    clean_artifact_data = prepare_artifact(
        filename="clean-buyers-order.txt",
        content_type="text/plain",
        blob_bytes=clean_text.encode("utf-8"),
    )
    clean_artifact = Artifact(
        id=clean_artifact_data.artifact_id,
        buyer_id=1,
        vehicle_request_id=1,
        conversation_id=1,
        filename=clean_artifact_data.filename,
        content_type=clean_artifact_data.content_type,
        size_bytes=clean_artifact_data.size_bytes,
        sha256=clean_artifact_data.sha256,
        extracted_text=clean_artifact_data.extracted_text,
        uploaded_by_email="seed",
        storage_key=clean_artifact_data.artifact_id,
        artifact_type="quote_text",
        status="parsed",
        blob_bytes=clean_artifact_data.blob_bytes,
    )
    db.add(clean_artifact)
    await db.flush()

    clean_audit = ClosingAudit(
        id=1,
        buyer_id=1,
        vehicle_request_id=1,
        quote_id=1,
        conversation_id=1,
        upload_artifact_id=clean_artifact.id,
        document_type=ClosingDocumentType.BUYERS_ORDER,
        status=ClosingAuditStatus.CLEAR,
        expected_total_otd=quote.clean_out_the_door_total,
        detected_total_due=55750.0,
        detected_cash_due=55750.0,
        detected_doc_fee=150.0,
        detected_tax=3215.0,
        detected_title_registration=85.0,
        material_drift=False,
        drift_summary="No material closing drift was detected in the uploaded paperwork.",
        confidence_score=0.9,
        needs_buyer_review=False,
        raw_parser_output={"seed": True, "recommended_action": "Keep the paperwork attached to the request record."},
    )
    db.add(clean_audit)

    drift_text = (
        "Final buyer worksheet total due on delivery $57,250. Paint protection package $1,500. "
        "Signature required to accept this purchase order."
    )
    drift_artifact_data = prepare_artifact(
        filename="drift-buyers-order.txt",
        content_type="text/plain",
        blob_bytes=drift_text.encode("utf-8"),
    )
    drift_artifact = Artifact(
        id=drift_artifact_data.artifact_id,
        buyer_id=1,
        vehicle_request_id=1,
        conversation_id=1,
        filename=drift_artifact_data.filename,
        content_type=drift_artifact_data.content_type,
        size_bytes=drift_artifact_data.size_bytes,
        sha256=drift_artifact_data.sha256,
        extracted_text=drift_artifact_data.extracted_text,
        uploaded_by_email="seed",
        storage_key=drift_artifact_data.artifact_id,
        artifact_type="quote_text",
        status="parsed",
        blob_bytes=drift_artifact_data.blob_bytes,
    )
    db.add(drift_artifact)
    await db.flush()

    if await db.get(ApprovalGate, 4) is None:
        db.add(
            ApprovalGate(
                id=4,
                buyer_id=1,
                vehicle_request_id=1,
                conversation_id=1,
                gate_type=GateType.CONTRACT,
                summary="Closing paperwork drift detected before signature.",
                status=GateStatus.PENDING,
                metadata_json={"seed": True, "closing_audit_id": 2},
            )
        )
        await db.flush()

    drift_audit = ClosingAudit(
        id=2,
        buyer_id=1,
        vehicle_request_id=1,
        quote_id=1,
        conversation_id=1,
        upload_artifact_id=drift_artifact.id,
        document_type=ClosingDocumentType.BUYERS_ORDER,
        status=ClosingAuditStatus.DRIFT_DETECTED,
        expected_total_otd=quote.clean_out_the_door_total,
        detected_total_due=57250.0,
        detected_cash_due=57250.0,
        detected_add_ons_total=1500.0,
        material_drift=True,
        drift_summary="2 closing issues detected before signature.",
        confidence_score=0.82,
        needs_buyer_review=True,
        raw_parser_output={
            "seed": True,
            "recommended_action": "Do not sign yet. Require the dealer to correct or explain the change in writing.",
        },
    )
    db.add(drift_audit)
    await db.flush()
    db.add_all(
        [
            ClosingDriftItem(
                closing_audit_id=2,
                drift_type=ClosingDriftType.TOTAL_DUE_CHANGED,
                label="Closing total drift",
                explanation="The closing paperwork total does not match the written OTD baseline.",
                expected_amount=quote.clean_out_the_door_total,
                detected_amount=57250.0,
                delta_amount=1500.0,
                expected_value="$55,750.00",
                observed_value="$57,250.00",
                delta_value="$1,500.00",
                severity=ClosingDriftSeverity.CRITICAL,
                requires_approval=True,
                approval_gate_id=4,
                evidence_text="Final buyer worksheet total due on delivery $57,250.",
            ),
            ClosingDriftItem(
                closing_audit_id=2,
                drift_type=ClosingDriftType.ADD_ON_REINSERTED,
                label="Dealer add-ons present at close",
                explanation="The closing paperwork includes dealer-controlled add-ons that should be explicitly approved.",
                detected_amount=1500.0,
                observed_value="$1,500.00",
                severity=ClosingDriftSeverity.CRITICAL,
                requires_approval=True,
                approval_gate_id=4,
                evidence_text="Paint protection package $1,500.",
            ),
        ]
    )
    db.add(
        AuditEvent(
            actor_type=ActorType.SYSTEM,
            actor_id="seed",
            buyer_id=1,
            event_type="closing_audit.drift_detected",
            entity_type="closing_audit",
            entity_id="2",
            payload_json={"seed": True, "approval_gate_id": 4, "drift_item_count": 2},
        )
    )


async def seed_zenguide_demo_data(db) -> None:
    request = await db.get(VehicleRequest, 1)
    buyer = await db.get(Buyer, 1)
    if request is None or buyer is None or request.buyer_id != 1:
        await _seed_zenguide_rav4_demo(db)
        return

    if await db.get(Dealer, 1) is None:
        db.add(
            Dealer(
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
        )
    if await db.get(Dealer, 2) is None:
        db.add(
            Dealer(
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
        )
    if await db.get(Conversation, 1) is None:
        db.add(
            Conversation(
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
        )
    if await db.get(Conversation, 2) is None:
        db.add(
            Conversation(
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
        )
    if await db.get(Message, 2) is None:
        db.add(
            Message(
                id=2,
                conversation_id=1,
                provider="stub",
                direction=MessageDirection.INBOUND,
                channel=ConversationChannel.EMAIL,
                subject="Re: OTD request: 2026 Toyota 4Runner",
                body_text=(
                    "MSRP is $54,900. Selling price is $52,300. Doc fee is $150. Tax is $3,215. "
                    "Registration is $85. Optional protection package is $699. OTD is $56,449."
                ),
                from_address="sales@citytoyota.com",
                to_address="dealer+1@reply.otdzen.com",
                delivery_status="received",
                parse_status="parsed",
                policy_status="ingested",
                received_at=utc_now(),
            )
        )
    if await db.get(Message, 3) is None:
        db.add(
            Message(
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
        )
    if await db.get(Quote, 1) is None:
        db.add(
            Quote(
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
        )
    if await db.get(Quote, 2) is None:
        db.add(
            Quote(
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
        )
    await db.flush()
    existing_fee_labels = {
        (fee.quote_id, fee.label)
        for fee in (
            await db.execute(select(FeeLine).where(FeeLine.quote_id.in_([1, 2])))
        ).scalars().all()
    }
    base_fee_lines = [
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
    ]
    db.add_all([fee for fee in base_fee_lines if (fee.quote_id, fee.label) not in existing_fee_labels])

    if await db.get(Dealer, 5) is None:
        db.add(
            Dealer(
                id=5,
                rooftop_name="Lone Star Toyota",
                group_name="Lone Star Auto",
                state="TX",
                city="Round Rock",
                franchise_brand="Toyota",
                primary_domain="lonestartoyota.example",
                contact_name="Internet Quote Desk",
                contact_email="quotes@lonestartoyota.example",
                response_score=0.88,
                active=True,
            )
        )
    if await db.get(Conversation, 5) is None:
        db.add(
            Conversation(
                id=5,
                buyer_id=1,
                dealer_id=5,
                vehicle_request_id=1,
                channel=ConversationChannel.EMAIL,
                state=ConversationState.AWAITING_BUYER,
                subject_line="OTD request: 2026 Toyota 4Runner",
                thread_token="request-1-dealer-5",
                external_thread_key="provider-seed-5",
                dealer_email="quotes@lonestartoyota.example",
                disclosure_version="email-v1-2026-03",
                policy_snapshot_json={"seed": True, "delivery": "stub"},
                last_message_at=utc_now(),
            )
        )
    if await db.get(Message, 6) is None:
        db.add(
            Message(
                id=6,
                conversation_id=5,
                buyer_id=1,
                provider="stub",
                direction=MessageDirection.INBOUND,
                channel=ConversationChannel.EMAIL,
                subject="Re: OTD request: 2026 Toyota 4Runner",
                body_text=(
                    "Selling price $51,750. Dealer discount $3,150. Doc fee $150. "
                    "Tax $3,180. Title and registration $90. OTD $55,170. VIN JTENU5JR0R6000001."
                ),
                from_address="quotes@lonestartoyota.example",
                to_address="dealer+5@reply.otdzen.com",
                delivery_status="received",
                parse_status="parsed",
                policy_status="ingested",
                received_at=utc_now(),
            )
        )
    if await db.get(Quote, 4) is None:
        db.add(
            Quote(
                id=4,
                conversation_id=5,
                buyer_id=1,
                vehicle_request_id=1,
                dealer_id=5,
                source_message_id=6,
                source_type="email",
                vehicle_price=51750.0,
                dealer_discount=3150.0,
                manufacturer_incentives=0.0,
                dealer_addons_total=0.0,
                doc_fee=150.0,
                tax=3180.0,
                registration=90.0,
                other_fees_total=0.0,
                out_the_door_total=55170.0,
                clean_out_the_door_total=55170.0,
                comparability_status="comparable",
                non_comparable_reason_codes_json=[],
                comparable_score=0.95,
                parse_confidence=0.94,
                needs_clarification=False,
                raw_parser_output={"seed": True, "source": "email", "vin": "JTENU5JR0R6000001"},
                status=QuoteStatus.VERIFIED,
            )
        )
        await db.flush()
        db.add_all(
            [
                FeeLine(
                    quote_id=4,
                    line_type=FeeLineType.DOC,
                    label="Doc fee",
                    amount=150.0,
                    is_mandatory=True,
                    is_suspicious=False,
                ),
                FeeLine(
                    quote_id=4,
                    line_type=FeeLineType.TAX,
                    label="Sales tax",
                    amount=3180.0,
                    is_mandatory=True,
                    is_suspicious=False,
                ),
                FeeLine(
                    quote_id=4,
                    line_type=FeeLineType.REGISTRATION,
                    label="Title and registration",
                    amount=90.0,
                    is_mandatory=True,
                    is_suspicious=False,
                ),
            ]
        )

    if await db.get(ApprovalGate, 5) is None:
        db.add(
            ApprovalGate(
                id=5,
                buyer_id=1,
                vehicle_request_id=1,
                conversation_id=5,
                gate_type=GateType.DEPOSIT,
                summary="Buyer approval required before any dealer deposit or vehicle hold.",
                status=GateStatus.PENDING,
                metadata_json={
                    "seed": True,
                    "source": "zenguide_demo",
                    "why": "Deposits and payment holds involve money and require explicit buyer approval.",
                    "what_happens_if_approved": "OTDZEN may prepare the approved deposit step, still subject to policy checks.",
                    "what_happens_if_rejected": "No deposit or hold will be authorized.",
                },
            )
        )

    existing_session = (
        await db.execute(
            select(ZenGuideSession).where(
                ZenGuideSession.buyer_id == 1,
                ZenGuideSession.context_type == "quote",
                ZenGuideSession.context_id == "1",
            )
        )
    ).scalar_one_or_none()
    if existing_session is None:
        existing_session = ZenGuideSession(
            buyer_id=1,
            context_type="quote",
            context_id="1",
            status="active",
        )
        db.add(existing_session)
        await db.flush()
        db.add_all(
            [
                ZenGuideRecommendation(
                    session_id=existing_session.id,
                    buyer_id=1,
                    context_type="quote",
                    context_id="1",
                    recommendation_type="clarify_fee",
                    title="ZenGuide found a fee flag",
                    summary="Protection package is dealer-controlled and should be clarified before clean OTD comparison.",
                    rationale="The normalized fee line is suspicious and not a government tax, title, or registration charge.",
                    confidence=0.9,
                    status="suggested",
                    source_record_refs=[
                        {"record_type": "quote", "record_id": "1", "label": "City Toyota quote"},
                        {"record_type": "fee_line", "record_id": "1", "label": "Protection package"},
                    ],
                ),
                ZenGuideRecommendation(
                    session_id=existing_session.id,
                    buyer_id=1,
                    context_type="quote",
                    context_id="1",
                    recommendation_type="next_step",
                    title="ZenGuide recommends a clarification",
                    summary="Ask the dealer to confirm whether the protection package is mandatory or removable.",
                    rationale="The buyer can compare quote 1 against the clean Lone Star Toyota quote only after add-on treatment is clear.",
                    confidence=0.86,
                    status="suggested",
                    source_record_refs=[
                        {"record_type": "quote", "record_id": "1", "label": "Add-on quote"},
                        {"record_type": "quote", "record_id": "4", "label": "Clean quote"},
                    ],
                ),
            ]
        )
        db.add(
            AuditEvent(
                actor_type=ActorType.SYSTEM,
                actor_id="seed",
                buyer_id=1,
                event_type="zenguide.demo_seeded",
                entity_type="zenguide_session",
                entity_id=str(existing_session.id),
                payload_json={"seed": True, "quote_ids": [1, 2, 4], "approval_gate_id": 5},
            )
        )

    await _seed_zenguide_rav4_demo(db)


async def _seed_zenguide_rav4_demo(db) -> None:
    buyer = (
        await db.execute(select(Buyer).where(Buyer.email == "demo@otdzen.test"))
    ).scalar_one_or_none()
    if buyer is None:
        buyer = Buyer(
            email="demo@otdzen.test",
            legal_name="ZenGuide Demo Buyer",
            home_state="TX",
            account_status="active",
            subscription_tier="founding",
            active=True,
        )
        db.add(buyer)
        await db.flush()

    vehicle_request = (
        await db.execute(
            select(VehicleRequest).where(
                VehicleRequest.buyer_id == buyer.id,
                VehicleRequest.make == "Toyota",
                VehicleRequest.model == "RAV4 Hybrid",
                VehicleRequest.year_range == "2026",
            )
        )
    ).scalar_one_or_none()
    if vehicle_request is None:
        vehicle_request = VehicleRequest(
            buyer_id=buyer.id,
            purchase_state="TX",
            search_city="Dallas",
            registration_zip="75201",
            registration_state="TX",
            make="Toyota",
            model="RAV4 Hybrid",
            trim="XLE Premium",
            year_range="2026",
            drivetrain="AWD",
            color_preferences=["Blueprint", "Silver", "White"],
            option_constraints=["XLE Premium package", "No mandatory dealer add-ons"],
            msrp_cap=43000.0,
            target_otd=41400.0,
            walk_away_otd=42800.0,
            finance_mode=FinanceMode.CASH,
            radius_miles=125,
            status=RequestStatus.AWAITING_QUOTES,
            notes="ZenGuide demo: new-car workflow only; buyer wants clean itemized OTD.",
        )
        db.add(vehicle_request)
        await db.flush()

    dealer_specs = [
        ("North Metro Toyota", "northmetrotoyota.example", "Dallas", 0.94),
        ("Clear Lake Toyota", "clearlaketoyota.example", "Plano", 0.81),
        ("Trinity Toyota", "trinitytoyota.example", "Fort Worth", 0.73),
    ]
    dealers: list[Dealer] = []
    for name, domain, city, score in dealer_specs:
        dealer = (await db.execute(select(Dealer).where(Dealer.primary_domain == domain))).scalar_one_or_none()
        if dealer is None:
            dealer = Dealer(
                rooftop_name=name,
                group_name="ZenGuide Demo Group",
                state="TX",
                city=city,
                franchise_brand="Toyota",
                primary_domain=domain,
                contact_name="Internet Sales",
                contact_email=f"quotes@{domain}",
                response_score=score,
                active=True,
            )
            db.add(dealer)
            await db.flush()
        dealers.append(dealer)

    for index, dealer in enumerate(dealers, start=1):
        existing_unit = (
            await db.execute(
                select(InventoryUnit).where(
                    InventoryUnit.vehicle_request_id == vehicle_request.id,
                    InventoryUnit.dealer_id == dealer.id,
                    InventoryUnit.stock_number == f"ZG-RAV4-{index}",
                )
            )
        ).scalar_one_or_none()
        if existing_unit is None:
            db.add(
                InventoryUnit(
                    dealer_id=dealer.id,
                    vehicle_request_id=vehicle_request.id,
                    year_range="2026",
                    make="Toyota",
                    model="RAV4 Hybrid",
                    trim="XLE Premium",
                    drivetrain="AWD",
                    vin=f"JTMRWRFV{index:08d}",
                    stock_number=f"ZG-RAV4-{index}",
                    advertised_price=41000.0 + index * 350,
                    msrp=42995.0,
                    availability_status="available",
                    listing_url=f"https://{dealer.primary_domain}/inventory/ZG-RAV4-{index}",
                    source="zenguide_seed_demo",
                    source_metadata={"policy_status": "eligible", "freshness_hours": 4.0, "confidence_score": 0.88},
                )
            )
    await db.flush()

    quote_specs = [
        {
            "dealer": dealers[0],
            "body": "VIN JTMRWRFV00000001. Selling price $39,900. Doc fee $150. Tax $3,292. Title/registration $156. Clean OTD $43,498.",
            "vehicle_price": 39900.0,
            "discount": 2995.0,
            "addons": 0.0,
            "doc": 150.0,
            "tax": 3292.0,
            "registration": 156.0,
            "otd": 43498.0,
            "clean": 43498.0,
            "score": 0.96,
            "confidence": 0.95,
            "clarification": None,
            "status": QuoteStatus.VERIFIED,
            "fees": [
                (FeeLineType.DOC, "Doc fee", 150.0, True, False, False),
                (FeeLineType.TAX, "Sales tax", 3292.0, True, False, False),
                (FeeLineType.REGISTRATION, "Title and registration", 156.0, True, False, False),
            ],
        },
        {
            "dealer": dealers[1],
            "body": "Selling price $39,500. Mandatory tint $599, nitrogen $199, protection package $1,295. Doc fee $225. Tax $3,350. Registration $160. OTD $45,729.",
            "vehicle_price": 39500.0,
            "discount": 3495.0,
            "addons": 2093.0,
            "doc": 225.0,
            "tax": 3350.0,
            "registration": 160.0,
            "otd": 45729.0,
            "clean": 43636.0,
            "score": 0.76,
            "confidence": 0.83,
            "clarification": "Mandatory dealer add-ons need confirmation before comparison.",
            "status": QuoteStatus.DRAFT,
            "fees": [
                (FeeLineType.ADDON, "Mandatory tint", 599.0, True, True, True),
                (FeeLineType.ADDON, "Nitrogen", 199.0, True, True, True),
                (FeeLineType.ADDON, "Protection package", 1295.0, True, True, True),
                (FeeLineType.DOC, "Doc fee", 225.0, True, False, False),
            ],
        },
        {
            "dealer": dealers[2],
            "body": "RAV4 Hybrid XLE Premium for $40,100 plus TTL. Finance rebate may apply. VIN/stock not listed.",
            "vehicle_price": 40100.0,
            "discount": 2895.0,
            "addons": 0.0,
            "doc": 0.0,
            "tax": 0.0,
            "registration": 0.0,
            "otd": 40100.0,
            "clean": None,
            "score": 0.28,
            "confidence": 0.42,
            "clarification": "Taxes, registration, VIN/stock, and rebate conditions are missing.",
            "status": QuoteStatus.DRAFT,
            "fees": [
                (FeeLineType.FINANCE_CONDITION, "Finance-conditioned rebate", 1000.0, False, True, True),
            ],
        },
    ]
    quotes: list[Quote] = []
    for spec in quote_specs:
        dealer = spec["dealer"]
        conversation = (
            await db.execute(
                select(Conversation).where(
                    Conversation.buyer_id == buyer.id,
                    Conversation.vehicle_request_id == vehicle_request.id,
                    Conversation.dealer_id == dealer.id,
                )
            )
        ).scalar_one_or_none()
        if conversation is None:
            conversation = Conversation(
                buyer_id=buyer.id,
                dealer_id=dealer.id,
                vehicle_request_id=vehicle_request.id,
                channel=ConversationChannel.EMAIL,
                state=ConversationState.COUNTERING,
                subject_line="OTD request: 2026 Toyota RAV4 Hybrid XLE Premium",
                thread_token=f"zenguide-demo-{buyer.id}-{dealer.id}",
                external_thread_key=f"zenguide-demo-{buyer.id}-{dealer.id}",
                dealer_email=dealer.contact_email,
                disclosure_version="email-v1-2026-03",
                policy_snapshot_id="zenguide-demo",
                policy_snapshot_json={"seed": True, "no_send": True},
                last_message_at=utc_now(),
            )
            db.add(conversation)
            await db.flush()
        message = (
            await db.execute(
                select(Message).where(
                    Message.conversation_id == conversation.id,
                    Message.subject == "Re: OTD request: 2026 Toyota RAV4 Hybrid XLE Premium",
                )
            )
        ).scalar_one_or_none()
        if message is None:
            message = Message(
                conversation_id=conversation.id,
                buyer_id=buyer.id,
                provider="seed",
                direction=MessageDirection.INBOUND,
                channel=ConversationChannel.EMAIL,
                subject="Re: OTD request: 2026 Toyota RAV4 Hybrid XLE Premium",
                body_text=str(spec["body"]),
                from_address=dealer.contact_email,
                to_address=f"demo+{dealer.id}@reply.otdzen.test",
                delivery_status="received",
                parse_status="parsed" if spec["confidence"] >= 0.8 else "needs_clarification",
                policy_status="ingested",
                received_at=utc_now(),
            )
            db.add(message)
            await db.flush()
        quote = (
            await db.execute(
                select(Quote).where(
                    Quote.buyer_id == buyer.id,
                    Quote.vehicle_request_id == vehicle_request.id,
                    Quote.dealer_id == dealer.id,
                    Quote.source_message_id == message.id,
                )
            )
        ).scalar_one_or_none()
        if quote is None:
            quote = Quote(
                conversation_id=conversation.id,
                buyer_id=buyer.id,
                vehicle_request_id=vehicle_request.id,
                dealer_id=dealer.id,
                source_message_id=message.id,
                source_type="email",
                vehicle_price=spec["vehicle_price"],
                dealer_discount=spec["discount"],
                manufacturer_incentives=0.0,
                dealer_addons_total=spec["addons"],
                doc_fee=spec["doc"],
                tax=spec["tax"],
                registration=spec["registration"],
                other_fees_total=0.0,
                out_the_door_total=spec["otd"],
                clean_out_the_door_total=spec["clean"],
                comparability_status="comparable" if spec["clean"] else "non_comparable",
                non_comparable_reason_codes_json=[] if spec["clean"] else ["missing_taxes_registration", "missing_vin_stock"],
                comparable_score=spec["score"],
                parse_confidence=spec["confidence"],
                needs_clarification=spec["clarification"] is not None,
                clarification_reason=spec["clarification"],
                raw_parser_output={"seed": True, "zenguide_demo": True},
                status=spec["status"],
            )
            db.add(quote)
            await db.flush()
        existing_fee_labels = {
            fee.label for fee in (await db.execute(select(FeeLine).where(FeeLine.quote_id == quote.id))).scalars().all()
        }
        for line_type, label, amount, mandatory, suspicious, clarify in spec["fees"]:
            if label not in existing_fee_labels:
                db.add(
                    FeeLine(
                        quote_id=quote.id,
                        line_type=line_type,
                        label=label,
                        amount=amount,
                        is_mandatory=mandatory,
                        is_suspicious=suspicious,
                        needs_clarification=clarify,
                    )
                )
        quotes.append(quote)
    await db.flush()

    approval_gate = (
        await db.execute(
            select(ApprovalGate).where(
                ApprovalGate.buyer_id == buyer.id,
                ApprovalGate.vehicle_request_id == vehicle_request.id,
                ApprovalGate.gate_type == GateType.DEPOSIT,
                ApprovalGate.status == GateStatus.PENDING,
            )
        )
    ).scalar_one_or_none()
    if approval_gate is None:
        approval_gate = ApprovalGate(
            buyer_id=buyer.id,
            vehicle_request_id=vehicle_request.id,
            conversation_id=quotes[0].conversation_id if quotes else None,
            gate_type=GateType.DEPOSIT,
            summary="Buyer approval required before any dealer deposit or vehicle hold.",
            status=GateStatus.PENDING,
            metadata_json={
                "source": "zenguide_demo",
                "what_happens_if_approved": "OTDZEN may prepare the deposit step for buyer review; no payment is sent from ZenGuide.",
                "what_happens_if_rejected": "No deposit or vehicle hold will be authorized.",
            },
        )
        db.add(approval_gate)
        await db.flush()

    focus_quote = quotes[1] if len(quotes) > 1 else quotes[0] if quotes else None
    if focus_quote is None:
        return
    session = (
        await db.execute(
            select(ZenGuideSession).where(
                ZenGuideSession.buyer_id == buyer.id,
                ZenGuideSession.context_type == "quote",
                ZenGuideSession.context_id == str(focus_quote.id),
            )
        )
    ).scalar_one_or_none()
    if session is None:
        session = ZenGuideSession(
            buyer_id=buyer.id,
            context_type="quote",
            context_id=str(focus_quote.id),
            status="active",
        )
        db.add(session)
        await db.flush()
        refs = [
            {"record_type": "quote", "record_id": str(focus_quote.id), "label": "Mandatory add-on quote"},
            {"record_type": "approval_gate", "record_id": str(approval_gate.id), "label": "Deposit approval gate"},
        ]
        db.add_all(
            [
                ZenGuideMessage(
                    session_id=session.id,
                    buyer_id=buyer.id,
                    role="buyer",
                    content="Explain this quote in plain English",
                    structured_payload={"selected_action": "Explain this quote in plain English"},
                    source_record_refs=refs,
                ),
                ZenGuideMessage(
                    session_id=session.id,
                    buyer_id=buyer.id,
                    role="assistant",
                    content="This quote includes dealer-controlled add-ons that should be clarified before clean OTD comparison.",
                    structured_payload={"seed": True, "draft_first": True},
                    source_record_refs=refs,
                    model_trace_id="seed-zenguide-demo",
                ),
                ZenGuideRecommendation(
                    session_id=session.id,
                    buyer_id=buyer.id,
                    context_type="quote",
                    context_id=str(focus_quote.id),
                    recommendation_type="clarify_fee",
                    title="ZenGuide found a fee flag",
                    summary="Tint, nitrogen, and protection package appear dealer-controlled and need clarification.",
                    rationale="These are not government taxes/title/registration and are marked mandatory in the quote.",
                    severity="caution",
                    confidence=0.91,
                    status="suggested",
                    source_record_refs=refs,
                ),
                ZenGuideInsightCard(
                    buyer_id=buyer.id,
                    context_type="quote",
                    context_id=str(focus_quote.id),
                    card_type="fee_flag",
                    title="ZenGuide found a fee flag",
                    body="This quote includes $2,093 in dealer-controlled add-ons. Ask whether they are mandatory or removable.",
                    severity="caution",
                    action_label="Translate these fees",
                    action_payload={"selected_action": "Translate these fees"},
                    source_record_refs=refs,
                    status="active",
                ),
                ZenGuideContextSnapshot(
                    buyer_id=buyer.id,
                    session_id=session.id,
                    context_type="quote",
                    context_id=str(focus_quote.id),
                    summary_json={
                        "summary": "Demo quote with mandatory dealer add-ons.",
                        "quote_id": focus_quote.id,
                        "approval_gate_id": approval_gate.id,
                    },
                    source_record_refs=refs,
                ),
                ZenGuideActionDraft(
                    buyer_id=buyer.id,
                    session_id=session.id,
                    action_type="clarification_request",
                    target_entity_type="quote",
                    target_entity_id=str(focus_quote.id),
                    draft_subject="Itemized OTD clarification for 2026 Toyota RAV4 Hybrid XLE Premium",
                    draft_body=(
                        "Hello, OTDZEN is assisting the buyer as an authorized automated purchase agent. "
                        "Please confirm whether tint, nitrogen, and protection package are mandatory, removable, "
                        "or already included in the quoted OTD. This draft has not been sent."
                    ),
                    structured_payload={"seed": True, "not_sent": True},
                    status="draft",
                ),
                AuditEvent(
                    actor_type=ActorType.SYSTEM,
                    actor_id="seed",
                    buyer_id=buyer.id,
                    event_type="zenguide.demo_seeded",
                    entity_type="zenguide_session",
                    entity_id=str(session.id),
                    payload_json={"seed": True, "quote_ids": [quote.id for quote in quotes], "approval_gate_id": approval_gate.id},
                ),
            ]
        )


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
            existing_activation = (
                await db.execute(
                    select(AutopilotActivationRequest).where(AutopilotActivationRequest.vehicle_request_id == 1)
                )
            ).scalar_one_or_none()
            if existing_activation is None:
                db.add(
                    AutopilotActivationRequest(
                        id=1,
                        buyer_id=1,
                        vehicle_request_id=1,
                        status="ready_for_operator_review",
                        readiness_snapshot_json={
                            "ready": True,
                            "status": "requested",
                            "blocking_reasons": [],
                            "warnings": ["Seeded request has pending approval gates."],
                            "checklist": [
                                {"key": "vehicle_identity", "status": "complete", "required": True},
                                {"key": "target_otd", "status": "complete", "required": True},
                                {"key": "dealer_or_sourcing_context", "status": "complete", "required": True},
                            ],
                            "activation_requested": True,
                            "non_binding": True,
                            "outreach_triggered": False,
                        },
                        kickoff_plan_json={},
                        requested_by_buyer_id=1,
                    )
                )
            await seed_autopilot_launch_eligibility_rules(db)
            await seed_closing_audit_data(db)
            await seed_zenguide_demo_data(db)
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
            provider_subject="demo-buyer-subject",
            email="demo@buyer.com",
            email_verified=True,
        )
        auth_identity_2 = AuthIdentity(
            buyer_id=2,
            provider="oidc",
            issuer="https://dev-issuer.otdzen.local",
            subject="second-demo-buyer-subject",
            provider_subject="second-demo-buyer-subject",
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
            AutopilotActivationRequest(
                id=1,
                buyer_id=1,
                vehicle_request_id=1,
                status="ready_for_operator_review",
                readiness_snapshot_json={
                    "ready": True,
                    "status": "requested",
                    "blocking_reasons": [],
                    "warnings": ["Seeded request has pending approval gates."],
                    "checklist": [
                        {"key": "vehicle_identity", "status": "complete", "required": True},
                        {"key": "target_otd", "status": "complete", "required": True},
                        {"key": "dealer_or_sourcing_context", "status": "complete", "required": True},
                    ],
                    "activation_requested": True,
                    "non_binding": True,
                    "outreach_triggered": False,
                },
                kickoff_plan_json={},
                requested_by_buyer_id=1,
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
        db.add(
            ProductEvent(
                event_name="autopilot_activation_queued",
                actor_type="buyer",
                buyer_id=1,
                vehicle_request_id=1,
                entity_type="autopilot_activation_request",
                entity_id="1",
                source="seed",
                route="/seed",
                properties_json={"seed": True, "non_binding": True, "outreach_triggered": False},
            )
        )

        await seed_autopilot_launch_eligibility_rules(db)
        await seed_closing_audit_data(db)
        await seed_zenguide_demo_data(db)
        await db.commit()


if __name__ == "__main__":
    asyncio.run(seed_data())
