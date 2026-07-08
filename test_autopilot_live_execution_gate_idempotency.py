import hashlib
import sys
from unittest.mock import MagicMock

# Mock sqlalchemy and other heavyweight dependencies
sys.modules["sqlalchemy"] = MagicMock()
sys.modules["sqlalchemy.ext"] = MagicMock()
sys.modules["sqlalchemy.ext.asyncio"] = MagicMock()
sys.modules["packages"] = MagicMock()
sys.modules["packages.db"] = MagicMock()
sys.modules["packages.db.models"] = MagicMock()
sys.modules["services.billing.autopilot_activation"] = MagicMock()
sys.modules["services.identity.stripe_identity"] = MagicMock()
sys.modules["services.orchestrator.autopilot_execution_readiness"] = MagicMock()
sys.modules["services.orchestrator.execution_provider_manifest"] = MagicMock()

# ruff: noqa: E402
from services.orchestrator.autopilot_live_execution_gate import (
    autopilot_live_execution_gate_idempotency_key,
)


def test_autopilot_live_execution_gate_idempotency_key_happy_path():
    key = autopilot_live_execution_gate_idempotency_key(
        run_id=123,
        activation_request_id=456,
        payment_gate_id=789,
        payment_status="authorized",
        identity_verification_id=101,
        identity_status="verified",
        sms_consent_status="opted_in",
    )

    raw = "123:456:789:authorized:101:verified:opted_in"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]
    expected = f"autopilot_live_execution_gate:123:{digest}"

    assert key == expected


def test_autopilot_live_execution_gate_idempotency_key_optional_fields():
    key = autopilot_live_execution_gate_idempotency_key(
        run_id=123,
        activation_request_id=456,
        payment_gate_id=None,
        payment_status="pending",
    )

    raw = "123:456:None:pending:None:not_started:not_set"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]
    expected = f"autopilot_live_execution_gate:123:{digest}"

    assert key == expected


def test_autopilot_live_execution_gate_idempotency_key_deterministic():
    key1 = autopilot_live_execution_gate_idempotency_key(
        run_id=123,
        activation_request_id=456,
        payment_gate_id=789,
        payment_status="authorized",
        identity_verification_id=101,
        identity_status="verified",
        sms_consent_status="opted_in",
    )

    key2 = autopilot_live_execution_gate_idempotency_key(
        run_id=123,
        activation_request_id=456,
        payment_gate_id=789,
        payment_status="authorized",
        identity_verification_id=101,
        identity_status="verified",
        sms_consent_status="opted_in",
    )

    assert key1 == key2


def test_autopilot_live_execution_gate_idempotency_key_sensitive_to_changes():
    base_key = autopilot_live_execution_gate_idempotency_key(
        run_id=123,
        activation_request_id=456,
        payment_gate_id=789,
        payment_status="authorized",
        identity_verification_id=101,
        identity_status="verified",
        sms_consent_status="opted_in",
    )

    # Change run_id
    key_run = autopilot_live_execution_gate_idempotency_key(
        run_id=124,
        activation_request_id=456,
        payment_gate_id=789,
        payment_status="authorized",
        identity_verification_id=101,
        identity_status="verified",
        sms_consent_status="opted_in",
    )
    assert base_key != key_run

    # Change payment_status
    key_payment = autopilot_live_execution_gate_idempotency_key(
        run_id=123,
        activation_request_id=456,
        payment_gate_id=789,
        payment_status="paid",
        identity_verification_id=101,
        identity_status="verified",
        sms_consent_status="opted_in",
    )
    assert base_key != key_payment
