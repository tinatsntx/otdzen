import asyncio
import logging
import os
import smtplib
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from typing import Optional

logger = logging.getLogger("otdzen.messaging")


class EmailAdapter:
    def __init__(self):
        self.provider = "smtp"

    def is_configured(self) -> bool:
        return bool(self.smtp_host and self.from_email)

    @property
    def smtp_host(self) -> str:
        return os.getenv("OTDZEN_SMTP_HOST", "").strip()

    @property
    def smtp_port(self) -> int:
        raw_port = os.getenv("OTDZEN_SMTP_PORT", "").strip()
        if raw_port:
            try:
                return int(raw_port)
            except ValueError:
                pass
        return 465 if self.use_ssl else 587

    @property
    def smtp_username(self) -> str:
        return os.getenv("OTDZEN_SMTP_USERNAME", "").strip()

    @property
    def smtp_password(self) -> str:
        return os.getenv("OTDZEN_SMTP_PASSWORD", "").strip()

    @property
    def use_ssl(self) -> bool:
        return os.getenv("OTDZEN_SMTP_USE_SSL", "").strip().lower() in {"1", "true", "yes"}

    @property
    def use_starttls(self) -> bool:
        raw_value = os.getenv("OTDZEN_SMTP_USE_STARTTLS", "").strip().lower()
        if raw_value in {"0", "false", "no"}:
            return False
        return not self.use_ssl

    @property
    def from_email(self) -> str:
        return os.getenv("OTDZEN_SMTP_FROM_EMAIL", "").strip()

    @property
    def from_name(self) -> str:
        return os.getenv("OTDZEN_SMTP_FROM_NAME", "").strip() or "OTDZEN"

    @property
    def reply_to_domain(self) -> str:
        configured_domain = os.getenv("OTDZEN_REPLY_TO_DOMAIN", "").strip()
        if configured_domain:
            return configured_domain
        if "@" in self.from_email:
            return self.from_email.split("@", 1)[1]
        return ""

    async def send_outbound(
        self,
        to_address: str,
        subject: str,
        body: str,
        conversation_id: int,
        *,
        in_reply_to: str | None = None,
    ) -> str:
        """
        Send an email and track it back to the conversation.
        """
        normalized_to_address = to_address.strip()
        if not normalized_to_address:
            raise ValueError("A dealer contact email is required before a message can be sent")

        if not self.is_configured():
            raise RuntimeError("SMTP is not configured for outbound dealer messaging")

        logger.info(
            "Sending email to %s (Conv: %s) via %s:%s",
            normalized_to_address,
            conversation_id,
            self.smtp_host,
            self.smtp_port,
        )
        return await asyncio.to_thread(
            self._send_smtp,
            to_address=normalized_to_address,
            subject=subject,
            body=body,
            conversation_id=conversation_id,
            in_reply_to=in_reply_to,
        )

    def _send_smtp(
        self,
        *,
        to_address: str,
        subject: str,
        body: str,
        conversation_id: int,
        in_reply_to: str | None = None,
    ) -> str:
        reply_to = self._reply_to_address(conversation_id)
        disclosure = "\n\n---\nDelivered by OTDZEN AI Buyer Agent."
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = formataddr((self.from_name, self.from_email))
        message["To"] = to_address
        if reply_to:
            message["Reply-To"] = reply_to
        if in_reply_to:
            message["In-Reply-To"] = in_reply_to
            message["References"] = in_reply_to

        message_id = make_msgid(domain=self.reply_to_domain or None)
        message["Message-ID"] = message_id
        message.set_content(body + disclosure)

        if self.use_ssl:
            with smtplib.SMTP_SSL(self.smtp_host, self.smtp_port, timeout=30) as client:
                self._authenticate(client)
                client.send_message(message)
        else:
            with smtplib.SMTP(self.smtp_host, self.smtp_port, timeout=30) as client:
                client.ehlo()
                if self.use_starttls:
                    client.starttls()
                    client.ehlo()
                self._authenticate(client)
                client.send_message(message)

        return message_id.strip("<>")

    def _authenticate(self, client: smtplib.SMTP) -> None:
        if self.smtp_username and self.smtp_password:
            client.login(self.smtp_username, self.smtp_password)

    def _reply_to_address(self, conversation_id: int) -> str | None:
        if not self.reply_to_domain:
            return None
        return f"reply+{conversation_id}@{self.reply_to_domain}"

    async def poll_inbound(self):
        """
        Stub for checking the mailbox for replies.
        In reality, we would use webhooks or IMAP idle.
        """
        pass

email_adapter = EmailAdapter()
