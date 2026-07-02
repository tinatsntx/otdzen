from __future__ import annotations

import hmac
import os
import re
from email import policy
from email.parser import BytesParser
from email.utils import getaddresses
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.enums import ConversationChannel, ConversationState
from packages.db.models import Conversation, Dealer, DealerContactPoint, Message
from services.messaging.email_threading import (
    message_id_variants,
    normalize_subject_line,
    split_references,
)
from services.messaging.webchat_discovery.extraction import canonical_domain


REPLY_ALIAS_PATTERN = re.compile(r"\+(\d+)(?:[._-]([a-f0-9]{16,64}))?@", re.IGNORECASE)
REPLY_ALIAS_TOKEN_LENGTH = 24
FREE_EMAIL_DOMAINS = {
    "aol.com",
    "gmail.com",
    "googlemail.com",
    "hotmail.com",
    "icloud.com",
    "outlook.com",
    "proton.me",
    "protonmail.com",
    "yahoo.com",
}
SUBJECT_STOPWORDS = {
    "about",
    "attached",
    "dealer",
    "email",
    "from",
    "hello",
    "quote",
    "request",
    "your",
}


def normalize_email_address(value: str | None) -> str | None:
    if not value:
        return None
    parsed = extract_email_addresses(value)
    if parsed:
        return parsed[0]
    return value.strip().lower() or None


def _reply_alias_secret() -> str:
    for name in (
        "OTDZEN_REPLY_ALIAS_SECRET",
        "SENDGRID_PARSE_REPLY_ALIAS_SECRET",
        "OTDZEN_API_INTERNAL_KEY",
        "SESSION_COOKIE_SECRET",
    ):
        value = os.getenv(name, "").strip()
        if value:
            return value
    return ""


def conversation_reply_alias_token(conversation_id: int) -> str | None:
    secret = _reply_alias_secret()
    if not secret or conversation_id <= 0:
        return None
    digest = hmac.new(secret.encode("utf-8"), str(conversation_id).encode("ascii"), "sha256").hexdigest()
    return digest[:REPLY_ALIAS_TOKEN_LENGTH]


def build_conversation_reply_alias(conversation_id: int, parse_hostname: str) -> str | None:
    token = conversation_reply_alias_token(conversation_id)
    hostname = parse_hostname.strip().lower()
    if not token or not hostname:
        return None
    return f"dealer+{conversation_id}.{token}@{hostname}"


def _reply_alias_token_matches(conversation_id: int, supplied_token: str | None) -> bool:
    expected = conversation_reply_alias_token(conversation_id)
    if not expected or not supplied_token:
        return False
    return hmac.compare_digest(supplied_token.lower(), expected)


def extract_email_addresses(value: str | None) -> list[str]:
    if not value:
        return []
    return [
        address.strip().lower()
        for _name, address in getaddresses([value])
        if address and address.strip()
    ]


def _header_map_from_blob(raw_headers: str | None) -> dict[str, str]:
    if not raw_headers:
        return {}
    try:
        parsed = BytesParser(policy=policy.default).parsebytes(raw_headers.encode("utf-8", errors="ignore"))
    except Exception:
        return {}

    values: dict[str, str] = {}
    for key in ("subject", "from", "to", "message-id", "in-reply-to", "references"):
        header_value = str(parsed.get(key, "")).strip()
        if header_value:
            values[key] = header_value
    return values


def extract_thread_headers(payload: dict[str, Any]) -> dict[str, str | None]:
    header_map = _header_map_from_blob(payload.get("headers"))
    raw_email = payload.get("email")
    if raw_email and not header_map:
        try:
            parsed_email = BytesParser(policy=policy.default).parsebytes(
                raw_email.encode("utf-8", errors="ignore")
                if isinstance(raw_email, str)
                else raw_email
            )
            header_map = {
                key: str(parsed_email.get(key, "")).strip()
                for key in ("subject", "from", "to", "message-id", "in-reply-to", "references")
                if str(parsed_email.get(key, "")).strip()
            }
        except Exception:
            header_map = {}

    return {
        "to": normalize_email_address(payload.get("to") or header_map.get("to")),
        "from": normalize_email_address(payload.get("from") or payload.get("sender") or header_map.get("from")),
        "subject": (payload.get("subject") or header_map.get("subject") or "").strip() or None,
        "message_id": (
            payload.get("message_id")
            or payload.get("Message-Id")
            or payload.get("message-id")
            or header_map.get("message-id")
            or ""
        ).strip()
        or None,
        "in_reply_to": (
            payload.get("in_reply_to")
            or payload.get("In-Reply-To")
            or payload.get("in-reply-to")
            or header_map.get("in-reply-to")
            or ""
        ).strip()
        or None,
        "references": (
            payload.get("references")
            or payload.get("References")
            or header_map.get("references")
            or ""
        ).strip()
        or None,
    }


def _email_domain(value: str | None) -> str | None:
    normalized = normalize_email_address(value)
    return canonical_domain(normalized) if normalized else None


def _same_or_child_domain(sender_domain: str | None, dealer_domain: str | None) -> bool:
    normalized_sender = canonical_domain(sender_domain)
    normalized_dealer = canonical_domain(dealer_domain)
    if not normalized_sender or not normalized_dealer:
        return False
    return normalized_sender == normalized_dealer or normalized_sender.endswith(f".{normalized_dealer}")


def _subject_tokens(value: str | None) -> set[str]:
    normalized = normalize_subject_line(value or "")
    return {
        token
        for token in re.split(r"[^a-z0-9]+", normalized.lower())
        if len(token) >= 3 and token not in SUBJECT_STOPWORDS
    }


def _subject_score(inbound_subject: str | None, candidate_subject: str | None) -> int:
    if not inbound_subject or not candidate_subject:
        return 0
    normalized_inbound = normalize_subject_line(inbound_subject)
    normalized_candidate = normalize_subject_line(candidate_subject)
    if normalized_inbound == normalized_candidate:
        return 8

    inbound_tokens = _subject_tokens(inbound_subject)
    candidate_tokens = _subject_tokens(candidate_subject)
    if not inbound_tokens or not candidate_tokens:
        return 0
    overlap = inbound_tokens & candidate_tokens
    if len(overlap) >= 2:
        return 4
    if len(overlap) == 1 and ({"otd", "vin", "stock"} & overlap):
        return 3
    return 0


async def _latest_message_subject(db: AsyncSession, conversation: Conversation) -> str | None:
    latest_subject_result = await db.execute(
        select(Message.subject)
        .where(Message.conversation_id == conversation.id)
        .order_by(Message.id.desc())
        .limit(1)
    )
    return latest_subject_result.scalar_one_or_none()


async def _select_conversation_candidate(
    db: AsyncSession,
    candidates: list[Conversation],
    *,
    inbound_subject: str | None,
) -> Conversation | None:
    if not candidates:
        return None

    unique_candidates: dict[int, Conversation] = {candidate.id: candidate for candidate in candidates}
    candidates = list(unique_candidates.values())
    if len(candidates) == 1:
        return candidates[0]

    active_candidates = [
        candidate
        for candidate in candidates
        if candidate.state != ConversationState.CLOSED
    ]
    if len(active_candidates) == 1:
        return active_candidates[0]

    scored: list[tuple[int, int, Conversation]] = []
    for candidate in candidates:
        latest_subject = await _latest_message_subject(db, candidate)
        score = max(
            _subject_score(inbound_subject, candidate.subject_line),
            _subject_score(inbound_subject, latest_subject),
        )
        if candidate.state != ConversationState.CLOSED:
            score += 1
        scored.append((score, candidate.id, candidate))

    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    if scored[0][0] <= 0:
        return None
    if len(scored) > 1 and scored[0][0] == scored[1][0]:
        return None
    return scored[0][2]


async def _email_conversations_for_dealer(db: AsyncSession, dealer_id: int) -> list[Conversation]:
    conversation_result = await db.execute(
        select(Conversation)
        .where(
            Conversation.dealer_id == dealer_id,
            Conversation.channel == ConversationChannel.EMAIL,
        )
        .order_by(Conversation.last_message_at.desc().nullslast(), Conversation.id.desc())
    )
    return list(conversation_result.scalars().all())


async def _match_conversation_by_exact_sender(
    db: AsyncSession,
    *,
    from_address: str,
    inbound_subject: str | None,
) -> Conversation | None:
    conversation_result = await db.execute(
        select(Conversation)
        .where(
            Conversation.dealer_email == from_address,
            Conversation.channel == ConversationChannel.EMAIL,
        )
        .order_by(Conversation.last_message_at.desc().nullslast(), Conversation.id.desc())
    )
    conversation = await _select_conversation_candidate(
        db,
        list(conversation_result.scalars().all()),
        inbound_subject=inbound_subject,
    )
    if conversation is not None:
        return conversation

    contact_point_result = await db.execute(
        select(DealerContactPoint)
        .where(
            DealerContactPoint.channel == "email",
            func.lower(DealerContactPoint.contact_value) == from_address,
            DealerContactPoint.is_active.is_(True),
        )
        .order_by(DealerContactPoint.score.desc(), DealerContactPoint.id.asc())
    )
    contact_candidates: list[Conversation] = []
    for contact_point in contact_point_result.scalars().all():
        contact_candidates.extend(await _email_conversations_for_dealer(db, contact_point.dealer_id))

    conversation = await _select_conversation_candidate(
        db,
        contact_candidates,
        inbound_subject=inbound_subject,
    )
    if conversation is not None:
        return conversation

    dealer_result = await db.execute(
        select(Dealer).where(func.lower(Dealer.contact_email) == from_address).order_by(Dealer.id.asc())
    )
    dealer_candidates: list[Conversation] = []
    for dealer in dealer_result.scalars().all():
        dealer_candidates.extend(await _email_conversations_for_dealer(db, dealer.id))
    return await _select_conversation_candidate(
        db,
        dealer_candidates,
        inbound_subject=inbound_subject,
    )


async def _match_conversation_by_sender_domain(
    db: AsyncSession,
    *,
    from_address: str,
    inbound_subject: str | None,
) -> Conversation | None:
    sender_domain = _email_domain(from_address)
    if not sender_domain or sender_domain in FREE_EMAIL_DOMAINS:
        return None

    dealer_result = await db.execute(select(Dealer).where(Dealer.active.is_(True)).order_by(Dealer.id.asc()))
    matching_dealer_ids = {
        dealer.id
        for dealer in dealer_result.scalars().all()
        if _same_or_child_domain(sender_domain, dealer.primary_domain)
        or _same_or_child_domain(sender_domain, _email_domain(dealer.contact_email))
    }

    contact_point_result = await db.execute(
        select(DealerContactPoint)
        .where(
            DealerContactPoint.channel == "email",
            DealerContactPoint.is_active.is_(True),
        )
        .order_by(DealerContactPoint.id.asc())
    )
    for contact_point in contact_point_result.scalars().all():
        if _same_or_child_domain(sender_domain, _email_domain(contact_point.contact_value)):
            matching_dealer_ids.add(contact_point.dealer_id)

    conversation_candidates: list[Conversation] = []
    for dealer_id in sorted(matching_dealer_ids):
        conversation_candidates.extend(await _email_conversations_for_dealer(db, dealer_id))

    return await _select_conversation_candidate(
        db,
        conversation_candidates,
        inbound_subject=inbound_subject,
    )


async def match_conversation_for_inbound(
    db: AsyncSession,
    payload: dict[str, Any],
) -> Conversation | None:
    headers = extract_thread_headers(payload)
    for to_address in extract_email_addresses(headers["to"]):
        reply_alias_match = REPLY_ALIAS_PATTERN.search(to_address)
        if reply_alias_match:
            conversation_id = int(reply_alias_match.group(1))
            if not _reply_alias_token_matches(conversation_id, reply_alias_match.group(2)):
                continue
            conversation = await db.get(Conversation, conversation_id)
            if conversation is not None:
                return conversation

    message_id_candidates = [
        variant
        for raw_value in (headers["in_reply_to"], headers["references"])
        if raw_value
        for candidate in split_references(raw_value)
        for variant in message_id_variants(candidate)
    ]
    if message_id_candidates:
        message_result = await db.execute(
            select(Message)
            .where(
                or_(
                    Message.internet_message_id.in_(message_id_candidates),
                    Message.external_message_id.in_(message_id_candidates),
                    Message.provider_message_id.in_(message_id_candidates),
                    Message.thread_id.in_(message_id_candidates),
                )
            )
            .order_by(Message.id.desc())
        )
        matched_message = message_result.scalars().first()
        if matched_message is not None:
            return await db.get(Conversation, matched_message.conversation_id)

    from_address = headers["from"]
    if from_address:
        conversation = await _match_conversation_by_exact_sender(
            db,
            from_address=from_address,
            inbound_subject=headers["subject"],
        )
        if conversation is not None:
            return conversation

        conversation = await _match_conversation_by_sender_domain(
            db,
            from_address=from_address,
            inbound_subject=headers["subject"],
        )
        if conversation is not None:
            return conversation

    return None
