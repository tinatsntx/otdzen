import asyncio
import logging

import pytest

from services.messaging.adapter import PrivateEmailProvider, SendGridProvider


@pytest.mark.parametrize("provider_class", [SendGridProvider, PrivateEmailProvider])
def test_outbound_info_logs_use_record_ids_and_preserve_delivery_recipient(monkeypatch, caplog, provider_class):
    monkeypatch.setenv("EMAIL_FROM", "quotes@example.com")
    provider = provider_class()
    monkeypatch.setattr(provider, "is_configured", lambda: True)
    captured = []
    result = object()

    def fake_transport(*args):
        captured.append(args)
        return result

    monkeypatch.setattr(provider, "_send_outbound_sync", fake_transport)
    recipient = "private-contact@dealer.example"
    with caplog.at_level(logging.INFO, logger="otdzen.messaging"):
        actual = asyncio.run(provider.send_outbound(
            to_address=recipient, subject="Synthetic quote request", body_text="Please send a quote.",
            conversation_id=7, message_id=11, dealer_id=3, vehicle_request_id=19,
        ))
    assert actual is result
    assert len(captured) == 1
    if provider_class is SendGridProvider:
        assert captured[0][0]["personalizations"][0]["to"][0]["email"] == recipient
    else:
        assert captured[0][1]["to_address"] == recipient
    assert recipient not in caplog.text
    assert "conversation=7" in caplog.text
    assert "message=11" in caplog.text
