import logging
import sys
from unittest.mock import MagicMock

# Mock stripe before import
mock_stripe = MagicMock()


class StripeError(Exception):
    pass


mock_stripe.error.StripeError = StripeError
sys.modules["stripe"] = mock_stripe
sys.modules["stripe.error"] = mock_stripe.error
sys.modules["sqlalchemy"] = MagicMock()
sys.modules["sqlalchemy.ext"] = MagicMock()
sys.modules["sqlalchemy.ext.asyncio"] = MagicMock()
sys.modules["packages"] = MagicMock()
sys.modules["packages.core"] = MagicMock()
sys.modules["packages.core.time"] = MagicMock()
sys.modules["packages.db"] = MagicMock()
sys.modules["packages.db.models"] = MagicMock()

from services.billing.autopilot_activation import get_stripe_payment_link  # noqa: E402


def test_get_stripe_payment_link_success():
    mock_session = MagicMock()
    mock_session.url = "https://checkout.stripe.com/pay/cs_test_123"
    mock_stripe.checkout.Session.retrieve.return_value = mock_session

    url = get_stripe_payment_link("cs_test_123")
    assert url == "https://checkout.stripe.com/pay/cs_test_123"
    mock_stripe.checkout.Session.retrieve.assert_called_with("cs_test_123")


def test_get_stripe_payment_link_stripe_error(caplog):
    mock_stripe.checkout.Session.retrieve.side_effect = StripeError("API is down")

    with caplog.at_level(logging.ERROR):
        url = get_stripe_payment_link("cs_test_123")

    assert url == ""
    assert "Stripe API error: API is down" in caplog.text
