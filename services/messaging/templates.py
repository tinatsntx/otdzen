from __future__ import annotations

from dataclasses import dataclass

from packages.db.models import InventoryUnit, VehicleRequest


OUTBOUND_TEMPLATE_VERSION = "email-v1-2026-03"

DISCLOSURE_FOOTER = (
    "This message was sent by OTDZEN Buying Desk, an AI-assisted vehicle buying agent. "
    "Buyer approval is required before any deposit, credit, contract, identity, or payment step."
)


@dataclass(frozen=True)
class RenderedTemplate:
    subject: str
    body_text: str
    template_version: str = OUTBOUND_TEMPLATE_VERSION


def disclosure_footer() -> str:
    return DISCLOSURE_FOOTER


def disclosure_present(body_text: str | None) -> bool:
    normalized = (body_text or "").lower()
    return (
        "otdzen buying desk" in normalized
        or "otdzen ai buyer agent" in normalized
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


def render_initial_quote_request(
    request: VehicleRequest,
    *,
    inventory_unit: InventoryUnit | None = None,
) -> RenderedTemplate:
    inventory_bits: list[str] = []
    if inventory_unit is not None:
        if inventory_unit.vin:
            inventory_bits.append(f"VIN {inventory_unit.vin}")
        if inventory_unit.stock_number:
            inventory_bits.append(f"stock {inventory_unit.stock_number}")

    inventory_suffix = f" ({' / '.join(inventory_bits)})" if inventory_bits else ""
    unit_label = f"{request.year_range} {request.make} {request.model} {request.trim}{inventory_suffix}"
    subject = f"OTD request: {request.year_range} {request.make} {request.model}"
    if inventory_unit is not None and inventory_unit.vin:
        subject = f"OTD request: {request.year_range} {request.make} {request.model} VIN {inventory_unit.vin}"

    finance_text = (
        "The buyer plans to pay cash."
        if request.finance_mode.value == "cash"
        else f"The buyer plans to {request.finance_mode.value}."
    )
    body = "\n".join(
        [
            "Hello Internet Sales Team,",
            "",
            f"OTDZEN is requesting your best itemized out-the-door quote for a {unit_label}.",
            finance_text,
            "Please include:",
            "- vehicle selling price",
            "- VIN or stock number if not already listed",
            "- doc fee, tax, registration, and any other mandatory fees",
            "- dealer-installed products, accessories, or conditions tied to the quoted price",
            "",
            "If any discount depends on financing, trade, or other conditions, please call that out clearly.",
            "",
            "Thank you,",
            "OTDZEN Buying Desk",
        ]
    )
    return RenderedTemplate(subject=subject, body_text=ensure_disclosure(body))


def render_contact_discovery_request(request: VehicleRequest) -> RenderedTemplate:
    body = (
        "Hi, I am OTDZEN, an automated purchase assistant authorized by a buyer interested in a "
        f"{request.year_range} {request.make} {request.model} {request.trim}. "
        "What is the best sales or internet department email for sending an itemized out-the-door quote request with stock or VIN details?"
    )
    return RenderedTemplate(
        subject=f"Contact discovery: {request.year_range} {request.make} {request.model}",
        body_text=body,
        template_version="webchat-contact-discovery-v1",
    )


def render_clarification_request(
    request: VehicleRequest,
    *,
    missing_items: list[str] | None = None,
) -> RenderedTemplate:
    missing_line = ", ".join(missing_items or ["fees and conditions"])
    body = "\n".join(
        [
            "Hello,",
            "",
            f"Thank you for the quote on the {request.year_range} {request.make} {request.model} {request.trim}.",
            f"We still need a clean itemized breakdown for: {missing_line}.",
            "Please resend the quote with each fee line, any required add-ons, and any finance-only or conditional discounts separated clearly.",
            "",
            "Thank you,",
            "OTDZEN Buying Desk",
        ]
    )
    return RenderedTemplate(
        subject=f"Clarification requested: {request.year_range} {request.make} {request.model}",
        body_text=ensure_disclosure(body),
    )


def render_counter_request(
    request: VehicleRequest,
    *,
    evaluated_otd: float,
) -> RenderedTemplate:
    body = "\n".join(
        [
            "Hello Internet Sales Team,",
            "",
            f"Thank you for the updated quote. OTDZEN reviewed the current clean out-the-door number of ${evaluated_otd:,.2f}.",
            f"The buyer is prepared to move at ${request.target_otd:,.2f} out the door if you can remove optional products and match the strongest competing pricing.",
            "If you can meet that figure, please reply with the revised itemized OTD breakdown and the VIN or stock number.",
            "",
            "Thank you,",
            "OTDZEN Buying Desk",
        ]
    )
    return RenderedTemplate(
        subject=f"Counter request: {request.year_range} {request.make} {request.model}",
        body_text=ensure_disclosure(body),
    )


def render_hold_notice(request: VehicleRequest) -> RenderedTemplate:
    body = "\n".join(
        [
            "Hello,",
            "",
            f"OTDZEN has reviewed the current quote for the {request.year_range} {request.make} {request.model} {request.trim}.",
            "The buyer is evaluating next steps and will follow up after review.",
            "",
            "Thank you,",
            "OTDZEN Buying Desk",
        ]
    )
    return RenderedTemplate(
        subject=f"Review in progress: {request.year_range} {request.make} {request.model}",
        body_text=ensure_disclosure(body),
    )
