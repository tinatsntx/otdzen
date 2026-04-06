import os
import re
from dataclasses import dataclass
from typing import Iterable

from packages.core.enums import FeeLineType
from packages.schemas.core import FeeLineOut, QuoteParseResult

MONEY_PATTERN = re.compile(r"\$?\s*([0-9]{1,3}(?:,[0-9]{3})*(?:\.\d{1,2})?|[0-9]+(?:\.\d{1,2})?)")
OTD_PATTERN = re.compile(
    r"(?:out[\s-]?the[\s-]?door|clean\s+otd|\botd\b)[^$\d]{0,24}\$?\s*([0-9][0-9,]*(?:\.\d{1,2})?)",
    re.IGNORECASE,
)
INLINE_OTD_PATTERN = re.compile(
    r"\$?\s*([0-9][0-9,]*(?:\.\d{1,2})?)\s*(?:out[\s-]?the[\s-]?door|\botd\b)",
    re.IGNORECASE,
)
PRICE_LABELS = (
    "vehicle price",
    "sale price",
    "selling price",
    "internet price",
    "purchase price",
    "msrp",
)
DISCOUNT_LABELS = ("dealer discount", "discount", "markdown")
INCENTIVE_LABELS = ("rebate", "incentive", "bonus cash")
DOC_LABELS = ("doc fee", "documentation fee", "dealer fee")
TAX_LABELS = ("tax", "sales tax", "state tax")
REGISTRATION_LABELS = ("registration", "title", "license", "reg ", "reg is", "reg:")
ADDON_LABELS = (
    "package",
    "protection",
    "nitrogen",
    "accessory",
    "accessories",
    "dealer add-on",
    "dealer addon",
    "paint",
    "tint",
    "etch",
    "film",
    "coating",
)
TRUTHY_ENV_VALUES = {"1", "true", "yes", "on"}


@dataclass
class QuoteTotals:
    dealer_addons_total: float = 0
    doc_fee: float = 0
    tax: float = 0
    registration: float = 0
    other_fees_total: float = 0


def _parse_money(value: str) -> float:
    return float(value.replace(",", "").strip())


def _normalize_lines(raw_text: str) -> list[str]:
    text = raw_text.replace("\r", "\n")
    chunks = re.split(r"[\n;]+", text)
    lines: list[str] = []
    for chunk in chunks:
        parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9$])", chunk.strip())
        lines.extend(part.strip() for part in parts if part.strip())
    return lines


def _extract_amounts(text: str) -> list[float]:
    return [_parse_money(match.group(1)) for match in MONEY_PATTERN.finditer(text)]


def _first_contextual_amount(text: str, labels: Iterable[str]) -> float | None:
    lowered = text.lower()
    if not any(label in lowered for label in labels):
        return None

    amounts = _extract_amounts(text)
    return amounts[0] if amounts else None


def _is_suspicious_addon(label: str) -> bool:
    suspicious_keywords = ("protection", "nitrogen", "etch", "paint", "tint", "coating")
    lowered = label.lower()
    return any(keyword in lowered for keyword in suspicious_keywords)


def _build_fee(
    line_type: FeeLineType,
    label: str,
    amount: float,
    *,
    is_mandatory: bool = True,
    is_suspicious: bool = False,
) -> FeeLineOut:
    return FeeLineOut(
        type=line_type,
        label=label,
        amount=amount,
        is_mandatory=is_mandatory,
        is_suspicious=is_suspicious,
    )


def summarize_quote_components(parsed_quote: QuoteParseResult) -> QuoteTotals:
    totals = QuoteTotals()
    for fee in parsed_quote.fees:
        if fee.type == FeeLineType.ADDON:
            totals.dealer_addons_total += fee.amount
        elif fee.type == FeeLineType.DOC:
            totals.doc_fee += fee.amount
        elif fee.type == FeeLineType.TAX:
            totals.tax += fee.amount
        elif fee.type == FeeLineType.REGISTRATION:
            totals.registration += fee.amount
        else:
            totals.other_fees_total += fee.amount
    return totals


def _heuristic_parse_quote(raw_text: str) -> QuoteParseResult:
    lines = _normalize_lines(raw_text)
    fees: list[FeeLineOut] = []
    explicit_otd_totals: list[float] = []
    vehicle_price: float | None = None
    dealer_discount = 0.0
    manufacturer_incentives = 0.0

    for line in lines:
        lowered = line.lower()

        for pattern in (OTD_PATTERN, INLINE_OTD_PATTERN):
            for match in pattern.finditer(line):
                explicit_otd_totals.append(_parse_money(match.group(1)))

        if vehicle_price is None:
            amount = _first_contextual_amount(line, PRICE_LABELS)
            if amount is not None:
                vehicle_price = amount

        amount = _first_contextual_amount(line, DISCOUNT_LABELS)
        if amount is not None:
            dealer_discount = max(dealer_discount, amount)

        amount = _first_contextual_amount(line, INCENTIVE_LABELS)
        if amount is not None:
            manufacturer_incentives = max(manufacturer_incentives, amount)
            fees.append(_build_fee(FeeLineType.REBATE, line, amount))
            continue

        amount = _first_contextual_amount(line, DOC_LABELS)
        if amount is not None:
            fees.append(_build_fee(FeeLineType.DOC, line, amount))
            continue

        amount = _first_contextual_amount(line, TAX_LABELS)
        if amount is not None:
            fees.append(_build_fee(FeeLineType.TAX, line, amount))
            continue

        amount = _first_contextual_amount(line, REGISTRATION_LABELS)
        if amount is not None:
            fees.append(_build_fee(FeeLineType.REGISTRATION, line, amount))
            continue

        amount = _first_contextual_amount(line, ADDON_LABELS)
        if amount is not None:
            is_suspicious = _is_suspicious_addon(line)
            fees.append(
                _build_fee(
                    FeeLineType.ADDON,
                    line,
                    amount,
                    is_mandatory=not is_suspicious,
                    is_suspicious=is_suspicious,
                )
            )
            continue

        if "fee" in lowered:
            amounts = _extract_amounts(line)
            if amounts:
                fees.append(_build_fee(FeeLineType.OTHER, line, amounts[0]))

    totals = summarize_quote_components(
        QuoteParseResult(
            comparable_score=0,
            parse_confidence=0,
            out_the_door_total=0,
            vehicle_price=vehicle_price,
            dealer_discount=dealer_discount,
            manufacturer_incentives=manufacturer_incentives,
            fees=fees,
            is_ambiguous=False,
        )
    )

    computed_otd = (
        (vehicle_price or 0)
        - dealer_discount
        - manufacturer_incentives
        + totals.dealer_addons_total
        + totals.doc_fee
        + totals.tax
        + totals.registration
        + totals.other_fees_total
    )
    out_the_door_total = max(explicit_otd_totals) if explicit_otd_totals else computed_otd

    completeness_score = 0.0
    if vehicle_price is not None:
        completeness_score += 0.35
    if explicit_otd_totals or computed_otd > 0:
        completeness_score += 0.35
    if totals.doc_fee or totals.tax or totals.registration:
        completeness_score += 0.2
    if fees:
        completeness_score += 0.1

    parse_confidence = round(min(completeness_score, 0.97), 2)
    comparable_score = round(min(1.0, completeness_score), 2)
    is_ambiguous = out_the_door_total <= 0 or parse_confidence < 0.65

    return QuoteParseResult(
        comparable_score=comparable_score,
        parse_confidence=parse_confidence,
        out_the_door_total=round(out_the_door_total, 2),
        vehicle_price=vehicle_price,
        dealer_discount=round(dealer_discount, 2),
        manufacturer_incentives=round(manufacturer_incentives, 2),
        fees=fees,
        is_ambiguous=is_ambiguous,
    )


async def _llm_parse_quote(raw_text: str) -> QuoteParseResult | None:
    api_key = os.getenv("OPENAI_API_KEY")

    if not api_key or not llm_parser_enabled():
        return None

    import instructor
    from openai import AsyncOpenAI

    client = instructor.from_openai(AsyncOpenAI(api_key=api_key))

    return await client.chat.completions.create(
        model=llm_parser_model(),
        response_model=QuoteParseResult,
        messages=[
            {
                "role": "system",
                "content": (
                    "You extract clean out-the-door quote structures from dealer messages. "
                    "Return normalized fee lines, total OTD, confidence, vehicle price, discounts, and incentives."
                ),
            },
            {"role": "user", "content": raw_text},
        ],
    )


async def parse_quote_text(raw_text: str) -> QuoteParseResult:
    heuristic_result = _heuristic_parse_quote(raw_text)

    if not heuristic_result.is_ambiguous and heuristic_result.parse_confidence >= 0.8:
        return heuristic_result

    llm_result = await _llm_parse_quote(raw_text)
    return llm_result or heuristic_result


def llm_parser_has_api_key() -> bool:
    return bool(os.getenv("OPENAI_API_KEY", "").strip())


def llm_parser_requested() -> bool:
    return os.getenv("OTDZEN_ENABLE_LLM_PARSER", "").strip().lower() in TRUTHY_ENV_VALUES


def llm_parser_enabled() -> bool:
    return llm_parser_requested() and llm_parser_has_api_key()


def llm_parser_model() -> str:
    return os.getenv("OTDZEN_PARSER_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"
