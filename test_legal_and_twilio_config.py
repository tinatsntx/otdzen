from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parent
SMS_OPT_IN_TEXT = (
    "By checking this box, I agree to receive recurring text messages from OTDZEN about my active vehicle quote request. "
    "Message frequency varies. Message and data rates may apply. Reply HELP for help and STOP to cancel. "
    "Consent is not a condition of purchase. See Privacy Policy and Terms and Conditions."
)


def test_public_legal_pages_are_current_and_sms_aligned():
    legal_pages = (REPO_ROOT / "apps/web/src/lib/legal-pages.ts").read_text(encoding="utf-8")

    assert 'const effectiveDate = "April 22, 2026"' in legal_pages
    assert "April 21, 2026" not in legal_pages
    assert SMS_OPT_IN_TEXT in legal_pages
    assert "I agree to receive service-related text messages" not in legal_pages
    assert "https://otdzen.app/privacy-policy" in legal_pages
    assert "https://otdzen.app/terms-and-conditions" in legal_pages
    assert "No mobile information will be shared with third parties or affiliates for their marketing" in legal_pages
    assert "state or federal courts located in Dallas County, Texas" in legal_pages


def test_legal_routes_and_trust_surfaces_are_discoverable():
    privacy_page = (REPO_ROOT / "apps/web/src/app/privacy-policy/page.tsx").read_text(encoding="utf-8")
    terms_page = (REPO_ROOT / "apps/web/src/app/terms-and-conditions/page.tsx").read_text(encoding="utf-8")
    footer = (REPO_ROOT / "apps/web/src/components/MarketingFooter.tsx").read_text(encoding="utf-8")
    legal_document = (REPO_ROOT / "apps/web/src/components/LegalDocument.tsx").read_text(encoding="utf-8")
    trust = (REPO_ROOT / "apps/web/src/app/trust/page.tsx").read_text(encoding="utf-8")

    assert 'canonical: "/privacy-policy"' in privacy_page
    assert 'canonical: "/terms-and-conditions"' in terms_page
    for source in (footer, trust):
        assert 'href="/privacy-policy"' in source
        assert 'href="/terms-and-conditions"' in source
    assert "https:\\/\\/otdzen\\.app\\/privacy-policy" in legal_document
    assert "https:\\/\\/otdzen\\.app\\/terms-and-conditions" in legal_document


def test_sms_consent_version_and_twilio_docs_use_current_launch_number():
    web_constants = (REPO_ROOT / "apps/web/src/lib/sms-consent.ts").read_text(encoding="utf-8")
    api_constants = (REPO_ROOT / "services/messaging/sms_consent.py").read_text(encoding="utf-8")
    env_example = (REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    render_yaml = (REPO_ROOT / "render.yaml").read_text(encoding="utf-8")

    assert "buyer-sms-active-request-v1-2026-04-22" in web_constants
    assert "buyer-sms-active-request-v1-2026-04-22" in api_constants
    assert "TWILIO_PHONE_NUMBER=+14695574929" in env_example
    assert "TWILIO_PHONE_NUMBER_SID=PN0a2243cb764b251d56c7ec295b64350f" in env_example
    assert "TWILIO_VOICE_NUMBER=+14695574929" in env_example
    assert "TWILIO_MASKED_NUMBER_POOL=+14695574929" in env_example
    assert "TWILIO_PHONE_NUMBER=+14695574929" in readme
    assert "TWILIO_PHONE_NUMBER_SID=PN0a2243cb764b251d56c7ec295b64350f" in readme
    assert "TWILIO_VOICE_NUMBER=+14695574929" in readme
    assert "TWILIO_MASKED_NUMBER_POOL=+14695574929" in readme
    assert render_yaml.count('value: "+14695574929"') == 5
    assert render_yaml.count('value: "PN0a2243cb764b251d56c7ec295b64350f"') == 2
    assert "OTDZEN Production Messaging" not in readme
