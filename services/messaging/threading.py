from __future__ import annotations

import re
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.enums import ConversationChannel
from packages.db.models import Conversation, Dealer, Message


REPLY_ALIAS_PATTERN = re.compile(r"reply\+(\d+)@", re.IGNORECASE)


def normalize_email_address(value: str | None) -> str | None:
    if not value:
        return None
    return value.strip().lower() or None


def extract_thread_headers(payload: dict[str, Any]) -> dict[str, str | None]:
    return {
        "to": normalize_email_address(payload.get("to")),
        "from": normalize_email_address(payload.get("from") or payload.get("sender")),
        "subject": (payload.get("subject") or "").strip() or None,
        "message_id": (payload.get("message_id") or payload.get("Message-Id") or "").strip() or None,
        "in_reply_to": (payload.get("in_reply_to") or payload.get("In-Reply-To") or "").strip() or None,
        "references": (payload.get("references") or payload.get("References") or "").strip() or None,
    }


async def match_conversation_for_inbound(
    db: AsyncSession,
    payload: dict[str, Any],
) -> Conversation | None:
    headers = extract_thread_headers(payload)
    to_address = headers["to"] or ""
    reply_alias_match = REPLY_ALIAS_PATTERN.search(to_address)
    if reply_alias_match:
        conversation = await db.get(Conversation, int(reply_alias_match.group(1)))
        if conversation is not None:
            return conversation

    message_id_candidates = [
        candidate
        for candidate in (headers["in_reply_to"], headers["references"])
        if candidate
    ]
    if message_id_candidates:
        message_result = await db.execute(
            select(Message)
            .where(
                or_(
                    Message.external_message_id.in_(message_id_candidates),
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
            return conversation_result.scalar_one_or_none()

    return None
