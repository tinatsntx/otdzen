from __future__ import annotations

import os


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


def contact_discovery_chat_fallback_enabled() -> bool:
    return _env_flag("OTDZEN_ENABLE_WEBCHAT_DISCOVERY_FALLBACK", default=False)


def contact_discovery_rep_chat_enabled() -> bool:
    return _env_flag("OTDZEN_ENABLE_WEBCHAT_REP_CHAT", default=False)


def contact_discovery_canary_enabled() -> bool:
    return _env_flag("OTDZEN_ENABLE_CONTACT_DISCOVERY_CANARY", default=False)


def contact_discovery_widget_wait_seconds() -> float:
    return max(_env_float("OTDZEN_CONTACT_DISCOVERY_WIDGET_WAIT_SECONDS", default=4.0), 0.5)


def contact_discovery_reply_timeout_seconds() -> float:
    return max(_env_float("OTDZEN_CONTACT_DISCOVERY_REPLY_TIMEOUT_SECONDS", default=8.0), 1.0)


def contact_discovery_max_chat_turns() -> int:
    return min(max(_env_int("OTDZEN_CONTACT_DISCOVERY_MAX_CHAT_TURNS", default=3), 1), 6)


def contact_discovery_trust_threshold() -> float:
    return min(max(_env_float("OTDZEN_CONTACT_DISCOVERY_TRUST_THRESHOLD", default=0.75), 0.0), 1.0)


def contact_discovery_canary_min_interval_seconds() -> float:
    return max(_env_float("OTDZEN_CONTACT_DISCOVERY_CANARY_MIN_INTERVAL_SECONDS", default=5.0), 0.0)


def contact_discovery_canary_domain_cooldown_seconds() -> float:
    return max(_env_float("OTDZEN_CONTACT_DISCOVERY_CANARY_DOMAIN_COOLDOWN_SECONDS", default=3600.0), 0.0)
