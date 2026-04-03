from __future__ import annotations

from services.messaging.email_layouts import render_freeform_html, render_html_layout, render_text_layout
from services.messaging.models import EmailBranding, EmailIdentity, EmailTemplateContent, RenderedTemplate


def render_transactional_email(
    content: EmailTemplateContent,
    *,
    identity: EmailIdentity | None = None,
    branding: EmailBranding | None = None,
) -> RenderedTemplate:
    resolved_identity = identity or EmailIdentity.from_env()
    resolved_branding = branding or EmailBranding.from_env()
    body_text = render_text_layout(content=content, identity=resolved_identity)
    body_html = render_html_layout(content=content, branding=resolved_branding, identity=resolved_identity)
    return RenderedTemplate(
        template_name=content.template_name,
        subject=content.subject,
        body_text=body_text,
        body_html=body_html,
        template_version=resolved_branding.template_version,
        render_metadata={
            "template_name": content.template_name,
            "chrome_variant": content.chrome_variant,
            "template_version": resolved_branding.template_version,
            "has_html": True,
            "logo_url": resolved_branding.logo_url,
            "from_email": resolved_identity.from_email,
            "reply_to_email": resolved_identity.reply_to_email,
        },
    )


def render_freeform_html_fallback(
    *,
    subject: str,
    body_text: str,
    chrome_variant: str = "reply",
    identity: EmailIdentity | None = None,
    branding: EmailBranding | None = None,
) -> str:
    resolved_identity = identity or EmailIdentity.from_env()
    resolved_branding = branding or EmailBranding.from_env()
    return render_freeform_html(
        subject=subject,
        body_text=body_text,
        branding=resolved_branding,
        identity=resolved_identity,
        chrome_variant=chrome_variant,
    )
