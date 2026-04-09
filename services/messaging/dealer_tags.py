from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, Sequence

from packages.schemas.core import QuoteParseResult
from services.messaging.email_renderer import render_transactional_email
from services.messaging.models import EmailTemplateContent, RenderedTemplate
from services.messaging.templates import disclosure_footer


VIN_PATTERN = re.compile(r"\b[A-HJ-NPR-Z0-9]{17}\b")
STOCK_PATTERN = re.compile(r"\b(?:stock|stk)(?:\s*(?:number|#))?\s*[:#-]?\s*([A-Z0-9-]{3,})\b", re.IGNORECASE)
GENERIC_LOCAL_PARTS = {
    "sales",
    "internet",
    "info",
    "quotes",
    "crm",
    "contact",
    "dealersales",
    "autosales",
    "customerservice",
}
GENERIC_SALUTATIONS = {"team", "sales", "internet", "there", "friend", "buddy", "boss", "sir", "maam"}
SIGNATURE_NAME_PATTERN = re.compile(r"^[A-Z][a-z]+(?: [A-Z][a-z]+){1,2}$")


@dataclass(frozen=True)
class DealerTagDefinition:
    board_square: str
    tag_id: str
    email_applicability: str
    category: str
    auto_apply_threshold: float
    recommended_next_reply: str
    internal_action: str
    reply_priority: int = 50


@dataclass(frozen=True)
class DetectedDealerTag:
    tag_id: str
    confidence: float
    evidence_ref: str
    auto_applied: bool


DEALER_TAG_DEFINITIONS: dict[str, DealerTagDefinition] = {
    "process_delay_excuse": DealerTagDefinition(
        board_square="Computer is SLOW",
        tag_id="process_delay_excuse",
        email_applicability="primary",
        category="friction",
        auto_apply_threshold=0.75,
        recommended_next_reply=(
            "Understood. Please send the itemized out-the-door quote in plain email if your system is delayed. "
            "We only need: VIN or stock number, selling price, dealer-installed items, doc fee, taxes/registration, "
            "and total OTD."
        ),
        internal_action=(
            "Keep thread open, shorten follow-up SLA to 4 business hours, and do not treat any non-itemized promise "
            "as a comparable quote."
        ),
        reply_priority=55,
    ),
    "overfamiliar_tone": DealerTagDefinition(
        board_square="CALLS ME BOSS",
        tag_id="overfamiliar_tone",
        email_applicability="secondary",
        category="tone",
        auto_apply_threshold=0.75,
        recommended_next_reply=(
            "Thanks. Please send the written itemized OTD for stock/VIN [VIN_OR_STOCK], including any dealer-installed "
            "items and all fees, so we can compare it against other written offers."
        ),
        internal_action="Ignore tone; redirect the thread back to structured quote collection.",
        reply_priority=10,
    ),
    "dealer_no_response": DealerTagDefinition(
        board_square="Dealership DOESNT ANSWER",
        tag_id="dealer_no_response",
        email_applicability="primary",
        category="friction",
        auto_apply_threshold=0.85,
        recommended_next_reply=(
            "Following up on the itemized OTD request for [YEAR MAKE MODEL TRIM]. Please reply with VIN or stock number, "
            "selling price, dealer-installed items, doc fee, taxes/registration, and total OTD. If this unit is unavailable, "
            "send the closest comparable in writing."
        ),
        internal_action=(
            "Increase dealer friction score, schedule one follow-up, then reroute to internet sales/sales manager or mark "
            "dealer low-priority."
        ),
        reply_priority=40,
    ),
    "agent_detection_or_ai_redirect": DealerTagDefinition(
        board_square="We Talk to Willow (AI ANY)",
        tag_id="agent_detection_or_ai_redirect",
        email_applicability="primary",
        category="identity",
        auto_apply_threshold=0.75,
        recommended_next_reply=(
            "Yes-this thread is managed by an authorized automated purchase agent for a ready buyer. Please send the written "
            "itemized OTD for stock/VIN [VIN_OR_STOCK], including any dealer-installed products and total OTD."
        ),
        internal_action=(
            "Inject the approved disclosure snippet and continue unless the dealer refuses to work with authorized agents."
        ),
        reply_priority=72,
    ),
    "rep_unidentified": DealerTagDefinition(
        board_square="No Salesman Name??",
        tag_id="rep_unidentified",
        email_applicability="primary",
        category="quote_quality",
        auto_apply_threshold=0.75,
        recommended_next_reply=(
            "Thanks. For our records, please reply with your full name, dealership name, and direct contact information, "
            "and resend the fully itemized OTD for stock/VIN [VIN_OR_STOCK]."
        ),
        internal_action=(
            "Mark contact as unverified and reduce trust in any quote until a named rep/store identity is confirmed."
        ),
        reply_priority=45,
    ),
    "voice_only_heavy_breather": DealerTagDefinition(
        board_square="HEAVY BREATHER",
        tag_id="voice_only_heavy_breather",
        email_applicability="ignore_in_email_v1",
        category="voice_only",
        auto_apply_threshold=1.1,
        recommended_next_reply="No email-specific reply. Ignore this tag in v1 unless future voice channels are added.",
        internal_action="No-op in email-only release.",
        reply_priority=0,
    ),
    "come_in_to_negotiate": DealerTagDefinition(
        board_square="PRESENCE IS POWER YO!!",
        tag_id="come_in_to_negotiate",
        email_applicability="primary",
        category="channel_push",
        auto_apply_threshold=0.75,
        recommended_next_reply=(
            "We are comparing written offers before any in-person visit. Please send your best written itemized OTD for "
            "stock/VIN [VIN_OR_STOCK]. If your store requires a visit for any dealer-controlled discount, please state that "
            "condition in writing."
        ),
        internal_action="Flag as channel-push behavior; do not upgrade quote status unless a written itemized OTD is received.",
        reply_priority=80,
    ),
    "missing_stock_or_vin": DealerTagDefinition(
        board_square="Can't Find Stock Number",
        tag_id="missing_stock_or_vin",
        email_applicability="primary",
        category="quote_quality",
        auto_apply_threshold=0.80,
        recommended_next_reply=(
            "Please send the VIN or dealer stock number for the quoted unit. We only compare written offers tied to a specific "
            "vehicle or an explicitly comparable inbound unit."
        ),
        internal_action="Block comparability scoring until VIN/stock is captured.",
        reply_priority=90,
    ),
    "abrupt_refusal_or_thread_drop": DealerTagDefinition(
        board_square="Hung Up On (They Don't Like Me)",
        tag_id="abrupt_refusal_or_thread_drop",
        email_applicability="secondary",
        category="friction",
        auto_apply_threshold=0.80,
        recommended_next_reply=(
            "Understood. If you would like to stay in consideration, please send your final written itemized OTD for stock/VIN "
            "[VIN_OR_STOCK]. Otherwise we will proceed with other stores."
        ),
        internal_action="Mark as high-friction; attempt one final close-the-loop email, then de-prioritize.",
        reply_priority=20,
    ),
    "match_any_offer_claim": DealerTagDefinition(
        board_square="ILL MATCH ANY OFFER",
        tag_id="match_any_offer_claim",
        email_applicability="primary",
        category="anchoring",
        auto_apply_threshold=0.80,
        recommended_next_reply=(
            "Happy to compare written offers. Please send your own best written itemized OTD for stock/VIN [VIN_OR_STOCK]. "
            "We compare clean OTD only and do not treat verbal match claims as a quote."
        ),
        internal_action="Do not share competitor PDFs automatically; require the dealer to issue a written baseline first.",
        reply_priority=75,
    ),
    "test_drive_or_in_person_push": DealerTagDefinition(
        board_square="Touch The Car",
        tag_id="test_drive_or_in_person_push",
        email_applicability="primary",
        category="channel_push",
        auto_apply_threshold=0.75,
        recommended_next_reply=(
            "We may visit the lot after narrowing to the best written offer. Please send the itemized OTD for stock/VIN "
            "[VIN_OR_STOCK] so we can compare it fairly first."
        ),
        internal_action="Keep negotiation digital; no comparability without a written quote.",
        reply_priority=79,
    ),
    "best_and_final_claim": DealerTagDefinition(
        board_square="THIS IS MY BEST OFFER",
        tag_id="best_and_final_claim",
        email_applicability="primary",
        category="anchoring",
        auto_apply_threshold=0.80,
        recommended_next_reply=(
            "Thanks. Please confirm this is your final written itemized OTD for stock/VIN [VIN_OR_STOCK], including all "
            "dealer-installed items, doc fee, taxes/registration, and any conditions required to receive that number."
        ),
        internal_action="Treat as an anchor, not ground truth; keep comparing against verified written offers.",
        reply_priority=60,
    ),
    "free_space_noop": DealerTagDefinition(
        board_square="FREE",
        tag_id="free_space_noop",
        email_applicability="n_a",
        category="noop",
        auto_apply_threshold=1.1,
        recommended_next_reply="No reply. This tag exists only as a placeholder/sentinel in the taxonomy.",
        internal_action="No-op.",
        reply_priority=0,
    ),
    "losing_money_claim": DealerTagDefinition(
        board_square="Im Losing MONEY",
        tag_id="losing_money_claim",
        email_applicability="primary",
        category="anchoring",
        auto_apply_threshold=0.80,
        recommended_next_reply=(
            "Understood. We are comparing clean OTD only. Please confirm the fully itemized OTD in writing and identify any "
            "dealer-controlled charges that can be reduced or removed."
        ),
        internal_action="Do not argue margin claims; refocus on clean OTD and dealer-controlled fees.",
        reply_priority=59,
    ),
    "rep_metadata_mike": DealerTagDefinition(
        board_square="Salesman Named Mike",
        tag_id="rep_metadata_mike",
        email_applicability="secondary",
        category="metadata",
        auto_apply_threshold=1.0,
        recommended_next_reply="No special reply. Proceed with the standard quote/clarification logic.",
        internal_action="Store as rep metadata only; do not change strategy.",
        reply_priority=0,
    ),
    "out_of_state_screening": DealerTagDefinition(
        board_square="ARE YOU FROM NORTH CAROLINA",
        tag_id="out_of_state_screening",
        email_applicability="primary",
        category="qualification",
        auto_apply_threshold=0.75,
        recommended_next_reply=(
            "The buyer is ready to transact and register in [BUYER_STATE]. Please send the itemized OTD with any state-specific "
            "taxes, registration assumptions, and dealer-installed items clearly separated."
        ),
        internal_action="Store geography sensitivity; route tax/registration calculations using buyer ZIP/state.",
        reply_priority=52,
    ),
    "excessive_add_on_bundle": DealerTagDefinition(
        board_square="ADD ONS 5000 +",
        tag_id="excessive_add_on_bundle",
        email_applicability="primary",
        category="add_on_pressure",
        auto_apply_threshold=0.85,
        recommended_next_reply=(
            "We are not considering bundled dealer add-ons. Please resend a clean itemized OTD with each dealer-installed "
            "product listed separately and marked optional or mandatory. If you have a comparable unit without these products, "
            "send that OTD instead."
        ),
        internal_action="Flag quote as suspicious/non-comparable until add-ons are separated.",
        reply_priority=100,
    ),
    "serial_price_revision": DealerTagDefinition(
        board_square="Best Price (Just kidding I did better)",
        tag_id="serial_price_revision",
        email_applicability="primary",
        category="anchoring",
        auto_apply_threshold=0.80,
        recommended_next_reply=(
            "Thanks for the revision. Please confirm this new figure fully replaces the prior quote and includes all "
            "dealer-installed items, doc fee, taxes/registration, and total OTD for the same stock/VIN."
        ),
        internal_action="Lower trust in finality claims and keep negotiating if still outside target range.",
        reply_priority=62,
    ),
    "mandatory_add_on_package": DealerTagDefinition(
        board_square="MANDATORY ADD ONS 2500+",
        tag_id="mandatory_add_on_package",
        email_applicability="primary",
        category="add_on_pressure",
        auto_apply_threshold=0.85,
        recommended_next_reply=(
            "Please itemize each mandatory dealer-installed product and explain whether it is already installed on this "
            "stock/VIN [VIN_OR_STOCK]. If you have a comparable unit without mandatory products, send that clean itemized OTD "
            "instead."
        ),
        internal_action="Mark quote non-clean; show the mandatory-package warning in the leaderboard.",
        reply_priority=95,
    ),
    "closing_drift_detected": DealerTagDefinition(
        board_square="CLOSING DRIFT",
        tag_id="closing_drift_detected",
        email_applicability="secondary",
        category="friction",
        auto_apply_threshold=1.1,
        recommended_next_reply=(
            "The closing paperwork no longer matches the written offer. Please send corrected final paperwork or a revised written OTD that explains each changed term."
        ),
        internal_action="Lower dealer trust for future routing and require explicit buyer approval before signature.",
        reply_priority=0,
    ),
    "closing_add_on_insertion": DealerTagDefinition(
        board_square="CLOSING ADD ONS",
        tag_id="closing_add_on_insertion",
        email_applicability="secondary",
        category="add_on_pressure",
        auto_apply_threshold=1.1,
        recommended_next_reply=(
            "The closing paperwork introduced dealer-controlled products. Remove them or resend the final written OTD with each item separately approved."
        ),
        internal_action="Persist as a dealer truth signal and penalize the dealer in future routing/ranking.",
        reply_priority=0,
    ),
    "cash_buyer_finance_switch": DealerTagDefinition(
        board_square="CASH TO FINANCE SWITCH",
        tag_id="cash_buyer_finance_switch",
        email_applicability="secondary",
        category="qualification",
        auto_apply_threshold=1.1,
        recommended_next_reply=(
            "This request is cash. Remove finance terms from the closing paperwork or explain the change in writing before the buyer signs anything."
        ),
        internal_action="Persist as a truth signal and require contract approval review before closing.",
        reply_priority=0,
    ),
    "blind_transfer_or_wrong_owner": DealerTagDefinition(
        board_square="Blind TRANSFER",
        tag_id="blind_transfer_or_wrong_owner",
        email_applicability="primary",
        category="routing",
        auto_apply_threshold=0.75,
        recommended_next_reply=(
            "Please route this thread to the internet sales manager or the person authorized to send a written itemized OTD "
            "for stock/VIN [VIN_OR_STOCK]. We only need the written breakdown to keep your store in consideration."
        ),
        internal_action="Escalate routing target and preserve thread history so the next rep has context.",
        reply_priority=78,
    ),
    "industry_norm_justification": DealerTagDefinition(
        board_square="All DEALERS DO THIS",
        tag_id="industry_norm_justification",
        email_applicability="primary",
        category="justification",
        auto_apply_threshold=0.75,
        recommended_next_reply=(
            "Understood. We are comparing written clean OTD offers across stores. Please confirm your full itemized OTD and "
            "identify which line items are dealer-controlled versus tax, title, or registration."
        ),
        internal_action="Do not debate industry norms; force line-item comparability.",
        reply_priority=58,
    ),
    "humor_not_working": DealerTagDefinition(
        board_square="Doesn't Laugh at My Jokes",
        tag_id="humor_not_working",
        email_applicability="secondary",
        category="tone",
        auto_apply_threshold=1.1,
        recommended_next_reply="Drop humor and return to concise professional quote requests.",
        internal_action="Switch tone to neutral and short; no pricing-strategy change.",
        reply_priority=0,
    ),
    "voice_only_noisy_background": DealerTagDefinition(
        board_square="NOISY BACKGROUND",
        tag_id="voice_only_noisy_background",
        email_applicability="ignore_in_email_v1",
        category="voice_only",
        auto_apply_threshold=1.1,
        recommended_next_reply="No email-specific reply. Ignore in v1.",
        internal_action="No-op in email-only release.",
        reply_priority=0,
    ),
    "agent_recognized_by_dealer": DealerTagDefinition(
        board_square="RECOGNIZE TOMI",
        tag_id="agent_recognized_by_dealer",
        email_applicability="primary",
        category="identity",
        auto_apply_threshold=0.75,
        recommended_next_reply=(
            "Correct-this thread is being handled by an authorized automated purchase agent for a ready buyer. Please send "
            "your clean written itemized OTD for stock/VIN [VIN_OR_STOCK]."
        ),
        internal_action="Use disclosure-safe identity posture and monitor for refusal-to-deal patterns.",
        reply_priority=71,
    ),
    "wrong_name_or_identity_mismatch": DealerTagDefinition(
        board_square="Calls me Matthews",
        tag_id="wrong_name_or_identity_mismatch",
        email_applicability="primary",
        category="identity",
        auto_apply_threshold=0.80,
        recommended_next_reply=(
            "To avoid confusion, please address this thread to OTDZEN Buyer Operations and keep the quote tied only to "
            "stock/VIN [VIN_OR_STOCK]. Please resend the itemized OTD for the correct deal record."
        ),
        internal_action="Flag possible CRM contamination and reduce trust in any attached quote until reissued correctly.",
        reply_priority=57,
    ),
}


def dealer_tag_definition(tag_id: str) -> DealerTagDefinition | None:
    return DEALER_TAG_DEFINITIONS.get(tag_id)


def should_auto_apply(tag_id: str, confidence: float) -> bool:
    definition = dealer_tag_definition(tag_id)
    return bool(definition and confidence >= definition.auto_apply_threshold)


def should_drive_reply(tag: DetectedDealerTag) -> bool:
    definition = dealer_tag_definition(tag.tag_id)
    if definition is None:
        return False
    if definition.email_applicability != "primary":
        return False
    if definition.category in {"metadata", "tone", "voice_only", "noop"}:
        return False
    return tag.auto_applied


def pick_reply_driving_tag(tags: Sequence[DetectedDealerTag]) -> DetectedDealerTag | None:
    driving_tags = [tag for tag in tags if should_drive_reply(tag)]
    if not driving_tags:
        return None
    return sorted(
        driving_tags,
        key=lambda tag: (
            dealer_tag_definition(tag.tag_id).reply_priority if dealer_tag_definition(tag.tag_id) else 0,
            tag.confidence,
            tag.tag_id,
        ),
        reverse=True,
    )[0]


def detect_dealer_tags(
    raw_text: str,
    *,
    subject: str | None = None,
    from_address: str | None = None,
    parsed_quote: QuoteParseResult | None = None,
    prior_quote_totals: Sequence[float] = (),
    prior_conversation_tags: Iterable[str] = (),
    buyer_names: Sequence[str] = (),
) -> list[DetectedDealerTag]:
    combined_text = "\n\n".join(part.strip() for part in [subject or "", raw_text or ""] if part and part.strip())
    lowered = combined_text.lower()
    detected: dict[str, DetectedDealerTag] = {}
    prior_tags = {tag.strip() for tag in prior_conversation_tags if tag}

    def add(tag_id: str, confidence: float, evidence_ref: str) -> None:
        if confidence < 0.55:
            return
        previous = detected.get(tag_id)
        candidate = DetectedDealerTag(
            tag_id=tag_id,
            confidence=round(confidence, 2),
            evidence_ref=evidence_ref[:255],
            auto_applied=should_auto_apply(tag_id, confidence),
        )
        if previous is None or candidate.confidence > previous.confidence:
            detected[tag_id] = candidate

    def contains_any(phrases: Sequence[str]) -> str | None:
        for phrase in phrases:
            if phrase in lowered:
                return phrase
        return None

    def contains_combo(phrase_groups: Sequence[Sequence[str]]) -> str | None:
        for group in phrase_groups:
            if all(term in lowered for term in group):
                return " + ".join(group)
        return None

    if phrase := contains_any(
        (
            "system is slow",
            "computer is slow",
            "system is down",
            "computer is down",
            "dms is down",
            "desk is down",
            "waiting on manager",
            "waiting on my manager",
            "can't generate the quote",
            "cannot generate the quote",
        )
    ):
        add("process_delay_excuse", 0.9, phrase)

    if phrase := contains_any((" boss", "buddy", "brother", "my friend")):
        add("overfamiliar_tone", 0.8, phrase.strip())

    if phrase := contains_any(
        (
            "real buyer",
            "actual buyer",
            "real customer",
            "actual customer",
            "real person",
            "real human",
            "human buyer",
            "is this ai",
            "are you ai",
            "just ai",
            "just an ai",
            "is this a bot",
            "are you a bot",
            "is this automated",
            "are you automated",
        )
    ):
        add("agent_detection_or_ai_redirect", 0.97, phrase)

    ai_match = re.search(r"\b(bot|automated|automation|ai|willow)\b", lowered)
    if ai_match and "otdzen buying desk" not in lowered:
        add("agent_detection_or_ai_redirect", 0.88, ai_match.group(1))

    if phrase := contains_any(
        (
            "come in",
            "come on in",
            "visit the showroom",
            "visit the store",
            "visit us",
            "be here in person",
            "be present",
            "presence matters",
        )
    ):
        add("come_in_to_negotiate", 0.93, phrase)

    if phrase := contains_any(
        (
            "test drive",
            "see the car first",
            "touch the car",
            "look at the car first",
            "drive it first",
        )
    ):
        add("test_drive_or_in_person_push", 0.92, phrase)

    if phrase := contains_any(("match any offer", "beat any offer", "match or beat", "competitor proof", "send your offer")):
        add("match_any_offer_claim", 0.94, phrase)

    if phrase := contains_any(("best and final", "best offer", "final offer", "rock bottom", "non-negotiable")):
        add("best_and_final_claim", 0.93, phrase)

    if phrase := contains_any(("losing money", "under invoice", "at cost", "below cost", "can't go lower")):
        add("losing_money_claim", 0.92, phrase)

    if phrase := contains_any(("are you local", "in state", "out of state", "registering in", "north carolina")):
        add("out_of_state_screening", 0.9, phrase)

    if phrase := contains_any(
        (
            "all dealers do this",
            "every dealer does this",
            "standard practice",
            "everyone adds this",
            "all stores add",
        )
    ):
        add("industry_norm_justification", 0.9, phrase)

    if phrase := contains_any(("we know who this is", "recognize tomi", "recognize otdzen", "worked with otdzen")):
        add("agent_recognized_by_dealer", 0.9, phrase)

    if phrase := contains_any(("stop emailing", "do not contact", "unsubscribe", "not interested", "we will pass")):
        add("abrupt_refusal_or_thread_drop", 0.85, phrase)

    if phrase := contains_any(
        (
            "looping in",
            "forwarded message",
            "reach out to",
            "talk to my manager",
            "speak with my manager",
            "contact john",
            "contact mike",
            "another department",
        )
    ):
        add("blind_transfer_or_wrong_owner", 0.88, phrase)

    if phrase := contains_any(("mandatory", "non-removable", "pre-installed", "already installed", "package is required")):
        if contains_any(("nitrogen", "vin etch", "etch", "tint", "protection", "package", "paint protection")):
            add("mandatory_add_on_package", 0.82, phrase)

    local_part = _local_part(from_address)
    if local_part and re.search(r"\bmike\b", local_part):
        add("rep_metadata_mike", 1.0, local_part)

    if _looks_like_generic_mailbox(local_part) and not _has_named_signature(combined_text):
        add("rep_unidentified", 0.92, from_address or "generic mailbox")

    salutation_name = _extract_salutation_name(combined_text)
    accepted_names = {token.lower() for name in buyer_names for token in name.split() if token}
    accepted_names.update({"otdzen", "buyer", "operations"})
    if salutation_name and salutation_name not in accepted_names and salutation_name not in GENERIC_SALUTATIONS:
        add("wrong_name_or_identity_mismatch", 0.92, f"salutation:{salutation_name}")

    if VIN_PATTERN.search(combined_text) is None and STOCK_PATTERN.search(combined_text) is None:
        if contains_combo((("can't", "find", "stock"), ("cannot", "find", "stock"), ("can't", "find", "vin"))):
            add("missing_stock_or_vin", 0.95, "dealer could not identify VIN/stock")
        elif parsed_quote is not None and parsed_quote.out_the_door_total > 0:
            add("missing_stock_or_vin", 0.8, "quote omitted VIN/stock reference")

    addon_total = sum(fee.amount for fee in parsed_quote.fees if fee.type.value == "addon") if parsed_quote else 0.0
    if addon_total >= 5000:
        add("excessive_add_on_bundle", 0.97, f"dealer_addons_total={addon_total:,.2f}")
    if addon_total >= 2500 and contains_any(("mandatory", "required", "already installed", "package")):
        add("mandatory_add_on_package", 0.97, f"mandatory_addons_total={addon_total:,.2f}")

    current_otd = parsed_quote.out_the_door_total if parsed_quote else 0.0
    if current_otd > 0:
        prior_higher_quotes = [total for total in prior_quote_totals if total and total > current_otd]
        if prior_higher_quotes:
            if "best_and_final_claim" in prior_tags:
                add("serial_price_revision", 0.95, f"prior_quote={max(prior_higher_quotes):,.2f}")
            elif contains_any(("revised", "updated", "new number", "lowered", "improved", "did better")):
                add("serial_price_revision", 0.82, f"prior_quote={max(prior_higher_quotes):,.2f}")

    sorted_tags = sorted(
        detected.values(),
        key=lambda tag: (
            dealer_tag_definition(tag.tag_id).reply_priority if dealer_tag_definition(tag.tag_id) else 0,
            tag.confidence,
            tag.tag_id,
        ),
        reverse=True,
    )
    return sorted_tags


def render_dealer_tag_follow_up(
    tag_id: str,
    *,
    request_label: str,
    buyer_state: str | None,
    raw_text: str,
    thread_subject: str | None = None,
) -> RenderedTemplate:
    definition = dealer_tag_definition(tag_id)
    if definition is None:
        raise ValueError(f"Unknown dealer tag: {tag_id}")

    unit_reference = _extract_unit_reference(raw_text) or "the quoted unit"
    reply_text = (
        definition.recommended_next_reply
        .replace("[VIN_OR_STOCK]", unit_reference)
        .replace("[YEAR MAKE MODEL TRIM]", request_label)
        .replace("[BUYER_STATE]", buyer_state or "the buyer's registration state")
    )
    template_name = (
        "dealer_quote_request_followup"
        if definition.category in {"quote_quality", "routing", "add_on_pressure", "friction"}
        else "dealer_negotiation_reply"
    )
    content = EmailTemplateContent(
        template_name=template_name,
        subject=thread_subject or f"OTD request: {request_label}",
        preview=f"Follow-up reply for {request_label}.",
        greeting="Hello,",
        intro_lines=(reply_text,),
        closing_lines=("Thank you for the update.",),
        disclosure_text=disclosure_footer(),
        chrome_variant="reply",
    )
    return render_transactional_email(content)


def _extract_unit_reference(raw_text: str) -> str | None:
    vin_match = VIN_PATTERN.search(raw_text)
    if vin_match:
        return f"VIN {vin_match.group(0)}"

    stock_match = STOCK_PATTERN.search(raw_text)
    if stock_match:
        return f"stock {stock_match.group(1)}"
    return None


def _has_named_signature(raw_text: str) -> bool:
    lines = [line.strip() for line in raw_text.splitlines() if line.strip()]
    for line in lines[-6:]:
        if SIGNATURE_NAME_PATTERN.match(line):
            return True
    return False


def _extract_salutation_name(raw_text: str) -> str | None:
    for line in raw_text.splitlines()[:4]:
        match = re.match(r"^\s*(?:hi|hello|hey)\s+([A-Za-z]+)\b", line.strip(), re.IGNORECASE)
        if match:
            return match.group(1).lower()
    return None


def _local_part(from_address: str | None) -> str:
    if not from_address or "@" not in from_address:
        return ""
    local_part = from_address.split("@", 1)[0].lower()
    return re.sub(r"[^a-z0-9]+", " ", local_part)


def _looks_like_generic_mailbox(local_part: str) -> bool:
    if not local_part:
        return False
    tokens = {token for token in local_part.split() if token}
    return bool(tokens & GENERIC_LOCAL_PARTS)
