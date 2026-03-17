from typing import Any

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.enums import ActorType
from packages.db.models import AuditEvent


OPERATOR_EMAIL_HEADER = "x-otdzen-operator-email"
OPERATOR_NAME_HEADER = "x-otdzen-operator-name"
OPERATOR_ROLE_HEADER = "x-otdzen-operator-role"
BUYER_ID_HEADER = "x-otdzen-buyer-id"
BUYER_EMAIL_HEADER = "x-otdzen-buyer-email"
BUYER_NAME_HEADER = "x-otdzen-buyer-name"


def _coerce_actor_type(value: ActorType | str) -> ActorType:
    if isinstance(value, ActorType):
        return value
    return ActorType(value)


def get_request_actor(request: Request | None) -> tuple[ActorType, str | None, dict[str, Any]]:
    if request is None:
        return ActorType.SYSTEM, None, {}

    buyer_id = request.headers.get(BUYER_ID_HEADER, "").strip()
    buyer_email = request.headers.get(BUYER_EMAIL_HEADER, "").strip().lower()
    buyer_name = request.headers.get(BUYER_NAME_HEADER, "").strip()
    if buyer_id or buyer_email:
        payload: dict[str, Any] = {}
        if buyer_name:
            payload["actor_name"] = buyer_name
        if buyer_email:
            payload["actor_email"] = buyer_email
        return ActorType.BUYER, buyer_id or buyer_email, payload

    operator_email = request.headers.get(OPERATOR_EMAIL_HEADER, "").strip().lower()
    if not operator_email:
        return ActorType.SYSTEM, None, {}

    payload: dict[str, Any] = {}
    operator_name = request.headers.get(OPERATOR_NAME_HEADER, "").strip()
    operator_role = request.headers.get(OPERATOR_ROLE_HEADER, "").strip()

    if operator_name:
        payload["actor_name"] = operator_name
    if operator_role:
        payload["actor_role"] = operator_role

    return ActorType.OPERATOR, operator_email, payload


async def record_audit_event(
    db: AsyncSession,
    *,
    actor_type: ActorType | str,
    actor_id: str | None,
    event_type: str,
    entity_type: str,
    entity_id: str,
    payload: dict[str, Any] | None = None,
) -> AuditEvent:
    event = AuditEvent(
        actor_type=_coerce_actor_type(actor_type),
        actor_id=actor_id,
        event_type=event_type,
        entity_type=entity_type,
        entity_id=entity_id,
        payload_json=payload or None,
    )
    db.add(event)
    await db.flush()
    return event


async def record_request_audit_event(
    db: AsyncSession,
    request: Request | None,
    *,
    event_type: str,
    entity_type: str,
    entity_id: str,
    payload: dict[str, Any] | None = None,
) -> AuditEvent:
    actor_type, actor_id, actor_payload = get_request_actor(request)
    merged_payload = {**actor_payload, **(payload or {})}
    return await record_audit_event(
        db,
        actor_type=actor_type,
        actor_id=actor_id,
        event_type=event_type,
        entity_type=entity_type,
        entity_id=entity_id,
        payload=merged_payload,
    )


def serialize_audit_event(event: AuditEvent) -> dict[str, Any]:
    payload = event.payload_json or {}
    created_at = event.created_at.isoformat() if event.created_at else None
    actor_type = event.actor_type.value if isinstance(event.actor_type, ActorType) else str(event.actor_type)
    actor_label = payload.get("actor_name") or event.actor_id or actor_type

    return {
        "id": event.id,
        "actor_type": actor_type,
        "actor_id": event.actor_id,
        "actor_label": actor_label,
        "event_type": event.event_type,
        "entity_type": event.entity_type,
        "entity_id": event.entity_id,
        "payload_json": payload,
        "created_at": created_at,
    }
