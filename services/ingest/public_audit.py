from __future__ import annotations

import re

from packages.schemas.core import PublicQuoteAuditOut, PublicQuoteAuditTotalsOut, QuoteParseResult
from services.ingest.parser import parse_quote_text, summarize_quote_components
from services.ingest.quote_review import determine_missing_quote_items, quote_mentions_finance_conditions
from services.pricing.clean_otd import compute_clean_otd
from services.pricing.money import cents_to_float


VEHICLE_HINT_PATTERN = re.compile(
    r"\b(20\d{2}\s+[A-Z][A-Za-z0-9&.-]+(?:\s+[A-Z0-9][A-Za-z0-9&./-]+){1,4})\b"
)


def _confidence_label(parse_confidence: float) -> str:
    if parse_confidence >= 0.85:
        return "high"
    if parse_confidence >= 0.65:
        return "medium"
    return "low"


def _first_vehicle_hint(raw_text: str) -> str | None:
    match = VEHICLE_HINT_PATTERN.search(raw_text or "")
    if not match:
        return None
    return match.group(1).strip()


def _suspicious_fee_labels(parsed: QuoteParseResult) -> list[str]:
    labels: list[str] = []
    for fee in parsed.fees:
        if fee.is_suspicious or (getattr(fee.type, "value", str(fee.type)) == "addon" and not fee.is_mandatory):
            labels.append(fee.label)
    return labels


def _red_flags(parsed: QuoteParseResult, raw_text: str) -> list[str]:
    totals = summarize_quote_components(parsed)
    flags: list[str] = []
    suspicious_labels = _suspicious_fee_labels(parsed)

    if suspicious_labels:
        flags.append(f"Suspicious dealer-controlled charges were detected: {', '.join(suspicious_labels[:3])}.")
    if totals.doc_fee >= 500:
        flags.append(f"Doc fee looks high at ${totals.doc_fee:,.0f}.")
    if quote_mentions_finance_conditions(raw_text):
        flags.append("The quote mentions finance or payment conditions that may not belong in a clean OTD comparison.")
    if parsed.out_the_door_total <= 0:
        flags.append("The quote never resolves to a trustworthy out-the-door total.")
    if parsed.vehicle_price is None:
        flags.append("The selling price is missing or unclear.")
    return flags


def _verdict(parsed: QuoteParseResult, red_flags: list[str], missing_items: list[str]) -> tuple[str, str, str]:
    if parsed.out_the_door_total <= 0 or len(missing_items) >= 3:
        return (
            "needs_clarification",
            "This quote is not ready to compare yet.",
            "Ask the dealer to resend an itemized written OTD with the missing pricing lines called out separately.",
        )
    if red_flags:
        return (
            "flagged",
            "This quote has usable structure, but it still needs challenge before you trust it.",
            "Push the dealer to remove or justify the flagged charges and resend the written OTD on the same stock or VIN.",
        )
    return (
        "clean_enough",
        "This quote is structured well enough to use as a written baseline.",
        "Keep the dealer on written OTD and use this as the baseline to challenge slower or dirtier offers.",
    )


def _copyable_reply(vehicle_hint: str | None, missing_items: list[str], red_flags: list[str]) -> tuple[str, str]:
    subject_vehicle = vehicle_hint or "your quoted vehicle"
    reply_items = missing_items[:]
    if red_flags and "dealer-controlled add-ons" not in reply_items:
        reply_items.append("dealer-controlled add-ons called out separately")
    reply_summary = ", ".join(reply_items) if reply_items else "a clean written out-the-door quote"
    body = (
        f"Thanks. To compare {subject_vehicle} correctly, please resend the written quote with {reply_summary}. "
        "Please include VIN or stock number, selling price, doc fee, taxes and registration, dealer-installed products, "
        "and the final OTD in one email."
    )
    return (f"OTD clarification: {subject_vehicle}", body)


async def build_public_quote_audit(
    *,
    raw_text: str,
    source_kind: str,
    source_filename: str | None = None,
    vehicle_hint: str | None = None,
) -> PublicQuoteAuditOut:
    cleaned_text = (raw_text or "").strip()
    parsed = await parse_quote_text(cleaned_text)
    component_totals = summarize_quote_components(parsed)
    financials = compute_clean_otd(quoted_otd=parsed.out_the_door_total, fees=parsed.fees)
    missing_items = determine_missing_quote_items(parsed, cleaned_text)
    red_flags = _red_flags(parsed, cleaned_text)
    verdict, summary, next_step = _verdict(parsed, red_flags, missing_items)
    resolved_vehicle_hint = (vehicle_hint or _first_vehicle_hint(cleaned_text) or "").strip() or None
    reply_subject, reply_body = _copyable_reply(resolved_vehicle_hint, missing_items, red_flags)

    totals = PublicQuoteAuditTotalsOut(
        vehicle_price=parsed.vehicle_price,
        dealer_discount=parsed.dealer_discount,
        manufacturer_incentives=parsed.manufacturer_incentives,
        dealer_addons_total=round(component_totals.dealer_addons_total, 2),
        doc_fee=round(component_totals.doc_fee, 2),
        tax=round(component_totals.tax, 2),
        registration=round(component_totals.registration, 2),
        other_fees_total=round(component_totals.other_fees_total, 2),
        quoted_otd=round(parsed.out_the_door_total, 2),
        clean_otd=cents_to_float(financials.clean_otd_cents),
        suspicious_fees_total=cents_to_float(financials.suspicious_fees_cents),
        mandatory_fees_total=cents_to_float(financials.mandatory_fee_cents),
    )

    return PublicQuoteAuditOut(
        source_kind=source_kind,
        source_filename=source_filename,
        vehicle_hint=resolved_vehicle_hint,
        extracted_text_preview=cleaned_text[:2500],
        parse_confidence=parsed.parse_confidence,
        confidence_label=_confidence_label(parsed.parse_confidence),
        comparable_score=parsed.comparable_score,
        verdict=verdict,
        summary=summary,
        next_step_recommendation=next_step,
        copyable_reply_subject=reply_subject,
        copyable_reply_body=reply_body,
        missing_items=missing_items,
        red_flags=red_flags,
        suspicious_fee_labels=_suspicious_fee_labels(parsed),
        totals=totals,
        parsed_quote=parsed,
    )
