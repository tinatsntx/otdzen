from __future__ import annotations

import hashlib
from io import BytesIO
import textwrap
import uuid

from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
from sqlalchemy import select

from packages.core.time import utc_now
from packages.db.models import Artifact, PilotAction, PilotReport
from services.messaging.buyer_notifications import enqueue_buyer_notification
from services.pilot.contract import digest
from services.pilot.evidence import quote_evidence, usable_offers
from services.pilot.lifecycle import queue_refund


def report_lines(snapshot: dict) -> list[str]:
    lines = ["OTDZEN | Pilot evidence report", f"Engagement {snapshot['engagement_id']}",
             f"Completed: {snapshot['completed_at']}", f"Result: {snapshot['completion_reason']}",
             f"Usable dealer offers: {snapshot['usable_quote_count']}",
             "Written totals are offers, not purchase commitments.",
             "Hypothetical reductions have NOT been agreed by a dealer."]
    for action in snapshot["actions"]:
        lines.append(f"Dealer {action['dealer_id']}: {action['kind']} / {action['status']}")
    for offer in snapshot["quotes"]:
        lines.extend([f"Quote {offer['quote_id']} / Dealer {offer['dealer_id']}: ${offer['written_otd_cents']/100:,.2f}",
                      f"Usable: {offer['usable']}; review reasons: {', '.join(offer['reasons']) or 'none identified'}",
                      f"Dealer conditions: {'; '.join(offer.get('conditions', [])) or 'none stated'}",
                      f"Source: {offer['source']}; stated validity: {offer['valid_until'] or 'not stated'}"])
    lines.extend(snapshot["next_steps"])
    return lines


def render_pdf(snapshot: dict) -> bytes:
    """No HTML, remote assets or document instructions are executed."""
    lines = [part for line in report_lines(snapshot) for part in textwrap.wrap(line, width=88) or [""]]
    writer = PdfWriter()
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"), NameObject("/Subtype"): NameObject("/Type1"), NameObject("/BaseFont"): NameObject("/Helvetica")})
    for offset in range(0, len(lines), 48):
        page = writer.add_blank_page(width=612, height=792)
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): writer._add_object(font)})})
        content = ["BT /F1 10 Tf 14 TL 40 752 Td"]
        for line in lines[offset:offset + 48]:
            safe = line.encode("ascii", errors="replace").decode().replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            content.append(f"({safe}) Tj T*")
        content.append("ET")
        stream = DecodedStreamObject()
        stream.set_data("\n".join(content).encode("ascii"))
        page[NameObject("/Contents")] = writer._add_object(stream)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


async def complete_report(db, row, *, now=None):
    existing = (await db.execute(select(PilotReport).where(PilotReport.engagement_id == row.id))).scalar_one_or_none()
    if existing:
        return existing
    now = now or utc_now()
    if not row.cancelled_at and (not row.delivery_due_at or now < row.delivery_due_at):
        raise ValueError("report_deadline_not_reached")
    evidence = await quote_evidence(db, row, now=now)
    usable = usable_offers(evidence)
    actions = (await db.execute(select(PilotAction).where(PilotAction.engagement_id == row.id).order_by(PilotAction.id))).scalars().all()
    reason = "buyer_cancelled" if row.cancelled_at else "zero_usable_quotes" if not usable else "best_effort_delivered"
    snapshot = {"schema_version": 1, "engagement_id": row.id, "contract_version": row.contract_version,
                "scope": row.scope_snapshot, "completed_at": now.isoformat(), "completion_reason": reason,
                "usable_quote_count": len(usable), "quotes": evidence,
                "actions": [{"dealer_id": a.dealer_id, "kind": a.kind, "status": a.status, "dispatch_id": a.dispatch_id} for a in actions],
                "actual_provider_cost_cents": row.actual_cost_cents, "owner_minutes": row.owner_minutes,
                "next_steps": ["Confirm VIN, availability, expiry and all conditions directly in writing.",
                               "Use Closing Shield before signing or paying. No purchase, credit, deposit or signature is authorized by this report.",
                               "Payment and refund status are displayed separately from service completion."]}
    pdf = render_pdf(snapshot)
    artifact = Artifact(id=str(uuid.uuid4()), buyer_id=row.buyer_id, vehicle_request_id=row.vehicle_request_id,
        filename=f"otdzen-pilot-{row.id}.pdf", content_type="application/pdf", size_bytes=len(pdf),
        sha256=hashlib.sha256(pdf).hexdigest(), artifact_type="pilot_report", status="generated", blob_bytes=pdf)
    db.add(artifact)
    await db.flush()
    report = PilotReport(engagement_id=row.id, buyer_id=row.buyer_id, snapshot=snapshot, snapshot_sha256=digest(snapshot), artifact_id=artifact.id)
    db.add(report)
    await db.flush()
    row.completed_at, row.completion_reason = now, reason
    row.status, row.active_slot = "cancelled" if row.cancelled_at else "completed", None
    if row.exception_code == "pilot_refund_queued":
        row.exception_code = None
    if not row.cancelled_at and not usable:
        await queue_refund(db, row, "zero_usable_quotes")
    from services.messaging.buyer_notifications import enqueue_report_ready_notification
    await enqueue_report_ready_notification(db, report=report)
    return report
