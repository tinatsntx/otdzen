"""Keep dealer-stated terms separate from verified, unconditional quote economics."""
from __future__ import annotations

import re


def offer_conditions(raw: object) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, list) or any(not isinstance(item, str) for item in raw):
        return ["Offer conditions could not be read; clarification required."]
    return list(dict.fromkeys(item.strip() for item in raw if item.strip()))


def unresolved_condition_reasons(conditions: list[str]) -> list[str]:
    reasons = set()
    for condition in conditions:
        # These availability notices do not change the stated price. Preserve
        # them in reports; they do not establish that inventory is still available.
        if re.fullmatch(r"(?:while supplies last|in[- ]stock (?:units?|vehicles?) only)[.!]?", condition, re.I):
            continue
        if re.search(r"financ|credit", condition, re.I):
            reasons.add("conditional_financing_unconfirmed")
        elif re.search(r"trade", condition, re.I):
            reasons.add("conditional_trade_unconfirmed")
        elif re.search(r"rebate|incentive|military|loyalty|conquest|grad|qualif|combined|offers?", condition, re.I):
            reasons.add("conditional_incentives_unconfirmed")
        else:
            # A condition from a model or future extractor is not proof that
            # the buyer qualifies, even if its category is not recognized yet.
            reasons.add("offer_conditions_unconfirmed")
    return sorted(reasons)
