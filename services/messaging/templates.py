from __future__ import annotations

import os

from packages.db.models import InventoryUnit, VehicleRequest
from services.messaging.email_renderer import render_transactional_email
from services.messaging.models import DEFAULT_TEMPLATE_VERSION, EmailField, EmailTemplateContent, RenderedTemplate


OUTBOUND_TEMPLATE_VERSION = DEFAULT_TEMPLATE_VERSION

DISCLOSURE_FOOTER = (
    "This message was sent by OTDZEN Buying Desk, an authorized automated vehicle purchase agent. "
    "Buyer approval is required before any deposit, credit, contract, identity, or payment step."
)


def disclosure_footer() -> str:
    return DISCLOSURE_FOOTER


def disclosure_present(body_text: str | None) -> bool:
    normalized = (body_text or "").lower()
    return (
        "otdzen buying desk" in normalized
        or "otdzen ai buyer agent" in normalized
        or "authorized automated vehicle purchase agent" in normalized
        or "authorized automated purchase agent" in normalized
        or "otdzen, an automated purchase assistant" in normalized
        or "otdzen is an automated purchase assistant" in normalized
    )


def ensure_disclosure(body_text: str | None) -> str:
    normalized = (body_text or "").strip()
    if disclosure_present(normalized):
        return normalized
    if not normalized:
        return DISCLOSURE_FOOTER
    return f"{normalized}\n\n---\n{DISCLOSURE_FOOTER}"


def dealer_sms_opt_in_number() -> str | None:
    raw_number = (
        os.getenv("OTDZEN_DEALER_SMS_OPT_IN_NUMBER", "").strip()
        or os.getenv("TWILIO_PHONE_NUMBER", "").strip()
        or os.getenv("TWILIO_MASKED_NUMBER_POOL", "").split(",")[0].strip()
    )
    if not raw_number:
        return None

    digits = "".join(character for character in raw_number if character.isdigit())
    if len(digits) == 10:
        digits = f"1{digits}"
    if len(digits) == 11 and digits.startswith("1"):
        return f"+{digits[0]} {digits[1:4]} {digits[4:7]} {digits[7:]}"
    return raw_number


def dealer_sms_opt_in_instruction() -> str | None:
    number = dealer_sms_opt_in_number()
    if not number:
        return None
    return (
        f"If text is easier, please have the salesperson text QUOTE to {number}. "
        "That opens a request-specific OTDZEN SMS dialogue for this quote; they can reply STOP anytime."
    )


def render_initial_quote_request(
    request: VehicleRequest,
    *,
    inventory_unit: InventoryUnit | None = None,
) -> RenderedTemplate:
    request_label = _request_label(request)
    subject = f"OTD request: {request.year_range} {request.make} {request.model}"
    if inventory_unit is not None and inventory_unit.vin:
        subject = f"{subject} VIN {inventory_unit.vin}"

    summary_fields = [
        EmailField(label="Vehicle", value=_inventory_label(request, inventory_unit)),
        EmailField(label="Buyer mode", value=_finance_mode_label(request)),
        EmailField(label="MSRP ceiling", value=_money_label(request.msrp_cap)),
    ]
    if request.drivetrain:
        summary_fields.append(EmailField(label="Drivetrain", value=request.drivetrain))
    search_area = _search_area_label(request)
    if search_area:
        summary_fields.append(EmailField(label="Search area", value=search_area))
    summary_fields.append(EmailField(label="Requested by", value="OTDZEN Buying Desk"))

    detail_items = [
        *_request_preference_items(request),
        *_inventory_context_items(inventory_unit),
        "Vehicle selling price",
        "VIN or stock number if it is not already listed",
        "Doc fee, tax, registration, and any other mandatory fees",
        "Dealer-installed products, accessories, or conditions tied to the quoted price",
    ]
    action_lines = [
        "If any discount depends on financing, trade, lease structure, or another condition, please call that out clearly in writing.",
        dealer_sms_opt_in_instruction(),
    ]
    content = EmailTemplateContent(
        template_name="dealer_quote_request_initial",
        subject=subject,
        preview=f"Itemized OTD quote request for {request_label}.",
        greeting="Hello Internet Sales Team,",
        intro_lines=(
            f"OTDZEN is requesting your best written itemized out-the-door quote for {request_label}.",
            "We are comparing clean written offers and keeping the process on email for accuracy and auditability.",
        ),
        summary_title="Request summary",
        summary_fields=tuple(summary_fields),
        detail_title="Buyer requirements and quote checklist",
        detail_items=tuple(detail_items),
        action_text=" ".join(line for line in action_lines if line),
        closing_lines=("Thank you for the help on this request.",),
        disclosure_text=disclosure_footer(),
        chrome_variant="initial",
    )
    return render_transactional_email(content)


def render_contact_discovery_request(request: VehicleRequest) -> RenderedTemplate:
    request_label = _request_label(request)
    intro_lines = [
        f"OTDZEN is an automated purchase assistant authorized by a buyer interested in {request_label}.",
        "We prefer a clean written record for the client. If email is best, please share the direct sales or internet department email for the itemized out-the-door quote request.",
        "If you can help in chat right now, please send the stock or VIN, MSRP if available, selling price, dealer-installed items, fees, total out-the-door, and your direct email or extension.",
        dealer_sms_opt_in_instruction(),
    ]
    content = EmailTemplateContent(
        template_name="dealer_contact_discovery_handoff",
        subject=f"Contact discovery: {request.year_range} {request.make} {request.model}",
        preview=f"Contact discovery handoff for {request_label}.",
        greeting="Hello,",
        intro_lines=tuple(line for line in intro_lines if line),
        closing_lines=("Thank you for the direction.",),
        disclosure_text=disclosure_footer(),
        chrome_variant="reply",
    )
    rendered = render_transactional_email(content)
    return RenderedTemplate(
        template_name=rendered.template_name,
        subject=rendered.subject,
        body_text=rendered.body_text,
        body_html=rendered.body_html,
        template_version="webchat-contact-discovery-v2",
        render_metadata={
            **rendered.render_metadata,
            "template_version": "webchat-contact-discovery-v2",
        },
    )


def render_sms_contact_request(
    request: VehicleRequest,
    *,
    inventory_unit: InventoryUnit | None = None,
) -> RenderedTemplate:
    request_label = _inventory_label(request, inventory_unit)
    body_lines = [
        f"Thanks for opting in to OTDZEN texts for this quote request about {request_label}.",
        "Please reply with the best direct salesperson or internet-sales email for written OTD quotes.",
        "If easier, text MSRP, selling price, fees/add-ons, and your email.",
        "Reply STOP to opt out.",
    ]
    body_text = " ".join(part.strip() for part in body_lines if part.strip())
    return RenderedTemplate(
        template_name="dealer_sms_contact_request",
        subject=f"SMS bridge: {request.year_range} {request.make} {request.model}",
        body_text=body_text,
        body_html=None,
        template_version="sms-bridge-opt-in-v2-2026-05",
        render_metadata={
            "template_name": "dealer_sms_contact_request",
            "template_version": "sms-bridge-opt-in-v2-2026-05",
            "request_label": request_label,
            "inventory_vin": inventory_unit.vin if inventory_unit is not None else None,
            "inventory_stock_number": inventory_unit.stock_number if inventory_unit is not None else None,
            "handoff_goal": "capture_salesperson_email",
            "consent_model": "dealer_inbound_sms_keyword_required",
        },
    )


def render_clarification_request(
    request: VehicleRequest,
    *,
    missing_items: list[str] | None = None,
    thread_subject: str | None = None,
) -> RenderedTemplate:
    missing_line = ", ".join(missing_items or ["fees and conditions"])
    content = EmailTemplateContent(
        template_name="dealer_clarification_request",
        subject=thread_subject or f"OTD request: {request.year_range} {request.make} {request.model}",
        preview=f"Clarification request for {_request_label(request)}.",
        greeting="Hello,",
        intro_lines=(
            f"Thank you for the quote on {_request_label(request)}.",
            f"We still need a clean itemized breakdown for {missing_line}.",
        ),
        detail_title="Please resend the quote with",
        detail_items=(
            "Each fee on its own line",
            "Any required add-ons marked clearly",
            "Any finance-only, lease-only, or other conditional discounts separated from the clean OTD",
        ),
        closing_lines=("Thank you for tightening up the written breakdown.",),
        disclosure_text=disclosure_footer(),
        chrome_variant="reply",
    )
    return render_transactional_email(content)


def render_agent_identity_response(
    request: VehicleRequest,
    *,
    thread_subject: str | None = None,
) -> RenderedTemplate:
    request_label = _request_label(request)
    content = EmailTemplateContent(
        template_name="dealer_identity_disclosure_reply",
        subject=thread_subject or f"OTD request: {request.year_range} {request.make} {request.model}",
        preview=f"Identity confirmation for {request_label}.",
        greeting="Hello,",
        intro_lines=(
            f"Yes, there is a real buyer behind this request for {request_label}.",
            "OTDZEN Buying Desk manages the email thread as an authorized AI-assisted purchase agent so the buyer can compare written offers cleanly and keep an accurate record.",
        ),
        detail_title="Please reply with",
        detail_items=(
            "Your written itemized out-the-door quote",
            "The VIN or stock number for the quoted unit",
            "Any dealer-installed products or conditions tied to the quoted number",
        ),
        closing_lines=("If your store can work by email, we will keep the thread moving here.",),
        disclosure_text=disclosure_footer(),
        chrome_variant="reply",
    )
    return render_transactional_email(content)


def render_counter_request(
    request: VehicleRequest,
    *,
    evaluated_otd: float,
    counter_otd: float | None = None,
    flagged_fee_items: tuple[str, ...] = (),
    thread_subject: str | None = None,
) -> RenderedTemplate:
    counter_amount = counter_otd if counter_otd is not None else request.target_otd
    intro_lines = [
        f"Thank you for the updated quote. OTDZEN reviewed the current clean out-the-door number of ${evaluated_otd:,.2f}.",
        f"The buyer is prepared to keep working this unit at ${counter_amount:,.2f} out the door if your store can improve the total and remove or discount optional products.",
    ]
    detail_items = [
        f"Please confirm whether you can reach ${counter_amount:,.2f} out the door",
        "The revised itemized out-the-door breakdown",
        "The VIN or stock number for the quoted unit",
        "Any conditions required to reach the revised number",
    ]
    if flagged_fee_items:
        intro_lines.append("We also flagged the add-on line item(s) below because they appear to be dealer products rather than government taxes, title, or registration fees.")
        detail_items.extend(flagged_fee_items)

    content = EmailTemplateContent(
        template_name="dealer_negotiation_reply",
        subject=thread_subject or f"OTD request: {request.year_range} {request.make} {request.model}",
        preview=f"Negotiation reply for {_request_label(request)}.",
        greeting="Hello Internet Sales Team,",
        intro_lines=tuple(intro_lines),
        detail_title="Please reply with",
        detail_items=tuple(detail_items),
        closing_lines=("Thank you for taking another look.",),
        disclosure_text=disclosure_footer(),
        chrome_variant="reply",
    )
    return render_transactional_email(content)


def render_hold_notice(
    request: VehicleRequest,
    *,
    thread_subject: str | None = None,
) -> RenderedTemplate:
    content = EmailTemplateContent(
        template_name="dealer_quote_request_followup",
        subject=thread_subject or f"OTD request: {request.year_range} {request.make} {request.model}",
        preview=f"Follow-up notice for {_request_label(request)}.",
        greeting="Hello,",
        intro_lines=(
            f"OTDZEN has reviewed the current quote for {_request_label(request)}.",
            "The buyer is evaluating next steps and will follow up after review.",
        ),
        closing_lines=("Thank you for keeping the thread open.",),
        disclosure_text=disclosure_footer(),
        chrome_variant="reply",
    )
    return render_transactional_email(content)


def _request_label(request: VehicleRequest) -> str:
    trim = _display_trim_label(request.model, request.trim)
    return " ".join(
        token
        for token in [request.year_range, request.make, request.model, trim]
        if token and str(token).strip()
    )


def _inventory_label(request: VehicleRequest, inventory_unit: InventoryUnit | None) -> str:
    label = _request_label(request)
    inventory_bits: list[str] = []
    if inventory_unit is not None:
        if inventory_unit.vin:
            inventory_bits.append(f"VIN {inventory_unit.vin}")
        if inventory_unit.stock_number:
            inventory_bits.append(f"stock {inventory_unit.stock_number}")
    if not inventory_bits:
        return label
    return f"{label} ({' / '.join(inventory_bits)})"


def _finance_mode_label(request: VehicleRequest) -> str:
    if request.finance_mode.value == "cash":
        return "Cash buyer"
    return request.finance_mode.value.replace("_", " ").title()


def _display_trim_label(model: str | None, trim: str | None) -> str:
    normalized_model = " ".join((model or "").strip().split())
    normalized_trim = " ".join((trim or "").strip().split())
    if not normalized_trim:
        return ""
    if normalized_model and normalized_trim.casefold().startswith(f"{normalized_model.casefold()} "):
        return normalized_trim[len(normalized_model) :].strip()
    return normalized_trim


def _money_label(value: float | int | None) -> str:
    if value is None:
        return "Not specified"
    return f"${float(value):,.0f}"


def _search_area_label(request: VehicleRequest) -> str | None:
    city = " ".join((getattr(request, "search_city", "") or "").strip().split())
    state = " ".join((getattr(request, "purchase_state", "") or "").strip().split())
    radius = int(getattr(request, "radius_miles", 0) or 0)
    if city and state and radius > 0:
        return f"{city}, {state} within about {radius} miles"
    if city and state:
        return f"{city}, {state}"
    if state and radius > 0:
        return f"{state} within about {radius} miles"
    if state:
        return state
    return None


def _request_preference_items(request: VehicleRequest) -> list[str]:
    items: list[str] = []
    colors = [item.strip() for item in (getattr(request, "color_preferences", None) or []) if item and item.strip()]
    if colors:
        items.append(f"Preferred colors: {', '.join(colors)}")
    option_constraints = [
        item.strip() for item in (getattr(request, "option_constraints", None) or []) if item and item.strip()
    ]
    if option_constraints:
        items.append(f"Required details or constraints: {', '.join(option_constraints)}")
    notes = " ".join((getattr(request, "notes", "") or "").strip().split())
    if notes:
        items.append(f"Buyer notes: {notes}")
    return items


def _inventory_context_items(inventory_unit: InventoryUnit | None) -> list[str]:
    if inventory_unit is None:
        return []
    items: list[str] = []
    if inventory_unit.msrp is not None:
        items.append(f"Observed website MSRP: {_money_label(inventory_unit.msrp)}")
    if inventory_unit.advertised_price is not None:
        items.append(f"Observed advertised price: {_money_label(inventory_unit.advertised_price)}")
    if inventory_unit.listing_url:
        items.append(f"Listing URL: {inventory_unit.listing_url}")
    return items
