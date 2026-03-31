from __future__ import annotations

import re
from email import policy
from email.parser import BytesParser
from email.utils import getaddresses
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.enums import ConversationChannel
from packages.db.models import Conversation, Dealer, Message


REPLY_ALIAS_PATTERN = re.compile(r"\+(\d+)@", re.IGNORECASE)


def normalize_email_address(value: str | None) -> str | None:
    if not value:
        return None
    return value.strip().lower() or None


def normalize_subject_line(value: str | None) -> str | None:
    if not value:
        return None
    normalized = re.sub(r"^(re|fw|fwd)\s*:\s*", "", value.strip(), flags=re.IGNORECASE)
    return normalized.lower() or None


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


async def match_conversation_for_inbound(
    db: AsyncSession,
    payload: dict[str, Any],
) -> Conversation | None:
    headers = extract_thread_headers(payload)
    for to_address in extract_email_addresses(headers["to"]):
        reply_alias_match = REPLY_ALIAS_PATTERN.search(to_address)
        if reply_alias_match:
            conversation = await db.get(Conversation, int(reply_alias_match.group(1)))
            if conversation is not None:
                return conversation

    message_id_candidates = [
        candidate.strip()
        for raw_value in (headers["in_reply_to"], headers["references"])
        if raw_value
        for candidate in re.split(r"[\s,]+", raw_value)
        if candidate and candidate.strip()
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
        matched_message = message_result.scalar_one_or_none()
        if matched_message is not None:
            return await db.get(Conversation, matched_message.conversation_id)

    from_address = headers["from"]
    if from_address:
        conversation_result = await db.execute(
            select(Conversation)
            .where(
                Conversation.dealer_email == from_address,
                Conversation.channel == ConversationChannel.EMAIL,
            )
            .order_by(Conversation.id.desc())
        )
        conversation = conversation_result.scalar_one_or_none()
        if conversation is not None:
            if headers["subject"]:
                latest_subject_result = await db.execute(
                    select(Message.subject)
                    .where(Message.conversation_id == conversation.id)
                    .order_by(Message.id.desc())
                    .limit(1)
                )
                latest_subject = latest_subject_result.scalar_one_or_none()
                if latest_subject and normalize_subject_line(latest_subject) != normalize_subject_line(headers["subject"]):
                    return None
            return conversation

        dealer_result = await db.execute(
            select(Dealer).where(Dealer.contact_email == from_address).order_by(Dealer.id.asc())
        )
        dealer = dealer_result.scalar_one_or_none()
        if dealer is not None:
            conversation_result = await db.execute(
                select(Conversation)
                .where(
                    Conversation.dealer_id == dealer.id,
                    Conversation.channel == ConversationChannel.EMAIL,
                )
                .order_by(Conversation.id.desc())
            )
            conversation = conversation_result.scalar_one_or_none()
            if conversation is None:
                return None
            if headers["subject"]:
                latest_subject_result = await db.execute(
                    select(Message.subject)
                    .where(Message.conversation_id == conversation.id)
                    .order_by(Message.id.desc())
                    .limit(1)
                )
                latest_subject = latest_subject_result.scalar_one_or_none()
                if latest_subject and normalize_subject_line(latest_subject) != normalize_subject_line(headers["subject"]):
                    return None
            return conversation

    return None
