from __future__ import annotations

from html import escape

from services.messaging.email_signature import (
    build_disclosure_html,
    build_disclosure_text,
    build_signature_html,
    build_signature_text,
)
from services.messaging.models import EmailBranding, EmailIdentity, EmailTemplateContent


def render_text_layout(
    *,
    content: EmailTemplateContent,
    identity: EmailIdentity,
) -> str:
    lines: list[str] = []
    if content.greeting:
        lines.extend([content.greeting, ""])
    lines.extend(content.intro_lines)

    if content.summary_title and content.summary_fields:
        lines.extend(["", f"{content.summary_title}:"])
        lines.extend(f"- {field.label}: {field.value}" for field in content.summary_fields)

    if content.detail_title and content.detail_items:
        lines.extend(["", f"{content.detail_title}:"])
        lines.extend(f"- {item}" for item in content.detail_items)

    if content.action_text:
        lines.extend(["", content.action_text])

    if content.closing_lines:
        lines.append("")
        lines.extend(content.closing_lines)

    lines.extend(["", build_signature_text(identity=identity, tagline=content.signature_tagline)])
    disclosure = build_disclosure_text(content.disclosure_text)
    if disclosure:
        lines.extend(["", disclosure])
    return "\n".join(line.rstrip() for line in lines).strip()


def render_html_layout(
    *,
    content: EmailTemplateContent,
    branding: EmailBranding,
    identity: EmailIdentity,
) -> str:
    header_padding = "20px 28px 16px" if content.chrome_variant == "reply" else "24px 28px 18px"
    header_border = f"6px solid {branding.accent_color}" if content.chrome_variant == "initial" else f"3px solid {branding.accent_color}"
    logo_html = _render_logo_html(branding=branding)
    intro_html = "".join(
        f'<p style="margin:0 0 14px;color:{branding.primary_color};font-size:15px;line-height:24px;">{_render_text_with_breaks(line)}</p>'
        for line in content.intro_lines
    )
    summary_html = _render_summary_html(content=content, branding=branding)
    detail_html = _render_detail_html(content=content, branding=branding)
    action_html = (
        f'<p style="margin:18px 0 0;color:{branding.primary_color};font-size:15px;line-height:24px;font-weight:600;">'
        f"{_render_text_with_breaks(content.action_text)}</p>"
        if content.action_text
        else ""
    )
    closing_html = "".join(
        f'<p style="margin:14px 0 0;color:{branding.primary_color};font-size:15px;line-height:24px;">{_render_text_with_breaks(line)}</p>'
        for line in content.closing_lines
    )
    preview = escape(content.preview)
    disclosure_html = build_disclosure_html(disclosure_text=content.disclosure_text, branding=branding)
    signature_html = build_signature_html(identity=identity, branding=branding, tagline=content.signature_tagline)

    return (
        "<!DOCTYPE html>"
        "<html lang=\"en\">"
        "<body style=\"margin:0;padding:0;background-color:#F4F7F8;\">"
        f"<div style=\"display:none;max-height:0;overflow:hidden;opacity:0;color:transparent;\">{preview}</div>"
        "<table role=\"presentation\" width=\"100%\" cellspacing=\"0\" cellpadding=\"0\" border=\"0\" style=\"background-color:#F4F7F8;\">"
        "<tr><td align=\"center\" style=\"padding:24px 12px;\">"
        "<table role=\"presentation\" width=\"100%\" cellspacing=\"0\" cellpadding=\"0\" border=\"0\" style=\"max-width:620px;background-color:#FFFFFF;border:1px solid #D7E3E6;\">"
        f"<tr><td style=\"padding:{header_padding};border-top:{header_border};\">"
        f"{logo_html}"
        f'<div style="margin-top:12px;color:{branding.primary_color};font-size:13px;line-height:20px;font-weight:700;">{escape(identity.from_name)}</div>'
        f'<div style="margin-top:2px;color:{branding.muted_color};font-size:13px;line-height:20px;">{escape(identity.reply_to_email)}</div>'
        "</td></tr>"
        "<tr><td style=\"padding:8px 28px 28px;\">"
        f'{_render_greeting_html(content.greeting, branding)}'
        f"{intro_html}"
        f"{summary_html}"
        f"{detail_html}"
        f"{action_html}"
        f"{closing_html}"
        f"{signature_html}"
        f"{disclosure_html}"
        "</td></tr>"
        "</table>"
        "</td></tr>"
        "</table>"
        "</body>"
        "</html>"
    )


def render_freeform_html(
    *,
    subject: str,
    body_text: str,
    branding: EmailBranding,
    identity: EmailIdentity,
    chrome_variant: str = "reply",
) -> str:
    paragraphs = [
        paragraph.strip()
        for paragraph in body_text.replace("\r\n", "\n").split("\n\n")
        if paragraph and paragraph.strip()
    ]
    intro_html = "".join(
        f'<p style="margin:0 0 14px;color:{branding.primary_color};font-size:15px;line-height:24px;">{_render_text_with_breaks(paragraph)}</p>'
        for paragraph in paragraphs
    )
    logo_html = _render_logo_html(branding=branding)
    header_border = f"6px solid {branding.accent_color}" if chrome_variant == "initial" else f"3px solid {branding.accent_color}"
    return (
        "<!DOCTYPE html>"
        "<html lang=\"en\">"
        "<body style=\"margin:0;padding:0;background-color:#F4F7F8;\">"
        f"<div style=\"display:none;max-height:0;overflow:hidden;opacity:0;color:transparent;\">{escape(subject)}</div>"
        "<table role=\"presentation\" width=\"100%\" cellspacing=\"0\" cellpadding=\"0\" border=\"0\" style=\"background-color:#F4F7F8;\">"
        "<tr><td align=\"center\" style=\"padding:24px 12px;\">"
        "<table role=\"presentation\" width=\"100%\" cellspacing=\"0\" cellpadding=\"0\" border=\"0\" style=\"max-width:620px;background-color:#FFFFFF;border:1px solid #D7E3E6;\">"
        f"<tr><td style=\"padding:20px 28px 16px;border-top:{header_border};\">"
        f"{logo_html}"
        f'<div style="margin-top:12px;color:{branding.primary_color};font-size:13px;line-height:20px;font-weight:700;">{escape(identity.from_name)}</div>'
        f'<div style="margin-top:2px;color:{branding.muted_color};font-size:13px;line-height:20px;">{escape(identity.reply_to_email)}</div>'
        "</td></tr>"
        "<tr><td style=\"padding:8px 28px 28px;\">"
        f"{intro_html}"
        "</td></tr>"
        "</table>"
        "</td></tr>"
        "</table>"
        "</body>"
        "</html>"
    )


def _render_greeting_html(greeting: str, branding: EmailBranding) -> str:
    if not greeting:
        return ""
    return (
        f'<p style="margin:0 0 14px;color:{branding.primary_color};font-size:15px;line-height:24px;">'
        f"{_render_text_with_breaks(greeting)}</p>"
    )


def _render_logo_html(*, branding: EmailBranding) -> str:
    if branding.logo_url:
        return (
            "<table role=\"presentation\" cellspacing=\"0\" cellpadding=\"0\" border=\"0\">"
            "<tr>"
            f'<td style="vertical-align:middle;"><img src="{escape(branding.logo_url, quote=True)}" alt="OTDZEN" width="124" '
            'style="display:block;border:0;outline:none;text-decoration:none;height:auto;max-width:124px;"></td>'
            f'<td style="vertical-align:middle;padding-left:12px;color:{branding.primary_color};font-size:20px;line-height:24px;font-weight:800;letter-spacing:0.02em;">OTDZEN</td>'
            "</tr>"
            "</table>"
        )
    return (
        f'<div style="color:{branding.primary_color};font-size:20px;line-height:24px;font-weight:800;letter-spacing:0.02em;">OTDZEN</div>'
    )


def _render_summary_html(
    *,
    content: EmailTemplateContent,
    branding: EmailBranding,
) -> str:
    if not content.summary_title or not content.summary_fields:
        return ""
    rows = "".join(
        "<tr>"
        f'<td style="padding:0 16px 10px 0;color:{branding.muted_color};font-size:13px;line-height:20px;font-weight:700;vertical-align:top;white-space:nowrap;">{escape(field.label)}</td>'
        f'<td style="padding:0 0 10px;color:{branding.primary_color};font-size:14px;line-height:20px;vertical-align:top;">{_render_text_with_breaks(field.value)}</td>'
        "</tr>"
        for field in content.summary_fields
    )
    return (
        f'<div style="margin-top:18px;padding:16px 18px;background-color:{branding.surface_color};border:1px solid #D7E3E6;">'
        f'<div style="margin:0 0 12px;color:{branding.primary_color};font-size:14px;line-height:20px;font-weight:700;">{escape(content.summary_title)}</div>'
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0">'
        f"{rows}"
        "</table>"
        "</div>"
    )


def _render_detail_html(
    *,
    content: EmailTemplateContent,
    branding: EmailBranding,
) -> str:
    if not content.detail_title and not content.detail_items:
        return ""
    title_html = (
        f'<div style="margin:20px 0 10px;color:{branding.primary_color};font-size:14px;line-height:20px;font-weight:700;">{escape(content.detail_title)}</div>'
        if content.detail_title
        else ""
    )
    if not content.detail_items:
        return title_html
    items_html = "".join(
        f'<li style="margin:0 0 8px 0;">{_render_text_with_breaks(item)}</li>'
        for item in content.detail_items
    )
    return (
        f"{title_html}"
        f'<ul style="margin:0;padding-left:20px;color:{branding.primary_color};font-size:14px;line-height:22px;">{items_html}</ul>'
    )


def _render_text_with_breaks(value: str) -> str:
    return "<br>".join(escape(part) for part in value.splitlines())
