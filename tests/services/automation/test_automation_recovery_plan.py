from services.automation.recovery import build_recovery_plan

def test_unsupported_recovery_action():
    plan = build_recovery_plan("some_unknown_action")
    assert plan.action_type == "some_unknown_action"
    assert plan.status == "blocked"
    assert plan.executable is False
    assert plan.requires_policy_check is False
    assert plan.recommended_next_step == "operator_review"
    assert plan.channel is None
    assert "Unsupported" in plan.reason

def test_plan_only_recovery_action():
    plan = build_recovery_plan("prepare_contact_discovery_plan")
    assert plan.action_type == "prepare_contact_discovery_plan"
    assert plan.status == "planned"
    assert plan.executable is False
    assert plan.requires_policy_check is True
    assert plan.recommended_next_step == "operator_review"
    assert plan.channel == "contact_discovery"

def test_executable_recovery_action():
    plan = build_recovery_plan("refresh_route_strategy")
    assert plan.action_type == "refresh_route_strategy"
    assert plan.status == "planned"
    assert plan.executable is True
    assert plan.requires_policy_check is False
    assert plan.recommended_next_step == "execute_recovery_action"
    assert plan.channel is None

def test_executable_action_prepare_email_requires_policy_check():
    plan = build_recovery_plan("prepare_email_retry_draft")
    assert plan.action_type == "prepare_email_retry_draft"
    assert plan.executable is True
    assert plan.requires_policy_check is True

def test_explicit_reason_override():
    plan = build_recovery_plan("refresh_route_strategy", reason="Custom reason for doing this.")
    assert plan.reason == "Custom reason for doing this."

def test_explicit_channel_override():
    plan = build_recovery_plan("prepare_email_retry_draft", channel="sms")
    assert plan.channel == "sms"

def test_action_type_alias_resolution():
    plan = build_recovery_plan("retry_failed_email_or_draft")
    assert plan.action_type == "prepare_email_retry_draft"
    assert plan.executable is True
