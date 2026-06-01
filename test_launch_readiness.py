from pathlib import Path

from packages.core.enums import FinanceMode, RequestStatus
from packages.db.models import VehicleRequest
from services.evaluation.launch_readiness import evaluate_launch_readiness
from services.messaging.templates import (
    render_contact_discovery_request,
    render_initial_quote_request,
    render_sms_contact_request,
)


REPO_ROOT = Path(__file__).resolve().parent


def test_launch_readiness_audit_passes_current_repo():
    report = evaluate_launch_readiness(REPO_ROOT)

    assert report.passed, {
        check.name: check.failures
        for check in report.checks
        if not check.passed
    }


def test_dealer_email_copy_does_not_advertise_sms_opt_in_without_binding(monkeypatch):
    monkeypatch.setenv("OTDZEN_DEALER_SMS_OPT_IN_NUMBER", "+14695574929")
    monkeypatch.setenv("TWILIO_PHONE_NUMBER", "+14695574929")
    monkeypatch.setenv("TWILIO_MASKED_NUMBER_POOL", "+14695574929")
    request = VehicleRequest(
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

    email_request = render_initial_quote_request(request)
    contact_discovery = render_contact_discovery_request(request)

    for rendered in (email_request, contact_discovery):
        normalized_body = rendered.body_text.lower()
        assert "text quote" not in normalized_body
        assert "reply stop" not in normalized_body

    sms_request = render_sms_contact_request(request)
    assert "thanks for opting in" in sms_request.body_text.lower()
    assert "reply stop" in sms_request.body_text.lower()
