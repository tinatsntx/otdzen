from __future__ import annotations

import re

from packages.db.models import Buyer, Dealer, OperatorUser

_INTERNAL_RECORD_MARKER_PATTERN = re.compile(r"(^|[^a-z0-9])(test|demo|mock|qa|internal)([^a-z0-9]|$)")


def _normalized_haystack(*parts: str | None) -> str:
    return " ".join((part or "").strip().lower() for part in parts if part).strip()


def _contains_test_marker(value: str) -> bool:
    return bool(_INTERNAL_RECORD_MARKER_PATTERN.search(value))


def is_internal_dealer_record(dealer: Dealer | None) -> bool:
    if dealer is None:
        return False
    haystack = _normalized_haystack(
        dealer.rooftop_name,
        dealer.group_name,
        dealer.primary_domain,
        dealer.contact_email,
    )
    return (
        "otdzen" in haystack
        or "synthetic" in haystack
        or "codex verification" in haystack
        or ".invalid" in haystack
        or _contains_test_marker(haystack)
    )


def is_internal_buyer_record(buyer: Buyer | None) -> bool:
    if buyer is None:
        return False
    email = (buyer.email or "").strip().lower()
    legal_name = (buyer.legal_name or "").strip().lower()
    haystack = _normalized_haystack(email, legal_name)
    return (
        email.endswith("@mock.com")
        or "codex-check" in email
        or _contains_test_marker(haystack)
        or "codex verification" in legal_name
        or "synthetic" in legal_name
    )


def is_internal_comp_buyer_record(buyer: Buyer | None) -> bool:
    if buyer is None or not is_internal_buyer_record(buyer):
        return False
    email = (buyer.email or "").strip().lower()
    return bool(
        email.endswith("@mock.com")
        or "codex-check" in email
        or _contains_test_marker(email)
    )


def is_internal_operator_record(operator: OperatorUser | None) -> bool:
    if operator is None:
        return False
    haystack = _normalized_haystack(operator.email, operator.name)
    return "codex verification" in haystack or "codex-check" in haystack
