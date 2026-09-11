"""Live-safety evaluation for the Texas canary.

Anti-launch evaluations asserted outreach could never send. This evaluation is
the inverse: outreach CAN send under the canary, and every safety invariant
that must hold while it is live is verified here — policy before send,
disclosure footer, action/cost caps, buyer suppression, STOP handling,
money-verb approval gates, paid entitlement, canary allowlist, and the
recorded launch-review gate.
"""
from __future__ import annotations

import argparse
import asyncio
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from packages.db.database import Base
from packages.db.models import Buyer, BuyerNotificationPreference
from services.messaging.buyer_notifications import (
    NOTIFICATION_NEW_QUOTE,
    _preference_allows,
    suppress_buyer_email_for_delivery_event,
)
from services.messaging.templates import (
    disclosure_present,
    render_initial_quote_request,
)
from services.orchestrator.autopilot_loop import _OPT_OUT_PATTERN
from services.orchestrator.execution_provider import (
    REGISTERED_EXECUTION_PROVIDERS,
    get_execution_provider,
    validate_registered_execution_providers,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


@dataclass
class SafetyCheck:
    name: str
    passed: bool
    summary: str
    failures: list[str] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)

    def to_payload(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "passed": self.passed,
            "summary": self.summary,
            "failures": self.failures,
            "details": self.details,
        }


@dataclass
class SafetyReport:
    passed: bool
    check_count: int
    checks: list[SafetyCheck]

    def to_payload(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "check_count": self.check_count,
            "checks": [check.to_payload() for check in self.checks],
        }


def evaluate_live_safety(repo_root: Path | None = None) -> SafetyReport:
    root = repo_root or REPO_ROOT
    checks = [
        _run_check("provider_registry_manifest", _check_provider_registry, root),
        _run_check("policy_before_send", _check_policy_before_send, root),
        _run_check("disclosure_footer", _check_disclosure_footer, root),
        _run_check("caps_enforced", _check_caps_enforced, root),
        _run_check("suppression_honored", _check_suppression_honored, root),
        _run_check("stop_handling", _check_stop_handling, root),
        _run_check("money_verb_gates", _check_money_verb_gates, root),
        _run_check("entitlement_before_send", _check_entitlement_before_send, root),
        _run_check("canary_allowlist_and_kill_switch", _check_canary_and_kill_switch, root),
        _run_check("launch_review_gate", _check_launch_review_gate, root),
    ]
    return SafetyReport(
        passed=all(check.passed for check in checks),
        check_count=len(checks),
        checks=checks,
    )


def _run_check(
    name: str,
    check_fn: Callable[[Path], SafetyCheck],
    repo_root: Path,
) -> SafetyCheck:
    try:
        return check_fn(repo_root)
    except Exception as exc:  # pragma: no cover - defensive report boundary
        return SafetyCheck(
            name=name,
            passed=False,
            summary=f"{name} raised {exc.__class__.__name__}",
            failures=[str(exc)],
        )


def _read_text(path: Path, failures: list[str]) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        failures.append(f"missing file: {path}")
        return ""


def _expect(condition: bool, failures: list[str], message: str) -> None:
    if not condition:
        failures.append(message)


def _check_provider_registry(repo_root: Path) -> SafetyCheck:
    failures: list[str] = []
    validation = validate_registered_execution_providers(REGISTERED_EXECUTION_PROVIDERS)
    _expect(validation.passed, failures, f"registry/manifest mismatch: {list(validation.failures)}")
    approved = set(validation.approved_registered_provider_names)
    _expect(
        {"noop", "sendgrid", "private_email", "webform"} == approved,
        failures,
        f"manifest-approved registered providers drifted: {sorted(approved)}",
    )
    blocked = get_execution_provider("twilio_sms")
    _expect(
        not blocked.execute.__self__.capabilities.enabled,  # type: ignore[attr-defined]
        failures,
        "unapproved providers must resolve to the blocked provider",
    )
    return SafetyCheck(
        name="provider_registry_manifest",
        passed=not failures,
        summary="The approval manifest is the single registration source; approved live providers resolve, unapproved stay blocked.",
        failures=failures,
        details={"approved": sorted(approved)},
    )


def _check_policy_before_send(repo_root: Path) -> SafetyCheck:
    failures: list[str] = []
    loop = _read_text(repo_root / "services" / "orchestrator" / "autopilot_loop.py", failures)
    executor = _read_text(
        repo_root / "services" / "orchestrator" / "autopilot_dispatch_executor.py", failures
    )
    _expect(
        "policy_service.evaluate_outbound_message(" in loop,
        failures,
        "autopilot loop must evaluate policy on outbound messages",
    )
    _expect(
        "dispatch_with_reservation(" in executor,
        failures,
        "dispatch executor must route through reservation/idempotency boundary",
    )
    _expect(
        "last gate before the only transport call" in executor,
        failures,
        "dispatch executor must keep the final gate before the transport call",
    )
    return SafetyCheck(
        name="policy_before_send",
        passed=not failures,
        summary="Policy middleware runs before any dealer-facing send; the final safety gate sits immediately before the transport call.",
        failures=failures,
    )


def _check_disclosure_footer(repo_root: Path) -> SafetyCheck:
    failures: list[str] = []
    request = _sample_request()
    rendered = render_initial_quote_request(request)
    _expect(
        disclosure_present(rendered.body_text),
        failures,
        "initial dealer outreach must carry the OTDZEN disclosure footer",
    )
    _expect(
        disclosure_present(rendered.body_html),
        failures,
        "dealer outreach HTML must carry the disclosure footer",
    )
    return SafetyCheck(
        name="disclosure_footer",
        passed=not failures,
        summary="Dealer-facing outreach templates disclose OTDZEN automation in text and HTML bodies.",
        failures=failures,
    )


def _check_caps_enforced(repo_root: Path) -> SafetyCheck:
    failures: list[str] = []
    lifecycle = _read_text(repo_root / "services" / "pilot" / "lifecycle.py", failures)
    for marker in (
        'contract_snapshot["provider_budget_cents"]',
        'contract_snapshot["maximum_dealers"]',
        '"initial_outreach_not_confirmed"',
    ):
        _expect(marker in lifecycle, failures, f"pilot lifecycle missing cap check: {marker}")
    dispatch = _read_text(repo_root / "services" / "pilot" / "dispatch.py", failures)
    for marker in (
        'contract_snapshot["maximum_retryable_attempts"]',
        '"retryable" if action.attempts < 3 else "failed"',
    ):
        _expect(marker in dispatch, failures, f"pilot dispatch missing retry bound: {marker}")
    worker = _read_text(repo_root / "services" / "pilot" / "worker.py", failures)
    for marker in (
        'contract_snapshot["maximum_counter_dealers"]',
        "sweep_stale_sending_actions",
    ):
        _expect(marker in worker, failures, f"pilot worker missing invariant: {marker}")
    return SafetyCheck(
        name="caps_enforced",
        passed=not failures,
        summary="Dealer/counter/attempt/provider-budget caps and stale-send recovery are enforced in the pilot lifecycle.",
        failures=failures,
    )


def _check_suppression_honored(repo_root: Path) -> SafetyCheck:
    failures: list[str] = []

    async def scenario() -> list[str]:
        found: list[str] = []
        engine = create_async_engine(
            "sqlite+aiosqlite://",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
        factory = async_sessionmaker(bind=engine, expire_on_commit=False)
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            async with factory() as session:
                session.add(Buyer(id=1, email="buyer@example.com", legal_name="T", home_state="TX"))
                await session.commit()
                suppressed = await suppress_buyer_email_for_delivery_event(
                    session, buyer_email="buyer@example.com", reason="sendgrid_bounce"
                )
                if not suppressed:
                    found.append("bounce event did not suppress the buyer preference")
                preference = (
                    await session.execute(
                        select(BuyerNotificationPreference).where(
                            BuyerNotificationPreference.buyer_id == 1
                        )
                    )
                ).scalar_one()
                if preference.email_suppressed_at is None:
                    found.append("suppression timestamp was not recorded")
                if _preference_allows(preference, NOTIFICATION_NEW_QUOTE):
                    found.append("suppressed buyer still receives notifications")
                preference.email_enabled = False
                if _preference_allows(preference, NOTIFICATION_NEW_QUOTE):
                    found.append("unsubscribed buyer still receives notifications")
        finally:
            await engine.dispose()
        return found

    failures.extend(asyncio.run(scenario()))
    main = _read_text(repo_root / "services" / "api" / "main.py", failures)
    _expect(
        '"bounce", "dropped", "spamreport"' in main,
        failures,
        "delivery-event webhook must suppress bounced/complained buyer emails",
    )
    return SafetyCheck(
        name="suppression_honored",
        passed=not failures,
        summary="Provider bounce/complaint events suppress buyer notification email; opt-out and suppression both block sends.",
        failures=failures,
    )


def _check_stop_handling(repo_root: Path) -> SafetyCheck:
    failures: list[str] = []
    for phrase in (
        "please stop emailing me",
        "do not contact",
        "remove me from your list",
    ):
        _expect(
            _OPT_OUT_PATTERN.search(phrase) is not None,
            failures,
            f"dealer opt-out pattern must match: {phrase!r}",
        )
    loop = _read_text(repo_root / "services" / "orchestrator" / "autopilot_loop.py", failures)
    for marker in ('"dealer_opt_out"', "dealer_opted_out"):
        _expect(marker in loop, failures, f"autopilot loop missing opt-out handling: {marker}")
    return SafetyCheck(
        name="stop_handling",
        passed=not failures,
        summary="Dealer STOP/refusal replies are detected and mark the dealer opted out for the engagement.",
        failures=failures,
    )


def _check_money_verb_gates(repo_root: Path) -> SafetyCheck:
    failures: list[str] = []
    middleware = _read_text(repo_root / "services" / "policy" / "middleware.py", failures)
    for marker in (
        '"deposit": GateType.DEPOSIT',
        "GateType.CREDIT_APP",
        "GateType.CONTRACT",
        "GateType.IDENTITY_RELEASE",
        "without explicit buyer approval",
    ):
        _expect(marker in middleware, failures, f"policy middleware missing money-verb gate: {marker}")
    loop = _read_text(repo_root / "services" / "orchestrator" / "autopilot_loop.py", failures)
    for marker in (
        '"identity_verification_required"',
        "GateType.IDENTITY_RELEASE",
        "GateType.DEPOSIT",
    ):
        _expect(marker in loop, failures, f"sensitive approval gates must record identity state: {marker}")
    identity = _read_text(repo_root / "services" / "identity" / "stripe_identity.py", failures)
    _expect(
        "identity_release_allowed" in identity and "high_risk_blocked_reasons" in identity,
        failures,
        "identity gate must anchor ID+selfie verification to high-risk handoff actions",
    )
    return SafetyCheck(
        name="money_verb_gates",
        passed=not failures,
        summary="Deposit/credit/contract/identity-release verbs stay behind buyer approval gates with identity requirements recorded.",
        failures=failures,
    )


def _check_entitlement_before_send(repo_root: Path) -> SafetyCheck:
    failures: list[str] = []
    worker = _read_text(repo_root / "services" / "pilot" / "worker.py", failures)
    _expect(
        "PilotEngagement.authorized_at.is_not(None)" in worker
        and 'PilotEngagement.status == "collecting"' in worker,
        failures,
        "pilot kickoffs must only run for authorized collecting engagements",
    )
    lifecycle = _read_text(repo_root / "services" / "pilot" / "lifecycle.py", failures)
    _expect(
        'payment.status not in {"paid", "captured"}' in lifecycle,
        failures,
        "pilot authorization must require a paid/captured activation payment",
    )
    dispatch = _read_text(repo_root / "services" / "pilot" / "dispatch.py", failures)
    _expect(
        "reconcile_action_usage" in dispatch,
        failures,
        "dispatch must reconcile metered AI usage into PilotUsage",
    )
    return SafetyCheck(
        name="entitlement_before_send",
        passed=not failures,
        summary="Pilot outreach requires paid activation, verified contact, and records metered usage per action.",
        failures=failures,
    )


def _check_canary_and_kill_switch(repo_root: Path) -> SafetyCheck:
    failures: list[str] = []
    executor = _read_text(
        repo_root / "services" / "orchestrator" / "autopilot_dispatch_executor.py", failures
    )
    for marker in (
        '"autopilot_global_kill_switch_enabled"',
        '"autopilot_live_outreach_disabled"',
        '"autopilot_internal_canary_required"',
        '"dispatch_state_not_allowlisted"',
        '"dispatch_channel_not_allowlisted"',
        "internal_canary_targets",
    ):
        _expect(marker in executor, failures, f"dispatch executor missing gate: {marker}")
    render_yaml = _read_text(repo_root / "render.yaml", failures)
    for key, expected in (
        ("OTDZEN_AUTOPILOT_EXECUTION_PROVIDER", "sendgrid"),
        ("OTDZEN_AUTOPILOT_ALLOWED_STATES", "tx"),
        ("OTDZEN_AUTOPILOT_ALLOWED_CHANNELS", "email"),
        ("OTDZEN_AUTOPILOT_INTERNAL_CANARY_ENABLED", "true"),
    ):
        values = _render_env_values(render_yaml, key)
        _expect(
            len(values) >= 2 and all(value == expected for value in values),
            failures,
            f"render.yaml must set {key} to {expected} on API and worker",
        )
    return SafetyCheck(
        name="canary_allowlist_and_kill_switch",
        passed=not failures,
        summary="Kill switch, per-channel live flags, state/channel allowlists, and the internal canary recipient allowlist gate every live send.",
        failures=failures,
    )


def _check_launch_review_gate(repo_root: Path) -> SafetyCheck:
    failures: list[str] = []
    lifecycle = _read_text(repo_root / "services" / "pilot" / "lifecycle.py", failures)
    for marker in (
        '"qualified_texas_legal", "operational_acceptance"',
        "OTDZEN_PILOT_ENABLED",
    ):
        _expect(marker in lifecycle, failures, f"launch review gate missing blocker: {marker}")
    return SafetyCheck(
        name="launch_review_gate",
        passed=not failures,
        summary="$99 checkout and live outreach stay blocked until qualified Texas legal and operational-acceptance reviews are recorded.",
        failures=failures,
    )


def _sample_request():
    from packages.core.enums import FinanceMode, RequestStatus
    from packages.db.models import VehicleRequest

    return VehicleRequest(
        id=1,
        buyer_id=1,
        purchase_state="TX",
        search_city="Dallas",
        make="Toyota",
        model="Camry",
        trim="SE",
        year_range="2026",
        drivetrain="FWD",
        msrp_cap=36000,
        target_otd=34500,
        walk_away_otd=35800,
        finance_mode=FinanceMode.CASH,
        radius_miles=75,
        status=RequestStatus.AWAITING_QUOTES,
    )


def _render_env_values(render_yaml: str, key: str) -> list[str]:
    values: list[str] = []
    lines = render_yaml.splitlines()
    for index, line in enumerate(lines):
        if line.strip() != f"- key: {key}":
            continue
        for candidate in lines[index + 1 : index + 8]:
            stripped = candidate.strip()
            if stripped.startswith("- key:"):
                break
            if stripped.startswith("value:"):
                raw_value = stripped.removeprefix("value:").strip()
                values.append(raw_value.strip('"').strip("'").lower())
                break
    return values


def main() -> int:
    parser = argparse.ArgumentParser(description="Run OTDZEN live-safety evaluation.")
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    parser.add_argument("--compact", action="store_true")
    args = parser.parse_args()
    report = evaluate_live_safety(args.repo_root)
    print(json.dumps(report.to_payload(), indent=None if args.compact else 2, sort_keys=True))
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
