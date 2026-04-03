from __future__ import annotations

from html import escape

from services.messaging.models import EmailBranding, EmailIdentity


def build_signature_text(
    *,
    identity: EmailIdentity,
    tagline: str | None,
) -> str:
    lines = [identity.from_name, identity.reply_to_email]
    if tagline:
        lines.append(tagline)
    return "\n".join(lines)


def build_signature_html(
    *,
    identity: EmailIdentity,
    branding: EmailBranding,
    tagline: str | None,
) -> str:
    tagline_html = (
        f'<div style="margin-top:4px;color:{branding.muted_color};font-size:13px;line-height:20px;">{escape(tagline)}</div>'
        if tagline
        else ""
    )
    return (
        '<div style="margin-top:24px;padding-top:18px;border-top:1px solid #D7E3E6;">'
        f'<div style="color:{branding.primary_color};font-size:15px;font-weight:700;line-height:22px;">{escape(identity.from_name)}</div>'
        f'<div style="color:{branding.primary_color};font-size:14px;line-height:22px;">{escape(identity.reply_to_email)}</div>'
        f"{tagline_html}"
        "</div>"
    )


def build_disclosure_text(disclosure_text: str | None) -> str:
    normalized = (disclosure_text or "").strip()
    if not normalized:
        return ""
    return f"---\n{normalized}"


def build_disclosure_html(
    *,
    disclosure_text: str | None,
    branding: EmailBranding,
) -> str:
    normalized = (disclosure_text or "").strip()
    if not normalized:
        return ""
    return (
        f'<div style="margin-top:18px;padding:12px 14px;background-color:{branding.surface_color};'
        'border:1px solid #D7E3E6;color:#475569;font-size:12px;line-height:18px;">'
        f"{escape(normalized)}"
        "</div>"
    )
