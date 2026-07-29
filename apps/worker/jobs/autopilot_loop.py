from __future__ import annotations

import os

from packages.db.database import AsyncSessionLocal
from services.orchestrator.autopilot_dispatch_executor import (
    StubEmailTransport,
)
from services.orchestrator.autopilot_loop import run_autopilot_loop_iteration


_STUB_TRANSPORT = StubEmailTransport()


def autopilot_loop_seconds() -> float:
    raw = os.getenv("OTDZEN_AUTOPILOT_LOOP_SECONDS", "60").strip()
    try:
        return max(float(raw), 1.0)
    except ValueError:
        return 60.0


async def run_autopilot_worker_iteration() -> dict[str, int]:
    async with AsyncSessionLocal() as db:
        result = await run_autopilot_loop_iteration(
            db,
            transport=_STUB_TRANSPORT,
        )
        return {
            "runs_seen": result.runs_seen,
            "touches_scheduled": result.touches_scheduled,
            "touches_sent": result.touches_sent,
            "approval_gates_created": result.approval_gates_created,
            "targets_terminal": result.targets_terminal,
            "deferred_outside_business_hours": (
                result.deferred_outside_business_hours
            ),
            "blocked": result.blocked,
            "external_provider_calls": 0,
        }


__all__ = [
    "autopilot_loop_seconds",
    "run_autopilot_worker_iteration",
]
