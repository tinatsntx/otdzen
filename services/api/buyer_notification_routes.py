from __future__ import annotations

from html import escape

from fastapi import APIRouter, Depends, Query
from fastapi.responses import HTMLResponse
from sqlalchemy.ext.asyncio import AsyncSession

from packages.db.database import get_db
from services.messaging.buyer_notifications import (
    read_unsubscribe_token,
    unsubscribe_buyer,
)


def build_buyer_notification_router() -> APIRouter:
    router = APIRouter(
        prefix="/api/public/notification-unsubscribe",
        tags=["buyer-notifications"],
    )

    @router.get("", response_class=HTMLResponse)
    async def confirm_unsubscribe(
        token: str = Query(..., min_length=20, max_length=2048),
    ) -> HTMLResponse:
        if read_unsubscribe_token(token) is None:
            return _page(
                "This unsubscribe link is invalid or has expired.",
                status_code=400,
            )
        safe_token = escape(token, quote=True)
        return _page(
            "Stop OTDZEN buyer update emails?",
            body=(
                "<p>You can turn off new quote, pending approval, and run "
                "completion emails for this account.</p>"
                f'<form method="post" action="?token={safe_token}">'
                '<button type="submit">Unsubscribe</button></form>'
            ),
        )

    @router.post("", response_class=HTMLResponse)
    async def apply_unsubscribe(
        token: str = Query(..., min_length=20, max_length=2048),
        db: AsyncSession = Depends(get_db),
    ) -> HTMLResponse:
        preference = await unsubscribe_buyer(db, token=token)
        if preference is None:
            return _page(
                "This unsubscribe link is invalid or has expired.",
                status_code=400,
            )
        return _page(
            "You are unsubscribed.",
            body=(
                "<p>OTDZEN will no longer send buyer update emails to this "
                "account. You can still see every update in your workspace.</p>"
            ),
        )

    return router


def _page(
    title: str,
    *,
    body: str = "",
    status_code: int = 200,
) -> HTMLResponse:
    safe_title = escape(title)
    return HTMLResponse(
        status_code=status_code,
        content=(
            "<!doctype html><html lang=\"en\"><head>"
            "<meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
            f"<title>{safe_title}</title></head>"
            "<body style=\"font-family:Arial,sans-serif;max-width:620px;"
            "margin:48px auto;padding:0 20px;color:#0F172A;\">"
            f"<h1>{safe_title}</h1>{body}</body></html>"
        ),
    )


__all__ = ["build_buyer_notification_router"]
