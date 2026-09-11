from __future__ import annotations

import asyncio
import base64
import imaplib
import json
import logging
import os
import re
import shlex
import smtplib
import ssl
import textwrap
import time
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

from services.messaging.email_archive import append_to_imap_mailbox
from services.messaging.email_renderer import render_freeform_html_fallback
from services.messaging.email_threading import build_reference_chain, canonical_message_id
from services.messaging.threading import build_conversation_reply_alias
from services.messaging.models import ArchiveResult, EmailArchiveConfig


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
class PreparedOutboundMessage:
    message: EmailMessage
    message_id_header: str
    internet_message_id: str
    reply_to_email: str | None
    reply_to_name: str | None
    body_html: str


@dataclass(frozen=True)
class OutboundSendResult:
    provider: str
    reply_to: str | None
    provider_message_id: str | None
    internet_message_id: str
    request_payload: dict[str, Any]
    response_payload: dict[str, Any]
    status_code: int
    archive_mode: str = "none"
    archive_success: bool = False
    archive_details: str | None = None


@dataclass(frozen=True)
class SimpleEmailSendResult:
    provider: str
    provider_message_id: str | None
    internet_message_id: str
    status_code: int


class SendGridSendError(RuntimeError):
    """SendGrid send failure that preserves retryability for outbox retries."""

    def __init__(self, message: str, *, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code

    @property
    def transient(self) -> bool:
        # No status code means the request never got a provider response
        # (connection/timeout) — the send is ambiguous but retry-safe enough
        # for notification outbox delivery. 4xx rejections are permanent.
        if self.status_code is None:
            return True
        return self.status_code == 429 or self.status_code >= 500


@dataclass(frozen=True)
class ImapEnvelope:
    uid: str
    raw_message: bytes


def build_outbound_email_message(
    *,
    provider: str,
    from_email: str,
    from_name: str,
    to_address: str,
    subject: str,
    body_text: str,
    body_html: str | None,
    reply_to_email: str | None,
    reply_to_name: str | None,
    in_reply_to: str | None,
    references: str | None,
    trace_headers: dict[str, str],
    message_id_domain: str | None,
    message_id_header: str | None = None,
    deterministic_boundaries: bool = False,
) -> PreparedOutboundMessage:
    resolved_message_id = canonical_message_id(message_id_header) or make_msgid(domain=message_id_domain or None)
    resolved_body_html = body_html or render_freeform_html_fallback(
        subject=subject,
        body_text=body_text,
        chrome_variant="reply" if in_reply_to or references else "initial",
    )
    normalized_reply_to = reply_to_email.strip() if reply_to_email else None
    normalized_references = build_reference_chain(previous_references=references, parent_message_id=None)
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = formataddr((from_name, from_email))
    message["To"] = to_address
    message["Message-ID"] = resolved_message_id
    if normalized_reply_to:
        message["Reply-To"] = formataddr((reply_to_name or from_name, normalized_reply_to))
    if in_reply_to:
        message["In-Reply-To"] = canonical_message_id(in_reply_to)
    if normalized_references:
        message["References"] = normalized_references
    for key, value in trace_headers.items():
        message[key] = value
    message["X-OTDZEN-Body-Format"] = "multipart"
    message.set_content(body_text)
    message.add_alternative(resolved_body_html, subtype="html")
    if deterministic_boundaries:
        _assign_deterministic_boundaries(message, resolved_message_id)
    return PreparedOutboundMessage(
        message=message,
        message_id_header=resolved_message_id,
        internet_message_id=resolved_message_id,
        reply_to_email=normalized_reply_to,
        reply_to_name=reply_to_name or None,
        body_html=resolved_body_html,
    )


class CommsProviderBase:
    provider = "unknown"

    @property
    def from_email(self) -> str:
        return (
            os.getenv("MAIL_FROM_EMAIL", "").strip()
            or os.getenv("EMAIL_FROM", "").strip()
            or os.getenv("OTDZEN_SMTP_FROM_EMAIL", "").strip()
        )

    @property
    def from_name(self) -> str:
        return (
            os.getenv("MAIL_FROM_NAME", "").strip()
            or os.getenv("EMAIL_FROM_NAME", "").strip()
            or os.getenv("OTDZEN_SMTP_FROM_NAME", "").strip()
            or "OTDZEN Buying Desk"
        )

    @property
    def reply_to_name(self) -> str:
        return (
            os.getenv("MAIL_REPLY_TO_NAME", "").strip()
            or os.getenv("EMAIL_REPLY_TO_NAME", "").strip()
            or self.from_name
        )

    @property
    def default_reply_to(self) -> str:
        configured = (
            os.getenv("MAIL_REPLY_TO_EMAIL", "").strip()
            or os.getenv("EMAIL_REPLY_TO", "").strip()
        )
        if configured and "@" in configured:
            return configured
        return self.from_email

    @property
    def archive_config(self) -> EmailArchiveConfig:
        return EmailArchiveConfig.from_env()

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
        return os.getenv("IMAP_PASSWORD", "").strip() or os.getenv("SMTP_PASSWORD", "").strip()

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
                return max(int(raw_value), 60)
            except ValueError:
                pass
        return 60

    @property
    def imap_search_criteria(self) -> tuple[str, ...]:
        raw_value = (
            os.getenv("IMAP_INGEST_SEARCH_CRITERIA", "").strip()
            or os.getenv("IMAP_SEARCH_CRITERIA", "").strip()
            or "UNSEEN"
        )
        try:
            parsed = tuple(part for part in shlex.split(raw_value) if part)
        except ValueError:
            parsed = ()
        return parsed or ("UNSEEN",)

    def is_configured(self) -> bool:
        raise NotImplementedError

    def reply_to_address(self, conversation_id: int) -> str | None:
        if self.parse_enabled and self.parse_hostname:
            reply_alias = build_conversation_reply_alias(conversation_id, self.parse_hostname)
            if reply_alias:
                return reply_alias
        if self.default_reply_to and "@" in self.default_reply_to:
            return self.default_reply_to
        return self.from_email or None

    def _prepare_simple_message(
        self,
        *,
        to_address: str,
        subject: str,
        body_text: str,
        body_html: str | None,
        reply_to_email: str | None,
        reply_to_name: str | None,
        headers: dict[str, str] | None,
    ) -> PreparedOutboundMessage:
        return build_outbound_email_message(
            provider=self.provider,
            from_email=self.from_email,
            from_name=self.from_name,
            to_address=to_address,
            subject=subject,
            body_text=body_text,
            body_html=body_html,
            reply_to_email=reply_to_email if reply_to_email is not None else self.default_reply_to,
            reply_to_name=reply_to_name or self.reply_to_name,
            in_reply_to=None,
            references=None,
            trace_headers=headers or {},
            message_id_domain=self._reply_domain(),
        )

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

    async def send_simple_email(
        self,
        *,
        to_address: str,
        subject: str,
        body_text: str,
        body_html: str | None = None,
        reply_to_email: str | None = None,
        reply_to_name: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> SimpleEmailSendResult:
        raise NotImplementedError

    def verify_event_signature(self, *, signature: str | None, timestamp: str | None, payload: bytes) -> bool:
        return True

    def verify_parse_signature(self, *, signature: str | None, timestamp: str | None, payload: bytes) -> bool:
        return True

    async def poll_inbound(self, *, max_messages: int = 20) -> list[ImapEnvelope]:
        if not self.imap_enabled or not self.imap_host or not self.imap_username or not self.imap_password:
            return []
        return await asyncio.to_thread(self._poll_inbound_sync, max_messages)

    async def mark_inbound_seen(self, uid: str) -> bool:
        if not uid or not self.imap_enabled or not self.imap_host or not self.imap_username or not self.imap_password:
            return False
        return await asyncio.to_thread(self._mark_inbound_seen_sync, uid)

    def _poll_inbound_sync(self, max_messages: int) -> list[ImapEnvelope]:
        client = self._open_imap_client()
        envelopes: list[ImapEnvelope] = []
        try:
            client.login(self.imap_username, self.imap_password)
            client.select(self.imap_mailbox)
            status, data = client.uid("search", None, *self.imap_search_criteria)
            if status != "OK" or not data:
                return []

            uids = [uid for uid in data[0].decode("utf-8").split() if uid][-max_messages:]
            for uid in uids:
                status, message_data = client.uid("fetch", uid, "(BODY.PEEK[])")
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

    def _mark_inbound_seen_sync(self, uid: str) -> bool:
        client = self._open_imap_client()
        try:
            client.login(self.imap_username, self.imap_password)
            client.select(self.imap_mailbox)
            status, _data = client.uid("store", uid, "+FLAGS.SILENT", r"(\Seen)")
            return status == "OK"
        except Exception:
            logger.exception("IMAP mark-seen failed for uid=%s", uid)
            return False
        finally:
            self._close_imap_client(client)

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

    def _prepare_outbound_message(
        self,
        *,
        to_address: str,
        subject: str,
        body_text: str,
        body_html: str | None,
        conversation_id: int,
        message_id: int,
        dealer_id: int | None,
        vehicle_request_id: int | None,
        in_reply_to: str | None,
        references: str | None,
    ) -> PreparedOutboundMessage:
        trace_headers = _trace_headers(
            conversation_id=conversation_id,
            message_id=message_id,
            dealer_id=dealer_id,
            vehicle_request_id=vehicle_request_id,
            provider=self.provider,
        )
        return build_outbound_email_message(
            provider=self.provider,
            from_email=self.from_email,
            from_name=self.from_name,
            to_address=to_address,
            subject=subject,
            body_text=body_text,
            body_html=body_html,
            reply_to_email=self.reply_to_address(conversation_id),
            reply_to_name=self.reply_to_name,
            in_reply_to=in_reply_to,
            references=references,
            trace_headers=trace_headers,
            message_id_domain=self._reply_domain(),
        )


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

        prepared = self._prepare_outbound_message(
            to_address=to_address,
            subject=subject,
            body_text=body_text,
            body_html=body_html,
            conversation_id=conversation_id,
            message_id=message_id,
            dealer_id=dealer_id,
            vehicle_request_id=vehicle_request_id,
            in_reply_to=in_reply_to,
            references=references,
        )
        custom_args = {
            "conversation_id": str(conversation_id),
            "message_id": str(message_id),
            "env": os.getenv("APP_ENV", "").strip() or os.getenv("ENVIRONMENT", "").strip() or "local",
        }
        if dealer_id is not None:
            custom_args["dealer_id"] = str(dealer_id)
        if vehicle_request_id is not None:
            custom_args["vehicle_request_id"] = str(vehicle_request_id)

        archive_config = self.archive_config
        personalization: dict[str, Any] = {
            "to": [{"email": to_address}],
            "subject": subject,
            "custom_args": custom_args,
        }
        if archive_config.mode == "bcc" and archive_config.bcc_email:
            personalization["bcc"] = [{"email": archive_config.bcc_email}]

        payload: dict[str, Any] = {
            "personalizations": [personalization],
            "from": {"email": self.from_email, "name": self.from_name},
            "content": [
                {"type": "text/plain", "value": body_text},
                {"type": "text/html", "value": prepared.body_html},
            ],
            "headers": {
                "Message-ID": prepared.message_id_header,
                **_trace_headers(
                    conversation_id=conversation_id,
                    message_id=message_id,
                    dealer_id=dealer_id,
                    vehicle_request_id=vehicle_request_id,
                    provider=self.provider,
                ),
            },
        }
        if prepared.reply_to_email:
            payload["reply_to"] = {
                "email": prepared.reply_to_email,
                "name": prepared.reply_to_name or self.reply_to_name,
            }
        if in_reply_to:
            payload["headers"]["In-Reply-To"] = canonical_message_id(in_reply_to)
        if references:
            payload["headers"]["References"] = build_reference_chain(previous_references=references, parent_message_id=None)

        logger.info(
            "Sending SendGrid email conversation=%s message=%s to=%s",
            conversation_id,
            message_id,
            to_address,
        )
        return await asyncio.to_thread(
            self._send_outbound_sync,
            payload,
            prepared,
            archive_config,
        )

    async def send_simple_email(
        self,
        *,
        to_address: str,
        subject: str,
        body_text: str,
        body_html: str | None = None,
        reply_to_email: str | None = None,
        reply_to_name: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> SimpleEmailSendResult:
        if not self.is_configured():
            raise RuntimeError("SendGrid is not configured for internal email notifications")

        prepared = self._prepare_simple_message(
            to_address=to_address,
            subject=subject,
            body_text=body_text,
            body_html=body_html,
            reply_to_email=reply_to_email,
            reply_to_name=reply_to_name,
            headers=headers,
        )
        archive_config = self.archive_config
        personalization: dict[str, Any] = {
            "to": [{"email": to_address}],
            "subject": subject,
        }
        if archive_config.mode == "bcc" and archive_config.bcc_email:
            personalization["bcc"] = [{"email": archive_config.bcc_email}]

        payload: dict[str, Any] = {
            "personalizations": [personalization],
            "from": {"email": self.from_email, "name": self.from_name},
            "content": [
                {"type": "text/plain", "value": body_text},
                {"type": "text/html", "value": prepared.body_html},
            ],
            "headers": {
                "Message-ID": prepared.message_id_header,
                **(headers or {}),
            },
        }
        if prepared.reply_to_email:
            payload["reply_to"] = {
                "email": prepared.reply_to_email,
                "name": prepared.reply_to_name or self.reply_to_name,
            }

        result = await asyncio.to_thread(
            self._send_outbound_sync,
            payload,
            prepared,
            archive_config,
        )
        return SimpleEmailSendResult(
            provider=result.provider,
            provider_message_id=result.provider_message_id,
            internet_message_id=result.internet_message_id,
            status_code=result.status_code,
        )

    def _send_outbound_sync(
        self,
        payload: dict[str, Any],
        prepared: PreparedOutboundMessage,
        archive_config: EmailArchiveConfig,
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
            raise SendGridSendError(
                f"SendGrid send failed with status {exc.code}: {response_body or exc.reason}",
                status_code=exc.code,
            ) from exc
        except urllib.error.URLError as exc:
            logger.exception("SendGrid outbound send failed")
            raise SendGridSendError(f"SendGrid send failed: {exc.reason}") from exc

        provider_message_id = response_headers.get("X-Message-Id") or response_headers.get("X-Message-ID")
        archive_result = self._archive_sent_message(prepared=prepared, archive_config=archive_config)

        response_payload: dict[str, Any] = {"headers": response_headers}
        if response_body:
            try:
                response_payload["body"] = json.loads(response_body)
            except json.JSONDecodeError:
                response_payload["body"] = response_body
        response_payload["archive"] = {
            "mode": archive_result.mode,
            "attempted": archive_result.attempted,
            "success": archive_result.success,
            "detail": archive_result.detail,
        }

        return OutboundSendResult(
            provider=self.provider,
            reply_to=prepared.reply_to_email,
            provider_message_id=provider_message_id,
            internet_message_id=prepared.internet_message_id,
            request_payload=payload,
            response_payload=response_payload,
            status_code=status_code,
            archive_mode=archive_result.mode,
            archive_success=archive_result.success,
            archive_details=archive_result.detail,
        )

    def _archive_sent_message(
        self,
        *,
        prepared: PreparedOutboundMessage,
        archive_config: EmailArchiveConfig,
    ) -> ArchiveResult:
        if archive_config.mode == "bcc":
            return ArchiveResult(
                mode="bcc",
                attempted=True,
                success=True,
                detail=archive_config.bcc_email,
            )
        if archive_config.mode != "imap_append":
            return ArchiveResult(mode="none", attempted=False, success=False, detail=None)
        return append_to_imap_mailbox(
            host=self.imap_host,
            port=self.imap_port,
            use_tls=self.imap_use_tls,
            username=self.imap_username,
            password=self.imap_password,
            mailbox=archive_config.sent_folder,
            raw_message=prepared.message.as_bytes(policy=default_policy),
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
            signed_at = int(timestamp)
            max_age_seconds = max(
                int(os.getenv("SENDGRID_WEBHOOK_MAX_AGE_SECONDS", "300")),
                1,
            )
            if abs(int(time.time()) - signed_at) > max_age_seconds:
                return False
            key = serialization.load_pem_public_key(_wrap_public_key(public_key).encode("utf-8"))
            if not isinstance(key, ec.EllipticCurvePublicKey):
                return False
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
        return os.getenv("SMTP_PASSWORD", "").strip() or os.getenv("OTDZEN_SMTP_PASSWORD", "").strip()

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
        return self.archive_config.sent_folder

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

        prepared = self._prepare_outbound_message(
            to_address=to_address,
            subject=subject,
            body_text=body_text,
            body_html=body_html,
            conversation_id=conversation_id,
            message_id=message_id,
            dealer_id=dealer_id,
            vehicle_request_id=vehicle_request_id,
            in_reply_to=in_reply_to,
            references=references,
        )
        request_payload = {
            "smtp_host": self.smtp_host,
            "smtp_port": self.smtp_port,
            "reply_to": prepared.reply_to_email,
            "reply_to_name": prepared.reply_to_name or self.reply_to_name,
            "headers": {
                "Message-ID": prepared.message_id_header,
                **_trace_headers(
                    conversation_id=conversation_id,
                    message_id=message_id,
                    dealer_id=dealer_id,
                    vehicle_request_id=vehicle_request_id,
                    provider=self.provider,
                ),
            },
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
            prepared,
            request_payload,
        )

    async def send_simple_email(
        self,
        *,
        to_address: str,
        subject: str,
        body_text: str,
        body_html: str | None = None,
        reply_to_email: str | None = None,
        reply_to_name: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> SimpleEmailSendResult:
        if not self.is_configured():
            raise RuntimeError("Private Email SMTP is not configured for internal email notifications")

        prepared = self._prepare_simple_message(
            to_address=to_address,
            subject=subject,
            body_text=body_text,
            body_html=body_html,
            reply_to_email=reply_to_email,
            reply_to_name=reply_to_name,
            headers=headers,
        )
        request_payload = {
            "smtp_host": self.smtp_host,
            "smtp_port": self.smtp_port,
            "reply_to": prepared.reply_to_email,
            "reply_to_name": prepared.reply_to_name or self.reply_to_name,
            "headers": headers or {},
            "to_address": to_address,
            "subject": subject,
        }
        result = await asyncio.to_thread(
            self._send_outbound_sync,
            prepared,
            request_payload,
        )
        return SimpleEmailSendResult(
            provider=result.provider,
            provider_message_id=result.provider_message_id,
            internet_message_id=result.internet_message_id,
            status_code=result.status_code,
        )

    def _send_outbound_sync(
        self,
        prepared: PreparedOutboundMessage,
        request_payload: dict[str, Any],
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
                send_errors = client.send_message(prepared.message)
        except smtplib.SMTPException as exc:
            logger.exception("Private Email SMTP send failed")
            raise RuntimeError(f"Private Email SMTP send failed: {exc}") from exc
        except OSError as exc:
            logger.exception("Private Email SMTP send failed")
            raise RuntimeError(f"Private Email SMTP send failed: {exc}") from exc

        if send_errors:
            raise RuntimeError(f"Private Email SMTP rejected recipients: {send_errors}")

        archive_result = self._append_to_sent_mailbox(prepared.message.as_bytes(policy=default_policy))
        if isinstance(archive_result, bool):
            archive_result = ArchiveResult(
                mode="imap_append",
                attempted=True,
                success=archive_result,
                detail=self.sent_mailbox if archive_result else f"append_failed:{self.sent_mailbox}",
            )
        response_payload = {
            "smtp_host": self.smtp_host,
            "smtp_port": self.smtp_port,
            "sent_mailbox": self.sent_mailbox,
            "sent_mailbox_mirrored": archive_result.success,
            "archive": {
                "mode": archive_result.mode,
                "attempted": archive_result.attempted,
                "success": archive_result.success,
                "detail": archive_result.detail,
            },
        }
        return OutboundSendResult(
            provider=self.provider,
            reply_to=prepared.reply_to_email,
            provider_message_id=prepared.internet_message_id.strip("<>"),
            internet_message_id=prepared.internet_message_id,
            request_payload=request_payload,
            response_payload=response_payload,
            status_code=250,
            archive_mode=archive_result.mode,
            archive_success=archive_result.success,
            archive_details=archive_result.detail,
        )

    def _append_to_sent_mailbox(self, raw_message: bytes) -> ArchiveResult:
        return append_to_imap_mailbox(
            host=self.imap_host,
            port=self.imap_port,
            use_tls=self.imap_use_tls,
            username=self.imap_username,
            password=self.imap_password,
            mailbox=self.sent_mailbox,
            raw_message=raw_message,
        )


class StubEmailProvider(CommsProviderBase):
    provider = "stub"

    @property
    def from_email(self) -> str:
        return os.getenv("OTDZEN_STUB_FROM_EMAIL", "").strip() or "stub@otdzen.local"

    @property
    def default_reply_to(self) -> str:
        return os.getenv("OTDZEN_STUB_REPLY_TO", "").strip() or self.from_email

    def is_configured(self) -> bool:
        return True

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
        prepared = self._prepare_outbound_message(
            to_address=to_address,
            subject=subject,
            body_text=body_text,
            body_html=body_html,
            conversation_id=conversation_id,
            message_id=message_id,
            dealer_id=dealer_id,
            vehicle_request_id=vehicle_request_id,
            in_reply_to=in_reply_to,
            references=references,
        )
        payload = {
            "to": to_address,
            "subject": subject,
            "conversation_id": conversation_id,
            "message_id": message_id,
            "dealer_id": dealer_id,
            "vehicle_request_id": vehicle_request_id,
            "external_thread_id": references or in_reply_to,
            "mode": "stub_no_network",
        }
        return OutboundSendResult(
            provider=self.provider,
            reply_to=prepared.reply_to_email,
            provider_message_id=f"stub-{message_id}",
            internet_message_id=prepared.internet_message_id,
            request_payload=payload,
            response_payload={"status": "queued", "stub": True, "network_delivery": False},
            status_code=202,
            archive_mode="stub",
            archive_success=True,
            archive_details="No production email was sent.",
        )

    async def send_simple_email(
        self,
        *,
        to_address: str,
        subject: str,
        body_text: str,
        body_html: str | None = None,
        reply_to_email: str | None = None,
        reply_to_name: str | None = None,
        headers: dict[str, str] | None = None,
    ) -> SimpleEmailSendResult:
        prepared = self._prepare_simple_message(
            to_address=to_address,
            subject=subject,
            body_text=body_text,
            body_html=body_html,
            reply_to_email=reply_to_email,
            reply_to_name=reply_to_name,
            headers=headers,
        )
        return SimpleEmailSendResult(
            provider=self.provider,
            provider_message_id=prepared.internet_message_id.strip("<>"),
            internet_message_id=prepared.internet_message_id,
            status_code=202,
        )


class MessagingAdapter:
    def __init__(self) -> None:
        self._sendgrid_provider = SendGridProvider()
        self._private_email_provider = PrivateEmailProvider()
        self._stub_provider = StubEmailProvider()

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
    def event_webhook_public_key(self) -> str:
        return self._sendgrid_provider.event_public_key

    @property
    def parse_webhook_public_key(self) -> str:
        return self._sendgrid_provider.parse_public_key

    @property
    def parse_hostname(self) -> str:
        return self._sendgrid_provider.parse_hostname

    @property
    def event_allow_unsigned(self) -> bool:
        return self._sendgrid_provider.event_allow_unsigned

    @property
    def parse_allow_unsigned(self) -> bool:
        return self._sendgrid_provider.parse_allow_unsigned

    @property
    def parse_public_key(self) -> str:
        return self._sendgrid_provider.parse_public_key

    @property
    def event_allow_unsigned(self) -> bool:
        return self._sendgrid_provider.event_allow_unsigned

    @property
    def event_public_key(self) -> str:
        return self._sendgrid_provider.event_public_key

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

    async def send_simple_email(self, **kwargs: Any) -> SimpleEmailSendResult:
        return await self._active_provider().send_simple_email(**kwargs)

    async def poll_inbound(self, *, max_messages: int = 20) -> list[ImapEnvelope]:
        return await self._active_provider().poll_inbound(max_messages=max_messages)

    async def mark_inbound_seen(self, uid: str) -> bool:
        return await self._active_provider().mark_inbound_seen(uid)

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
        if provider_name in {"stub", "test_stub"}:
            return self._stub_provider
        if provider_name == "sendgrid":
            return self._sendgrid_provider
        if provider_name == "private_email":
            return self._private_email_provider
        if self._private_email_provider.is_configured():
            return self._private_email_provider
        return self._sendgrid_provider


def _assign_deterministic_boundaries(message: EmailMessage, seed: str, depth: int = 0) -> None:
    if not message.is_multipart():
        return
    normalized_seed = re.sub(r"[^A-Za-z0-9]+", "_", seed).strip("_") or "message"
    message.set_boundary(f"=_otdzen_{normalized_seed}_{depth}")
    for index, part in enumerate(message.iter_parts()):
        _assign_deterministic_boundaries(part, f"{normalized_seed}_{index}", depth + 1)


email_adapter = MessagingAdapter()
