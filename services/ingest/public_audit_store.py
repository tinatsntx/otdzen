from __future__ import annotations

import secrets
from typing import Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.db.models import Artifact, AuditEvent, VehicleRequest, PublicAuditRecord
from packages.schemas.core import PublicQuoteAuditOut
from services.ingest.artifacts import PreparedArtifact


PUBLIC_AUDIT_ENTITY_TYPE = "public_audit_session"
PUBLIC_AUDIT_SNAPSHOT_EVENTS = {
    "public_audit.parse_succeeded",
    "public_audit.parse_low_confidence",
}


def build_public_audit_session_id() -> str:
    return f"pa_{secrets.token_urlsafe(12)}"


def public_audit_import_path(session_id: str) -> str:
    return f"/app/requests/new?public_audit={session_id}"


async def persist_public_audit_artifact(
    db: AsyncSession,
    *,
    prepared: PreparedArtifact,
) -> Artifact:
    artifact = Artifact(
        id=prepared.artifact_id,
        vehicle_request_id=None,
        conversation_id=None,
        filename=prepared.filename,
        content_type=prepared.content_type,
        size_bytes=prepared.size_bytes,
        sha256=prepared.sha256,
        extracted_text=prepared.extracted_text,
        uploaded_by_email="public_audit",
        blob_bytes=prepared.blob_bytes,
    )
    db.add(artifact)
    await db.flush()
    return artifact


async def list_public_audit_events(
    db: AsyncSession,
    *,
    session_id: str,
) -> list[AuditEvent]:
    result = await db.execute(
        select(AuditEvent)
        .where(
            AuditEvent.entity_type == PUBLIC_AUDIT_ENTITY_TYPE,
            AuditEvent.entity_id == session_id,
        )
        .order_by(AuditEvent.id.asc())
    )
    return result.scalars().all()


async def find_public_audit_imported_request(
    db: AsyncSession,
    *,
    session_id: str,
) -> VehicleRequest | None:
    events = await list_public_audit_events(db, session_id=session_id)
    request_ids: set[int] = set()
    artifact_ids: list[str] = []

    for event in events:
        payload = event.payload_json or {}
        if event.event_type == "public_audit.imported_to_workspace":
            vehicle_request_id = payload.get("vehicle_request_id")
            if isinstance(vehicle_request_id, int):
                request_ids.add(vehicle_request_id)
        if event.event_type == "public_audit.artifact_uploaded" and isinstance(
            payload.get("artifact_id"), str
        ):
            artifact_ids.append(payload["artifact_id"])

    if artifact_ids:
        artifact_result = await db.execute(
            select(Artifact).where(Artifact.id.in_(artifact_ids))
        )
        for artifact in artifact_result.scalars().all():
            if artifact.vehicle_request_id is not None:
                request_ids.add(artifact.vehicle_request_id)

    if not request_ids:
        return None

    request_result = await db.execute(
        select(VehicleRequest)
        .where(VehicleRequest.id.in_(request_ids))
        .order_by(VehicleRequest.id.asc())
    )
    return request_result.scalars().first()


async def load_public_audit_snapshot(
    db: AsyncSession,
    *,
    session_id: str,
) -> PublicQuoteAuditOut | None:
    events = await list_public_audit_events(db, session_id=session_id)
    snapshot_payload: dict[str, Any] | None = None
    for event in events:
        payload = event.payload_json or {}
        if event.event_type in PUBLIC_AUDIT_SNAPSHOT_EVENTS and isinstance(
            payload.get("snapshot"), dict
        ):
            snapshot_payload = payload["snapshot"]
    if not snapshot_payload:
        return None
    return PublicQuoteAuditOut.model_validate(snapshot_payload)


def build_public_audit_import_note(snapshot: PublicQuoteAuditOut) -> str:
    note_lines = [
        f"Imported public quote audit session {snapshot.audit_session_id or 'unknown'}",
        f"Vehicle hint: {snapshot.vehicle_hint or 'Not resolved'}",
    ]
    if snapshot.dealer_name:
        note_lines.append(f"Dealer seen in quote: {snapshot.dealer_name}")
    if snapshot.clean_otd is not None:
        note_lines.append(f"Clean OTD from public audit: ${snapshot.clean_otd:,.0f}")
    if snapshot.suspicious_flags:
        note_lines.append(
            "Flags: " + "; ".join(flag.title for flag in snapshot.suspicious_flags[:3])
        )
    if snapshot.clarification:
        note_lines.append(
            f"Clarification still needed: {snapshot.clarification.question}"
        )
    return "\n".join(note_lines)


async def attach_public_audit_to_request(
    db: AsyncSession,
    *,
    session_id: str,
    vehicle_request: VehicleRequest,
) -> PublicQuoteAuditOut | None:
    snapshot = await load_public_audit_snapshot(db, session_id=session_id)
    if snapshot is None:
        return None

    events = await list_public_audit_events(db, session_id=session_id)
    artifact_ids = [
        payload["artifact_id"]
        for event in events
        if event.event_type == "public_audit.artifact_uploaded"
        for payload in [event.payload_json or {}]
        if isinstance(payload.get("artifact_id"), str)
    ]

    if artifact_ids:
        result = await db.execute(select(Artifact).where(Artifact.id.in_(artifact_ids)))
        for artifact in result.scalars().all():
            if artifact.vehicle_request_id is None:
                artifact.vehicle_request_id = vehicle_request.id
                artifact.buyer_id = vehicle_request.buyer_id
            elif artifact.vehicle_request_id == vehicle_request.id:
                artifact.buyer_id = artifact.buyer_id or vehicle_request.buyer_id

    import_note = build_public_audit_import_note(snapshot)
    if import_note:
        existing_notes = (vehicle_request.notes or "").strip()
        if existing_notes:
            if import_note not in existing_notes:
                vehicle_request.notes = f"{existing_notes}\n\n{import_note}"
        else:
            vehicle_request.notes = import_note

    return snapshot


async def get_public_audit_record(
    db: AsyncSession,
    *,
    domain_key: str,
) -> PublicAuditRecord | None:
    result = await db.execute(
        select(PublicAuditRecord)
        .where(PublicAuditRecord.domain_key == domain_key)
        .limit(1)
    )
    return result.scalar_one_or_none()
