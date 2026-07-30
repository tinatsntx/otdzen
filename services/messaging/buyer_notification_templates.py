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


__all__ = [
    "render_new_quote_notification",
    "render_pending_approval_notification",
    "render_run_completion_notification",
]
