from __future__ import annotations

import os
import re
from dataclasses import dataclass
from email.utils import parseaddr

from .extraction import canonical_domain


FREE_EMAIL_DOMAINS = {
    "gmail.com",
    "googlemail.com",
    "hotmail.com",
    "icloud.com",
    "outlook.com",
    "yahoo.com",
    "aol.com",
    "proton.me",
    "protonmail.com",
}
TRUSTED_LOCAL_PART_HINTS = {
    "sales",
    "internet",
    "internet.sales",
    "internetdepartment",
    "quotes",
    "bdc",
    "crm",
    "manager",
}
EMAIL_VALIDATION_PATTERN = re.compile(
    r"(?=.{3,254}$)(?P<local>[A-Z0-9.!#$%&'*+/=?^_`{|}~-]{1,64})@(?P<domain>[A-Z0-9.-]+\.[A-Z]{2,63})",
    flags=re.IGNORECASE,
)


@dataclass(frozen=True)
class TrustDecision:
    is_valid_email: bool
    trust_score: float
    reasons: list[str]
    domain_match: bool
    approved_alias: bool
    should_bootstrap: bool


def _approved_alias_domains(primary_domain: str | None) -> set[str]:
    mapping_raw = os.getenv("OTDZEN_CONTACT_DISCOVERY_APPROVED_ALIAS_MAP", "").strip()
    if not mapping_raw:
        return set()
    primary = canonical_domain(primary_domain)
    if not primary:
        return set()
    aliases: set[str] = set()
    for item in mapping_raw.split(";"):
        if "=" not in item:
            continue
        left, right = item.split("=", 1)
        if canonical_domain(left) != primary:
            continue
        for alias in right.split(","):
            normalized = canonical_domain(alias)
            if normalized:
                aliases.add(normalized)
    return aliases


def is_rfc_like_email(email_address: str | None) -> bool:
    normalized = (email_address or "").strip()
    if not normalized:
        return False
    display_name, parsed_email = parseaddr(normalized)
    candidate = parsed_email or normalized
    match = EMAIL_VALIDATION_PATTERN.fullmatch(candidate)
    if match is None:
        return False
    local_part = match.group("local")
    domain = match.group("domain")
    if candidate.count("@") != 1:
        return False
    if local_part.startswith(".") or local_part.endswith(".") or ".." in local_part:
        return False
    if domain.startswith(".") or domain.endswith(".") or ".." in domain:
        return False
    return True


def evaluate_email_trust(
    *,
    email_address: str | None,
    dealer_domain: str | None,
    rooftop_name: str | None,
    source_type: str | None,
) -> TrustDecision:
    normalized_email = (email_address or "").strip().lower()
    reasons: list[str] = []
    if not is_rfc_like_email(normalized_email):
        reasons.append("invalid_email_syntax")
        return TrustDecision(
            is_valid_email=False,
            trust_score=0.0,
            reasons=reasons,
            domain_match=False,
            approved_alias=False,
            should_bootstrap=False,
        )

    score = 0.35
    reasons.append("valid_email_syntax")
    email_domain = canonical_domain(normalized_email)
    primary_domain = canonical_domain(dealer_domain)
    domain_match = bool(primary_domain and email_domain == primary_domain)
    approved_alias = bool(email_domain and email_domain in _approved_alias_domains(primary_domain))
    if primary_domain and email_domain and email_domain.endswith(f".{primary_domain}"):
        domain_match = True

    if domain_match:
        score += 0.45
        reasons.append("primary_domain_match")
    elif approved_alias:
        score += 0.4
        reasons.append("approved_rooftop_alias")
    else:
        reasons.append("domain_unverified")

    local_part = normalized_email.split("@", 1)[0]
    if local_part in TRUSTED_LOCAL_PART_HINTS or any(hint in local_part for hint in ("sales", "internet", "quote")):
        score += 0.1
        reasons.append("trusted_local_part")

    if email_domain not in FREE_EMAIL_DOMAINS:
        score += 0.05
        reasons.append("non_free_mail_domain")
    else:
        reasons.append("free_mail_domain")

    normalized_source = (source_type or "").strip().lower()
    if normalized_source in {"page_scan", "chat_response", "mailto"}:
        score += 0.05
        reasons.append(f"source:{normalized_source}")

    if rooftop_name:
        rooftop_tokens = {token for token in re.split(r"[^a-z0-9]+", rooftop_name.lower()) if len(token) >= 4}
        if email_domain and any(token in email_domain for token in rooftop_tokens):
            score += 0.05
            reasons.append("rooftop_token_match")

    trust_score = round(min(score, 1.0), 4)
    threshold = min(max(float(os.getenv("OTDZEN_CONTACT_DISCOVERY_TRUST_THRESHOLD", "0.75")), 0.0), 1.0)
    return TrustDecision(
        is_valid_email=True,
        trust_score=trust_score,
        reasons=reasons,
        domain_match=domain_match,
        approved_alias=approved_alias,
        should_bootstrap=trust_score >= threshold and (domain_match or approved_alias),
    )
