from pathlib import Path


SMS_OPT_IN_TEXT = (
    "By checking this box, I agree to receive recurring text messages from OTDZEN about my active vehicle quote request. "
    "Message frequency varies. Message and data rates may apply. Reply HELP for help and STOP to cancel. "
    "Consent is not a condition of purchase. See Privacy Policy and Terms and Conditions."
)


def test_sms_consent_component_contains_exact_review_copy_and_links():
    repo_root = Path(__file__).resolve().parent
    constants = (repo_root / "apps/web/src/lib/sms-consent.ts").read_text(encoding="utf-8")
    component = (repo_root / "apps/web/src/components/SmsConsentCheckbox.tsx").read_text(encoding="utf-8")

    assert SMS_OPT_IN_TEXT in constants
    assert 'PRIVACY_POLICY_URL = "https://otdzen.app/privacy-policy"' in constants
    assert 'TERMS_AND_CONDITIONS_URL = "https://otdzen.app/terms-and-conditions"' in constants
    assert 'name="sms_opt_in"' in component
    assert 'type="checkbox"' in component
    assert "defaultChecked" not in component


def test_buyer_request_form_renders_unchecked_sms_opt_in_beside_request_phone():
    repo_root = Path(__file__).resolve().parent
    request_page = (repo_root / "apps/web/src/app/app/requests/new/page.tsx").read_text(encoding="utf-8")

    assert 'buyer_sms_phone: ""' in request_page
    assert "sms_opt_in: false" in request_page
    assert 'name="buyer_sms_phone"' in request_page
    assert 'id="request-sms-opt-in"' in request_page
    assert "sms_opt_in: formData.sms_opt_in" in request_page
    assert "sms_opt_in_text_version: SMS_OPT_IN_TEXT_VERSION" in request_page


def test_buyer_auth_page_uses_reviewed_sms_consent_component_when_collecting_phone():
    repo_root = Path(__file__).resolve().parent
    auth_page = (repo_root / "apps/web/src/app/auth/page.tsx").read_text(encoding="utf-8")

    assert "Continue with Apple" in auth_page
    assert "Continue with Google" in auth_page
    assert 'name="password"' in auth_page
    if 'name="phone"' in auth_page:
        assert "SmsConsentCheckbox" in auth_page
        assert "includeHiddenEvidenceFields" in auth_page
