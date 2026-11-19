from __future__ import annotations

from pathlib import Path


PANEL_PATH = Path("apps/web/src/components/AutopilotReadinessPanel.tsx")
OPERATOR_QUEUE_PATH = Path(
    "apps/web/src/components/OperatorAutopilotQueue.tsx"
)


def test_autopilot_readiness_panel_caps_buyer_actions_at_three() -> None:
    source = PANEL_PATH.read_text(encoding="utf-8")

    assert source.count("data-autopilot-buyer-action") == 3
    assert source.count("<button") <= 3
    for buyer_action in (
        "Start pilot application",
        "Pay for $99 Texas pilot",
        "Approve this outreach plan",
    ):
        assert buyer_action in source


def test_autopilot_readiness_panel_has_one_plan_review_and_no_old_ceremony() -> None:
    source = PANEL_PATH.read_text(encoding="utf-8")

    assert "/autopilot-outreach-plan" in source
    for retired_buyer_route in (
        "/autopilot-authorization/",
        "/autopilot-target-set-review/",
        "/autopilot-target-envelope-review/",
    ):
        assert retired_buyer_route not in source

    for buyer_jargon in (
        "Envelope #",
        "draft_fingerprint",
        "launch_eligibility_status",
        "Deterministic strategy",
        "Benchmark snapshot",
        "policy-checked",
    ):
        assert buyer_jargon not in source


def test_operator_queue_is_monitor_cancel_override_only() -> None:
    source = OPERATOR_QUEUE_PATH.read_text(encoding="utf-8")

    for retired_ceremony_route in (
        "/prepare-kickoff-plan",
        "/prepare-kickoff-draft",
        "/request-buyer-authorization",
        "/run-final-preflight",
        "/stage-outreach-run",
        "/dealer-target-set/build",
        "/request-buyer-review",
        "/target-envelopes/prepare",
    ):
        assert retired_ceremony_route not in source

    for operator_action in ("monitor", "cancel", "override"):
        assert (
            f'data-autopilot-operator-action="{operator_action}"'
            in source
        )
