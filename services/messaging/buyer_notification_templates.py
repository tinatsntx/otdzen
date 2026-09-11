from __future__ import annotations

from services.messaging.email_renderer import render_transactional_email
from services.messaging.models import (
    EmailField,
    EmailTemplateContent,
    RenderedTemplate,
)


def render_new_quote_notification(
    *,
    buyer_name: str,
    vehicle_label: str,
    dealer_name: str,
    out_the_door_total: str,
    request_url: str,
    preference_url: str,
) -> RenderedTemplate:
    return render_transactional_email(
        EmailTemplateContent(
            template_name="buyer_new_quote",
            subject=f"New quote received for {vehicle_label}",
            preview=f"A new written quote is ready for {vehicle_label}.",
            greeting=f"Hi {buyer_name},",
            intro_lines=(
                "A new dealer quote has been verified and added to your OTDZEN workspace.",
                "Open the request to compare the clean out-the-door total and fee details.",
            ),
            summary_title="Quote summary",
            summary_fields=(
                EmailField(label="Vehicle", value=vehicle_label),
                EmailField(label="Dealer", value=dealer_name),
                EmailField(
                    label="Out-the-door total",
                    value=out_the_door_total,
                ),
            ),
            action_text="Review the quote",
            action_url=request_url,
            closing_lines=(
                "OTDZEN will keep the written quote record attached to this request.",
            ),
            preference_url=preference_url,
            chrome_variant="initial",
        )
    )


def render_pending_approval_notification(
    *,
    buyer_name: str,
    vehicle_label: str,
    approval_summary: str,
    approval_url: str,
    preference_url: str,
) -> RenderedTemplate:
    return render_transactional_email(
        EmailTemplateContent(
            template_name="buyer_pending_approval",
            subject=f"Your approval is needed for {vehicle_label}",
            preview="OTDZEN is waiting for your decision before continuing.",
            greeting=f"Hi {buyer_name},",
            intro_lines=(
                "OTDZEN paused the workflow because a buyer decision is required.",
                "Nothing covered by this approval will move forward until you decide.",
            ),
            summary_title="Approval request",
            summary_fields=(
                EmailField(label="Vehicle", value=vehicle_label),
                EmailField(label="Decision needed", value=approval_summary),
            ),
            action_text="Review the approval",
            action_url=approval_url,
            closing_lines=(
                "You can approve or decline from the secure OTDZEN workspace.",
            ),
            preference_url=preference_url,
            chrome_variant="initial",
        )
    )


def render_run_completion_notification(
    *,
    buyer_name: str,
    vehicle_label: str,
    run_status: str,
    sent_count: int,
    request_url: str,
    preference_url: str,
) -> RenderedTemplate:
    status_label = {
        "sent": "Outreach sent",
        "partially_sent": "Outreach partially sent",
        "failed": "Outreach needs attention",
    }.get(run_status, "Outreach updated")
    return render_transactional_email(
        EmailTemplateContent(
            template_name="buyer_run_completion",
            subject=f"{status_label}: {vehicle_label}",
            preview=f"{status_label} for your OTDZEN vehicle request.",
            greeting=f"Hi {buyer_name},",
            intro_lines=(
                "The initial dealer outreach run has finished.",
                "Open your request to see the latest status and any next steps.",
            ),
            summary_title="Run summary",
            summary_fields=(
                EmailField(label="Vehicle", value=vehicle_label),
                EmailField(label="Status", value=status_label),
                EmailField(label="Dealer messages sent", value=str(sent_count)),
            ),
            action_text="View the request",
            action_url=request_url,
            closing_lines=(
                "OTDZEN will keep dealer replies and verified quotes organized in your workspace.",
            ),
            preference_url=preference_url,
            chrome_variant="initial",
        )
    )


def render_payment_receipt_notification(
    *,
    buyer_name: str,
    vehicle_label: str,
    amount: str,
    request_url: str,
    preference_url: str,
) -> RenderedTemplate:
    return render_transactional_email(
        EmailTemplateContent(
            template_name="buyer_payment_receipt",
            subject=f"Payment receipt for {vehicle_label}",
            preview="Your OTDZEN payment was received.",
            greeting=f"Hi {buyer_name},",
            intro_lines=(
                "Your activation payment was received and recorded on your request.",
                "No additional charge has been made.",
            ),
            summary_title="Payment summary",
            summary_fields=(
                EmailField(label="Vehicle", value=vehicle_label),
                EmailField(label="Amount", value=amount),
            ),
            action_text="View your request",
            action_url=request_url,
            closing_lines=(
                "Keep this receipt for your records.",
            ),
            preference_url=preference_url,
            chrome_variant="initial",
        )
    )


def render_refund_notification(
    *,
    buyer_name: str,
    amount: str,
    reason: str,
    request_url: str,
    preference_url: str,
) -> RenderedTemplate:
    return render_transactional_email(
        EmailTemplateContent(
            template_name="buyer_refund_issued",
            subject="Your OTDZEN refund was issued",
            preview="A refund was issued to your original payment method.",
            greeting=f"Hi {buyer_name},",
            intro_lines=(
                "A refund was issued to your original payment method.",
                "Refund timing depends on your card issuer.",
            ),
            summary_title="Refund summary",
            summary_fields=(
                EmailField(label="Amount", value=amount),
                EmailField(label="Reason", value=reason),
            ),
            action_text="View your account",
            action_url=request_url,
            closing_lines=(
                "Contact support if you have questions about this refund.",
            ),
            preference_url=preference_url,
            chrome_variant="initial",
        )
    )


def render_pilot_cancellation_notification(
    *,
    buyer_name: str,
    vehicle_label: str,
    request_url: str,
    preference_url: str,
) -> RenderedTemplate:
    return render_transactional_email(
        EmailTemplateContent(
            template_name="buyer_pilot_cancelled",
            subject=f"Your OTDZEN pilot for {vehicle_label} was cancelled",
            preview="The pilot engagement was cancelled.",
            greeting=f"Hi {buyer_name},",
            intro_lines=(
                "Your Texas pilot engagement was cancelled.",
                "Any eligible refund is processed separately and you will be notified.",
            ),
            summary_title="Cancellation",
            summary_fields=(
                EmailField(label="Vehicle", value=vehicle_label),
            ),
            action_text="View your request",
            action_url=request_url,
            closing_lines=(
                "No further dealer outreach will occur for this engagement.",
            ),
            preference_url=preference_url,
            chrome_variant="initial",
        )
    )


def render_dealer_reply_notification(
    *,
    buyer_name: str,
    vehicle_label: str,
    dealer_name: str,
    request_url: str,
    preference_url: str,
) -> RenderedTemplate:
    return render_transactional_email(
        EmailTemplateContent(
            template_name="buyer_dealer_reply",
            subject=f"{dealer_name} replied about {vehicle_label}",
            preview="A dealer reply needs your review.",
            greeting=f"Hi {buyer_name},",
            intro_lines=(
                "A dealer replied to your request, but the message did not include a usable itemized quote.",
                "Open the request to review the reply and decide on next steps.",
            ),
            summary_title="Dealer reply",
            summary_fields=(
                EmailField(label="Vehicle", value=vehicle_label),
                EmailField(label="Dealer", value=dealer_name),
            ),
            action_text="Review the reply",
            action_url=request_url,
            closing_lines=(
                "OTDZEN will keep the reply record attached to this request.",
            ),
            preference_url=preference_url,
            chrome_variant="initial",
        )
    )


def render_report_ready_notification(
    *,
    buyer_name: str,
    vehicle_label: str,
    report_url: str,
    preference_url: str,
) -> RenderedTemplate:
    return render_transactional_email(
        EmailTemplateContent(
            template_name="buyer_report_ready",
            subject=f"Your OTDZEN report for {vehicle_label} is ready",
            preview="Your pilot report is ready to review.",
            greeting=f"Hi {buyer_name},",
            intro_lines=(
                "Your pilot report is ready. It summarizes the verified offers collected for your request.",
            ),
            summary_title="Report",
            summary_fields=(
                EmailField(label="Vehicle", value=vehicle_label),
            ),
            action_text="View the report",
            action_url=report_url,
            closing_lines=(
                "The report is kept with your request record.",
            ),
            preference_url=preference_url,
            chrome_variant="initial",
        )
    )


__all__ = [
    "render_dealer_reply_notification",
    "render_new_quote_notification",
    "render_payment_receipt_notification",
    "render_pending_approval_notification",
    "render_pilot_cancellation_notification",
    "render_refund_notification",
    "render_report_ready_notification",
    "render_run_completion_notification",
]
