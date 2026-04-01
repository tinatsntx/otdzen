from __future__ import annotations

import re
from urllib.parse import unquote, urlparse


EMAIL_PATTERN = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", flags=re.IGNORECASE)
OBFUSCATED_EMAIL_PATTERN = re.compile(
    r"\b([A-Z0-9._%+-]+)\s*(?:@|\[at\]|\(at\)|\sat\s)\s*([A-Z0-9-]+)\s*(?:\.|\[dot\]|\(dot\)|\sdot\s)\s*([A-Z]{2,})\b(?!\s*(?:@|\[at\]|\(at\)|at)\b)",
    flags=re.IGNORECASE,
)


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
    if preferred_domain:
        domain_matches = [item for item in unique if canonical_domain(item) == preferred_domain]
        if domain_matches:
            return sorted(domain_matches, key=lambda item: (item.count("."), len(item)))[0]
    return sorted(unique, key=lambda item: (item.count("."), len(item)))[0]
