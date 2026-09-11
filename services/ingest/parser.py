import os
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Iterable

from packages.core.enums import FeeLineType
from packages.schemas.core import FeeLineOut, QuoteParseResult
from services.ai_runtime import model_for, responses_parse

MONEY_PATTERN = re.compile(r"\$?\s*([0-9]{1,3}(?:,[0-9]{3})*(?:\.\d{1,2})?|[0-9]+(?:\.\d{1,2})?)")
MONEY_WITH_DOLLAR_PATTERN = re.compile(r"\$\s*([0-9][0-9,]*(?:\.\d{1,2})?)")
OTD_PATTERN = re.compile(
    r"(?:out[\s-]?the[\s-]?door|clean\s+otd|\botd\b)[^$\d]{0,24}\$?\s*([0-9][0-9,]*(?:\.\d{1,2})?)",
    re.IGNORECASE,
)
INLINE_OTD_PATTERN = re.compile(
    r"\$?\s*([0-9][0-9,]*(?:\.\d{1,2})?)\s*(?:out[\s-]?the[\s-]?door|\botd\b)",
    re.IGNORECASE,
)
NET_AMOUNT_DUE_PATTERN = re.compile(
    r"\$?\s*([0-9][0-9,]*(?:\.\d{1,2})?)\s+(?:est(?:imated)?\.?\s*)?net\s+amount\s+due\s*\d*"
    r"|(?:est(?:imated)?\.?\s*)?net\s+amount\s+due\s*\d*(?:\s*[:=-])?\s+\$?\s*([0-9][0-9,]*(?:\.\d{1,2})?)",
    re.IGNORECASE,
)
PRICE_LABELS = (
    "vehicle price",
    "sale price",
    "selling price",
    "internet price",
    "purchase price",
)
MSRP_LABELS = ("base msrp", "total msrp", "msrp", "sticker price")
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
FINANCE_CONDITION_PATTERNS = (
    r"\bfinance(?:d|s|ing)?\b",
    r"\bdealer financing\b",
    r"\bwith approved credit\b",
    r"\bthrough (?:the )?dealer\b",
    r"\bif financed\b",
    r"\bfinance[- ]conditioned\b",
)
VIN_PATTERN = re.compile(r"\b([A-HJ-NPR-Z0-9]{17})\b", re.IGNORECASE)
VIN_LABEL_PATTERN = re.compile(r"\bvin\b[^A-Z0-9]{0,8}([A-HJ-NPR-Z0-9]{17})", re.IGNORECASE)
_MONTHS = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)"
_DATE_VALUE = (
    rf"\d{{4}}-\d{{2}}-\d{{2}}"
    rf"|\d{{1,2}}/\d{{1,2}}/\d{{2,4}}"
    rf"|{_MONTHS}[a-z]*\.?\s+\d{{1,2}}(?:st|nd|rd|th)?(?:,?\s*\d{{4}})?"
    rf"|\d{{1,2}}(?:st|nd|rd|th)?\s+{_MONTHS}[a-z]*\.?(?:,?\s*\d{{4}})?"
)
VALID_UNTIL_PATTERN = re.compile(
    rf"(?:valid\s+(?:through|until|thru)|good\s+(?:through|until|thru)|expires?\s+(?:on|by|at)|"
    rf"offer\s+(?:ends?|expires?|runs?\s+(?:through|until))|available\s+(?:through|until|thru)|"
    rf"price\s+valid\s+(?:through|until)|quote\s+valid\s+(?:through|until)|"
    rf"purchase\s+by|must\s+(?:be\s+)?(?:purchased|taken\s+delivery|signed)\s+by|no\s+later\s+than)"
    rf"\s*[:\-]?\s*({_DATE_VALUE})",
    re.IGNORECASE,
)
CONDITION_LINE_PATTERNS = (
    r"\bmust\s+(?:be\s+)?financ",
    r"\brequires?\s+(?:dealer\s+)?financ",
    r"\bdealer\s+financing\s+(?:required|only)\b",
    r"\bwith\s+approved\s+credit\b",
    r"\bfinance[- ]conditioned\b",
    r"\btrade[- ]?in\s+required\b",
    r"\brequires?\s+(?:a\s+)?trade\b",
    r"\bin[- ]stock\s+(?:unit|vehicle)s?\s+only\b",
    r"\bwhile\s+supplies\s+last\b",
    r"\b(?:military|loyalty|conquest|college\s+grad)\b",
    r"\bnot\s+all\s+buyers?\s+qualif",
    r"\bqualif(?:y|ies|ication)[a-z]*\s+(?:for|required)",
    r"\bdealer[- ]installed\b",
    r"\bcannot\s+be\s+combined\b",
    r"\bexcludes?\s+(?:other\s+)?offers?\b",
)
TRUTHY_ENV_VALUES = {"1", "true", "yes", "on"}
SEGMENT_START_LABELS = tuple(
    sorted(
        {
            *PRICE_LABELS,
            *DISCOUNT_LABELS,
            *INCENTIVE_LABELS,
            *DOC_LABELS,
            *TAX_LABELS,
            *REGISTRATION_LABELS,
            *ADDON_LABELS,
            "out the door",
            "otd",
        },
        key=len,
        reverse=True,
    )
)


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
    text = re.sub(r"\best\.\s+(?=net\s+amount\s+due)", "Est ", text, flags=re.IGNORECASE)
    chunks = re.split(r"[\n;]+", text)
    lines: list[str] = []
    for chunk in chunks:
        parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9$])", chunk.strip())
        for part in parts:
            dense_part = part.strip()
            if not dense_part:
                continue
            lines.extend(_split_dense_quote_segment(dense_part))
    return lines


def _starts_with_segment_label(text: str) -> bool:
    lowered = text.strip().lower()
    return any(lowered.startswith(label) for label in SEGMENT_START_LABELS)


def _split_dense_quote_segment(text: str) -> list[str]:
    matches = list(MONEY_PATTERN.finditer(text))
    if len(matches) <= 1:
        return [text]

    segments: list[str] = []
    cursor = 0

    for match in matches[:-1]:
        remainder = text[match.end() :]
        trimmed_remainder = remainder.lstrip()
        if not trimmed_remainder or not _starts_with_segment_label(trimmed_remainder):
            continue

        segment = text[cursor : match.end()].strip()
        if segment:
            segments.append(segment)
        cursor = len(text) - len(trimmed_remainder)

    tail = text[cursor:].strip()
    if tail:
        segments.append(tail)
    return segments or [text]


def _extract_amounts(text: str) -> list[float]:
    return [_parse_money(match.group(1)) for match in MONEY_PATTERN.finditer(text)]


def _first_contextual_amount(text: str, labels: Iterable[str]) -> float | None:
    lowered = text.lower()
    for label in labels:
        index = lowered.find(label)
        if index < 0:
            continue
        # Prefer the first amount that appears after the matched label so
        # single-line quotes do not treat model years or trim numbers as prices.
        window = text[index : index + 160]
        dollar_amounts = [_parse_money(match.group(1)) for match in MONEY_WITH_DOLLAR_PATTERN.finditer(window)]
        if dollar_amounts:
            return next((amount for amount in dollar_amounts if amount >= 100), dollar_amounts[0])
        amounts = _extract_amounts(window)
        if amounts:
            return next((amount for amount in amounts if amount >= 100), amounts[0])
        # Some dealers write the amount before the label, e.g. "$1,000 dealer discount".
        before_match = re.search(r"\$\s*([0-9][0-9,]*(?:\.\d{1,2})?)\s*$", text[max(0, index - 40) : index])
        if before_match:
            return _parse_money(before_match.group(1))
    return None


def _append_pattern_amounts(target: list[float], pattern: re.Pattern[str], text: str) -> None:
    for match in pattern.finditer(text):
        amount_text = next((group for group in match.groups() if group), None)
        if amount_text is None:
            continue
        amount = _parse_money(amount_text)
        if amount not in target:
            target.append(amount)


def _extract_explicit_otd_totals(text: str) -> list[float]:
    totals: list[float] = []
    for line in _normalize_lines(text):
        for pattern in (OTD_PATTERN, INLINE_OTD_PATTERN, NET_AMOUNT_DUE_PATTERN):
            _append_pattern_amounts(totals, pattern, line)
    return totals


def _is_suspicious_addon(label: str) -> bool:
    suspicious_keywords = ("protection", "nitrogen", "etch", "paint", "tint", "coating", "accessory bundle")
    lowered = label.lower()
    return any(keyword in lowered for keyword in suspicious_keywords)


def _dealer_addon_threshold() -> float:
    raw_value = os.getenv("OTDZEN_SUSPICIOUS_ADDON_THRESHOLD", "1000").strip()
    try:
        return max(float(raw_value), 0)
    except ValueError:
        return 1000


def _doc_fee_threshold() -> float:
    raw_value = os.getenv("OTDZEN_SUSPICIOUS_DOC_FEE_THRESHOLD", "500").strip()
    try:
        return max(float(raw_value), 0)
    except ValueError:
        return 500


def _is_finance_conditioned(line: str) -> bool:
    return any(re.search(pattern, line, flags=re.IGNORECASE) for pattern in FINANCE_CONDITION_PATTERNS)


def _is_mandatory_addon_line(line: str, *, suspicious: bool) -> bool:
    lowered = line.lower()
    if any(token in lowered for token in ("optional", "removable", "can remove", "not required")):
        return False
    if any(token in lowered for token in ("mandatory", "required", "require ")):
        return True
    return not suspicious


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


_VIN_TRANSLITERATION = {
    "A": 1, "B": 2, "C": 3, "D": 4, "E": 5, "F": 6, "G": 7, "H": 8,
    "J": 1, "K": 2, "L": 3, "M": 4, "N": 5, "P": 7, "R": 9,
    "S": 2, "T": 3, "U": 4, "V": 5, "W": 6, "X": 7, "Y": 8, "Z": 9,
    **{digit: int(digit) for digit in "0123456789"},
}
_VIN_WEIGHTS = (8, 7, 6, 5, 4, 3, 2, 10, 0, 9, 8, 7, 6, 5, 4, 3, 2)


def _vin_checksum_valid(candidate: str) -> bool:
    if len(candidate) != 17 or any(ch not in _VIN_TRANSLITERATION for ch in candidate):
        return False
    total = sum(_VIN_TRANSLITERATION[ch] * weight for ch, weight in zip(candidate, _VIN_WEIGHTS))
    expected = "X" if total % 11 == 10 else str(total % 11)
    return candidate[8] == expected


def _extract_vin(raw_text: str) -> str | None:
    labeled = VIN_LABEL_PATTERN.search(raw_text)
    if labeled:
        candidate = labeled.group(1).upper()
        if _vin_checksum_valid(candidate):
            return candidate
    # Unlabeled candidates must pass the VIN check digit — a bare 17-char
    # alphanumeric word (order numbers, confirmation codes) is not enough.
    for match in VIN_PATTERN.finditer(raw_text):
        candidate = match.group(1).upper()
        if _vin_checksum_valid(candidate):
            return candidate
    return None


def _normalize_validity_date(value: str) -> str | None:
    text = re.sub(r"(st|nd|rd|th)\b", "", value.strip(), flags=re.IGNORECASE)
    text = re.sub(r"\s+", " ", text).rstrip(".,;")
    for fmt in ("%Y-%m-%d", "%m/%d/%Y", "%m/%d/%y", "%B %d, %Y", "%B %d %Y", "%b %d, %Y", "%b %d %Y", "%b. %d, %Y", "%d %B %Y", "%d %b %Y", "%B %d", "%b %d"):
        try:
            parsed = datetime.strptime(text, fmt)
        except ValueError:
            continue
        if "%Y" not in fmt and "%y" not in fmt:
            parsed = parsed.replace(year=datetime.utcnow().year)
        return parsed.date().isoformat()
    return None


def _extract_valid_until(raw_text: str) -> str | None:
    match = VALID_UNTIL_PATTERN.search(raw_text)
    if not match:
        return None
    normalized = _normalize_validity_date(match.group(1))
    return normalized or match.group(1).strip()[:40]


def _extract_conditions(raw_text: str) -> list[str]:
    conditions: list[str] = []
    for line in _normalize_lines(raw_text):
        trimmed = line.strip()[:160]
        if not trimmed or trimmed in conditions:
            continue
        if any(re.search(pattern, line, flags=re.IGNORECASE) for pattern in CONDITION_LINE_PATTERNS):
            conditions.append(trimmed)
        if len(conditions) >= 6:
            break
    return conditions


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
        elif fee.type == FeeLineType.REBATE:
            continue
        elif fee.type == FeeLineType.FINANCE_CONDITION:
            continue
        else:
            totals.other_fees_total += fee.amount
    return totals


def _heuristic_parse_quote(raw_text: str) -> QuoteParseResult:
    lines = _normalize_lines(raw_text)
    fees: list[FeeLineOut] = []
    explicit_otd_totals: list[float] = []
    msrp: float | None = None
    vehicle_price: float | None = None
    dealer_discount = 0.0
    manufacturer_incentives = 0.0

    for line in lines:
        lowered = line.lower()

        for pattern in (OTD_PATTERN, INLINE_OTD_PATTERN, NET_AMOUNT_DUE_PATTERN):
            _append_pattern_amounts(explicit_otd_totals, pattern, line)

        if msrp is None:
            amount = _first_contextual_amount(line, MSRP_LABELS)
            if amount is not None:
                msrp = amount

        if vehicle_price is None:
            amount = _first_contextual_amount(line, PRICE_LABELS)
            if amount is not None:
                vehicle_price = amount

        amount = _first_contextual_amount(line, DISCOUNT_LABELS)
        if amount is not None:
            dealer_discount = max(dealer_discount, amount)

        amount = _first_contextual_amount(line, INCENTIVE_LABELS)
        if amount is not None:
            if _is_finance_conditioned(line):
                fees.append(
                    _build_fee(
                        FeeLineType.FINANCE_CONDITION,
                        line,
                        amount,
                        is_mandatory=False,
                        is_suspicious=True,
                    )
                )
                continue
            manufacturer_incentives = max(manufacturer_incentives, amount)
            fees.append(_build_fee(FeeLineType.REBATE, line, amount))
            continue

        amount = _first_contextual_amount(line, DOC_LABELS)
        if amount is not None:
            fees.append(_build_fee(FeeLineType.DOC, line, amount, is_suspicious=amount > _doc_fee_threshold()))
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
            is_suspicious = _is_suspicious_addon(line) or amount > _dealer_addon_threshold()
            fees.append(
                _build_fee(
                    FeeLineType.ADDON,
                    line,
                    amount,
                    is_mandatory=_is_mandatory_addon_line(line, suspicious=is_suspicious),
                    is_suspicious=is_suspicious,
                )
            )
            continue

        if "fee" in lowered:
            amounts = _extract_amounts(line)
            if amounts:
                fees.append(_build_fee(FeeLineType.OTHER, line, amounts[0]))

    if vehicle_price is None and msrp is not None:
        vehicle_price = msrp

    totals = summarize_quote_components(
        QuoteParseResult(
            comparable_score=0,
            parse_confidence=0,
            out_the_door_total=0,
            msrp=msrp,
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
    if explicit_otd_totals:
        completeness_score += 0.35
    elif computed_otd > 0:
        completeness_score += 0.15
    if totals.doc_fee or totals.tax or totals.registration:
        completeness_score += 0.2
    if fees:
        completeness_score += 0.1

    parse_confidence = round(min(completeness_score, 0.97), 2)
    comparable_score = round(min(1.0, completeness_score), 2)
    has_finance_condition = any(fee.type == FeeLineType.FINANCE_CONDITION for fee in fees)
    is_ambiguous = out_the_door_total <= 0 or not explicit_otd_totals or parse_confidence < 0.65 or has_finance_condition
    conditions = _extract_conditions(raw_text)
    for fee in fees:
        if fee.type == FeeLineType.FINANCE_CONDITION and fee.label not in conditions:
            conditions.append(fee.label[:160])

    return QuoteParseResult(
        comparable_score=comparable_score,
        parse_confidence=parse_confidence,
        out_the_door_total=round(out_the_door_total, 2),
        msrp=msrp,
        vehicle_price=vehicle_price,
        dealer_discount=round(dealer_discount, 2),
        manufacturer_incentives=round(manufacturer_incentives, 2),
        fees=fees,
        is_ambiguous=is_ambiguous,
        vin=_extract_vin(raw_text),
        valid_until=_extract_valid_until(raw_text),
        conditions=conditions,
    )


async def _llm_parse_quote(raw_text: str) -> QuoteParseResult | None:
    api_key = os.getenv("OPENAI_API_KEY")

    if not api_key or not llm_parser_enabled():
        return None

    from openai import AsyncOpenAI

    async with AsyncOpenAI(api_key=api_key, max_retries=0) as client:
        response = await responses_parse(
            client, "parser", model=llm_parser_model(),
            text_format=QuoteParseResult,
            input=[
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
    return response.output_parsed if response is not None else None


def _explicit_total_override(parsed: QuoteParseResult, raw_text: str) -> float | None:
    explicit_totals = [amount for amount in _extract_explicit_otd_totals(raw_text) if amount >= 10000]
    if not explicit_totals:
        return None

    explicit_total = max(explicit_totals)
    parsed_total = parsed.out_the_door_total or 0
    vehicle_price = parsed.vehicle_price or 0
    if parsed_total <= 0:
        return explicit_total
    if vehicle_price >= 10000 and parsed_total < vehicle_price * 0.7:
        return explicit_total
    if parsed_total < explicit_total * 0.5:
        return explicit_total
    return None


def _apply_quote_guardrails(parsed: QuoteParseResult, raw_text: str) -> QuoteParseResult:
    from services.ingest.conditions import offer_conditions, unresolved_condition_reasons

    conditions = offer_conditions(parsed.conditions + _extract_conditions(raw_text))
    explicit_total = _explicit_total_override(parsed, raw_text)
    updates = {"conditions": conditions}
    if explicit_total is not None:
        updates.update({
            "out_the_door_total": round(explicit_total, 2),
            "parse_confidence": max(parsed.parse_confidence, 0.85),
            "comparable_score": max(parsed.comparable_score, 0.85),
            "is_ambiguous": False,
        })
    if unresolved_condition_reasons(conditions):
        updates["is_ambiguous"] = True
    return parsed.model_copy(update=updates)


async def parse_quote_text(raw_text: str) -> QuoteParseResult:
    heuristic_result = _heuristic_parse_quote(raw_text)

    if not heuristic_result.is_ambiguous and heuristic_result.parse_confidence >= 0.8:
        return _apply_quote_guardrails(heuristic_result, raw_text)

    llm_result = await _llm_parse_quote(raw_text)
    if llm_result is not None:
        enrichment = {
            "vin": llm_result.vin or heuristic_result.vin,
            "valid_until": llm_result.valid_until or heuristic_result.valid_until,
            "conditions": llm_result.conditions or heuristic_result.conditions,
        }
        llm_result = llm_result.model_copy(update=enrichment)
    return _apply_quote_guardrails(llm_result or heuristic_result, raw_text)


def llm_parser_has_api_key() -> bool:
    return bool(os.getenv("OPENAI_API_KEY", "").strip())


def llm_parser_requested() -> bool:
    return os.getenv("OTDZEN_ENABLE_LLM_PARSER", "").strip().lower() in TRUTHY_ENV_VALUES


def llm_parser_enabled() -> bool:
    return llm_parser_requested() and llm_parser_has_api_key()


def llm_parser_model() -> str:
    return model_for("parser")
