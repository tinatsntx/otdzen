from __future__ import annotations

import re
from collections.abc import Iterable

from packages.core.enums import FeeLineType
from packages.schemas.core import (
    PublicAuditAmountSummaryOut,
    PublicAuditClarificationOut,
    PublicAuditConfidenceOut,
    PublicAuditEvidenceOut,
    PublicAuditFlagOut,
    PublicAuditLineOut,
    PublicAuditMissingLineOut,
    PublicAuditRecommendedReplyOut,
    PublicAuditWorkspaceSeedOut,
    PublicQuoteAuditOut,
    PublicQuoteAuditTotalsOut,
    QuoteParseResult,
)
from services.ingest.parser import parse_quote_text, summarize_quote_components
from services.ingest.public_audit_store import public_audit_import_path
from services.ingest.quote_review import determine_missing_quote_items, quote_mentions_finance_conditions
from services.pricing.clean_otd import compute_clean_otd
from services.pricing.money import cents_to_float


VEHICLE_HINT_PATTERN = re.compile(
    r"\b(20\d{2}\s+[A-Z][A-Za-z0-9&.-]+(?:\s+[A-Z0-9][A-Za-z0-9&./-]+){1,5})\b"
)
OTD_LINE_PATTERN = re.compile(
    r"(?:out[\s-]?the[\s-]?door|clean\s+otd|\botd\b)[^\n]{0,120}",
    re.IGNORECASE,
)
PRICE_LINE_PATTERN = re.compile(
    r"(?:vehicle price|sale price|selling price|internet price|purchase price|msrp)[^\n]{0,120}",
    re.IGNORECASE,
)
DEALER_NAME_PATTERN = re.compile(
    r"(?im)^(?:dealer|dealership|store)\s*:\s*([^\n<]+)$"
)
FROM_NAME_PATTERN = re.compile(
    r"(?im)^from:\s*([^<\n]+)"
)
EMAIL_PATTERN = re.compile(r"([a-z0-9._%+-]+@([a-z0-9.-]+\.[a-z]{2,}))", re.IGNORECASE)
COMMON_BRANDS = {
    "acura",
    "audi",
    "bmw",
    "buick",
    "cadillac",
    "chevrolet",
    "chrysler",
    "dodge",
    "ford",
    "gmc",
    "honda",
    "hyundai",
    "jeep",
    "kia",
    "lexus",
    "lincoln",
    "mazda",
    "mercedes",
    "nissan",
    "ram",
    "subaru",
    "tesla",
    "toyota",
    "volkswagen",
    "volvo",
}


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


def _source_type(source_kind: str) -> str:
    lowered = (source_kind or "").lower()
    if lowered.startswith("image/"):
        return "image"
    if lowered == "application/pdf" or lowered == "pdf":
        return "pdf"
    if lowered in {"message/rfc822", "application/eml", "email"}:
        return "email"
    if lowered in {"text/html", "application/xhtml+xml", "html"}:
        return "html"
    return "text"


def _line_type_value(raw_value: FeeLineType | str) -> str:
    if isinstance(raw_value, FeeLineType):
        return raw_value.value
    return str(raw_value)


def _quote_lines(raw_text: str) -> list[str]:
    dense = raw_text.replace("\r", "\n")
    lines = [line.strip() for line in re.split(r"[\n;]+", dense) if line.strip()]
    return lines[:120]


def _find_line(lines: Iterable[str], *, pattern: re.Pattern[str] | None = None, contains: str | None = None) -> str | None:
    for line in lines:
        if pattern and pattern.search(line):
            return line
        if contains and contains.lower() in line.lower():
            return line
    return None


def _humanize_domain(domain: str) -> str | None:
    host = (domain or "").strip().lower()
    if not host:
        return None
    stem = host.split(".", 1)[0]
    if "-" in stem or "_" in stem:
        parts = re.split(r"[-_]+", stem)
    else:
        parts = re.findall(r"(?:[a-z]+|\d+)", stem)
    words = [part.capitalize() for part in parts if part]
    label = " ".join(words).strip()
    return label or None


def _dealer_name(raw_text: str, lines: list[str]) -> str | None:
    for pattern in (DEALER_NAME_PATTERN, FROM_NAME_PATTERN):
        match = pattern.search(raw_text or "")
        if match:
            candidate = match.group(1).strip().strip('"')
            if len(candidate.split()) <= 8:
                return candidate

    for line in lines[:12]:
        lowered = line.lower()
        if any(brand in lowered for brand in COMMON_BRANDS) and "$" not in line and len(line.split()) <= 8:
            return line.strip()

    match = EMAIL_PATTERN.search(raw_text or "")
    if match:
        return _humanize_domain(match.group(2))
    return None


def _suspicious_fee_labels(parsed: QuoteParseResult) -> list[str]:
    labels: list[str] = []
    for fee in parsed.fees:
        fee_type = _line_type_value(fee.type)
        if fee.is_suspicious or (fee_type == "addon" and not fee.is_mandatory):
            labels.append(fee.label)
    return labels


def _explicit_otd_present(raw_text: str, lines: list[str]) -> bool:
    if OTD_LINE_PATTERN.search(raw_text or ""):
        return True
    return any("otd" in line.lower() or "out the door" in line.lower() for line in lines)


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


def _copyable_reply(
    vehicle_hint: str | None,
    missing_items: list[str],
    suspicious_labels: list[str],
    clarification: PublicAuditClarificationOut | None,
) -> tuple[str, str]:
    subject_vehicle = vehicle_hint or "your quoted vehicle"
    if clarification is not None:
        body = (
            f"Thanks. Before I compare {subject_vehicle} correctly, please confirm one point in writing: "
            f"{clarification.question} Once that is clear, please resend the itemized quote with VIN or stock number, "
            "selling price, taxes and registration, dealer-installed products, and the final OTD."
        )
        return (f"OTD clarification: {subject_vehicle}", body)

    reply_items = missing_items[:]
    if suspicious_labels and "dealer-controlled add-ons called out separately" not in reply_items:
        reply_items.append("dealer-controlled add-ons called out separately")
    reply_summary = ", ".join(reply_items) if reply_items else "a clean written out-the-door quote"
    body = (
        f"Thanks. To compare {subject_vehicle} correctly, please resend the written quote with {reply_summary}. "
        "Please include VIN or stock number, selling price, doc fee, taxes and registration, dealer-installed products, "
        "and the final OTD in one email."
    )
    return (f"OTD clarification: {subject_vehicle}", body)


def _confidence_reasons(
    *,
    parsed: QuoteParseResult,
    missing_items: list[str],
    raw_text: str,
    explicit_otd_present: bool,
) -> list[str]:
    reasons: list[str] = []
    if parsed.vehicle_price is not None:
        reasons.append("Selling price was found in the quote text.")
    else:
        reasons.append("Selling price is missing or unclear.")
    if explicit_otd_present:
        reasons.append("A quoted out-the-door total was found explicitly.")
    elif parsed.out_the_door_total > 0:
        reasons.append("The apparent out-the-door total was derived from line-item arithmetic, not stated explicitly.")
    else:
        reasons.append("No trustworthy out-the-door total was found.")
    if "tax and registration" in missing_items:
        reasons.append("Tax and registration are not both grounded clearly.")
    if quote_mentions_finance_conditions(raw_text):
        reasons.append("Finance-linked language appears in the quote.")
    if not missing_items:
        reasons.append("The core comparison lines are present.")
    return reasons[:5]


def _public_confidence_score(
    *,
    parsed: QuoteParseResult,
    missing_items: list[str],
    raw_text: str,
    explicit_otd_present: bool,
) -> float:
    score = parsed.parse_confidence
    if not explicit_otd_present:
        score -= 0.18
    if "tax and registration" in missing_items:
        score -= 0.18
    if "total out-the-door" in missing_items:
        score -= 0.12
    if quote_mentions_finance_conditions(raw_text):
        score -= 0.08
    if len(missing_items) >= 3:
        score -= 0.1
    return round(max(0.05, min(score, 0.99)), 2)


def _build_evidence(
    *,
    lines: list[str],
    parsed: QuoteParseResult,
    source_type: str,
    source_filename: str | None,
) -> tuple[list[PublicAuditEvidenceOut], dict[str, str]]:
    evidence: list[PublicAuditEvidenceOut] = []
    refs: dict[str, str] = {}

    def add(field: str, snippet: str | None) -> str | None:
        if not snippet:
            return None
        ref_id = f"e{len(evidence) + 1}"
        evidence.append(
            PublicAuditEvidenceOut(
                id=ref_id,
                field=field,
                snippet=snippet[:320],
                source_type=source_type,
                source_filename=source_filename,
            )
        )
        refs[field] = ref_id
        return ref_id

    add("quoted_otd", _find_line(lines, pattern=OTD_LINE_PATTERN))
    add("sale_price", _find_line(lines, pattern=PRICE_LINE_PATTERN))
    add("tax", next((fee.label for fee in parsed.fees if _line_type_value(fee.type) == "tax"), None))
    add(
        "registration",
        next((fee.label for fee in parsed.fees if _line_type_value(fee.type) == "registration"), None),
    )
    add("doc_fee", next((fee.label for fee in parsed.fees if _line_type_value(fee.type) == "doc"), None))

    for index, fee in enumerate(parsed.fees, start=1):
        add(f"fee_{index}", fee.label)

    return evidence, refs


def _build_line_items(
    *,
    parsed: QuoteParseResult,
    evidence_refs: dict[str, str],
) -> tuple[list[PublicAuditLineOut], list[PublicAuditLineOut], list[PublicAuditLineOut]]:
    incentives: list[PublicAuditLineOut] = []
    fees: list[PublicAuditLineOut] = []
    add_ons: list[PublicAuditLineOut] = []

    for index, fee in enumerate(parsed.fees, start=1):
        fee_type = _line_type_value(fee.type)
        line = PublicAuditLineOut(
            category=fee_type,
            label=fee.label,
            amount=round(fee.amount, 2),
            is_mandatory=fee.is_mandatory,
            is_suspicious=fee.is_suspicious,
            evidence_ref=evidence_refs.get(f"fee_{index}"),
        )
        if fee_type == "rebate":
            incentives.append(line)
        elif fee_type == "addon":
            add_ons.append(line)
        else:
            fees.append(line)
    return incentives, fees, add_ons


def _build_flags(
    *,
    parsed: QuoteParseResult,
    raw_text: str,
    component_doc_fee: float,
    add_ons: list[PublicAuditLineOut],
    evidence_refs: dict[str, str],
) -> list[PublicAuditFlagOut]:
    flags: list[PublicAuditFlagOut] = []
    for add_on in add_ons:
        if add_on.is_suspicious or not add_on.is_mandatory:
            flags.append(
                PublicAuditFlagOut(
                    code="dealer_add_on",
                    title="Dealer add-on needs challenge",
                    explanation=f"{add_on.label} should be confirmed as optional or removed from the clean comparison.",
                    severity="warning",
                    amount=add_on.amount,
                    evidence_ref=add_on.evidence_ref,
                )
            )
    if component_doc_fee >= 500:
        flags.append(
            PublicAuditFlagOut(
                code="high_doc_fee",
                title="Doc fee looks elevated",
                explanation=f"The documentation fee is ${component_doc_fee:,.0f}, which is high enough to challenge explicitly.",
                severity="warning",
                amount=round(component_doc_fee, 2),
                evidence_ref=evidence_refs.get("doc_fee"),
            )
        )
    if quote_mentions_finance_conditions(raw_text):
        flags.append(
            PublicAuditFlagOut(
                code="finance_condition",
                title="Finance-linked pricing language detected",
                explanation="The quote references financing, payment, APR, or approved-credit language. Confirm whether any discount depends on dealer financing.",
                severity="warning",
            )
        )
    if parsed.out_the_door_total <= 0:
        flags.append(
            PublicAuditFlagOut(
                code="missing_otd",
                title="Out-the-door total is not grounded",
                explanation="The quote does not resolve to a trustworthy final OTD total yet.",
                severity="critical",
            )
        )
    return flags


def _build_missing_lines(missing_items: list[str]) -> list[PublicAuditMissingLineOut]:
    details = {
        "selling price": "Needed to separate the vehicle number from fees and products.",
        "total out-the-door": "Needed to compare the dealer's real take-it-home total against the clean version.",
        "doc fee": "Doc fee affects comparability and is often dealer-controlled.",
        "tax and registration": "Tax and registration determine whether the total is actually complete.",
        "VIN or stock number": "VIN or stock number keeps the written quote tied to the same vehicle.",
    }
    return [
        PublicAuditMissingLineOut(field=item, detail=details.get(item, "This line is missing from the written quote."))
        for item in missing_items
    ]


def _build_clarification(
    *,
    missing_items: list[str],
    suspicious_labels: list[str],
    raw_text: str,
) -> PublicAuditClarificationOut | None:
    if suspicious_labels:
        return PublicAuditClarificationOut(
            question=f"Is {suspicious_labels[0]} optional or mandatory?",
            fields_blocked=["clean OTD", "dealer add-ons"],
            why_it_matters="If the product is optional, it should not inflate the clean comparison number.",
        )
    if quote_mentions_finance_conditions(raw_text):
        return PublicAuditClarificationOut(
            question="Does the discount or quoted total require dealer financing or approved credit?",
            fields_blocked=["clean OTD", "incentives"],
            why_it_matters="Finance-tied discounts should not be treated like unconditional clean pricing.",
        )
    if "tax and registration" in missing_items:
        return PublicAuditClarificationOut(
            question="Is tax included in the quoted total, or is this quote still pre-tax and pre-registration?",
            fields_blocked=["quoted OTD", "clean OTD"],
            why_it_matters="Without tax and registration treatment, the total cannot be compared fairly.",
        )
    if "selling price" in missing_items:
        return PublicAuditClarificationOut(
            question="What is the vehicle selling price before fees, taxes, and dealer-installed products?",
            fields_blocked=["sale price", "clean OTD"],
            why_it_matters="The selling price is the anchor for every clean comparison that follows.",
        )
    if "VIN or stock number" in missing_items:
        return PublicAuditClarificationOut(
            question="Please confirm the VIN or stock number tied to this quote.",
            fields_blocked=["vehicle identity"],
            why_it_matters="The quote needs to stay pinned to the same vehicle while pricing is challenged.",
        )
    return None


def _should_hold_clean_otd(
    *,
    parsed: QuoteParseResult,
    missing_items: list[str],
    explicit_otd_present: bool,
) -> bool:
    if parsed.parse_confidence < 0.65:
        return True
    if parsed.out_the_door_total <= 0:
        return True
    if not explicit_otd_present and "tax and registration" in missing_items:
        return True
    return False


def _build_workspace_seed(
    *,
    vehicle_hint: str | None,
    dealer_name: str | None,
    suspicious_flags: list[PublicAuditFlagOut],
    clarification: PublicAuditClarificationOut | None,
) -> PublicAuditWorkspaceSeedOut | None:
    if not vehicle_hint and not dealer_name:
        return None

    year_range: str | None = None
    make: str | None = None
    model: str | None = None
    trim: str | None = None

    if vehicle_hint:
        tokens = vehicle_hint.split()
        if tokens and re.fullmatch(r"20\d{2}", tokens[0]):
            year_range = tokens[0]
            tokens = tokens[1:]
        if tokens:
            make = tokens[0]
            remaining = tokens[1:]
            if remaining:
                if len(remaining) >= 3 and not re.search(r"\d", remaining[1]):
                    model = " ".join(remaining[:2])
                else:
                    model = remaining[0]
                trim = " ".join(remaining)

    note_parts: list[str] = []
    if dealer_name:
        note_parts.append(f"Imported from public quote audit for {dealer_name}.")
    if suspicious_flags:
        note_parts.append(
            "Flags to preserve: " + "; ".join(flag.title for flag in suspicious_flags[:3]) + "."
        )
    if clarification:
        note_parts.append(f"Open clarification: {clarification.question}")

    return PublicAuditWorkspaceSeedOut(
        year_range=year_range,
        make=make,
        model=model,
        trim=trim,
        notes=" ".join(note_parts).strip() or None,
    )


async def build_public_quote_audit(
    *,
    raw_text: str,
    source_kind: str,
    source_filename: str | None = None,
    vehicle_hint: str | None = None,
    audit_session_id: str | None = None,
) -> PublicQuoteAuditOut:
    cleaned_text = (raw_text or "").strip()
    parsed = await parse_quote_text(cleaned_text)
    component_totals = summarize_quote_components(parsed)
    missing_items = determine_missing_quote_items(parsed, cleaned_text)
    red_flags = _red_flags(parsed, cleaned_text)
    lines = _quote_lines(cleaned_text)
    explicit_otd_present = _explicit_otd_present(cleaned_text, lines)
    source_type = _source_type(source_kind)
    evidence, evidence_refs = _build_evidence(
        lines=lines,
        parsed=parsed,
        source_type=source_type,
        source_filename=source_filename,
    )
    incentives, fees, add_ons = _build_line_items(parsed=parsed, evidence_refs=evidence_refs)
    suspicious_flags = _build_flags(
        parsed=parsed,
        raw_text=cleaned_text,
        component_doc_fee=component_totals.doc_fee,
        add_ons=add_ons,
        evidence_refs=evidence_refs,
    )
    clarification = _build_clarification(
        missing_items=missing_items,
        suspicious_labels=_suspicious_fee_labels(parsed),
        raw_text=cleaned_text,
    )
    confidence_reasons = _confidence_reasons(
        parsed=parsed,
        missing_items=missing_items,
        raw_text=cleaned_text,
        explicit_otd_present=explicit_otd_present,
    )
    verdict, summary, next_step = _verdict(parsed, red_flags, missing_items)
    resolved_vehicle_hint = (vehicle_hint or _first_vehicle_hint(cleaned_text) or "").strip() or None
    dealer_name = _dealer_name(cleaned_text, lines)
    hold_clean_otd = _should_hold_clean_otd(
        parsed=parsed,
        missing_items=missing_items,
        explicit_otd_present=explicit_otd_present,
    )
    confidence_score = _public_confidence_score(
        parsed=parsed,
        missing_items=missing_items,
        raw_text=cleaned_text,
        explicit_otd_present=explicit_otd_present,
    )
    financials = (
        compute_clean_otd(quoted_otd=parsed.out_the_door_total, fees=parsed.fees)
        if not hold_clean_otd
        else None
    )
    quoted_otd = round(parsed.out_the_door_total, 2) if parsed.out_the_door_total > 0 else None
    clean_otd = cents_to_float(financials.clean_otd_cents) if financials is not None else None
    delta_from_clean = (
        round((quoted_otd or 0) - clean_otd, 2) if quoted_otd is not None and clean_otd is not None else None
    )
    confidence_tier = _confidence_label(confidence_score)
    reply_subject, reply_body = _copyable_reply(
        resolved_vehicle_hint,
        missing_items,
        _suspicious_fee_labels(parsed),
        clarification if confidence_tier == "low" else None,
    )

    assumptions: list[str] = []
    if financials is not None and _suspicious_fee_labels(parsed):
        assumptions.append("Clean OTD assumes flagged dealer-controlled add-ons are removable unless the dealer proves they are mandatory.")
    if not explicit_otd_present and parsed.out_the_door_total > 0:
        assumptions.append("Quoted OTD was reconstructed from the visible line items because the quote did not state a final OTD explicitly.")

    totals = PublicQuoteAuditTotalsOut(
        vehicle_price=parsed.vehicle_price,
        dealer_discount=parsed.dealer_discount,
        manufacturer_incentives=parsed.manufacturer_incentives,
        dealer_addons_total=round(component_totals.dealer_addons_total, 2),
        doc_fee=round(component_totals.doc_fee, 2),
        tax=round(component_totals.tax, 2),
        registration=round(component_totals.registration, 2),
        other_fees_total=round(component_totals.other_fees_total, 2),
        quoted_otd=quoted_otd,
        clean_otd=clean_otd,
        suspicious_fees_total=cents_to_float(financials.suspicious_fees_cents) if financials is not None else None,
        mandatory_fees_total=cents_to_float(financials.mandatory_fee_cents) if financials is not None else None,
    )

    workspace_seed = _build_workspace_seed(
        vehicle_hint=resolved_vehicle_hint,
        dealer_name=dealer_name,
        suspicious_flags=suspicious_flags,
        clarification=clarification,
    )

    return PublicQuoteAuditOut(
        audit_session_id=audit_session_id,
        source_type=source_type,
        source_kind=source_kind,
        source_filename=source_filename,
        vehicle_hint=resolved_vehicle_hint,
        dealer_name=dealer_name,
        quoted_otd=quoted_otd,
        clean_otd=clean_otd,
        delta_from_clean=delta_from_clean,
        sale_price=parsed.vehicle_price,
        incentives=incentives,
        fees=fees,
        taxes=PublicAuditAmountSummaryOut(amount=round(component_totals.tax, 2), evidence_ref=evidence_refs.get("tax"))
        if component_totals.tax
        else None,
        registration=PublicAuditAmountSummaryOut(
            amount=round(component_totals.registration, 2),
            evidence_ref=evidence_refs.get("registration"),
        )
        if component_totals.registration
        else None,
        add_ons=add_ons,
        missing_lines=_build_missing_lines(missing_items),
        suspicious_flags=suspicious_flags,
        assumptions=assumptions,
        confidence=PublicAuditConfidenceOut(
            score=confidence_score,
            tier=confidence_tier,
            reasons=confidence_reasons,
        ),
        evidence=evidence,
        recommended_reply=PublicAuditRecommendedReplyOut(subject=reply_subject, body=reply_body),
        clarification=clarification if confidence_tier == "low" else None,
        import_path=public_audit_import_path(audit_session_id) if audit_session_id else None,
        workspace_seed=workspace_seed,
        extracted_text_preview=cleaned_text[:2500],
        parse_confidence=parsed.parse_confidence,
        confidence_label=confidence_tier,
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
