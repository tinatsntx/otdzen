"""Data retention sweeps.

Purges high-volume operational records past their retention window so the
database doesn't grow unboundedly. Windows are env-configurable:

- ``OTDZEN_DELIVERY_EVENT_RETENTION_DAYS`` (default 90): ``email_delivery_events``
- ``OTDZEN_WEBHOOK_RECEIPT_RETENTION_DAYS`` (default 30):
  ``authenticated_webhook_receipts`` — replay protection only needs recent
  delivery windows.
"""

from __future__ import annotations

import os
from datetime import timedelta
from typing import Any

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.time import utc_now
from packages.db.models import AuthenticatedWebhookReceipt, EmailDeliveryEvent


def _retention_days(env_name: str, default: int) -> int:
    raw = os.getenv(env_name, "").strip()
    if not raw:
        return default
    try:
        return max(int(raw), 1)
    except ValueError:
        return default


async def run_data_retention_iteration(db: AsyncSession) -> dict[str, Any]:
    now = utc_now()
    delivery_cutoff = now - timedelta(
        days=_retention_days("OTDZEN_DELIVERY_EVENT_RETENTION_DAYS", 90)
    )
    receipt_cutoff = now - timedelta(
        days=_retention_days("OTDZEN_WEBHOOK_RECEIPT_RETENTION_DAYS", 30)
    )

    delivery_result = await db.execute(
        delete(EmailDeliveryEvent).where(EmailDeliveryEvent.created_at < delivery_cutoff)
    )
    receipt_result = await db.execute(
        delete(AuthenticatedWebhookReceipt).where(
            AuthenticatedWebhookReceipt.created_at < receipt_cutoff
        )
    )
    await db.commit()
    return {
        "email_delivery_events": delivery_result.rowcount or 0,
        "authenticated_webhook_receipts": receipt_result.rowcount or 0,
    }
