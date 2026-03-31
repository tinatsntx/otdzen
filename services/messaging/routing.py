from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.db.models import (
    Conversation,
    Dealer,
    DealerContactPoint,
    MaskedNumberBinding,
    RouteStrategy,
    WebformRecipe,
)


def canonical_dealer_domain(*, email: str | None = None, endpoint_url: str | None = None, fallback: str | None = None) -> str | None:
    if email and "@" in email:
        return email.split("@", 1)[1].strip().lower() or None
    if endpoint_url:
        parsed = urlparse(endpoint_url)
        hostname = (parsed.netloc or parsed.path).strip().lower()
        return hostname.replace("www.", "") or None
    normalized = (fallback or "").strip().lower()
    return normalized.replace("www.", "") or None


@dataclass(frozen=True)
class RouteSelection:
    contact_point: DealerContactPoint
    channel: str
    score: float
    rationale: list[str]
    matched_recipe_id: int | None = None


async def seed_contact_points_for_dealer(db: AsyncSession, dealer: Dealer) -> list[DealerContactPoint]:
    existing_result = await db.execute(
        select(DealerContactPoint)
        .where(DealerContactPoint.dealer_id == dealer.id)
        .order_by(DealerContactPoint.route_priority.asc(), DealerContactPoint.id.asc())
    )
    existing_points = existing_result.scalars().all()

    def _has_point(channel: str, *, contact_value: str | None = None, endpoint_url: str | None = None) -> bool:
        for point in existing_points:
            if point.channel != channel:
                continue
            if contact_value and point.contact_value == contact_value:
                return True
            if endpoint_url and point.endpoint_url == endpoint_url:
                return True
        return False

    if dealer.contact_email and not _has_point("email", contact_value=dealer.contact_email.strip().lower()):
        point = DealerContactPoint(
            dealer_id=dealer.id,
            channel="email",
            label="primary_email",
            contact_value=dealer.contact_email.strip().lower(),
            contact_role="internet_sales",
            route_priority=10,
            score=max(float(dealer.response_score or 0.0), 0.6),
            discovery_source="dealer_record",
            metadata_json={"source_field": "dealers.contact_email"},
            is_active=True,
        )
        db.add(point)
        existing_points.append(point)

    domain = canonical_dealer_domain(fallback=dealer.primary_domain)
    if domain:
        root_url = f"https://{domain}"
        if not _has_point("webform", endpoint_url=root_url):
            point = DealerContactPoint(
                dealer_id=dealer.id,
                channel="webform",
                label="website_root",
                endpoint_url=root_url,
                contact_role="website_contact",
                route_priority=40,
                score=0.35,
                discovery_source="dealer_domain_seed",
                metadata_json={"dealer_domain": domain, "requires_recipe": True},
                is_active=True,
            )
            db.add(point)
            existing_points.append(point)

    await db.flush()
    return sorted(existing_points, key=lambda point: (point.route_priority or 100, point.id or 0))


async def find_recipe_for_contact_point(
    db: AsyncSession,
    *,
    dealer: Dealer,
    contact_point: DealerContactPoint,
) -> WebformRecipe | None:
    if contact_point.channel != "webform":
        return None

    domain = canonical_dealer_domain(
        email=contact_point.contact_value,
        endpoint_url=contact_point.endpoint_url,
        fallback=(contact_point.metadata_json or {}).get("dealer_domain") or dealer.primary_domain,
    )
    filters = [WebformRecipe.dealer_id == dealer.id]
    if domain:
        filters.append(WebformRecipe.dealer_domain == domain)
    recipe_result = await db.execute(
        select(WebformRecipe)
        .where(
            WebformRecipe.active.is_(True),
            or_(*filters),
        )
        .order_by(WebformRecipe.dealer_id.desc(), WebformRecipe.id.desc())
        .limit(1)
    )
    return recipe_result.scalar_one_or_none()


async def _score_contact_point(
    db: AsyncSession,
    *,
    dealer: Dealer,
    conversation: Conversation,
    contact_point: DealerContactPoint,
    preferred_channel: str | None,
    has_masked_binding: bool,
) -> RouteSelection:
    channel = (contact_point.channel or "").strip().lower()
    rationale: list[str] = []
    score = 0.0
    matched_recipe_id: int | None = None

    if not contact_point.is_active:
        return RouteSelection(contact_point=contact_point, channel=channel, score=-1.0, rationale=["inactive"])

    if channel == "email":
        if contact_point.contact_value and "@" in contact_point.contact_value:
            score += 0.95
            rationale.append("deliverable_email")
        if conversation.dealer_email and contact_point.contact_value == conversation.dealer_email:
            score += 0.2
            rationale.append("conversation_specific_email")
        elif dealer.contact_email and contact_point.contact_value == dealer.contact_email:
            score += 0.1
            rationale.append("dealer_primary_email")
    elif channel == "webform":
        if contact_point.endpoint_url:
            score += 0.5
            rationale.append("has_endpoint")
        recipe = await find_recipe_for_contact_point(db, dealer=dealer, contact_point=contact_point)
        if recipe is not None:
            score += 0.25
            matched_recipe_id = recipe.id
            rationale.append("recipe_available")
        else:
            rationale.append("recipe_missing")
    elif channel == "sms":
        if has_masked_binding:
            score += 0.6
            rationale.append("masked_binding_active")
        if contact_point.contact_value:
            score += 0.1
            rationale.append("dealer_sms_known")
    else:
        rationale.append("unsupported_channel")
        score -= 1.0

    if preferred_channel and preferred_channel == channel:
        score += 0.15
        rationale.append("preferred_channel")

    score += min(max(float(contact_point.score or 0.0), 0.0), 1.0) * 0.15
    score += max(0, 100 - int(contact_point.route_priority or 100)) / 1000.0
    return RouteSelection(
        contact_point=contact_point,
        channel=channel,
        score=round(score, 4),
        rationale=rationale,
        matched_recipe_id=matched_recipe_id,
    )


async def select_route_strategy(
    db: AsyncSession,
    *,
    conversation: Conversation,
    dealer: Dealer,
    preferred_channel: str | None = None,
    force_contact_point_id: int | None = None,
) -> tuple[RouteStrategy, DealerContactPoint]:
    contact_points = await seed_contact_points_for_dealer(db, dealer)
    binding_result = await db.execute(
        select(MaskedNumberBinding.id)
        .where(
            MaskedNumberBinding.conversation_id == conversation.id,
            MaskedNumberBinding.status == "active",
        )
        .limit(1)
    )
    has_masked_binding = binding_result.scalar_one_or_none() is not None

    if force_contact_point_id is not None:
        forced = next((point for point in contact_points if point.id == force_contact_point_id), None)
        if forced is None:
            raise ValueError("Forced contact point is not available for this dealer")
        selection = await _score_contact_point(
            db,
            dealer=dealer,
            conversation=conversation,
            contact_point=forced,
            preferred_channel=preferred_channel,
            has_masked_binding=has_masked_binding,
        )
    else:
        scored = [
            await _score_contact_point(
                db,
                dealer=dealer,
                conversation=conversation,
                contact_point=point,
                preferred_channel=preferred_channel,
                has_masked_binding=has_masked_binding,
            )
            for point in contact_points
        ]
        valid = [item for item in scored if item.score >= 0]
        if not valid:
            raise ValueError("No active contact points are available for routing")
        selection = max(valid, key=lambda item: (item.score, -int(item.contact_point.route_priority or 100), -(item.contact_point.id or 0)))

    strategy = RouteStrategy(
        conversation_id=conversation.id,
        dealer_id=dealer.id if dealer.id else None,
        selected_contact_point_id=selection.contact_point.id,
        channel=selection.channel,
        strategy_type="best_available",
        score=selection.score,
        rationale_json=selection.rationale,
        policy_status="ready",
    )
    db.add(strategy)
    await db.flush()

    conversation.route_strategy_id = strategy.id
    conversation.channel_strategy = selection.channel
    conversation.preferred_record_channel = "email" if selection.channel in {"webform", "sms"} else selection.channel
    return strategy, selection.contact_point
