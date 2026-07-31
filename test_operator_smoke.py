from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from urllib.parse import urlparse

from services.evaluation.operator_smoke import (
    OperatorSmokeConfig,
    OperatorSmokeHttpResponse,
    run_operator_smoke,
)


class FakeTransport:
    def __init__(self, responses: dict[str | tuple[str, str], OperatorSmokeHttpResponse]):
        self.responses = responses
        self.calls: list[tuple[str, Mapping[str, str], float]] = []

    def __call__(
        self,
        url: str,
        headers: Mapping[str, str],
        timeout_seconds: float,
    ) -> OperatorSmokeHttpResponse:
        self.calls.append((url, dict(headers), timeout_seconds))
        parsed = urlparse(url)
        key = parsed.path + (f"?{parsed.query}" if parsed.query else "")
        auth_key = "auth" if headers.get("x-otdzen-internal-key") else "unauth"
        return self.responses.get((key, auth_key)) or self.responses.get(
            key,
            OperatorSmokeHttpResponse(status_code=200, payload={"status": "ok"}),
        )


FOUNDING_ACCESS_LIST_PATHS = (
    "/api/admin/launch-interest/summary",
    "/api/admin/launch-interest?limit=5",
    "/api/admin/launch-interest-evidence-snapshots",
    "/api/admin/launch-interest-release-candidate-bundles",
)


def _founding_access_denials() -> dict[tuple[str, str], OperatorSmokeHttpResponse]:
    return {
        (path, "unauth"): OperatorSmokeHttpResponse(status_code=403, payload={"detail": "Forbidden"})
        for path in FOUNDING_ACCESS_LIST_PATHS
    }


def _founding_access_successes() -> dict[tuple[str, str], OperatorSmokeHttpResponse]:
    return {
        ("/api/admin/launch-interest/summary", "auth"): OperatorSmokeHttpResponse(
            status_code=200,
            payload={
                "total_submissions": 0,
                "recent_submissions": [],
                "read_only": True,
                "non_executing": True,
            },
        ),
        ("/api/admin/launch-interest?limit=5", "auth"): OperatorSmokeHttpResponse(
            status_code=200,
            payload={
                "submissions": [],
                "read_only": True,
                "non_executing": True,
                "no_send_capability": True,
                "no_checkout_capability": True,
                "no_payment_capability": True,
                "no_dealer_outreach_capability": True,
            },
        ),
        ("/api/admin/launch-interest-evidence-snapshots", "auth"): OperatorSmokeHttpResponse(
            status_code=200,
            payload={
                "snapshots": [],
                "read_only": True,
                "non_executing": True,
                "external_provider_called": False,
                "outbound_record_created": False,
            },
        ),
        ("/api/admin/launch-interest-release-candidate-bundles", "auth"): OperatorSmokeHttpResponse(
            status_code=200,
            payload={
                "bundles": [],
                "read_only": True,
                "non_executing": True,
                "external_provider_called": False,
                "outbound_record_created": False,
            },
        ),
        **_founding_access_denials(),
    }


def test_operator_smoke_skips_safely_without_base_url() -> None:
    transport = FakeTransport({})
    report = run_operator_smoke(
        OperatorSmokeConfig(base_url=None, internal_key=None, operator_email=None),
        transport=transport,
    )

    assert report.status == "skipped"
    assert report.passed is True
    assert report.skipped is True
    assert report.endpoint_count == 1
    assert not transport.calls


def test_operator_smoke_runs_health_and_skips_protected_without_credentials() -> None:
    transport = FakeTransport(
        {
            "/health": OperatorSmokeHttpResponse(status_code=200, payload={"status": "ok"}),
            **_founding_access_denials(),
        }
    )
    report = run_operator_smoke(
        OperatorSmokeConfig(base_url="https://api.example.test", internal_key=None, operator_email=None),
        transport=transport,
    )

    assert report.status == "skipped"
    assert report.passed is True
    assert report.protected_credentials_present is False
    assert urlparse(transport.calls[0][0]).path == "/health"
    assert report.founding_access_denied_count == len(FOUNDING_ACCESS_LIST_PATHS)
    assert report.passed_count == 1 + len(FOUNDING_ACCESS_LIST_PATHS)
    assert report.skipped_count >= 1


def test_operator_smoke_probes_read_only_operator_endpoints_with_context() -> None:
    transport = FakeTransport(
        {
            "/health": OperatorSmokeHttpResponse(status_code=200, payload={"status": "ok"}),
            "/api/admin/autopilot-execution-providers": OperatorSmokeHttpResponse(
                status_code=200,
                payload={
                    "validation_only": True,
                    "live_outbound_enabled": False,
                    "external_provider_enabled": False,
                    "creates_outbound_records": False,
                    "providers": [],
                },
            ),
            "/api/admin/autopilot-execution-providers/approval-packets": OperatorSmokeHttpResponse(
                status_code=200,
                payload={
                    "read_only": True,
                    "non_executing": True,
                    "live_outbound_enabled": False,
                    "external_provider_enabled": False,
                    "creates_outbound_records": False,
                    "packets": [],
                },
            ),
            "/api/admin/autopilot-execution-providers/approval-checklist-validations": OperatorSmokeHttpResponse(
                status_code=200,
                payload={
                    "read_only": True,
                    "non_executing": True,
                    "external_provider_called": False,
                    "outbound_record_created": False,
                    "validations": [],
                },
            ),
            "/api/admin/autopilot-pre-live-runbook?activation_id=7&outreach_run_id=11": OperatorSmokeHttpResponse(
                status_code=200,
                payload={"status": "go_review_ready", "ready_for_go_review": True},
            ),
            "/api/admin/autopilot-pre-live-release-candidate-snapshots?activation_id=7&outreach_run_id=11": OperatorSmokeHttpResponse(
                status_code=200,
                payload={
                    "read_only": True,
                    "non_executing": True,
                    "external_provider_called": False,
                    "outbound_record_created": False,
                    "snapshots": [],
                },
            ),
            "/api/admin/autopilot-pre-live-release-candidate-snapshots/drift-check?snapshot_id=3&activation_id=7&outreach_run_id=11": OperatorSmokeHttpResponse(
                status_code=200,
                payload={
                    "status": "unchanged",
                    "drift_detected": False,
                    "state_fingerprint_match": True,
                    "live_outbound_enabled": False,
                    "external_provider_called": False,
                    "outbound_record_created": False,
                },
            ),
            ("/api/admin/launch-interest/13", "auth"): OperatorSmokeHttpResponse(
                status_code=200,
                payload={
                    "id": 13,
                    "masked_email": "b***@example.test",
                    "location_label": "TX",
                    "read_only": True,
                    "non_executing": True,
                },
            ),
            ("/api/admin/launch-interest/13", "unauth"): OperatorSmokeHttpResponse(
                status_code=403,
                payload={"detail": "Forbidden"},
            ),
            ("/api/admin/launch-interest-evidence-snapshots/5", "auth"): OperatorSmokeHttpResponse(
                status_code=200,
                payload={
                    "id": 5,
                    "fingerprint": "abc",
                    "read_only": True,
                    "non_executing": True,
                    "privacy_safe": True,
                },
            ),
            ("/api/admin/launch-interest-evidence-snapshots/5", "unauth"): OperatorSmokeHttpResponse(
                status_code=403,
                payload={"detail": "Forbidden"},
            ),
            ("/api/admin/launch-interest-release-candidate-bundles/8", "auth"): OperatorSmokeHttpResponse(
                status_code=200,
                payload={
                    "id": 8,
                    "fingerprint": "def",
                    "read_only": True,
                    "non_executing": True,
                    "privacy_safe": True,
                },
            ),
            ("/api/admin/launch-interest-release-candidate-bundles/8", "unauth"): OperatorSmokeHttpResponse(
                status_code=403,
                payload={"detail": "Forbidden"},
            ),
            **_founding_access_successes(),
        }
    )
    report = run_operator_smoke(
        OperatorSmokeConfig(
            base_url="https://api.example.test/",
            internal_key="test-key",
            operator_email="operator@example.test",
            operator_name="Operator One",
            operator_role="admin",
            activation_id=7,
            outreach_run_id=11,
            snapshot_id=3,
            launch_interest_id=13,
            evidence_snapshot_id=5,
            release_candidate_bundle_id=8,
        ),
        transport=transport,
    )

    assert report.status == "passed"
    assert report.passed is True
    assert report.skipped is False
    assert report.failed_count == 0
    assert report.skipped_count == 0
    assert any(endpoint.name == "pre_live_release_candidate_snapshot_drift" for endpoint in report.endpoints)
    assert report.founding_access_endpoint_count == (len(FOUNDING_ACCESS_LIST_PATHS) + 3) * 2
    assert report.founding_access_authenticated_count == len(FOUNDING_ACCESS_LIST_PATHS) + 3
    assert report.founding_access_denied_count == len(FOUNDING_ACCESS_LIST_PATHS) + 3
    assert report.privacy_safe is True
    protected_calls = [call for call in transport.calls if call[1] and urlparse(call[0]).path != "/health"]
    assert protected_calls
    assert all(call[1]["x-otdzen-internal-key"] == "test-key" for call in protected_calls)
    assert all(call[1]["x-otdzen-operator-email"] == "operator@example.test" for call in protected_calls)
    assert all(call[1]["x-otdzen-operator-role"] == "admin" for call in protected_calls)


def test_operator_smoke_requires_signed_delivery_and_inbound_canary_evidence() -> None:
    canary_path = "/api/admin/autopilot-outreach-runs/11/evidence-pack"
    transport = FakeTransport(
        {
            canary_path: OperatorSmokeHttpResponse(
                status_code=200,
                payload={
                    "dispatch_execution_summary": {
                        "live_dispatches": 1,
                        "providers": ["sendgrid"],
                        "dispatches": [
                            {
                                "receipt": {
                                    "external_provider_called": True,
                                    "raw_provider_receipt_included": False,
                                }
                            }
                        ],
                    },
                    "delivery_event_summary": {
                        "event_types": {"delivered": 1},
                        "signature_verified_count": 1,
                    },
                    "inbound_round_trip_summary": {
                        "round_trip_complete": True,
                        "providers": ["sendgrid"],
                        "inbound_message_count": 1,
                        "parsed_quote_count": 1,
                    },
                },
            ),
            **_founding_access_successes(),
        }
    )
    report = run_operator_smoke(
        OperatorSmokeConfig(
            base_url="https://api.example.test",
            internal_key="test-key",
            operator_email="operator@example.test",
            outreach_run_id=11,
            require_canary_evidence=True,
        ),
        transport=transport,
    )

    assert report.status == "passed"
    canary = next(item for item in report.endpoints if item.name == "canary_evidence")
    assert canary.passed is True
    assert canary.unsafe_flags == []


def test_operator_smoke_can_require_signed_delivery_without_inbound() -> None:
    canary_path = "/api/admin/autopilot-outreach-runs/11/evidence-pack"
    transport = FakeTransport(
        {
            canary_path: OperatorSmokeHttpResponse(
                status_code=200,
                payload={
                    "dispatch_execution_summary": {
                        "live_dispatches": 1,
                        "providers": ["sendgrid"],
                    },
                    "delivery_event_summary": {
                        "event_types": {"delivered": 1},
                        "signature_verified_count": 1,
                    },
                    "inbound_round_trip_summary": {
                        "round_trip_complete": False,
                        "providers": [],
                    },
                    "audit_event_summary": {
                        "events": [
                            {
                                "payload_summary": {
                                    "outbound_record_created": True,
                                    "outreach_triggered": True,
                                }
                            }
                        ]
                    },
                    "product_event_summary": {
                        "events": [
                            {
                                "properties_summary": {
                                    "outbound_record_created": True,
                                    "outreach_triggered": True,
                                }
                            }
                        ]
                    },
                },
            ),
            **_founding_access_successes(),
        }
    )
    report = run_operator_smoke(
        OperatorSmokeConfig(
            base_url="https://api.example.test",
            internal_key="test-key",
            operator_email="operator@example.test",
            outreach_run_id=11,
            require_canary_delivery=True,
        ),
        transport=transport,
    )

    assert report.status == "passed"
    canary = next(
        item for item in report.endpoints if item.name == "canary_evidence"
    )
    assert canary.passed is True
    contextual_paths = {
        urlparse(call[0]).path
        + (f"?{urlparse(call[0]).query}" if urlparse(call[0]).query else "")
        for call in transport.calls
        if "pre-live" in call[0]
    }
    assert all("outreach_run_id" not in path for path in contextual_paths)


def test_operator_smoke_fails_when_canary_round_trip_is_incomplete() -> None:
    transport = FakeTransport(
        {
            "/api/admin/autopilot-outreach-runs/11/evidence-pack": OperatorSmokeHttpResponse(
                status_code=200,
                payload={
                    "dispatch_execution_summary": {
                        "live_dispatches": 1,
                        "providers": ["sendgrid"],
                    },
                    "delivery_event_summary": {
                        "event_types": {"delivered": 1},
                        "signature_verified_count": 0,
                    },
                    "inbound_round_trip_summary": {
                        "round_trip_complete": False,
                        "providers": [],
                    },
                },
            ),
            **_founding_access_successes(),
        }
    )
    report = run_operator_smoke(
        OperatorSmokeConfig(
            base_url="https://api.example.test",
            internal_key="test-key",
            operator_email="operator@example.test",
            outreach_run_id=11,
            require_canary_evidence=True,
        ),
        transport=transport,
    )

    assert report.status == "failed"
    assert any("signed delivery event" in failure for failure in report.failures)
    assert any("round trip is incomplete" in failure for failure in report.failures)


def test_operator_smoke_fails_on_non_200_response() -> None:
    transport = FakeTransport(
        {
            "/health": OperatorSmokeHttpResponse(status_code=200, payload={"status": "ok"}),
            "/api/admin/autopilot-execution-providers": OperatorSmokeHttpResponse(
                status_code=403,
                payload={"detail": "Forbidden"},
            ),
            **_founding_access_successes(),
        }
    )
    report = run_operator_smoke(
        OperatorSmokeConfig(
            base_url="https://api.example.test",
            internal_key="wrong-key",
            operator_email="operator@example.test",
        ),
        transport=transport,
    )

    assert report.status == "failed"
    assert report.passed is False
    assert any("execution_provider_registry" in failure for failure in report.failures)


def test_operator_smoke_fails_on_unsafe_side_effect_flags() -> None:
    transport = FakeTransport(
        {
            "/health": OperatorSmokeHttpResponse(status_code=200, payload={"status": "ok"}),
            "/api/admin/autopilot-execution-providers": OperatorSmokeHttpResponse(
                status_code=200,
                payload={"live_outbound_enabled": True},
            ),
            **_founding_access_successes(),
        }
    )
    report = run_operator_smoke(
        OperatorSmokeConfig(
            base_url="https://api.example.test",
            internal_key="test-key",
            operator_email="operator@example.test",
        ),
        transport=transport,
    )

    assert report.status == "failed"
    unsafe_endpoint = next(endpoint for endpoint in report.endpoints if endpoint.name == "execution_provider_registry")
    assert unsafe_endpoint.unsafe_flags == ["$.live_outbound_enabled"]


def test_operator_smoke_fails_on_false_read_only_contract_flags() -> None:
    transport = FakeTransport(
        {
            "/health": OperatorSmokeHttpResponse(status_code=200, payload={"status": "ok"}),
            "/api/admin/autopilot-execution-providers": OperatorSmokeHttpResponse(
                status_code=200,
                payload={
                    "validation_only": False,
                    "live_outbound_enabled": False,
                    "external_provider_enabled": False,
                    "creates_outbound_records": False,
                    "providers": [],
                },
            ),
            "/api/admin/autopilot-execution-providers/approval-packets": OperatorSmokeHttpResponse(
                status_code=200,
                payload={
                    "read_only": False,
                    "non_executing": False,
                    "live_outbound_enabled": False,
                    "external_provider_enabled": False,
                    "creates_outbound_records": False,
                    "packets": [
                        {
                            "manifest_entry": {
                                "live_outbound_enabled": True,
                                "external_provider_enabled": True,
                                "creates_outbound_records": True,
                            }
                        }
                    ],
                },
            ),
            **_founding_access_successes(),
        }
    )
    report = run_operator_smoke(
        OperatorSmokeConfig(
            base_url="https://api.example.test",
            internal_key="test-key",
            operator_email="operator@example.test",
        ),
        transport=transport,
    )

    assert report.status == "failed"
    registry_endpoint = next(endpoint for endpoint in report.endpoints if endpoint.name == "execution_provider_registry")
    packet_endpoint = next(endpoint for endpoint in report.endpoints if endpoint.name == "approval_packets")
    assert registry_endpoint.unsafe_flags == ["$.validation_only"]
    assert packet_endpoint.unsafe_flags == ["$.read_only", "$.non_executing"]


def test_operator_smoke_fails_on_founding_access_privacy_findings() -> None:
    responses = _founding_access_successes()
    responses[("/api/admin/launch-interest?limit=5", "auth")] = OperatorSmokeHttpResponse(
        status_code=200,
        payload={
            "submissions": [
                {
                    "id": 13,
                    "email": "buyer@example.test",
                    "zip_or_state": "75201",
                    "internal_note": "call after lunch",
                    "invite_approval_note": "approved by owner",
                }
            ],
            "read_only": True,
            "non_executing": True,
        },
    )
    transport = FakeTransport(
        {
            "/health": OperatorSmokeHttpResponse(status_code=200, payload={"status": "ok"}),
            **responses,
        }
    )

    report = run_operator_smoke(
        OperatorSmokeConfig(
            base_url="https://api.example.test",
            internal_key="test-key",
            operator_email="operator@example.test",
        ),
        transport=transport,
    )

    assert report.status == "failed"
    assert report.privacy_safe is False
    assert any("$.submissions[0].email" in finding for finding in report.privacy_findings)
    endpoint = next(endpoint for endpoint in report.endpoints if endpoint.name == "launch_interest_queue")
    assert any("zip_or_state" in finding for finding in endpoint.privacy_findings)


def test_operator_smoke_workflow_is_manual_read_only_and_secret_backed() -> None:
    workflow_path = Path(".github/workflows/operator-smoke.yml")
    workflow = workflow_path.read_text(encoding="utf-8")

    assert "workflow_dispatch:" in workflow
    assert "pull_request:" not in workflow
    assert "\npush:" not in workflow
    assert "permissions:\n  contents: read" in workflow
    assert "python tools/operator_smoke_secret_check.py" in workflow
    assert "--output operator-smoke-secret-check.json" in workflow
    assert "python -m services.evaluation.operator_smoke" in workflow
    assert "--fail-on-skip" in workflow
    assert "set -euo pipefail" in workflow
    assert "tee operator-smoke-report.json" in workflow
    assert "Operator smoke secret presence" in workflow
    assert "actions/upload-artifact@v4" in workflow
    assert "operator-smoke-secret-check.json" in workflow
    assert "|| secrets." not in workflow
    assert "if: ${{ inputs.target == 'production' }}" in workflow
    assert "if: ${{ inputs.target == 'staging' }}" in workflow

    for secret_name in (
        "OTDZEN_OPERATOR_SMOKE_PRODUCTION_BASE_URL",
        "OTDZEN_OPERATOR_SMOKE_PRODUCTION_INTERNAL_KEY",
        "OTDZEN_OPERATOR_SMOKE_PRODUCTION_EMAIL",
        "OTDZEN_OPERATOR_SMOKE_STAGING_BASE_URL",
        "OTDZEN_OPERATOR_SMOKE_STAGING_INTERNAL_KEY",
        "OTDZEN_OPERATOR_SMOKE_STAGING_EMAIL",
    ):
        assert f"secrets.{secret_name}" in workflow

    for env_name in (
        "OTDZEN_OPERATOR_SMOKE_BASE_URL",
        "OTDZEN_OPERATOR_SMOKE_INTERNAL_KEY",
        "OTDZEN_OPERATOR_SMOKE_EMAIL",
        "OTDZEN_OPERATOR_SMOKE_LAUNCH_INTEREST_ID",
        "OTDZEN_OPERATOR_SMOKE_EVIDENCE_SNAPSHOT_ID",
        "OTDZEN_OPERATOR_SMOKE_RELEASE_CANDIDATE_BUNDLE_ID",
    ):
        assert env_name in workflow

    mutation_terms = (" POST ", " PUT ", " PATCH ", " DELETE ", "approval-evidence", "noop-execution/run")
    assert not any(term in workflow for term in mutation_terms)
