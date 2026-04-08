from __future__ import annotations

from packages.db.models import Buyer, Dealer, OperatorUser


def _normalized_haystack(*parts: str | None) -> str:
    return " ".join((part or "").strip().lower() for part in parts if part).strip()


def _contains_test_marker(value: str) -> bool:
    padded = f" {value} "
    return " test " in padded or " demo " in padded or " mock " in padded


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
    return (
        email.endswith("@mock.com")
        or "codex-check" in email
        or "demo" in email
        or "demo buyer" in legal_name
        or "codex verification" in legal_name
        or "synthetic" in legal_name
    )


def is_internal_operator_record(operator: OperatorUser | None) -> bool:
    if operator is None:
        return False
    haystack = _normalized_haystack(operator.email, operator.name)
    return "codex verification" in haystack or "codex-check" in haystack
