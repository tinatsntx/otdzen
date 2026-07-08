from __future__ import annotations

import os
from dataclasses import dataclass
from decimal import Decimal
import enum

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.enums import RequestStatus
from packages.db.models import Buyer, VehicleRequest


class BuyerMembershipTier(str, enum.Enum):
    STANDARD = "standard"
    GOLD = "gold"
    PLATINUM = "platinum"
    DIAMOND = "diamond"


FREE_TIER = "free"
PRO_TIER = "pro"
CONCIERGE_TIER = "concierge"


# Keep these as operational entitlement buckets for existing buyer records.
# Public founding launch package copy lives in packages/core/launch_pricing.json.
@dataclass(frozen=True)
class MembershipPlan:
    tier: str
    label: str
    max_active_requests: int
    max_dealer_outreach: int


MEMBERSHIP_PLANS: dict[str, MembershipPlan] = {
    FREE_TIER: MembershipPlan(
        tier=FREE_TIER,
        label="Free",
        max_active_requests=1,
        max_dealer_outreach=3,
    ),
    PRO_TIER: MembershipPlan(
        tier=PRO_TIER,
        label="Pro",
        max_active_requests=5,
        max_dealer_outreach=12,
    ),
    CONCIERGE_TIER: MembershipPlan(
        tier=CONCIERGE_TIER,
        label="Concierge",
        max_active_requests=15,
        max_dealer_outreach=30,
    ),
}


ACTIVE_REQUEST_STATUSES = tuple(
    status
    for status in RequestStatus
    if status not in {RequestStatus.COMPLETED, RequestStatus.ABANDONED}
)


def buyer_membership_tier(
    total_spend: int | float | Decimal,
    lifetime_deals: int,
) -> BuyerMembershipTier:
    spend = float(total_spend)
    if spend >= 10000.0 or lifetime_deals >= 10:
        return BuyerMembershipTier.DIAMOND
    if spend >= 5000.0 or lifetime_deals >= 5:
        return BuyerMembershipTier.PLATINUM
    if spend >= 1000.0 or lifetime_deals >= 2:
        return BuyerMembershipTier.GOLD
    return BuyerMembershipTier.STANDARD


def normalize_membership_tier(value: str | None, *, default: str = FREE_TIER) -> str:
    normalized = (value or "").strip().lower()
    if normalized in MEMBERSHIP_PLANS:
        return normalized
    return default


def default_buyer_membership_tier() -> str:
    configured = os.getenv("OTDZEN_DEFAULT_BUYER_PLAN", "").strip().lower()
    return normalize_membership_tier(configured, default=FREE_TIER)


def get_membership_plan(tier: str | None) -> MembershipPlan:
    normalized = normalize_membership_tier(
        tier, default=default_buyer_membership_tier()
    )
    return MEMBERSHIP_PLANS[normalized]


def get_buyer_membership_plan(buyer: Buyer | None) -> MembershipPlan:
    if buyer is None:
        return get_membership_plan(default_buyer_membership_tier())
    return get_membership_plan(getattr(buyer, "subscription_tier", None))


async def count_active_requests_for_buyer(db: AsyncSession, buyer_id: int) -> int:
    result = await db.execute(
        select(func.count(VehicleRequest.id)).where(
            VehicleRequest.buyer_id == buyer_id,
            VehicleRequest.status.in_(ACTIVE_REQUEST_STATUSES),
        )
    )
    return int(result.scalar_one() or 0)
