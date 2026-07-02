from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import os
import re
import subprocess
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock
from typing import Any
from urllib.parse import urljoin, urlparse

from services.messaging.sms_bridge import normalize_sms_phone

from .controls import (
    contact_discovery_max_chat_turns,
    contact_discovery_reply_timeout_seconds,
    contact_discovery_widget_wait_seconds,
)
from .extraction import canonical_domain, choose_best_email, extract_emails_from_href, extract_emails_from_text
from .models import (
    BrowserArtifact,
    BrowserDiscoveryResult,
    CONTACT_DISCOVERY_CHAT_ENGAGED,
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
BLOCKED_NAVIGATION_HOSTS = {
    "0.0.0.0",
    "localhost",
    "metadata.google.internal",
}
BLOCKED_NAVIGATION_SUFFIXES = (
    ".internal",
    ".local",
    ".localhost",
)

STEALTH_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/135.0.0.0 Safari/537.36"
)
STEALTH_INIT_SCRIPT = """
Object.defineProperty(Navigator.prototype, 'webdriver', {
  get: () => undefined,
  configurable: true,
});
Object.defineProperty(window, 'webdriver', {
  get: () => undefined,
  configurable: true,
});
Object.defineProperty(Navigator.prototype, 'platform', {
  get: () => 'Win32',
  configurable: true,
});
Object.defineProperty(Navigator.prototype, 'language', {
  get: () => 'en-US',
  configurable: true,
});
Object.defineProperty(Navigator.prototype, 'languages', {
  get: () => ['en-US', 'en'],
  configurable: true,
});
Object.defineProperty(Navigator.prototype, 'hardwareConcurrency', {
  get: () => 8,
  configurable: true,
});
Object.defineProperty(Navigator.prototype, 'deviceMemory', {
  get: () => 8,
  configurable: true,
});
window.chrome = window.chrome || { runtime: {} };
window.chrome.app = window.chrome.app || { isInstalled: false };
window.chrome.webstore = window.chrome.webstore || {};
const hookWindowValue = (propertyName, onSet) => {
  let currentValue = window[propertyName];
  try {
    Object.defineProperty(window, propertyName, {
      configurable: true,
      get: () => currentValue,
      set: (value) => {
        currentValue = value;
        try {
          onSet(value);
        } catch (error) {
          // Ignore site-specific hook failures and continue with generic discovery.
        }
      },
    });
  } catch (error) {
    // Ignore sites that lock these globals down early.
  }
  if (typeof currentValue !== 'undefined') {
    try {
      onSet(currentValue);
    } catch (error) {
      // Ignore site-specific hook failures and continue with generic discovery.
    }
  }
};
const patchVendorHeadlessChecks = () => {
  try {
    if (window.ggFramework && typeof window.ggFramework.checkHeadless === 'function') {
      window.ggFramework.checkHeadless = () => false;
    }
  } catch (error) {
    // Ignore site-specific patch failures and continue with generic discovery.
  }
};
hookWindowValue('ggFramework', (value) => {
  if (value && typeof value.checkHeadless === 'function') {
    value.checkHeadless = () => false;
  }
});
hookWindowValue('ggLoader', (value) => {
  if (!value || typeof value.init !== 'function' || value.__otdzenHeadlessWrapped) {
    return;
  }
  const originalInit = value.init.bind(value);
  value.init = (...args) => {
    patchVendorHeadlessChecks();
    return originalInit(...args);
  };
  value.__otdzenHeadlessWrapped = true;
});
patchVendorHeadlessChecks();
setInterval(patchVendorHeadlessChecks, 50);
"""


def _navigation_host(value: str | None) -> str | None:
    normalized = (value or "").strip().lower().rstrip(".")
    if normalized.startswith("[") and normalized.endswith("]"):
        normalized = normalized[1:-1]
    return normalized or None


def _same_or_child_host(host: str | None, parent: str | None) -> bool:
    normalized_host = canonical_domain(host)
    normalized_parent = canonical_domain(parent)
    if not normalized_host or not normalized_parent:
        return False
    return normalized_host == normalized_parent or normalized_host.endswith(f".{normalized_parent}")


def _local_fixture_navigation_enabled() -> bool:
    return os.getenv("OTDZEN_CONTACT_DISCOVERY_ALLOW_LOCAL_FIXTURES", "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def _local_fixture_host_allowed(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        ip_address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip_address.is_loopback


def normalize_contact_discovery_navigation_url(url: str) -> str:
    parsed = urlparse(url.strip())
    if not parsed.scheme:
        parsed = urlparse(f"https://{url.strip()}")
    return parsed.geturl()


def contact_discovery_url_safety_reason(
    url: str,
    dealer_domain: str | None,
    *,
    allow_http: bool = False,
) -> str | None:
    normalized_url = normalize_contact_discovery_navigation_url(url)
    parsed = urlparse(normalized_url)
    scheme = parsed.scheme.lower()
    host = _navigation_host(parsed.hostname)
    if host is None:
        return "missing URL host"
    if parsed.username or parsed.password:
        return "URL credentials are not allowed"
    if _local_fixture_navigation_enabled() and _local_fixture_host_allowed(host):
        if scheme not in {"http", "https"}:
            return "only HTTPS dealer URLs are allowed"
        return None
    allowed_schemes = {"https", "http"} if allow_http else {"https"}
    if scheme not in allowed_schemes:
        return "only HTTPS dealer URLs are allowed"
    try:
        port = parsed.port
    except ValueError:
        return "invalid URL port"
    if port is not None and port not in ({80, 443} if allow_http else {443}):
        return "non-standard URL ports are not allowed"
    if host in BLOCKED_NAVIGATION_HOSTS or host.endswith(BLOCKED_NAVIGATION_SUFFIXES):
        return "local or metadata hosts are not allowed"

    try:
        ip_address = ipaddress.ip_address(host)
    except ValueError:
        ip_address = None
    if ip_address is not None and not ip_address.is_global:
        return "non-public IP addresses are not allowed"

    if not _same_or_child_host(host, dealer_domain):
        return "URL host must match the selected dealer domain"
    return None


def _assert_contact_discovery_navigation_allowed(
    url: str,
    dealer_domain: str | None,
    *,
    allow_http: bool = False,
) -> None:
    reason = contact_discovery_url_safety_reason(url, dealer_domain, allow_http=allow_http)
    if reason is not None:
        raise ValueError(f"Contact discovery navigation blocked: {reason}")

CONTACT_LINK_KEYWORDS = (
    "contact",
    "email",
    "sales",
    "internet",
    "quote",
    "eprice",
    "pricing",
)
CHAT_RECOVERY_PATHS = (
    "/",
    "/contact-us/",
    "/contact-us/index.htm",
    "/contact/",
    "/about-us/contact-us/",
)
CHAT_HOSTILE_PATH_MARKERS = (
    "clicklane",
    "service",
    "parts",
    "finance",
    "trade",
    "payment",
)
CHAT_LAUNCHER_SELECTORS = (
    "button:has-text('Chat')",
    "button:has-text('Live Chat')",
    "button:has-text('Message Us')",
    "button[aria-label*='toggle chat window' i]",
    "button[aria-label*='start chat' i]",
    "button[title*='start chat' i]",
    "button[role='switch'][aria-label*='chat' i]",
    "a:has-text('Chat')",
    "a:has-text('Live Chat')",
    "[role='button'][aria-label*='chat' i]",
    "[aria-label*='live chat' i]",
    "[title*='start chat' i]",
    "[title*='toggle chat window' i]",
    "[title*='chat' i]",
    "[class*='gg-chat' i]",
    "[class*='gubagoo' i]",
    "[class*='chat' i]",
    "[id*='gubagoo' i]",
    "[id*='chat' i]",
)
MESSAGE_INPUT_SELECTORS = (
    "textarea[aria-label*='type your message' i]",
    "textarea[aria-label*='message' i]",
    "textarea[name*='message' i]",
    "textarea[placeholder*='type your message' i]",
    "textarea",
    "input[aria-label*='message' i]",
    "input[name*='message' i]",
    "input[placeholder*='message' i]",
    "[contenteditable='true']",
)
SEND_BUTTON_SELECTORS = (
    "button[aria-label*='send message' i]",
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
    "button:has-text('Sales Inquiry')",
    "button:has-text('Sales inquiry')",
    "button:has-text('Start Chat')",
    "button:has-text('Start chat')",
    "button:has-text('Start')",
    "button:has-text('Continue')",
    "button:has-text('Begin')",
    "button[aria-label*='consent' i]",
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
CHAT_REPLY_NOISE_MARKERS = (
    "serviced by gubagoo",
    "use is subject to terms",
    "messages and data rates may apply",
    "privacy policy",
    "opt out",
    "unsubscribe",
    "manual, automated and pre-recorded",
    "artificial intelligence",
)
CHAT_VENDOR_SELECTORS = (
    "iframe[title*='chat' i], "
    "iframe[src*='chat' i], "
    "iframe[src*='gubagoo' i], "
    "script[src*='gubagoo' i], "
    "script[src*='communicator' i], "
    "script[src*='asbury' i], "
    "[id*='chat' i], "
    "[id*='gubagoo' i], "
    "[class*='chat' i], "
    "[class*='gg-chat' i], "
    "[class*='gubagoo' i], "
    "[data-chat], "
    "[data-chat-expected]"
)
PHONE_PATTERN = re.compile(
    r"(?:\+?1[-.\s]?)?(?:\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4})(?:\s*(?:x|ext\.?|extension)\s*\d{1,5})?",
    flags=re.IGNORECASE,
)
VIN_PATTERN = re.compile(r"\b[A-HJ-NPR-Z0-9]{17}\b", flags=re.IGNORECASE)
STOCK_PATTERN = re.compile(r"\b(?:stock|stk)(?:\s*(?:number|#))?\s*[:#-]?\s*([A-Z0-9-]{3,})\b", flags=re.IGNORECASE)
PRICE_PATTERN = re.compile(r"\$\s?\d{1,3}(?:,\d{3})+(?:\.\d{2})?|\$\s?\d{4,}(?:\.\d{2})?")


def _now_utc() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def _playwright_auto_install_enabled() -> bool:
    raw_value = os.getenv("OTDZEN_PLAYWRIGHT_AUTO_INSTALL")
    if raw_value is None:
        return False
    return raw_value.strip().lower() in {"1", "true", "yes", "on"}


def _missing_playwright_browser_error(exc: Exception) -> bool:
    lowered = str(exc or "").lower()
    return "executable doesn't exist at" in lowered or "playwright was just installed or updated" in lowered


def _launch_failure_requires_browser_install(exc: Exception) -> bool:
    return _playwright_auto_install_enabled() or _missing_playwright_browser_error(exc)


def _install_chromium_browser(*, force: bool = False) -> None:
    global _browser_install_attempted

    if _browser_install_attempted and not force:
        return
    if not force and not _playwright_auto_install_enabled():
        return

    with _browser_install_lock:
        if _browser_install_attempted and not force:
            return
        logger.info("contact_discovery.chromium_install_started")
        install_errors: list[Exception] = []
        install_succeeded = False
        install_env = dict(os.environ)
        install_env.setdefault("PLAYWRIGHT_BROWSERS_PATH", "0")
        for browser_name in ("chromium-headless-shell", "chromium"):
            try:
                subprocess.run(
                    [sys.executable, "-m", "playwright", "install", browser_name],
                    check=True,
                    capture_output=True,
                    text=True,
                    env=install_env,
                )
                install_succeeded = True
            except Exception as exc:
                install_errors.append(exc)
                logger.warning(
                    "contact_discovery.chromium_install_failed",
                    extra={"browser_name": browser_name},
                    exc_info=True,
                )
        if install_succeeded:
            _browser_install_attempted = True
            logger.info("contact_discovery.chromium_install_completed")
            return
        if install_errors:
            raise install_errors[-1]


async def _launch_chromium_browser(playwright: Any) -> Any:
    launch_kwargs = {
        "headless": True,
        "chromium_sandbox": False,
        "args": [
            "--disable-dev-shm-usage",
            "--disable-blink-features=AutomationControlled",
            "--disable-extensions",
            "--disable-gpu",
            "--no-sandbox",
            "--no-zygote",
        ],
    }
    try:
        return await playwright.chromium.launch(**launch_kwargs)
    except Exception as exc:
        logger.warning("contact_discovery.chromium_launch_failed", exc_info=True)
        if not _launch_failure_requires_browser_install(exc):
            raise
        await asyncio.to_thread(_install_chromium_browser, force=_missing_playwright_browser_error(exc))
        return await playwright.chromium.launch(**launch_kwargs)


def _browser_context_kwargs() -> dict[str, Any]:
    return {
        "user_agent": STEALTH_USER_AGENT,
        "locale": "en-US",
        "timezone_id": "America/Chicago",
        "viewport": {"width": 1440, "height": 900},
        "color_scheme": "light",
        "ignore_https_errors": True,
    }


def _http_fallback_url(url: str, exc: Exception) -> str | None:
    lowered_error = str(exc).lower()
    if not url.startswith("https://"):
        return None
    if not any(
        marker in lowered_error
        for marker in (
            "err_connection_refused",
            "err_connection_closed",
            "err_ssl",
        )
    ):
        return None
    return f"http://{url[len('https://'):]}"


def _canonical_chat_url(url: str | None) -> str:
    parsed = urlparse((url or "").strip())
    if not parsed.scheme or not parsed.netloc:
        return (url or "").strip()
    path = parsed.path or "/"
    if path != "/" and path.endswith("/"):
        path = path.rstrip("/")
    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}{path}"


def _same_chat_host(left_url: str | None, right_url: str | None) -> bool:
    left_host = urlparse((left_url or "").strip()).netloc.lower()
    right_host = urlparse((right_url or "").strip()).netloc.lower()
    if not left_host or not right_host:
        return False
    left_naked = left_host[4:] if left_host.startswith("www.") else left_host
    right_naked = right_host[4:] if right_host.startswith("www.") else right_host
    return left_naked == right_naked


def _chat_host_candidates(*urls: str) -> list[str]:
    hosts: list[str] = []
    for raw_url in urls:
        parsed = urlparse((raw_url or "").strip())
        host = parsed.netloc.lower()
        if not host:
            continue
        naked = host[4:] if host.startswith("www.") else host
        for candidate in (host, naked, f"www.{naked}"):
            if candidate and candidate not in hosts:
                hosts.append(candidate)
    return hosts


def _is_local_chat_host(host: str | None) -> bool:
    normalized = (host or "").strip().lower()
    host_only = normalized.split(":", 1)[0]
    return host_only in {"localhost", "127.0.0.1", "::1", "[::1]"} or normalized.startswith("localhost:")


def _looks_like_chat_hostile_path(url: str | None) -> bool:
    path = (urlparse((url or "").strip()).path or "/").lower()
    if path in {"", "/"}:
        return False
    return any(marker in path for marker in CHAT_HOSTILE_PATH_MARKERS)


def _chat_navigation_candidates(entry_url: str, current_url: str | None) -> list[str]:
    current = (current_url or entry_url or "").strip()
    if not current:
        return []

    parsed_current = urlparse(current)
    parsed_entry = urlparse(entry_url)
    entry_scheme = (parsed_entry.scheme or "").lower()
    current_scheme = (parsed_current.scheme or "").lower()
    preferred_scheme = "https" if "https" in {entry_scheme, current_scheme} else current_scheme or entry_scheme or "https"
    hosts = _chat_host_candidates(current, entry_url)
    candidates: list[str] = []
    recovery_schemes: list[str] = []

    for scheme_candidate in (preferred_scheme, current_scheme, entry_scheme):
        if scheme_candidate and scheme_candidate not in recovery_schemes:
            recovery_schemes.append(scheme_candidate)

    def add(url: str) -> None:
        canonical = _canonical_chat_url(url)
        if canonical and canonical not in candidates:
            candidates.append(canonical)

    add(current)
    if not any(_is_local_chat_host(host) for host in hosts):
        for scheme in recovery_schemes:
            for host in hosts:
                add(f"{scheme}://{host}/")

    current_path = (parsed_current.path or "/").strip() or "/"
    if (current_path != "/" or _looks_like_chat_hostile_path(current)) and not any(
        _is_local_chat_host(host) for host in hosts
    ):
        for path in CHAT_RECOVERY_PATHS[1:]:
            for scheme in recovery_schemes:
                for host in hosts:
                    add(f"{scheme}://{host}{path}")

    return candidates


async def _locator_has_chat_semantics(locator: Any, *, mode: str) -> bool:
    try:
        return bool(
            await locator.evaluate(
                """
                (element, mode) => {
                  const lower = (value) => (value || '').toString().toLowerCase();
                  const tokens = (node) => {
                    if (!node || !(node instanceof Element)) {
                      return '';
                    }
                    return [
                      node.tagName,
                      node.id,
                      node.className,
                      node.getAttribute('role'),
                      node.getAttribute('type'),
                      node.getAttribute('name'),
                      node.getAttribute('title'),
                      node.getAttribute('placeholder'),
                      node.getAttribute('aria-label'),
                      node.getAttribute('aria-labelledby'),
                      node.getAttribute('data-testid'),
                    ]
                      .map(lower)
                      .join(' ');
                  };

                  const direct = tokens(element);
                  const text = lower(element.innerText || element.textContent || '');
                  const lineage = [];
                  let current = element;
                  for (let depth = 0; current && depth < 5; depth += 1, current = current.parentElement) {
                    lineage.push(tokens(current));
                  }
                  const rootNode = element.getRootNode ? element.getRootNode() : null;
                  const rootText = lower(rootNode && 'textContent' in rootNode ? rootNode.textContent || '' : '');
                  const semantic = lineage.join(' ');

                  const hasAny = (haystack, values) => values.some((value) => haystack.includes(value));
                  const chatHints = ['chat', 'message', 'conversation', 'communicator', 'gubagoo', 'gg-', 'sales inquiry', 'text us'];
                  const badFieldHints = ['address', 'search', 'inventory', 'zip', 'city', 'state', 'year', 'model', 'make'];

                  if (mode === 'message') {
                    const tag = lower(element.tagName);
                    const contentEditable = lower(element.getAttribute('contenteditable'));
                    const hasChatContext = hasAny(`${semantic} ${text} ${rootText}`, chatHints);
                    const hasMessageIntent = hasAny(`${direct} ${text}`, ['message', 'type your message', 'reply', 'chat']);
                    const hasBadFieldIntent = hasAny(`${direct} ${text}`, badFieldHints);
                    if (hasBadFieldIntent) {
                      return false;
                    }
                    if (tag === 'textarea' || contentEditable === 'true') {
                      return hasMessageIntent || hasChatContext;
                    }
                    if (tag === 'input') {
                      return hasMessageIntent && hasChatContext;
                    }
                    return false;
                  }

                  if (mode === 'send') {
                    const hasSendIntent = hasAny(`${direct} ${text}`, ['send', 'send message', 'submit chat', 'start chat', 'continue']);
                    const hasChatContext = hasAny(`${semantic} ${text} ${rootText}`, chatHints);
                    if (text.includes('search')) {
                      return false;
                    }
                    return hasSendIntent && (hasChatContext || text.includes('send'));
                  }

                  return true;
                }
                """,
                mode,
            )
        )
    except Exception:
        return False


async def _goto_with_scheme_fallback(page: Any, url: str, *, dealer_domain: str | None = None) -> str:
    _assert_contact_discovery_navigation_allowed(url, dealer_domain, allow_http=False)
    try:
        await page.goto(url, wait_until="domcontentloaded")
        _assert_contact_discovery_navigation_allowed(page.url or url, dealer_domain, allow_http=False)
        return page.url or url
    except Exception as exc:
        if "timeout" in str(exc).lower() and _same_chat_host(page.url, url):
            _assert_contact_discovery_navigation_allowed(page.url or url, dealer_domain, allow_http=False)
            try:
                ready_state = await page.evaluate("() => document.readyState")
            except Exception:
                ready_state = ""
            try:
                body_text = ((await page.locator("body").inner_text(timeout=1000)) or "").strip()
            except Exception:
                body_text = ""
            if ready_state in {"interactive", "complete"} or body_text:
                logger.info(
                    "contact_discovery.goto_timeout_reused %s",
                    json.dumps(
                        {
                            "entry_url": url,
                            "final_url": page.url or url,
                            "ready_state": ready_state,
                            "body_text_length": len(body_text),
                        },
                        sort_keys=True,
                    ),
                )
                return page.url or url
        fallback_url = _http_fallback_url(url, exc)
        if fallback_url is None:
            raise
        _assert_contact_discovery_navigation_allowed(fallback_url, dealer_domain, allow_http=True)
        logger.info(
            "contact_discovery.goto_retry_http %s",
            json.dumps({"entry_url": url, "fallback_url": fallback_url}, sort_keys=True),
        )
        await page.goto(fallback_url, wait_until="domcontentloaded")
        _assert_contact_discovery_navigation_allowed(page.url or fallback_url, dealer_domain, allow_http=True)
        return page.url or fallback_url


def _label_for_source(source_text: str) -> str:
    lowered = source_text.lower()
    if "internet" in lowered:
        return "internet_sales"
    if "sales" in lowered:
        return "sales"
    if "manager" in lowered:
        return "manager"
    return "unknown"


def _quote_request_prompt() -> str:
    return (
        "If you can help in chat for now, please send the stock or VIN, selling price, doc fee, any required dealer-installed "
        "items, and the total out-the-door if you have it."
    )


def _contact_record_prompt() -> str:
    return (
        "To keep the client record clean, please also share your name and the best direct email or phone extension for this quote. "
        "Email is still preferred for the full written breakdown."
    )


def _chat_closeout_prompt() -> str:
    return (
        "Understood. We can continue here for now. Please send any remaining written OTD details in your next reply, and include "
        "a direct email if one becomes available."
    )


def _build_prompt_plan(initial_prompt: str, *, enable_rep_chat: bool, max_turns: int) -> list[dict[str, str]]:
    plan = [{"kind": "intro", "prompt": initial_prompt}]
    request_context = re.sub(r"\s+", " ", initial_prompt).strip()

    def with_context(prompt_text: str) -> str:
        if not request_context:
            return prompt_text
        return f"{request_context}\n\n{prompt_text}"

    if enable_rep_chat:
        plan.extend(
            [
                {"kind": "contact_record", "prompt": with_context(_contact_record_prompt())},
                {"kind": "closeout", "prompt": with_context(_chat_closeout_prompt())},
            ]
        )
    else:
        plan.append({"kind": "email_follow_up", "prompt": with_context(_follow_up_prompt())})
    return plan[: max(max_turns, 1)]


def _extract_phones_from_text(text: str | None) -> list[str]:
    raw_text = (text or "").strip()
    if not raw_text:
        return []
    phones = {
        re.sub(r"\s+", " ", match.group(0)).strip()
        for match in PHONE_PATTERN.finditer(raw_text)
        if len(re.sub(r"\D", "", match.group(0))) >= 10
    }
    return sorted(phones)


def _extract_vins_from_text(text: str | None) -> list[str]:
    raw_text = (text or "").strip().upper()
    if not raw_text:
        return []
    return sorted({match.group(0) for match in VIN_PATTERN.finditer(raw_text)})


def _extract_stock_numbers_from_text(text: str | None) -> list[str]:
    raw_text = (text or "").strip()
    if not raw_text:
        return []
    return sorted({match.group(1).upper() for match in STOCK_PATTERN.finditer(raw_text)})


def _extract_price_mentions(text: str | None) -> list[str]:
    raw_text = (text or "").strip()
    if not raw_text:
        return []
    return sorted({match.group(0).replace(" ", "") for match in PRICE_PATTERN.finditer(raw_text)})


def _extract_workflow_entities(text: str | None) -> dict[str, list[str]]:
    return {
        "emails": extract_emails_from_text(text),
        "phones": _extract_phones_from_text(text),
        "vins": _extract_vins_from_text(text),
        "stock_numbers": _extract_stock_numbers_from_text(text),
        "price_mentions": _extract_price_mentions(text),
    }


def _empty_workflow_state() -> dict[str, Any]:
    return {
        "dealer_reply_count": 0,
        "emails": set(),
        "phones": set(),
        "vins": set(),
        "stock_numbers": set(),
        "price_mentions": set(),
    }


def _update_workflow_state(state: dict[str, Any], text: str | None) -> dict[str, list[str]]:
    entities = _extract_workflow_entities(text)
    state["dealer_reply_count"] = int(state.get("dealer_reply_count", 0)) + 1
    for key in ("emails", "phones", "vins", "stock_numbers", "price_mentions"):
        bucket = state.setdefault(key, set())
        bucket.update(entities[key])
    return entities


def _workflow_has_engagement(state: dict[str, Any]) -> bool:
    return int(state.get("dealer_reply_count", 0)) > 0


def _build_workflow_summary(
    *,
    workflow_mode: str,
    prompt_plan: list[dict[str, str]],
    sent_prompt_kinds: list[str],
    state: dict[str, Any],
    page_scan_phones: list[str] | None,
    status: str,
    failure_reason: str | None,
    final_url: str | None,
) -> dict[str, Any]:
    emails = sorted(state.get("emails", set()))
    normalized_page_scan_phones = {
        normalize_sms_phone(value) or value
        for value in (page_scan_phones or [])
        if value
    }
    phones = sorted({*state.get("phones", set()), *normalized_page_scan_phones})
    vins = sorted(state.get("vins", set()))
    stock_numbers = sorted(state.get("stock_numbers", set()))
    price_mentions = sorted(state.get("price_mentions", set()))
    dealer_reply_count = int(state.get("dealer_reply_count", 0))
    quote_signals_present = bool(vins or stock_numbers or price_mentions)
    if emails:
        handoff_recommended = "email"
        record_quality = "durable"
    elif dealer_reply_count > 0:
        handoff_recommended = "manual_chat_review"
        record_quality = "chat_transcript_only"
    elif phones:
        handoff_recommended = "sms"
        record_quality = "phone_capture"
    else:
        handoff_recommended = "retry_or_manual_review"
        record_quality = "no_engagement"
    return {
        "workflow_mode": workflow_mode,
        "status": status,
        "failure_reason": failure_reason,
        "planned_prompt_kinds": [item["kind"] for item in prompt_plan],
        "sent_prompt_kinds": sent_prompt_kinds,
        "dealer_reply_count": dealer_reply_count,
        "emails": emails,
        "phones": phones,
        "vins": vins,
        "stock_numbers": stock_numbers,
        "price_mentions": price_mentions,
        "quote_signals_present": quote_signals_present,
        "handoff_recommended": handoff_recommended,
        "client_record_quality": record_quality,
        "final_url": final_url,
    }


def _append_workflow_summary_artifact(artifacts: list[BrowserArtifact], workflow_summary: dict[str, Any]) -> None:
    artifacts.append(
        BrowserArtifact(
            filename="contact-discovery-summary.json",
            content_type="application/json",
            blob_bytes=json.dumps(workflow_summary, indent=2, sort_keys=True).encode("utf-8"),
            evidence_type="contact_discovery_workflow_json",
            metadata={
                "status": workflow_summary.get("status"),
                "workflow_mode": workflow_summary.get("workflow_mode"),
                "handoff_recommended": workflow_summary.get("handoff_recommended"),
            },
        )
    )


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


async def _chat_scope_payload(context: Any) -> dict[str, str]:
    composer = await _visible_locator(context, MESSAGE_INPUT_SELECTORS)
    anchor = composer or await _visible_locator(context, START_BUTTON_SELECTORS)
    if anchor is None:
        return {"text": await _safe_body_text(context), "html": await _safe_body_html(context)}
    try:
        payload = await anchor.evaluate(
            """
            (element) => {
              const textFor = (node) => (node?.innerText || node?.textContent || '').trim();
              const score = (node) => {
                if (!node || !(node instanceof Element)) {
                  return -9999;
                }
                const text = textFor(node);
                if (!text) {
                  return -9999;
                }
                const className = (node.className || '').toString().toLowerCase();
                const id = (node.id || '').toLowerCase();
                const role = (node.getAttribute('role') || '').toLowerCase();
                const tag = node.tagName.toLowerCase();
                let value = 0;
                if (
                  className.includes('chat') ||
                  className.includes('gg-') ||
                  className.includes('gubagoo') ||
                  className.includes('communicator') ||
                  className.includes('conversation') ||
                  className.includes('widget') ||
                  className.includes('panel')
                ) {
                  value += 6;
                }
                if (id.includes('chat') || id.includes('gubagoo')) {
                  value += 4;
                }
                if (role === 'dialog' || role === 'log' || role === 'region') {
                  value += 3;
                }
                if (node.querySelector('[role=\"log\"], #log, [class*=\"log\"], [class*=\"message\"], [class*=\"messages\"], [class*=\"conversation\"]')) {
                  value += 3;
                }
                if (node.querySelector('textarea, input, [contenteditable=\"true\"]')) {
                  value += 1;
                }
                if (node.querySelector('button')) {
                  value += 1;
                }
                if (tag === 'body' || tag === 'html') {
                  value -= 2;
                }
                if (text.length <= 4000) {
                  value += 2;
                }
                if (text.length > 12000) {
                  value -= 5;
                }
                return value;
              };

              let best = null;
              let bestScore = -9999;
              let bestLength = 0;
              let node = element instanceof Element ? element : null;
              while (node) {
                const currentScore = score(node);
                const currentLength = textFor(node).length;
                if (
                  currentScore > bestScore ||
                  (currentScore === bestScore && currentLength > bestLength && currentLength <= 5000)
                ) {
                  best = node;
                  bestScore = currentScore;
                  bestLength = currentLength;
                }
                node = node.parentElement;
              }

              const target = best || element;
              return {
                text: textFor(target),
                html: (target instanceof Element ? target.innerHTML : '') || '',
              };
            }
            """
        )
    except Exception:
        return {"text": await _safe_body_text(context), "html": await _safe_body_html(context)}
    if not isinstance(payload, dict):
        return {"text": await _safe_body_text(context), "html": await _safe_body_html(context)}
    text_value = str(payload.get("text") or "").strip()
    html_value = str(payload.get("html") or "").strip()
    if not text_value:
        text_value = await _safe_body_text(context)
    if not html_value:
        html_value = await _safe_body_html(context)
    return {"text": text_value, "html": html_value}


async def _chat_scope_text(context: Any) -> str:
    return (await _chat_scope_payload(context)).get("text", "").strip()


async def _chat_scope_html(context: Any) -> str:
    return (await _chat_scope_payload(context)).get("html", "").strip()


async def _context_url(context: Any) -> str | None:
    try:
        return getattr(context, "url", None) or None
    except Exception:
        return None


def _page_contexts(page: Any) -> list[Any]:
    return [page] + [frame for frame in page.frames if frame != page.main_frame]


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
    shadow_mode = _shadow_mode_for_selectors(selectors)
    for selector in selectors:
        try:
            locator = context.locator(selector)
            count = await locator.count()
        except Exception:
            continue
        for index in range(min(count, 6)):
            candidate = locator.nth(index)
            try:
                if not await candidate.is_visible():
                    continue
            except Exception:
                continue
            if shadow_mode in {"message", "send"} and not await _locator_has_chat_semantics(candidate, mode=shadow_mode):
                continue
            return candidate
    if shadow_mode is not None:
        shadow_candidate = await _visible_shadow_element(context, mode=shadow_mode)
        if shadow_candidate is not None:
            return shadow_candidate
    return None


async def _visible_locator_across_contexts(page: Any, selectors: tuple[str, ...]):
    for context in _page_contexts(page):
        locator = await _visible_locator(context, selectors)
        if locator is not None:
            return locator
    return None


async def _chat_surface_ready(page: Any) -> bool:
    message_input = await _visible_locator_across_contexts(page, MESSAGE_INPUT_SELECTORS)
    if message_input is not None:
        return True
    start_button = await _visible_locator_across_contexts(page, START_BUTTON_SELECTORS)
    return start_button is not None


async def _chat_related_dom_present(page: Any) -> bool:
    for context in _page_contexts(page):
        try:
            count = await context.locator(CHAT_VENDOR_SELECTORS).count()
            if count > 0:
                return True
        except Exception:
            continue
    try:
        return bool(
            await page.evaluate(
                """
                () => Boolean(
                  window.ggChat ||
                  window.gubagoo ||
                  window.Gubagoo ||
                  window.AsburyCommunicator ||
                  window.Communicator
                )
                """
            )
        )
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


async def _scan_single_page(
    page: Any,
    *,
    source_url: str,
    dealer_domain: str | None,
) -> tuple[DiscoveredEmail | None, list[str]]:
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
    phones = _extract_phones_from_text(body_text)
    for anchor in anchors:
        emails.extend(extract_emails_from_href(anchor.get("href")))
    best = choose_best_email(emails, dealer_domain=dealer_domain)
    if not best:
        return None, phones
    return DiscoveredEmail(
        value=best,
        label=_label_for_source(body_text),
        confidence=0.98 if dealer_domain and best.endswith(dealer_domain.lower()) else 0.9,
        source_type="page_scan",
        source_url=source_url,
        metadata={"scan_scope": "single_page"},
    ), phones


async def _scan_visible_email(
    page: Any,
    context: Any,
    *,
    entry_url: str,
    dealer_domain: str | None,
) -> tuple[DiscoveredEmail | None, dict[str, Any]]:
    page_email, page_phones = await _scan_single_page(page, source_url=page.url or entry_url, dealer_domain=dealer_domain)
    aggregated_phones = sorted(set(page_phones))
    if page_email is not None:
        return page_email, {
            "page_scan_urls": [page.url or entry_url],
            "contact_link_count": 0,
            "page_scan_phones": aggregated_phones,
        }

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
            scanned_url = await _goto_with_scheme_fallback(scan_page, candidate_url, dealer_domain=dealer_domain)
            scanned_urls.append(scanned_url)
            scanned_email, scanned_phones = await _scan_single_page(
                scan_page,
                source_url=scanned_url,
                dealer_domain=dealer_domain,
            )
            aggregated_phones = sorted({*aggregated_phones, *scanned_phones})
            if scanned_email is not None:
                return scanned_email, {
                    "page_scan_urls": scanned_urls,
                    "contact_link_count": len(candidate_urls),
                    "page_scan_phones": aggregated_phones,
                }
        finally:
            await scan_page.close()
    return None, {
        "page_scan_urls": scanned_urls,
        "contact_link_count": len(candidate_urls),
        "page_scan_phones": aggregated_phones,
    }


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
                  const hasChatSemantic = (
                    text.includes('chat') ||
                    text.includes('message us') ||
                    text.includes('start chat') ||
                    aria.includes('chat') ||
                    aria.includes('toggle chat window') ||
                    aria.includes('start chat') ||
                    title.includes('chat') ||
                    title.includes('start chat') ||
                    className.includes('gg-chat') ||
                    className.includes('gubagoo') ||
                    className.includes('chat') ||
                    id.includes('gubagoo') ||
                    id.includes('chat')
                  );
                  return (
                    (['button', 'a'].includes(element.tagName.toLowerCase()) || role === 'button' || role === 'switch') &&
                    hasChatSemantic
                  );
                },
                messageOrSendContext: (element, kind) => {
                  const lower = (value) => (value || '').toString().toLowerCase();
                  const tokens = (node) => {
                    if (!node || !(node instanceof Element)) {
                      return '';
                    }
                    return [
                      node.tagName,
                      node.id,
                      node.className,
                      node.getAttribute('role'),
                      node.getAttribute('type'),
                      node.getAttribute('name'),
                      node.getAttribute('title'),
                      node.getAttribute('placeholder'),
                      node.getAttribute('aria-label'),
                      node.getAttribute('aria-labelledby'),
                      node.getAttribute('data-testid'),
                    ]
                      .map(lower)
                      .join(' ');
                  };
                  const direct = tokens(element);
                  const text = lower(element.innerText || element.textContent || '');
                  const lineage = [];
                  let current = element;
                  for (let depth = 0; current && depth < 5; depth += 1, current = current.parentElement) {
                    lineage.push(tokens(current));
                  }
                  const rootNode = element.getRootNode ? element.getRootNode() : null;
                  const rootText = lower(rootNode && 'textContent' in rootNode ? rootNode.textContent || '' : '');
                  const semantic = lineage.join(' ');
                  const hasAny = (haystack, values) => values.some((value) => haystack.includes(value));
                  const chatHints = ['chat', 'message', 'conversation', 'communicator', 'gubagoo', 'gg-', 'sales inquiry', 'text us'];
                  const badFieldHints = ['address', 'search', 'inventory', 'zip', 'city', 'state', 'year', 'model', 'make'];
                  if (kind === 'message') {
                    const tag = lower(element.tagName);
                    const type = lower(element.getAttribute('type'));
                    const contentEditable = lower(element.getAttribute('contenteditable'));
                    const hasChatContext = hasAny(`${semantic} ${text} ${rootText}`, chatHints);
                    const hasMessageIntent = hasAny(`${direct} ${text}`, ['message', 'type your message', 'reply', 'chat']);
                    const hasBadFieldIntent = hasAny(`${direct} ${text}`, badFieldHints);
                    if (hasBadFieldIntent) {
                        return false;
                    }
                    return (
                      tag === 'textarea' ||
                      contentEditable === 'true' ||
                      (tag === 'input' && type === 'text')
                    ) && (hasMessageIntent || hasChatContext) && !(tag === 'input' && !hasMessageIntent);
                  }
                  if (kind === 'send') {
                    const hasSendIntent = hasAny(`${direct} ${text}`, ['send', 'send message', 'submit chat', 'start chat', 'continue']);
                    const hasChatContext = hasAny(`${semantic} ${text} ${rootText}`, chatHints);
                    return !text.includes('search') && hasSendIntent && (hasChatContext || text.includes('send'));
                  }
                  return false;
                },
                message: (element) => {
                  const tag = element.tagName.toLowerCase();
                  const type = (element.getAttribute('type') || '').toLowerCase();
                  return (
                    (
                      tag === 'textarea' ||
                      element.getAttribute('contenteditable') === 'true' ||
                      (tag === 'input' && type === 'text')
                    ) &&
                    matches.messageOrSendContext(element, 'message')
                  );
                },
                send: (element) => {
                  return (
                    ['button', 'input'].includes(element.tagName.toLowerCase()) &&
                    matches.messageOrSendContext(element, 'send')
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
                  const aria = (element.getAttribute('aria-label') || '').toLowerCase();
                  return ['button', 'a'].includes(element.tagName.toLowerCase()) && ['sales inquiry', 'start', 'continue', 'begin', 'consent'].some((value) => text.includes(value) || aria.includes(value));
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
        launcher = await _visible_locator_across_contexts(page, CHAT_LAUNCHER_SELECTORS)
        if launcher is not None:
            return launcher, CONTACT_DISCOVERY_FOUND_EMAIL
        if await _chat_surface_ready(page):
            return None, CONTACT_DISCOVERY_FOUND_EMAIL
        page_text = combined_text.lower()
        if any(marker in page_text for marker in LOADING_MARKERS):
            saw_loading_signal = True
        if await _chat_related_dom_present(page):
            saw_loading_signal = True
        await page.wait_for_timeout(250)
    return None, CONTACT_DISCOVERY_WIDGET_LOAD_TIMEOUT if saw_loading_signal else CONTACT_DISCOVERY_NO_WIDGET


async def _click_chat_launcher(launcher: Any) -> bool:
    click_attempts = (
        lambda: launcher.click(timeout=2500),
        lambda: launcher.click(timeout=2500, force=True),
        lambda: launcher.dispatch_event("click"),
        lambda: launcher.evaluate("(element) => element.click()"),
    )
    try:
        await launcher.scroll_into_view_if_needed(timeout=1000)
    except Exception:
        pass
    for attempt in click_attempts:
        try:
            await attempt()
            return True
        except Exception:
            continue
    return False


async def _open_chat_widget(page: Any, *, widget_wait_seconds: float) -> tuple[bool, str]:
    if await _chat_surface_ready(page):
        return True, CONTACT_DISCOVERY_FOUND_EMAIL
    launcher, status = await _wait_for_widget(page, wait_seconds=widget_wait_seconds)
    if launcher is None and await _chat_surface_ready(page):
        return True, CONTACT_DISCOVERY_FOUND_EMAIL
    if launcher is None:
        return False, status
    pre_click_dead_end = _classify_dead_end_from_text(await _combined_chat_text(page))
    if pre_click_dead_end is not None:
        return False, pre_click_dead_end
    if not await _click_chat_launcher(launcher):
        return False, CONTACT_DISCOVERY_NO_WIDGET
    deadline = asyncio.get_running_loop().time() + max(widget_wait_seconds, 2.0)
    while asyncio.get_running_loop().time() < deadline:
        await page.wait_for_timeout(250)
        if await _chat_surface_ready(page):
            return True, CONTACT_DISCOVERY_FOUND_EMAIL
        post_click_dead_end = _classify_dead_end_from_text(await _combined_chat_text(page))
        if post_click_dead_end is not None:
            return False, post_click_dead_end
    return False, CONTACT_DISCOVERY_WIDGET_LOAD_TIMEOUT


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
    for _ in range(6):
        for context in _page_contexts(page):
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
                    await _click_chat_launcher(start_button)
                    await page.wait_for_timeout(400)
                except Exception:
                    continue
                message_input = await _visible_locator(context, MESSAGE_INPUT_SELECTORS)
                if message_input is not None:
                    return context, None
        await page.wait_for_timeout(300)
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

    async def input_still_contains_prompt() -> bool:
        try:
            current_value = await message_input.evaluate(
                """
                (element) => {
                  if ('value' in element) {
                    return element.value || '';
                  }
                  return (element.innerText || element.textContent || '');
                }
                """
            )
        except Exception:
            return False
        return re.sub(r"\s+", " ", str(current_value).strip()) == re.sub(r"\s+", " ", prompt_text.strip())

    send_button = await _visible_locator(context, SEND_BUTTON_SELECTORS)
    if send_button is not None:
        try:
            await send_button.click(timeout=2000)
            await context.wait_for_timeout(350)
            if not await input_still_contains_prompt():
                return True
        except Exception:
            pass
    try:
        await message_input.press("Enter")
        await context.wait_for_timeout(350)
        return not await input_still_contains_prompt()
    except Exception:
        return False


def _delta_text(previous_text: str, current_text: str) -> str:
    if previous_text and current_text.startswith(previous_text):
        return current_text[len(previous_text) :].strip()
    return current_text.strip()


def _clean_chat_reply_delta(delta_text: str, *, sent_prompt_text: str | None) -> str | None:
    normalized_prompt = re.sub(r"\s+", " ", (sent_prompt_text or "").strip()).lower()
    cleaned_lines: list[str] = []
    seen: set[str] = set()
    for raw_line in delta_text.splitlines():
        line = re.sub(r"\s+", " ", raw_line).strip()
        lowered = line.lower()
        if not line:
            continue
        if normalized_prompt and (
            lowered == normalized_prompt
            or lowered in normalized_prompt
            or (normalized_prompt in lowered and len(lowered) >= max(len(normalized_prompt) - 8, 24))
        ):
            continue
        if any(marker in lowered for marker in CHAT_REPLY_NOISE_MARKERS):
            continue
        if lowered in {"start chat", "sales inquiry", "service inquiry", "text", "a few seconds ago"}:
            continue
        if len(lowered.split()) <= 3 and not any(ch.isdigit() for ch in lowered) and not any(
            token in lowered for token in ("@", "?", "!", "$", "stock", "vin", "price", "quote")
        ):
            continue
        if lowered in seen:
            continue
        seen.add(lowered)
        cleaned_lines.append(line)
    cleaned = "\n".join(cleaned_lines).strip()
    return cleaned or None


async def _wait_for_new_chat_text(
    context: Any,
    *,
    baseline_text: str,
    timeout_seconds: float,
    sent_prompt_text: str | None,
) -> tuple[str | None, str]:
    current_baseline = baseline_text
    deadline = asyncio.get_running_loop().time() + timeout_seconds
    while asyncio.get_running_loop().time() < deadline:
        await context.wait_for_timeout(300)
        current_text = await _chat_scope_text(context)
        if current_text and current_text != current_baseline:
            delta = _delta_text(current_baseline, current_text) or current_text
            cleaned_delta = _clean_chat_reply_delta(delta, sent_prompt_text=sent_prompt_text)
            current_baseline = current_text
            if cleaned_delta:
                return cleaned_delta, current_text
    return None, current_baseline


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
    enable_rep_chat: bool = False,
    max_chat_turns: int | None = None,
    capture_trace: bool = False,
) -> BrowserDiscoveryResult:
    try:
        from playwright.async_api import async_playwright
    except ImportError as exc:
        raise RuntimeError("Playwright is not installed for contact discovery") from exc

    reply_timeout = timeout_seconds if timeout_seconds is not None else contact_discovery_reply_timeout_seconds()
    widget_timeout = widget_wait_seconds if widget_wait_seconds is not None else contact_discovery_widget_wait_seconds()
    turn_limit = max(max_chat_turns if max_chat_turns is not None else contact_discovery_max_chat_turns(), 1)
    workflow_mode = "rep_chat" if enable_rep_chat else "email_handoff"
    prompt_plan = _build_prompt_plan(prompt_text, enable_rep_chat=enable_rep_chat, max_turns=turn_limit)
    workflow_state = _empty_workflow_state()
    sent_prompt_kinds: list[str] = []
    metrics: dict[str, Any] = {
        "page_scan_urls": [],
        "contact_link_count": 0,
        "chat_opened": False,
        "outbound_message_count": 0,
        "follow_up_count": 0,
        "dealer_reply_count": 0,
        "frame_count": 0,
        "enable_chat_fallback": enable_chat_fallback,
        "enable_rep_chat": enable_rep_chat,
        "workflow_mode": workflow_mode,
        "max_chat_turns": turn_limit,
        "workflow_prompt_kinds": [item["kind"] for item in prompt_plan],
    }

    async with async_playwright() as playwright:
        browser = await _launch_chromium_browser(playwright)
        context = await browser.new_context(**_browser_context_kwargs())
        await context.add_init_script(STEALTH_INIT_SCRIPT)
        if capture_trace:
            await context.tracing.start(screenshots=True, snapshots=True)
        page = await context.new_page()
        artifacts: list[BrowserArtifact] = []
        try:
            final_screenshot_captured = False

            async def ensure_final_screenshot() -> None:
                nonlocal final_screenshot_captured
                if final_screenshot_captured:
                    return
                artifacts.append(
                    await _capture_page_artifact(
                        page,
                        filename="contact-discovery-final.png",
                        evidence_type="contact_discovery_final_screenshot",
                    )
                )
                final_screenshot_captured = True

            def finalize_result(
                *,
                status: str,
                discovery_channel: str,
                final_url: str | None,
                contact_email: DiscoveredEmail | None = None,
                failure_reason: str | None = None,
                chat_widget_origin: str | None = None,
                transcript_entries: list[TranscriptEntry] | None = None,
            ) -> BrowserDiscoveryResult:
                metrics["dealer_reply_count"] = int(workflow_state.get("dealer_reply_count", 0))
                metrics["workflow_summary"] = _build_workflow_summary(
                    workflow_mode=workflow_mode,
                    prompt_plan=prompt_plan,
                    sent_prompt_kinds=sent_prompt_kinds,
                    state=workflow_state,
                    page_scan_phones=metrics.get("page_scan_phones") if isinstance(metrics.get("page_scan_phones"), list) else [],
                    status=status,
                    failure_reason=failure_reason,
                    final_url=final_url,
                )
                _append_workflow_summary_artifact(artifacts, metrics["workflow_summary"])
                return BrowserDiscoveryResult(
                    status=status,
                    discovery_channel=discovery_channel,
                    final_url=final_url,
                    contact_email=contact_email,
                    failure_reason=failure_reason,
                    chat_widget_origin=chat_widget_origin,
                    transcript_entries=transcript_entries or [],
                    artifacts=artifacts,
                    metrics_json=metrics,
                )

            await _goto_with_scheme_fallback(page, entry_url, dealer_domain=dealer_domain)
            artifacts.append(
                await _capture_page_artifact(
                    page,
                    filename="contact-discovery-entry.png",
                    evidence_type="contact_discovery_entry_screenshot",
                )
            )

            if not enable_chat_fallback:
                return finalize_result(
                    status=CONTACT_DISCOVERY_POLICY_BLOCKED,
                    discovery_channel="page_scan",
                    final_url=page.url,
                    failure_reason="Webchat fallback is disabled by feature flag",
                )

            aggregated_page_scan_urls: list[str] = []
            aggregated_contact_link_count = 0
            metrics["chat_attempt_urls"] = []
            navigation_candidates = _chat_navigation_candidates(entry_url, page.url or entry_url)
            opened = False
            widget_status = CONTACT_DISCOVERY_NO_WIDGET

            for candidate_index, candidate_url in enumerate(navigation_candidates):
                if candidate_index > 0 and _canonical_chat_url(page.url or "") != _canonical_chat_url(candidate_url):
                    await _goto_with_scheme_fallback(page, candidate_url, dealer_domain=dealer_domain)
                    artifacts.append(
                        await _capture_page_artifact(
                            page,
                            filename=f"contact-discovery-reentry-{candidate_index}.png",
                            evidence_type="contact_discovery_reentry_screenshot",
                        )
                    )

                current_attempt_url = _canonical_chat_url(page.url or candidate_url)
                if current_attempt_url and current_attempt_url not in metrics["chat_attempt_urls"]:
                    metrics["chat_attempt_urls"].append(current_attempt_url)

                discovered_email, scan_metrics = await _scan_visible_email(
                    page,
                    context,
                    entry_url=entry_url,
                    dealer_domain=dealer_domain,
                )
                for scanned_url in scan_metrics.get("page_scan_urls", []):
                    canonical_scanned_url = _canonical_chat_url(scanned_url)
                    if canonical_scanned_url and canonical_scanned_url not in aggregated_page_scan_urls:
                        aggregated_page_scan_urls.append(canonical_scanned_url)
                aggregated_contact_link_count = max(
                    aggregated_contact_link_count,
                    int(scan_metrics.get("contact_link_count", 0) or 0),
                )
                metrics["page_scan_phones"] = scan_metrics.get("page_scan_phones", [])
                metrics["page_scan_phone_count"] = len(metrics["page_scan_phones"])
                metrics["frame_count"] = len(page.frames)
                if discovered_email is not None:
                    metrics["page_scan_urls"] = aggregated_page_scan_urls
                    metrics["contact_link_count"] = aggregated_contact_link_count
                    await ensure_final_screenshot()
                    return finalize_result(
                        status=CONTACT_DISCOVERY_FOUND_EMAIL,
                        discovery_channel="page_scan",
                        final_url=page.url,
                        contact_email=discovered_email,
                    )

                opened, widget_status = await _open_chat_widget(page, widget_wait_seconds=widget_timeout)
                if opened:
                    break
                if widget_status not in {CONTACT_DISCOVERY_NO_WIDGET, CONTACT_DISCOVERY_WIDGET_LOAD_TIMEOUT}:
                    metrics["page_scan_urls"] = aggregated_page_scan_urls
                    metrics["contact_link_count"] = aggregated_contact_link_count
                    return finalize_result(
                        status=widget_status,
                        discovery_channel="page_scan",
                        final_url=page.url,
                        failure_reason="Live chat launcher was not available for interaction",
                    )

            metrics["page_scan_urls"] = aggregated_page_scan_urls
            metrics["contact_link_count"] = aggregated_contact_link_count
            if not opened:
                return finalize_result(
                    status=widget_status,
                    discovery_channel="page_scan",
                    final_url=page.url,
                    failure_reason="Live chat launcher was not available for interaction",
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
                await ensure_final_screenshot()
                return finalize_result(
                    status=dead_end,
                    discovery_channel="webchat",
                    final_url=page.url,
                    failure_reason=f"Chat flow stopped with {dead_end}",
                )

            chat_context, prepare_error = await _prepare_chat_context(
                page,
                alias_name=alias_name,
                alias_email=alias_email,
                alias_phone=alias_phone,
            )
            if chat_context is None:
                await ensure_final_screenshot()
                return finalize_result(
                    status=prepare_error or CONTACT_DISCOVERY_NO_WIDGET,
                    discovery_channel="webchat",
                    final_url=page.url,
                    failure_reason="Unable to reach a supported live chat composer",
                )

            baseline_text = await _chat_scope_text(chat_context)
            transcript_entries: list[TranscriptEntry] = []
            chat_widget_origin = await _context_url(chat_context) or page.url
            current_full_text = baseline_text

            for index, prompt_step in enumerate(prompt_plan):
                prompt_kind = prompt_step["kind"]
                outbound_text = prompt_step["prompt"]
                if not await _send_prompt(chat_context, prompt_text=outbound_text):
                    await ensure_final_screenshot()
                    return finalize_result(
                        status=(
                            CONTACT_DISCOVERY_NO_WIDGET
                            if index == 0 and not _workflow_has_engagement(workflow_state)
                            else CONTACT_DISCOVERY_CHAT_ENGAGED
                            if enable_rep_chat and _workflow_has_engagement(workflow_state)
                            else CONTACT_DISCOVERY_EMAIL_NOT_PROVIDED
                        ),
                        discovery_channel="webchat",
                        final_url=page.url,
                        failure_reason=(
                            "Chat prompt could not be sent through the visible UI"
                            if index == 0
                            else f"Chat workflow stopped before the {prompt_kind} prompt could be sent"
                        ),
                        chat_widget_origin=chat_widget_origin,
                        transcript_entries=transcript_entries,
                    )

                sent_prompt_kinds.append(prompt_kind)
                metrics["outbound_message_count"] = len(sent_prompt_kinds)
                metrics["follow_up_count"] = max(len(sent_prompt_kinds) - 1, 0)
                metrics["scripted_turn_count"] = len(sent_prompt_kinds)
                transcript_entries.append(
                    TranscriptEntry(
                        role="otdzen",
                        text=outbound_text,
                        timestamp=_now_utc(),
                        metadata={"workflow_step": prompt_kind, "workflow_mode": workflow_mode},
                    )
                )
                if index == 0:
                    artifacts.append(
                        await _capture_page_artifact(
                            page,
                            filename="contact-discovery-sent.png",
                            evidence_type="contact_discovery_sent_screenshot",
                        )
                    )

                reply_delta, current_full_text = await _wait_for_new_chat_text(
                    chat_context,
                    baseline_text=current_full_text,
                    timeout_seconds=reply_timeout,
                    sent_prompt_text=outbound_text,
                )
                if reply_delta is None:
                    await ensure_final_screenshot()
                    return finalize_result(
                        status=(
                            CONTACT_DISCOVERY_WIDGET_LOAD_TIMEOUT
                            if index == 0 and not _workflow_has_engagement(workflow_state)
                            else CONTACT_DISCOVERY_CHAT_ENGAGED
                            if enable_rep_chat and _workflow_has_engagement(workflow_state)
                            else CONTACT_DISCOVERY_EMAIL_NOT_PROVIDED
                        ),
                        discovery_channel="webchat",
                        final_url=page.url,
                        failure_reason=(
                            "Dealer reply was not observed before timeout"
                            if index == 0
                            else "Dealer stopped replying before the scripted chat workflow completed"
                        ),
                        chat_widget_origin=chat_widget_origin,
                        transcript_entries=transcript_entries,
                    )

                reply_entities = _update_workflow_state(workflow_state, reply_delta)
                metrics["dealer_reply_count"] = int(workflow_state["dealer_reply_count"])
                transcript_entries.append(
                    TranscriptEntry(
                        role="dealer",
                        text=reply_delta,
                        extracted_emails=reply_entities["emails"],
                        timestamp=_now_utc(),
                        raw_html_excerpt=await _chat_scope_html(chat_context),
                        metadata={
                            "workflow_step": prompt_kind,
                            "workflow_mode": workflow_mode,
                            "entities": reply_entities,
                        },
                    )
                )

                dead_end = _classify_dead_end_from_text(reply_delta)
                if dead_end is not None:
                    await ensure_final_screenshot()
                    return finalize_result(
                        status=dead_end,
                        discovery_channel="webchat",
                        final_url=page.url,
                        failure_reason=f"Dealer reply classified as {dead_end}",
                        chat_widget_origin=chat_widget_origin,
                        transcript_entries=transcript_entries,
                    )

                best_email = choose_best_email(reply_entities["emails"], dealer_domain=dealer_domain)
                if best_email:
                    await ensure_final_screenshot()
                    return finalize_result(
                        status=CONTACT_DISCOVERY_FOUND_EMAIL,
                        discovery_channel="webchat",
                        final_url=page.url,
                        chat_widget_origin=chat_widget_origin,
                        contact_email=DiscoveredEmail(
                            value=best_email,
                            label=_label_for_source(reply_delta),
                            confidence=0.92 if prompt_kind == "intro" else 0.9,
                            source_type="chat_response",
                            source_url=page.url,
                            metadata={
                                "frame_count": len(page.frames),
                                "workflow_mode": workflow_mode,
                                "prompt_kind": prompt_kind,
                                "captured_entities": reply_entities,
                            },
                        ),
                        transcript_entries=transcript_entries,
                    )

            await ensure_final_screenshot()
            final_status = (
                CONTACT_DISCOVERY_CHAT_ENGAGED
                if enable_rep_chat and _workflow_has_engagement(workflow_state)
                else CONTACT_DISCOVERY_EMAIL_NOT_PROVIDED
            )
            final_reason = (
                "Dealer replied in chat but no direct email was captured during the scripted workflow"
                if final_status == CONTACT_DISCOVERY_CHAT_ENGAGED
                else "Dealer chat did not provide a usable email after the scripted workflow completed"
            )
            return finalize_result(
                status=final_status,
                discovery_channel="webchat",
                final_url=page.url,
                chat_widget_origin=chat_widget_origin,
                failure_reason=final_reason,
                transcript_entries=transcript_entries,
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
            return finalize_result(
                status=CONTACT_DISCOVERY_ERROR,
                discovery_channel="webchat",
                final_url=page.url if page else entry_url,
                failure_reason=str(exc),
            )
        finally:
            if capture_trace:
                try:
                    await _append_trace_artifact(artifacts, context)
                except Exception:
                    logger.exception("contact_discovery.trace_capture_failed")
            await browser.close()
