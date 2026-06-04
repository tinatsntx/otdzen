from __future__ import annotations

import json
import logging
import os
from pathlib import Path
from typing import Any, Protocol

from pydantic import BaseModel, Field

from packages.schemas.core import (
    CounterRecommendationDTO,
    DealerMessageDraftDTO,
    QuoteFeeFlagDTO,
    QuoteExplanationDTO,
    SourceRecordRef,
    ZenGuidePolicyDecisionDTO,
)

try:
    from openai import AsyncOpenAI
except Exception:  # pragma: no cover - optional import safety
    AsyncOpenAI = None  # type: ignore[assignment]


logger = logging.getLogger(__name__)
PROMPT_DIR = Path(__file__).resolve().parents[2] / "packages" / "prompts" / "zenguide"
SECRET_KEY_MARKERS = ("api_key", "authorization", "bearer", "cookie", "password", "secret", "token")
RAW_TEXT_KEYS = {"raw_text", "source_raw_text", "document_blob", "raw_upload", "full_raw_text"}


class ZenGuideProvider(Protocol):
    provider_name: str

    async def answer(self, *, message: str, action: str | None, context: dict[str, Any]) -> str:
        ...

    async def explain_quote(
        self,
        *,
        quote: dict[str, Any],
        fee_flags: list[dict[str, Any]],
        refs: list[SourceRecordRef],
    ) -> QuoteExplanationDTO:
        ...

    async def recommend_counter(
        self,
        *,
        quote: dict[str, Any],
        vehicle_request: dict[str, Any] | None,
        refs: list[SourceRecordRef],
    ) -> CounterRecommendationDTO:
        ...

    async def draft_dealer_message(
        self,
        *,
        context: dict[str, Any],
        buyer_intent: str,
        verified_facts: dict[str, Any],
        policy_decision: ZenGuidePolicyDecisionDTO,
    ) -> DealerMessageDraftDTO:
        ...


class FakeZenGuideProvider:
    provider_name = "fake-zenguide-provider-v1"

    async def answer(self, *, message: str, action: str | None, context: dict[str, Any]) -> str:
        context_summary = str(context.get("summary") or "I can help with the current buying step.")
        selected = (action or message or "").strip().lower()
        if "approval" in selected:
            return (
                "Buyer approval is required when a step touches money, credit, identity, signature, title, "
                "trade, purchase order, or another binding commitment. I can explain the gate and prepare a "
                "safe draft, but I cannot approve or execute it for you."
            )
        if "next" in selected or "status" in selected:
            return (
                f"{context_summary} The next safe move is to work from verified records: clarify missing quote "
                "fields, compare clean OTD, and keep protected actions in the approval center."
            )
        if "draft" in selected or "reply" in selected:
            return (
                "I can draft a concise dealer message from verified quote/request details. It will remain a draft, "
                "run through policy checks, and will not be sent from this panel."
            )
        return (
            f"{context_summary} I will separate verified facts from assumptions and point to the app records I used."
        )

    async def explain_quote(
        self,
        *,
        quote: dict[str, Any],
        fee_flags: list[dict[str, Any]],
        refs: list[SourceRecordRef],
    ) -> QuoteExplanationDTO:
        total_otd = _float_value(quote.get("out_the_door_total") or quote.get("total_otd"))
        clean_otd = _optional_float(quote.get("clean_out_the_door_total") or quote.get("clean_otd"))
        dealer_controlled = sum(
            _float_value(quote.get(field))
            for field in ("dealer_addons_total", "dealer_add_ons", "doc_fee", "other_fees_total", "other_fees")
        )
        government_fees = sum(_float_value(quote.get(field)) for field in ("tax", "registration", "title_registration"))
        missing_fields = [
            label
            for label, field in [
                ("sale price", "vehicle_price"),
                ("tax", "tax"),
                ("registration/title", "registration"),
                ("OTD total", "out_the_door_total"),
            ]
            if quote.get(field) in (None, "")
        ]
        flag_count = len(fee_flags)
        answer = (
            f"This quote shows an OTD of {_money(total_otd)}. "
            f"The clean OTD is {_money(clean_otd)} after separating dealer-controlled add-ons from taxes and registration. "
        )
        if flag_count:
            answer += f"I found {flag_count} fee flag{'s' if flag_count != 1 else ''} that should be clarified before treating it as clean."
        else:
            answer += "I do not see a suspicious fee flag in the normalized lines available to me."
        if missing_fields:
            answer += f" Missing or ambiguous fields: {', '.join(missing_fields)}."

        fee_flag_dtos = [
            {
                "fee_line_id": flag.get("id"),
                "label": str(flag.get("label") or "Fee"),
                "amount": _float_value(flag.get("amount")),
                "reason": str(flag.get("flag_reason") or flag.get("reason") or "Needs dealer clarification."),
                "dealer_controlled": bool(flag.get("dealer_controlled", True)),
                "needs_clarification": bool(flag.get("needs_clarification", False)),
                "source_record_refs": flag.get("source_record_refs") or [],
            }
            for flag in fee_flags
        ]
        comparable_summary = (
            "Comparable with caution because fee flags need clarification."
            if flag_count or missing_fields
            else "Comparable on clean OTD using the normalized quote data."
        )
        return QuoteExplanationDTO(
            quote_id=int(quote["id"]),
            answer=answer,
            sale_price=_optional_float(quote.get("vehicle_price") or quote.get("sale_price")),
            dealer_discount=_float_value(quote.get("dealer_discount")),
            manufacturer_incentives=_float_value(quote.get("manufacturer_incentives") or quote.get("incentives")),
            dealer_controlled_fees=dealer_controlled,
            government_fees=government_fees,
            total_otd=total_otd,
            clean_otd=clean_otd,
            confidence=_float_value(quote.get("parse_confidence") or quote.get("confidence_score")),
            fee_flags=fee_flag_dtos,
            missing_fields=missing_fields,
            comparable_summary=comparable_summary,
            source_record_refs=refs,
        )

    async def recommend_counter(
        self,
        *,
        quote: dict[str, Any],
        vehicle_request: dict[str, Any] | None,
        refs: list[SourceRecordRef],
    ) -> CounterRecommendationDTO:
        target_otd = _optional_float((vehicle_request or {}).get("target_otd"))
        walk_away_otd = _optional_float((vehicle_request or {}).get("walk_away_otd"))
        clean_otd = _optional_float(quote.get("clean_out_the_door_total") or quote.get("clean_otd"))
        proposed = target_otd if target_otd is not None else clean_otd
        if proposed is not None and walk_away_otd is not None:
            proposed = min(proposed, walk_away_otd)
        risks: list[str] = []
        if clean_otd is None:
            risks.append("Clean OTD is missing, so the counter needs quote clarification first.")
        if walk_away_otd is not None and clean_otd is not None and clean_otd > walk_away_otd:
            risks.append("Current clean OTD is above the buyer walk-away threshold.")
        if not refs:
            risks.append("No verified evidence references were available.")
        recommendation = (
            f"Use {_money(proposed)} OTD as the counter anchor from the buyer's target/walk-away settings."
            if proposed is not None
            else "Do not counter yet; request itemized OTD clarification first."
        )
        rationale = (
            "The recommendation uses only normalized quote economics and buyer strategy fields. "
            "It does not claim guaranteed savings or invent outside leverage."
        )
        return CounterRecommendationDTO(
            recommendation=recommendation,
            rationale=rationale,
            proposed_counter_amount=proposed,
            verified_evidence_refs=refs,
            risks=risks,
            requires_buyer_approval=False,
        )

    async def draft_dealer_message(
        self,
        *,
        context: dict[str, Any],
        buyer_intent: str,
        verified_facts: dict[str, Any],
        policy_decision: ZenGuidePolicyDecisionDTO,
    ) -> DealerMessageDraftDTO:
        dealer_name = str(context.get("dealer_name") or verified_facts.get("dealer_name") or "Sales team")
        vehicle = str(context.get("vehicle_label") or verified_facts.get("vehicle_label") or "the requested new vehicle")
        quote_id = context.get("quote_id") or verified_facts.get("quote_id")
        subject = f"Itemized OTD clarification for {vehicle}"
        body_lines = [
            f"Hello {dealer_name},",
            "",
            f"OTDZEN is assisting the buyer as an authorized automated purchase agent for {vehicle}.",
        ]
        if quote_id:
            body_lines.append(f"We are reviewing quote #{quote_id} and need a clean itemized out-the-door breakdown.")
        else:
            body_lines.append("We need a clean itemized out-the-door breakdown before comparing offers.")
        body_lines.extend(
            [
                "",
                "Please confirm the selling price, dealer discount, manufacturer incentives, doc fee, taxes, title/registration, and any mandatory dealer-installed products.",
                "If VIN or stock number is missing, please include it as well.",
                "",
                "This is a draft clarification request only; no protected buying step is authorized.",
                "",
                "Thank you.",
            ]
        )
        if buyer_intent and buyer_intent.lower() not in {"request itemized clarification", "clarification"}:
            body_lines.insert(5, f"Buyer intent for this draft: {buyer_intent}.")
        body = "\n".join(body_lines)
        return DealerMessageDraftDTO(
            subject=subject,
            body=body,
            policy_decision=policy_decision,
            safety_notes=[
                "Draft only; nothing has been sent.",
                "Uses verified context and asks for itemized OTD.",
                "Protected steps still require explicit buyer approval.",
            ],
            source_record_refs=context.get("source_record_refs") or [],
        )


class QuoteExplanationModelResult(BaseModel):
    answer: str
    comparable_summary: str
    missing_fields: list[str] = Field(default_factory=list)
    fee_flags: list[QuoteFeeFlagDTO] = Field(default_factory=list)


class CounterRecommendationModelResult(BaseModel):
    recommendation: str
    rationale: str
    proposed_counter_amount: float | None = None
    risks: list[str] = Field(default_factory=list)
    requires_buyer_approval: bool = False


class DealerMessageDraftModelResult(BaseModel):
    subject: str
    body: str
    safety_notes: list[str] = Field(default_factory=list)


class OpenAIZenGuideProvider:
    provider_name = "openai-zenguide-provider-v1"

    def __init__(self) -> None:
        self.model = zenguide_model()
        self._client: Any | None = None
        self._fallback = FakeZenGuideProvider()

    def _openai_client(self) -> Any | None:
        api_key = os.getenv("OPENAI_API_KEY", "").strip()
        if AsyncOpenAI is None or not api_key:
            return None
        if self._client is None:
            self._client = AsyncOpenAI(api_key=api_key)
        return self._client

    async def answer(self, *, message: str, action: str | None, context: dict[str, Any]) -> str:
        fallback = await self._fallback.answer(message=message, action=action, context=context)
        client = self._openai_client()
        if client is None:
            return fallback

        try:
            response = await client.chat.completions.create(
                model=self.model,
                messages=[
                    {"role": "system", "content": _prompt("zenguide_system_v1.md")},
                    {
                        "role": "user",
                        "content": (
                            "Answer as ZenGuide using only this buyer-visible context. "
                            "Keep protected actions clearly approval-gated.\n\n"
                            f"Selected action: {action or 'none'}\n"
                            f"Buyer message: {message}\n"
                            f"Context JSON: {_json_for_prompt(context)}"
                        ),
                    },
                ],
                max_completion_tokens=700,
            )
            content = response.choices[0].message.content if response.choices else None
        except Exception:
            logger.warning("ZenGuide OpenAI answer failed; using deterministic fallback", exc_info=True)
            return fallback

        cleaned = _single_space(content)
        return cleaned or fallback

    async def explain_quote(
        self,
        *,
        quote: dict[str, Any],
        fee_flags: list[dict[str, Any]],
        refs: list[SourceRecordRef],
    ) -> QuoteExplanationDTO:
        baseline = await self._fallback.explain_quote(quote=quote, fee_flags=fee_flags, refs=refs)
        parsed = await self._parse(
            task="quote_explanation",
            prompt_file="zenguide_quote_explainer_v1.md",
            response_model=QuoteExplanationModelResult,
            payload={
                "verified_quote": quote,
                "verified_fee_flags": fee_flags,
                "verified_source_refs": refs,
                "deterministic_baseline": baseline,
                "instructions": (
                    "Return buyer-facing wording only. Do not change verified amounts, quote id, "
                    "or source references; the service will preserve those from deterministic context."
                ),
            },
        )
        if parsed is None:
            return baseline

        return baseline.model_copy(
            update={
                "answer": _bounded_text(parsed.answer, fallback=baseline.answer, max_chars=1600),
                "comparable_summary": _bounded_text(
                    parsed.comparable_summary,
                    fallback=baseline.comparable_summary,
                    max_chars=700,
                ),
                "missing_fields": _merge_strings(baseline.missing_fields, parsed.missing_fields),
                "fee_flags": baseline.fee_flags,
            }
        )

    async def recommend_counter(
        self,
        *,
        quote: dict[str, Any],
        vehicle_request: dict[str, Any] | None,
        refs: list[SourceRecordRef],
    ) -> CounterRecommendationDTO:
        baseline = await self._fallback.recommend_counter(quote=quote, vehicle_request=vehicle_request, refs=refs)
        parsed = await self._parse(
            task="counter_recommendation",
            prompt_file="zenguide_counter_recommender_v1.md",
            response_model=CounterRecommendationModelResult,
            payload={
                "verified_quote": quote,
                "verified_vehicle_request": vehicle_request,
                "verified_source_refs": refs,
                "deterministic_baseline": baseline,
                "instructions": (
                    "Use only verified quote economics and buyer strategy. Do not exceed the deterministic "
                    "counter amount or buyer walk-away rules. The service will policy-check any draft."
                ),
            },
        )
        if parsed is None:
            return baseline

        return baseline.model_copy(
            update={
                "recommendation": _bounded_text(
                    parsed.recommendation,
                    fallback=baseline.recommendation,
                    max_chars=900,
                ),
                "rationale": _bounded_text(parsed.rationale, fallback=baseline.rationale, max_chars=900),
                "proposed_counter_amount": _safe_counter_amount(parsed.proposed_counter_amount, baseline),
                "risks": _merge_strings(baseline.risks, parsed.risks),
                "requires_buyer_approval": bool(parsed.requires_buyer_approval),
            }
        )

    async def draft_dealer_message(
        self,
        *,
        context: dict[str, Any],
        buyer_intent: str,
        verified_facts: dict[str, Any],
        policy_decision: ZenGuidePolicyDecisionDTO,
    ) -> DealerMessageDraftDTO:
        baseline = await self._fallback.draft_dealer_message(
            context=context,
            buyer_intent=buyer_intent,
            verified_facts=verified_facts,
            policy_decision=policy_decision,
        )
        parsed = await self._parse(
            task="dealer_message_draft",
            prompt_file="zenguide_dealer_message_drafter_v1.md",
            response_model=DealerMessageDraftModelResult,
            payload={
                "verified_context": context,
                "verified_facts": verified_facts,
                "buyer_intent": buyer_intent,
                "policy_decision": policy_decision,
                "deterministic_baseline": baseline,
                "instructions": (
                    "Draft only. Do not send. Do not pretend to be the buyer personally or a human. "
                    "Do not authorize protected steps. Use verified facts only."
                ),
            },
        )
        if parsed is None:
            return baseline

        return baseline.model_copy(
            update={
                "subject": _bounded_text(parsed.subject, fallback=baseline.subject, max_chars=160),
                "body": _bounded_text(parsed.body, fallback=baseline.body, max_chars=3000),
                "safety_notes": _merge_strings(baseline.safety_notes, parsed.safety_notes),
            }
        )

    async def _parse(
        self,
        *,
        task: str,
        prompt_file: str,
        response_model: type[BaseModel],
        payload: dict[str, Any],
    ) -> Any | None:
        client = self._openai_client()
        if client is None:
            return None
        try:
            response = await client.responses.parse(
                model=self.model,
                text_format=response_model,
                input=[
                    {"role": "system", "content": f"{_prompt('zenguide_system_v1.md')}\n\n{_prompt(prompt_file)}"},
                    {"role": "user", "content": _json_for_prompt(payload)},
                ],
            )
            return response.output_parsed
        except Exception:
            logger.warning("ZenGuide OpenAI %s failed; using deterministic fallback", task, exc_info=True)
            return None


class ConfiguredZenGuideProvider(OpenAIZenGuideProvider):
    provider_name = "openai-zenguide-provider-v1"


def get_zenguide_provider() -> ZenGuideProvider:
    provider = os.getenv("OTDZEN_ZENGUIDE_PROVIDER", "openai").strip().lower()
    if provider in {"fake", "deterministic", "local", ""}:
        return FakeZenGuideProvider()
    if provider in {"openai", "real", "configured"}:
        if AsyncOpenAI is not None and os.getenv("OPENAI_API_KEY", "").strip():
            return ConfiguredZenGuideProvider()
        return FakeZenGuideProvider()
    logger.warning("Unknown OTDZEN_ZENGUIDE_PROVIDER=%r; using deterministic provider", provider)
    return FakeZenGuideProvider()


def zenguide_model() -> str:
    return (
        os.getenv("OTDZEN_ZENGUIDE_MODEL", "").strip()
        or os.getenv("OTDZEN_PARSER_MODEL", "").strip()
        or "gpt-5-mini"
    )


def _prompt(filename: str) -> str:
    try:
        return (PROMPT_DIR / filename).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def _json_for_prompt(value: Any) -> str:
    return json.dumps(_jsonable(value), ensure_ascii=True, default=str, sort_keys=True)[:20000]


def _jsonable(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, dict):
        scrubbed: dict[str, Any] = {}
        for key, item in value.items():
            key_text = str(key)
            key_lower = key_text.casefold()
            if key_lower in RAW_TEXT_KEYS:
                scrubbed[key_text] = "[omitted]"
            elif any(marker in key_lower for marker in SECRET_KEY_MARKERS):
                scrubbed[key_text] = "[redacted]"
            else:
                scrubbed[key_text] = _jsonable(item)
        return scrubbed
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(item) for item in value]
    return value


def _single_space(value: Any) -> str:
    return " ".join(str(value or "").split())


def _bounded_text(value: Any, *, fallback: str, max_chars: int) -> str:
    text = str(value or "").strip()
    if not text:
        return fallback
    if len(text) <= max_chars:
        return text
    return text[:max_chars].rsplit(" ", 1)[0].strip() or fallback


def _merge_strings(primary: list[str], secondary: list[str]) -> list[str]:
    merged: list[str] = []
    for item in [*primary, *secondary]:
        text = " ".join(str(item or "").split())
        if text and text.casefold() not in {existing.casefold() for existing in merged}:
            merged.append(text)
    return merged


def _safe_counter_amount(value: float | None, baseline: CounterRecommendationDTO) -> float | None:
    parsed = _optional_float(value)
    if parsed is None:
        return baseline.proposed_counter_amount
    if baseline.proposed_counter_amount is None:
        return parsed
    return min(parsed, baseline.proposed_counter_amount)


def _float_value(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _optional_float(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _money(value: float | None) -> str:
    if value is None:
        return "unknown"
    return f"${value:,.0f}"
