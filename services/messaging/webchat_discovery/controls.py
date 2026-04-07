from __future__ import annotations

import os
from datetime import datetime, timedelta


def _env_flag(name: str, *, default: bool) -> bool:
    raw_value = os.getenv(name)
    if raw_value is None:
        return default
    return raw_value.strip().lower() in {"1", "true", "yes", "on"}


def _env_float(name: str, *, default: float) -> float:
    raw_value = os.getenv(name)
    if raw_value is None:
        return default
    try:
        return float(raw_value)
    except ValueError:
        return default


def _env_int(name: str, *, default: int) -> int:
    raw_value = os.getenv(name)
    if raw_value is None:
        return default
    try:
        return int(raw_value)
    except ValueError:
        return default


def contact_discovery_kill_switch_enabled() -> bool:
    return _env_flag("OTDZEN_CONTACT_DISCOVERY_KILL_SWITCH", default=False)


def contact_discovery_chat_first_enabled() -> bool:
    return _env_flag("OTDZEN_CONTACT_DISCOVERY_CHAT_FIRST", default=False)


def contact_discovery_chat_fallback_enabled() -> bool:
    return _env_flag("OTDZEN_ENABLE_WEBCHAT_DISCOVERY_FALLBACK", default=False)


def contact_discovery_rep_chat_enabled() -> bool:
    return _env_flag("OTDZEN_ENABLE_WEBCHAT_REP_CHAT", default=False)


def contact_discovery_canary_enabled() -> bool:
    return _env_flag("OTDZEN_ENABLE_CONTACT_DISCOVERY_CANARY", default=False)


def contact_discovery_widget_wait_seconds() -> float:
    return max(_env_float("OTDZEN_CONTACT_DISCOVERY_WIDGET_WAIT_SECONDS", default=15.0), 0.5)


def contact_discovery_reply_timeout_seconds() -> float:
    return max(_env_float("OTDZEN_CONTACT_DISCOVERY_REPLY_TIMEOUT_SECONDS", default=45.0), 1.0)


def contact_discovery_max_chat_turns() -> int:
    return min(max(_env_int("OTDZEN_CONTACT_DISCOVERY_MAX_CHAT_TURNS", default=3), 1), 6)


def contact_discovery_trust_threshold() -> float:
    return min(max(_env_float("OTDZEN_CONTACT_DISCOVERY_TRUST_THRESHOLD", default=0.75), 0.0), 1.0)


def contact_discovery_email_fallback_enabled() -> bool:
    return _env_flag("OTDZEN_CONTACT_DISCOVERY_EMAIL_FALLBACK", default=True)


def contact_discovery_min_attempts_before_email_fallback() -> int:
    return min(max(_env_int("OTDZEN_CONTACT_DISCOVERY_MIN_ATTEMPTS_BEFORE_EMAIL_FALLBACK", default=3), 1), 10)


def contact_discovery_loop_seconds() -> float:
    return max(_env_float("OTDZEN_CONTACT_DISCOVERY_LOOP_SECONDS", default=60.0), 15.0)


def contact_discovery_batch_size() -> int:
    return min(max(_env_int("OTDZEN_CONTACT_DISCOVERY_BATCH_SIZE", default=2), 1), 10)


def contact_discovery_canary_min_interval_seconds() -> float:
    return max(_env_float("OTDZEN_CONTACT_DISCOVERY_CANARY_MIN_INTERVAL_SECONDS", default=5.0), 0.0)


def contact_discovery_canary_domain_cooldown_seconds() -> float:
    return max(_env_float("OTDZEN_CONTACT_DISCOVERY_CANARY_DOMAIN_COOLDOWN_SECONDS", default=3600.0), 0.0)


CONTACT_DISCOVERY_COOLDOWNS: dict[str, timedelta] = {
    "captcha_blocked": timedelta(days=30),
    "requires_login": timedelta(days=14),
    "phone_required": timedelta(days=7),
    "no_widget": timedelta(minutes=20),
    "widget_load_timeout": timedelta(minutes=30),
    "no_agent_available": timedelta(hours=1),
    "redirected_to_form": timedelta(hours=12),
    "anti_bot_suspected": timedelta(days=7),
    "email_not_provided": timedelta(hours=2),
}


def contact_discovery_cooldown_until(status: str | None, finished_at: datetime | None) -> datetime | None:
    normalized_status = (status or "").strip().lower()
    if not normalized_status or finished_at is None:
        return None
    cooldown = CONTACT_DISCOVERY_COOLDOWNS.get(normalized_status)
    if cooldown is None:
        return None
    return finished_at + cooldown
