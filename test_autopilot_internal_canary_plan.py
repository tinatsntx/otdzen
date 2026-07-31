from __future__ import annotations

import asyncio

from sqlalchemy import func, select

from packages.db.models import (
    ApprovalGate,
    AuditEvent,
    AutopilotApprovalDigest,
    AutopilotDealerTarget,
    AutopilotDealerTargetSet,
    AutopilotDispatch,
    AutopilotLaunchEligibilityRule,
    AutopilotOutreachRun,
    AutopilotTargetEnvelope,
    AutopilotTargetEnvelopeSet,
    Buyer,
    Conversation,
    Dealer,
    DealerContactPoint,
    EmailDeliveryEvent,
    Message,
    WebformAttempt,
)
from test_autopilot_activation_queue import (
    _admin_headers,
    _autopilot_side_effect_record_counts,
    _buyer_headers,
    _client,
    _run_with_db,
)
from test_autopilot_comp_activation import _seed_comp_context
from services.policy.launch_eligibility import (
    AUTOPILOT_LIVE_DISCLOSURE_VERSION,
)


CANARY_RECIPIENT = "qa-owned-inbox@otdzen.com"
PLAN_PATH = "/api/admin/autopilot-activations/1/internal-canary-plan"


def _operator_headers() -> dict[str, str]:
    headers = _admin_headers()
    headers["x-otdzen-operator-role"] = "operator"
    return headers


def _configure_safe_canary(monkeypatch, *, enabled: bool = True) -> None:
    monkeypatch.setenv(
        "OTDZEN_AUTOPILOT_INTERNAL_CANARY_ENABLED",
        "true" if enabled else "false",
    )
    monkeypatch.setenv(
        "OTDZEN_AUTOPILOT_INTERNAL_CANARY_TARGETS_JSON",
        f'["{CANARY_RECIPIENT}"]',
    )
    monkeypatch.setenv("OTDZEN_AUTOPILOT_EXECUTION_PROVIDER", "stub")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_STUB_DISPATCH_ENABLED", "false")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_LIVE_OUTREACH_ENABLED", "false")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_GLOBAL_KILL_SWITCH", "true")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_EMAIL_LIVE", "false")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_WEBFORM_LIVE", "false")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_SMS_LIVE", "false")
    monkeypatch.setenv("OTDZEN_AUTOPILOT_CHAT_LIVE", "false")
    monkeypatch.setenv(
        "OTDZEN_AUTOPILOT_VOICE_CONTACT_ACQUISITION_LIVE",
        "false",
    )


async def _seed_canary_context(session, *, comp_eligible: bool = True) -> None:
    await _seed_comp_context(session, internal_buyer=comp_eligible)
    email_rule = (
        await session.execute(
            select(AutopilotLaunchEligibilityRule).where(
                AutopilotLaunchEligibilityRule.channel == "email"
            )
        )
    ).scalar_one()
    email_rule.status = "eligible"
    email_rule.disclosure_version = AUTOPILOT_LIVE_DISCLOSURE_VERSION
    email_rule.reason = "Internal canary email is eligible in this fixture."


async def _issue_comp() -> None:
    response = _client().post(
        "/api/admin/autopilot-activations/1/internal-comp",
        headers=_admin_headers(),
        json={"reason_code": "provider_canary"},
    )
    assert response.status_code == 200, response.text


def test_internal_canary_plan_is_admin_only(monkeypatch) -> None:
    async def seed(session) -> None:
        await _seed_canary_context(session)

    async def scenario(session_factory) -> None:
        _configure_safe_canary(monkeypatch)
        await _issue_comp()

        buyer_response = _client().post(
            PLAN_PATH,
            headers=_buyer_headers(1),
            json={"recipient": CANARY_RECIPIENT},
        )
        operator_response = _client().post(
            PLAN_PATH,
            headers=_operator_headers(),
            json={"recipient": CANARY_RECIPIENT},
        )
        assert buyer_response.status_code == 403
        assert operator_response.status_code == 403

        async with session_factory() as session:
            assert (
                await session.scalar(
                    select(func.count(AutopilotDealerTargetSet.id))
                )
            ) == 0
            assert (
                await session.scalar(select(func.count(DealerContactPoint.id)))
            ) == 0

    asyncio.run(_run_with_db(monkeypatch, seed, scenario))


def test_internal_canary_evidence_is_admin_only_and_remains_redacted(
    monkeypatch,
) -> None:
    async def seed(session) -> None:
        await _seed_canary_context(session)

    async def scenario(_session_factory) -> None:
        _configure_safe_canary(monkeypatch)
        await _issue_comp()
        plan = _client().post(
            PLAN_PATH,
            headers=_admin_headers(),
            json={"recipient": CANARY_RECIPIENT},
        )
        assert plan.status_code == 200, plan.text
        run_id = plan.json()["outreach_run_id"]
        path = f"/api/admin/autopilot-outreach-runs/{run_id}/evidence-pack"

        operator_response = _client().get(path, headers=_operator_headers())
        admin_response = _client().get(path, headers=_admin_headers())

        assert operator_response.status_code == 404
        assert admin_response.status_code == 200, admin_response.text
        payload = admin_response.json()
        serialized = str(payload)
        assert payload["staged_run_id"] == run_id
        assert payload["dispatch_execution_summary"]["live_dispatches"] == 0
        assert CANARY_RECIPIENT not in serialized

    asyncio.run(_run_with_db(monkeypatch, seed, scenario))


def test_internal_canary_plan_requires_paid_comp_and_safe_exact_allowlist(
    monkeypatch,
) -> None:
    async def seed(session) -> None:
        await _seed_canary_context(session)

    async def scenario(session_factory) -> None:
        _configure_safe_canary(monkeypatch)
        no_comp = _client().post(
            PLAN_PATH,
            headers=_admin_headers(),
            json={"recipient": CANARY_RECIPIENT},
        )
        assert no_comp.status_code == 409
        assert no_comp.json()["detail"] == "internal_canary_paid_comp_required"

        await _issue_comp()
        _configure_safe_canary(monkeypatch, enabled=False)
        disabled = _client().post(
            PLAN_PATH,
            headers=_admin_headers(),
            json={"recipient": CANARY_RECIPIENT},
        )
        assert disabled.status_code == 409
        assert disabled.json()["detail"] == "internal_canary_not_enabled"

        _configure_safe_canary(monkeypatch)
        monkeypatch.setenv(
            "OTDZEN_AUTOPILOT_INTERNAL_CANARY_TARGETS_JSON",
            '["different-owned-inbox@otdzen.com"]',
        )
        mismatch = _client().post(
            PLAN_PATH,
            headers=_admin_headers(),
            json={"recipient": CANARY_RECIPIENT},
        )
        assert mismatch.status_code == 409
        assert (
            mismatch.json()["detail"]
            == "internal_canary_recipient_allowlist_mismatch"
        )

        _configure_safe_canary(monkeypatch)
        external = _client().post(
            PLAN_PATH,
            headers=_admin_headers(),
            json={"recipient": "qa-owned-inbox@example.com"},
        )
        assert external.status_code == 400
        assert (
            external.json()["detail"]
            == "internal_canary_recipient_not_otdzen_owned"
        )

        async with session_factory() as session:
            assert (
                await session.scalar(
                    select(func.count(AutopilotDealerTargetSet.id))
                )
            ) == 0
            assert (
                await session.scalar(select(func.count(DealerContactPoint.id)))
            ) == 0

    asyncio.run(_run_with_db(monkeypatch, seed, scenario))


def test_internal_canary_plan_is_single_target_idempotent_and_zero_outbound(
    monkeypatch,
) -> None:
    async def seed(session) -> None:
        await _seed_canary_context(session)

    async def scenario(session_factory) -> None:
        _configure_safe_canary(monkeypatch)
        await _issue_comp()

        async with session_factory() as session:
            before = await _autopilot_side_effect_record_counts(session)

        first = _client().post(
            PLAN_PATH,
            headers=_admin_headers(),
            json={"recipient": CANARY_RECIPIENT},
        )
        second = _client().post(
            PLAN_PATH,
            headers=_admin_headers(),
            json={"recipient": CANARY_RECIPIENT.upper()},
        )

        assert first.status_code == 200, first.text
        assert second.status_code == 200, second.text
        first_payload = first.json()
        second_payload = second.json()
        assert first_payload["plan_status"] == "pending_approval"
        assert first_payload["dealer_count"] == 1
        assert len(first_payload["dealers"]) == 1
        assert first_payload["dealers"][0]["recipient"] == CANARY_RECIPIENT
        assert first_payload["dealers"][0]["channel"] == "email"
        assert first_payload["dealers"][0]["subject"]
        assert "Buyer approval is required" in first_payload[
            "dealers"
        ][0]["body"]
        assert second_payload["outreach_run_id"] == first_payload[
            "outreach_run_id"
        ]
        assert second_payload["target_set_id"] == first_payload[
            "target_set_id"
        ]
        assert second_payload["envelope_set_id"] == first_payload[
            "envelope_set_id"
        ]
        assert second_payload["approval_gate_id"] == first_payload[
            "approval_gate_id"
        ]

        async with session_factory() as session:
            after = await _autopilot_side_effect_record_counts(session)
            assert after == before
            assert (
                await session.scalar(select(func.count(Dealer.id)))
            ) == 2
            assert (
                await session.scalar(select(func.count(DealerContactPoint.id)))
            ) == 1
            assert (
                await session.scalar(select(func.count(AutopilotOutreachRun.id)))
            ) == 1
            assert (
                await session.scalar(
                    select(func.count(AutopilotDealerTargetSet.id))
                )
            ) == 1
            assert (
                await session.scalar(
                    select(func.count(AutopilotDealerTarget.id))
                )
            ) == 1
            canary_target = (
                await session.execute(select(AutopilotDealerTarget))
            ).scalar_one()
            assert (
                canary_target.metadata_json["launch_eligibility"][
                    "disclosure_version"
                ]
                == AUTOPILOT_LIVE_DISCLOSURE_VERSION
            )
            assert (
                await session.scalar(
                    select(func.count(AutopilotTargetEnvelopeSet.id))
                )
            ) == 1
            assert (
                await session.scalar(
                    select(func.count(AutopilotTargetEnvelope.id))
                )
            ) == 1
            assert (
                await session.scalar(select(func.count(ApprovalGate.id)))
            ) == 1
            assert (
                await session.scalar(
                    select(func.count(AutopilotApprovalDigest.id))
                )
            ) == 0
            assert (
                await session.scalar(select(func.count(AutopilotDispatch.id)))
            ) == 0
            assert (
                await session.scalar(select(func.count(Conversation.id)))
            ) == 0
            assert (
                await session.scalar(select(func.count(Message.id)))
            ) == 0
            assert (
                await session.scalar(select(func.count(WebformAttempt.id)))
            ) == 0
            assert (
                await session.scalar(select(func.count(EmailDeliveryEvent.id)))
            ) == 0
            audits = (
                await session.execute(
                    select(AuditEvent).where(
                        AuditEvent.event_type.in_(
                            {
                                "autopilot.internal_canary_plan_prepared",
                                "autopilot.internal_canary_plan_reused",
                            }
                        )
                    )
                    .order_by(AuditEvent.id.asc())
                )
            ).scalars().all()
            assert [audit.event_type for audit in audits] == [
                "autopilot.internal_canary_plan_prepared",
                "autopilot.internal_canary_plan_reused",
            ]
            assert all(
                audit.payload_json["outbound_side_effect_delta"]["all_zero"]
                is True
                for audit in audits
            )
            assert all(
                audit.payload_json["raw_recipient_included"] is False
                for audit in audits
            )

        approved = _client().post(
            "/api/vehicle-requests/1/autopilot-outreach-plan/approve",
            headers=_buyer_headers(1),
        )
        assert approved.status_code == 200, approved.text
        assert approved.json()["plan_status"] == "approved"
        assert approved.json()["dispatch_count"] == 0

        async with session_factory() as session:
            assert (
                await session.scalar(
                    select(func.count(AutopilotApprovalDigest.id))
                )
            ) == 1
            assert (
                await session.scalar(select(func.count(AutopilotDispatch.id)))
            ) == 0
            assert await _autopilot_side_effect_record_counts(session) == before

    asyncio.run(_run_with_db(monkeypatch, seed, scenario))
