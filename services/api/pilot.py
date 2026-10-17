from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from packages.core.time import utc_now
from packages.db.database import get_db
from packages.db.models import Artifact, AuditEvent, AutopilotActivationPayment, PilotAction, PilotEngagement, PilotLaunchReview, PilotRefund, PilotReport, PilotUsage, VehicleRequest
from services.ingest.artifact_storage import load_artifact_blob
from services.pilot.contract import contract, digest
from services.pilot.lifecycle import PilotBlocked, accept_contract, cancel, eligibility, launch_blockers, locked_engagement
from services.pilot.reports import report_lines


LAUNCH_REVIEW_KINDS = {"qualified_texas_legal", "operational_acceptance"}


class Intake(BaseModel):
    purchase_within_days: int = Field(default=30, ge=1, le=90)
    new_vehicle: bool
    contract_sha256: str = Field(min_length=64, max_length=64)


class UsageInput(BaseModel):
    idempotency_key: str = Field(min_length=16, max_length=160)
    source_reference: str = Field(min_length=3, max_length=160)
    action_id: int | None = None
    cost_cents: int = Field(default=0, ge=0, le=100000)
    owner_minutes: int = Field(default=0, ge=0, le=1440)


class LaunchReviewInput(BaseModel):
    kind: str = Field(min_length=3, max_length=80)
    determination: str = Field(default="approved", min_length=3, max_length=40)
    reviewer: str = Field(min_length=3, max_length=200)
    evidence_artifact_id: str = Field(min_length=3, max_length=120)
    contract_sha256: str | None = Field(default=None, min_length=64, max_length=64)


def _serialize_launch_review(row: PilotLaunchReview) -> dict:
    return {
        "id": row.id,
        "kind": row.kind,
        "contract_sha256": row.contract_sha256,
        "determination": row.determination,
        "reviewer": row.reviewer,
        "evidence_artifact_id": row.evidence_artifact_id,
        "reviewed_at": row.reviewed_at.isoformat() if row.reviewed_at else None,
        "revoked_at": row.revoked_at.isoformat() if row.revoked_at else None,
        "active": row.revoked_at is None,
    }


async def progress(db, row):
    payment = await db.get(AutopilotActivationPayment, row.payment_id) if row.payment_id else (
        await db.execute(select(AutopilotActivationPayment).where(
            AutopilotActivationPayment.activation_request_id == row.activation_request_id
        ).order_by(AutopilotActivationPayment.id.desc()).limit(1))
    ).scalar_one_or_none()
    refunds = (await db.execute(select(PilotRefund).where(PilotRefund.engagement_id == row.id).order_by(PilotRefund.id))).scalars().all()
    report = (await db.execute(select(PilotReport).where(PilotReport.engagement_id == row.id))).scalar_one_or_none()
    actions = (await db.execute(select(PilotAction).where(PilotAction.engagement_id == row.id).order_by(PilotAction.id))).scalars().all()
    return {"id": row.id, "vehicle_request_id": row.vehicle_request_id, "status": row.status,
            "contract_current": row.contract_version == contract()["version"] and digest(row.contract_snapshot) == digest(contract()),
            "scope": row.scope_snapshot, "contract": row.contract_snapshot,
            "collection_due_at": row.collection_due_at, "delivery_due_at": row.delivery_due_at,
            "completion_reason": row.completion_reason, "exception_code": row.exception_code,
            "payment_status": payment.status if payment else "not_paid",
            "refund_status": ", ".join(sorted({refund.status for refund in refunds})) if refunds else "not_requested",
            "refunds": [{"reason": refund.reason, "status": refund.status, "amount_cents": refund.amount_cents} for refund in refunds],
            "provider_cost_cents": row.actual_cost_cents, "reserved_cost_cents": row.reserved_cost_cents,
            "owner_minutes": row.owner_minutes, "report_available": bool(report),
            "actions": [{"dealer_id": a.dealer_id, "kind": a.kind, "status": a.status,
                         "attempts": a.attempts, "failure_code": a.failure_code} for a in actions]}


def build_pilot_router(require_buyer, require_operator, require_admin_operator=None):
    router = APIRouter(prefix="/api/pilot", tags=["pilot"])

    async def owned_request(db, request, request_id):
        buyer = await require_buyer(request, db)
        vehicle = (await db.execute(select(VehicleRequest).where(VehicleRequest.id == request_id, VehicleRequest.buyer_id == buyer.id))).scalar_one_or_none()
        if not vehicle:
            raise HTTPException(404, "Request not found")
        return buyer, vehicle

    async def owned_engagement(db, request, engagement_id):
        buyer = await require_buyer(request, db)
        row = (await db.execute(select(PilotEngagement).where(PilotEngagement.id == engagement_id, PilotEngagement.buyer_id == buyer.id))).scalar_one_or_none()
        if not row:
            raise HTTPException(404, "Engagement not found")
        return row

    @router.get("/requests/{request_id}")
    async def request_progress(request_id: int, request: Request, db=Depends(get_db)):
        buyer, vehicle = await owned_request(db, request, request_id)
        row = (await db.execute(select(PilotEngagement).where(PilotEngagement.vehicle_request_id == vehicle.id, PilotEngagement.buyer_id == buyer.id))).scalar_one_or_none()
        return {"engagement": await progress(db, row) if row else None, "contract": contract(), "contract_sha256": digest(contract()), "launch_blockers": await launch_blockers(db)}

    @router.post("/requests/{request_id}/eligibility")
    async def check_eligibility(request_id: int, payload: Intake, request: Request, db=Depends(get_db)):
        buyer, vehicle = await owned_request(db, request, request_id)
        return await eligibility(db, buyer, vehicle, purchase_within_days=payload.purchase_within_days, new_vehicle=payload.new_vehicle)

    @router.post("/requests/{request_id}/accept")
    async def accept(request_id: int, payload: Intake, request: Request, db=Depends(get_db)):
        buyer, vehicle = await owned_request(db, request, request_id)
        for attempt in range(2):
            try:
                row = await accept_contract(db, buyer, vehicle, **payload.model_dump())
                await db.commit()
                return await progress(db, row)
            except PilotBlocked as exc:
                if str(exc) == "contract_accept_retry" and attempt == 0:
                    await db.rollback()
                    buyer, vehicle = await owned_request(db, request, request_id)
                    continue
                if str(exc) == "checkout_expiration_requires_review":
                    # Preserve the provider reconciliation audit and review gate.
                    await db.commit()
                raise HTTPException(409, str(exc)) from exc

    @router.get("/engagements/{engagement_id}")
    async def get_progress(engagement_id: int, request: Request, db=Depends(get_db)):
        return await progress(db, await owned_engagement(db, request, engagement_id))

    @router.post("/engagements/{engagement_id}/cancel")
    async def cancel_engagement(engagement_id: int, request: Request, db=Depends(get_db)):
        buyer = await require_buyer(request, db)
        try:
            row = await locked_engagement(db, engagement_id, buyer.id)
            await cancel(db, row)
            await db.commit()
            return await progress(db, row)
        except PilotBlocked as exc:
            raise HTTPException(404, "Engagement not found") from exc

    async def owned_report(db, request, engagement_id):
        row = await owned_engagement(db, request, engagement_id)
        report = (await db.execute(select(PilotReport).where(PilotReport.engagement_id == row.id, PilotReport.buyer_id == row.buyer_id))).scalar_one_or_none()
        if not report:
            raise HTTPException(404, "Report not available")
        return report

    @router.get("/engagements/{engagement_id}/report")
    async def get_report(engagement_id: int, request: Request, db=Depends(get_db)):
        report = await owned_report(db, request, engagement_id)
        return {"snapshot": report.snapshot, "sha256": report.snapshot_sha256, "lines": report_lines(report.snapshot)}

    @router.get("/engagements/{engagement_id}/report.pdf")
    async def get_pdf(engagement_id: int, request: Request, db=Depends(get_db)):
        report = await owned_report(db, request, engagement_id)
        artifact = await db.get(Artifact, report.artifact_id)
        if not artifact or artifact.buyer_id != report.buyer_id:
            raise HTTPException(404, "Report not available")
        return Response(load_artifact_blob(artifact), media_type="application/pdf", headers={"Cache-Control": "no-store", "Content-Disposition": f'attachment; filename="otdzen-pilot-{engagement_id}.pdf"'})

    @router.get("/operator/launch-reviews")
    async def list_launch_reviews(request: Request, db=Depends(get_db)):
        (require_admin_operator or require_operator)(request)
        current_sha = digest(contract())
        rows = (await db.execute(select(PilotLaunchReview).order_by(PilotLaunchReview.id))).scalars().all()
        return {
            "contract_sha256": current_sha,
            "required_kinds": sorted(LAUNCH_REVIEW_KINDS),
            "launch_blockers": await launch_blockers(db),
            "reviews": [_serialize_launch_review(row) for row in rows],
        }

    @router.post("/operator/launch-reviews")
    async def record_launch_review(payload: LaunchReviewInput, request: Request, db=Depends(get_db)):
        operator_email, operator_name, _role = (require_admin_operator or require_operator)(request)
        kind = payload.kind.strip()
        if kind not in LAUNCH_REVIEW_KINDS:
            raise HTTPException(400, f"kind must be one of {sorted(LAUNCH_REVIEW_KINDS)}")
        determination = payload.determination.strip().lower()
        if determination not in {"approved", "rejected"}:
            raise HTTPException(400, "determination must be approved or rejected")
        current_sha = digest(contract())
        if payload.contract_sha256 and payload.contract_sha256 != current_sha:
            raise HTTPException(409, "contract_sha256 does not match the current pilot contract digest")
        artifact = await db.get(Artifact, payload.evidence_artifact_id)
        if artifact is None:
            raise HTTPException(404, "Evidence artifact not found")

        existing = (await db.execute(select(PilotLaunchReview).where(
            PilotLaunchReview.kind == kind,
            PilotLaunchReview.contract_sha256 == current_sha,
            PilotLaunchReview.determination == determination,
            PilotLaunchReview.reviewer == payload.reviewer.strip(),
            PilotLaunchReview.evidence_artifact_id == payload.evidence_artifact_id,
            PilotLaunchReview.revoked_at.is_(None),
        ))).scalar_one_or_none()
        if existing is not None:
            return {"review": _serialize_launch_review(existing), "replayed": True, "launch_blockers": await launch_blockers(db)}

        row = PilotLaunchReview(
            kind=kind,
            contract_sha256=current_sha,
            determination=determination,
            reviewer=payload.reviewer.strip(),
            evidence_artifact_id=payload.evidence_artifact_id,
            reviewed_at=utc_now(),
        )
        db.add(row)
        await db.flush()
        from services.api.audit import record_audit_event
        await record_audit_event(
            db,
            actor_type="operator",
            actor_id=operator_email or operator_name,
            event_type="pilot.launch_review_recorded",
            entity_type="pilot_launch_review",
            entity_id=str(row.id),
            payload={
                "kind": kind,
                "determination": determination,
                "reviewer": row.reviewer,
                "evidence_artifact_id": row.evidence_artifact_id,
                "contract_sha256": current_sha,
                "external_provider_called": False,
            },
        )
        await db.commit()
        return {"review": _serialize_launch_review(row), "replayed": False, "launch_blockers": await launch_blockers(db)}

    @router.post("/operator/launch-reviews/{review_id}/revoke")
    async def revoke_launch_review(review_id: int, request: Request, db=Depends(get_db)):
        operator_email, operator_name, _role = require_operator(request)
        row = await db.get(PilotLaunchReview, review_id)
        if row is None:
            raise HTTPException(404, "Launch review not found")
        if row.revoked_at is None:
            row.revoked_at = utc_now()
            from services.api.audit import record_audit_event
            await record_audit_event(
                db,
                actor_type="operator",
                actor_id=operator_email or operator_name,
                event_type="pilot.launch_review_revoked",
                entity_type="pilot_launch_review",
                entity_id=str(row.id),
                payload={
                    "kind": row.kind,
                    "contract_sha256": row.contract_sha256,
                    "external_provider_called": False,
                },
            )
            await db.commit()
        return {"review": _serialize_launch_review(row), "launch_blockers": await launch_blockers(db)}

    @router.get("/operator/exceptions")
    async def exceptions(request: Request, db=Depends(get_db)):
        require_operator(request)
        from services.pilot.readiness import worker_readiness
        rows = (await db.execute(select(PilotEngagement).order_by(PilotEngagement.id.desc()).limit(100))).scalars().all()
        return {"launch_blockers": await launch_blockers(db), "configuration_readiness": worker_readiness(), "engagements": [await progress(db, row) for row in rows]}

    @router.get("/operator/refund-recording-failures")
    async def refund_recording_failures(request: Request,
            limit: int = Query(default=50, ge=1, le=100),
            before_id: int | None = Query(default=None, ge=1), db=Depends(get_db)):
        require_operator(request)
        from services.api.main import filter_visible_operator_audit_events
        base = select(AuditEvent).where(
            AuditEvent.event_type == "autopilot.activation_payment_reviewed_refund_confirmed",
            AuditEvent.entity_type == "autopilot_activation_payment").order_by(AuditEvent.id.desc())
        events = []
        cursor = before_id
        # Filter before applying the report limit, without casting historical
        # JSON values (SQLite and PostgreSQL must both require a real false).
        while len(events) <= limit:
            query = base.where(AuditEvent.id < cursor) if cursor is not None else base
            batch = (await db.execute(query.limit(200))).scalars().all()
            if not batch:
                break
            failures = [event for event in batch if isinstance(event.payload_json, dict)
                and event.payload_json.get("pilot_refund_recorded") is False]
            events.extend(await filter_visible_operator_audit_events(db, failures))
            cursor = batch[-1].id
            if len(batch) < 200:
                break
        page = events[:limit]
        return {"events": [{"audit_event_id": event.id, "created_at": event.created_at,
            "payment_id": event.entity_id, "buyer_id": event.buyer_id,
            "activation_request_id": event.payload_json.get("activation_request_id"),
            "recording_reason": event.payload_json.get("pilot_refund_recording_reason"),
            "webhook_event_id": event.payload_json.get("webhook_event_id")} for event in page],
            "next_before_id": page[-1].id if len(events) > limit else None}

    @router.post("/operator/engagements/{engagement_id}/usage")
    async def record_usage(engagement_id: int, payload: UsageInput, request: Request, db=Depends(get_db)):
        require_operator(request)
        row = await locked_engagement(db, engagement_id)
        existing = (await db.execute(select(PilotUsage).where(PilotUsage.idempotency_key == payload.idempotency_key))).scalar_one_or_none()
        if existing:
            if existing.engagement_id != row.id or any(getattr(existing, key) != value for key, value in payload.model_dump().items()):
                raise HTTPException(409, "Idempotency key reused with different usage")
            return {"usage_id": existing.id, "replayed": True}
        if payload.action_id:
            reconciled = (await db.execute(select(PilotUsage.id).where(PilotUsage.action_id == payload.action_id))).first()
            if reconciled:
                raise HTTPException(409, "Action cost already reconciled")
            action = await db.get(PilotAction, payload.action_id)
            if not action or action.engagement_id != row.id:
                raise HTTPException(404, "Action not found")
            row.reserved_cost_cents -= action.reserved_cost_cents
            action.reserved_cost_cents = 0
            action.actual_cost_cents = payload.cost_cents
        row.actual_cost_cents += payload.cost_cents
        row.owner_minutes += payload.owner_minutes
        if row.actual_cost_cents + row.reserved_cost_cents >= row.contract_snapshot["provider_budget_cents"] and not row.completed_at:
            row.status, row.exception_code = "paused", "provider_budget_exhausted"
        record = PilotUsage(engagement_id=row.id, **payload.model_dump())
        db.add(record)
        await db.commit()
        return {"usage_id": record.id, "replayed": False}

    return router
