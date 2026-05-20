from __future__ import annotations

import os
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.enums import ConversationChannel, MessageDirection
from packages.core.time import utc_now
from packages.db.models import (
    Conversation,
    Dealer,
    DealerContactPoint,
    MaskedNumberBinding,
    Message,
    SmsBridgeState,
    VehicleRequest,
)
from services.messaging.templates import render_initial_quote_request


EMAIL_PATTERN = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", flags=re.IGNORECASE)
VIN_PATTERN = re.compile(r"\b[A-HJ-NPR-Z0-9]{17}\b", flags=re.IGNORECASE)
STOCK_PATTERN = re.compile(r"\b(?:stock|stk|unit|#)\s*[:#-]?\s*([A-Z0-9-]{3,16})\b", flags=re.IGNORECASE)
MONEY_WITH_DOLLAR_PATTERN = re.compile(r"\$\s*([0-9][0-9,]*(?:\.\d{1,2})?)")
LABELED_QUOTE_AMOUNT_PATTERN = re.compile(
    r"(?:out[\s-]?the[\s-]?door|\botd\b|msrp|selling(?:\s+price)?|sale\s+price|vehicle\s+price|"
    r"doc(?:umentation)?\s+fee|tax|title|registration|license|fees?|add[-\s]?ons?|accessor(?:y|ies)|"
    r"discount|rebate|incentive|total)"
    r"[^0-9$]{0,32}\$?\s*([0-9][0-9,]*(?:\.\d{1,2})?)",
    flags=re.IGNORECASE,
)
AMOUNT_BEFORE_QUOTE_LABEL_PATTERN = re.compile(
    r"\$?\s*([0-9][0-9,]*(?:\.\d{1,2})?)\s*"
    r"(?:out[\s-]?the[\s-]?door|\botd\b|msrp|selling(?:\s+price)?|sale\s+price|"
    r"doc(?:umentation)?\s+fee|tax|title|registration|license|fees?|add[-\s]?ons?|total)",
    flags=re.IGNORECASE,
)
QUOTE_DIALOGUE_PATTERN = re.compile(
    r"\b(?:out[\s-]?the[\s-]?door|otd|msrp|selling\s+price|sale\s+price|vehicle\s+price|"
    r"doc(?:umentation)?\s+fee|tax|title|registration|license|fees?|add[-\s]?ons?|accessories|"
    r"dealer[-\s]?installed|discount|rebate|incentive|total)\b",
    flags=re.IGNORECASE,
)
STOP_WORDS = {"stop", "stopall", "unsubscribe", "cancel", "quit", "end"}
HELP_WORDS = {"help", "info", "support"}
OPT_IN_WORDS = {"start", "unstop", "join", "yes", "y", "subscribe", "quote", "quotes"}


def normalize_sms_phone(value: str | None) -> str | None:
    if not value:
        return None
    digits = "".join(character for character in value if character.isdigit())
    if not digits:
        return None
    if len(digits) == 10:
        return f"+1{digits}"
    if len(digits) == 11 and digits.startswith("1"):
        return f"+{digits}"
    return f"+{digits}"


def _money_amounts_from_text(raw_text: str) -> list[float]:
    amounts: list[float] = []
    for pattern in (MONEY_WITH_DOLLAR_PATTERN, LABELED_QUOTE_AMOUNT_PATTERN, AMOUNT_BEFORE_QUOTE_LABEL_PATTERN):
        for match in pattern.finditer(raw_text):
            try:
                amount = float(match.group(1).replace(",", "").strip())
            except (TypeError, ValueError):
                continue
            if amount not in amounts:
                amounts.append(amount)
    return amounts


def parse_sms_bridge_entities(body_text: str | None) -> dict[str, Any]:
    raw_text = (body_text or "").strip()
    lowered = raw_text.lower()
    tokens = {
        token.strip(".,!?;:()[]{}")
        for token in lowered.split()
        if token.strip(".,!?;:()[]{}")
    }
    email_match = EMAIL_PATTERN.search(raw_text)
    vin_match = VIN_PATTERN.search(raw_text.upper())
    stock_match = STOCK_PATTERN.search(raw_text.upper())
    opt_in_tokens = tokens & OPT_IN_WORDS
    quote_terms = sorted({match.group(0).lower() for match in QUOTE_DIALOGUE_PATTERN.finditer(raw_text)})
    money_amounts = _money_amounts_from_text(raw_text)
    contains_quote_dialogue = bool(quote_terms and money_amounts)

    intent = "message"
    if tokens & STOP_WORDS:
        intent = "opt_out"
    elif tokens & HELP_WORDS:
        intent = "help"
    elif contains_quote_dialogue:
        intent = "quote_dialogue"
    elif opt_in_tokens:
        intent = "opt_in"
    elif email_match:
        intent = "email_capture"
    elif vin_match or stock_match:
        intent = "quote_identifier"

    return {
        "intent": intent,
        "salesperson_email": email_match.group(0).lower() if email_match else None,
        "vin": vin_match.group(0).upper() if vin_match else None,
        "stock_number": stock_match.group(1).upper() if stock_match else None,
        "contains_stop": bool(tokens & STOP_WORDS),
        "contains_help": bool(tokens & HELP_WORDS),
        "contains_opt_in": bool(opt_in_tokens),
        "opt_in_keyword": sorted(opt_in_tokens)[0] if opt_in_tokens else None,
        "contains_quote_dialogue": contains_quote_dialogue,
        "quote_terms": quote_terms,
        "money_amounts": money_amounts,
    }


def masked_number_pool() -> list[str]:
    raw_pool = os.getenv("TWILIO_MASKED_NUMBER_POOL", "").strip() or os.getenv("OTDZEN_MASKED_NUMBER_POOL", "").strip()
    numbers = [normalize_sms_phone(item) for item in raw_pool.split(",")]
    return [number for number in numbers if number]


def sms_bridge_outbound_available() -> bool:
    from services.messaging.twilio_gateway import twilio_outbound_configured

    return twilio_outbound_configured() and bool(masked_number_pool())


async def get_or_create_sms_bridge_state(
    db: AsyncSession,
    *,
    conversation_id: int,
    masked_number_binding_id: int | None = None,
) -> SmsBridgeState:
    state_result = await db.execute(
        select(SmsBridgeState)
        .where(SmsBridgeState.conversation_id == conversation_id)
        .order_by(SmsBridgeState.id.desc())
        .limit(1)
    )
    state = state_result.scalar_one_or_none()
    if state is None:
        state = SmsBridgeState(
            conversation_id=conversation_id,
            masked_number_binding_id=masked_number_binding_id,
            state="awaiting_dealer_sms",
        )
        db.add(state)
        await db.flush()
        return state
    if masked_number_binding_id is not None and state.masked_number_binding_id != masked_number_binding_id:
        state.masked_number_binding_id = masked_number_binding_id
    return state


async def allocate_masked_number_binding(
    db: AsyncSession,
    *,
    conversation: Conversation,
    dealer: Dealer | None,
    buyer_id: int | None,
    dealer_phone: str | None = None,
) -> tuple[MaskedNumberBinding, SmsBridgeState]:
    existing_result = await db.execute(
        select(MaskedNumberBinding)
        .where(
            MaskedNumberBinding.conversation_id == conversation.id,
            MaskedNumberBinding.status == "active",
        )
        .order_by(MaskedNumberBinding.id.desc())
        .limit(1)
    )
    existing_binding = existing_result.scalar_one_or_none()
    if existing_binding is not None:
        if dealer_phone:
            existing_binding.external_number = normalize_sms_phone(dealer_phone)
        state = await get_or_create_sms_bridge_state(
            db,
            conversation_id=conversation.id,
            masked_number_binding_id=existing_binding.id,
        )
        return existing_binding, state

    pool = masked_number_pool()
    if not pool:
        raise RuntimeError("Masked number pool is not configured")

    used_result = await db.execute(
        select(MaskedNumberBinding.phone_number).where(MaskedNumberBinding.status == "active")
    )
    used_numbers = {normalize_sms_phone(value) for value in used_result.scalars().all() if value}
    available_number = next((number for number in pool if number not in used_numbers), None)
    if available_number is None:
        raise RuntimeError("No masked numbers are currently available")

    binding = MaskedNumberBinding(
        conversation_id=conversation.id,
        dealer_id=dealer.id if dealer is not None and dealer.id is not None else None,
        buyer_id=buyer_id,
        phone_number=available_number,
        external_number=normalize_sms_phone(dealer_phone),
        status="active",
    )
    db.add(binding)
    await db.flush()

    conversation.masked_number_binding_id = binding.id
    state = await get_or_create_sms_bridge_state(
        db,
        conversation_id=conversation.id,
        masked_number_binding_id=binding.id,
    )
    if dealer_phone:
        state.dealer_phone = normalize_sms_phone(dealer_phone)
    return binding, state


async def release_masked_number_binding(
    db: AsyncSession,
    *,
    conversation: Conversation,
) -> tuple[MaskedNumberBinding | None, SmsBridgeState | None]:
    binding_result = await db.execute(
        select(MaskedNumberBinding)
        .where(
            MaskedNumberBinding.conversation_id == conversation.id,
            MaskedNumberBinding.status == "active",
        )
        .order_by(MaskedNumberBinding.id.desc())
        .limit(1)
    )
    binding = binding_result.scalar_one_or_none()
    state_result = await db.execute(
        select(SmsBridgeState)
        .where(SmsBridgeState.conversation_id == conversation.id)
        .order_by(SmsBridgeState.id.desc())
        .limit(1)
    )
    state = state_result.scalar_one_or_none()
    if binding is not None:
        binding.status = "released"
        binding.released_at = utc_now()
    if state is not None and state.state != "handoff_complete":
        state.state = "released"
    conversation.masked_number_binding_id = None
    return binding, state


async def ensure_email_contact_point(
    db: AsyncSession,
    *,
    dealer: Dealer,
    email_address: str,
    label: str = "salesperson_email",
    contact_role: str = "salesperson",
    route_priority: int = 5,
    score: float = 0.95,
    discovery_source: str = "sms_bridge",
    metadata_json: dict[str, Any] | None = None,
) -> DealerContactPoint:
    normalized_email = email_address.strip().lower()
    existing_result = await db.execute(
        select(DealerContactPoint)
        .where(
            DealerContactPoint.dealer_id == dealer.id,
            DealerContactPoint.channel == "email",
            DealerContactPoint.contact_value == normalized_email,
        )
        .limit(1)
    )
    existing = existing_result.scalar_one_or_none()
    if existing is not None:
        existing.is_active = True
        existing.last_verified_at = utc_now()
        if existing.label is None:
            existing.label = label
        if existing.contact_role is None:
            existing.contact_role = contact_role
        if existing.discovery_source is None:
            existing.discovery_source = discovery_source
        if metadata_json:
            existing.metadata_json = {
                **(existing.metadata_json or {}),
                **metadata_json,
            }
        return existing

    point = DealerContactPoint(
        dealer_id=dealer.id,
        channel="email",
        label=label,
        contact_value=normalized_email,
        contact_role=contact_role,
        route_priority=route_priority,
        score=score,
        discovery_source=discovery_source,
        metadata_json=metadata_json or {"source": discovery_source},
        is_active=True,
        last_verified_at=utc_now(),
    )
    db.add(point)
    await db.flush()
    return point


async def ensure_sms_contact_point(
    db: AsyncSession,
    *,
    dealer: Dealer,
    phone_number: str,
    label: str = "sales_phone",
    contact_role: str = "sales",
    route_priority: int = 15,
    score: float = 0.72,
    discovery_source: str = "contact_discovery_phone",
    metadata_json: dict[str, Any] | None = None,
) -> DealerContactPoint:
    normalized_phone = normalize_sms_phone(phone_number)
    if normalized_phone is None:
        raise ValueError("Phone number must be a valid SMS target")

    existing_result = await db.execute(
        select(DealerContactPoint)
        .where(
            DealerContactPoint.dealer_id == dealer.id,
            DealerContactPoint.channel == "sms",
            DealerContactPoint.contact_value == normalized_phone,
        )
        .limit(1)
    )
    existing = existing_result.scalar_one_or_none()
    if existing is not None:
        existing.is_active = True
        existing.last_verified_at = utc_now()
        if existing.label is None:
            existing.label = label
        if existing.contact_role is None:
            existing.contact_role = contact_role
        if existing.discovery_source is None:
            existing.discovery_source = discovery_source
        existing.score = max(float(existing.score or 0.0), float(score or 0.0))
        existing.route_priority = min(int(existing.route_priority or route_priority), int(route_priority))
        if metadata_json:
            existing.metadata_json = {
                **(existing.metadata_json or {}),
                **metadata_json,
            }
        return existing

    point = DealerContactPoint(
        dealer_id=dealer.id,
        channel="sms",
        label=label,
        contact_value=normalized_phone,
        contact_role=contact_role,
        route_priority=route_priority,
        score=score,
        discovery_source=discovery_source,
        metadata_json=metadata_json or {"source": discovery_source},
        is_active=True,
        last_verified_at=utc_now(),
    )
    db.add(point)
    await db.flush()
    return point


async def bootstrap_email_handoff_from_bridge(
    db: AsyncSession,
    *,
    conversation: Conversation,
    dealer: Dealer,
    vehicle_request: VehicleRequest,
) -> tuple[SmsBridgeState, Message]:
    state = await get_or_create_sms_bridge_state(db, conversation_id=conversation.id)
    email_address = (state.salesperson_email or "").strip().lower()
    if "@" not in email_address:
        raise ValueError("SMS bridge does not have a captured salesperson email yet")

    conversation.dealer_email = email_address
    if not dealer.contact_email:
        dealer.contact_email = email_address
    await ensure_email_contact_point(db, dealer=dealer, email_address=email_address)

    existing_message_result = await db.execute(
        select(Message)
        .where(
            Message.conversation_id == conversation.id,
            Message.direction == MessageDirection.OUTBOUND,
            Message.channel == ConversationChannel.EMAIL,
            Message.sent_at.is_(None),
        )
        .order_by(Message.id.asc())
        .limit(1)
    )
    existing_message = existing_message_result.scalar_one_or_none()
    if existing_message is not None:
        draft = existing_message
    else:
        rendered = render_initial_quote_request(vehicle_request)
        draft = Message(
            conversation_id=conversation.id,
            direction=MessageDirection.OUTBOUND,
            channel=ConversationChannel.EMAIL,
            provider="otdzen_email",
            subject=rendered.subject,
            body_text=rendered.body_text,
            body_html=rendered.body_html,
            to_address=email_address,
            raw_payload={"render": rendered.render_metadata},
            delivery_status="draft",
            parse_status="not_applicable",
            policy_status="pending",
        )
        db.add(draft)
        await db.flush()

    state.state = "handoff_complete"
    state.handoff_completed_at = utc_now()
    state.metadata_json = {
        **(state.metadata_json or {}),
        "bootstrap_email": email_address,
    }
    conversation.preferred_record_channel = "email"
    return state, draft
