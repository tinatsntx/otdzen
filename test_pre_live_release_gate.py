from __future__ import annotations

import json
from argparse import Namespace
from pathlib import Path

from tools.pre_live_release_gate import (
    REQUIRED_CHECK_NAMES,
    build_report,
    record_check,
    required_check_names_for_target,
)


def _record(tmp_path: Path, name: str, exit_code: int) -> None:
    record_check(
        Namespace(
            name=name,
            command=f"run {name}",
            exit_code=exit_code,
            duration_seconds=1,
            log_path=f"logs/{name}.log",
            output=str(tmp_path / "checks" / f"{name}.json"),
            optional=False,
        )
    )


def _record_all_required_successes(tmp_path: Path, *, target: str = "production", skip: set[str] | None = None) -> None:
    skipped = skip or set()
    for name in required_check_names_for_target(target):
        if name not in skipped:
            _record(tmp_path, name, 0)


def _write_smoke(tmp_path: Path, payload: dict[str, object]) -> Path:
    path = tmp_path / "operator-smoke-report.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def _passed_smoke_payload() -> dict[str, object]:
    return {
        "status": "passed",
        "passed": True,
        "skipped": False,
        "protected_credentials_present": True,
        "endpoint_count": 16,
        "passed_count": 16,
        "failed_count": 0,
        "skipped_count": 0,
        "failures": [],
        "endpoints": [],
        "founding_access_endpoint_count": 8,
        "founding_access_authenticated_count": 4,
        "founding_access_denied_count": 4,
        "privacy_safe": True,
        "privacy_findings": [],
    }


def _build(tmp_path: Path, smoke_path: Path, *, target: str = "production") -> dict[str, object]:
    output = tmp_path / "pre-live-release-gate-report.json"
    build_report(
        Namespace(
            checks_dir=str(tmp_path / "checks"),
            smoke_report=str(smoke_path),
            output=str(output),
            target=target,
            commit="abc123",
            ref="main",
            workflow_name="Pre-Live Release Gate",
            run_id="42",
            run_url="https://github.example/runs/42",
        )
    )
    return json.loads(output.read_text(encoding="utf-8"))


def test_pre_live_release_gate_fails_production_with_structured_smoke_skip(tmp_path: Path) -> None:
    _record_all_required_successes(tmp_path)
    smoke = _write_smoke(
        tmp_path,
        {
            "status": "skipped",
            "passed": True,
            "skipped": True,
            "protected_credentials_present": False,
            "endpoint_count": 1,
            "passed_count": 0,
            "failed_count": 0,
            "skipped_count": 1,
            "failures": [],
            "endpoints": [],
        },
    )

    report = _build(tmp_path, smoke)

    assert report["status"] == "failed"
    assert report["passed"] is False
    assert report["check_counts"] == {"failed": 0, "passed": len(REQUIRED_CHECK_NAMES), "skipped": 0, "total": len(REQUIRED_CHECK_NAMES)}
    assert report["missing_required_checks"] == []
    assert report["operator_smoke"]["status"] == "skipped"
    assert report["blockers"] == [
        "Production operator smoke skipped protected probes because base URL or credentials were missing."
    ]
    assert report["warnings"] == []
    assert "commit" in report["artifact_fields"]
    assert "checks" in report["artifact_fields"]
    assert "operator_smoke" in report["artifact_fields"]
    assert "required_check_names" in report["artifact_fields"]
    assert "missing_required_checks" in report["artifact_fields"]
    assert "blockers" in report["artifact_fields"]
    assert "live_email_provider_design_only" in report["safety_confirmations"]
    assert "no_phase_5_provider_enablement" in report["safety_confirmations"]
    assert "operator_smoke_read_only_contract_enforced" in report["safety_confirmations"]
    assert "required_checks_fail_closed" in report["safety_confirmations"]


def test_pre_live_release_gate_allows_staging_structured_smoke_skip(tmp_path: Path) -> None:
    _record_all_required_successes(tmp_path, target="staging")
    smoke = _write_smoke(
        tmp_path,
        {
            "status": "skipped",
            "passed": True,
            "skipped": True,
            "protected_credentials_present": False,
            "endpoint_count": 1,
            "passed_count": 0,
            "failed_count": 0,
            "skipped_count": 1,
            "failures": [],
            "endpoints": [],
        },
    )

    report = _build(tmp_path, smoke, target="staging")

    assert report["status"] == "passed_with_skips"
    assert report["passed"] is True
    assert "production_public_smoke" not in report["required_check_names"]
    assert report["missing_required_checks"] == []
    assert report["blockers"] == []
    assert "Operator smoke skipped protected probes" in report["warnings"][0]


def test_pre_live_release_gate_fails_on_required_check_failure(tmp_path: Path) -> None:
    _record_all_required_successes(tmp_path)
    _record(tmp_path, "backend_pytest", 1)
    smoke = _write_smoke(
        tmp_path,
        _passed_smoke_payload(),
    )

    report = _build(tmp_path, smoke)

    assert report["status"] == "failed"
    assert report["passed"] is False
    assert report["blockers"] == ["backend_pytest failed with exit code 1."]
    assert report["missing_required_checks"] == []


def test_pre_live_release_gate_fails_when_required_check_artifact_is_missing(tmp_path: Path) -> None:
    _record_all_required_successes(tmp_path, skip={"live_email_provider_design_gate"})
    smoke = _write_smoke(
        tmp_path,
        _passed_smoke_payload(),
    )

    report = _build(tmp_path, smoke)

    assert report["status"] == "failed"
    assert report["passed"] is False
    assert report["missing_required_checks"] == ["live_email_provider_design_gate"]
    assert report["blockers"] == [
        "Required release gate check 'live_email_provider_design_gate' did not produce a result artifact."
    ]


def test_pre_live_release_gate_fails_when_founding_access_smoke_is_missing(tmp_path: Path) -> None:
    _record_all_required_successes(tmp_path)
    payload = _passed_smoke_payload()
    payload["founding_access_endpoint_count"] = 0
    payload["founding_access_authenticated_count"] = 0
    payload["founding_access_denied_count"] = 0
    smoke = _write_smoke(tmp_path, payload)

    report = _build(tmp_path, smoke)

    assert report["status"] == "failed"
    assert "founding-access protected endpoint probes" in report["blockers"][0]
    assert "authenticated founding-access access" in report["blockers"][1]
    assert "unauthenticated founding-access denial" in report["blockers"][2]


def test_pre_live_release_gate_fails_on_founding_access_privacy_findings(tmp_path: Path) -> None:
    _record_all_required_successes(tmp_path)
    payload = _passed_smoke_payload()
    payload["privacy_safe"] = False
    payload["privacy_findings"] = ["launch_interest_queue: $.submissions[0].email: forbidden raw privacy field"]
    smoke = _write_smoke(tmp_path, payload)

    report = _build(tmp_path, smoke)

    assert report["status"] == "failed"
    assert any("founding-access privacy findings" in blocker for blocker in report["blockers"])
    assert report["founding_access_smoke"]["privacy_safe"] is False


def test_pre_live_release_gate_fails_on_unsafe_operator_smoke(tmp_path: Path) -> None:
    _record_all_required_successes(tmp_path)
    smoke = _write_smoke(
        tmp_path,
        {
            "status": "failed",
            "passed": False,
            "skipped": False,
            "protected_credentials_present": True,
            "endpoint_count": 1,
            "passed_count": 0,
            "failed_count": 1,
            "skipped_count": 0,
            "failures": ["execution_provider_registry: Unsafe side-effect flags were true in the response."],
            "endpoints": [
                {
                    "name": "execution_provider_registry",
                    "unsafe_flags": ["$.live_outbound_enabled", "$.validation_only"],
                }
            ],
        },
    )

    report = _build(tmp_path, smoke)

    assert report["status"] == "failed"
    assert "execution_provider_registry" in report["blockers"][0]
    assert "unsafe live-provider, outbound side-effect, or read-only contract flags" in report["blockers"][1]
    assert report["operator_smoke"]["unsafe_flags"] == ["$.live_outbound_enabled", "$.validation_only"]


def test_pre_live_release_gate_workflow_is_manual_artifact_backed_and_read_only() -> None:
    workflow = Path(".github/workflows/pre-live-release-gate.yml").read_text(encoding="utf-8")

    assert "workflow_dispatch:" in workflow
    assert "default: true" in workflow
    assert "pull_request:" not in workflow
    assert "\npush:" not in workflow
    assert "permissions:\n  contents: read" in workflow
    assert "python tools/operator_smoke_secret_check.py" in workflow
    assert "--output release-gate/operator-smoke-secret-check.json" in workflow
    assert "python -m pytest -q" in workflow
    assert "python -m services.evaluation.quote_parser" in workflow
    assert "python -m services.evaluation.closing_audit" in workflow
    assert "python -m services.evaluation.autopilot_noop_simulation" in workflow
    assert "python -m services.evaluation.autopilot_api_noop_simulation" in workflow
    assert "python -m services.evaluation.live_email_provider_design_gate --compact" in workflow
    assert "python -m services.evaluation.production_public_smoke --compact" in workflow
    assert 'run_check "production_public_smoke"' in workflow
    assert "python -m services.evaluation.operator_smoke" in workflow
    assert "env -u OTDZEN_API_BASE_URL -u OTDZEN_API_URL -u OTDZEN_API_INTERNAL_KEY" in workflow
    assert "smoke_fail_on_skip=\"${{ inputs.fail_on_skip }}\"" in workflow
    assert "if [[ \"${{ inputs.target }}\" == \"production\" ]]; then" in workflow
    assert "smoke_fail_on_skip=\"true\"" in workflow
    assert "pnpm --dir apps/web lint" in workflow
    assert "pnpm --dir apps/web build" in workflow
    assert "pre-live-release-gate-report.json" in workflow
    assert "Operator smoke secret presence" in workflow
    assert "operator-smoke-secret-check.json" in workflow
    assert "actions/upload-artifact@v4" in workflow
    assert "|| secrets." not in workflow
    assert "launch_interest_id:" in workflow
    assert "evidence_snapshot_id:" in workflow
    assert "release_candidate_bundle_id:" in workflow
    assert "OTDZEN_OPERATOR_SMOKE_LAUNCH_INTEREST_ID" in workflow
    assert "OTDZEN_OPERATOR_SMOKE_EVIDENCE_SNAPSHOT_ID" in workflow
    assert "OTDZEN_OPERATOR_SMOKE_RELEASE_CANDIDATE_BUNDLE_ID" in workflow

    for secret_name in (
        "OTDZEN_OPERATOR_SMOKE_PRODUCTION_BASE_URL",
        "OTDZEN_OPERATOR_SMOKE_PRODUCTION_INTERNAL_KEY",
        "OTDZEN_OPERATOR_SMOKE_PRODUCTION_EMAIL",
        "OTDZEN_OPERATOR_SMOKE_STAGING_BASE_URL",
        "OTDZEN_OPERATOR_SMOKE_STAGING_INTERNAL_KEY",
        "OTDZEN_OPERATOR_SMOKE_STAGING_EMAIL",
    ):
        assert f"secrets.{secret_name}" in workflow

    mutation_terms = ("approval-evidence", "noop-execution/run", "validate")
    assert not any(term in workflow for term in mutation_terms)
