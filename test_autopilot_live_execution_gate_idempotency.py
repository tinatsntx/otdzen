import hashlib
import sys

# ruff: noqa: E402

# Only mock when running locally without sqlalchemy
try:
    import sqlalchemy
except ImportError:
    from unittest.mock import MagicMock

    sys.modules["sqlalchemy"] = MagicMock()
    sys.modules["sqlalchemy.ext"] = MagicMock()
    sys.modules["sqlalchemy.ext.asyncio"] = MagicMock()

try:
    import packages.db.models
except ImportError:
    from unittest.mock import MagicMock
    if "packages" not in sys.modules: sys.modules["packages"] = MagicMock()
    if "packages.db" not in sys.modules: sys.modules["packages.db"] = MagicMock()
    if "packages.db.models" not in sys.modules: sys.modules["packages.db.models"] = MagicMock()

try:
    import services.billing.autopilot_activation
except ImportError:
    from unittest.mock import MagicMock
    if "services.billing.autopilot_activation" not in sys.modules: sys.modules["services.billing.autopilot_activation"] = MagicMock()

try:
    import services.identity.stripe_identity
except ImportError:
    from unittest.mock import MagicMock
    if "services.identity.stripe_identity" not in sys.modules: sys.modules["services.identity.stripe_identity"] = MagicMock()

try:
    import services.orchestrator.autopilot_execution_readiness
except ImportError:
    from unittest.mock import MagicMock
    if "services.orchestrator.autopilot_execution_readiness" not in sys.modules: sys.modules["services.orchestrator.autopilot_execution_readiness"] = MagicMock()

try:
    import services.orchestrator.execution_provider_manifest
except ImportError:
    from unittest.mock import MagicMock
    if "services.orchestrator.execution_provider_manifest" not in sys.modules: sys.modules["services.orchestrator.execution_provider_manifest"] = MagicMock()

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
