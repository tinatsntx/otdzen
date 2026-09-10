"""Bounded OpenAI calls and privacy-safe diagnostics for OTDZEN workloads."""

from __future__ import annotations

import asyncio
import concurrent.futures
import contextvars
import json
import logging
import math
import os
import re
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any

from openai import APIConnectionError, APIStatusError, APITimeoutError
from pydantic import ValidationError

logger = logging.getLogger(__name__)
ASTRA_MODEL = "gpt-6-astra"
LEGACY_MODEL = "gpt-5-mini"
# Activation is explicit in deployment configuration, after each workload's gate.
DEFAULT_MODEL = LEGACY_MODEL
CALL_EVENTS: contextvars.ContextVar[list[dict[str, Any]] | None] = (
    contextvars.ContextVar("ai_call_events", default=None)
)
_SYNC_POOL = concurrent.futures.ThreadPoolExecutor(
    max_workers=4, thread_name_prefix="otdzen-ocr"
)


@dataclass(frozen=True)
class Profile:
    model_key: str
    effort: str
    tokens: int
    timeout: float
    per_attempt: float | None = None
    retries: int = 1


PROFILES = {
    "parser": Profile("PARSER", "low", 8192, 20),
    "vision": Profile("VISION", "low", 8192, 30),
    "catalog": Profile("CATALOG", "low", 4096, 40, per_attempt=20),
    "zenguide_answer": Profile("ZENGUIDE", "low", 8192, 30),
    "zenguide_structured": Profile("ZENGUIDE", "medium", 25000, 60),
    "pricing_guidance": Profile("PRICING_GUIDANCE", "medium", 25000, 60),
    "dealer_discovery": Profile("DEALER_DISCOVERY", "medium", 25000, 60),
    "dealer_inventory": Profile("DEALER_INVENTORY", "medium", 25000, 60),
    "voice": Profile("VOICE_AGENT", "low", 1024, 2.5, retries=0),
}


class OutputFailure(Exception):
    def __init__(self, kind: str, response: Any = None):
        super().__init__(kind)
        self.kind, self.response = kind, response


def model_for(workload: str) -> str:
    return (
        os.getenv(f"OTDZEN_{PROFILES[workload].model_key}_MODEL", "").strip()
        or DEFAULT_MODEL
    )


def positive_number(name: str, default: float) -> float:
    try:
        value = float(os.getenv(name, str(default)))
        if not math.isfinite(value) or value <= 0:
            raise ValueError
        return value
    except ValueError:
        raise OutputFailure("invalid_configuration") from None


@dataclass(frozen=True)
class Settings:
    workload: str
    model: str
    effort: str
    tokens: int
    timeout: float
    per_attempt: float
    retries: int

    def parameters(self, endpoint: str) -> dict[str, Any]:
        common = {"model": self.model, "store": False, "service_tier": "default"}
        if endpoint == "responses":
            return {
                **common,
                "reasoning": {"effort": self.effort},
                "max_output_tokens": self.tokens,
            }
        return {
            **common,
            "reasoning_effort": self.effort,
            "max_completion_tokens": self.tokens,
        }


def settings_for(
    workload: str, *, model: str | None = None, timeout: float | None = None
) -> Settings:
    p = PROFILES[workload]
    selected = model or model_for(workload)
    prefix = f"OTDZEN_{workload.upper()}"
    effort = os.getenv(prefix + "_REASONING_EFFORT", p.effort).strip()
    if effort not in {"low", "medium", "high", "xhigh", "max"}:
        raise OutputFailure("invalid_configuration")
    token_default = 384 if workload == "voice" and selected != ASTRA_MODEL else p.tokens
    token_key = (
        "VOICE_AGENT_MAX_COMPLETION_TOKENS"
        if workload == "voice"
        else prefix + "_MAX_OUTPUT_TOKENS"
    )
    tokens_value = positive_number(token_key, token_default)
    if not tokens_value.is_integer() or tokens_value > 128000:
        raise OutputFailure("invalid_configuration")
    total = (
        timeout
        if timeout is not None
        else positive_number(prefix + "_TIMEOUT_SECONDS", p.timeout)
    )
    per_attempt = total
    if workload == "catalog":
        per_attempt = positive_number(
            "OTDZEN_CATALOG_LLM_TIMEOUT_SECONDS", p.per_attempt or total
        )
        total = positive_number(prefix + "_TIMEOUT_SECONDS", 2 * per_attempt)
    return Settings(
        workload,
        selected,
        effort,
        int(tokens_value),
        total,
        min(per_attempt, total),
        p.retries,
    )


def _get(value: Any, key: str, default: Any = None) -> Any:
    return (
        value.get(key, default)
        if isinstance(value, dict)
        else getattr(value, key, default)
    )


def _safe_identifier(value: Any) -> str | None:
    if (
        isinstance(value, str)
        and not value.startswith("sk-")
        and re.fullmatch(r"[A-Za-z0-9_.:-]{1,120}", value)
    ):
        return value
    return None


def _usage(response: Any) -> dict[str, int]:
    usage = _get(response, "usage") or {}
    safe = {}
    for key in (
        "input_tokens",
        "output_tokens",
        "prompt_tokens",
        "completion_tokens",
        "total_tokens",
    ):
        value = _get(usage, key)
        if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
            safe[key] = value
    for parent, key in (
        ("input_tokens_details", "cached_tokens"),
        ("prompt_tokens_details", "cached_tokens"),
        ("output_tokens_details", "reasoning_tokens"),
        ("completion_tokens_details", "reasoning_tokens"),
    ):
        value = _get(_get(usage, parent, {}), key)
        if isinstance(value, int) and value >= 0:
            safe[key] = value
    return safe


def failure_kind(exc: Exception) -> str:
    if isinstance(exc, OutputFailure):
        return exc.kind
    if isinstance(exc, (TimeoutError, APITimeoutError)):
        return "timeout"
    if isinstance(exc, (ValidationError, json.JSONDecodeError)):
        return "schema_failure"
    if isinstance(exc, APIStatusError):
        if (
            getattr(exc, "code", None)
            in {"insufficient_quota", "credit_balance_exhausted"}
            or getattr(exc, "type", None) == "insufficient_quota"
        ):
            return "quota_exhausted"
        if exc.status_code in (401, 403, 404):
            return "authentication_access"
        if exc.status_code in (400, 422):
            return "invalid_request"
        if exc.status_code == 429:
            return "rate_limit"
        return "provider_failure"
    if isinstance(exc, APIConnectionError):
        return "provider_failure"
    return "unexpected_error"


def retry_delay(exc: Exception) -> float | None:
    retryable = isinstance(exc, (APIConnectionError, TimeoutError)) or (
        isinstance(exc, APIStatusError)
        and (exc.status_code == 429 or exc.status_code >= 500)
    )
    if (
        not retryable
        or getattr(exc, "code", None)
        in {"insufficient_quota", "credit_balance_exhausted"}
        or getattr(exc, "type", None) == "insufficient_quota"
    ):
        return None
    headers = getattr(getattr(exc, "response", None), "headers", {})
    try:
        if headers.get("retry-after-ms"):
            delay = float(headers["retry-after-ms"]) / 1000
        elif headers.get("retry-after"):
            try:
                delay = float(headers["retry-after"])
            except ValueError:
                delay = (
                    parsedate_to_datetime(headers["retry-after"])
                    - datetime.now(timezone.utc)
                ).total_seconds()
        else:
            delay = 0.5
        return max(0, delay) if math.isfinite(delay) else None
    except (ValueError, TypeError, OverflowError):
        return 0.5


def record(
    workload: str,
    model: str,
    started: float,
    *,
    response: Any = None,
    error: Exception | None = None,
    attempt: int = 1,
    retrying: bool = False,
):
    response = response or getattr(error, "response", None)
    kind = failure_kind(error) if error else "success"
    parsed = _get(response, "output_parsed")
    if not error and parsed is not None and hasattr(parsed, "model_dump"):
        values = parsed.model_dump().values()
        if values and all(value in (None, [], "") for value in values):
            kind = "success_empty"
    code = getattr(error, "code", None)
    if code not in {
        "invalid_api_key",
        "model_not_found",
        "rate_limit_exceeded",
        "insufficient_quota",
        "credit_balance_exhausted",
        "slow_down",
        "server_is_overloaded",
    }:
        code = None
    event = {
        "workload": workload,
        "model": _safe_identifier(model),
        "actual_model": _safe_identifier(_get(response, "model")),
        "outcome": kind,
        "error_class": type(error).__name__ if error else None,
        "status": getattr(error, "status_code", None),
        "code": code,
        "request_id": _safe_identifier(
            getattr(error, "request_id", None) or _get(response, "_request_id")
        ),
        "duration_ms": round((time.monotonic() - started) * 1000),
        "usage": _usage(response),
        "attempt": attempt,
        "retrying": retrying,
        "fallback_reason": kind if error and not retrying else None,
    }
    events = CALL_EVENTS.get()
    if events is not None:
        events.append(event)
    logger.log(
        logging.WARNING if error else logging.INFO,
        "ai_call %s",
        json.dumps(event, sort_keys=True),
    )


def validate_response_body(body: dict[str, Any]):
    if body.get("status") == "incomplete":
        raise OutputFailure("incomplete_output", body)
    if any(
        part.get("type") == "refusal"
        for item in body.get("output", [])
        for part in item.get("content", [])
    ):
        raise OutputFailure("refusal", body)
    if body.get("status") != "completed":
        raise OutputFailure("provider_failure", body)


def validate_chat(response: Any) -> str:
    choices = _get(response, "choices", [])
    if not choices:
        raise OutputFailure("empty_result", response)
    choice = choices[0]
    message = _get(choice, "message")
    if _get(message, "refusal") or _get(choice, "finish_reason") == "content_filter":
        raise OutputFailure("refusal", response)
    if _get(choice, "finish_reason") == "length":
        raise OutputFailure("incomplete_output", response)
    if _get(choice, "finish_reason") != "stop":
        raise OutputFailure("unexpected_output", response)
    content = _get(message, "content")
    if not isinstance(content, str) or not content.strip():
        raise OutputFailure("empty_result", response)
    return content


async def _async_call(
    client: Any,
    workload: str,
    endpoint: str,
    *,
    model: str | None = None,
    timeout: float | None = None,
    **kwargs,
):
    started = time.monotonic()
    selected = model or model_for(workload)
    try:
        s = settings_for(workload, model=selected, timeout=timeout)
    except OutputFailure as exc:
        record(workload, selected, started, error=exc)
        return None
    deadline = started + s.timeout
    client = client.with_options(max_retries=0)
    for attempt in range(1, s.retries + 2):
        remaining = min(s.per_attempt, deadline - time.monotonic())
        try:
            if remaining <= 0:
                raise TimeoutError

            async def invoke():
                params = {**kwargs, **s.parameters(endpoint), "timeout": remaining}
                if endpoint == "responses":
                    raw = await client.responses.with_raw_response.parse(**params)
                    body = raw.http_response.json()
                    body["_request_id"] = raw.http_response.headers.get("x-request-id")
                    validate_response_body(body)
                    try:
                        response = raw.parse()
                    except (ValidationError, ValueError):
                        raise OutputFailure("schema_failure", body) from None
                    if response.output_parsed is None:
                        raise OutputFailure("empty_result", body)
                else:
                    response = await client.chat.completions.create(**params)
                    validate_chat(response)
                return response

            response = await asyncio.wait_for(invoke(), timeout=remaining)
            record(workload, selected, started, response=response, attempt=attempt)
            return response
        except Exception as exc:
            delay = retry_delay(exc)
            retrying = (
                attempt <= s.retries
                and delay is not None
                and time.monotonic() + delay < deadline
            )
            record(
                workload,
                selected,
                started,
                error=exc,
                attempt=attempt,
                retrying=retrying,
            )
            if not retrying:
                return None
            await asyncio.sleep(delay)
    return None


async def responses_parse(client: Any, workload: str, **kwargs):
    return await _async_call(client, workload, "responses", **kwargs)


async def chat_create(client: Any, workload: str, **kwargs):
    response = await _async_call(client, workload, "chat", **kwargs)
    return validate_chat(response) if response is not None else None


def chat_create_sync(client: Any, workload: str, **kwargs) -> str | None:
    started = time.monotonic()
    selected = kwargs.pop("model", None) or model_for(workload)
    try:
        s = settings_for(workload, model=selected)
    except OutputFailure as exc:
        record(workload, selected, started, error=exc)
        return None
    client = client.with_options(max_retries=0)
    deadline = started + s.timeout
    for attempt in range(1, s.retries + 2):
        remaining = deadline - time.monotonic()
        future = None
        try:
            if remaining <= 0:
                raise TimeoutError
            future = _SYNC_POOL.submit(
                client.chat.completions.create,
                **kwargs,
                **s.parameters("chat"),
                timeout=remaining,
            )
            response = future.result(timeout=remaining)
            content = validate_chat(response)
            record(workload, selected, started, response=response, attempt=attempt)
            return content
        except Exception as exc:
            if future is not None:
                future.cancel()
            delay = retry_delay(exc)
            retrying = (
                attempt <= s.retries
                and delay is not None
                and time.monotonic() + delay < deadline
            )
            record(
                workload,
                selected,
                started,
                error=exc,
                attempt=attempt,
                retrying=retrying,
            )
            if not retrying:
                return None
            time.sleep(delay)
    return None
