from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from packages.core.enums import FinanceMode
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
    expected_value: str | None = None,
    observed_value: str | None = None,
    delta_value: str | None = None,
) -> None:
    items.append(
        ClosingDriftItemOut(
            label=label,
            severity=severity,
            explanation=explanation,
            expected_value=expected_value,
            observed_value=observed_value,
            delta_value=delta_value,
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
            severity = "block" if delta_total > 0 else "warn"
            material_drift = True
            _add_drift_item(
                drift_items,
                label="Closing total drift",
                severity=severity,
                explanation="The closing paperwork total does not match the written OTD baseline.",
                expected_value=_format_money(baseline_total_due),
                observed_value=_format_money(observed_total_due),
                delta_value=_format_money(delta_total),
            )

    if detected.monthly_payment is not None and expected_monthly_payment is not None:
        delta_payment = round(detected.monthly_payment - expected_monthly_payment, 2)
        if abs(delta_payment) >= 25:
            material_drift = True
            _add_drift_item(
                drift_items,
                label="Monthly payment drift",
                severity="warn",
                explanation="The monthly payment is outside the expected range for this deal.",
                expected_value=_format_money(expected_monthly_payment),
                observed_value=_format_money(detected.monthly_payment),
                delta_value=_format_money(delta_payment),
            )

    if detected.apr_percent is not None and expected_apr_percent is not None:
        delta_apr = round(detected.apr_percent - expected_apr_percent, 3)
        if abs(delta_apr) >= 0.25:
            material_drift = True
            _add_drift_item(
                drift_items,
                label="APR drift",
                severity="warn",
                explanation="The APR on the closing paperwork differs from the expected financing terms.",
                expected_value=_format_percent(expected_apr_percent),
                observed_value=_format_percent(detected.apr_percent),
                delta_value=_format_percent(delta_apr),
            )

    if detected.term_months is not None and expected_term_months is not None and detected.term_months != expected_term_months:
        material_drift = True
        _add_drift_item(
            drift_items,
            label="Term drift",
            severity="warn",
            explanation="The closing paperwork uses a different loan term than the approved plan.",
            expected_value=_format_months(expected_term_months),
            observed_value=_format_months(detected.term_months),
            delta_value=_format_months(detected.term_months - expected_term_months),
        )

    if detected.down_payment is not None and expected_down_payment is not None:
        delta_down = round(detected.down_payment - expected_down_payment, 2)
        if abs(delta_down) >= 100:
            material_drift = True
            _add_drift_item(
                drift_items,
                label="Down payment drift",
                severity="warn",
                explanation="The required cash due at signing moved from the expected closing plan.",
                expected_value=_format_money(expected_down_payment),
                observed_value=_format_money(detected.down_payment),
                delta_value=_format_money(delta_down),
            )

    if vehicle_request.finance_mode == FinanceMode.CASH and (
        detected.monthly_payment is not None or detected.apr_percent is not None or detected.term_months is not None
    ):
        material_drift = True
        _add_drift_item(
            drift_items,
            label="Finance terms on cash deal",
            severity="block",
            explanation="The request is cash, but the closing paperwork introduces finance terms that should not be there.",
            observed_value=", ".join(
                value
                for value in [
                    _format_money(detected.monthly_payment),
                    _format_percent(detected.apr_percent),
                    _format_months(detected.term_months),
                ]
                if value
            ) or "Finance terms detected",
        )

    if quote_components.dealer_addons_total > 0:
        material_drift = True
        _add_drift_item(
            drift_items,
            label="Dealer add-ons present at close",
            severity="block" if quote_components.dealer_addons_total >= 500 else "warn",
            explanation="The closing paperwork still includes dealer-controlled add-ons that should be explicitly approved.",
            observed_value=_format_money(quote_components.dealer_addons_total),
        )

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

    detected_terms = {
        "total_due": detected.total_due,
        "monthly_payment": detected.monthly_payment,
        "apr_percent": detected.apr_percent,
        "term_months": detected.term_months,
        "down_payment": detected.down_payment,
        "trade_value": detected.trade_value,
        "payoff": detected.payoff,
        "parsed_clean_otd": cents_to_float(quote_financials.clean_otd_cents),
        "parsed_suspicious_fees_total": cents_to_float(quote_financials.suspicious_fees_cents),
    }

    return ClosingAuditComputation(
        detected_terms=detected_terms,
        drift_items=drift_items,
        summary=summary,
        recommended_action=recommended_action,
        material_drift=material_drift,
    )


def closing_audit_from_payload(payload: dict[str, Any]) -> ClosingAuditOut:
    return ClosingAuditOut.model_validate(payload)
