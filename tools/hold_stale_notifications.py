"""Explicit, audited notification quarantine; never sends or deletes messages."""
import argparse
import asyncio
import json
from datetime import datetime
from sqlalchemy import select
from packages.db.database import AsyncSessionLocal
from packages.db.models import BuyerNotificationDelivery
from services.api.audit import record_audit_event


async def main(args):
    cutoff = datetime.fromisoformat(args.created_before)
    async with AsyncSessionLocal() as db:
        rows = (await db.execute(select(BuyerNotificationDelivery).where(
            BuyerNotificationDelivery.status.in_(["pending", "sending"]),
            BuyerNotificationDelivery.created_at < cutoff,
        ).with_for_update())).scalars().all()
        ids = [row.id for row in rows]
        if args.apply:
            if args.expected_count is None or len(rows) != args.expected_count:
                raise RuntimeError("Queue changed; inspect again before applying")
            for row in rows:
                row.status = "failed"
                row.next_attempt_at = row.claimed_at = None
                row.failure_code = "stale_notification_requires_review"
            await record_audit_event(db, actor_type="system", actor_id="pilot_notification_reconciliation",
                event_type="buyer_notifications.stale_queue_held", entity_type="buyer_notification_delivery",
                entity_id=",".join(map(str, ids)), payload={"delivery_ids": ids, "created_before": args.created_before,
                                                         "external_provider_called": False, "deleted": False})
            await db.commit()
        print(json.dumps({"applied": args.apply, "held_count": len(rows), "delivery_ids": ids, "external_provider_calls": 0}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--created-before", required=True)
    parser.add_argument("--expected-count", type=int)
    parser.add_argument("--apply", action="store_true")
    asyncio.run(main(parser.parse_args()))
