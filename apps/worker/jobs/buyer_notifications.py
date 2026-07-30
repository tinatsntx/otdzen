from __future__ import annotations

from packages.db.database import AsyncSessionLocal
from services.messaging.buyer_notifications import (
    buyer_notification_loop_seconds,
    run_buyer_notification_iteration,
)


async def run_buyer_notification_worker_iteration() -> dict[str, int]:
    async with AsyncSessionLocal() as db:
        result = await run_buyer_notification_iteration(db)
        return result.to_payload()


__all__ = [
    "buyer_notification_loop_seconds",
    "run_buyer_notification_worker_iteration",
]
