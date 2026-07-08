import logging
import sys
from unittest.mock import MagicMock

# Mock sqlalchemy and others before importing the actual module so it runs smoothly
sys.modules["sqlalchemy"] = MagicMock()
sys.modules["sqlalchemy.ext"] = MagicMock()
sys.modules["sqlalchemy.ext.asyncio"] = MagicMock()
sys.modules["packages"] = MagicMock()
sys.modules["packages.core"] = MagicMock()
sys.modules["packages.core.time"] = MagicMock()
sys.modules["packages.db"] = MagicMock()
sys.modules["packages.db.models"] = MagicMock()

from unittest.mock import patch
import stripe

from services.billing.autopilot_activation import get_stripe_payment_link

@patch("stripe.checkout.Session.retrieve")
def test_get_stripe_payment_link_success(mock_retrieve):
    mock_session = MagicMock()
    mock_session.url = "https://checkout.stripe.com/pay/cs_test_123"
    mock_retrieve.return_value = mock_session

    url = get_stripe_payment_link("cs_test_123")
    assert url == "https://checkout.stripe.com/pay/cs_test_123"
    mock_retrieve.assert_called_with("cs_test_123")

@patch("stripe.checkout.Session.retrieve")
def test_get_stripe_payment_link_stripe_error(mock_retrieve, caplog):
    mock_retrieve.side_effect = stripe.StripeError("API is down")

    with caplog.at_level(logging.ERROR):
        url = get_stripe_payment_link("cs_test_123")

    assert url == ""
    assert "Stripe API error: API is down" in caplog.text
