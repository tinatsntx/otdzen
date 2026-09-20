"""Bounded, authenticated pilot ingest; route/version omissions fail closed."""

import base64
import binascii
from collections.abc import Awaitable, Callable
from datetime import timedelta
import hashlib
import json
import logging
import os
import re
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy import func, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.time import utc_now
from packages.db.database import get_db
from packages.db.models import Buyer, UserReport
from services.api.security import get_allowed_origins
from services.api.user_report_delivery import DeliveryFailed, DeliveryUnavailable, create_issue, delivery_config

logger = logging.getLogger("otdzen.user_reports")
MAX_SCREENSHOT_BYTES = 4 * 1024 * 1024
MAX_BODY_BYTES = 6 * 1024 * 1024
MAX_REPORTS_PER_HOUR = 5
MAX_DELIVERY_ATTEMPTS = 3
RETRY_SECONDS = 30
RequireBuyer = Callable[[Request, AsyncSession], Awaitable[Buyer]]
RequireOperator = Callable[[Request], tuple[str, str, str]]


class Screenshot(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    contentType: Literal["image/png", "image/jpeg"]
    base64: str = Field(min_length=1, max_length=4 * ((MAX_SCREENSHOT_BYTES + 2) // 3))


class ReportPayload(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    route: str = Field(min_length=1, max_length=2048)
    appVersion: str = Field(min_length=1, max_length=100)
    note: str = Field(default="", max_length=1000)
    platform: Literal["web", "ios", "android"]
    screenshot: Screenshot

    @field_validator("route")
    @classmethod
    def valid_route(cls, value: str) -> str:
        if not re.fullmatch(r"/(?!/)[^\s?#\\\x00-\x1f\x7f]*", value):
            raise ValueError("A pathname without query parameters or a fragment is required")
        return value

    @field_validator("appVersion")
    @classmethod
    def valid_version(cls, value: str) -> str:
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+\-]{0,99}", value):
            raise ValueError("An app version or build identifier is required")
        return value


def _enabled() -> None:
    if os.getenv("OTDZEN_USER_REPORTS_ENABLED", "false").lower() != "true":
        raise HTTPException(404, "Not found")


async def _payload(request: Request) -> tuple[ReportPayload, bytes]:
    if request.headers.get("content-type", "").split(";", 1)[0].strip() != "application/json":
        raise HTTPException(415, "Use application/json")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_BODY_BYTES:
            raise HTTPException(413, "Screenshot is too large")
        body.extend(chunk)
    try:
        payload = ReportPayload.model_validate_json(bytes(body))
        screenshot = base64.b64decode(payload.screenshot.base64, validate=True)
    except (ValidationError, ValueError, binascii.Error):
        # Pydantic errors contain inputs: do not reflect/log notes or image blobs.
        raise HTTPException(422, "A screenshot, route, appVersion and platform are required; check field formats and limits") from None
    if not screenshot or len(screenshot) > MAX_SCREENSHOT_BYTES:
        raise HTTPException(413, "Screenshot must be between 1 byte and 4 MiB")
    png = screenshot.startswith(b"\x89PNG\r\n\x1a\n") and screenshot[12:16] == b"IHDR" and screenshot.endswith(b"IEND\xaeB`\x82")
    jpeg = screenshot.startswith(b"\xff\xd8\xff") and screenshot.endswith(b"\xff\xd9")
    if not ((payload.screenshot.contentType == "image/png" and png) or (payload.screenshot.contentType == "image/jpeg" and jpeg)):
        raise HTTPException(422, "Attach a PNG or JPEG screenshot")
    return payload, screenshot


def _receipt(report: UserReport, status_code: int = 200) -> JSONResponse:
    return JSONResponse({"reportId": report.id, "status": "submitted"}, status_code=status_code,
                        headers={"Cache-Control": "no-store"})


def _pending(report: UserReport) -> None:
    raise HTTPException(503, {
        "code": "delivery_pending", "reportId": report.id,
        "message": "Your report is saved, but delivery is unconfirmed. Keep this draft and retry to check its status.",
    }, headers={"Retry-After": str(RETRY_SECONDS)})


def build_user_report_router(require_buyer: RequireBuyer, require_operator: RequireOperator) -> APIRouter:
    router = APIRouter(prefix="/api/user-reports", tags=["user-reports"])

    @router.post("")
    async def submit(request: Request, db: AsyncSession = Depends(get_db)):
        try:
            return await ingest(request, db)
        except SQLAlchemyError:
            # SQLAlchemy exception text can include INSERT parameters (evidence).
            # Also preserve ambiguous delivery if the post-send receipt write fails.
            await db.rollback()
            raise HTTPException(503, {
                "code": "delivery_pending",
                "message": "Delivery could not be confirmed. Keep this draft and retry.",
            }) from None

    async def ingest(request: Request, db: AsyncSession):
        _enabled()
        # Same-origin proxy checks are repeated here for direct cookie clients.
        origin = request.headers.get("origin")
        if (origin and origin not in get_allowed_origins()) or request.headers.get("sec-fetch-site") == "cross-site":
            raise HTTPException(403, "Invalid report origin")
        buyer = await require_buyer(request, db)
        try:
            key = str(UUID(request.headers.get("idempotency-key", "")))
        except ValueError:
            raise HTTPException(422, "A UUID Idempotency-Key is required") from None
        payload, screenshot = await _payload(request)
        metadata = payload.model_dump(exclude={"screenshot"})
        metadata["screenshotSha256"] = hashlib.sha256(screenshot).hexdigest()
        fingerprint = hashlib.sha256(json.dumps(metadata, sort_keys=True).encode()).hexdigest()

        # Serialize reservations per buyer across API workers. A no-op UPDATE also
        # takes the write lock on SQLite, where SELECT FOR UPDATE is ignored.
        await db.execute(update(Buyer).where(Buyer.id == buyer.id).values(id=Buyer.id))
        report = (await db.execute(select(UserReport).where(
            UserReport.buyer_id == buyer.id, UserReport.idempotency_key == key,
        ))).scalar_one_or_none()
        if report:
            if report.request_sha256 != fingerprint:
                raise HTTPException(409, "This Idempotency-Key belongs to a different report")
            if report.status == "sent":
                return _receipt(report)
            if report.status != "failed":
                _pending(report)
            elapsed = (utc_now() - report.attempted_at).total_seconds()
            if report.attempt_count >= MAX_DELIVERY_ATTEMPTS:
                raise HTTPException(409, {
                    "code": "delivery_failed", "reportId": report.id,
                    "message": "This report could not be delivered after three attempts. Contact support with this report reference: " + report.id,
                })
            if elapsed < RETRY_SECONDS:
                raise HTTPException(429, "Please wait before retrying this report", headers={"Retry-After": str(RETRY_SECONDS)})
        try:
            config = delivery_config()
        except DeliveryUnavailable:
            raise HTTPException(503, "Problem reporting is temporarily unavailable. Your draft has been kept.") from None
        if report and report.provider != config.provider:
            raise HTTPException(503, "The original report destination is unavailable")
        if report is None:
            count = await db.scalar(select(func.count()).select_from(UserReport).where(
                UserReport.buyer_id == buyer.id, UserReport.created_at > utc_now() - timedelta(hours=1),
            ))
            if count >= MAX_REPORTS_PER_HOUR:
                raise HTTPException(429, "Report limit reached. Please try again in an hour.", headers={"Retry-After": "3600"})
            report = UserReport(
                id=str(uuid4()), buyer_id=buyer.id, idempotency_key=key,
                request_sha256=fingerprint, route=payload.route, app_version=payload.appVersion,
                platform=payload.platform, note=payload.note,
                screenshot_content_type=payload.screenshot.contentType, screenshot_bytes=screenshot,
                provider=config.provider, status="sending", attempt_count=1,
            )
            db.add(report)
        else:
            report.status = "sending"
            report.attempt_count += 1
            report.attempted_at = utc_now()
        await db.commit()

        if config.provider == "github":
            logger.info("user_report_github_fallback report_id=%s", report.id)
        try:
            report.issue_id = await create_issue(report, config)
        except DeliveryFailed as exc:
            report.status = "unknown" if exc.unknown else "failed"
            await db.commit()
            logger.warning("user_report_delivery_failed report_id=%s provider=%s status=%s", report.id, report.provider, report.status)
            if exc.unknown:
                _pending(report)
            raise HTTPException(503, "Could not send your report. Your draft has been kept; retry shortly.", headers={"Retry-After": str(RETRY_SECONDS)}) from None
        report.status = "sent"
        await db.commit()
        return _receipt(report, 201)

    @router.get("/{report_id}/screenshot")
    async def screenshot(report_id: UUID, request: Request, db: AsyncSession = Depends(get_db)):
        # Existing evidence stays reviewable if new submissions are disabled.
        query = select(UserReport).where(UserReport.id == str(report_id))
        try:
            require_operator(request)
        except HTTPException:
            buyer = await require_buyer(request, db)
            query = query.where(UserReport.buyer_id == buyer.id)
        report = (await db.execute(query)).scalar_one_or_none()
        if report is None:
            raise HTTPException(404, "Not found")
        extension = "png" if report.screenshot_content_type == "image/png" else "jpg"
        return Response(report.screenshot_bytes, media_type=report.screenshot_content_type, headers={
            "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff",
            "Content-Disposition": f'inline; filename="report-{report.id}.{extension}"',
            "Content-Security-Policy": "default-src 'none'; sandbox",
        })

    return router
