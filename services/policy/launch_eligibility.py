from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.time import utc_now
from packages.core.us_states import normalize_us_state_code
from packages.db.models import AutopilotLaunchEligibilityRule


AUTOPILOT_LAUNCH_ELIGIBILITY_STATUSES = {"eligible", "review_required", "blocked", "unknown"}
AUTOPILOT_LAUNCH_ELIGIBILITY_CHANNELS = {
    "email_draft_review",
    "email",
    "webform",
    "sms",
    "voice",
    "live_chat",
    "contact_discovery",
}
AUTOPILOT_DRAFT_REVIEW_CHANNEL = "email_draft_review"
AUTOPILOT_DRAFT_REVIEW_DISCLOSURE_VERSION = "email-v1"
AUTOPILOT_LIVE_DISCLOSURE_VERSION = "email-v2-2026-04"


@dataclass(frozen=True)
class AutopilotLaunchEligibilityDecision:
    status: str
    allowed: bool
    state_code: str | None
    channel: str | None
    disclosure_version: str | None
    reason: str
    matched_rule_id: int | None
    matched_rule_count: int
    operator_message: str
    buyer_safe_message: str
    source: str | None
    evaluated_at: datetime

    def to_payload(self) -> dict[str, Any]:
        payload = asdict(self)
        payload["evaluated_at"] = self.evaluated_at.isoformat()
        return payload


def normalize_launch_eligibility_channel(channel: str | None) -> str | None:
    if channel is None:
        return None
    normalized = channel.strip().lower().replace("-", "_").replace(" ", "_")
    return normalized if normalized in AUTOPILOT_LAUNCH_ELIGIBILITY_CHANNELS else None


def normalize_launch_eligibility_status(status: str | None) -> str:
    normalized = (status or "unknown").strip().lower()
    return normalized if normalized in AUTOPILOT_LAUNCH_ELIGIBILITY_STATUSES else "unknown"


def _normalize_disclosure_version(disclosure_version: str | None) -> str | None:
    normalized = (disclosure_version or "").strip()
    return normalized or None


def _operator_message(status: str, reason: str) -> str:
    if status == "eligible":
        return f"Launch eligibility check only. Eligible for staged review. {reason}"
    if status == "review_required":
        return f"Launch eligibility check only. Needs review before live execution. {reason}"
    if status == "blocked":
        return f"Launch eligibility check only. Blocked by launch policy. {reason}"
    return f"Launch eligibility check only. Unknown eligibility; operator review is required. {reason}"


def _buyer_safe_message(status: str) -> str:
    if status == "eligible":
        return "OTDZEN can continue pre-outreach review for this channel. No outbound action has been performed."
    return (
        "OTDZEN needs operator review before any future live outreach for this channel. "
        "No dealer contact, message, webform, SMS, call, live chat, or contact discovery has been started."
    )


def _unknown_decision(
    *,
    state_code: str | None,
    channel: str | None,
    disclosure_version: str | None,
    reason: str,
    matched_rule_count: int = 0,
) -> AutopilotLaunchEligibilityDecision:
    evaluated_at = utc_now()
    return AutopilotLaunchEligibilityDecision(
        status="unknown",
        allowed=False,
        state_code=state_code,
        channel=channel,
        disclosure_version=disclosure_version,
        reason=reason,
        matched_rule_id=None,
        matched_rule_count=matched_rule_count,
        operator_message=_operator_message("unknown", reason),
        buyer_safe_message=_buyer_safe_message("unknown"),
        source=None,
        evaluated_at=evaluated_at,
    )


def serialize_launch_eligibility_rule(rule: AutopilotLaunchEligibilityRule) -> dict[str, Any]:
    return {
        "id": rule.id,
        "state_code": rule.state_code,
        "channel": rule.channel,
        "status": rule.status,
        "disclosure_version": rule.disclosure_version,
        "reason": rule.reason,
        "source": rule.source,
        "active": bool(rule.active),
        "effective_from": rule.effective_from,
        "effective_to": rule.effective_to,
        "metadata_json": rule.metadata_json or {},
        "created_at": rule.created_at,
        "updated_at": rule.updated_at,
    }


async def list_autopilot_launch_eligibility_rules(
    db: AsyncSession,
    *,
    include_inactive: bool = False,
) -> list[AutopilotLaunchEligibilityRule]:
    query = select(AutopilotLaunchEligibilityRule)
    if not include_inactive:
        query = query.where(AutopilotLaunchEligibilityRule.active.is_(True))
    result = await db.execute(
        query.order_by(
            AutopilotLaunchEligibilityRule.state_code.asc(),
            AutopilotLaunchEligibilityRule.channel.asc(),
            AutopilotLaunchEligibilityRule.disclosure_version.asc(),
            AutopilotLaunchEligibilityRule.id.asc(),
        )
    )
    return list(result.scalars().all())


async def evaluate_autopilot_launch_eligibility(
    db: AsyncSession,
    *,
    state_code: str | None,
    channel: str | None,
    disclosure_version: str | None,
    now: datetime | None = None,
) -> AutopilotLaunchEligibilityDecision:
    normalized_state = normalize_us_state_code(state_code)
    normalized_channel = normalize_launch_eligibility_channel(channel)
    normalized_disclosure = _normalize_disclosure_version(disclosure_version)
    if normalized_state is None:
        return _unknown_decision(
            state_code=None,
            channel=normalized_channel,
            disclosure_version=normalized_disclosure,
            reason="A valid two-letter state code is required before launch eligibility can pass.",
        )
    if normalized_channel is None:
        return _unknown_decision(
            state_code=normalized_state,
            channel=None,
            disclosure_version=normalized_disclosure,
            reason="A supported launch channel is required before launch eligibility can pass.",
        )
    if normalized_disclosure is None:
        return _unknown_decision(
            state_code=normalized_state,
            channel=normalized_channel,
            disclosure_version=None,
            reason="A disclosure version is required before launch eligibility can pass.",
        )

    evaluated_at = now or utc_now()
    result = await db.execute(
        select(AutopilotLaunchEligibilityRule)
        .where(
            AutopilotLaunchEligibilityRule.active.is_(True),
            AutopilotLaunchEligibilityRule.state_code == normalized_state,
            AutopilotLaunchEligibilityRule.channel == normalized_channel,
            or_(
                AutopilotLaunchEligibilityRule.disclosure_version == normalized_disclosure,
                AutopilotLaunchEligibilityRule.disclosure_version.is_(None),
            ),
            or_(
                AutopilotLaunchEligibilityRule.effective_from.is_(None),
                AutopilotLaunchEligibilityRule.effective_from <= evaluated_at,
            ),
            or_(
                AutopilotLaunchEligibilityRule.effective_to.is_(None),
                AutopilotLaunchEligibilityRule.effective_to > evaluated_at,
            ),
        )
        .order_by(
            AutopilotLaunchEligibilityRule.disclosure_version.desc(),
            AutopilotLaunchEligibilityRule.effective_from.desc(),
            AutopilotLaunchEligibilityRule.id.desc(),
        )
    )
    matches = list(result.scalars().all())
    if not matches:
        return _unknown_decision(
            state_code=normalized_state,
            channel=normalized_channel,
            disclosure_version=normalized_disclosure,
            reason="No active launch eligibility rule matched this state, channel, and disclosure version.",
        )
    if len(matches) > 1:
        return _unknown_decision(
            state_code=normalized_state,
            channel=normalized_channel,
            disclosure_version=normalized_disclosure,
            reason=(
                "Multiple active launch eligibility rules matched this state, channel, "
                "and disclosure version; eligibility fails closed until the overlap is resolved."
            ),
            matched_rule_count=len(matches),
        )

    rule = matches[0]
    status = normalize_launch_eligibility_status(rule.status)
    reason = (rule.reason or "").strip() or f"Matched launch eligibility rule #{rule.id}."
    return AutopilotLaunchEligibilityDecision(
        status=status,
        allowed=status == "eligible",
        state_code=normalized_state,
        channel=normalized_channel,
        disclosure_version=normalized_disclosure,
        reason=reason,
        matched_rule_id=rule.id,
        matched_rule_count=len(matches),
        operator_message=_operator_message(status, reason),
        buyer_safe_message=_buyer_safe_message(status),
        source=rule.source,
        evaluated_at=evaluated_at,
    )
