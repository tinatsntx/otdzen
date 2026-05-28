from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.time import utc_now
from packages.db.models import AutomationRecoveryAction
from packages.schemas.core import AutomationRecoveryActionOut


ACTION_ALIASES = {
    "retry_failed_email_or_draft": "prepare_email_retry_draft",
    "prepare_webform_retry": "prepare_webform_retry_plan",
    "prepare_sms_bridge_followup": "prepare_sms_followup_plan",
    "prepare_voice_contact_retry": "prepare_voice_contact_plan",
    "rerun_contact_discovery": "prepare_contact_discovery_plan",
    "mark_policy_blocked_no_action": "policy_blocked_no_action",
}
EXECUTABLE_ACTIONS = {
    "refresh_route_strategy",
    "prepare_email_retry_draft",
    "policy_blocked_no_action",
    "wait_for_dealer",
    "operator_review",
}
PLAN_ONLY_ACTIONS = {
    "prepare_contact_discovery_plan",
    "prepare_webform_retry_plan",
    "prepare_sms_followup_plan",
    "prepare_voice_contact_plan",
}
SUPPORTED_ACTIONS = EXECUTABLE_ACTIONS | PLAN_ONLY_ACTIONS


@dataclass(frozen=True)
class RecoveryPlan:
    action_type: str
    channel: str | None
    status: str
    reason: str
    executable: bool
    requires_policy_check: bool
    recommended_next_step: str


def normalize_recovery_action_type(value: str | None) -> str:
    normalized = (value or "").strip().lower().replace("-", "_")
    if not normalized:
        return "operator_review"
    return ACTION_ALIASES.get(normalized, normalized)


def default_channel_for_action(action_type: str, explicit_channel: str | None = None) -> str | None:
    explicit = (explicit_channel or "").strip().lower() or None
    if explicit:
        return explicit
    mapping = {
        "prepare_email_retry_draft": "email",
        "prepare_webform_retry_plan": "webform",
        "prepare_sms_followup_plan": "sms",
        "prepare_voice_contact_plan": "voice",
        "prepare_contact_discovery_plan": "contact_discovery",
    }
    return mapping.get(action_type)


def build_recovery_plan(action_type: str, *, channel: str | None = None, reason: str | None = None) -> RecoveryPlan:
    action_type = normalize_recovery_action_type(action_type)
    resolved_channel = default_channel_for_action(action_type, channel)
    if action_type not in SUPPORTED_ACTIONS:
        return RecoveryPlan(
            action_type=action_type,
            channel=resolved_channel,
            status="blocked",
            reason=f"Unsupported recovery action: {action_type}",
            executable=False,
            requires_policy_check=False,
            recommended_next_step="operator_review",
        )
    if action_type in PLAN_ONLY_ACTIONS:
        return RecoveryPlan(
            action_type=action_type,
            channel=resolved_channel,
            status="planned",
            reason=reason or "Plan-only until a safe existing execution hook is selected.",
            executable=False,
            requires_policy_check=True,
            recommended_next_step="operator_review",
        )
    return RecoveryPlan(
        action_type=action_type,
        channel=resolved_channel,
        status="planned",
        reason=reason or "Recovery can be executed through an existing safe path.",
        executable=True,
        requires_policy_check=action_type == "prepare_email_retry_draft",
        recommended_next_step="execute_recovery_action",
    )


def recovery_plan_payload(plan: RecoveryPlan, metadata: dict[str, Any] | None = None) -> dict[str, Any]:
    return {
        "action_type": plan.action_type,
        "channel": plan.channel,
        "status": plan.status,
        "reason": plan.reason,
        "executable": plan.executable,
        "requires_policy_check": plan.requires_policy_check,
        "recommended_next_step": plan.recommended_next_step,
        "metadata": metadata or {},
    }


async def get_recovery_action_by_idempotency_key(
    db: AsyncSession,
    idempotency_key: str,
) -> AutomationRecoveryAction | None:
    result = await db.execute(
        select(AutomationRecoveryAction)
        .where(AutomationRecoveryAction.idempotency_key == idempotency_key)
        .limit(1)
    )
    return result.scalar_one_or_none()


async def create_or_get_recovery_action(
    db: AsyncSession,
    *,
    idempotency_key: str,
    action_type: str,
    channel: str | None,
    status: str,
    operator_email: str,
    dry_run: bool,
    reason: str | None,
    plan_json: dict[str, Any],
    vehicle_request_id: int | None = None,
    conversation_id: int | None = None,
    dealer_id: int | None = None,
    message_id: int | None = None,
) -> tuple[AutomationRecoveryAction, bool]:
    existing = await get_recovery_action_by_idempotency_key(db, idempotency_key)
    if existing is not None:
        return existing, False

    action = AutomationRecoveryAction(
        idempotency_key=idempotency_key,
        action_type=action_type,
        channel=channel,
        status=status,
        vehicle_request_id=vehicle_request_id,
        conversation_id=conversation_id,
        dealer_id=dealer_id,
        message_id=message_id,
        requested_by_operator=operator_email,
        dry_run=dry_run,
        reason=reason,
        plan_json=plan_json,
        result_json={},
        policy_decision_json={},
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    db.add(action)
    await db.flush()
    return action, True


def serialize_recovery_action(action: AutomationRecoveryAction) -> AutomationRecoveryActionOut:
    return AutomationRecoveryActionOut(
        id=action.id,
        idempotency_key=action.idempotency_key,
        action_type=action.action_type,
        channel=action.channel,
        status=action.status,
        vehicle_request_id=action.vehicle_request_id,
        conversation_id=action.conversation_id,
        dealer_id=action.dealer_id,
        message_id=action.message_id,
        requested_by_operator=action.requested_by_operator,
        dry_run=bool(action.dry_run),
        reason=action.reason,
        plan_json=action.plan_json or {},
        result_json=action.result_json or {},
        policy_decision_json=action.policy_decision_json or {},
        audit_event_id=action.audit_event_id,
        created_at=action.created_at,
        updated_at=action.updated_at,
        executed_at=action.executed_at,
    )
