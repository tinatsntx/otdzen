from __future__ import annotations

import asyncio
import base64
import imaplib
import json
import logging
import os
import smtplib
import ssl
import textwrap
import urllib.error
import urllib.request
from dataclasses import dataclass
from email.message import EmailMessage
from email.policy import default as default_policy
from email.parser import BytesParser
from email.utils import formataddr, make_msgid
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec


logger = logging.getLogger("otdzen.messaging")

SENDGRID_MAIL_SEND_URL = "https://api.sendgrid.com/v3/mail/send"


def _env_flag(name: str, default: bool = False) -> bool:
    raw_value = os.getenv(name, "").strip().lower()
    if not raw_value:
        return default
    return raw_value in {"1", "true", "yes", "on"}


def _wrap_public_key(raw_key: str) -> str:
    normalized = raw_key.strip()
    if "BEGIN PUBLIC KEY" in normalized:
        return normalized
    wrapped = "\n".join(textwrap.wrap(normalized, 64))
    return f"-----BEGIN PUBLIC KEY-----\n{wrapped}\n-----END PUBLIC KEY-----\n"


def _trace_headers(
    *,
    conversation_id: int,
    message_id: int,
    dealer_id: int | None,
    vehicle_request_id: int | None,
    provider: str,
) -> dict[str, str]:
    headers = {
        "X-OTDZEN-Conversation-ID": str(conversation_id),
        "X-OTDZEN-Message-ID": str(message_id),
        "X-OTDZEN-Comms-Provider": provider,
    }
    if dealer_id is not None:
        headers["X-OTDZEN-Dealer-ID"] = str(dealer_id)
    if vehicle_request_id is not None:
        headers["X-OTDZEN-Vehicle-Request-ID"] = str(vehicle_request_id)
    return headers


@dataclass(frozen=True)
class OutboundSendResult:
    provider: str
    reply_to: str | None
    provider_message_id: str | None
    internet_message_id: str
    request_payload: dict[str, Any]
    response_payload: dict[str, Any]
    status_code: int


@dataclass(frozen=True)
class ImapEnvelope:
    uid: str
    raw_message: bytes


class CommsProviderBase:
    provider = "unknown"

    @property
    def from_email(self) -> str:
        return (
            os.getenv("EMAIL_FROM", "").strip()
            or os.getenv("OTDZEN_SMTP_FROM_EMAIL", "").strip()
        )

    @property
    def from_name(self) -> str:
        return (
            os.getenv("EMAIL_FROM_NAME", "").strip()
            or os.getenv("OTDZEN_SMTP_FROM_NAME", "").strip()
            or "OTDZEN Buying Desk"
        )

    @property
    def default_reply_to(self) -> str:
        return (
            os.getenv("EMAIL_REPLY_TO", "").strip()
            or os.getenv("OTDZEN_REPLY_TO_DOMAIN", "").strip()
            or self.from_email
        )

    @property
    def parse_enabled(self) -> bool:
        return False

    @property
    def parse_hostname(self) -> str:
        return ""

    @property
    def imap_enabled(self) -> bool:
        return _env_flag("IMAP_INGEST_ENABLED", default=False)

    @property
    def imap_host(self) -> str:
        return os.getenv("IMAP_HOST", "").strip()

    @property
    def imap_port(self) -> int:
        raw_value = os.getenv("IMAP_PORT", "").strip()
        if raw_value:
            try:
                return int(raw_value)
            except ValueError:
                pass
        return 993 if self.imap_use_tls else 143

    @property
    def imap_username(self) -> str:
        return (
            os.getenv("IMAP_USERNAME", "").strip()
            or os.getenv("SMTP_USERNAME", "").strip()
            or self.from_email
        )

    @property
    def imap_password(self) -> str:
        return (
            os.getenv("IMAP_PASSWORD", "").strip()
            or os.getenv("SMTP_PASSWORD", "").strip()
        )

    @property
    def imap_mailbox(self) -> str:
        return os.getenv("IMAP_MAILBOX", "").strip() or "INBOX"

    @property
    def imap_use_tls(self) -> bool:
        return _env_flag("IMAP_USE_TLS", default=True)

    @property
    def imap_poll_seconds(self) -> int:
        raw_value = os.getenv("IMAP_POLL_SECONDS", "").strip()
        if raw_value:
            try:
                return max(int(raw_value), 15)
            except ValueError:
                pass
        return 60

    def is_configured(self) -> bool:
        raise NotImplementedError

    def reply_to_address(self, conversation_id: int) -> str | None:
        if self.parse_enabled and self.parse_hostname:
            return f"dealer+{conversation_id}@{self.parse_hostname}"
        if self.default_reply_to and "@" in self.default_reply_to:
            return self.default_reply_to
        return self.from_email or None

    async def send_outbound(
        self,
        *,
        to_address: str,
        subject: str,
        body_text: str,
        conversation_id: int,
        message_id: int,
        dealer_id: int | None,
        vehicle_request_id: int | None,
        body_html: str | None = None,
        in_reply_to: str | None = None,
        references: str | None = None,
    ) -> OutboundSendResult:
        raise NotImplementedError

    def verify_event_signature(self, *, signature: str | None, timestamp: str | None, payload: bytes) -> bool:
        return True

    def verify_parse_signature(self, *, signature: str | None, timestamp: str | None, payload: bytes) -> bool:
        return True

    async def poll_inbound(self, *, max_messages: int = 20) -> list[ImapEnvelope]:
        if not self.imap_enabled or not self.imap_host or not self.imap_username or not self.imap_password:
            return []
        return await asyncio.to_thread(self._poll_inbound_sync, max_messages)

    def _poll_inbound_sync(self, max_messages: int) -> list[ImapEnvelope]:
        client = self._open_imap_client()
        envelopes: list[ImapEnvelope] = []
        try:
            client.login(self.imap_username, self.imap_password)
            client.select(self.imap_mailbox)
            status, data = client.uid("search", None, "UNSEEN")
            if status != "OK" or not data:
                return []

            uids = [uid for uid in data[0].decode("utf-8").split() if uid][-max_messages:]
            for uid in uids:
                status, message_data = client.uid("fetch", uid, "(RFC822)")
                if status != "OK":
                    continue
                for part in message_data:
                    if not isinstance(part, tuple) or len(part) < 2:
                        continue
                    raw_message = part[1]
                    if raw_message:
                        envelopes.append(ImapEnvelope(uid=uid, raw_message=raw_message))
                        break
        finally:
            self._close_imap_client(client)

        return envelopes

    def parse_rfc822_headers(self, raw_message: bytes) -> dict[str, str | None]:
        message = BytesParser(policy=default_policy).parsebytes(raw_message)
        return {
            "subject": str(message.get("subject", "")).strip() or None,
            "from": str(message.get("from", "")).strip() or None,
            "to": str(message.get("to", "")).strip() or None,
            "message_id": str(message.get("message-id", "")).strip() or None,
            "in_reply_to": str(message.get("in-reply-to", "")).strip() or None,
            "references": str(message.get("references", "")).strip() or None,
        }

    def _reply_domain(self) -> str | None:
        if self.parse_hostname:
            return self.parse_hostname
        if self.from_email and "@" in self.from_email:
            return self.from_email.split("@", 1)[1]
        return None

    def _open_imap_client(self) -> imaplib.IMAP4 | imaplib.IMAP4_SSL:
        if self.imap_use_tls:
            return imaplib.IMAP4_SSL(self.imap_host, self.imap_port)
        return imaplib.IMAP4(self.imap_host, self.imap_port)

    def _close_imap_client(self, client: imaplib.IMAP4 | imaplib.IMAP4_SSL) -> None:
        try:
            client.close()
        except Exception:
            pass
        try:
            client.logout()
        except Exception:
            pass


class SendGridProvider(CommsProviderBase):
    provider = "sendgrid"

    @property
    def api_key(self) -> str:
        return os.getenv("SENDGRID_API_KEY", "").strip()

    @property
    def parse_enabled(self) -> bool:
        return _env_flag("SENDGRID_PARSE_ENABLED", default=False)

    @property
    def parse_hostname(self) -> str:
        return os.getenv("SENDGRID_PARSE_HOSTNAME", "").strip()

    @property
    def parse_allow_unsigned(self) -> bool:
        return _env_flag("SENDGRID_PARSE_ALLOW_UNSIGNED", default=False)

    @property
    def parse_public_key(self) -> str:
        return os.getenv("SENDGRID_PARSE_WEBHOOK_PUBLIC_KEY", "").strip()

    @property
    def event_allow_unsigned(self) -> bool:
        return _env_flag("SENDGRID_EVENT_WEBHOOK_ALLOW_UNSIGNED", default=False)

    @property
    def event_public_key(self) -> str:
        return os.getenv("SENDGRID_EVENT_WEBHOOK_PUBLIC_KEY", "").strip()

    def is_configured(self) -> bool:
        return bool(self.api_key and self.from_email)

    async def send_outbound(
        self,
        *,
        to_address: str,
        subject: str,
        body_text: str,
        conversation_id: int,
        message_id: int,
        dealer_id: int | None,
        vehicle_request_id: int | None,
        body_html: str | None = None,
        in_reply_to: str | None = None,
        references: str | None = None,
    ) -> OutboundSendResult:
        if not self.is_configured():
            raise RuntimeError("SendGrid is not configured for outbound dealer messaging")

        generated_message_id = make_msgid(domain=self._reply_domain() or None)
        internet_message_id = generated_message_id.strip("<>")
        reply_to = self.reply_to_address(conversation_id)
        custom_args = {
            "conversation_id": str(conversation_id),
            "message_id": str(message_id),
            "env": os.getenv("APP_ENV", "").strip() or os.getenv("ENVIRONMENT", "").strip() or "local",
        }
        if dealer_id is not None:
            custom_args["dealer_id"] = str(dealer_id)
        if vehicle_request_id is not None:
            custom_args["vehicle_request_id"] = str(vehicle_request_id)

        payload: dict[str, Any] = {
            "personalizations": [
                {
                    "to": [{"email": to_address}],
                    "subject": subject,
                    "custom_args": custom_args,
                }
            ],
            "from": {"email": self.from_email, "name": self.from_name},
            "content": [{"type": "text/plain", "value": body_text}],
            "headers": {
                "Message-ID": generated_message_id,
                **_trace_headers(
                    conversation_id=conversation_id,
                    message_id=message_id,
                    dealer_id=dealer_id,
                    vehicle_request_id=vehicle_request_id,
                    provider=self.provider,
                ),
            },
        }
        if body_html:
            payload["content"].append({"type": "text/html", "value": body_html})
        if reply_to:
            payload["reply_to"] = {"email": reply_to}
        if in_reply_to:
            payload["headers"]["In-Reply-To"] = in_reply_to
        if references:
            payload["headers"]["References"] = references

        logger.info(
            "Sending SendGrid email conversation=%s message=%s to=%s",
            conversation_id,
            message_id,
            to_address,
        )
        return await asyncio.to_thread(self._send_outbound_sync, payload, reply_to, internet_message_id)

    def _send_outbound_sync(
        self,
        payload: dict[str, Any],
        reply_to: str | None,
        internet_message_id: str,
    ) -> OutboundSendResult:
        request_body = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            SENDGRID_MAIL_SEND_URL,
            data=request_body,
            method="POST",
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                status_code = response.getcode()
                response_body = response.read().decode("utf-8", errors="replace")
                response_headers = dict(response.headers.items())
        except urllib.error.HTTPError as exc:
            response_body = exc.read().decode("utf-8", errors="replace")
            logger.exception("SendGrid outbound send failed: %s", response_body)
            raise RuntimeError(
                f"SendGrid send failed with status {exc.code}: {response_body or exc.reason}"
            ) from exc
        except urllib.error.URLError as exc:
            logger.exception("SendGrid outbound send failed")
            raise RuntimeError(f"SendGrid send failed: {exc.reason}") from exc

        provider_message_id = response_headers.get("X-Message-Id") or response_headers.get("X-Message-ID")
        response_payload: dict[str, Any] = {"headers": response_headers}
        if response_body:
            try:
                response_payload["body"] = json.loads(response_body)
            except json.JSONDecodeError:
                response_payload["body"] = response_body

        return OutboundSendResult(
            provider=self.provider,
            reply_to=reply_to,
            provider_message_id=provider_message_id,
            internet_message_id=internet_message_id,
            request_payload=payload,
            response_payload=response_payload,
            status_code=status_code,
        )

    def verify_event_signature(self, *, signature: str | None, timestamp: str | None, payload: bytes) -> bool:
        return self._verify_signature(
            public_key=self.event_public_key,
            allow_unsigned=self.event_allow_unsigned,
            signature=signature,
            timestamp=timestamp,
            payload=payload,
        )

    def verify_parse_signature(self, *, signature: str | None, timestamp: str | None, payload: bytes) -> bool:
        return self._verify_signature(
            public_key=self.parse_public_key,
            allow_unsigned=self.parse_allow_unsigned,
            signature=signature,
            timestamp=timestamp,
            payload=payload,
        )

    def _verify_signature(
        self,
        *,
        public_key: str,
        allow_unsigned: bool,
        signature: str | None,
        timestamp: str | None,
        payload: bytes,
    ) -> bool:
        if not signature or not timestamp:
            return allow_unsigned and not public_key
        if not public_key:
            return allow_unsigned

        try:
            key = serialization.load_pem_public_key(_wrap_public_key(public_key).encode("utf-8"))
            assert isinstance(key, ec.EllipticCurvePublicKey)
            key.verify(
                base64.b64decode(signature),
                timestamp.encode("utf-8") + payload,
                ec.ECDSA(hashes.SHA256()),
            )
            return True
        except (InvalidSignature, ValueError, TypeError):
            return False


class PrivateEmailProvider(CommsProviderBase):
    provider = "private_email"

    @property
    def smtp_host(self) -> str:
        return (
            os.getenv("SMTP_HOST", "").strip()
            or os.getenv("OTDZEN_SMTP_HOST", "").strip()
            or "mail.privateemail.com"
        )

    @property
    def smtp_port(self) -> int:
        raw_value = os.getenv("SMTP_PORT", "").strip() or os.getenv("OTDZEN_SMTP_PORT", "").strip()
        if raw_value:
            try:
                return int(raw_value)
            except ValueError:
                pass
        return 465 if self.smtp_use_ssl else 587

    @property
    def smtp_username(self) -> str:
        return (
            os.getenv("SMTP_USERNAME", "").strip()
            or os.getenv("OTDZEN_SMTP_USERNAME", "").strip()
            or self.from_email
        )

    @property
    def smtp_password(self) -> str:
        return (
            os.getenv("SMTP_PASSWORD", "").strip()
            or os.getenv("OTDZEN_SMTP_PASSWORD", "").strip()
        )

    @property
    def smtp_use_ssl(self) -> bool:
        return _env_flag("SMTP_USE_SSL", default=False)

    @property
    def smtp_use_starttls(self) -> bool:
        return _env_flag("SMTP_USE_STARTTLS", default=not self.smtp_use_ssl)

    @property
    def smtp_timeout_seconds(self) -> int:
        raw_value = os.getenv("SMTP_TIMEOUT_SECONDS", "").strip()
        if raw_value:
            try:
                return max(int(raw_value), 5)
            except ValueError:
                pass
        return 30

    @property
    def sent_mailbox(self) -> str:
        return os.getenv("SMTP_SENT_MAILBOX", "").strip() or "Sent"

    @property
    def imap_host(self) -> str:
        return super().imap_host or "mail.privateemail.com"

    def is_configured(self) -> bool:
        return bool(self.smtp_host and self.smtp_username and self.smtp_password and self.from_email)

    async def send_outbound(
        self,
        *,
        to_address: str,
        subject: str,
        body_text: str,
        conversation_id: int,
        message_id: int,
        dealer_id: int | None,
        vehicle_request_id: int | None,
        body_html: str | None = None,
        in_reply_to: str | None = None,
        references: str | None = None,
    ) -> OutboundSendResult:
        if not self.is_configured():
            raise RuntimeError("Private Email SMTP is not configured for outbound dealer messaging")

        generated_message_id = make_msgid(domain=self._reply_domain() or None)
        internet_message_id = generated_message_id.strip("<>")
        reply_to = self.reply_to_address(conversation_id)
        trace_headers = _trace_headers(
            conversation_id=conversation_id,
            message_id=message_id,
            dealer_id=dealer_id,
            vehicle_request_id=vehicle_request_id,
            provider=self.provider,
        )
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = formataddr((self.from_name, self.from_email))
        message["To"] = to_address
        message["Message-ID"] = generated_message_id
        if reply_to:
            message["Reply-To"] = reply_to
        if in_reply_to:
            message["In-Reply-To"] = in_reply_to
        if references:
            message["References"] = references
        for key, value in trace_headers.items():
            message[key] = value
        message.set_content(body_text)
        if body_html:
            message.add_alternative(body_html, subtype="html")

        request_payload = {
            "smtp_host": self.smtp_host,
            "smtp_port": self.smtp_port,
            "reply_to": reply_to,
            "headers": {"Message-ID": generated_message_id, **trace_headers},
            "to_address": to_address,
            "subject": subject,
        }
        logger.info(
            "Sending Private Email SMTP message conversation=%s message=%s to=%s",
            conversation_id,
            message_id,
            to_address,
        )
        return await asyncio.to_thread(
            self._send_outbound_sync,
            message,
            request_payload,
            reply_to,
            internet_message_id,
        )

    def _send_outbound_sync(
        self,
        message: EmailMessage,
        request_payload: dict[str, Any],
        reply_to: str | None,
        internet_message_id: str,
    ) -> OutboundSendResult:
        client: smtplib.SMTP | smtplib.SMTP_SSL
        if self.smtp_use_ssl:
            client = smtplib.SMTP_SSL(self.smtp_host, self.smtp_port, timeout=self.smtp_timeout_seconds)
        else:
            client = smtplib.SMTP(self.smtp_host, self.smtp_port, timeout=self.smtp_timeout_seconds)

        send_errors: dict[str, tuple[int, bytes]] = {}
        try:
            with client:
                client.ehlo()
                if self.smtp_use_starttls and not self.smtp_use_ssl:
                    client.starttls(context=ssl.create_default_context())
                    client.ehlo()
                client.login(self.smtp_username, self.smtp_password)
                send_errors = client.send_message(message)
        except smtplib.SMTPException as exc:
            logger.exception("Private Email SMTP send failed")
            raise RuntimeError(f"Private Email SMTP send failed: {exc}") from exc
        except OSError as exc:
            logger.exception("Private Email SMTP send failed")
            raise RuntimeError(f"Private Email SMTP send failed: {exc}") from exc

        if send_errors:
            raise RuntimeError(f"Private Email SMTP rejected recipients: {send_errors}")

        sent_mailbox_mirrored = self._append_to_sent_mailbox(message.as_bytes(policy=default_policy))
        response_payload = {
            "smtp_host": self.smtp_host,
            "smtp_port": self.smtp_port,
            "sent_mailbox": self.sent_mailbox,
            "sent_mailbox_mirrored": sent_mailbox_mirrored,
        }
        return OutboundSendResult(
            provider=self.provider,
            reply_to=reply_to,
            provider_message_id=internet_message_id,
            internet_message_id=internet_message_id,
            request_payload=request_payload,
            response_payload=response_payload,
            status_code=250,
        )

    def _append_to_sent_mailbox(self, raw_message: bytes) -> bool:
        if not self.sent_mailbox or not self.imap_host or not self.imap_username or not self.imap_password:
            return False

        client = self._open_imap_client()
        try:
            client.login(self.imap_username, self.imap_password)
            status, _ = client.append(self.sent_mailbox, None, None, raw_message)
            if status == "OK":
                return True
            logger.warning("Failed to append outbound message to sent mailbox %s", self.sent_mailbox)
            return False
        except Exception:
            logger.warning("Failed to append outbound message to sent mailbox", exc_info=True)
            return False
        finally:
            self._close_imap_client(client)


class MessagingAdapter:
    def __init__(self) -> None:
        self._sendgrid_provider = SendGridProvider()
        self._private_email_provider = PrivateEmailProvider()

    @property
    def provider(self) -> str:
        return self._active_provider().provider

    @property
    def from_email(self) -> str:
        return self._active_provider().from_email

    @property
    def from_name(self) -> str:
        return self._active_provider().from_name

    @property
    def default_reply_to(self) -> str:
        return self._active_provider().default_reply_to

    @property
    def parse_enabled(self) -> bool:
        return self._active_provider().parse_enabled

    @property
    def imap_enabled(self) -> bool:
        return self._active_provider().imap_enabled

    @property
    def imap_poll_seconds(self) -> int:
        return self._active_provider().imap_poll_seconds

    def is_configured(self) -> bool:
        return self._active_provider().is_configured()

    def reply_to_address(self, conversation_id: int) -> str | None:
        return self._active_provider().reply_to_address(conversation_id)

    async def send_outbound(self, **kwargs: Any) -> OutboundSendResult:
        return await self._active_provider().send_outbound(**kwargs)

    async def poll_inbound(self, *, max_messages: int = 20) -> list[ImapEnvelope]:
        return await self._active_provider().poll_inbound(max_messages=max_messages)

    def parse_rfc822_headers(self, raw_message: bytes) -> dict[str, str | None]:
        return self._active_provider().parse_rfc822_headers(raw_message)

    def verify_event_signature(self, *, signature: str | None, timestamp: str | None, payload: bytes) -> bool:
        return self._sendgrid_provider.verify_event_signature(
            signature=signature,
            timestamp=timestamp,
            payload=payload,
        )

    def verify_parse_signature(self, *, signature: str | None, timestamp: str | None, payload: bytes) -> bool:
        return self._sendgrid_provider.verify_parse_signature(
            signature=signature,
            timestamp=timestamp,
            payload=payload,
        )

    def _active_provider(self) -> CommsProviderBase:
        provider_name = os.getenv("OTDZEN_COMMS_PROVIDER", "").strip().lower()
        if provider_name == "sendgrid":
            return self._sendgrid_provider
        if provider_name == "private_email":
            return self._private_email_provider
        if self._private_email_provider.is_configured():
            return self._private_email_provider
        return self._sendgrid_provider


email_adapter = MessagingAdapter()
