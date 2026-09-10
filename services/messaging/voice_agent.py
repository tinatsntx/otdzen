from __future__ import annotations

import asyncio
import os
import re
from dataclasses import dataclass, field
from datetime import datetime, time
from typing import Any, AsyncIterator, Protocol
from zoneinfo import ZoneInfo
from time import monotonic

from packages.core.time import utc_now
from services.messaging.sms_bridge import normalize_sms_phone
from services.ai_runtime import ASTRA_MODEL, chat_create, model_for, record

try:
    from openai import AsyncOpenAI
except Exception:  # pragma: no cover - optional import safety
    AsyncOpenAI = None  # type: ignore[assignment]


EMAIL_PATTERN = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", flags=re.IGNORECASE)
VIN_PATTERN = re.compile(r"\b[A-HJ-NPR-Z0-9]{17}\b", flags=re.IGNORECASE)
STOCK_PATTERN = re.compile(r"\b(?:stock|stk|unit|#)\s*[:#-]?\s*([A-Z0-9-]{3,18})\b", flags=re.IGNORECASE)
PHONE_PATTERN = re.compile(r"(?:\+?1[\s.-]?)?(?:\(?\d{3}\)?[\s.-]?)\d{3}[\s.-]?\d{4}")
VOICE_EMAIL_BLOCKED_DOMAINS = {"anytime.assistant"}
VOICE_EMAIL_BLOCKED_TLDS = {"assistant", "example", "invalid", "local", "localhost", "test"}
VOICE_EMAIL_NOISE_LOCAL_PARTS = {"extensionyoumaydial", "youmaydial", "dialanytime"}

DO_NOT_CALL_PHRASES = (
    "do not call",
    "don't call",
    "dont call",
    "stop calling",
    "remove us",
    "take us off",
    "no more calls",
    "never call",
)
REFUSAL_PHRASES = (
    "not interested",
    "we don't do that",
    "we do not do that",
    "no quotes",
    "can't help",
    "cannot help",
)
TRANSFER_PHRASES = ("transfer", "connect you", "hold on", "one moment")
ROBOT_QUESTION_PHRASES = ("are you a robot", "are you ai", "is this ai", "automated")
IVR_ACTION_WORD = r"(?:press|dial)"
IVR_DIGIT_PATTERN = re.compile(
    r"(?:(?:for|to reach|to speak with|to connect to)\s+"
    r"(?P<label_before>[a-z0-9\s&/-]{2,80})[, ]+\s*" + IVR_ACTION_WORD + r"\s+(?P<digit_after>[0-9#*])|"
    + IVR_ACTION_WORD + r"\s+(?P<digit_before>[0-9#*])\s+(?:for|to reach|to speak with|to connect to)\s+"
    r"(?P<label_after>[a-z0-9\s&/-]{2,80}))",
    flags=re.IGNORECASE,
)
IVR_OPERATOR_PATTERN = re.compile(
    IVR_ACTION_WORD
    + r"\s+(?P<digit_before>[0-9#*])\s+(?:for|to reach|to speak with|to connect to)\s+"
    r"(?:an?\s+)?operator|(?:for\s+)?(?:an?\s+)?operator[, ]+\s*"
    + IVR_ACTION_WORD
    + r"\s+(?P<digit_after>[0-9#*])",
    flags=re.IGNORECASE,
)
CONFIRMED_EMAIL_PATTERN = re.compile(
    r"\bdealer_confirmed_email:\s*(?P<email>[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,})\b",
    flags=re.IGNORECASE,
)
IVR_PROMPT_PHRASES = (
    "all calls may be recorded",
    "call may be recorded",
    "for quality",
    "for service",
    "for parts",
    "if you know",
    "main menu",
    "hold while",
    "parts department",
    "please listen",
    "please hold",
    "press",
    "representative",
    "service department",
    "sales department",
    "thank you for calling",
    "to reach",
    "you may dial",
)
LIVE_HUMAN_HELP_PHRASES = (
    "can i direct your call",
    "can i help you",
    "how can i assist",
    "how can i help",
    "how may i assist",
    "how may direct",
    "how may i direct",
    "how may i help",
)
DIRECTING_CALL_PHRASES = (
    "can i direct your call",
    "how may direct",
    "how may i direct",
    "how can i direct",
)
EMAIL_CONFIRMATION_PHRASES = (
    "correct",
    "that's correct",
    "that is correct",
    "right",
    "yes",
    "yeah",
    "yep",
    "exactly",
)
EMAIL_REJECTION_PHRASES = (
    "incorrect",
    "not correct",
    "no",
    "nope",
    "wrong",
    "that's wrong",
    "that is wrong",
)
DEFAULT_VOICE_AGENT_INSTRUCTION = (
    "You are a helpful phone assistant for customer support. Speak naturally and briefly. "
    "Ask one question at a time. Do not use markdown. Do not mention internal systems. "
    "Do not ask for payment card numbers, passwords, one-time passcodes, or sensitive health information. "
    "If the caller asks for a human, acknowledge and initiate handoff."
)


def _env_flag(name: str, *, default: bool) -> bool:
    raw_value = os.getenv(name, "").strip().lower()
    if not raw_value:
        return default
    return raw_value in {"1", "true", "yes", "on"}


def _env_int(name: str, *, default: int, minimum: int) -> int:
    raw_value = os.getenv(name, "").strip()
    if raw_value:
        try:
            return max(int(raw_value), minimum)
        except ValueError:
            pass
    return default


def _env_first(*names: str, default: str = "") -> str:
    for name in names:
        value = os.getenv(name, "").strip()
        if value:
            return value
    return default


def voice_agent_name() -> str:
    return normalize_spoken_brand(
        _env_first("OTDZEN_AI_VOICE_ASSISTANT_NAME", "VOICE_AGENT_NAME", default="Ava")
    )


def voice_spoken_brand_name() -> str:
    return _env_first("OTDZEN_AI_VOICE_SPOKEN_BRAND", "VOICE_SPOKEN_BRAND", default="the buying desk")


def normalize_spoken_brand(text: str) -> str:
    normalized = re.sub(
        r"\bO[\s.]*T[\s.]*D[\s.]*Z[\s.]*E[\s.]*N\b",
        voice_spoken_brand_name(),
        text,
        flags=re.IGNORECASE,
    )
    return re.sub(r"\s+", " ", normalized).strip()


def normalize_voice_phone(value: str | None) -> str | None:
    if not value:
        return None
    digits = "".join(character for character in value if character.isdigit())
    if len(digits) == 10:
        return f"+1{digits}"
    if len(digits) == 11 and digits.startswith("1"):
        return f"+{digits}"
    return None


def voice_business_hours_only() -> bool:
    return _env_flag("OTDZEN_AI_VOICE_BUSINESS_HOURS_ONLY", default=True)


def voice_business_hours_open(now: datetime | None = None) -> bool:
    if not voice_business_hours_only():
        return True
    current = now or utc_now()
    local = current.astimezone(ZoneInfo("America/Chicago"))
    if local.weekday() >= 5:
        return False
    return time(8, 0) <= local.time() <= time(19, 0)


def voice_max_turns() -> int:
    return _env_int("OTDZEN_AI_VOICE_MAX_TURNS", default=6, minimum=1)


def voice_max_call_seconds() -> int:
    return _env_int("OTDZEN_AI_VOICE_MAX_CALL_SECONDS", default=120, minimum=30)


def voice_cooldown_seconds() -> int:
    return _env_int("OTDZEN_AI_VOICE_COOLDOWN_SECONDS", default=21600, minimum=300)


def voicemail_drop_enabled() -> bool:
    return _env_flag("OTDZEN_AI_VOICE_ENABLE_VOICEMAIL_DROP", default=False)


def voice_agent_model() -> str:
    return model_for("voice")


def voice_max_reply_chars() -> int:
    return _env_int("VOICE_MAX_REPLY_CHARS", default=1200, minimum=160)


def voice_agent_max_completion_tokens() -> int:
    default = 1024 if voice_agent_model() == ASTRA_MODEL else 384
    return _env_int("VOICE_AGENT_MAX_COMPLETION_TOKENS", default=default, minimum=256)


def voice_first_reply_timeout_seconds() -> float:
    return _env_int("VOICE_FIRST_TOKEN_TIMEOUT_MS", default=3000, minimum=250) / 1000


def voice_total_reply_timeout_seconds() -> float:
    return _env_int("VOICE_TOTAL_REPLY_TIMEOUT_MS", default=15000, minimum=250) / 1000


async def run_voice_response_with_deadline(session, send_response, caller_text: str) -> None:
    """Bound the inbound consumer, including waits while sending speech chunks."""
    started = monotonic()
    try:
        async with asyncio.timeout(voice_total_reply_timeout_seconds() if session.is_general_voice_agent else None):
            await send_response(caller_text)
    except TimeoutError as exc:
        session.error_text = "voice_reply_timeout"
        record("voice", voice_agent_model(), started, error=exc)


def voice_agent_reply_timeout_seconds() -> float:
    raw_value = os.getenv("VOICE_AGENT_REPLY_TIMEOUT_MS", "").strip()
    if raw_value:
        try:
            return max(250, min(int(raw_value), 10000)) / 1000
        except ValueError:
            pass
    return 2.5


def voice_terminal_end_delay_seconds(spoken_text: str | None = None) -> float:
    configured = os.getenv("VOICE_TERMINAL_END_DELAY_MS", "").strip()
    if configured:
        try:
            return max(0, min(int(configured), 15000)) / 1000
        except ValueError:
            pass

    word_count = len((spoken_text or "").split())
    estimated_ms = 2000 + (word_count * 250)
    return max(3500, min(estimated_ms, 12000)) / 1000


def voice_live_handoff_keywords() -> tuple[str, ...]:
    raw_value = os.getenv("VOICE_LIVE_HANDOFF_KEYWORDS", "agent,human,representative").strip()
    keywords = tuple(keyword.strip().lower() for keyword in raw_value.split(",") if keyword.strip())
    return keywords or ("agent", "human", "representative")


def voice_enable_transcript_logging() -> bool:
    return _env_flag("VOICE_ENABLE_TRANSCRIPT_LOGGING", default=False)


def voice_ivr_navigation_enabled() -> bool:
    return _env_flag("OTDZEN_AI_VOICE_IVR_NAVIGATION_ENABLED", default=True)


def voice_ivr_max_digits() -> int:
    return _env_int("OTDZEN_AI_VOICE_IVR_MAX_DIGITS", default=3, minimum=1)


def voice_ivr_digit_wait_prefix() -> str:
    configured = os.getenv("OTDZEN_AI_VOICE_IVR_DIGIT_WAIT_PREFIX", "w").strip().lower()
    return "".join(character for character in configured if character == "w")[:4]


@dataclass(frozen=True)
class IvrMenuSelection:
    digit: str
    reason: str
    label: str
    confidence: float = 0.75

    @property
    def send_digits(self) -> str:
        return f"{voice_ivr_digit_wait_prefix()}{self.digit}"


@dataclass(frozen=True)
class VoiceTurnInput:
    session_id: str
    call_sid: str
    language: str
    caller_text: str
    conversation_history: list[dict[str, str]]
    custom_parameters: dict[str, str] | None = None


@dataclass(frozen=True)
class VoiceTurnChunk:
    token: str
    is_final: bool = False


class VoiceAgentResponder(Protocol):
    def stream_reply(self, input: VoiceTurnInput, signal: Any | None = None) -> AsyncIterator[VoiceTurnChunk]:
        ...


def _normalize_ivr_label(value: str | None) -> str:
    label = re.sub(r"[^a-z0-9&/\-\s]", " ", (value or "").lower())
    return re.sub(r"\s+", " ", label).strip()


def _ivr_label_score(label: str) -> tuple[int, str] | None:
    if any(token in label for token in ("internet sales", "quote desk", "quote", "equote", "internet department", "bdc")):
        return (100, "internet_sales")
    if any(token in label for token in ("new car sales", "new vehicle sales", "new sales", "sales department")):
        return (90, "new_car_sales")
    if "sales" in label:
        return (80, "sales")
    if any(token in label for token in ("operator", "receptionist", "representative", "all other", "other inquiries")):
        return (50, "operator")
    if any(token in label for token in ("service", "parts", "collision", "body shop", "finance", "accounting")):
        return None
    return None


def select_ivr_menu_digit(text: str) -> IvrMenuSelection | None:
    normalized_text = _normalize_ivr_label(text)
    if "press" not in normalized_text and "dial" not in normalized_text:
        return None

    candidates: list[tuple[int, IvrMenuSelection]] = []
    for match in IVR_DIGIT_PATTERN.finditer(text):
        digit = (match.group("digit_after") or match.group("digit_before") or "").strip()
        label = _normalize_ivr_label(match.group("label_before") or match.group("label_after"))
        score_reason = _ivr_label_score(label)
        if digit and score_reason:
            score, reason = score_reason
            candidates.append((score, IvrMenuSelection(digit=digit, reason=reason, label=label)))

    for match in IVR_OPERATOR_PATTERN.finditer(text):
        digit = (match.group("digit_after") or match.group("digit_before") or "").strip()
        if digit:
            candidates.append((50, IvrMenuSelection(digit=digit, reason="operator", label="operator", confidence=0.7)))

    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0], reverse=True)
    return candidates[0][1]


def _looks_like_live_human(text: str) -> bool:
    lowered = re.sub(r"[^a-z0-9\s']", " ", text.lower())
    lowered = re.sub(r"\s+", " ", lowered).strip()
    if not lowered:
        return False
    if _extract_contact_name(text):
        return True
    if any(phrase in lowered for phrase in LIVE_HUMAN_HELP_PHRASES):
        return "press" not in lowered and "extension" not in lowered
    return bool(re.fullmatch(r"(hello|hi|good morning|good afternoon|yes|speaking)[\s?.!]*", lowered))


def _looks_like_ivr_prompt(text: str) -> bool:
    lowered = re.sub(r"\s+", " ", text.lower()).strip()
    if not lowered or _looks_like_live_human(text):
        return False
    return any(phrase in lowered for phrase in IVR_PROMPT_PHRASES)


def _asks_to_direct_call(text: str) -> bool:
    lowered = re.sub(r"[^a-z0-9\s']", " ", text.lower())
    lowered = re.sub(r"\s+", " ", lowered).strip()
    return any(phrase in lowered for phrase in DIRECTING_CALL_PHRASES)


def _first_name(value: str | None) -> str | None:
    if not value:
        return None
    match = re.search(r"[A-Za-z][A-Za-z'-]{1,24}", value)
    return match.group(0).capitalize() if match else None


def _extract_confirmed_email(text: str) -> str | None:
    for match in reversed(list(CONFIRMED_EMAIL_PATTERN.finditer(text))):
        normalized = normalize_voice_contact_email(match.group("email"))
        if normalized:
            return normalized
    return None


def normalize_voice_contact_email(value: str | None) -> str | None:
    candidate = (value or "").strip().lower()
    if not EMAIL_PATTERN.fullmatch(candidate):
        return None
    local_part, domain = candidate.rsplit("@", 1)
    domain_parts = [part for part in domain.split(".") if part]
    if len(domain_parts) < 2:
        return None
    if domain in VOICE_EMAIL_BLOCKED_DOMAINS or domain_parts[-1] in VOICE_EMAIL_BLOCKED_TLDS:
        return None
    if any(noise in local_part for noise in VOICE_EMAIL_NOISE_LOCAL_PARTS):
        return None
    return candidate


def _extract_email(text: str) -> str | None:
    for match in EMAIL_PATTERN.finditer(text):
        normalized = normalize_voice_contact_email(match.group(0))
        if normalized:
            return normalized
    return _extract_spoken_email(text)


def _spoken_email_token_value(token: str, *, local: bool) -> str | None:
    lowered = token.lower()
    replacements = {
        "dot": ".",
        "period": ".",
        "underscore": "_",
        "dash": "-",
        "hyphen": "-",
        "plus": "+",
    }
    if lowered in replacements:
        value = replacements[lowered]
        if value in {"_", "+", "."} and not local:
            return "." if value == "." else None
        return value
    if lowered in {"at", "sign"}:
        return None
    if re.fullmatch(r"[a-z0-9]+", lowered):
        return lowered
    if lowered in {".", "-", "_", "+"}:
        if lowered in {"_", "+"} and not local:
            return None
        return lowered
    return None


def _normalize_spoken_email_tokens(tokens: list[str], *, local: bool) -> str:
    pieces: list[str] = []
    for token in tokens:
        value = _spoken_email_token_value(token, local=local)
        if value:
            pieces.append(value)
    normalized = "".join(pieces).strip(".-_+")
    normalized = re.sub(r"\.{2,}", ".", normalized)
    return normalized


def _extract_spoken_email(text: str) -> str | None:
    tokens = re.findall(r"[a-z0-9]+|[@._%+-]", text.lower())
    if not tokens:
        return None

    local_stop_words = {
        "a",
        "address",
        "an",
        "email",
        "is",
        "it",
        "its",
        "send",
        "the",
        "to",
    }
    at_indexes = [index for index, token in enumerate(tokens) if token in {"@", "at"}]
    for at_index in at_indexes:
        local_tokens: list[str] = []
        for token in reversed(tokens[max(0, at_index - 5) : at_index]):
            if token in local_stop_words and local_tokens:
                break
            if token in local_stop_words:
                continue
            if _spoken_email_token_value(token, local=True) is None:
                break
            local_tokens.insert(0, token)
        local_part = _normalize_spoken_email_tokens(local_tokens, local=True)
        if not local_part:
            continue

        domain_tokens: list[str] = []
        seen_dot = False
        for token in tokens[at_index + 1 : at_index + 12]:
            value = _spoken_email_token_value(token, local=False)
            if not value:
                break
            domain_tokens.append(token)
            if value == ".":
                seen_dot = True
                continue
            if seen_dot and re.fullmatch(r"[a-z]{2,24}", value):
                break
        domain = _normalize_spoken_email_tokens(domain_tokens, local=False)
        candidate = f"{local_part}@{domain}"
        normalized = normalize_voice_contact_email(candidate)
        if normalized:
            return normalized
    return None


def _extract_spoken_domain(text: str) -> str | None:
    tokens = re.findall(r"[a-z0-9]+|[._-]", text.lower())
    if not tokens:
        return None
    best: str | None = None
    for start in range(len(tokens)):
        pieces: list[str] = []
        for token in tokens[start : start + 10]:
            value = _spoken_email_token_value(token, local=False)
            if not value:
                break
            pieces.append(token)
            domain = _normalize_spoken_email_tokens(pieces, local=False).strip(".-")
            if re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", domain):
                if best is None or len(domain) > len(best):
                    best = domain
    return best


def _extract_phone(text: str) -> str | None:
    match = PHONE_PATTERN.search(text)
    return normalize_sms_phone(match.group(0)) if match else None


def _extract_contact_name(text: str) -> str | None:
    match = re.search(
        r"\b(?:this is|my name is|speaking with)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})\b",
        text,
        flags=re.IGNORECASE,
    )
    if match:
        raw_name = re.split(r"\b(?:with|from|at)\b", match.group(1).strip(), maxsplit=1, flags=re.IGNORECASE)[0]
        return " ".join(part.capitalize() for part in raw_name.strip().split()) or None
    match = re.search(r"\b([A-Z][a-z]+)\s+speaking\b", text, flags=re.IGNORECASE)
    if match:
        return match.group(1).capitalize()
    return None


def _extract_stock(text: str) -> str | None:
    match = STOCK_PATTERN.search(text.upper())
    return match.group(1).upper() if match else None


def _extract_vin(text: str) -> str | None:
    match = VIN_PATTERN.search(text.upper())
    return match.group(0).upper() if match else None


def _contains_any(text: str, phrases: tuple[str, ...]) -> bool:
    lowered = text.lower()
    return any(phrase in lowered for phrase in phrases)


def _is_affirmative(text: str) -> bool:
    lowered = re.sub(r"[^a-z0-9\s']", " ", text.lower())
    words = set(lowered.split())
    if words & {"yes", "yeah", "yep", "correct", "right", "exactly"}:
        return True
    return any(phrase in lowered for phrase in EMAIL_CONFIRMATION_PHRASES)


def _is_negative(text: str) -> bool:
    lowered = re.sub(r"[^a-z0-9\s']", " ", text.lower())
    words = set(lowered.split())
    if words & {"no", "nope", "wrong", "incorrect"}:
        return True
    return any(phrase in lowered for phrase in EMAIL_REJECTION_PHRASES)


def _preferred_channel(text: str, email: str | None, phone: str | None) -> str | None:
    lowered = text.lower()
    if "text" in lowered or "sms" in lowered:
        return "sms"
    if "email" in lowered or email:
        return "email"
    if phone:
        return "phone"
    return None


def _summary_for_result(call_result: str, email: str | None, name: str | None, phone: str | None) -> str:
    if call_result == "human_contact_captured" and email:
        contact = name or "dealer contact"
        return f"Captured {contact} email {email} for emailed OTD quote coordination."
    if call_result == "email_confirmation_pending":
        return "Captured an email candidate by voice, but the dealer did not confirm it."
    if call_result == "do_not_call":
        return "Dealer explicitly requested no further voice calls."
    if call_result == "transferred":
        return "Call was transferred or placed on hold before final contact capture."
    if call_result == "refused":
        return "Dealer refused the requested contact-acquisition workflow."
    if call_result == "voicemail":
        return "Call reached voicemail or machine detection."
    if call_result == "ivr_navigation":
        return "Navigating the dealership phone tree toward sales or operator."
    if call_result == "phone_tree_no_human":
        return "Navigated the dealership phone tree but did not reach a human or capture a durable quote contact."
    if call_result == "live_human_no_contact":
        return "Reached a dealership staff member but did not capture a durable quote contact before the call ended."
    if phone:
        return f"Captured phone contact {phone}, but no quote email was confirmed."
    return "No durable quote contact was captured."


@dataclass
class VoiceStructuredResult:
    call_result: str = "failed"
    contact_name: str | None = None
    contact_email: str | None = None
    contact_phone: str | None = None
    preferred_followup_channel: str | None = None
    stock_number: str | None = None
    vin: str | None = None
    short_summary: str | None = None
    confidence: float = 0.4
    do_not_call: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "call_result": self.call_result,
            "contact_name": self.contact_name,
            "contact_email": self.contact_email,
            "contact_phone": self.contact_phone,
            "preferred_followup_channel": self.preferred_followup_channel,
            "stock_number": self.stock_number,
            "vin": self.vin,
            "short_summary": self.short_summary,
            "confidence": self.confidence,
            "do_not_call": self.do_not_call,
        }


def extract_voice_structured_result(transcript_text: str, *, fallback_result: str = "failed") -> VoiceStructuredResult:
    text = transcript_text.strip()
    confirmed_email = _extract_confirmed_email(text)
    email_candidate = _extract_email(text)
    email = confirmed_email
    phone = _extract_phone(text)
    name = _extract_contact_name(text)
    stock_number = _extract_stock(text)
    vin = _extract_vin(text)
    do_not_call = _contains_any(text, DO_NOT_CALL_PHRASES)
    navigated_ivr = "ivr_navigation:" in text.lower()
    reached_live_human = "live_human_detected:" in text.lower()

    if do_not_call:
        call_result = "do_not_call"
        confidence = 0.98
    elif confirmed_email:
        call_result = "human_contact_captured"
        confidence = 0.92
    elif email_candidate:
        call_result = "email_confirmation_pending"
        confidence = 0.55
    elif _contains_any(text, TRANSFER_PHRASES):
        call_result = "transferred"
        confidence = 0.65
    elif _contains_any(text, REFUSAL_PHRASES):
        call_result = "refused"
        confidence = 0.78
    elif reached_live_human and fallback_result in {"failed", "ivr_navigation", "voicemail", "phone_tree_no_human"}:
        call_result = "live_human_no_contact"
        confidence = 0.74
    elif navigated_ivr and fallback_result in {"failed", "ivr_navigation", "voicemail", "phone_tree_no_human"}:
        call_result = "phone_tree_no_human"
        confidence = 0.72
    else:
        call_result = fallback_result
        confidence = 0.45

    return VoiceStructuredResult(
        call_result=call_result,
        contact_name=name,
        contact_email=email,
        contact_phone=phone,
        preferred_followup_channel=_preferred_channel(text, email, phone),
        stock_number=stock_number,
        vin=vin,
        short_summary=_summary_for_result(call_result, email, name, phone),
        confidence=confidence,
        do_not_call=do_not_call,
    )


def normalize_tts_text(text: str) -> str:
    def replace_email(match: re.Match[str]) -> str:
        address = match.group(0)
        spoken = address.replace("@", " at ").replace(".", " dot ").replace("_", " underscore ")
        spoken = spoken.replace("-", " dash ")
        return re.sub(r"\s+", " ", spoken)

    normalized = normalize_spoken_brand(text)
    normalized = EMAIL_PATTERN.sub(replace_email, normalized)
    normalized = normalized.replace("&", " and ")
    normalized = normalized.replace("/", " ")
    normalized = normalized.replace("#", " number ")
    normalized = re.sub(r"\bOTD\b", "out the door", normalized)
    normalized = re.sub(r"\s+", " ", normalized)
    return normalized.strip()


def _chunk_text(text: str, *, words_per_chunk: int = 5) -> list[str]:
    words = text.split(" ")
    chunks: list[str] = []
    for index in range(0, len(words), words_per_chunk):
        chunk = " ".join(words[index : index + words_per_chunk]).strip()
        if chunk:
            chunks.append(chunk + (" " if index + words_per_chunk < len(words) else ""))
    return chunks or [text]


@dataclass
class VoiceRelaySession:
    attempt_id: int | None
    call_sid: str | None = None
    session_id: str | None = None
    source: str = "voice-outbound"
    custom_parameters: dict[str, str] = field(default_factory=dict)
    started_at: datetime = field(default_factory=utc_now)
    transcript: list[str] = field(default_factory=list)
    conversation_history: list[dict[str, str]] = field(default_factory=list)
    turns: int = 0
    interrupted: bool = False
    objective_complete: bool = False
    handoff_requested: bool = False
    handoff_reason: str | None = None
    latest_result: VoiceStructuredResult = field(default_factory=VoiceStructuredResult)
    last_assistant_text: str | None = None
    error_text: str | None = None
    pending_contact_email: str | None = None
    ivr_digits_sent: list[str] = field(default_factory=list)
    ivr_turns: int = 0
    live_human_detected: bool = False
    live_human_name: str | None = None
    live_human_turns: int = 0
    human_contact_request_sent: bool = False

    def append_setup(self, message: dict[str, Any]) -> None:
        self.call_sid = str(message.get("callSid") or self.call_sid or "").strip() or None
        self.session_id = str(message.get("sessionId") or self.session_id or "").strip() or None
        raw_parameters = message.get("customParameters") if isinstance(message.get("customParameters"), dict) else {}
        self.custom_parameters = {
            str(key): str(value)
            for key, value in raw_parameters.items()
            if key is not None and value is not None and len(str(value)) <= 160
        }
        self.source = self.custom_parameters.get("source", self.source)

    def append_interrupt(self, message: dict[str, Any]) -> None:
        self.interrupted = True
        interrupted_text = str(message.get("utteranceUntilInterrupt") or "").strip()
        if interrupted_text:
            self.transcript.append(f"assistant_interrupted: {interrupted_text}")

    def append_dtmf(self, message: dict[str, Any]) -> str | None:
        digit = str(message.get("digit") or message.get("digits") or "").strip()[:1] or None
        if digit:
            self.transcript.append(f"dtmf: {digit}")
        return digit

    def record_ivr_navigation(self, caller_text: str) -> IvrMenuSelection | None:
        if self.is_general_voice_agent or not voice_ivr_navigation_enabled():
            return None
        if self.live_human_detected:
            return None
        if len(self.ivr_digits_sent) >= voice_ivr_max_digits():
            return None
        selection = select_ivr_menu_digit(caller_text)
        if selection is None:
            return None
        if self.ivr_digits_sent and self.ivr_digits_sent[-1] == selection.digit:
            return None
        self.ivr_turns += 1
        self.transcript.append(f"dealer: {caller_text}")
        self.transcript.append(
            f"ivr_navigation: send_digits={selection.digit} reason={selection.reason} label={selection.label}"
        )
        self.ivr_digits_sent.append(selection.digit)
        self.latest_result = VoiceStructuredResult(
            call_result="ivr_navigation",
            short_summary=f"Pressed {selection.digit} for {selection.label} while navigating the dealership phone tree.",
            confidence=selection.confidence,
        )
        return selection

    def record_ivr_listen(self, caller_text: str) -> bool:
        if self.is_general_voice_agent or not voice_ivr_navigation_enabled():
            return False
        if self.live_human_detected or not _looks_like_ivr_prompt(caller_text):
            return False
        self.ivr_turns += 1
        self.transcript.append(f"dealer: {caller_text}")
        self.transcript.append("ivr_navigation: listen reason=menu_prompt")
        self.latest_result = VoiceStructuredResult(
            call_result="ivr_navigation",
            short_summary="Listening through the dealership phone tree until a sales, quote, or operator path is available.",
            confidence=0.62,
        )
        return True

    def append_error(self, message: dict[str, Any]) -> None:
        self.error_text = str(message.get("description") or message.get("error") or "ConversationRelay error").strip()
        self.transcript.append(f"relay_error: {self.error_text}")

    @property
    def transcript_text(self) -> str:
        return "\n".join(self.transcript).strip()

    @property
    def is_general_voice_agent(self) -> bool:
        return self.attempt_id is None or self.source == "voice-ai"

    def request_handoff(self, reason: str) -> None:
        self.handoff_requested = True
        self.handoff_reason = reason
        self.objective_complete = True
        self.latest_result = VoiceStructuredResult(
            call_result="live_agent_requested",
            short_summary="Caller requested live-agent handoff.",
            confidence=0.95,
        )

    def live_handoff_requested_by_text(self, caller_text: str) -> bool:
        lowered = caller_text.lower()
        return any(keyword in lowered for keyword in voice_live_handoff_keywords())

    def _mark_live_human_if_detected(self, caller_text: str) -> bool:
        if not _looks_like_live_human(caller_text):
            return False
        name = _extract_contact_name(caller_text)
        if name:
            self.live_human_name = name
        if not self.live_human_detected:
            label = self.live_human_name or "unknown"
            self.transcript.append(f"live_human_detected: name={label}")
        self.live_human_detected = True
        self.live_human_turns += 1
        return True

    def _human_contact_request(self, *, directing_call: bool = False) -> str:
        self.human_contact_request_sent = True
        name = _first_name(self.live_human_name)
        greeting = f"Hi {name}, " if name else "Hi, "
        if directing_call:
            return (
                f"{greeting}this is {voice_agent_name()}, an automated buying assistant for a shopper. "
                "Could you connect me to internet sales, or give me their best email for a written out the door quote request?"
            )
        return (
            f"{greeting}this is {voice_agent_name()}, an automated buying assistant for a shopper. "
            "What is the best email for internet sales or the quote desk to receive a written out the door quote request?"
        )

    def scripted_reply(self, caller_text: str) -> str:
        self.turns += 1
        self.transcript.append(f"dealer: {caller_text}")

        lowered = caller_text.lower()
        live_human_turn = self._mark_live_human_if_detected(caller_text)
        email_from_current_turn = _extract_email(caller_text)
        transcript_result = extract_voice_structured_result(self.transcript_text, fallback_result="failed")
        self.latest_result = transcript_result

        if self.pending_contact_email:
            if transcript_result.do_not_call:
                self.pending_contact_email = None
                self.objective_complete = True
                reply = "Understood. I will mark this number for no further calls. Goodbye."
            elif _is_negative(caller_text):
                self.pending_contact_email = None
                if email_from_current_turn:
                    self.pending_contact_email = email_from_current_turn
                    spoken_email = normalize_tts_text(email_from_current_turn)
                    reply = f"Thanks. I heard {spoken_email}. Is that correct?"
                else:
                    reply = "Sorry about that. Please repeat the email address for internet sales or the quote desk."
            elif email_from_current_turn and email_from_current_turn != self.pending_contact_email:
                self.pending_contact_email = email_from_current_turn
                spoken_email = normalize_tts_text(email_from_current_turn)
                reply = f"Thanks. I heard {spoken_email}. Is that correct?"
            elif _is_affirmative(caller_text):
                self.objective_complete = True
                confirmed_email = self.pending_contact_email
                self.pending_contact_email = None
                self.transcript.append(f"dealer_confirmed_email: {confirmed_email}")
                spoken_email = normalize_tts_text(confirmed_email)
                self.latest_result = extract_voice_structured_result(
                    self.transcript_text,
                    fallback_result="failed",
                )
                reply = (
                    f"Thanks. I have {spoken_email} as the best email for written out the door quote requests. "
                    "I will send the request there. Goodbye."
                )
            else:
                domain_correction = _extract_spoken_domain(caller_text)
                if domain_correction:
                    local_part = self.pending_contact_email.rsplit("@", 1)[0]
                    corrected_email = normalize_voice_contact_email(f"{local_part}@{domain_correction}")
                    if corrected_email:
                        self.pending_contact_email = corrected_email
                spoken_email = normalize_tts_text(self.pending_contact_email)
                reply = f"I heard {spoken_email}. Is that correct?"
        elif transcript_result.do_not_call:
            self.objective_complete = True
            reply = "Understood. I will mark this number for no further calls. Goodbye."
        elif any(phrase in lowered for phrase in ROBOT_QUESTION_PHRASES):
            reply = (
                f"Yes. I am {voice_agent_name()}, an automated buying assistant. "
                "I am calling to find the best contact for emailed out the door quote requests."
            )
        elif email_from_current_turn:
            self.pending_contact_email = email_from_current_turn
            spoken_email = normalize_tts_text(email_from_current_turn)
            reply = f"Thanks. I heard {spoken_email}. Is that correct?"
        elif live_human_turn and not self.human_contact_request_sent:
            reply = self._human_contact_request(directing_call=_asks_to_direct_call(caller_text))
        elif self.live_human_detected and self.live_human_turns >= min(max(voice_max_turns(), 3), 4):
            self.objective_complete = True
            reply = "Thanks for your time. I will stop here and use another written contact path. Goodbye."
        elif self.live_human_detected:
            self.human_contact_request_sent = True
            reply = (
                "I just need the best email for internet sales or the quote desk so we can send a written "
                "out the door quote request. What email should I use?"
            )
        elif self.turns >= voice_max_turns():
            self.objective_complete = True
            reply = "Thanks for your time. I do not want to keep you on the phone. We will use another written contact path. Goodbye."
        elif "who" in lowered and "buyer" in lowered:
            reply = (
                "This is a buyer-paid, dealer-independent quote request. I cannot discuss price by phone. "
                "I just need the best email for your quote desk."
            )
        elif "text" in lowered and self.latest_result.contact_phone:
            self.objective_complete = True
            reply = "Thanks. I captured the phone contact. We will still keep the quote request in writing. Goodbye."
        else:
            reply = "Could you give me the best email for internet sales or the quote desk to receive an out the door quote request?"

        self.last_assistant_text = reply
        self.transcript.append(f"assistant: {reply}")
        if self.pending_contact_email and not self.objective_complete:
            self.latest_result = VoiceStructuredResult(
                call_result="email_confirmation_pending",
                short_summary="Captured an email candidate and asked the dealer to confirm it.",
                confidence=0.55,
            )
        else:
            self.latest_result = extract_voice_structured_result(self.transcript_text, fallback_result="failed")
        return reply


def _voice_policy_prompt() -> str:
    spoken_brand = voice_spoken_brand_name()
    return (
        f"You are {voice_agent_name()}, an automated dealership contact-acquisition voice assistant for {spoken_brand}. "
        "You must disclose that you are automated if asked. Your only goal is to identify the right department "
        "or person and capture the best email for written out-the-door quote requests. You may capture preferred "
        "follow-up channel, salesperson name, stock number, VIN, or no-call requests. Do not negotiate, quote prices, "
        "make legal claims, imply you are human, or keep pushing after refusal. "
        f"Do not say or spell the internal company name; if brand context is necessary, say {spoken_brand}. "
        "Keep replies under two sentences."
    )


async def _openai_reply(session: VoiceRelaySession, caller_text: str) -> str | None:
    if AsyncOpenAI is None or not os.getenv("OPENAI_API_KEY", "").strip():
        return None
    if session.latest_result.do_not_call or session.latest_result.contact_email or session.pending_contact_email:
        return None
    try:
        client = AsyncOpenAI(max_retries=0)
        messages = [
            {"role": "system", "content": _voice_policy_prompt()},
            {"role": "user", "content": f"Transcript so far:\n{session.transcript_text}\nLatest caller turn: {caller_text}"},
        ]
        content = await chat_create(client, "voice",
            model=voice_agent_model(),
            messages=messages,
            timeout=voice_agent_reply_timeout_seconds(),
        )
    except Exception:
        return None
    if not content:
        return None
    content = " ".join(str(content).split())
    if _contains_any(content, DO_NOT_CALL_PHRASES) and not session.latest_result.do_not_call:
        return None
    if len(content) > 360:
        return None
    return content


def _inbound_voice_policy_prompt() -> str:
    configured = os.getenv("VOICE_AGENT_SYSTEM_PROMPT", "").strip()
    if configured:
        return configured
    return (
        DEFAULT_VOICE_AGENT_INSTRUCTION
        + f" Identify yourself as {voice_agent_name()} when appropriate. "
        "This service helps car buyers coordinate written out-the-door quote requests. "
        "Do not say or spell the internal company name unless the caller explicitly asks for it. "
        "Keep phone guidance brief and move detailed quote work back to text or email when appropriate."
    )


async def _openai_inbound_reply(session: VoiceRelaySession, caller_text: str) -> str | None:
    if AsyncOpenAI is None or not os.getenv("OPENAI_API_KEY", "").strip():
        return None
    try:
        client = AsyncOpenAI(max_retries=0)
        messages: list[dict[str, str]] = [{"role": "system", "content": _inbound_voice_policy_prompt()}]
        for entry in session.conversation_history[-8:]:
            role = "assistant" if entry.get("role") == "assistant" else "user"
            messages.append({"role": role, "content": entry.get("content", "")})
        messages.append({"role": "user", "content": caller_text})
        content = await chat_create(client, "voice",
            model=voice_agent_model(),
            messages=messages,
            timeout=min(voice_first_reply_timeout_seconds(), voice_total_reply_timeout_seconds()),
        )
    except Exception:
        return None
    if not content:
        return None
    content = " ".join(str(content).split())
    if len(content) > voice_max_reply_chars():
        content = content[: voice_max_reply_chars()].rsplit(" ", 1)[0].strip()
    return normalize_tts_text(content)


async def stream_inbound_voice_reply(session: VoiceRelaySession, caller_text: str) -> AsyncIterator[tuple[str, bool]]:
    session.turns += 1
    if voice_enable_transcript_logging():
        session.transcript.append(f"caller: {caller_text}")

    if session.live_handoff_requested_by_text(caller_text):
        session.request_handoff("keyword")
        reply = "I can help route you to a person. Please hold while I end this automated session."
    else:
        started = monotonic()
        try:
            reply = await asyncio.wait_for(
                _openai_inbound_reply(session, caller_text),
                timeout=min(voice_first_reply_timeout_seconds(), voice_total_reply_timeout_seconds()),
            )
        except TimeoutError as exc:
            record("voice", voice_agent_model(), started, error=exc)
            reply = None
        if not reply:
            reply = (
                f"This is {voice_agent_name()}. I can help with car-buying questions and quote coordination. "
                "What would you like help with?"
            )

    session.conversation_history.append({"role": "caller", "content": caller_text})
    session.last_assistant_text = reply
    session.conversation_history.append({"role": "assistant", "content": reply})
    if voice_enable_transcript_logging():
        session.transcript.append(f"assistant: {reply}")

    chunks = _chunk_text(normalize_tts_text(reply))
    for index, chunk in enumerate(chunks):
        yield chunk, index == len(chunks) - 1


async def stream_voice_reply(session: VoiceRelaySession, caller_text: str) -> AsyncIterator[tuple[str, bool]]:
    scripted = session.scripted_reply(caller_text)
    llm_reply = None
    if not session.objective_complete and not session.pending_contact_email and not session.live_human_detected:
        try:
            llm_reply = await asyncio.wait_for(
                _openai_reply(session, caller_text),
                timeout=voice_agent_reply_timeout_seconds(),
            )
        except asyncio.TimeoutError:
            llm_reply = None
    if llm_reply:
        session.transcript[-1] = f"assistant: {llm_reply}"
        session.last_assistant_text = llm_reply
        reply = llm_reply
    else:
        reply = scripted

    chunks = _chunk_text(normalize_tts_text(reply))
    for index, chunk in enumerate(chunks):
        yield chunk, index == len(chunks) - 1
