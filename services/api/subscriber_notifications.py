from __future__ import annotations

import logging
import os

from packages.db.models import Buyer
from services.api.operator_accounts import parse_operator_users_env
from services.billing.membership import get_buyer_membership_plan
from services.messaging.adapter import email_adapter
from services.messaging.email_renderer import render_freeform_html_fallback


logger = logging.getLogger("otdzen.api")


def _parse_csv_emails(raw_value: str) -> list[str]:
    seen: set[str] = set()
    emails: list[str] = []
    for item in raw_value.split(","):
        normalized = item.strip().lower()
        if not normalized or "@" not in normalized or normalized in seen:
            continue
        seen.add(normalized)
        emails.append(normalized)
    return emails


def subscriber_alert_recipients() -> list[str]:
    configured = _parse_csv_emails(os.getenv("OTDZEN_SUBSCRIBER_ALERT_EMAILS", "").strip())
    if configured:
        return configured

    fallback: list[str] = []
    for operator in parse_operator_users_env():
        if operator.get("active", True) is False:
            continue
        email = str(operator.get("email", "")).strip().lower()
        if email and "@" in email and email not in fallback:
            fallback.append(email)
    return fallback


def subscriber_alerts_enabled() -> bool:
    return bool(subscriber_alert_recipients()) and email_adapter.is_configured()


def _notification_lines(buyer: Buyer) -> list[str]:
    membership_plan = get_buyer_membership_plan(buyer)
    created_at = buyer.created_at.isoformat() if buyer.created_at else "Unknown time"
    phone = buyer.phone.strip() if buyer.phone else "Not provided"
    return [
        f"A new OTDZEN subscriber just created an account.",
        "",
        f"Buyer ID: {buyer.id}",
        f"Name: {buyer.legal_name}",
        f"Email: {buyer.email}",
        f"Phone: {phone}",
        f"Home state: {(buyer.home_state or 'Unknown').strip().upper() or 'Unknown'}",
        f"Plan tier: {membership_plan.tier}",
        f"Plan label: {membership_plan.label}",
        f"Created at: {created_at}",
    ]


async def notify_new_subscriber(buyer: Buyer) -> int:
    recipients = [
        recipient
        for recipient in subscriber_alert_recipients()
        if recipient != buyer.email.strip().lower()
    ]
    if not recipients:
        return 0
    if not email_adapter.is_configured():
        logger.warning("Skipping subscriber notification because outbound email is not configured")
        return 0

    subject = f"New OTDZEN subscriber: {buyer.legal_name}"
    body_text = "\n".join(_notification_lines(buyer))
    body_html = render_freeform_html_fallback(
        subject=subject,
        body_text=body_text,
        chrome_variant="initial",
    )
    headers = {
        "X-OTDZEN-Notification": "buyer-signup",
        "X-OTDZEN-Buyer-ID": str(buyer.id),
    }

    delivered = 0
    for recipient in recipients:
        try:
            await email_adapter.send_simple_email(
                to_address=recipient,
                subject=subject,
                body_text=body_text,
                body_html=body_html,
                headers=headers,
            )
            delivered += 1
        except Exception:
            logger.exception("Failed to deliver new subscriber notification to %s", recipient)
    return delivered
