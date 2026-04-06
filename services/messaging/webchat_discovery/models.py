from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


CONTACT_DISCOVERY_FOUND_EMAIL = "found_email"
CONTACT_DISCOVERY_CHAT_ENGAGED = "chat_engaged"
CONTACT_DISCOVERY_CAPTCHA_BLOCKED = "captcha_blocked"
CONTACT_DISCOVERY_REQUIRES_LOGIN = "requires_login"
CONTACT_DISCOVERY_NO_WIDGET = "no_widget"
CONTACT_DISCOVERY_WIDGET_LOAD_TIMEOUT = "widget_load_timeout"
CONTACT_DISCOVERY_NO_AGENT_AVAILABLE = "no_agent_available"
CONTACT_DISCOVERY_REDIRECTED_TO_FORM = "redirected_to_form"
CONTACT_DISCOVERY_ANTI_BOT_SUSPECTED = "anti_bot_suspected"
CONTACT_DISCOVERY_EMAIL_NOT_PROVIDED = "email_not_provided"
CONTACT_DISCOVERY_PHONE_REQUIRED = "phone_required"
CONTACT_DISCOVERY_POLICY_BLOCKED = "policy_blocked"
CONTACT_DISCOVERY_ERROR = "error"

CONTACT_DISCOVERY_FAILURE_STATUSES = {
    CONTACT_DISCOVERY_CAPTCHA_BLOCKED,
    CONTACT_DISCOVERY_REQUIRES_LOGIN,
    CONTACT_DISCOVERY_NO_WIDGET,
    CONTACT_DISCOVERY_WIDGET_LOAD_TIMEOUT,
    CONTACT_DISCOVERY_NO_AGENT_AVAILABLE,
    CONTACT_DISCOVERY_REDIRECTED_TO_FORM,
    CONTACT_DISCOVERY_ANTI_BOT_SUSPECTED,
    CONTACT_DISCOVERY_EMAIL_NOT_PROVIDED,
    CONTACT_DISCOVERY_PHONE_REQUIRED,
    CONTACT_DISCOVERY_POLICY_BLOCKED,
    CONTACT_DISCOVERY_ERROR,
}


@dataclass(frozen=True)
class DiscoveredEmail:
    value: str
    label: str
    confidence: float
    source_type: str
    source_url: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class TranscriptEntry:
    role: str
    text: str
    extracted_emails: list[str] = field(default_factory=list)
    timestamp: datetime | None = None
    raw_html_excerpt: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class BrowserArtifact:
    filename: str
    content_type: str
    blob_bytes: bytes
    evidence_type: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class BrowserDiscoveryResult:
    status: str
    discovery_channel: str
    final_url: str | None = None
    contact_email: DiscoveredEmail | None = None
    failure_reason: str | None = None
    chat_widget_origin: str | None = None
    transcript_entries: list[TranscriptEntry] = field(default_factory=list)
    artifacts: list[BrowserArtifact] = field(default_factory=list)
    metrics_json: dict[str, Any] = field(default_factory=dict)
