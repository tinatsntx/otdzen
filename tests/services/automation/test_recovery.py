import sys
from unittest.mock import MagicMock

try:
    import sqlalchemy
except ImportError:
    # Mock out heavyweight dependencies to allow running in restricted environment
    sys.modules["sqlalchemy"] = MagicMock()
    sys.modules["sqlalchemy.ext"] = MagicMock()
    sys.modules["sqlalchemy.ext.asyncio"] = MagicMock()
    sys.modules["packages.core.time"] = MagicMock()
    sys.modules["packages.db.models"] = MagicMock()
    sys.modules["packages.schemas.core"] = MagicMock()

# ruff: noqa: E402
from services.automation.recovery import default_channel_for_action


def test_default_channel_for_action_with_explicit_channel():
    # If explicit channel is provided, it should be returned (stripped and lowercased)
    assert default_channel_for_action("any_action", " EMAIL ") == "email"
    assert default_channel_for_action("any_action", "SMS") == "sms"
    assert default_channel_for_action("any_action", " Voice") == "voice"


def test_default_channel_for_action_without_explicit_channel():
    # If explicit channel is not provided or empty, it should use the mapping
    assert default_channel_for_action("prepare_email_retry_draft") == "email"
    assert default_channel_for_action("prepare_webform_retry_plan", "  ") == "webform"
    assert default_channel_for_action("prepare_sms_followup_plan", "") == "sms"
    assert default_channel_for_action("prepare_voice_contact_plan", None) == "voice"
    assert (
        default_channel_for_action("prepare_contact_discovery_plan")
        == "contact_discovery"
    )


def test_default_channel_for_action_unmapped():
    # If action is not in the mapping and no explicit channel is provided, it should return None
    assert default_channel_for_action("unknown_action") is None
    assert default_channel_for_action("unknown_action", "") is None
    assert default_channel_for_action("unknown_action", "  ") is None
