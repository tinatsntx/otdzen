from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class WebformExecutionResult:
    status: str
    result_json: dict[str, Any]
    screenshot_bytes: bytes | None = None
    dom_html: str | None = None


def _split_name(full_name: str | None) -> tuple[str, str]:
    normalized = (full_name or "").strip()
    if not normalized:
        return "", ""
    pieces = normalized.split()
    if len(pieces) == 1:
        return pieces[0], ""
    return pieces[0], " ".join(pieces[1:])


def build_webform_submission_payload(
    *,
    buyer_name: str | None,
    sender_email: str | None,
    sender_phone: str | None,
    subject: str,
    message_body: str,
    overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    first_name, last_name = _split_name(buyer_name)
    payload = {
        "name": buyer_name or "OTDZEN Buying Desk",
        "full_name": buyer_name or "OTDZEN Buying Desk",
        "first_name": first_name or "OTDZEN",
        "last_name": last_name or "Buying Desk",
        "email": sender_email or "",
        "phone": sender_phone or "",
        "subject": subject,
        "message": message_body,
    }
    for key, value in (overrides or {}).items():
        payload[str(key)] = value
    return payload


async def execute_webform_recipe(
    *,
    target_url: str,
    recipe_json: dict[str, Any],
    fields: dict[str, Any],
) -> WebformExecutionResult:
    mode = str((recipe_json or {}).get("mode") or "playwright").strip().lower()
    if mode != "playwright":
        return WebformExecutionResult(
            status="recorded_only",
            result_json={"mode": mode, "target_url": target_url, "fields_applied": sorted(fields.keys())},
            screenshot_bytes=None,
            dom_html=None,
        )

    try:
        from playwright.async_api import async_playwright
    except ImportError as exc:
        raise RuntimeError("Playwright is not installed for webform submission") from exc

    submit_config = (recipe_json or {}).get("submit") or {}
    submit_selector = submit_config.get("selector") or recipe_json.get("submit_selector")
    if not submit_selector:
        raise RuntimeError("Webform recipe is missing a submit selector")

    field_config = (recipe_json or {}).get("fields") or {}
    success_text = (
        ((recipe_json or {}).get("success") or {}).get("text")
        or recipe_json.get("success_text")
        or None
    )
    wait_seconds = float(((recipe_json or {}).get("success") or {}).get("wait_seconds") or 2)

    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        page = await browser.new_page()
        try:
            await page.goto(target_url, wait_until="domcontentloaded")
            for field_name, raw_value in fields.items():
                config = field_config.get(field_name)
                if config is None:
                    continue
                selector = config if isinstance(config, str) else config.get("selector")
                if not selector:
                    continue
                field_type = "text" if isinstance(config, str) else str(config.get("type") or "text").lower()
                if field_type == "select":
                    await page.select_option(selector, str(raw_value))
                elif field_type == "checkbox":
                    if raw_value:
                        await page.check(selector)
                    else:
                        await page.uncheck(selector)
                else:
                    await page.fill(selector, str(raw_value))

            await page.click(submit_selector)
            if success_text:
                await page.wait_for_selector(f"text={success_text}", timeout=max(int(wait_seconds * 1000), 1000))
            else:
                await page.wait_for_timeout(max(int(wait_seconds * 1000), 500))

            screenshot_bytes = await page.screenshot(full_page=True)
            dom_html = await page.content()
            title = await page.title()
            return WebformExecutionResult(
                status="submitted",
                result_json={
                    "target_url": target_url,
                    "final_url": page.url,
                    "title": title,
                    "fields_applied": sorted(fields.keys()),
                    "mode": mode,
                },
                screenshot_bytes=screenshot_bytes,
                dom_html=dom_html,
            )
        finally:
            await browser.close()
