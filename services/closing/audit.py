from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from packages.core.enums import ClosingAuditStatus, ClosingDriftType, FinanceMode, GateType
from packages.db.models import Quote, VehicleRequest
from packages.schemas.core import ClosingAuditOut, ClosingDriftItemOut
from services.ingest.parser import parse_quote_text, summarize_quote_components
from services.pricing.clean_otd import compute_clean_otd
from services.pricing.money import cents_to_float


MONEY_CAPTURE = r"\$?\s*([0-9][0-9,]*(?:\.\d{1,2})?)"
PERCENT_CAPTURE = r"([0-9]{1,2}(?:\.\d{1,3})?)\s*%"

TOTAL_PATTERNS = (
    rf"(?:out[\s-]?the[\s-]?door|otd|total cash price|total due(?: at signing| on delivery)?|amount due(?: at signing| on delivery)?|cash due(?: on delivery)?)[^$\d]{{0,24}}{MONEY_CAPTURE}",
    rf"{MONEY_CAPTURE}[^A-Za-z]{{0,12}}(?:out[\s-]?the[\s-]?door|otd|cash due|amount due|total due)",
)
MONTHLY_PATTERNS = (
    rf"(?:monthly payment|payment)\D{{0,16}}{MONEY_CAPTURE}",
)
DOWN_PAYMENT_PATTERNS = (
    rf"(?:down payment|cash down|customer down)\D{{0,16}}{MONEY_CAPTURE}",
)
APR_PATTERNS = (
    rf"(?:apr|annual percentage rate)\D{{0,12}}{PERCENT_CAPTURE}",
)
TRADE_VALUE_PATTERNS = (
    rf"(?:trade allowance|trade value)\D{{0,16}}{MONEY_CAPTURE}",
)
PAYOFF_PATTERNS = (
    rf"(?:trade payoff|payoff)\D{{0,16}}{MONEY_CAPTURE}",
)
TERM_PATTERNS = (
    r"(?:term|months|month term)\D{0,12}([0-9]{1,3})",
)

DEPOSIT_TERMS = (
    "deposit",
    "non-refundable deposit",
    "payment authorization",
    "credit card authorization",
    "ach",
    "wire transfer",
    "cashier's check",
    "cashiers check",
    "amount due now",
    "hold vehicle",
    "reservation fee",
)
CONTRACT_TERMS = (
    "buyer signature",
    "e-sign",
    "esign",
    "docusign",
    "purchase agreement",
    "retail installment contract",
    "risc",
    "ric",
    "binding",
    "acceptance",
    "final contract",
    "buyer's order acceptance",
    "buyer order acceptance",
)
TITLE_TERMS = (
    "title application",
    "registration application",
    "lienholder",
    "dmv",
    "state registration",
    "title transfer",
    "registration transfer",
    "license/title fee certification",
)
TRADE_TERMS = (
    "trade payoff",
    "trade allowance",
    "trade title",
    "odometer disclosure",
    "assignment",
    "power of attorney",
    "payoff authorization",
    "trade transfer",
)
CREDIT_TERMS = (
    "ssn",
    "social security number",
    "credit application",
    "credit pull",
    "credit report",
    "hard inquiry",
    "identity verification",
    "driver license required",
    "credit authorization",
    "approved credit required",
    "dealer financing required",
)
PRODUCT_TERMS = (
    "gap",
    "guaranteed asset protection",
    "vsc",
    "vehicle service contract",
    "extended warranty",
    "service contract",
    "maintenance plan",
    "tire and wheel",
    "dent protection",
    "key replacement",
    "lojack",
    "theft protection",
    "vin etch",
    "nitrogen",
    "ceramic coating",
    "paint protection",
    "appearance package",
    "protection package",
)
REBATE_CONDITION_TERMS = (
    "rebate removed",
    "conditional rebate",
    "dealer financing required",
    "approved credit required",
    "rebate not included",
    "subject to qualification",
    "loyalty",
    "military",
    "college",
    "not guaranteed",
)
MANDATORY_TERMS = ("mandatory", "required", "included", "must", "cannot remove", "non-optional", "condition of")


def _normalize_for_search(value: str) -> str:
    return re.sub(r"\s+", " ", value.lower())


def _term_pattern(term: str) -> str:
    normalized_term = _normalize_for_search(term)
    prefix = r"(?<![a-z0-9])" if normalized_term and normalized_term[0].isalnum() else ""
    suffix = r"(?![a-z0-9])" if normalized_term and normalized_term[-1].isalnum() else ""
    return f"{prefix}{re.escape(normalized_term)}{suffix}"


def _find_term_match(text: str, term: str) -> re.Match[str] | None:
    return re.search(_term_pattern(term), text, flags=re.IGNORECASE)


def _contains_any(text: str, terms: tuple[str, ...]) -> bool:
    normalized = _normalize_for_search(text)
    return any(_find_term_match(normalized, term) for term in terms)


def _evidence_for_terms(text: str, terms: tuple[str, ...], *, max_chars: int = 260) -> str | None:
    normalized = _normalize_for_search(text)
    for term in terms:
        match = _find_term_match(normalized, term)
        if match is None:
            continue
        index = match.start()
        start = max(0, index - 90)
        end = min(len(text), index + len(term) + 140)
        return re.sub(r"\s+", " ", text[start:end]).strip()[:max_chars]
    return None


def _amount_near_terms(text: str, terms: tuple[str, ...]) -> float | None:
    normalized = _normalize_for_search(text)
    for term in terms:
        match = _find_term_match(normalized, term)
        if match is None:
            continue
        index = match.start()
        start = max(0, index - 80)
        end = min(len(text), index + len(term) + 120)
        amounts = re.findall(MONEY_CAPTURE, text[start:end], flags=re.IGNORECASE)
        for amount in amounts:
            parsed = _parse_money(amount)
            if parsed >= 0:
                return parsed
    return None


def _mandatory_language_near_terms(text: str, terms: tuple[str, ...]) -> bool:
    evidence = _evidence_for_terms(text, terms, max_chars=420)
    if not evidence:
        return False
    lowered = evidence.lower()
    return any(term in lowered for term in MANDATORY_TERMS)


def _money_delta(detected: float | None, expected: float | None) -> float | None:
    if detected is None or expected is None:
        return None
    return round(detected - expected, 2)


def _has_meaningful_closing_numbers(detected: ClosingTerms, quote_components: Any) -> bool:
    return any(
        value is not None and value > 0
        for value in (
            detected.total_due,
            detected.monthly_payment,
            detected.down_payment,
            detected.trade_value,
            detected.payoff,
            quote_components.doc_fee,
            quote_components.tax,
            quote_components.registration,
            quote_components.dealer_addons_total,
        )
    )


@dataclass(frozen=True)
class ClosingTerms:
    total_due: float | None = None
    monthly_payment: float | None = None
    apr_percent: float | None = None
    term_months: int | None = None
    down_payment: float | None = None
    trade_value: float | None = None
    payoff: float | None = None


@dataclass(frozen=True)
class ClosingAuditComputation:
    detected_terms: dict[str, Any]
    drift_items: list[ClosingDriftItemOut]
    summary: str
    recommended_action: str
    material_drift: bool
    confidence_score: float
    needs_clarification: bool
    status: ClosingAuditStatus


def _parse_money(value: str) -> float:
    return float(value.replace(",", "").strip())


def _first_money(text: str, patterns: tuple[str, ...]) -> float | None:
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            return _parse_money(match.group(1))
    return None


def _first_percent(text: str, patterns: tuple[str, ...]) -> float | None:
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            return float(match.group(1))
    return None


def _first_int(text: str, patterns: tuple[str, ...]) -> int | None:
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            return int(match.group(1))
    return None


def _format_money(value: float | None) -> str | None:
    if value is None:
        return None
    return f"${value:,.2f}"


def _format_percent(value: float | None) -> str | None:
    if value is None:
        return None
    return f"{value:.2f}%"


def _format_months(value: int | None) -> str | None:
    if value is None:
        return None
    return f"{value} months"


def extract_closing_terms(raw_text: str) -> ClosingTerms:
    return ClosingTerms(
        total_due=_first_money(raw_text, TOTAL_PATTERNS),
        monthly_payment=_first_money(raw_text, MONTHLY_PATTERNS),
        apr_percent=_first_percent(raw_text, APR_PATTERNS),
        term_months=_first_int(raw_text, TERM_PATTERNS),
        down_payment=_first_money(raw_text, DOWN_PAYMENT_PATTERNS),
        trade_value=_first_money(raw_text, TRADE_VALUE_PATTERNS),
        payoff=_first_money(raw_text, PAYOFF_PATTERNS),
    )


def _add_drift_item(
    items: list[ClosingDriftItemOut],
    *,
    label: str,
    severity: str,
    explanation: str,
    drift_type: ClosingDriftType = ClosingDriftType.OTHER,
    requires_approval: bool = False,
    approval_gate_type: GateType | None = None,
    expected_amount: float | None = None,
    detected_amount: float | None = None,
    delta_amount: float | None = None,
    expected_value: str | None = None,
    observed_value: str | None = None,
    delta_value: str | None = None,
    evidence_text: str | None = None,
) -> None:
    if any(existing.drift_type == drift_type.value and existing.label == label for existing in items):
        return
    items.append(
        ClosingDriftItemOut(
            drift_type=drift_type.value,
            label=label,
            severity=severity,
            explanation=explanation,
            expected_amount=expected_amount,
            detected_amount=detected_amount,
            delta_amount=delta_amount,
            expected_value=expected_value,
            observed_value=observed_value,
            delta_value=delta_value,
            requires_approval=requires_approval,
            approval_gate_type=approval_gate_type.value if approval_gate_type is not None else None,
            evidence_text=evidence_text,
        )
    )


async def audit_closing_terms(
    *,
    vehicle_request: VehicleRequest,
    raw_text: str,
    latest_quote: Quote | None,
    expected_total_due: float | None = None,
    expected_monthly_payment: float | None = None,
    expected_apr_percent: float | None = None,
    expected_term_months: int | None = None,
    expected_down_payment: float | None = None,
) -> ClosingAuditComputation:
    parsed_quote = await parse_quote_text(raw_text)
    quote_components = summarize_quote_components(parsed_quote)
    quote_financials = compute_clean_otd(quoted_otd=parsed_quote.out_the_door_total, fees=parsed_quote.fees)
    detected = extract_closing_terms(raw_text)
    drift_items: list[ClosingDriftItemOut] = []
    material_drift = False

    baseline_total_due = expected_total_due
    if baseline_total_due is None and latest_quote is not None:
        baseline_total_due = latest_quote.clean_out_the_door_total or latest_quote.out_the_door_total
    if baseline_total_due is None:
        baseline_total_due = vehicle_request.target_otd

    observed_total_due = detected.total_due
    if observed_total_due is None and parsed_quote.out_the_door_total > 0:
        observed_total_due = cents_to_float(quote_financials.clean_otd_cents)

    if observed_total_due is not None and baseline_total_due is not None:
        delta_total = round(observed_total_due - baseline_total_due, 2)
        if abs(delta_total) >= 250:
            severity = "critical" if delta_total > 0 else "warning"
            material_drift = True
            _add_drift_item(
                drift_items,
                label="Closing total drift",
                severity=severity,
                explanation="The closing paperwork total does not match the written OTD baseline.",
                drift_type=ClosingDriftType.TOTAL_DUE_CHANGED,
                requires_approval=delta_total > 0,
                approval_gate_type=GateType.CONTRACT if delta_total > 0 else None,
                expected_amount=baseline_total_due,
                detected_amount=observed_total_due,
                delta_amount=delta_total,
                expected_value=_format_money(baseline_total_due),
                observed_value=_format_money(observed_total_due),
                delta_value=_format_money(delta_total),
                evidence_text=_evidence_for_terms(raw_text, ("total due", "cash due", "out-the-door", "otd")),
            )

    if detected.monthly_payment is not None and expected_monthly_payment is not None:
        delta_payment = round(detected.monthly_payment - expected_monthly_payment, 2)
        if abs(delta_payment) >= 25:
            material_drift = True
            _add_drift_item(
                drift_items,
                label="Monthly payment drift",
                severity="warning",
                explanation="The monthly payment is outside the expected range for this deal.",
                drift_type=ClosingDriftType.MONTHLY_PAYMENT_CHANGED,
                expected_amount=expected_monthly_payment,
                detected_amount=detected.monthly_payment,
                delta_amount=delta_payment,
                expected_value=_format_money(expected_monthly_payment),
                observed_value=_format_money(detected.monthly_payment),
                delta_value=_format_money(delta_payment),
                evidence_text=_evidence_for_terms(raw_text, ("monthly payment", "payment")),
            )

    if detected.apr_percent is not None and expected_apr_percent is not None:
        delta_apr = round(detected.apr_percent - expected_apr_percent, 3)
        if abs(delta_apr) >= 0.25:
            material_drift = True
            _add_drift_item(
                drift_items,
                label="APR drift",
                severity="warning",
                explanation="The APR on the closing paperwork differs from the expected financing terms.",
                drift_type=ClosingDriftType.APR_CHANGED,
                expected_amount=expected_apr_percent,
                detected_amount=detected.apr_percent,
                delta_amount=delta_apr,
                expected_value=_format_percent(expected_apr_percent),
                observed_value=_format_percent(detected.apr_percent),
                delta_value=_format_percent(delta_apr),
                evidence_text=_evidence_for_terms(raw_text, ("apr", "annual percentage rate")),
            )

    if detected.term_months is not None and expected_term_months is not None and detected.term_months != expected_term_months:
        material_drift = True
        _add_drift_item(
            drift_items,
            label="Term drift",
            severity="warning",
            explanation="The closing paperwork uses a different loan term than the approved plan.",
            drift_type=ClosingDriftType.TERM_CHANGED,
            expected_amount=float(expected_term_months),
            detected_amount=float(detected.term_months),
            delta_amount=float(detected.term_months - expected_term_months),
            expected_value=_format_months(expected_term_months),
            observed_value=_format_months(detected.term_months),
            delta_value=_format_months(detected.term_months - expected_term_months),
            evidence_text=_evidence_for_terms(raw_text, ("term", "months", "month term")),
        )

    if detected.down_payment is not None and expected_down_payment is not None:
        delta_down = round(detected.down_payment - expected_down_payment, 2)
        if abs(delta_down) >= 100:
            material_drift = True
            _add_drift_item(
                drift_items,
                label="Down payment drift",
                severity="warning",
                explanation="The required cash due at signing moved from the expected closing plan.",
                drift_type=ClosingDriftType.DOWN_PAYMENT_CHANGED,
                expected_amount=expected_down_payment,
                detected_amount=detected.down_payment,
                delta_amount=delta_down,
                expected_value=_format_money(expected_down_payment),
                observed_value=_format_money(detected.down_payment),
                delta_value=_format_money(delta_down),
                evidence_text=_evidence_for_terms(raw_text, ("down payment", "cash down", "customer down")),
            )

    if vehicle_request.finance_mode == FinanceMode.CASH and (
        detected.monthly_payment is not None or detected.apr_percent is not None or detected.term_months is not None
    ):
        material_drift = True
        _add_drift_item(
            drift_items,
            label="Finance terms on cash deal",
            severity="critical",
            explanation="The request is cash, but the closing paperwork introduces finance terms that should not be there.",
            drift_type=ClosingDriftType.FINANCE_TERMS_ON_CASH_DEAL,
            requires_approval=True,
            approval_gate_type=GateType.CREDIT_APP,
            observed_value=", ".join(
                value
                for value in [
                    _format_money(detected.monthly_payment),
                    _format_percent(detected.apr_percent),
                    _format_months(detected.term_months),
                ]
                if value
            ) or "Finance terms detected",
            evidence_text=_evidence_for_terms(raw_text, ("monthly payment", "apr", "term", "amount financed")),
        )

    if quote_components.dealer_addons_total > 0:
        material_drift = True
        _add_drift_item(
            drift_items,
            label="Dealer add-ons present at close",
            severity="critical" if quote_components.dealer_addons_total >= 500 else "warning",
            explanation="The closing paperwork still includes dealer-controlled add-ons that should be explicitly approved.",
            drift_type=ClosingDriftType.ADD_ON_REINSERTED,
            requires_approval=quote_components.dealer_addons_total >= 500 or _mandatory_language_near_terms(raw_text, PRODUCT_TERMS),
            approval_gate_type=GateType.CONTRACT if quote_components.dealer_addons_total >= 500 else None,
            detected_amount=quote_components.dealer_addons_total,
            observed_value=_format_money(quote_components.dealer_addons_total),
            evidence_text=_evidence_for_terms(raw_text, PRODUCT_TERMS),
        )

    if _contains_any(raw_text, DEPOSIT_TERMS):
        amount = _amount_near_terms(raw_text, DEPOSIT_TERMS)
        material_drift = True
        _add_drift_item(
            drift_items,
            label="Deposit or payment authorization requested",
            severity="critical",
            explanation="The closing paperwork asks for a deposit, payment authorization, wire, ACH, or similar money movement that requires explicit buyer approval.",
            drift_type=ClosingDriftType.DEPOSIT_OR_PAYMENT_REQUESTED,
            requires_approval=True,
            approval_gate_type=GateType.DEPOSIT,
            detected_amount=amount,
            observed_value=_format_money(amount),
            evidence_text=_evidence_for_terms(raw_text, DEPOSIT_TERMS),
        )

    if _contains_any(raw_text, CONTRACT_TERMS):
        material_drift = True
        _add_drift_item(
            drift_items,
            label="Contract or signature language",
            severity="critical",
            explanation="The document includes signature, acceptance, contract, or binding purchase language. OTDZEN will not accept or sign anything for the buyer.",
            drift_type=ClosingDriftType.CONTRACT_OR_SIGNATURE_REQUIRED,
            requires_approval=True,
            approval_gate_type=GateType.CONTRACT,
            evidence_text=_evidence_for_terms(raw_text, CONTRACT_TERMS),
        )

    if _contains_any(raw_text, TITLE_TERMS):
        material_drift = True
        requires_approval = _contains_any(raw_text, ("application", "transfer", "lienholder", "certification"))
        _add_drift_item(
            drift_items,
            label="Title or registration commitment language",
            severity="critical" if requires_approval else "warning",
            explanation="The paperwork includes title, registration, lienholder, DMV, or state registration language that must be reviewed before the buyer commits.",
            drift_type=ClosingDriftType.TITLE_REGISTRATION_COMMITMENT,
            requires_approval=requires_approval,
            approval_gate_type=GateType.TITLE_REGISTRATION if requires_approval else None,
            evidence_text=_evidence_for_terms(raw_text, TITLE_TERMS),
        )

    if _contains_any(raw_text, TRADE_TERMS):
        material_drift = True
        amount = detected.payoff or detected.trade_value or _amount_near_terms(raw_text, TRADE_TERMS)
        critical = _contains_any(raw_text, ("assignment", "power of attorney", "authorization", "transfer", "odometer"))
        drift_type = ClosingDriftType.TRADE_PAYOFF_CHANGED if detected.payoff is not None else ClosingDriftType.TRADE_VALUE_CHANGED
        _add_drift_item(
            drift_items,
            label="Trade payoff or transfer language",
            severity="critical" if critical else "warning",
            explanation="The paperwork mentions trade payoff, assignment, odometer, title, or transfer terms. This needs buyer review and does not create a trade commitment.",
            drift_type=drift_type,
            requires_approval=critical,
            approval_gate_type=GateType.TRADE if critical else None,
            detected_amount=amount,
            observed_value=_format_money(amount),
            evidence_text=_evidence_for_terms(raw_text, TRADE_TERMS),
        )

    if _contains_any(raw_text, CREDIT_TERMS):
        material_drift = True
        credit_action = _contains_any(
            raw_text,
            (
                "credit application",
                "credit pull",
                "credit report",
                "hard inquiry",
                "credit authorization",
                "approved credit required",
                "dealer financing required",
            ),
        )
        _add_drift_item(
            drift_items,
            label="Identity or credit-sensitive language",
            severity="critical",
            explanation="The document requests identity or credit-sensitive information. Credit pulls, credit applications, and identity release require explicit buyer approval.",
            drift_type=ClosingDriftType.IDENTITY_OR_CREDIT_SENSITIVE,
            requires_approval=True,
            approval_gate_type=GateType.CREDIT_APP if credit_action else GateType.IDENTITY_RELEASE,
            evidence_text=_evidence_for_terms(raw_text, CREDIT_TERMS),
        )

    if _contains_any(raw_text, PRODUCT_TERMS):
        amount = quote_components.dealer_addons_total or _amount_near_terms(raw_text, PRODUCT_TERMS)
        mandatory = _mandatory_language_near_terms(raw_text, PRODUCT_TERMS)
        critical = mandatory or (amount is not None and amount >= 500)
        material_drift = True
        _add_drift_item(
            drift_items,
            label="Warranty or protection product inserted",
            severity="critical" if critical else "warning",
            explanation="The final paperwork includes a warranty, GAP, service contract, protection product, or dealer-installed package that needs buyer review.",
            drift_type=ClosingDriftType.WARRANTY_OR_PRODUCT_INSERTED,
            requires_approval=critical,
            approval_gate_type=GateType.CONTRACT if critical else None,
            detected_amount=amount,
            observed_value=_format_money(amount),
            evidence_text=_evidence_for_terms(raw_text, PRODUCT_TERMS),
        )

    if latest_quote is not None:
        expected_incentives = latest_quote.manufacturer_incentives or 0
        detected_incentives = parsed_quote.manufacturer_incentives or 0
        rebate_delta = round(expected_incentives - detected_incentives, 2)
        rebate_conditioned = _contains_any(raw_text, REBATE_CONDITION_TERMS)
        if expected_incentives > 0 and (rebate_delta >= 100 or rebate_conditioned):
            material_drift = True
            requires_credit_approval = _contains_any(raw_text, ("dealer financing required", "approved credit required", "credit"))
            _add_drift_item(
                drift_items,
                label="Rebate removed or conditioned",
                severity="critical" if rebate_delta >= 500 else "warning",
                explanation="A rebate or incentive that was part of the verified quote appears missing, reduced, or conditioned in the final paperwork.",
                drift_type=ClosingDriftType.REBATE_REMOVED,
                requires_approval=requires_credit_approval,
                approval_gate_type=GateType.CREDIT_APP if requires_credit_approval else None,
                expected_amount=expected_incentives,
                detected_amount=detected_incentives,
                delta_amount=rebate_delta,
                expected_value=_format_money(expected_incentives),
                observed_value=_format_money(detected_incentives),
                delta_value=_format_money(rebate_delta),
                evidence_text=_evidence_for_terms(raw_text, REBATE_CONDITION_TERMS + ("rebate", "incentive")),
            )

        doc_fee_delta = _money_delta(quote_components.doc_fee or None, latest_quote.doc_fee)
        if doc_fee_delta is not None and abs(doc_fee_delta) >= 25:
            material_drift = True
            _add_drift_item(
                drift_items,
                label="Doc fee changed",
                severity="warning",
                explanation="The final paperwork doc fee differs from the verified quote.",
                drift_type=ClosingDriftType.DOC_FEE_CHANGED,
                expected_amount=latest_quote.doc_fee,
                detected_amount=quote_components.doc_fee,
                delta_amount=doc_fee_delta,
                expected_value=_format_money(latest_quote.doc_fee),
                observed_value=_format_money(quote_components.doc_fee),
                delta_value=_format_money(doc_fee_delta),
                evidence_text=_evidence_for_terms(raw_text, ("doc fee", "documentation fee")),
            )

        expected_tax_title = (latest_quote.tax or 0) + (latest_quote.registration or 0)
        detected_tax_title = (quote_components.tax or 0) + (quote_components.registration or 0)
        tax_title_delta = _money_delta(detected_tax_title or None, expected_tax_title or None)
        if tax_title_delta is not None and abs(tax_title_delta) >= 100:
            material_drift = True
            _add_drift_item(
                drift_items,
                label="Tax/title/registration changed",
                severity="warning",
                explanation="Government tax, title, or registration amounts differ from the verified quote enough to require review.",
                drift_type=ClosingDriftType.TAX_TITLE_REGISTRATION_CHANGED,
                expected_amount=expected_tax_title,
                detected_amount=detected_tax_title,
                delta_amount=tax_title_delta,
                expected_value=_format_money(expected_tax_title),
                observed_value=_format_money(detected_tax_title),
                delta_value=_format_money(tax_title_delta),
                evidence_text=_evidence_for_terms(raw_text, ("tax", "title", "registration", "license")),
            )

    needs_clarification = False
    confidence_score = 0.9
    if not _has_meaningful_closing_numbers(detected, quote_components) or observed_total_due is None:
        needs_clarification = True
        confidence_score = 0.42
        _add_drift_item(
            drift_items,
            label="Ambiguous closing worksheet",
            severity="warning",
            explanation="The document is too incomplete or ambiguous to safely compare against the verified quote.",
            drift_type=ClosingDriftType.AMBIGUOUS_TERM,
            requires_approval=False,
            evidence_text=(raw_text or "")[:260],
        )
    elif computation_confidence := parsed_quote.parse_confidence:
        confidence_score = min(0.9, max(0.82, computation_confidence))

    if not drift_items:
        summary = "No material closing drift was detected in the uploaded paperwork."
        recommended_action = "Proceed carefully, but keep the paperwork attached to the request record."
    else:
        summary = f"{len(drift_items)} closing issue{'s' if len(drift_items) != 1 else ''} detected before signature."
        recommended_action = (
            "Do not sign yet. Review the flagged drift items and require the dealer to correct the paperwork or explain the change in writing."
            if material_drift
            else "Review the flagged differences before signing."
        )

    if needs_clarification and not material_drift:
        summary = "This closing document needs clarification before it is safe to compare."
        recommended_action = "Ask the dealer to resend a complete, itemized final worksheet before signing."

    status = (
        ClosingAuditStatus.NEEDS_CLARIFICATION
        if needs_clarification and not material_drift
        else ClosingAuditStatus.DRIFT_DETECTED
        if material_drift
        else ClosingAuditStatus.CLEAR
    )

    detected_terms = {
        "total_due": detected.total_due,
        "cash_due": detected.total_due,
        "monthly_payment": detected.monthly_payment,
        "apr_percent": detected.apr_percent,
        "term_months": detected.term_months,
        "down_payment": detected.down_payment,
        "trade_value": detected.trade_value,
        "payoff": detected.payoff,
        "dealer_addons_total": quote_components.dealer_addons_total,
        "doc_fee": quote_components.doc_fee,
        "tax": quote_components.tax,
        "title_registration": quote_components.registration,
        "other_fees_total": quote_components.other_fees_total,
        "parsed_clean_otd": cents_to_float(quote_financials.clean_otd_cents),
        "parsed_suspicious_fees_total": cents_to_float(quote_financials.suspicious_fees_cents),
    }

    return ClosingAuditComputation(
        detected_terms=detected_terms,
        drift_items=drift_items,
        summary=summary,
        recommended_action=recommended_action,
        material_drift=material_drift,
        confidence_score=confidence_score,
        needs_clarification=needs_clarification,
        status=status,
    )


def closing_audit_from_payload(payload: dict[str, Any]) -> ClosingAuditOut:
    return ClosingAuditOut.model_validate(payload)
