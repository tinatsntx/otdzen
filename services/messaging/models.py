from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse


HEX_COLOR_PATTERN = re.compile(r"^#[0-9A-Fa-f]{6}$")
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
DEFAULT_TEMPLATE_VERSION = os.getenv("EMAIL_TEMPLATE_VERSION", "").strip() or "email-v2-2026-04"


def _env(name: str) -> str:
    return os.getenv(name, "").strip()


def _env_flag(name: str, default: bool = False) -> bool:
    raw_value = _env(name).lower()
    if not raw_value:
        return default
    return raw_value in {"1", "true", "yes", "on"}


def _validate_email(value: str, field_name: str) -> None:
    if not EMAIL_PATTERN.match(value):
        raise ValueError(f"{field_name} must be a valid email address")


def _validate_https_url(value: str | None, field_name: str) -> None:
    if not value:
        return
    parsed = urlparse(value)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError(f"{field_name} must be an absolute http or https URL")


def _validate_hex_color(value: str, field_name: str) -> None:
    if not HEX_COLOR_PATTERN.match(value):
        raise ValueError(f"{field_name} must be a #RRGGBB color")


@dataclass(frozen=True)
class EmailIdentity:
    from_email: str
    from_name: str
    reply_to_email: str
    reply_to_name: str

    @classmethod
    def from_env(cls) -> EmailIdentity:
        from_email = (
            _env("MAIL_FROM_EMAIL")
            or _env("EMAIL_FROM")
            or _env("OTDZEN_SMTP_FROM_EMAIL")
            or "quotes@otdzen.com"
        )
        from_name = _env("MAIL_FROM_NAME") or _env("EMAIL_FROM_NAME") or _env("OTDZEN_SMTP_FROM_NAME") or "OTDZEN Buying Desk"
        reply_to_email = (
            _env("MAIL_REPLY_TO_EMAIL")
            or _env("EMAIL_REPLY_TO")
            or _env("OTDZEN_REPLY_TO_DOMAIN")
            or from_email
        )
        reply_to_name = _env("MAIL_REPLY_TO_NAME") or _env("EMAIL_REPLY_TO_NAME") or from_name
        identity = cls(
            from_email=from_email,
            from_name=from_name,
            reply_to_email=reply_to_email,
            reply_to_name=reply_to_name,
        )
        identity.validate()
        return identity

    def validate(self) -> None:
        _validate_email(self.from_email, "MAIL_FROM_EMAIL")
        _validate_email(self.reply_to_email, "MAIL_REPLY_TO_EMAIL")
        if not self.from_name:
            raise ValueError("MAIL_FROM_NAME is required")
        if not self.reply_to_name:
            raise ValueError("MAIL_REPLY_TO_NAME is required")


@dataclass(frozen=True)
class EmailBranding:
    base_url: str | None
    logo_url: str | None
    icon_url: str | None
    primary_color: str
    accent_color: str
    surface_color: str
    muted_color: str
    template_version: str = DEFAULT_TEMPLATE_VERSION

    @classmethod
    def from_env(cls) -> EmailBranding:
        branding = cls(
            base_url=_env("EMAIL_BASE_URL") or _env("APP_BASE_URL") or None,
            logo_url=_env("EMAIL_LOGO_URL") or None,
            icon_url=_env("EMAIL_ICON_URL") or None,
            primary_color=_env("EMAIL_BRAND_PRIMARY_COLOR") or "#0F172A",
            accent_color=_env("EMAIL_BRAND_ACCENT_COLOR") or "#12B5CB",
            surface_color="#EAF6F8",
            muted_color="#64748B",
            template_version=_env("EMAIL_TEMPLATE_VERSION") or DEFAULT_TEMPLATE_VERSION,
        )
        branding.validate()
        return branding

    def validate(self) -> None:
        _validate_https_url(self.base_url, "EMAIL_BASE_URL")
        _validate_https_url(self.logo_url, "EMAIL_LOGO_URL")
        _validate_https_url(self.icon_url, "EMAIL_ICON_URL")
        _validate_hex_color(self.primary_color, "EMAIL_BRAND_PRIMARY_COLOR")
        _validate_hex_color(self.accent_color, "EMAIL_BRAND_ACCENT_COLOR")
        _validate_hex_color(self.surface_color, "EMAIL_SURFACE_COLOR")
        _validate_hex_color(self.muted_color, "EMAIL_MUTED_COLOR")
        if not self.template_version:
            raise ValueError("EMAIL_TEMPLATE_VERSION is required")


@dataclass(frozen=True)
class EmailArchiveConfig:
    mode: str
    bcc_email: str | None
    sent_folder: str

    @classmethod
    def from_env(cls) -> EmailArchiveConfig:
        configured_mode = (_env("MAIL_ARCHIVE_MODE") or "").lower()
        append_enabled = _env_flag("MAIL_APPEND_TO_SENT", default=False)
        bcc_email = _env("MAIL_ARCHIVE_BCC_EMAIL") or None
        if configured_mode:
            mode = configured_mode
        elif append_enabled:
            mode = "imap_append"
        elif bcc_email:
            mode = "bcc"
        else:
            mode = "none"
        config = cls(
            mode=mode,
            bcc_email=bcc_email,
            sent_folder=_env("IMAP_SENT_FOLDER") or _env("SMTP_SENT_MAILBOX") or "Sent",
        )
        config.validate()
        return config

    def validate(self) -> None:
        if self.mode not in {"imap_append", "bcc", "none"}:
            raise ValueError("MAIL_ARCHIVE_MODE must be one of: imap_append, bcc, none")
        if self.mode == "bcc" and not self.bcc_email:
            raise ValueError("MAIL_ARCHIVE_BCC_EMAIL is required when MAIL_ARCHIVE_MODE=bcc")
        if self.bcc_email:
            _validate_email(self.bcc_email, "MAIL_ARCHIVE_BCC_EMAIL")
        if not self.sent_folder:
            raise ValueError("IMAP_SENT_FOLDER is required")


@dataclass(frozen=True)
class EmailField:
    label: str
    value: str


@dataclass(frozen=True)
class EmailTemplateContent:
    template_name: str
    subject: str
    preview: str
    greeting: str
    intro_lines: tuple[str, ...]
    summary_title: str | None = None
    summary_fields: tuple[EmailField, ...] = ()
    detail_title: str | None = None
    detail_items: tuple[str, ...] = ()
    action_text: str | None = None
    action_url: str | None = None
    closing_lines: tuple[str, ...] = ()
    disclosure_text: str | None = None
    preference_url: str | None = None
    signature_tagline: str | None = "Buyer-side quote and negotiation desk"
    chrome_variant: str = "initial"


@dataclass(frozen=True)
class ArchiveResult:
    mode: str
    attempted: bool
    success: bool
    detail: str | None = None


@dataclass(frozen=True)
class RenderedTemplate:
    template_name: str
    subject: str
    body_text: str
    body_html: str | None
    template_version: str = DEFAULT_TEMPLATE_VERSION
    render_metadata: dict[str, Any] = field(default_factory=dict)
