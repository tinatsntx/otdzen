from __future__ import annotations

import json

from tools.operator_smoke_secret_check import build_secret_presence_report


def test_operator_smoke_secret_check_reports_missing_names_without_values() -> None:
    report = build_secret_presence_report(
        target="production",
        env={
            "OTDZEN_OPERATOR_SMOKE_BASE_URL": "",
            "OTDZEN_OPERATOR_SMOKE_INTERNAL_KEY": None,
            "OTDZEN_OPERATOR_SMOKE_EMAIL": "   ",
        },
    )

    assert report["passed"] is False
    assert report["protected_credentials_present"] is False
    assert report["redacted"] is True
    assert report["missing_secret_names"] == [
        "OTDZEN_OPERATOR_SMOKE_PRODUCTION_BASE_URL",
        "OTDZEN_OPERATOR_SMOKE_PRODUCTION_INTERNAL_KEY",
        "OTDZEN_OPERATOR_SMOKE_PRODUCTION_EMAIL",
    ]
    encoded = json.dumps(report)
    assert "internal-secret-value" not in encoded
    assert "--body <redacted>" in encoded


def test_operator_smoke_secret_check_passes_when_selected_env_is_present() -> None:
    report = build_secret_presence_report(
        target="staging",
        env={
            "OTDZEN_OPERATOR_SMOKE_BASE_URL": "https://api.staging.example.test",
            "OTDZEN_OPERATOR_SMOKE_INTERNAL_KEY": "internal-secret-value",
            "OTDZEN_OPERATOR_SMOKE_EMAIL": "operator@example.test",
        },
    )

    assert report["passed"] is True
    assert report["protected_credentials_present"] is True
    assert report["missing_secret_names"] == []
    required = {item["secret_name"]: item["present"] for item in report["required"]}  # type: ignore[index]
    assert required == {
        "OTDZEN_OPERATOR_SMOKE_STAGING_BASE_URL": True,
        "OTDZEN_OPERATOR_SMOKE_STAGING_INTERNAL_KEY": True,
        "OTDZEN_OPERATOR_SMOKE_STAGING_EMAIL": True,
    }
    encoded = json.dumps(report)
    assert "internal-secret-value" not in encoded
    assert "https://api.staging.example.test" not in encoded
    assert "operator@example.test" not in encoded
