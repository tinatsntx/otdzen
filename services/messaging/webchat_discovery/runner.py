from __future__ import annotations

import asyncio
import logging
import os
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock
from typing import Any
from urllib.parse import urljoin, urlparse

from .controls import contact_discovery_reply_timeout_seconds, contact_discovery_widget_wait_seconds
from .extraction import choose_best_email, extract_emails_from_href, extract_emails_from_text
from .models import (
    BrowserArtifact,
    BrowserDiscoveryResult,
    CONTACT_DISCOVERY_ANTI_BOT_SUSPECTED,
    CONTACT_DISCOVERY_CAPTCHA_BLOCKED,
    CONTACT_DISCOVERY_EMAIL_NOT_PROVIDED,
    CONTACT_DISCOVERY_ERROR,
    CONTACT_DISCOVERY_FOUND_EMAIL,
    CONTACT_DISCOVERY_NO_AGENT_AVAILABLE,
    CONTACT_DISCOVERY_NO_WIDGET,
    CONTACT_DISCOVERY_PHONE_REQUIRED,
    CONTACT_DISCOVERY_POLICY_BLOCKED,
    CONTACT_DISCOVERY_REDIRECTED_TO_FORM,
    CONTACT_DISCOVERY_REQUIRES_LOGIN,
    CONTACT_DISCOVERY_WIDGET_LOAD_TIMEOUT,
    DiscoveredEmail,
    TranscriptEntry,
)


logger = logging.getLogger("otdzen.contact_discovery.runner")
_browser_install_lock = Lock()
_browser_install_attempted = False

CONTACT_LINK_KEYWORDS = (
    "contact",
    "email",
    "sales",
    "internet",
    "quote",
    "eprice",
    "pricing",
)
CHAT_LAUNCHER_SELECTORS = (
    "button:has-text('Chat')",
    "button:has-text('Live Chat')",
    "button:has-text('Message Us')",
    "a:has-text('Chat')",
    "a:has-text('Live Chat')",
    "[role='button'][aria-label*='chat' i]",
    "[aria-label*='live chat' i]",
    "[title*='chat' i]",
    "[class*='chat' i]",
    "[id*='chat' i]",
)
MESSAGE_INPUT_SELECTORS = (
    "textarea",
    "input[placeholder*='message' i]",
    "input[type='text']",
    "[contenteditable='true']",
)
SEND_BUTTON_SELECTORS = (
    "button:has-text('Send')",
    "button[aria-label*='send' i]",
    "button[type='submit']",
    "input[type='submit']",
)
NAME_FIELD_SELECTORS = (
    "input[name*='name' i]",
    "input[placeholder*='name' i]",
    "input[autocomplete='name']",
)
EMAIL_FIELD_SELECTORS = (
    "input[type='email']",
    "input[name*='email' i]",
    "input[placeholder*='email' i]",
)
PHONE_FIELD_SELECTORS = (
    "input[type='tel']",
    "input[name*='phone' i]",
    "input[placeholder*='phone' i]",
)
START_BUTTON_SELECTORS = (
    "button:has-text('Start')",
    "button:has-text('Continue')",
    "button:has-text('Begin')",
)
CAPTCHA_MARKERS = ("captcha", "verify you are human", "i'm not a robot", "recaptcha")
LOGIN_MARKERS = ("sign in", "log in", "login", "account required")
NO_AGENT_MARKERS = (
    "no agents available",
    "all agents are offline",
    "no one is available",
    "nobody is available",
    "leave a message",
    "office is closed",
)
FORM_REDIRECT_MARKERS = (
    "fill out our form",
    "please fill out the form",
    "use our contact form",
    "request quote form",
    "contact us form",
)
ANTI_BOT_MARKERS = (
    "automated behavior detected",
    "automated activity detected",
    "suspicious activity",
    "unusual activity",
    "bot detected",
    "anti-bot",
)
LOADING_MARKERS = (
    "loading chat",
    "chat loading",
    "connecting to chat",
    "starting chat",
    "chat will be available shortly",
)


def _now_utc() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _playwright_auto_install_enabled() -> bool:
    raw_value = os.getenv("OTDZEN_PLAYWRIGHT_AUTO_INSTALL")
    if raw_value is None:
        return True
    return raw_value.strip().lower() in {"1", "true", "yes", "on"}


def _install_chromium_browser() -> None:
    global _browser_install_attempted

    if _browser_install_attempted or not _playwright_auto_install_enabled():
        return

    with _browser_install_lock:
        if _browser_install_attempted:
            return
        logger.info("contact_discovery.chromium_install_started")
        try:
            subprocess.run(
                [sys.executable, "-m", "playwright", "install", "chromium"],
                check=True,
                capture_output=True,
                text=True,
            )
        except Exception:
            logger.warning("contact_discovery.chromium_install_failed", exc_info=True)
            raise
        _browser_install_attempted = True
        logger.info("contact_discovery.chromium_install_completed")


async def _launch_chromium_browser(playwright: Any) -> Any:
    try:
        return await playwright.chromium.launch(headless=True)
    except Exception:
        if not _playwright_auto_install_enabled():
            raise
        logger.warning("contact_discovery.chromium_launch_failed", exc_info=True)
        await asyncio.to_thread(_install_chromium_browser)
        return await playwright.chromium.launch(headless=True)


def _label_for_source(source_text: str) -> str:
    lowered = source_text.lower()
    if "internet" in lowered:
        return "internet_sales"
    if "sales" in lowered:
        return "sales"
    if "manager" in lowered:
        return "manager"
    return "unknown"


async def _safe_body_text(context: Any) -> str:
    base_text = ""
    try:
        base_text = ((await context.locator("body").inner_text(timeout=1500)) or "").strip()
    except Exception:
        base_text = ""
    shadow_text = await _shadow_root_text(context)
    return "\n".join(part for part in (base_text, shadow_text) if part).strip()


async def _safe_body_html(context: Any) -> str:
    base_html = ""
    try:
        base_html = ((await context.locator("body").inner_html(timeout=1500)) or "").strip()
    except Exception:
        base_html = ""
    shadow_html = await _shadow_root_html(context)
    return "\n".join(part for part in (base_html, shadow_html) if part).strip()


async def _context_url(context: Any) -> str | None:
    try:
        return getattr(context, "url", None) or None
    except Exception:
        return None


async def _shadow_root_text(context: Any) -> str:
    try:
        return (
            await context.evaluate(
                """
                () => {
                  const chunks = [];
                  const walk = (root) => {
                    for (const element of root.querySelectorAll('*')) {
                      if (element.shadowRoot) {
                        const text = (element.shadowRoot.textContent || '').trim();
                        if (text) {
                          chunks.push(text);
                        }
                        walk(element.shadowRoot);
                      }
                    }
                  };
                  walk(document);
                  return chunks.join('\\n').trim();
                }
                """
            )
        ).strip()
    except Exception:
        return ""


async def _shadow_root_html(context: Any) -> str:
    try:
        return (
            await context.evaluate(
                """
                () => {
                  const chunks = [];
                  const walk = (root) => {
                    for (const element of root.querySelectorAll('*')) {
                      if (element.shadowRoot) {
                        chunks.push(element.shadowRoot.innerHTML || '');
                        walk(element.shadowRoot);
                      }
                    }
                  };
                  walk(document);
                  return chunks.join('\\n').trim();
                }
                """
            )
        ).strip()
    except Exception:
        return ""


async def _visible_locator(context: Any, selectors: tuple[str, ...]):
    for selector in selectors:
        try:
            locator = context.locator(selector)
            count = await locator.count()
        except Exception:
            continue
        for index in range(min(count, 6)):
            candidate = locator.nth(index)
            try:
                if await candidate.is_visible():
                    return candidate
            except Exception:
                continue
    shadow_mode = _shadow_mode_for_selectors(selectors)
    if shadow_mode is not None:
        shadow_candidate = await _visible_shadow_element(context, mode=shadow_mode)
        if shadow_candidate is not None:
            return shadow_candidate
    return None


async def _chat_related_dom_present(page: Any) -> bool:
    try:
        count = await page.locator(
            "iframe[title*='chat' i], iframe[src*='chat' i], [id*='chat' i], [class*='chat' i], [data-chat], [data-chat-expected]"
        ).count()
        return count > 0
    except Exception:
        return False


async def _capture_page_artifact(page: Any, *, filename: str, evidence_type: str) -> BrowserArtifact:
    screenshot = await page.screenshot(full_page=True)
    return BrowserArtifact(
        filename=filename,
        content_type="image/png",
        blob_bytes=screenshot,
        evidence_type=evidence_type,
    )


async def _scan_single_page(page: Any, *, source_url: str, dealer_domain: str | None) -> DiscoveredEmail | None:
    anchors = await page.locator("a[href]").evaluate_all(
        """
        (elements) => elements.map((element) => ({
          href: element.getAttribute('href') || '',
          text: (element.innerText || element.textContent || '').trim(),
        }))
        """
    )
    body_text = await _safe_body_text(page)
    emails = extract_emails_from_text(body_text)
    for anchor in anchors:
        emails.extend(extract_emails_from_href(anchor.get("href")))
    best = choose_best_email(emails, dealer_domain=dealer_domain)
    if not best:
        return None
    return DiscoveredEmail(
        value=best,
        label=_label_for_source(body_text),
        confidence=0.98 if dealer_domain and best.endswith(dealer_domain.lower()) else 0.9,
        source_type="page_scan",
        source_url=source_url,
        metadata={"scan_scope": "single_page"},
    )


async def _scan_visible_email(
    page: Any,
    context: Any,
    *,
    entry_url: str,
    dealer_domain: str | None,
) -> tuple[DiscoveredEmail | None, dict[str, Any]]:
    page_email = await _scan_single_page(page, source_url=page.url or entry_url, dealer_domain=dealer_domain)
    if page_email is not None:
        return page_email, {"page_scan_urls": [page.url or entry_url], "contact_link_count": 0}

    anchors = await page.locator("a[href]").evaluate_all(
        """
        (elements) => elements.map((element) => ({
          href: element.href || '',
          text: (element.innerText || element.textContent || '').trim(),
        }))
        """
    )
    entry_origin = urlparse(entry_url).netloc.lower()
    candidate_urls: list[str] = []
    for anchor in anchors:
        href = (anchor.get("href") or "").strip()
        text = (anchor.get("text") or "").strip().lower()
        if not href:
            continue
        absolute_url = urljoin(page.url or entry_url, href)
        parsed = urlparse(absolute_url)
        if parsed.scheme not in {"http", "https"} or parsed.netloc.lower() != entry_origin:
            continue
        if not any(keyword in text or keyword in absolute_url.lower() for keyword in CONTACT_LINK_KEYWORDS):
            continue
        if absolute_url not in candidate_urls:
            candidate_urls.append(absolute_url)

    scanned_urls = [page.url or entry_url]
    for candidate_url in candidate_urls[:2]:
        scan_page = await context.new_page()
        try:
            await scan_page.goto(candidate_url, wait_until="domcontentloaded")
            scanned_urls.append(candidate_url)
            scanned_email = await _scan_single_page(scan_page, source_url=candidate_url, dealer_domain=dealer_domain)
            if scanned_email is not None:
                return scanned_email, {
                    "page_scan_urls": scanned_urls,
                    "contact_link_count": len(candidate_urls),
                }
        finally:
            await scan_page.close()
    return None, {"page_scan_urls": scanned_urls, "contact_link_count": len(candidate_urls)}


async def _combined_chat_text(page: Any) -> str:
    parts = [await _safe_body_text(page)]
    for frame in page.frames:
        if frame == page.main_frame:
            continue
        parts.append(await _safe_body_text(frame))
    return "\n".join(part for part in parts if part).strip()


def _classify_dead_end_from_text(text: str) -> str | None:
    lowered = text.lower()
    if any(marker in lowered for marker in CAPTCHA_MARKERS):
        return CONTACT_DISCOVERY_CAPTCHA_BLOCKED
    if any(marker in lowered for marker in LOGIN_MARKERS):
        return CONTACT_DISCOVERY_REQUIRES_LOGIN
    if any(marker in lowered for marker in ANTI_BOT_MARKERS):
        return CONTACT_DISCOVERY_ANTI_BOT_SUSPECTED
    if any(marker in lowered for marker in NO_AGENT_MARKERS):
        return CONTACT_DISCOVERY_NO_AGENT_AVAILABLE
    if any(marker in lowered for marker in FORM_REDIRECT_MARKERS):
        return CONTACT_DISCOVERY_REDIRECTED_TO_FORM
    return None


def _shadow_mode_for_selectors(selectors: tuple[str, ...]) -> str | None:
    if selectors == CHAT_LAUNCHER_SELECTORS:
        return "launcher"
    if selectors == MESSAGE_INPUT_SELECTORS:
        return "message"
    if selectors == SEND_BUTTON_SELECTORS:
        return "send"
    if selectors == NAME_FIELD_SELECTORS:
        return "name"
    if selectors == EMAIL_FIELD_SELECTORS:
        return "email"
    if selectors == PHONE_FIELD_SELECTORS:
        return "phone"
    if selectors == START_BUTTON_SELECTORS:
        return "start"
    return None


async def _visible_shadow_element(context: Any, *, mode: str):
    try:
        handle = await context.evaluate_handle(
            """
            (mode) => {
              const isVisible = (element) => {
                if (!element) {
                  return false;
                }
                const rect = element.getBoundingClientRect();
                const style = window.getComputedStyle(element);
                return (
                  rect.width > 0 &&
                  rect.height > 0 &&
                  style.visibility !== 'hidden' &&
                  style.display !== 'none'
                );
              };

              const matches = {
                launcher: (element) => {
                  const text = (element.innerText || element.textContent || '').trim().toLowerCase();
                  const aria = (element.getAttribute('aria-label') || '').toLowerCase();
                  const title = (element.getAttribute('title') || '').toLowerCase();
                  const className = (element.className || '').toString().toLowerCase();
                  const id = (element.id || '').toLowerCase();
                  const role = (element.getAttribute('role') || '').toLowerCase();
                  return (
                    ['button', 'a'].includes(element.tagName.toLowerCase()) &&
                    (
                      text.includes('chat') ||
                      text.includes('message us') ||
                      aria.includes('chat') ||
                      title.includes('chat') ||
                      className.includes('chat') ||
                      id.includes('chat') ||
                      role === 'button'
                    )
                  );
                },
                message: (element) => {
                  const tag = element.tagName.toLowerCase();
                  const type = (element.getAttribute('type') || '').toLowerCase();
                  const placeholder = (element.getAttribute('placeholder') || '').toLowerCase();
                  return (
                    tag === 'textarea' ||
                    element.getAttribute('contenteditable') === 'true' ||
                    (tag === 'input' && (type === 'text' || placeholder.includes('message')))
                  );
                },
                send: (element) => {
                  const text = (element.innerText || element.textContent || '').trim().toLowerCase();
                  const aria = (element.getAttribute('aria-label') || '').toLowerCase();
                  const type = (element.getAttribute('type') || '').toLowerCase();
                  return (
                    ['button', 'input'].includes(element.tagName.toLowerCase()) &&
                    (text.includes('send') || aria.includes('send') || type === 'submit')
                  );
                },
                name: (element) => {
                  const tag = element.tagName.toLowerCase();
                  const name = (element.getAttribute('name') || '').toLowerCase();
                  const placeholder = (element.getAttribute('placeholder') || '').toLowerCase();
                  const autocomplete = (element.getAttribute('autocomplete') || '').toLowerCase();
                  return tag === 'input' && (name.includes('name') || placeholder.includes('name') || autocomplete === 'name');
                },
                email: (element) => {
                  const tag = element.tagName.toLowerCase();
                  const type = (element.getAttribute('type') || '').toLowerCase();
                  const name = (element.getAttribute('name') || '').toLowerCase();
                  const placeholder = (element.getAttribute('placeholder') || '').toLowerCase();
                  return tag === 'input' && (type === 'email' || name.includes('email') || placeholder.includes('email'));
                },
                phone: (element) => {
                  const tag = element.tagName.toLowerCase();
                  const type = (element.getAttribute('type') || '').toLowerCase();
                  const name = (element.getAttribute('name') || '').toLowerCase();
                  const placeholder = (element.getAttribute('placeholder') || '').toLowerCase();
                  return tag === 'input' && (type === 'tel' || name.includes('phone') || placeholder.includes('phone'));
                },
                start: (element) => {
                  const text = (element.innerText || element.textContent || '').trim().toLowerCase();
                  return ['button', 'a'].includes(element.tagName.toLowerCase()) && ['start', 'continue', 'begin'].some((value) => text.includes(value));
                },
              };

              const collect = (root, results) => {
                for (const element of root.querySelectorAll('*')) {
                  results.push(element);
                  if (element.shadowRoot) {
                    collect(element.shadowRoot, results);
                  }
                }
              };

              const candidates = [];
              collect(document, candidates);
              const match = matches[mode];
              if (!match) {
                return null;
              }
              return candidates.find((element) => isVisible(element) && match(element)) || null;
            }
            """,
            mode,
        )
    except Exception:
        return None
    return handle.as_element()


async def _wait_for_widget(page: Any, *, wait_seconds: float) -> tuple[Any | None, str]:
    deadline = asyncio.get_running_loop().time() + wait_seconds
    saw_loading_signal = False
    while asyncio.get_running_loop().time() < deadline:
        combined_text = await _combined_chat_text(page)
        dead_end = _classify_dead_end_from_text(combined_text)
        if dead_end is not None:
            return None, dead_end
        launcher = await _visible_locator(page, CHAT_LAUNCHER_SELECTORS)
        if launcher is not None:
            return launcher, CONTACT_DISCOVERY_FOUND_EMAIL
        page_text = combined_text.lower()
        if any(marker in page_text for marker in LOADING_MARKERS):
            saw_loading_signal = True
        if await _chat_related_dom_present(page):
            saw_loading_signal = True
        await page.wait_for_timeout(250)
    return None, CONTACT_DISCOVERY_WIDGET_LOAD_TIMEOUT if saw_loading_signal else CONTACT_DISCOVERY_NO_WIDGET


async def _open_chat_widget(page: Any, *, widget_wait_seconds: float) -> tuple[bool, str]:
    launcher, status = await _wait_for_widget(page, wait_seconds=widget_wait_seconds)
    if launcher is None:
        return False, status
    pre_click_dead_end = _classify_dead_end_from_text(await _combined_chat_text(page))
    if pre_click_dead_end is not None:
        return False, pre_click_dead_end
    try:
        await launcher.click(timeout=2500)
        await page.wait_for_timeout(800)
        post_click_dead_end = _classify_dead_end_from_text(await _combined_chat_text(page))
        if post_click_dead_end is not None:
            return False, post_click_dead_end
        return True, CONTACT_DISCOVERY_FOUND_EMAIL
    except Exception:
        return False, CONTACT_DISCOVERY_NO_WIDGET


async def _fill_first_visible(context: Any, selectors: tuple[str, ...], value: str | None) -> bool:
    if not value:
        return False
    locator = await _visible_locator(context, selectors)
    if locator is None:
        return False
    try:
        await locator.fill(value)
        return True
    except Exception:
        return False


async def _prepare_chat_context(page: Any, *, alias_name: str, alias_email: str | None, alias_phone: str | None) -> tuple[Any | None, str | None]:
    contexts = [page] + [frame for frame in page.frames if frame != page.main_frame]
    for context in contexts:
        current_text = await _safe_body_text(context)
        dead_end = _classify_dead_end_from_text(current_text)
        if dead_end is not None:
            return None, dead_end

        await _fill_first_visible(context, NAME_FIELD_SELECTORS, alias_name)
        await _fill_first_visible(context, EMAIL_FIELD_SELECTORS, alias_email)
        phone_locator = await _visible_locator(context, PHONE_FIELD_SELECTORS)
        if phone_locator is not None:
            if alias_phone:
                try:
                    await phone_locator.fill(alias_phone)
                except Exception:
                    pass
            else:
                return None, CONTACT_DISCOVERY_PHONE_REQUIRED

        message_input = await _visible_locator(context, MESSAGE_INPUT_SELECTORS)
        if message_input is not None:
            return context, None

        start_button = await _visible_locator(context, START_BUTTON_SELECTORS)
        if start_button is not None:
            try:
                await start_button.click(timeout=2000)
                await page.wait_for_timeout(400)
            except Exception:
                continue
            message_input = await _visible_locator(context, MESSAGE_INPUT_SELECTORS)
            if message_input is not None:
                return context, None
    return None, CONTACT_DISCOVERY_NO_WIDGET


async def _send_prompt(context: Any, *, prompt_text: str) -> bool:
    message_input = await _visible_locator(context, MESSAGE_INPUT_SELECTORS)
    if message_input is None:
        return False
    try:
        tag_name = (await message_input.evaluate("(element) => element.tagName.toLowerCase()")).strip().lower()
    except Exception:
        tag_name = ""
    try:
        if tag_name in {"textarea", "input"}:
            await message_input.fill(prompt_text)
        else:
            await message_input.click()
            await message_input.type(prompt_text)
    except Exception:
        return False

    send_button = await _visible_locator(context, SEND_BUTTON_SELECTORS)
    if send_button is not None:
        try:
            await send_button.click(timeout=2000)
            return True
        except Exception:
            return False
    try:
        await message_input.press("Enter")
        return True
    except Exception:
        return False


def _delta_text(previous_text: str, current_text: str) -> str:
    if previous_text and current_text.startswith(previous_text):
        return current_text[len(previous_text) :].strip()
    return current_text.strip()


async def _wait_for_new_chat_text(page: Any, *, baseline_text: str, timeout_seconds: float) -> tuple[str | None, str]:
    deadline = asyncio.get_running_loop().time() + timeout_seconds
    while asyncio.get_running_loop().time() < deadline:
        await page.wait_for_timeout(300)
        current_text = await _combined_chat_text(page)
        if current_text and current_text != baseline_text:
            return _delta_text(baseline_text, current_text) or current_text, current_text
    return None, baseline_text


async def _append_trace_artifact(artifacts: list[BrowserArtifact], context: Any) -> None:
    with tempfile.TemporaryDirectory(prefix="otdzen-contact-trace-") as temp_dir:
        trace_path = Path(temp_dir) / "trace.zip"
        await context.tracing.stop(path=str(trace_path))
        if trace_path.exists():
            artifacts.append(
                BrowserArtifact(
                    filename="contact-discovery-trace.zip",
                    content_type="application/zip",
                    blob_bytes=trace_path.read_bytes(),
                    evidence_type="contact_discovery_trace",
                )
            )


def _follow_up_prompt() -> str:
    return (
        "Thanks. If possible, please share the best direct sales or internet department email for written itemized quote requests."
    )


async def run_contact_discovery_browser(
    *,
    entry_url: str,
    dealer_domain: str | None,
    prompt_text: str,
    alias_name: str,
    alias_email: str | None,
    alias_phone: str | None = None,
    timeout_seconds: float | None = None,
    widget_wait_seconds: float | None = None,
    enable_chat_fallback: bool = True,
    capture_trace: bool = False,
) -> BrowserDiscoveryResult:
    try:
        from playwright.async_api import async_playwright
    except ImportError as exc:
        raise RuntimeError("Playwright is not installed for contact discovery") from exc

    reply_timeout = timeout_seconds if timeout_seconds is not None else contact_discovery_reply_timeout_seconds()
    widget_timeout = widget_wait_seconds if widget_wait_seconds is not None else contact_discovery_widget_wait_seconds()
    metrics: dict[str, Any] = {
        "page_scan_urls": [],
        "contact_link_count": 0,
        "chat_opened": False,
        "outbound_message_count": 0,
        "follow_up_count": 0,
        "frame_count": 0,
        "enable_chat_fallback": enable_chat_fallback,
    }

    async with async_playwright() as playwright:
        browser = await _launch_chromium_browser(playwright)
        context = await browser.new_context()
        if capture_trace:
            await context.tracing.start(screenshots=True, snapshots=True)
        page = await context.new_page()
        artifacts: list[BrowserArtifact] = []
        try:
            await page.goto(entry_url, wait_until="domcontentloaded")
            artifacts.append(
                await _capture_page_artifact(
                    page,
                    filename="contact-discovery-entry.png",
                    evidence_type="contact_discovery_entry_screenshot",
                )
            )

            discovered_email, scan_metrics = await _scan_visible_email(
                page,
                context,
                entry_url=entry_url,
                dealer_domain=dealer_domain,
            )
            metrics.update(scan_metrics)
            metrics["frame_count"] = len(page.frames)
            if discovered_email is not None:
                artifacts.append(
                    await _capture_page_artifact(
                        page,
                        filename="contact-discovery-final.png",
                        evidence_type="contact_discovery_final_screenshot",
                    )
                )
                return BrowserDiscoveryResult(
                    status=CONTACT_DISCOVERY_FOUND_EMAIL,
                    discovery_channel="page_scan",
                    final_url=page.url,
                    contact_email=discovered_email,
                    artifacts=artifacts,
                    metrics_json=metrics,
                )

            if not enable_chat_fallback:
                return BrowserDiscoveryResult(
                    status=CONTACT_DISCOVERY_POLICY_BLOCKED,
                    discovery_channel="page_scan",
                    final_url=page.url,
                    failure_reason="Webchat fallback is disabled by feature flag",
                    artifacts=artifacts,
                    metrics_json=metrics,
                )

            opened, widget_status = await _open_chat_widget(page, widget_wait_seconds=widget_timeout)
            if not opened:
                return BrowserDiscoveryResult(
                    status=widget_status,
                    discovery_channel="page_scan",
                    final_url=page.url,
                    failure_reason="Live chat launcher was not available for interaction",
                    artifacts=artifacts,
                    metrics_json=metrics,
                )

            metrics["chat_opened"] = True
            metrics["frame_count"] = len(page.frames)
            artifacts.append(
                await _capture_page_artifact(
                    page,
                    filename="contact-discovery-launcher.png",
                    evidence_type="contact_discovery_launcher_screenshot",
                )
            )

            combined_text = await _combined_chat_text(page)
            dead_end = _classify_dead_end_from_text(combined_text)
            if dead_end is not None:
                return BrowserDiscoveryResult(
                    status=dead_end,
                    discovery_channel="webchat",
                    final_url=page.url,
                    failure_reason=f"Chat flow stopped with {dead_end}",
                    artifacts=artifacts,
                    metrics_json=metrics,
                )

            chat_context, prepare_error = await _prepare_chat_context(
                page,
                alias_name=alias_name,
                alias_email=alias_email,
                alias_phone=alias_phone,
            )
            if chat_context is None:
                return BrowserDiscoveryResult(
                    status=prepare_error or CONTACT_DISCOVERY_NO_WIDGET,
                    discovery_channel="webchat",
                    final_url=page.url,
                    failure_reason="Unable to reach a supported live chat composer",
                    artifacts=artifacts,
                    metrics_json=metrics,
                )

            baseline_text = await _combined_chat_text(page)
            if not await _send_prompt(chat_context, prompt_text=prompt_text):
                return BrowserDiscoveryResult(
                    status=CONTACT_DISCOVERY_NO_WIDGET,
                    discovery_channel="webchat",
                    final_url=page.url,
                    failure_reason="Chat prompt could not be sent through the visible UI",
                    artifacts=artifacts,
                    metrics_json=metrics,
                )
            metrics["outbound_message_count"] = 1
            artifacts.append(
                await _capture_page_artifact(
                    page,
                    filename="contact-discovery-sent.png",
                    evidence_type="contact_discovery_sent_screenshot",
                )
            )

            transcript_entries: list[TranscriptEntry] = [
                TranscriptEntry(role="otdzen", text=prompt_text, timestamp=_now_utc())
            ]

            reply_delta, full_text = await _wait_for_new_chat_text(
                page,
                baseline_text=baseline_text,
                timeout_seconds=reply_timeout,
            )
            artifacts.append(
                await _capture_page_artifact(
                    page,
                    filename="contact-discovery-final.png",
                    evidence_type="contact_discovery_final_screenshot",
                )
            )
            if reply_delta is None:
                return BrowserDiscoveryResult(
                    status=CONTACT_DISCOVERY_WIDGET_LOAD_TIMEOUT,
                    discovery_channel="webchat",
                    final_url=page.url,
                    failure_reason="Dealer reply was not observed before timeout",
                    artifacts=artifacts,
                    transcript_entries=transcript_entries,
                    metrics_json=metrics,
                )

            transcript_entries.append(
                TranscriptEntry(
                    role="dealer",
                    text=reply_delta,
                    extracted_emails=extract_emails_from_text(reply_delta),
                    timestamp=_now_utc(),
                    raw_html_excerpt=await _safe_body_html(chat_context),
                )
            )
            dead_end = _classify_dead_end_from_text(reply_delta)
            if dead_end is not None:
                return BrowserDiscoveryResult(
                    status=dead_end,
                    discovery_channel="webchat",
                    final_url=page.url,
                    failure_reason=f"Dealer reply classified as {dead_end}",
                    chat_widget_origin=await _context_url(chat_context) or page.url,
                    transcript_entries=transcript_entries,
                    artifacts=artifacts,
                    metrics_json=metrics,
                )

            extracted_emails = extract_emails_from_text(reply_delta)
            best_email = choose_best_email(extracted_emails, dealer_domain=dealer_domain)
            if best_email:
                return BrowserDiscoveryResult(
                    status=CONTACT_DISCOVERY_FOUND_EMAIL,
                    discovery_channel="webchat",
                    final_url=page.url,
                    chat_widget_origin=await _context_url(chat_context) or page.url,
                    contact_email=DiscoveredEmail(
                        value=best_email,
                        label=_label_for_source(reply_delta),
                        confidence=0.92,
                        source_type="chat_response",
                        source_url=page.url,
                        metadata={"frame_count": len(page.frames)},
                    ),
                    transcript_entries=transcript_entries,
                    artifacts=artifacts,
                    metrics_json=metrics,
                )

            follow_up_text = _follow_up_prompt()
            if not await _send_prompt(chat_context, prompt_text=follow_up_text):
                return BrowserDiscoveryResult(
                    status=CONTACT_DISCOVERY_EMAIL_NOT_PROVIDED,
                    discovery_channel="webchat",
                    final_url=page.url,
                    failure_reason="Dealer did not provide an email and follow-up could not be sent",
                    chat_widget_origin=await _context_url(chat_context) or page.url,
                    transcript_entries=transcript_entries,
                    artifacts=artifacts,
                    metrics_json=metrics,
                )
            metrics["outbound_message_count"] = 2
            metrics["follow_up_count"] = 1
            transcript_entries.append(TranscriptEntry(role="otdzen", text=follow_up_text, timestamp=_now_utc()))

            second_delta, _ = await _wait_for_new_chat_text(
                page,
                baseline_text=full_text,
                timeout_seconds=reply_timeout,
            )
            if second_delta:
                transcript_entries.append(
                    TranscriptEntry(
                        role="dealer",
                        text=second_delta,
                        extracted_emails=extract_emails_from_text(second_delta),
                        timestamp=_now_utc(),
                        raw_html_excerpt=await _safe_body_html(chat_context),
                    )
                )
                dead_end = _classify_dead_end_from_text(second_delta)
                if dead_end is not None:
                    return BrowserDiscoveryResult(
                        status=dead_end,
                        discovery_channel="webchat",
                        final_url=page.url,
                        failure_reason=f"Dealer follow-up reply classified as {dead_end}",
                        chat_widget_origin=await _context_url(chat_context) or page.url,
                        transcript_entries=transcript_entries,
                        artifacts=artifacts,
                        metrics_json=metrics,
                    )

                second_emails = extract_emails_from_text(second_delta)
                best_email = choose_best_email(second_emails, dealer_domain=dealer_domain)
                if best_email:
                    return BrowserDiscoveryResult(
                        status=CONTACT_DISCOVERY_FOUND_EMAIL,
                        discovery_channel="webchat",
                        final_url=page.url,
                        chat_widget_origin=await _context_url(chat_context) or page.url,
                        contact_email=DiscoveredEmail(
                            value=best_email,
                            label=_label_for_source(second_delta),
                            confidence=0.9,
                            source_type="chat_response",
                            source_url=page.url,
                            metadata={"frame_count": len(page.frames), "follow_up_used": True},
                        ),
                        transcript_entries=transcript_entries,
                        artifacts=artifacts,
                        metrics_json=metrics,
                    )

            return BrowserDiscoveryResult(
                status=CONTACT_DISCOVERY_EMAIL_NOT_PROVIDED,
                discovery_channel="webchat",
                final_url=page.url,
                chat_widget_origin=await _context_url(chat_context) or page.url,
                failure_reason="Dealer chat did not provide a usable email after one follow-up",
                transcript_entries=transcript_entries,
                artifacts=artifacts,
                metrics_json=metrics,
            )
        except Exception as exc:
            logger.exception("contact_discovery.runner_error")
            try:
                artifacts.append(
                    await _capture_page_artifact(
                        page,
                        filename="contact-discovery-error.png",
                        evidence_type="contact_discovery_error_screenshot",
                    )
                )
            except Exception:
                pass
            return BrowserDiscoveryResult(
                status=CONTACT_DISCOVERY_ERROR,
                discovery_channel="webchat",
                final_url=page.url if page else entry_url,
                failure_reason=str(exc),
                artifacts=artifacts,
                metrics_json=metrics,
            )
        finally:
            if capture_trace:
                try:
                    await _append_trace_artifact(artifacts, context)
                except Exception:
                    logger.exception("contact_discovery.trace_capture_failed")
            await browser.close()
