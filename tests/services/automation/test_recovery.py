from services.automation.recovery import default_channel_for_action


def test_default_channel_for_action_with_explicit_channel():
    assert default_channel_for_action("any_action", " EMAIL ") == "email"
    assert default_channel_for_action("any_action", "SMS") == "sms"
    assert default_channel_for_action("any_action", " Voice") == "voice"


def test_default_channel_for_action_without_explicit_channel():
    assert default_channel_for_action("prepare_email_retry_draft") == "email"
    assert default_channel_for_action("prepare_webform_retry_plan", "  ") == "webform"
    assert default_channel_for_action("prepare_sms_followup_plan", "") == "sms"
    assert default_channel_for_action("prepare_voice_contact_plan", None) == "voice"
    assert (
        default_channel_for_action("prepare_contact_discovery_plan")
        == "contact_discovery"
    )


def test_default_channel_for_action_unmapped():
    assert default_channel_for_action("unknown_action") is None
    assert default_channel_for_action("unknown_action", "") is None
    assert default_channel_for_action("unknown_action", "  ") is None
