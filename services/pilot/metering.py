"""Route ai_runtime usage into PilotUsage per engagement and release reserves."""
from __future__ import annotations

import contextvars
import math
from typing import Any

from sqlalchemy import select

from packages.db.pilot_models import PilotAction, PilotEngagement, PilotUsage
from services.ai_runtime import CALL_EVENTS

# Conservative blended cents-per-1k-token estimates by workload. These feed
# PilotUsage.cost_cents so engagement budgets reflect real model spend.
AI_RATE_CENTS_PER_1K_TOKENS: dict[str, int] = {
    "parser": 3,
    "vision": 6,
    "catalog": 4,
    "zenguide_answer": 4,
    "zenguide_structured": 8,
    "pricing_guidance": 8,
    "dealer_discovery": 8,
    "dealer_inventory": 8,
    "voice": 10,
    "identity": 2,
}
DEFAULT_RATE_CENTS_PER_1K = 4


def price_ai_call_event(event: dict[str, Any]) -> int:
    usage = event.get("usage") if isinstance(event.get("usage"), dict) else {}
    input_tokens = int(usage.get("input_tokens") or usage.get("prompt_tokens") or 0)
    output_tokens = int(usage.get("output_tokens") or usage.get("completion_tokens") or 0)
    reasoning_tokens = int(usage.get("reasoning_tokens") or 0)
    total = input_tokens + output_tokens + reasoning_tokens
    if total <= 0:
        return 0
    rate = AI_RATE_CENTS_PER_1K_TOKENS.get(
        str(event.get("workload") or ""), DEFAULT_RATE_CENTS_PER_1K
    )
    return max(1, math.ceil(total * rate / 1000))


class ai_metered_scope:
    """Context manager that captures ai_runtime call events for a unit of work."""

    def __init__(self) -> None:
        self._token: contextvars.Token | None = None
        self.events: list[dict[str, Any]] = []

    def __enter__(self) -> "ai_metered_scope":
        existing = CALL_EVENTS.get()
        self.events = existing if existing is not None else []
        self._token = CALL_EVENTS.set(self.events)
        return self

    def __exit__(self, *exc_info: Any) -> None:
        if self._token is not None:
            CALL_EVENTS.reset(self._token)


def drain_events(scope: ai_metered_scope) -> list[dict[str, Any]]:
    return list(scope.events)


async def reconcile_action_usage(
    db,
    *,
    engagement: PilotEngagement,
    action: PilotAction,
    events: list[dict[str, Any]],
) -> PilotUsage | None:
    """Write one PilotUsage row for the action's measured AI spend and release
    the action's cost reserve back to the engagement budget."""
    cost_cents = sum(price_ai_call_event(event) for event in events)
    if cost_cents <= 0:
        return None
    idempotency_key = f"pilot-ai:{action.id}"
    existing = (
        await db.execute(
            select(PilotUsage).where(PilotUsage.idempotency_key == idempotency_key)
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing
    workloads = sorted({str(e.get("workload") or "unknown") for e in events})
    usage = PilotUsage(
        engagement_id=engagement.id,
        action_id=action.id,
        idempotency_key=idempotency_key,
        cost_cents=cost_cents,
        owner_minutes=0,
        source_reference=f"ai:{','.join(workloads)[:120]}",
    )
    db.add(usage)
    engagement.actual_cost_cents += cost_cents
    released = int(action.reserved_cost_cents or 0)
    if released:
        action.reserved_cost_cents = 0
        engagement.reserved_cost_cents = max(0, engagement.reserved_cost_cents - released)
    await db.flush()
    return usage
