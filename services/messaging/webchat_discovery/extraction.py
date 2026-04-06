from __future__ import annotations

import re
from urllib.parse import unquote, urlparse


EMAIL_PATTERN = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", flags=re.IGNORECASE)
OBFUSCATED_EMAIL_PATTERN = re.compile(
    r"\b([A-Z0-9._%+-]+)\s*(?:@|\[at\]|\(at\)|\sat\s)\s*([A-Z0-9-]+)\s*(?:\.|\[dot\]|\(dot\)|\sdot\s)\s*([A-Z]{2,})\b(?!\s*(?:@|\[at\]|\(at\)|at)\b)",
    flags=re.IGNORECASE,
)
BLOCKED_EMAIL_LOCALPART_MARKERS = (
    "privacy",
    "unsubscribe",
    "noreply",
    "no-reply",
    "donotreply",
    "do-not-reply",
    "webmaster",
    "compliance",
)
DOWNRANKED_EMAIL_LOCALPART_MARKERS = ("support", "help", "hello", "marketing")
PREFERRED_EMAIL_LOCALPART_MARKERS = ("internet", "sales", "quote", "manager", "fleet", "commerce")


def canonical_domain(value: str | None) -> str | None:
    normalized = (value or "").strip().lower()
    if not normalized:
        return None
    if "://" in normalized:
        return (urlparse(normalized).netloc or "").replace("www.", "") or None
    if "@" in normalized:
        return normalized.split("@", 1)[1].replace("www.", "") or None
    return normalized.replace("www.", "") or None


def extract_emails_from_text(text: str | None) -> list[str]:
    raw_text = (text or "").strip()
    if not raw_text:
        return []

    emails = {match.group(0).strip().lower() for match in EMAIL_PATTERN.finditer(raw_text)}
    for match in OBFUSCATED_EMAIL_PATTERN.finditer(raw_text):
        emails.add(f"{match.group(1).lower()}@{match.group(2).lower()}.{match.group(3).lower()}")
    return sorted(emails)


def extract_emails_from_href(href: str | None) -> list[str]:
    normalized = unquote((href or "").strip())
    if not normalized:
        return []
    if normalized.lower().startswith("mailto:"):
        normalized = normalized.split(":", 1)[1]
    normalized = normalized.split("?", 1)[0]
    return extract_emails_from_text(normalized)


def choose_best_email(candidates: list[str], *, dealer_domain: str | None = None) -> str | None:
    unique = sorted({item.strip().lower() for item in candidates if "@" in item})
    if not unique:
        return None

    preferred_domain = canonical_domain(dealer_domain)

    def score(item: str) -> tuple[int, int, int, int]:
        local_part = item.split("@", 1)[0]
        item_domain = canonical_domain(item)
        value = 0
        if preferred_domain and item_domain == preferred_domain:
            value += 100
        if any(marker in local_part for marker in PREFERRED_EMAIL_LOCALPART_MARKERS):
            value += 25
        if any(marker in local_part for marker in DOWNRANKED_EMAIL_LOCALPART_MARKERS):
            value -= 15
        if any(marker in local_part for marker in BLOCKED_EMAIL_LOCALPART_MARKERS):
            value -= 100
        return (value, -item.count("."), -len(item), 0)

    ranked = sorted(unique, key=score, reverse=True)
    best = ranked[0]
    if score(best)[0] <= 0:
        return None
    return best
