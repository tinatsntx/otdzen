from __future__ import annotations

import argparse
import ast
import hashlib
import json
import re
import struct
import xml.etree.ElementTree as ET
import zlib
from collections.abc import Callable
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any


REPO_ROOT = Path(__file__).resolve().parents[2]


@dataclass
class PublicLaunchConversionCheck:
    name: str
    passed: bool
    summary: str
    failures: list[str] = field(default_factory=list)
    details: dict[str, Any] = field(default_factory=dict)

    def to_payload(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "passed": self.passed,
            "summary": self.summary,
            "failures": self.failures,
            "details": self.details,
        }


@dataclass
class PublicLaunchConversionReport:
    passed: bool
    check_count: int
    checks: list[PublicLaunchConversionCheck]

    def to_payload(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "check_count": self.check_count,
            "checks": [check.to_payload() for check in self.checks],
        }


def evaluate_public_launch_conversion(repo_root: Path | None = None) -> PublicLaunchConversionReport:
    root = repo_root or REPO_ROOT
    checks = [
        _run_check("public_audit_first_value", _check_public_audit_first_value, root),
        _run_check("public_audit_mobile_cta_upload_flow", _check_public_audit_mobile_cta_upload_flow, root),
        _run_check("post_audit_conversion_path", _check_post_audit_conversion_path, root),
        _run_check("public_conversion_path_smoke", _check_public_conversion_path_smoke, root),
        _run_check("homepage_sales_rewrite_copy", _check_homepage_sales_rewrite_copy, root),
        _run_check("pilot_status_notes", _check_pilot_status_notes, root),
        _run_check("public_marketing_entrypoints", _check_public_marketing_entrypoints, root),
        _run_check("wow_funnel_public_pages", _check_wow_funnel_public_pages, root),
        _run_check("growth_funnel_hardening", _check_growth_funnel_hardening, root),
        _run_check("public_launch_copy_guardrails", _check_public_launch_copy_guardrails, root),
        _run_check("founding_interest_capture", _check_founding_interest_capture, root),
        _run_check("founding_interest_operator_visibility", _check_founding_interest_operator_visibility, root),
        _run_check("founding_interest_invite_approval_gate", _check_founding_interest_invite_approval_gate, root),
        _run_check("founding_interest_evidence_snapshot", _check_founding_interest_evidence_snapshot, root),
        _run_check("founding_interest_release_candidate_bundle", _check_founding_interest_release_candidate_bundle, root),
        _run_check("founding_interest_release_gate_operator_smoke", _check_founding_interest_release_gate_operator_smoke, root),
        _run_check("conversion_documentation", _check_conversion_documentation, root),
    ]
    return PublicLaunchConversionReport(
        passed=all(check.passed for check in checks),
        check_count=len(checks),
        checks=checks,
    )


def _run_check(
    name: str,
    check_fn: Callable[[Path], PublicLaunchConversionCheck],
    repo_root: Path,
) -> PublicLaunchConversionCheck:
    try:
        return check_fn(repo_root)
    except Exception as exc:  # pragma: no cover - report boundary
        return PublicLaunchConversionCheck(
            name=name,
            passed=False,
            summary=f"{name} raised {exc.__class__.__name__}",
            failures=[str(exc)],
        )


def _check_public_audit_first_value(repo_root: Path) -> PublicLaunchConversionCheck:
    failures: list[str] = []
    page = _read_text(repo_root / "apps" / "web" / "src" / "app" / "audit" / "page.tsx", failures)
    workbench = _read_text(repo_root / "apps" / "web" / "src" / "components" / "PublicQuoteAuditWorkbench.tsx", failures)
    home_copy = _read_text(repo_root / "apps" / "web" / "src" / "content" / "marketingCopy.ts", failures)
    audit_surface = f"{page}\n{workbench}\n{home_copy}"

    for required in (
        "Free Dealer Quote Audit: Clean OTD, Fees, and Add-Ons | OTDZEN",
        "FREE DEALER QUOTE AUDIT · NO LOGIN FOR FIRST TEARDOWN",
        "Dealer quote in hand? Check the clean out-the-door price before you walk in.",
        "Check your dealer quote before you walk in.",
        "buildServiceJsonLd()",
        "buildBreadcrumbJsonLd",
    ):
        _expect(required in page, failures, f"public audit page missing first-value marker: {required}")

    for required in (
        "Audit this quote",
        "Audit pasted quote",
        "Start with the quote you already have.",
        "Preparing your clean OTD breakdown...",
        "Accepted formats: PDF, PNG, JPG, JPEG, screenshot, dealer email, worksheet, or pasted offer.",
        "First teardown can run without a buyer account. No dealer outreach starts from this audit.",
        "We could not find enough pricing details. Upload a clearer quote, paste the dealer email, or include sale price, fees, taxes, add-ons, and total due.",
        "Save this teardown to a workspace when you want to compare more quotes or keep the approval trail.",
        "Ask for the clean number",
        "Copy dealer reply",
        "Missing or unclear information",
        "Clean OTD",
        "Your clean OTD teardown is ready.",
    ):
        _expect(required in audit_surface, failures, f"public audit surface missing buyer-value marker: {required}")

    for forbidden in ("Operator access", "Admin", "Run dealer outreach", "Send to dealer"):
        _expect(forbidden not in page, failures, f"public audit page leaks operator/outreach language: {forbidden}")
        _expect(forbidden not in workbench, failures, f"public audit workbench leaks operator/outreach language: {forbidden}")

    return PublicLaunchConversionCheck(
        name="public_audit_first_value",
        passed=not failures,
        summary="The public audit route still presents a no-login first-value quote teardown with buyer-safe result actions.",
        failures=failures,
    )


def _check_public_audit_mobile_cta_upload_flow(repo_root: Path) -> PublicLaunchConversionCheck:
    failures: list[str] = []
    page = _read_text(repo_root / "apps" / "web" / "src" / "app" / "audit" / "page.tsx", failures)
    workbench = _read_text(repo_root / "apps" / "web" / "src" / "components" / "PublicQuoteAuditWorkbench.tsx", failures)
    copy = _read_text(repo_root / "apps" / "web" / "src" / "content" / "marketingCopy.ts", failures)
    growth_events = _read_text(repo_root / "apps" / "web" / "src" / "lib" / "growth-events.ts", failures)
    audit_surface = f"{page}\n{workbench}\n{copy}"

    for required in (
        "Upload file or photo",
        "Take photo",
        "Paste quote text",
        "Run sample teardown",
        "public-audit-file-upload",
        "public-audit-camera-upload",
        "accept={supportedFileAccept}",
        "capture=\"environment\"",
        "Paste the dealer offer or email here",
        "minimumPasteLength",
        "formData.set(\"raw_text\", trimmedText)",
        "formData.set(\"file\", file)",
        "/api/public/quote-audit",
        "That file type is not supported yet. Upload a PDF, PNG, JPG, screenshot, worksheet, or paste the offer text.",
        "iPhone photo files may need to be saved as a screenshot, JPG, PNG, or PDF before upload. You can also paste the quote text.",
        "That file is too large. Try a smaller screenshot, PDF, or paste the quote text.",
        "The audit response could not be loaded. Your input is still here. Try again or paste the quote text.",
        "This is taking longer than usual. You can keep waiting, cancel and retry, or paste the quote text instead.",
        "The audit tool did not load. Refresh the page or paste the quote text instead.",
        "aria-live=\"polite\"",
        "pb-[calc(0.75rem+env(safe-area-inset-bottom))]",
        "Sample data · Not a real dealer quote",
        "See how OTDZEN turns a messy quote into a clean OTD board.",
        "Your clean OTD teardown is ready.",
        "Clean OTD breakdown",
        "Fee flags",
        "Missing or unclear information",
        "Ask for the clean number",
        "Thanks. Before I come in, can you confirm the complete itemized out-the-door price",
        "Upload another quote",
        "Save this audit",
        "Create workspace",
        "Apply for the $99 Texas pilot",
        "getViewportBucket",
        "375",
        "390",
        "430",
    ):
        _expect(required in audit_surface, failures, f"mobile audit upload flow missing marker: {required}")

    for required in (
        "audit_page_view",
        "audit_mobile_sticky_cta_view",
        "audit_upload_cta_click",
        "audit_take_photo_click",
        "audit_paste_cta_click",
        "audit_sample_teardown_click",
        "audit_file_selected",
        "audit_paste_started",
        "audit_form_started",
        "audit_submit_click",
        "audit_submit_success",
        "audit_submit_error",
        "audit_result_view",
        "audit_copy_reply_click",
        "audit_save_audit_click",
        "audit_create_workspace_click",
        "audit_start_autopilot_click",
        "file_type_category",
        "file_size_bucket",
        "parse_confidence_bucket",
        "error_code",
        "utm_source",
        "fbclid",
    ):
        _expect(required in growth_events, failures, f"mobile audit analytics missing safe marker: {required}")

    for forbidden in (
        "Loading quote audit",
        "uploaded_file_name",
        "file_name",
        "raw_quote",
        "buyer_email",
        "buyer_phone",
        "dealer_message_body",
    ):
        _expect(forbidden.lower() not in audit_surface.lower(), failures, f"mobile audit flow contains forbidden marker: {forbidden}")
        _expect(forbidden.lower() not in growth_events.lower(), failures, f"growth events contain forbidden marker: {forbidden}")

    _expect("raw_text" not in growth_events.lower(), failures, "growth events contain forbidden marker: raw_text")

    h1_count = page.count("<h1")
    _expect(h1_count == 1, failures, f"audit page must keep exactly one h1 in page structure, found {h1_count}")

    return PublicLaunchConversionCheck(
        name="public_audit_mobile_cta_upload_flow",
        passed=not failures,
        summary="The public audit route exposes mobile-first upload, camera, paste, sample, recovery, result, and privacy-safe analytics markers.",
        failures=failures,
        details={
            "h1_count": h1_count,
            "mobile_viewport_markers": ["375", "390", "430"],
        },
    )


def _check_post_audit_conversion_path(repo_root: Path) -> PublicLaunchConversionCheck:
    failures: list[str] = []
    workbench = _read_text(repo_root / "apps" / "web" / "src" / "components" / "PublicQuoteAuditWorkbench.tsx", failures)

    for required in (
        "const workspaceImportPath = audit?.import_path ?? \"/app/requests/new\";",
        "`/auth?mode=create&next=${encodeURIComponent(workspaceImportPath)}`",
        "Upload another quote",
        "Save this audit",
        "Create workspace",
        "Apply for the $99 Texas pilot",
        "Nothing has been sent to a dealer yet.",
        "AUDIT_SAVE_AUDIT_CLICK",
        "AUDIT_CREATE_WORKSPACE_CLICK",
        "AUDIT_START_AUTOPILOT_CLICK",
    ):
        _expect(required in workbench, failures, f"post-audit conversion path missing: {required}")

    for forbidden in (
        "Create my buyer workspace",
        "Track this quote against dealers",
        "href={workspaceImportPath}",
    ):
        _expect(forbidden not in workbench, failures, f"post-audit conversion path has misleading/duplicate CTA: {forbidden}")

    save_audit_count = workbench.count("Save this audit")
    _expect(save_audit_count >= 1, failures, "saved audit action must be available after the result value moment")

    return PublicLaunchConversionCheck(
        name="post_audit_conversion_path",
        passed=not failures,
        summary="Post-audit CTAs follow the upload/save/workspace/Autopilot ladder after the result value moment.",
        failures=failures,
        details={"save_audit_label_count": save_audit_count},
    )


def _check_public_conversion_path_smoke(repo_root: Path) -> PublicLaunchConversionCheck:
    failures: list[str] = []
    home = _read_text(repo_root / "apps" / "web" / "src" / "app" / "page.tsx", failures)
    home_copy = _read_text(repo_root / "apps" / "web" / "src" / "content" / "marketingCopy.ts", failures)
    home_public_surface = f"{home}\n{home_copy}"
    audit_page = _read_text(repo_root / "apps" / "web" / "src" / "app" / "audit" / "page.tsx", failures)
    workbench = _read_text(repo_root / "apps" / "web" / "src" / "components" / "PublicQuoteAuditWorkbench.tsx", failures)
    audit_public_surface = f"{audit_page}\n{workbench}\n{home_copy}"
    request_new = _read_text(repo_root / "apps" / "web" / "src" / "app" / "app" / "requests" / "new" / "page.tsx", failures)
    request_detail = _read_text(repo_root / "apps" / "web" / "src" / "app" / "app" / "requests" / "[id]" / "page.tsx", failures)

    for required in (
        "See the real price. Counter with confidence.",
        "Upload a dealer quote and see the real out-the-door price before you walk in.",
        "Upload my quote",
        "Apply for the $99 Texas pilot",
        "No dealer kickbacks. No hidden contact sharing.",
        "THE CLEAN-NUMBER ADVANTAGE",
        "Upload quote",
        "Clean OTD scan",
        "Compare true totals",
        "You approve sensitive steps",
    ):
        _expect(required in home_public_surface, failures, f"homepage missing public conversion path marker: {required}")

    for forbidden in ("Public Launch Path", "Public launch path"):
        _expect(forbidden not in home_public_surface, failures, f"homepage still shows internal launch-path copy: {forbidden}")

    for required in (
        "From teardown to workspace",
        "Upload quote",
        "See clean OTD",
        "Save audit link",
        "Create workspace",
        "$99 Texas pilot (apply, not yet open)",
        "First teardown can run without a buyer account. No dealer outreach starts from this audit.",
    ):
        _expect(required in audit_public_surface, failures, f"audit page missing public conversion path marker: {required}")

    for required in (
        "Upload file or photo",
        "Paste quote text",
        "Run sample teardown",
        "Save this audit",
        "Create workspace",
        "Nothing has been sent to a dealer yet.",
        "Apply for the $99 Texas pilot",
        "No dealer outreach starts from this audit.",
    ):
        _expect(required in audit_public_surface, failures, f"public audit workbench missing conversion path marker: {required}")

    for required in (
        "public_audit",
        "Imported public audit",
        "Audit context carried forward",
        "Clean OTD from public audit",
        "Nothing has been sent to a dealer yet.",
        "$99 Texas pilot: Not open yet. You can apply.",
        "Pilot readiness shows on the request detail page",
        "buildPublicAuditImportNote",
    ):
        _expect(required in request_new, failures, f"request import page missing audit context marker: {required}")

    for required in (
        "autopilot-readiness",
        "autopilot-outreach-plan",
        "AutopilotReadinessPanel",
        "initialReadiness={autopilotReadiness}",
        "initialOutreachPlan={autopilotOutreachPlan}",
    ):
        _expect(required in request_detail, failures, f"request detail missing Autopilot readiness marker: {required}")

    return PublicLaunchConversionCheck(
        name="public_conversion_path_smoke",
        passed=not failures,
        summary="Homepage, audit, workspace import, and request detail still form the public launch conversion path.",
        failures=failures,
        details={
            "routes": [
                "/",
                "/audit",
                "/app/requests/new?public_audit=...",
                "/app/requests/[id]",
            ],
        },
    )


_CLAIM_PATTERN = re.compile(r"haggl\w*|negotiat\w*|auto-?pilot", re.I)
_START_AUTOPILOT_PATTERN = re.compile(r"start\s+auto-?pilot", re.I)
_APPROVED_PILOT_OUTREACH_CLAUSE = "Dealer outreach is only part of the $99 Texas pilot (apply, not yet open)."
_APPROVED_HERO_ACCEPTED_FORMATS = "Accepted formats: PDF, screenshot, dealer email, worksheet, or pasted offer."
# BEST-EFFORT heuristic, not complete: it misses some phrasings (e.g. "We contact your dealer with your own counteroffer."); human copy review stays required.
# Fail-closed: any outreach term in a sentence that mentions a dealer is a claim unless exempted in _outreach_claims.
_OUTREACH_SENTENCE_SPLIT = re.compile(r"[.!?|·•]+")
_OUTREACH_CLAUSE_SPLIT = re.compile(  # only scopes exemptions; never separates a term from its dealer
    r"[;,:()—–\n]+|\b(?:and|or|but|so|then|while|when|once|after|before|if|because)\b", re.I
)
_OUTREACH_TERM = re.compile(
    r"\b(?:(?P<noun>outreach|negotiat\w*|on\s+your\s+behalf)"
    r"|(?P<send>(?:sen[dt]|forward|submit|deliver)(?:s|ed|ing|ted|ting)?)"
    r"|(?P<verb>(?:contact(?:s|ed|ing)?|e-?mail(?:s|ed|ing)?|call(?:s|ed|ing)?|phon(?:e|es|ed|ing)|text(?:s|ed|ing)?|messag(?:e|es|ed|ing)|ping(?:s|ed|ing)?)|reach(?:es|ed|ing)?\s+out))\b",
    re.I,
)
_OUTREACH_DEALER = re.compile(r"\bdealer(?:s|ships?)?\b", re.I)
# send-family verbs count only with a dealer recipient: "send your dealer ...", "send ... to the dealer"
_OUTREACH_SEND_TARGET = re.compile(
    r"(?:\s+[\w$'’-]+){0,2}?\s+dealer(?:s|ships?)?\b"
    r"(?!\s+(?:quotes?|offers?|worksheets?|e-?mails?|paperwork))"
    r"|.*?\bto\b(?:\s+[\w$'’-]+){0,6}?\s+dealer(?:s|ships?)?\b",
    re.I | re.S,
)
# negator must touch the term; only auxiliaries/modifiers may sit between
_OUTREACH_NEGATION = re.compile(
    r"\b(?:no|not|never|without|zero|cannot|(?:do|does|did|is|are|was|wo|ca|would|should)n['’]t)"
    r"(?:\s+(?:ever|even|actually|directly|automatically|also|do|does|include[sd]?|offer[sd]?|provide[sd]?"
    r"|perform[sd]?|run|start|any|dealer|dealership|outbound|direct|automated)){0,2}\s*$",
    re.I,
)
_OUTREACH_POST_NEGATION = re.compile(r"\s+(?:(?:is|are)\s+(?:not|never)\b|(?:is|are)n['’]t\b)", re.I)
_OUTREACH_BUYER_MARKER = re.compile(r"\b(?:yourself|your\s+own\s+(?!dealer)\w+)\b", re.I)  # "your own dealer" names the dealer, not the actor
_OUTREACH_SELF_OBJECT = re.compile(  # "We email you when ...", "email your inbox"; not "email you and your dealer"
    r"\s+(?:you|your\s+inbox)\b(?!\s*(?:,|&|and\b|or\b|plus\b|as\s+well\b)|['’])", re.I
)
_JSX_WHITESPACE = re.compile(r"""\{\s*(?:"\s*"|'\s*'|\x60\s*\x60)\s*\}|&nbsp;|&#160;|&#xa0;""", re.I)
# sha256 of the pre-#134 image (`git show fbd8162:apps/web/public/og-image.png`).
_RETIRED_OG_IMAGE_SHA256 = "7c6b3401faeab15dd2420258600923f244ef89c3756ae905a271f003865002b9"
# sha256(IHDR data + inflated IDAT) of the same image; see _png_pixel_sha256.
_RETIRED_OG_IMAGE_PIXEL_SHA256 = "c28b1e8c720641976cc471e6c50f2840fe772f4c70d5fed43328cbb22fafb031"
_PILOT_STATUS_NOTE = "$99 Texas pilot: Not open yet. You can apply."
_START_AUTOPILOT_GUARDED_FILES = (
    ("sample teardown preview and CTA ladder", ("components", "marketing", "SampleTeardownPreview.tsx")),
    ("sample teardown page", ("app", "sample-teardown", "page.tsx")),
    ("post-audit CTA row", ("components", "PublicQuoteAuditWorkbench.tsx")),
    ("audit page path steps", ("app", "audit", "page.tsx")),
)
_JS_STRING_PATTERN = r""""(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\x60(?:\\.|[^\x60\\])*\x60"""
_JS_STRING = re.compile(_JS_STRING_PATTERN)


def _js_string_value(raw: str) -> str:
    if raw.startswith(chr(96)):
        return re.sub(r"\$\{[^{}]*\}", "", raw[1:-1])
    return str(ast.literal_eval(raw))


def _outreach_claims(text: str) -> list[str]:
    """Fail-closed dealer-outreach claims, with no subject inference.

    Every outreach term in a sentence that mentions a dealer is a claim, except: (a) a directly negated
    term, (b) a verb whose clause says "yourself"/"your own", (c) a verb whose direct object is "you"/"your inbox".
    """
    claims = []
    for sentence in _OUTREACH_SENTENCE_SPLIT.split(text):
        if not _OUTREACH_DEALER.search(sentence):
            continue
        edges = [0, *(edge for match in _OUTREACH_CLAUSE_SPLIT.finditer(sentence) for edge in match.span()), len(sentence)]
        spans = list(zip(edges[::2], edges[1::2]))
        negated_verb_span = None
        for term in _OUTREACH_TERM.finditer(sentence):
            if term.group("send") and not _OUTREACH_SEND_TARGET.match(sentence, term.end()):
                continue  # not sent to a dealer: "Submit your dealer quote."
            a, b = next(((a, b) for a, b in spans if a <= term.start() < b), (0, len(sentence)))
            b = max(b, term.end())
            if _OUTREACH_NEGATION.search(sentence[a:term.start()]) or (
                term.group("noun") and _OUTREACH_POST_NEGATION.match(sentence, term.end())
            ):
                if not term.group("noun"):
                    negated_verb_span = (a, b)
                continue  # (a) "No dealer outreach", "doesn't contact dealers", "outreach is not included"
            if term.group().lower().startswith("on") and negated_verb_span == (a, b):
                continue  # (a) "never email your dealer on your behalf"
            if not term.group("noun"):
                if _OUTREACH_BUYER_MARKER.search(sentence[a:b]):
                    continue  # (b) "email your dealer yourself"
                if not term.group("send") and _OUTREACH_SELF_OBJECT.match(sentence, term.end()):
                    continue  # (c) "We email you when your dealer responds."
            claims.append(term.group())
    return claims


def _without_ts_comments(source: str) -> str:
    return re.sub(
        _JS_STRING_PATTERN + r"|//[^\n]*|/\*.*?\*/",
        lambda match: match.group() if match.group()[0] in ('"', "'", chr(96)) else " ",
        source,
        flags=re.S,
    )


def _copy_object(source: str, name: str) -> str:
    match = re.search(r"(?m)^\s*" + re.escape(name) + r":\s*\{", source)
    if match is None:
        return ""
    start = index = match.end()
    depth = 1
    while index < len(source):
        literal = _JS_STRING.match(source, index)
        if literal is not None:
            index = literal.end()
            continue
        depth += (source[index] == "{") - (source[index] == "}")
        if depth == 0:
            return source[start:index]
        index += 1
    return ""


def _copy_values(source: str, sep: str = " ") -> str:
    return sep.join(
        _js_string_value(match.group())
        for match in _JS_STRING.finditer(source)
        if not re.search(r"\bhref:\s*$", source[:match.start()])
    )


class _VisibleJsxText(HTMLParser):
    """Collect JSX text and display attributes, excluding code and style values."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.frames: list[tuple[int, bool]] = []
        self.depth = 0
        self.hidden = False

    def handle_starttag(self, tag, attrs):
        if tag not in {"br", "hr", "img", "input", "meta", "link"}:
            self.frames.append((self.depth, self.hidden))
            self.depth = 0
        self.hidden = self.hidden or tag in {"script", "style"}
        if not self.hidden:
            self.parts.extend(value for key, value in attrs if key in {"alt", "title", "aria-label"} and value and not value.startswith("{"))

    def handle_startendtag(self, tag, attrs):
        self.parts.extend(value for key, value in attrs if key in {"alt", "title", "aria-label"} and value and not value.startswith("{"))

    def handle_endtag(self, tag):
        if self.frames:
            self.depth, self.hidden = self.frames.pop()

    def handle_data(self, data):
        if self.hidden:
            return
        index = 0
        while index < len(data):
            if self.depth and data.startswith("/*", index):
                end = data.find("*/", index + 2)
                index = len(data) if end < 0 else end + 2
                continue
            literal = _JS_STRING.match(data, index) if self.depth else None
            if literal is not None:
                self.parts.append(_js_string_value(literal.group()))
                index = literal.end()
                continue
            char = data[index]
            if char == "{":
                self.depth += 1
            elif char == "}" and self.depth:
                self.depth -= 1
            elif not self.depth:
                self.parts.append(char)
            index += 1


def _visible_jsx_text(source: str) -> str:
    parser = _VisibleJsxText()
    parser.feed(source)
    return "".join(parser.parts)


def _literal_fields(source: str, *names: str) -> str:
    keys = "|".join(re.escape(name) for name in names)
    pattern = re.compile(r"(?:\b(?:" + keys + r")\b|['\"](?:" + keys + r")['\"])\s*:\s*(" + _JS_STRING_PATTERN + r")")
    return " ".join(_js_string_value(match.group(1)) for match in pattern.finditer(_without_ts_comments(source)))


def _visible_svg_text(svg: ET.Element) -> str:
    parts: list[str] = []

    def visit(node: ET.Element, in_text: bool = False) -> None:
        tag = node.tag.rsplit("}", 1)[-1]
        if (
            tag in {"defs", "symbol", "clipPath", "mask", "pattern", "script", "style", "title", "desc"}
            or node.get("display") == "none"
            or node.get("visibility") in {"hidden", "collapse"}
            or re.search(r"display\s*:\s*none|visibility\s*:\s*(?:hidden|collapse)", node.get("style", ""), re.I)
        ):
            return
        in_text = in_text or tag == "text"
        if in_text and node.text:
            parts.append(node.text)
        for child in node:
            visit(child, in_text)
            if in_text and child.tail:
                parts.append(child.tail)

    visit(svg)
    return " ".join(parts)


def _check_public_copy_surfaces(repo_root: Path, home: str, home_copy: str, failures: list[str]) -> int:
    web = repo_root / "apps" / "web"
    hero_copy = _copy_object(_without_ts_comments(home_copy), "hero")
    hero_markup = re.search(r"<main>\s*(<section\b.*?</section>)", home, re.S)
    _expect(bool(hero_copy) and hero_markup is not None, failures, "homepage hero copy section is missing")
    hero_points = re.search(r"const heroTrustPoints\s*=\s*(\[.*?\]);", home, re.S)
    hero_text = " ".join([
        _copy_values(hero_copy),
        _copy_values(_copy_object(_without_ts_comments(home_copy), "productMock")),
        _visible_jsx_text(hero_markup.group(1)) if hero_markup else "",
        _copy_values(hero_points.group(1)) if hero_points else "",
    ])
    surfaces = {"homepage hero": hero_text}
    for name in ("light", "reverse"):
        path = web / "public" / f"otdzen-logo-horizontal-{name}.svg"
        try:
            svg = ET.fromstring(_read_text(path, failures))
            surfaces[f"visible {name} SVG text"] = _visible_svg_text(svg)
        except ET.ParseError:
            failures.append(f"invalid logo SVG: {path.name}")

    surfaces["homepage metadata description"] = _literal_fields(home, "description")
    surfaces["homepage metadata title"] = _literal_fields(home, "title")
    layout = _read_text(web / "src" / "app" / "layout.tsx", failures)
    surfaces["layout descriptions and image alt"] = _literal_fields(layout, "description", "alt")
    surfaces["layout titles"] = _literal_fields(layout, "title")
    seo = _without_ts_comments(_read_text(web / "src" / "lib" / "seo.ts", failures))
    default = re.search(r"\bconst defaultDescription\s*=\s*(" + _JS_STRING_PATTERN + r")", seo)
    surfaces["default SEO description and image alt"] = " ".join([
        _js_string_value(default.group(1)) if default else "", _literal_fields(seo, "alt"),
    ])
    default_title = re.search(r"\bconst defaultTitle\s*=\s*(" + _JS_STRING_PATTERN + r")", seo)
    surfaces["default SEO title"] = " ".join([
        _js_string_value(default_title.group(1)) if default_title else "", _literal_fields(seo, "title"),
    ])
    structured = _read_text(web / "src" / "lib" / "structured-data.ts", failures)
    application = structured.split("export function buildSoftwareApplicationJsonLd()", 1)[-1].split("export function ", 1)[0]
    surfaces["software application description"] = _literal_fields(application, "description")
    manifest = _read_json(web / "public" / "site.webmanifest", failures) or {}
    description = manifest.get("description")
    surfaces["webmanifest description"] = description if isinstance(description, str) else ""
    footer = _read_text(web / "src" / "components" / "MarketingFooter.tsx", failures)
    markup = re.search(r"return\s*\((.*)\);", footer, re.S)
    surfaces["visible marketing footer"] = _visible_jsx_text(markup.group(1)) if markup else ""
    for label, text in surfaces.items():
        _expect(bool(text.strip()), failures, f"{label} is missing")
        for match in _CLAIM_PATTERN.finditer(text):
            failures.append(f"{label} contains forbidden copy: {match.group()}")

    for label, parts in _START_AUTOPILOT_GUARDED_FILES:
        source = _JSX_WHITESPACE.sub(" ", _without_ts_comments(_read_text(web.joinpath("src", *parts), failures)))
        for match in _START_AUTOPILOT_PATTERN.finditer(source):
            failures.append(f"{label} contains forbidden CTA: {match.group()}")

    hero_outreach_text = " | ".join([  # each copy field scans as its own sentence
        _copy_values(hero_copy, " | "),
        _copy_values(_copy_object(_without_ts_comments(home_copy), "productMock"), " | "),
        re.sub(r"\s+", " ", _visible_jsx_text(hero_markup.group(1))) if hero_markup else "",
        _copy_values(hero_points.group(1), " | ") if hero_points else "",
    ])
    for approved in (_APPROVED_PILOT_OUTREACH_CLAUSE, _APPROVED_HERO_ACCEPTED_FORMATS):
        hero_outreach_text = hero_outreach_text.replace(approved, " ")
    for claim in _outreach_claims(hero_outreach_text):
        failures.append(f"homepage hero contains dealer-outreach claim: {claim}")
    terms = _literal_fields(hero_copy, "dealCheckTerms")
    _expect(bool(terms.strip()), failures, "$19 Deal Check terms are missing")
    for claim in _outreach_claims(terms):
        failures.append(f"$19 Deal Check terms contain dealer-outreach claim: {claim}")

    og = web / "public" / "og-image.png"
    try:
        og_bytes = og.read_bytes()
    except FileNotFoundError:
        failures.append(f"missing file: {og}")
    else:
        pixel_digest = _png_pixel_sha256(og_bytes)
        _expect(
            hashlib.sha256(og_bytes).hexdigest() != _RETIRED_OG_IMAGE_SHA256
            and pixel_digest != _RETIRED_OG_IMAGE_PIXEL_SHA256,
            failures,
            "og-image.png is still the pre-#134 image",
        )
        _expect(pixel_digest is not None, failures, "og-image.png is not a readable PNG")
    return len(surfaces)


def _png_pixel_sha256(data: bytes) -> str | None:
    # Hashes IHDR + inflated IDAT, so appended bytes, metadata chunks, IDAT re-chunking and
    # recompression don't hide the retired image. Re-filtering or pixel edits are not caught:
    # a pure-Python unfilter is too slow for a check the test suite runs repeatedly.
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    ihdr = b""
    idat: list[bytes] = []
    offset = 8
    try:
        while offset + 8 <= len(data):
            (length,) = struct.unpack(">I", data[offset : offset + 4])
            chunk_type = data[offset + 4 : offset + 8]
            end = offset + 8 + length
            if end + 4 > len(data):
                break
            chunk = data[offset + 8 : end]
            if chunk_type == b"IHDR":
                ihdr = chunk
            elif chunk_type == b"IDAT":
                idat.append(chunk)
            elif chunk_type == b"IEND":
                break
            offset = end + 4
        if not ihdr or not idat:
            return None
        raw = zlib.decompressobj().decompress(b"".join(idat))
    except (struct.error, zlib.error):
        return None
    return hashlib.sha256(ihdr + raw).hexdigest()


def _check_pilot_status_notes(repo_root: Path) -> PublicLaunchConversionCheck:
    failures: list[str] = []
    web_src = repo_root / "apps" / "web" / "src"

    def source(*parts: str) -> str:
        return _without_ts_comments(_read_text(web_src.joinpath(*parts), failures))

    _expect(
        _PILOT_STATUS_NOTE in source("app", "sample-teardown", "page.tsx"),
        failures,
        "sample teardown page is missing the pilot status note",
    )
    _expect(
        _PILOT_STATUS_NOTE in source("components", "PublicQuoteAuditWorkbench.tsx"),
        failures,
        "post-audit workbench is missing the pilot status note",
    )

    home = source("app", "page.tsx")
    start = home.find('aria-label="Pilot availability"')
    banner = home[start : home.find("</section>", start)] if start >= 0 else ""
    _expect(
        _PILOT_STATUS_NOTE in banner,
        failures,
        "homepage pilot availability banner is missing the pilot status note",
    )

    head, sep, tail = source("components", "PilotProgressPanel.tsx").partition("const engagement = data.engagement;")
    if not sep:
        failures.append("pilot progress panel loaded-state anchor is missing")
    else:
        _expect(
            _PILOT_STATUS_NOTE in head,
            failures,
            "pilot progress panel load-error state is missing the pilot status note",
        )
        _expect(
            _PILOT_STATUS_NOTE in tail,
            failures,
            "pilot progress panel loaded state is missing the pilot status note",
        )

    return PublicLaunchConversionCheck(
        name="pilot_status_notes",
        passed=not failures,
        summary="The $99 pilot not-open note stays on the sample teardown, post-audit workbench, homepage pilot banner, and pilot progress panel.",
        failures=failures,
        details={"pinned_surface_count": 5},
    )


def _check_homepage_sales_rewrite_copy(repo_root: Path) -> PublicLaunchConversionCheck:
    failures: list[str] = []
    home = _read_text(repo_root / "apps" / "web" / "src" / "app" / "page.tsx", failures)
    home_copy = _read_text(repo_root / "apps" / "web" / "src" / "content" / "marketingCopy.ts", failures)
    combined = f"{home}\n{home_copy}"

    required_markers = (
        "homePageCopy",
        "BEFORE YOU VISIT THE DEALER · CLEAN OTD FIRST",
        "See the real price. Counter with confidence.",
        "Upload a dealer quote and see the real out-the-door price before you walk in.",
        "OTDZEN reads your dealer quote, flags fees in plain English",
        "Start deal check · $19",
        "Create a free account, upload your dealer quotes, and compare them on the clean out-the-door number.",
        "Upload my quote",
        "Apply for the $99 Texas pilot",
        "No dealer kickbacks. No hidden contact sharing. No money, credit, or signature moves without your approval.",
        "THE CLEAN-NUMBER ADVANTAGE",
        "Stop guessing if it’s a good deal.",
        "Not a lead form. Not dealer-paid. Not a black-box chatbot.",
        "Know the real number",
        "Keep your contact info private",
        "Approve only what matters",
        "QUOTE SCAN",
        "FEE FLAGS",
        "CLEAN OTD LEADERBOARD",
        "APPROVAL GATES",
        "Clean OTD comparison",
        "BEST CLEAN OFFER",
        "Approval needed",
        "Dealer wants a refundable deposit to hold inbound inventory.",
        "Conversation summary",
        "WHY BUYERS USE OTDZEN",
        "The monthly payment is not the deal. The out-the-door price is.",
        "Before you sign, check the clean number.",
        "OTDZEN is buyer-paid and dealer-independent. Sensitive actions stay gated until you approve them.",
        "Dealer outreach is only part of the $99 Texas pilot (apply, not yet open).",
        "$99 Texas pilot: Not open yet. You can apply.",
    )
    for required in required_markers:
        _expect(required in home_copy, failures, f"homepage sales copy deck missing marker: {required}")

    guarded_surface_count = _check_public_copy_surfaces(repo_root, home, home_copy, failures)

    steps_match = re.search(r"\bcleanNumber:\s*\{.*?\bsteps:\s*\[(.*?)\]", home_copy, re.S)
    clean_number_steps = steps_match.group(1) if steps_match is not None else ""
    _expect('"Counters you send"' in clean_number_steps, failures, "Clean Number steps must include Counters you send")
    _expect('"Autopilot counters"' not in clean_number_steps, failures, "Clean Number steps still promise Autopilot counters")

    render_bindings = (
        "homePageCopy.hero.eyebrow",
        "homePageCopy.hero.headline",
        "homePageCopy.hero.subheadline",
        "homePageCopy.hero.body",
        'sourceSection="home_hero"',
        "pricingPackage={{ ...dealCheckPackage, cta_label: homePageCopy.hero.primaryCta.label }}",
        "homePageCopy.hero.primaryCta.label",
        "homePageCopy.hero.ctaBoundary.accountRequired",
        "homePageCopy.hero.ctaBoundary.dealCheckTerms",
        "homePageCopy.hero.ctaBoundary.pilotStatus",
        "href={homePageCopy.hero.secondaryCta.href}",
        "homePageCopy.hero.secondaryCta.label",
        "href={homePageCopy.hero.tertiaryCta.href}",
        "homePageCopy.hero.tertiaryCta.label",
        "homePageCopy.hero.trustRow",
        'tier.id === "autopilot_buy" ? "$99 Texas pilot (apply, not yet open)" : tier.name',
        "homePageCopy.cleanNumber.eyebrow",
        "homePageCopy.cleanNumber.heading",
        "homePageCopy.cleanNumber.body",
        "homePageCopy.cleanNumber.steps.map",
        "homePageCopy.cleanNumber.supportingLine",
        "homePageCopy.proofCards.map",
        "homePageCopy.productMock.signals.map",
        "homePageCopy.productMock.comparison.requestLabel",
        "homePageCopy.productMock.comparison.heading",
        "homePageCopy.productMock.comparison.badge",
        "homePageCopy.productMock.comparison.offers.map",
        "homePageCopy.productMock.approval.title",
        "homePageCopy.productMock.approval.body",
        "homePageCopy.productMock.approval.explainer",
        "homePageCopy.productMock.conversation.title",
        "homePageCopy.productMock.conversation.lines.map",
        "homePageCopy.education.eyebrow",
        "homePageCopy.education.heading",
        "homePageCopy.education.body",
        "homePageCopy.education.bullets.map",
        "homePageCopy.finalCta.heading",
        "homePageCopy.finalCta.body",
        "href={homePageCopy.finalCta.primaryCta.href}",
        "homePageCopy.finalCta.primaryCta.label",
        "href={homePageCopy.finalCta.secondaryCta.href}",
        "homePageCopy.finalCta.secondaryCta.label",
        "homePageCopy.finalCta.trustMicrocopy",
        "homePageCopy.finalCta.pilotStatus",
    )
    for binding in render_bindings:
        _expect(binding in home, failures, f"homepage does not render copy binding: {binding}")

    primary = home.find('sourceSection="home_hero"')
    secondary = home.find("homePageCopy.hero.secondaryCta.label")
    tertiary = home.find("homePageCopy.hero.tertiaryCta.label")
    pilot_banner = home.find('aria-label="Pilot availability"')
    deal_check_primary = 0 <= primary < secondary < tertiary < pilot_banner
    _expect(deal_check_primary, failures, "home Deal Check, free quote audit, pilot link, and separate pilot banner are out of order")

    h1_count = home.count("<h1")
    _expect(h1_count == 1, failures, f"homepage must keep exactly one h1 in page structure, found {h1_count}")

    for forbidden in (
        "Public Launch Path",
        "Public launch path",
        "guaranteed savings",
        "save thousands",
        "dealer-proof",
        "fully autonomous live negotiation",
        "voice surfaces",
    ):
        _expect(forbidden.lower() not in combined.lower(), failures, f"homepage sales rewrite contains forbidden copy: {forbidden}")

    return PublicLaunchConversionCheck(
        name="homepage_sales_rewrite_copy",
        passed=not failures,
        summary="Homepage sales copy leads with clean OTD, privacy, approval gates, buyer education, and the final quote-upload CTA.",
        failures=failures,
        details={
            "h1_count": h1_count,
            "deal_check_primary": deal_check_primary,
            "render_binding_count": len(render_bindings),
            "required_marker_count": len(required_markers),
            "guarded_surface_count": guarded_surface_count,
        },
    )


def _check_public_marketing_entrypoints(repo_root: Path) -> PublicLaunchConversionCheck:
    failures: list[str] = []
    home = _read_text(repo_root / "apps" / "web" / "src" / "app" / "page.tsx", failures)
    home_copy = _read_text(repo_root / "apps" / "web" / "src" / "content" / "marketingCopy.ts", failures)
    home_public_surface = f"{home}\n{home_copy}"
    header = _read_text(repo_root / "apps" / "web" / "src" / "components" / "MarketingHeader.tsx", failures)
    footer = _read_text(repo_root / "apps" / "web" / "src" / "components" / "MarketingFooter.tsx", failures)
    mobile_menu = _read_text(repo_root / "apps" / "web" / "src" / "components" / "MarketingMobileMenu.tsx", failures)
    checkout_button = _read_text(
        repo_root
        / "apps"
        / "web"
        / "src"
        / "components"
        / "PackageCheckoutButton.tsx",
        failures,
    )

    for required in (
        "Upload my quote",
        'href: "/audit"',
        "homePageCopy.hero.secondaryCta.href",
        "launchPricing",
        "publicLaunchPricingPackages",
        "<PackageCheckoutButton pricingPackage={tier} fullWidth />",
        'sourceSection="home_pricing_card"',
    ):
        _expect(required in home_public_surface, failures, f"homepage missing public launch conversion marker: {required}")

    for required in (
        '"deal_check_pass", "closing_shield_only"',
        'fetch("/api/checkout-sessions"',
        "pricingPackage.href",
        "{pricingPackage.cta_label}",
    ):
        _expect(
            required in checkout_button,
            failures,
            f"package checkout button missing canonical CTA marker: {required}",
        )

    pricing = _read_json(repo_root / "packages" / "core" / "launch_pricing.json", failures)
    pricing_ctas: dict[str, dict[str, Any]] = {}
    for pricing_package in (pricing or {}).get("packages", []):
        if not isinstance(pricing_package, dict) or pricing_package.get("availability") == "later":
            continue
        package_id = str(pricing_package.get("id") or "")
        cta_label = str(pricing_package.get("cta_label") or "")
        href = str(pricing_package.get("href") or "")
        pricing_ctas[package_id] = {"cta_label": cta_label, "href": href}
        _expect(bool(cta_label), failures, f"{package_id} missing canonical cta_label")
        _expect(bool(href), failures, f"{package_id} missing canonical href")
        _expect("/checkout" not in href, failures, f"{package_id} CTA must not point at checkout in public launch phase")
        _expect("/payments" not in href, failures, f"{package_id} CTA must not point at payments in public launch phase")

    for label, source in {
        "MarketingHeader.tsx": header,
        "MarketingFooter.tsx": footer,
        "MarketingMobileMenu.tsx": mobile_menu,
    }.items():
        _expect('href="/audit"' in source, failures, f"{label} must link to the public quote audit")

    _expect("Free quote audit" in footer, failures, "footer must keep public quote audit entrypoint")
    _expect("Sign in" in header, failures, "header must keep buyer sign-in access")

    return PublicLaunchConversionCheck(
        name="public_marketing_entrypoints",
        passed=not failures,
        summary="Homepage, header, mobile menu, and footer keep visible paths into the public audit and buyer workspace.",
        failures=failures,
        details={"pricing_ctas": pricing_ctas},
    )


def _check_wow_funnel_public_pages(repo_root: Path) -> PublicLaunchConversionCheck:
    failures: list[str] = []
    home = _read_text(repo_root / "apps" / "web" / "src" / "app" / "page.tsx", failures)
    home_copy = _read_text(repo_root / "apps" / "web" / "src" / "content" / "marketingCopy.ts", failures)
    sample_page = _read_text(repo_root / "apps" / "web" / "src" / "app" / "sample-teardown" / "page.tsx", failures)
    fee_page = _read_text(repo_root / "apps" / "web" / "src" / "app" / "dealer-fee-checker" / "page.tsx", failures)
    calculator_page = _read_text(repo_root / "apps" / "web" / "src" / "app" / "out-the-door-price-calculator" / "page.tsx", failures)
    sample_fixture = _read_text(repo_root / "apps" / "web" / "src" / "lib" / "marketing" / "sampleTeardown.ts", failures)
    sample_components = _read_text(
        repo_root / "apps" / "web" / "src" / "components" / "marketing" / "SampleTeardownPreview.tsx",
        failures,
    )
    calculator_component = _read_text(
        repo_root / "apps" / "web" / "src" / "components" / "marketing" / "OtdCalculator.tsx",
        failures,
    )
    tracked_link = _read_text(
        repo_root / "apps" / "web" / "src" / "components" / "marketing" / "MarketingTrackedLink.tsx",
        failures,
    )
    growth_events = _read_text(repo_root / "apps" / "web" / "src" / "lib" / "growth-events.ts", failures)
    sitemap = _read_text(repo_root / "apps" / "web" / "src" / "app" / "sitemap.ts", failures)
    robots = _read_text(repo_root / "apps" / "web" / "src" / "app" / "robots.ts", failures)
    footer = _read_text(repo_root / "apps" / "web" / "src" / "components" / "MarketingFooter.tsx", failures)
    trust_page = _read_text(repo_root / "apps" / "web" / "src" / "app" / "trust" / "page.tsx", failures)

    homepage_surface = f"{home}\n{home_copy}\n{sample_components}"
    teardown_surface = f"{sample_page}\n{sample_components}\n{sample_fixture}"
    fee_surface = f"{fee_page}\n{sample_components}\n{sample_fixture}"
    calculator_surface = f"{calculator_page}\n{calculator_component}"
    public_wow_surface = "\n".join([homepage_surface, teardown_surface, fee_surface, calculator_surface])

    for required in (
        "SEE THE QUOTE TEARDOWN HAPPEN",
        "A dealer worksheet goes in. A clean OTD board comes out.",
        "Most dealer quotes are hard to compare on purpose or by habit",
        "homePageCopy.teardownDemo.steps.map",
        "homePageCopy.teardownDemo.proofCards.map",
        "Sample teardown: Dealer add-ons surfaced",
        "Sample teardown: Monthly payment reframed",
        "Sample teardown: Missing VIN flagged",
        "Run sample teardown",
        "Upload my quote",
        "SampleTeardownPreview compact",
    ):
        _expect(required in homepage_surface, failures, f"homepage WOW module missing marker: {required}")

    for required in (
        "export const sampleTeardown",
        "2025 Toyota Camry XSE AWD",
        "Dealer worksheet PDF",
        "displayedOtd: 42_504",
        "cleanOtd: 41_960",
        "Protection package",
        "Accessory bundle",
        "Finance-conditioned rebate",
        "Missing VIN/stock",
        "Thanks - please confirm the itemized out-the-door price",
    ):
        _expect(required in sample_fixture, failures, f"sample teardown fixture missing marker: {required}")

    for required in (
        "Sample Quote Teardown | OTDZEN",
        "Watch a messy dealer quote become a clean OTD board.",
        "Sample data only. No savings guarantee. Real audits depend on the quote details you upload.",
        "FeeFlagGrid",
        "LeaderboardPreview",
        "CounterDraftCard",
        "ApprovalWallMini",
        "Try it on your quote before the dealer visit.",
        "ReferralCta",
    ):
        _expect(required in teardown_surface, failures, f"sample teardown page missing marker: {required}")

    for required in (
        "Dealer Fee Checker | OTDZEN",
        "Upload a dealer quote and see add-ons, conditions, and unclear fees before the dealership visit.",
        "Check dealer fees before they become your deal.",
        "Doc fee",
        "Dealer-installed accessories",
        "Protection package",
        "VIN etching",
        "Nitrogen/tint bundles",
        "Finance-conditioned rebates",
        "Tax, title, registration",
        "Mandatory, optional, suspicious, or unclear.",
        "Sample fee flag",
        "FAQ",
    ):
        _expect(required in fee_surface, failures, f"dealer fee checker missing marker: {required}")

    for required in (
        "Out-the-Door Price Calculator | OTDZEN",
        "Estimate a car's out-the-door price and upload a dealer quote for a clean OTD breakdown.",
        "Estimate the real price before the dealership visit.",
        "Sale price",
        "Dealer add-ons",
        "Doc fee",
        "Taxes estimate",
        "Title/registration estimate",
        "Rebates/incentives",
        "Other fees",
        "Estimated OTD",
        "Dealer-controlled fees subtotal",
        "Conditions and clarifications checklist",
        "This is an estimate, not tax, legal, or financing advice. Upload the actual quote for a cleaner breakdown.",
        "aria-label={field.label}",
        "values.salePrice +",
        "values.dealerAddons + values.docFee + values.otherFees",
    ):
        _expect(required in calculator_surface, failures, f"OTD calculator missing marker: {required}")

    for route in ("/sample-teardown", "/dealer-fee-checker", "/out-the-door-price-calculator"):
        _expect(route in sitemap, failures, f"sitemap missing public WOW route: {route}")
        _expect(route in robots, failures, f"robots allowlist missing public WOW route: {route}")
        _expect(route in footer or route in home, failures, f"public WOW route missing footer/homepage discovery link: {route}")

    _expect("/sample-teardown" in trust_page, failures, "trust center must link to sample teardown/approval explanation")

    expected_events = (
        "homepage_sample_teardown_click",
        "homepage_upload_quote_click",
        "sample_teardown_view",
        "sample_teardown_step_view",
        "sample_teardown_complete",
        "sample_teardown_upload_click",
        "dealer_fee_checker_view",
        "dealer_fee_checker_upload_click",
        "otd_calculator_view",
        "otd_calculator_calculate",
        "otd_calculator_upload_click",
        "teardown_card_click",
        "post_audit_save_workspace_click",
        "post_audit_upload_another_click",
        "post_audit_autopilot_click",
        "referral_cta_click",
        "pricing_plan_click",
    )
    for event_name in expected_events:
        _expect(event_name in growth_events, failures, f"WOW funnel analytics event missing: {event_name}")

    for property_name in ("route", "source_section", "visitor_state", "sample_vehicle", "plan_id"):
        _expect(property_name in growth_events, failures, f"WOW funnel analytics property missing: {property_name}")

    for forbidden in (
        "raw_quote",
        "raw_text",
        "quote_text",
        "uploaded_file_name",
        "file_name",
        "buyer_email",
        "buyer_phone",
        "dealer_message_body",
    ):
        _expect(forbidden not in growth_events.lower(), failures, f"growth event helper allows unsafe property marker: {forbidden}")

    _expect("trackGrowthEvent(eventName, eventProperties)" in tracked_link, failures, "tracked marketing links must use growth-events helper")
    _expect("trackGrowthEvent(growthEvents.OTD_CALCULATOR_CALCULATE" in calculator_component, failures, "calculator calculate action must use growth-events helper")

    h1_counts = {
        "/sample-teardown": sample_page.count("<h1"),
        "/dealer-fee-checker": fee_page.count("<h1"),
        "/out-the-door-price-calculator": calculator_page.count("<h1"),
    }
    for route, count in h1_counts.items():
        _expect(count == 1, failures, f"{route} must render exactly one h1 in page structure, found {count}")

    for forbidden in (
        "guaranteed savings",
        "save thousands",
        "dealer-proof",
        "autonomous voice",
        "used-car inspection",
        "Dealers hate this",
        "getting ripped off",
    ):
        _expect(forbidden.lower() not in public_wow_surface.lower(), failures, f"WOW funnel contains unsupported copy: {forbidden}")

    return PublicLaunchConversionCheck(
        name="wow_funnel_public_pages",
        passed=not failures,
        summary="Homepage WOW module, sample teardown, fee checker, calculator, static fixture, SEO links, and privacy-safe analytics are present.",
        failures=failures,
        details={
            "route_count": 3,
            "h1_counts": h1_counts,
            "analytics_event_count": len(expected_events),
        },
    )


def _check_growth_funnel_hardening(repo_root: Path) -> PublicLaunchConversionCheck:
    failures: list[str] = []
    home = _read_text(repo_root / "apps" / "web" / "src" / "app" / "page.tsx", failures)
    home_copy = _read_text(repo_root / "apps" / "web" / "src" / "content" / "marketingCopy.ts", failures)
    audit_page = _read_text(repo_root / "apps" / "web" / "src" / "app" / "audit" / "page.tsx", failures)
    workbench = _read_text(repo_root / "apps" / "web" / "src" / "components" / "PublicQuoteAuditWorkbench.tsx", failures)
    trust_page = _read_text(repo_root / "apps" / "web" / "src" / "app" / "trust" / "page.tsx", failures)
    dashboard = _read_text(repo_root / "apps" / "web" / "src" / "app" / "app" / "page.tsx", failures)
    auth_page = _read_text(repo_root / "apps" / "web" / "src" / "app" / "auth" / "page.tsx", failures)
    growth_events = _read_text(repo_root / "apps" / "web" / "src" / "lib" / "growth-events.ts", failures)
    pricing = _read_json(repo_root / "packages" / "core" / "launch_pricing.json", failures) or {}
    public_surface = "\n".join([home, home_copy, audit_page, workbench, trust_page, dashboard, auth_page, growth_events])

    for required in (
        "Accepted formats: PDF, screenshot, dealer email, worksheet, or pasted offer.",
        "First teardown can run without a buyer account. Create a workspace only when you want to save or compare quotes. The $99 Texas pilot (apply, not yet open) also starts from a workspace.",
        "First teardown can run without a buyer account. No dealer outreach starts from this audit.",
        "Preparing your clean OTD breakdown...",
        "We could not read enough pricing detail to compare this offer. Paste the itemized quote text or ask the dealer for a written itemized OTD quote.",
        "Save this teardown to a workspace when you want to compare more quotes or keep the approval trail.",
    ):
        _expect(required in public_surface, failures, f"growth funnel missing audit boundary copy: {required}")

    for required in (
        "Best when you have one dealer quote and want to know if it is real.",
        "Best when you want a saved compare board without dealer outreach.",
        "Best when you are about to sign, pay, apply, or accept final terms.",
        "Best when you want OTDZEN to run the written dealer negotiation loop.",
    ):
        _expect(required in json.dumps(pricing), failures, f"pricing missing buyer-moment label: {required}")

    expected_prices = {
        "free_quote_audit": "$0",
        "deal_check_pass": "$19",
        "closing_shield_only": "$29",
        "autopilot_buy": "$99",
    }
    packages = {
        str(pricing_package.get("id")): pricing_package
        for pricing_package in pricing.get("packages", [])
        if isinstance(pricing_package, dict)
    }
    for package_id, expected_price in expected_prices.items():
        actual_price = packages.get(package_id, {}).get("price_label")
        _expect(actual_price == expected_price, failures, f"{package_id} price changed from {expected_price} to {actual_price}")

    for required in (
        "What stays buyer-controlled",
        "OTDZEN can organize quotes, compare true totals, and prepare digital counters. It does not move money, credit, identity, title, trade, contract, or signature steps without explicit buyer approval.",
        "Request itemized OTD",
        "Flag suspicious fees",
        "Compare clean OTD",
        "Draft digital counters",
        "Keep quote evidence",
        "Release direct identity",
        "Authorize deposit/payment",
        "Submit credit application",
        "Accept contract/signature terms",
        "Move title/trade commitments",
        "Audit my quote",
        "Create buyer workspace",
        "OTDZEN identifies itself as an AI-assisted buying desk. It does not impersonate the buyer or cross approval boundaries.",
    ):
        _expect(required in public_surface, failures, f"trust center missing approval-boundary copy: {required}")

    for required in (
        "Start with one written quote.",
        "Upload a dealer worksheet, email, screenshot, or pasted offer. OTDZEN will turn it into a clean OTD breakdown and show what to question next.",
        "Upload quote",
        "Create vehicle request",
    ):
        _expect(required in dashboard or required in home_copy, failures, f"dashboard missing task-first empty state copy: {required}")

    for required in (
        "Sign in",
        "Create account",
        "Continue with Apple",
        "Continue with Google",
        'action="/api/buyer-session"',
        'name="password"',
        'name="email"',
        "BuyerAuthHiddenFields",
        "Forgot your password?",
        "OTDZEN owns your buyer workspace, requests, approvals, Stripe state, and audit trail.",
    ):
        _expect(required in auth_page, failures, f"auth page missing buyer-safe helper copy: {required}")

    reset_page = _read_text(
        repo_root / "apps" / "web" / "src" / "app" / "auth" / "reset" / "page.tsx",
        failures,
    )
    for required in (
        'action="/api/buyer-session"',
        'name="token"',
        'name="password"',
        '"reset-confirm"',
    ):
        _expect(required in reset_page, failures, f"reset page missing password reset marker: {required}")

    for required in (
        "landing_cta_click",
        "homepage_sample_teardown_click",
        "homepage_upload_quote_click",
        "sample_teardown_view",
        "sample_teardown_upload_click",
        "dealer_fee_checker_view",
        "dealer_fee_checker_upload_click",
        "otd_calculator_view",
        "otd_calculator_calculate",
        "otd_calculator_upload_click",
        "teardown_card_click",
        "referral_cta_click",
        "quote_audit_view",
        "quote_upload_start",
        "quote_upload_success",
        "quote_parse_completed",
        "quote_parse_failed",
        "clean_otd_viewed",
        "package_interest_start",
        "package_interest_completed",
        "route",
        "source_section",
        "sample_vehicle",
        "plan_id",
        "allowedGrowthEventProperties",
        "file_type_category",
        "file_size_bucket",
        "parse_confidence_bucket",
        "error_code",
        "device_category",
        "viewport_bucket",
        "trackGrowthEvent",
    ):
        _expect(required in growth_events, failures, f"privacy-aware growth events missing marker: {required}")

    for forbidden in (
        "raw_quote",
        "raw_text",
        "vin",
        "buyer_email",
        "buyer_phone",
        "dealer_message_body",
        "file_name",
    ):
        _expect(forbidden not in growth_events.lower(), failures, f"growth event helper allows unsafe property marker: {forbidden}")

    return PublicLaunchConversionCheck(
        name="growth_funnel_hardening",
        passed=not failures,
        summary="Public funnel copy, pricing buyer moments, trust boundaries, dashboard empty states, and privacy-safe analytics hooks are present.",
        failures=failures,
        details={
            "pricing_package_count": len(packages),
            "allowed_growth_property_count": 26,
        },
    )


def _check_public_launch_copy_guardrails(repo_root: Path) -> PublicLaunchConversionCheck:
    failures: list[str] = []
    checked_sources = {
        "page.tsx": _read_text(repo_root / "apps" / "web" / "src" / "app" / "page.tsx", failures),
        "marketingCopy.ts": _read_text(repo_root / "apps" / "web" / "src" / "content" / "marketingCopy.ts", failures),
        "audit/page.tsx": _read_text(repo_root / "apps" / "web" / "src" / "app" / "audit" / "page.tsx", failures),
        "sample-teardown/page.tsx": _read_text(repo_root / "apps" / "web" / "src" / "app" / "sample-teardown" / "page.tsx", failures),
        "dealer-fee-checker/page.tsx": _read_text(repo_root / "apps" / "web" / "src" / "app" / "dealer-fee-checker" / "page.tsx", failures),
        "out-the-door-price-calculator/page.tsx": _read_text(repo_root / "apps" / "web" / "src" / "app" / "out-the-door-price-calculator" / "page.tsx", failures),
        "sampleTeardown.ts": _read_text(repo_root / "apps" / "web" / "src" / "lib" / "marketing" / "sampleTeardown.ts", failures),
        "SampleTeardownPreview.tsx": _read_text(
            repo_root / "apps" / "web" / "src" / "components" / "marketing" / "SampleTeardownPreview.tsx",
            failures,
        ),
        "OtdCalculator.tsx": _read_text(
            repo_root / "apps" / "web" / "src" / "components" / "marketing" / "OtdCalculator.tsx",
            failures,
        ),
        "PublicQuoteAuditWorkbench.tsx": _read_text(
            repo_root / "apps" / "web" / "src" / "components" / "PublicQuoteAuditWorkbench.tsx",
            failures,
        ),
        "requests/new/page.tsx": _read_text(repo_root / "apps" / "web" / "src" / "app" / "app" / "requests" / "new" / "page.tsx", failures),
        "requests/[id]/page.tsx": _read_text(repo_root / "apps" / "web" / "src" / "app" / "app" / "requests" / "[id]" / "page.tsx", failures),
        "launch_pricing.json": _read_text(repo_root / "packages" / "core" / "launch_pricing.json", failures),
        "DealCheckPricingDetails.tsx": _read_text(
            repo_root / "apps" / "web" / "src" / "components" / "marketing" / "DealCheckPricingDetails.tsx",
            failures,
        ),
    }

    forbidden_phrases = (
        "$299",
        "per month",
        "monthly subscription",
        "monthly plan",
        "subscription is required",
        "subscription-first",
        "guaranteed savings",
        "autonomous voice",
        "broker/concierge",
        "disabled channels",
        "channels are globally disabled",
        "all channels disabled",
        "production email disabled",
        "fully autonomous live negotiation",
        "voice surfaces",
        "sends to dealers",
        "pasted text is free",
        "pasting the text of an offer uses no scan",
    )
    for label, source in checked_sources.items():
        lowered = source.lower()
        for forbidden in forbidden_phrases:
            _expect(forbidden.lower() not in lowered, failures, f"{label} contains forbidden public launch copy: {forbidden}")

    for required in (
        "No subscription required.",
        "No dealer kickbacks.",
    ):
        _expect(required in checked_sources["launch_pricing.json"], failures, f"launch pricing missing brand/pricing guardrail: {required}")
        _expect(required in checked_sources["PublicQuoteAuditWorkbench.tsx"], failures, f"public audit workbench missing brand/pricing guardrail: {required}")

    deal_check_required = (
        "Up to 5 scans. Each uploaded file (PDF, photo, email, or text file) = 1 scan.",
        "One vehicle, up to 5 scans (1 uploaded file = 1 scan); workspace available for at least 30 days",
        "Each uploaded file uses 1 of your 5 scans, no matter how many pages it has.",
    )
    for required in deal_check_required:
        _expect(
            required in checked_sources["DealCheckPricingDetails.tsx"],
            failures,
            f"$19 Deal Check Pass copy missing approved scan wording: {required}",
        )

    return PublicLaunchConversionCheck(
        name="public_launch_copy_guardrails",
        passed=not failures,
        summary="Public launch copy stays aligned with brand language, current pricing, and the channel-runtime boundary.",
        failures=failures,
        details={
            "forbidden_phrase_count": len(forbidden_phrases),
            "deal_check_required_phrase_count": len(deal_check_required),
        },
    )


def _check_founding_interest_capture(repo_root: Path) -> PublicLaunchConversionCheck:
    failures: list[str] = []
    home = _read_text(repo_root / "apps" / "web" / "src" / "app" / "page.tsx", failures)
    form = _read_text(repo_root / "apps" / "web" / "src" / "components" / "FoundingAccessForm.tsx", failures)
    proxy = _read_text(repo_root / "apps" / "web" / "src" / "app" / "api" / "[...path]" / "route.ts", failures)
    api = _read_text(repo_root / "services" / "api" / "main.py", failures)
    models = _read_text(repo_root / "packages" / "db" / "models.py", failures)
    schemas = _read_text(repo_root / "packages" / "schemas" / "core.py", failures)

    for required in (
        "FoundingAccessForm",
        "<FoundingAccessForm packages={publicLaunchPricingPackages} />",
    ):
        _expect(required in home, failures, f"homepage missing founding access form marker: {required}")

    for required in (
        "Request founding access\n          </h3>",
        "/api/launch-interest",
        "package_id: packageId",
        "zip_or_state: zipOrState",
        "vehicle_year_make_model: vehicleYearMakeModel",
        'pricingPackage.availability === "waitlist"',
        "not open for checkout yet",
        "No payment was collected.",
        "No subscription was started.",
        "No dealer outreach starts from this form.",
    ):
        _expect(required in form, failures, f"founding access form missing marker: {required}")

    for forbidden in (
        "Pay now",
        "Subscribe",
        "Card required",
        "Limited time",
        "Guaranteed savings",
        "Join the waitlist",
        "on the waitlist",
        "$99",
    ):
        _expect(forbidden.lower() not in form.lower(), failures, f"founding access form contains pressure/payment copy: {forbidden}")

    for required in (
        "LaunchInterest",
        "load_public_launch_package_ids",
        "launch_interest_submitted",
        "No payment was collected",
        "No subscription was started",
        "no_checkout_started",
    ):
        _expect(required in api, failures, f"launch interest API missing marker: {required}")

    for required in (
        "class LaunchInterest",
        "uq_launch_interests_email_package",
        "normalized_email",
        "package_id",
        "metadata_json",
    ):
        _expect(required in models, failures, f"launch interest model missing marker: {required}")

    for required in (
        "class LaunchInterestCreate",
        "class LaunchInterestOut",
        "no_payment_collected",
        "no_subscription_started",
        "no_checkout_started",
    ):
        _expect(required in schemas, failures, f"launch interest schema missing marker: {required}")

    _expect("/^launch-interest$/" in proxy, failures, "Next API proxy must allow POST /api/launch-interest")

    return PublicLaunchConversionCheck(
        name="founding_interest_capture",
        passed=not failures,
        summary="Homepage exposes a non-checkout founding package interest form backed by durable, idempotent API capture.",
        failures=failures,
        details={"route": "/api/launch-interest", "event_name": "launch_interest_submitted"},
    )


def _check_founding_interest_operator_visibility(repo_root: Path) -> PublicLaunchConversionCheck:
    failures: list[str] = []
    api = _read_text(repo_root / "services" / "api" / "main.py", failures)
    schemas = _read_text(repo_root / "packages" / "schemas" / "core.py", failures)
    proxy = _read_text(repo_root / "apps" / "web" / "src" / "app" / "api" / "[...path]" / "route.ts", failures)
    page = _read_text(repo_root / "apps" / "web" / "src" / "app" / "app" / "admin" / "analytics" / "page.tsx", failures)
    component = _read_text(repo_root / "apps" / "web" / "src" / "components" / "OperatorLaunchInterestSummary.tsx", failures)
    queue_component = _read_text(repo_root / "apps" / "web" / "src" / "components" / "OperatorLaunchInterestQueue.tsx", failures)
    tests = _read_text(repo_root / "test_launch_interest.py", failures)

    for required in (
        "/api/admin/launch-interest/summary",
        "/api/admin/launch-interest",
        "/api/admin/launch-interest/{interest_id}",
        "response_model=LaunchInterestSummaryOut",
        "response_model=LaunchInterestListOut",
        "response_model=LaunchInterestQueueItemOut",
        "require_operator(request)",
        "mask_launch_interest_email",
        "zip_prefix",
        "idempotent_update_count",
        "launch_interest.status_changed",
        "launch_interest.note_changed",
        "launch_interest_operator_updated",
        "evaluate_launch_interest_readiness",
        "build_launch_interest_prep_pack",
        "build_launch_interest_invite_template",
        "launch_interest_priority_key",
        "launch_ready",
        "launch_readiness_score",
        "launch_readiness_reasons",
        "launch_prep_pack",
        "launch_invite_template",
    ):
        _expect(required in api, failures, f"launch interest operator API missing marker: {required}")

    for required in (
        "class LaunchInterestSummaryOut",
        "class LaunchInterestRecentSubmissionOut",
        "class LaunchInterestPrepPackOut",
        "class LaunchInterestInviteTemplateOut",
        "class LaunchInterestListOut",
        "class LaunchInterestQueueItemOut",
        "class LaunchInterestUpdateRequest",
        "LaunchInterestStatus",
        "masked_email",
        "internal_note",
        "reviewed_at",
        "launch_ready",
        "launch_readiness_score",
        "launch_readiness_reasons",
        "launch_prep_pack",
        "launch_invite_template",
        "invite_subject",
        "invite_preview",
        "safety_boundary",
        "no_email_draft_generated",
        "no_invite_sent",
        "no_send_capability_exists",
        "no_email_draft_created",
        "no_email_provider_integration",
        "no_email_generation_job_created",
        "no_notification_record_created",
        "no_queue_execution",
        "no_checkout_started",
        "no_payment_collected",
        "no_subscription_started",
        "no_dealer_outreach_started",
        "no_stripe_runtime_used",
        "no_checkout_session_created",
        "no_outbound_email_campaign_started",
    ):
        _expect(required in schemas, failures, f"launch interest operator schema missing marker: {required}")

    _expect("/^admin\\/launch-interest\\/summary$/" in proxy, failures, "Next API proxy must allow GET /api/admin/launch-interest/summary")
    _expect("/^admin\\/launch-interest$/" in proxy, failures, "Next API proxy must allow GET /api/admin/launch-interest")
    _expect("/^admin\\/launch-interest\\/\\d+$/" in proxy, failures, "Next API proxy must allow PATCH /api/admin/launch-interest/:id")
    _expect("OperatorLaunchInterestSummary" in page, failures, "operator analytics page must render launch interest summary")
    _expect("OperatorLaunchInterestQueue" in page, failures, "operator analytics page must render launch interest queue")

    for required in (
        "Founding access interest",
        "Package demand",
        "early buyer signals",
        "Interest only - no payment collected",
        "No checkout session created",
        "No outbound email campaign started",
        "Masked contact and redacted location only",
        "not an outreach list",
    ):
        _expect(required in component, failures, f"launch interest operator component missing marker: {required}")

    for required in (
        "Founding access queue",
        "Review status",
        "Internal notes",
        "Launch interest",
        "No outbound email",
        "No dealer outreach",
        "Launch Readiness Score",
        "Readiness Reasons",
        "Launch Ready",
        "Priority Queue",
        "No automation",
        "No notifications",
        "No email generation",
        "No queue execution",
        "Invite Prep Summary",
        "Package Interest",
        "Buyer Context",
        "Vehicle/timing signals",
        "Recommended Manual Next Step",
        "No Send Safety Status",
        "No email draft generated",
        "No invite sent",
        "No checkout started",
        "No dealer outreach started",
        "Founding Access Invite Template",
        "Design-gated preview only",
        "Invite Subject",
        "Invite Preview",
        "Package Summary",
        "What Happens Next",
        "Safety Boundary",
        "Template inputs",
        "No email draft created",
        "No email provider integration",
        "No email generation job",
        "No notification record",
        "No queue execution",
        "No payment collected",
        "No subscription started",
        "No Stripe runtime used",
        "method: \"PATCH\"",
        "/api/admin/launch-interest/",
    ):
        _expect(required in queue_component, failures, f"launch interest queue component missing marker: {required}")

    for forbidden in (
        "email blast",
        "lead resale",
        "dealer lead",
        "Pay now",
        "Checkout now",
    ):
        _expect(forbidden.lower() not in component.lower(), failures, f"launch interest operator component contains forbidden copy: {forbidden}")
        _expect(forbidden.lower() not in queue_component.lower(), failures, f"launch interest queue component contains forbidden copy: {forbidden}")

    for required in (
        "test_admin_launch_interest_summary_is_operator_only_and_privacy_safe",
        "test_admin_launch_interest_queue_filters_and_updates_with_safe_events",
        "blocked_buyer.status_code == 403",
        "\"third@example.com\" not in str(payload)",
        "idempotent_update_count",
        "launch_interest.status_changed",
        "launch_interest.note_changed",
        "launch_interest_operator_updated",
        "launch_readiness_score",
        "Already invited",
        "Manually waitlisted",
        "Archived submissions are not launch ready",
        "launch_prep_pack",
        "launch_invite_template",
        "no_email_draft_generated",
        "no_email_draft_created",
        "no_email_provider_integration",
        "no_email_generation_job_created",
        "no_notification_record_created",
        "no_queue_execution",
        "no_stripe_runtime_used",
        "Already invited; do not re-enter the launch invite queue.",
        "Already invited; do not resend or execute an invite from OTDZEN automation.",
        "Unknown package",
    ):
        _expect(required in tests, failures, f"launch interest operator tests missing marker: {required}")

    return PublicLaunchConversionCheck(
        name="founding_interest_operator_visibility",
        passed=not failures,
        summary="Operator analytics exposes privacy-safe founding interest demand without adding outreach, billing, or checkout behavior.",
        failures=failures,
        details={"route": "/api/admin/launch-interest/summary", "privacy": "masked-email-redacted-location"},
    )


def _check_founding_interest_invite_approval_gate(repo_root: Path) -> PublicLaunchConversionCheck:
    failures: list[str] = []
    api = _read_text(repo_root / "services" / "api" / "main.py", failures)
    models = _read_text(repo_root / "packages" / "db" / "models.py", failures)
    schemas = _read_text(repo_root / "packages" / "schemas" / "core.py", failures)
    types = _read_text(repo_root / "apps" / "web" / "src" / "lib" / "types.ts", failures)
    queue_component = _read_text(repo_root / "apps" / "web" / "src" / "components" / "OperatorLaunchInterestQueue.tsx", failures)
    tests = _read_text(repo_root / "test_launch_interest.py", failures)

    for status in ("not_reviewed", "approved_for_future_send", "needs_revision", "blocked"):
        _expect(status in api, failures, f"launch invite approval API missing status: {status}")
        _expect(status in schemas, failures, f"launch invite approval schema missing status: {status}")
        _expect(status in types, failures, f"launch invite approval web type missing status: {status}")
        _expect(status in queue_component, failures, f"launch invite approval UI missing status: {status}")

    for required in (
        "invite_approval_status = Column(String, nullable=False, default=\"not_reviewed\"",
        "invite_approval_note = Column(String, nullable=True)",
        "invite_approval_reviewed_at = Column(DateTime, nullable=True)",
        "invite_approval_reviewed_by = Column(String, nullable=True)",
    ):
        _expect(required in models, failures, f"launch interest model missing durable approval field: {required}")

    for required in (
        "LaunchInviteApprovalStatus = Literal",
        "invite_approval_status: LaunchInviteApprovalStatus | None = None",
        "invite_approval_note: str | None = Field(default=None, max_length=1000)",
        "invite_approval_status: LaunchInviteApprovalStatus = \"not_reviewed\"",
        "invite_approval_note: str | None = None",
        "invite_approval_reviewed_at: datetime | None = None",
        "invite_approval_reviewer: str | None = None",
        "invite_approval_future_send_only: bool = True",
        "invite_approval_no_send_triggered: bool = True",
        "invite_approval_no_notification_created: bool = True",
    ):
        _expect(required in schemas, failures, f"launch interest schema missing approval marker: {required}")

    for required in (
        "LAUNCH_INVITE_APPROVAL_ALLOWED_STATUSES",
        "LAUNCH_INVITE_APPROVAL_NOTE_MAX_LENGTH = 1000",
        "launch_invite_approval_status",
        "require_launch_invite_approval_status",
        "normalize_launch_invite_approval_note",
        "\"invite_approval_status\" in updates",
        "\"invite_approval_note\" in updates",
        "interest.invite_approval_reviewed_at = now",
        "interest.invite_approval_reviewed_by = operator_name or operator_email",
        "Invite approval requires a launch-ready reviewed interest",
        "event_type=\"launch_interest.invite_approval_changed\"",
        "\"previous_invite_approval_status\"",
        "\"next_invite_approval_status\"",
        "\"next_invite_approval_note_length\"",
        "\"invite_sent\": False",
        "\"email_draft_created\": False",
        "\"email_provider_called\": False",
        "\"notification_created\": False",
        "\"queue_executed\": False",
        "\"payment_collected\": False",
        "\"checkout_session_created\": False",
        "\"subscription_started\": False",
        "\"dealer_outreach_started\": False",
    ):
        _expect(required in api, failures, f"launch interest API missing approval gate marker: {required}")

    for required in (
        "export type LaunchInviteApprovalStatus",
        "invite_approval_status: LaunchInviteApprovalStatus",
        "invite_approval_note: string | null",
        "invite_approval_reviewed_at: string | null",
        "invite_approval_reviewer: string | null",
        "invite_approval_future_send_only: boolean",
        "invite_approval_no_send_triggered: boolean",
        "invite_approval_no_notification_created: boolean",
    ):
        _expect(required in types, failures, f"launch interest web types missing approval marker: {required}")

    for required in (
        "Invite approval gate",
        "Approve preview",
        "Needs revision",
        "Blocked",
        "Future-send approval only",
        "Founding Access Invite Approval Gate",
        "Approval state is operator-only and audited",
        "Invite approval note",
        "No send triggered",
        "No notification created",
        "method: \"PATCH\"",
        "invite_approval_status: draft.invite_approval_status",
        "invite_approval_note: draft.invite_approval_note.trim()",
    ):
        _expect(required in queue_component, failures, f"launch interest queue UI missing approval marker: {required}")

    for required in (
        "invite_approval_status\"] == \"not_reviewed\"",
        "invite_approval_status\"] == \"approved_for_future_send\"",
        "test_admin_launch_interest_invite_approval_requires_launch_ready",
        "Invite approval requires a launch-ready reviewed interest",
        "json={\"invite_approval_status\": \"send_now\"}",
        "json={\"invite_approval_note\": \"x\" * 1001}",
        "interest.invite_approval_reviewed_at is not None",
        "interest.invite_approval_reviewed_by == \"Operator\"",
        "\"launch_interest.invite_approval_changed\"",
        "previous_invite_approval_status\"] == \"not_reviewed\"",
        "next_invite_approval_status\"] == \"approved_for_future_send\"",
        "invite_approval_audit.payload_json[\"invite_sent\"] is False",
        "invite_approval_audit.payload_json[\"email_draft_created\"] is False",
        "invite_approval_audit.payload_json[\"notification_created\"] is False",
        "\"payment_collected\": False",
        "\"checkout_session_created\": False",
        "\"dealer_outreach_started\": False",
    ):
        _expect(required in tests, failures, f"launch interest tests missing approval gate marker: {required}")

    return PublicLaunchConversionCheck(
        name="founding_interest_invite_approval_gate",
        passed=not failures,
        summary="Founding access invite approval is durable, operator-only, future-send-only, and guarded from send, notification, payment, checkout, and dealer side effects.",
        failures=failures,
        details={
            "audit_event": "launch_interest.invite_approval_changed",
            "statuses": ["not_reviewed", "approved_for_future_send", "needs_revision", "blocked"],
        },
    )


def _check_founding_interest_evidence_snapshot(repo_root: Path) -> PublicLaunchConversionCheck:
    failures: list[str] = []
    api = _read_text(repo_root / "services" / "api" / "main.py", failures)
    models = _read_text(repo_root / "packages" / "db" / "models.py", failures)
    migration = _read_text(
        repo_root / "packages" / "db" / "alembic" / "versions" / "c3f4a5b6d7e8_add_launch_interest_evidence_snapshots.py",
        failures,
    )
    schemas = _read_text(repo_root / "packages" / "schemas" / "core.py", failures)
    types = _read_text(repo_root / "apps" / "web" / "src" / "lib" / "types.ts", failures)
    queue_component = _read_text(repo_root / "apps" / "web" / "src" / "components" / "OperatorLaunchInterestQueue.tsx", failures)
    tests = _read_text(repo_root / "test_launch_interest.py", failures)

    for required in (
        "class LaunchInterestEvidenceSnapshot",
        "__tablename__ = \"launch_interest_evidence_snapshots\"",
        "snapshot_key",
        "snapshot_payload_json",
        "readiness_snapshot_json",
        "prep_pack_snapshot_json",
        "invite_template_snapshot_json",
        "approval_snapshot_json",
        "safety_boundaries_json",
        "fingerprint",
        "read_only",
        "immutable",
        "privacy_safe",
        "no_email_draft_created",
        "no_invite_sent",
        "no_email_provider_called",
        "no_notification_created",
        "no_queue_execution",
        "no_checkout_started",
        "no_payment_collected",
        "no_subscription_started",
        "no_dealer_outreach_started",
        "no_stripe_runtime_used",
    ):
        _expect(required in models, failures, f"launch interest evidence snapshot model missing marker: {required}")

    for required in (
        "launch_interest_evidence_snapshots",
        "uq_launch_interest_evidence_snap_fingerprint",
        "snapshot_key",
        "fingerprint",
        "created_by_operator_id",
    ):
        _expect(required in migration, failures, f"launch interest evidence snapshot migration missing marker: {required}")

    for required in (
        "LaunchInterestEvidenceSnapshotOut",
        "LaunchInterestEvidenceSnapshotListOut",
        "snapshot_payload_json: Dict[str, Any]",
        "current_fingerprint: str | None = None",
        "state_fingerprint_match: bool = True",
        "stale_readiness: bool = False",
        "no_outbound_actions: bool = True",
    ):
        _expect(required in schemas, failures, f"launch interest evidence snapshot schema missing marker: {required}")

    for required in (
        "LAUNCH_INTEREST_EVIDENCE_SNAPSHOT_VERSION",
        "Immutable no-send evidence snapshot.",
        "canonical_launch_interest_snapshot_json",
        "launch_interest_snapshot_hash",
        "build_launch_interest_evidence_snapshot_payload",
        "serialize_launch_interest_evidence_snapshot_with_current_state",
        "create_launch_interest_evidence_snapshot",
        "/api/admin/launch-interest-evidence-snapshots",
        "/api/admin/launch-interest-evidence-snapshots/{snapshot_id}",
        "/api/admin/launch-interest/{interest_id}/evidence-snapshots",
        "event_type=\"launch_interest.evidence_snapshot_created\"",
        "\"raw_email_included\": False",
        "\"full_zip_included\": False",
        "\"internal_note_text_included\": False",
        "\"approval_note_text_included\": False",
        "\"email_draft_created\": False",
        "\"invite_sent\": False",
        "\"email_provider_called\": False",
        "\"notification_created\": False",
        "\"queue_executed\": False",
        "\"checkout_started\": False",
        "\"payment_collected\": False",
        "\"dealer_outreach_started\": False",
        "\"stripe_runtime_used\": False",
    ):
        _expect(required in api, failures, f"launch interest evidence snapshot API missing marker: {required}")

    for required in (
        "LaunchInterestEvidenceSnapshotRecord",
        "LaunchInterestEvidenceSnapshotListRecord",
        "current_fingerprint: string | null",
        "state_fingerprint_match: boolean",
        "stale_readiness: boolean",
        "no_stripe_runtime_used: boolean",
    ):
        _expect(required in types, failures, f"launch interest evidence snapshot web types missing marker: {required}")

    for required in (
        "Founding Access Invite Evidence Snapshot",
        "Immutable no-send evidence snapshot.",
        "Create snapshot",
        "View snapshots",
        "/api/admin/launch-interest-evidence-snapshots",
        "/api/admin/launch-interest/${item.id}/evidence-snapshots",
        "Stale state",
        "Current state",
        "No outbound actions",
        "No checkout/payment",
        "No dealer outreach",
        "No Stripe runtime",
    ):
        _expect(required in queue_component, failures, f"launch interest evidence snapshot UI missing marker: {required}")

    for required in (
        "test_admin_launch_interest_evidence_snapshots_are_operator_only_immutable_and_privacy_safe",
        "blocked_buyer_create.status_code == 403",
        "duplicate_payload[\"id\"] == created_payload[\"id\"]",
        "stale_payload[\"state_fingerprint_match\"] is False",
        "refreshed_payload[\"id\"] != created_payload[\"id\"]",
        "\"snapshot@example.com\" not in created_text",
        "not _contains_exact_scalar(created_payload, \"75201\")",
        "internal_note not in created_text",
        "approval_note not in created_text",
        "LaunchInterestEvidenceSnapshot",
        "launch_interest.evidence_snapshot_created",
        "first_audit[\"email_draft_created\"] is False",
        "first_audit[\"invite_sent\"] is False",
        "first_audit[\"payment_collected\"] is False",
        "first_audit[\"stripe_runtime_used\"] is False",
    ):
        _expect(required in tests, failures, f"launch interest evidence snapshot tests missing marker: {required}")

    return PublicLaunchConversionCheck(
        name="founding_interest_evidence_snapshot",
        passed=not failures,
        summary="Founding access invite evidence snapshots are durable, immutable, privacy-safe, stale-aware, audited, and no-send/no-billing/no-outreach.",
        failures=failures,
        details={
            "audit_event": "launch_interest.evidence_snapshot_created",
            "copy": "Immutable no-send evidence snapshot.",
        },
    )


def _check_founding_interest_release_candidate_bundle(repo_root: Path) -> PublicLaunchConversionCheck:
    failures: list[str] = []
    api = _read_text(repo_root / "services" / "api" / "main.py", failures)
    models = _read_text(repo_root / "packages" / "db" / "models.py", failures)
    migration = _read_text(
        repo_root
        / "packages"
        / "db"
        / "alembic"
        / "versions"
        / "d4e5f6a7b8c9_add_launch_interest_release_candidate_bundles.py",
        failures,
    )
    schemas = _read_text(repo_root / "packages" / "schemas" / "core.py", failures)
    types = _read_text(repo_root / "apps" / "web" / "src" / "lib" / "types.ts", failures)
    queue_component = _read_text(repo_root / "apps" / "web" / "src" / "components" / "OperatorLaunchInterestQueue.tsx", failures)
    proxy = _read_text(repo_root / "apps" / "web" / "src" / "app" / "api" / "[...path]" / "route.ts", failures)
    tests = _read_text(repo_root / "test_launch_interest.py", failures)

    for required in (
        "class LaunchInterestReleaseCandidateBundle",
        "__tablename__ = \"launch_interest_release_candidate_bundles\"",
        "bundle_key",
        "bundle_version",
        "readiness_score",
        "approval_status",
        "evidence_snapshot_ids",
        "bundle_payload_json",
        "readiness_snapshot_json",
        "prep_pack_snapshot_json",
        "invite_template_snapshot_json",
        "approval_snapshot_json",
        "evidence_snapshot_refs_json",
        "release_gate_snapshot_json",
        "blockers_json",
        "warnings_json",
        "safety_boundaries_json",
        "fingerprint",
        "no_email_provider_called",
        "no_stripe_runtime_used",
    ):
        _expect(required in models, failures, f"release candidate bundle model missing marker: {required}")

    for required in (
        "launch_interest_release_candidate_bundles",
        "uq_launch_interest_release_bundle_fingerprint",
        "bundle_key",
        "fingerprint",
        "created_by_operator_id",
        "c3f4a5b6d7e8",
    ):
        _expect(required in migration, failures, f"release candidate bundle migration missing marker: {required}")

    for required in (
        "LaunchInterestReleaseCandidateBundleOut",
        "LaunchInterestReleaseCandidateBundleListOut",
        "evidence_snapshot_ids: List[int]",
        "release_gate_snapshot_json: Dict[str, Any]",
        "blockers_json: List[str]",
        "warnings_json: List[str]",
        "current_fingerprint: str | None = None",
        "state_fingerprint_match: bool = True",
        "stale_snapshot: bool = False",
        "no_email_provider_called: bool = True",
        "no_outbound_actions: bool = True",
        "no_stripe_runtime_used: bool = True",
    ):
        _expect(required in schemas, failures, f"release candidate bundle schema missing marker: {required}")

    for required in (
        "LAUNCH_INTEREST_RELEASE_CANDIDATE_BUNDLE_VERSION",
        "founding-access-release-candidate-bundle-v1",
        "Release candidate bundle",
        "Immutable review artifact",
        "Ready for Launch Review",
        "No Send Capability",
        "No Payment Capability",
        "No Dealer Outreach Capability",
        "build_launch_interest_release_candidate_bundle_payload",
        "serialize_launch_interest_release_candidate_bundle_with_current_state",
        "create_launch_interest_release_candidate_bundle",
        "/api/admin/launch-interest-release-candidate-bundles",
        "/api/admin/launch-interest-release-candidate-bundles/{bundle_id}",
        "/api/admin/launch-interest/{interest_id}/release-candidate-bundles",
        "event_type=\"launch_interest.release_candidate_bundle_created\"",
        "\"raw_email_included\": False",
        "\"full_zip_included\": False",
        "\"internal_note_text_included\": False",
        "\"approval_note_text_included\": False",
        "\"email_draft_created\": False",
        "\"invite_sent\": False",
        "\"email_provider_called\": False",
        "\"notification_created\": False",
        "\"queue_executed\": False",
        "\"checkout_started\": False",
        "\"payment_collected\": False",
        "\"dealer_outreach_started\": False",
        "\"stripe_runtime_used\": False",
    ):
        _expect(required in api, failures, f"release candidate bundle API missing marker: {required}")

    for required in (
        "LaunchInterestReleaseCandidateBundleRecord",
        "LaunchInterestReleaseCandidateBundleListRecord",
        "release_gate_snapshot_json: Record<string, unknown>",
        "blockers_json: string[]",
        "warnings_json: string[]",
        "stale_snapshot: boolean",
        "no_email_provider_called: boolean",
    ):
        _expect(required in types, failures, f"release candidate bundle web types missing marker: {required}")

    for required in (
        "Release candidate bundle",
        "Immutable review artifact",
        "Ready for Launch Review",
        "No Send Capability",
        "No Payment Capability",
        "No Dealer Outreach Capability",
        "Create bundle",
        "View bundles",
        "/api/admin/launch-interest-release-candidate-bundles",
        "/api/admin/launch-interest/${item.id}/release-candidate-bundles",
        "Stale bundle",
        "Current bundle",
        "Bundle blockers",
        "No checkout/payment",
        "No dealer outreach",
        "No Stripe runtime",
    ):
        _expect(required in queue_component, failures, f"release candidate bundle UI missing marker: {required}")

    for required in (
        "admin\\/launch-interest\\/\\d+\\/release-candidate-bundles",
        "admin\\/launch-interest-release-candidate-bundles",
        "admin\\/launch-interest-release-candidate-bundles\\/\\d+",
    ):
        _expect(required in proxy, failures, f"release candidate bundle web proxy missing marker: {required}")

    for required in (
        "test_admin_launch_interest_release_candidate_bundles_are_operator_only_immutable_and_privacy_safe",
        "blocked_buyer_create.status_code == 403",
        "missing_evidence_payload[\"status\"] == \"needs_review\"",
        "created_payload[\"status\"] == \"ready_for_launch_review\"",
        "duplicate_payload[\"id\"] == created_payload[\"id\"]",
        "stale_payload[\"state_fingerprint_match\"] is False",
        "\"bundle@example.com\" not in created_text",
        "internal_note not in created_text",
        "approval_note not in created_text",
        "LaunchInterestReleaseCandidateBundle",
        "launch_interest.release_candidate_bundle_created",
        "ready_audit[\"email_draft_created\"] is False",
        "ready_audit[\"invite_sent\"] is False",
        "ready_audit[\"payment_collected\"] is False",
        "ready_audit[\"stripe_runtime_used\"] is False",
    ):
        _expect(required in tests, failures, f"release candidate bundle tests missing marker: {required}")

    return PublicLaunchConversionCheck(
        name="founding_interest_release_candidate_bundle",
        passed=not failures,
        summary="Founding access release candidate bundles are durable, immutable, privacy-safe, stale-aware, audited, and no-send/no-billing/no-outreach.",
        failures=failures,
        details={
            "audit_event": "launch_interest.release_candidate_bundle_created",
            "copy": "Release candidate bundle",
        },
    )


def _check_founding_interest_release_gate_operator_smoke(repo_root: Path) -> PublicLaunchConversionCheck:
    failures: list[str] = []
    operator_smoke = _read_text(repo_root / "services" / "evaluation" / "operator_smoke.py", failures)
    release_gate = _read_text(repo_root / "tools" / "pre_live_release_gate.py", failures)
    operator_workflow = _read_text(repo_root / ".github" / "workflows" / "operator-smoke.yml", failures)
    release_gate_workflow = _read_text(repo_root / ".github" / "workflows" / "pre-live-release-gate.yml", failures)
    operator_tests = _read_text(repo_root / "test_operator_smoke.py", failures)
    release_gate_tests = _read_text(repo_root / "test_pre_live_release_gate.py", failures)

    for required in (
        "FOUNDING_ACCESS_ENDPOINT_NAMES",
        "FOUNDING_ACCESS_PRIVACY_FORBIDDEN_KEYS",
        "launch_interest_summary",
        "launch_interest_queue",
        "launch_interest_evidence_snapshots",
        "launch_interest_release_candidate_bundles",
        "launch_interest_summary_unauthenticated_denied",
        "launch_interest_release_candidate_bundles_unauthenticated_denied",
        "/api/admin/launch-interest/summary",
        "/api/admin/launch-interest?limit=5",
        "/api/admin/launch-interest-evidence-snapshots",
        "/api/admin/launch-interest-release-candidate-bundles",
        "privacy_findings",
        "founding_access_endpoint_count",
        "founding_access_authenticated_count",
        "founding_access_denied_count",
        "Privacy-forbidden founding-access fields",
        "response.status_code in {401, 403}",
    ):
        _expect(required in operator_smoke, failures, f"operator smoke missing founding access marker: {required}")

    for required in (
        "founding_access_release_gate",
        "founding_access_operator_smoke",
        "founding_access_smoke",
        "Operator smoke did not include founding-access protected endpoint probes.",
        "Operator smoke did not prove authenticated founding-access access.",
        "Operator smoke did not prove unauthenticated founding-access denial.",
        "Operator smoke reported founding-access privacy findings.",
        "privacy_findings",
        "operator_smoke_read_only_contract_enforced",
        "required_checks_fail_closed",
    ):
        _expect(required in release_gate, failures, f"release gate missing founding access marker: {required}")

    for workflow, label in (
        (operator_workflow, "operator smoke workflow"),
        (release_gate_workflow, "pre-live release gate workflow"),
    ):
        for required in (
            "launch_interest_id:",
            "evidence_snapshot_id:",
            "release_candidate_bundle_id:",
            "OTDZEN_OPERATOR_SMOKE_LAUNCH_INTEREST_ID",
            "OTDZEN_OPERATOR_SMOKE_EVIDENCE_SNAPSHOT_ID",
            "OTDZEN_OPERATOR_SMOKE_RELEASE_CANDIDATE_BUNDLE_ID",
        ):
            _expect(required in workflow, failures, f"{label} missing founding access workflow marker: {required}")
        for forbidden in (" POST ", " PUT ", " PATCH ", " DELETE "):
            _expect(forbidden not in workflow, failures, f"{label} must remain read-only and not include {forbidden.strip()}")

    for required in (
        "test_operator_smoke_probes_read_only_operator_endpoints_with_context",
        "test_operator_smoke_fails_on_founding_access_privacy_findings",
        "FOUNDING_ACCESS_LIST_PATHS",
        "report.founding_access_denied_count",
        "report.privacy_safe is True",
        "buyer@example.test",
        "zip_or_state",
    ):
        _expect(required in operator_tests, failures, f"operator smoke tests missing founding access marker: {required}")

    for required in (
        "test_pre_live_release_gate_fails_when_founding_access_smoke_is_missing",
        "test_pre_live_release_gate_fails_on_founding_access_privacy_findings",
        "founding_access_endpoint_count",
        "founding_access_authenticated_count",
        "founding_access_denied_count",
        "privacy_safe",
        "founding_access_smoke",
    ):
        _expect(required in release_gate_tests, failures, f"release gate tests missing founding access marker: {required}")

    return PublicLaunchConversionCheck(
        name="founding_interest_release_gate_operator_smoke",
        passed=not failures,
        summary="Founding access release gate smoke now proves read-only protected endpoint access, unauthenticated denial, and privacy-safe responses without production mutations.",
        failures=failures,
        details={
            "copy": "Founding access release gate",
            "mutation_policy": "GET-only operator smoke",
        },
    )


def _check_conversion_documentation(repo_root: Path) -> PublicLaunchConversionCheck:
    failures: list[str] = []
    demo = _read_text(repo_root / "docs" / "demo-readiness.md", failures)
    vertical_notes = _read_text(repo_root / "docs" / "vertical-slice-dev-notes.md", failures)
    handoff = _read_text(repo_root / "CHATGPT_CODEX_HANDOFF.md", failures)

    for required in (
        "Show how the audit imports into a buyer workspace request without contacting",
        "Phase 2: public launch UX and conversion polish.",
        "Founding Access Invite Approval Gate v1",
        "Founding Access Invite Evidence Snapshot v1",
    ):
        _expect(required in demo, failures, f"demo readiness missing public conversion marker: {required}")

    for required in (
        "public_quote_audit_conversion_started",
        "public_quote_audit_converted_to_request",
        "public_quote_audit_conversion_failed",
        "Founding Access Invite Approval Gate v1",
        "Founding Access Invite Evidence Snapshot v1",
        "launch_interest.invite_approval_changed",
        "launch_interest.evidence_snapshot_created",
    ):
        _expect(required in vertical_notes, failures, f"vertical notes missing conversion event marker: {required}")

    _expect("Codex continuation notes" in handoff, failures, "handoff ledger must exist for autonomous loop reporting")
    _expect("Founding Access Invite Approval Gate v1" in handoff, failures, "handoff ledger missing invite approval gate marker")
    _expect("Founding Access Invite Evidence Snapshot v1" in handoff, failures, "handoff ledger missing invite evidence snapshot marker")

    return PublicLaunchConversionCheck(
        name="conversion_documentation",
        passed=not failures,
        summary="Docs still identify the public audit-to-workspace conversion flow, founding access approval gate, and related product/audit events.",
        failures=failures,
    )


def _read_text(path: Path, failures: list[str]) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        failures.append(f"missing file: {path}")
        return ""


def _read_json(path: Path, failures: list[str]) -> dict[str, Any] | None:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        failures.append(f"missing file: {path}")
        return None
    except json.JSONDecodeError as exc:
        failures.append(f"invalid JSON in {path}: {exc}")
        return None
    if not isinstance(payload, dict):
        failures.append(f"expected JSON object in {path}")
        return None
    return payload


def _expect(condition: bool, failures: list[str], message: str) -> None:
    if not condition:
        failures.append(message)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run OTDZEN public launch conversion audit.")
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    parser.add_argument("--compact", action="store_true")
    args = parser.parse_args()
    report = evaluate_public_launch_conversion(args.repo_root)
    print(json.dumps(report.to_payload(), indent=None if args.compact else 2, sort_keys=True))
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
