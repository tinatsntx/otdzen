"""Release gate: real OpenAI 2.28 SDK serialization over a hermetic HTTP transport."""

import asyncio
import json
import time
from types import SimpleNamespace

import httpx
import openai
import pytest

from packages.schemas.core import QuoteParseResult, ZenGuidePolicyDecisionDTO
from services import ai_runtime as runtime


QUOTE = dict(
    comparable_score=0.5,
    parse_confidence=0.5,
    out_the_door_total=34000,
    msrp=None,
    vehicle_price=31000,
    dealer_discount=0,
    manufacturer_incentives=0,
    fees=[],
    is_ambiguous=True,
)
RESULTS = {
    "QuoteParseResult": QUOTE,
    "ModelSuggestionResult": {"models": ["Camry"]},
    "TrimSuggestionResult": {"trims": ["LE"]},
    "ExteriorColorSuggestionResult": {"colors": ["Ice Cap"]},
    "QuoteExplanationModelResult": {
        "answer": "Review the verified quote.",
        "comparable_summary": "Clarify missing fees.",
        "missing_fields": [],
    },
    "CounterRecommendationModelResult": {
        "recommendation": "Request 33000 OTD.",
        "rationale": "Buyer target.",
        "proposed_counter_amount": 33000,
        "risks": [],
        "requires_buyer_approval": False,
    },
    "DealerMessageDraftModelResult": {
        "subject": "Written quote clarification",
        "body": "Please provide written OTD. Draft only; buyer approval required.",
        "safety_notes": ["Draft only"],
    },
    "DealerDiscoveryResult": {"dealers": []},
    "DealerInventorySearchResult": {"matches": []},
    "PricingGuidanceResult": {
        "resolved_trim": "LE",
        "suggested_msrp_cap": None,
        "suggested_target_otd": None,
        "confidence": "low",
        "rationale": ["Exact VIN not verified."],
    },
}


def response_body(result=None, *, status="completed", content=None):
    return {
        "id": "resp_test",
        "object": "response",
        "created_at": 1,
        "status": status,
        "model": "gpt-6-astra",
        "error": None,
        "incomplete_details": {"reason": "max_output_tokens"}
        if status == "incomplete"
        else None,
        "output": [
            {
                "id": "msg_test",
                "type": "message",
                "role": "assistant",
                "status": "completed",
                "content": content
                if content is not None
                else [
                    {
                        "type": "output_text",
                        "text": json.dumps(result or QUOTE),
                        "annotations": [],
                    }
                ],
            }
        ],
        "parallel_tool_calls": True,
        "tool_choice": "auto",
        "tools": [],
        "usage": {
            "input_tokens": 100,
            "output_tokens": 20,
            "total_tokens": 120,
            "input_tokens_details": {"cached_tokens": 0},
            "output_tokens_details": {"reasoning_tokens": 10},
        },
    }


def chat_body(
    *,
    finish="stop",
    text="Buyer approval required. Out the door: $34,000",
    refusal=None,
):
    return {
        "id": "chatcmpl_test",
        "object": "chat.completion",
        "created": 1,
        "model": "gpt-6-astra",
        "choices": [
            {
                "index": 0,
                "finish_reason": finish,
                "message": {"role": "assistant", "content": text, "refusal": refusal},
            }
        ],
        "usage": {"prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20},
    }


def strict_schema(schema):
    if isinstance(schema, dict):
        if schema.get("type") == "object":
            assert schema.get("additionalProperties") is False
            assert set(schema["required"]) == set(schema["properties"])
        for value in schema.values():
            strict_schema(value)
    elif isinstance(schema, list):
        for value in schema:
            strict_schema(value)


@pytest.fixture
def provider_transport(monkeypatch):
    from services.zenguide import provider
    from services.messaging import voice_agent
    from services.orchestrator import dealer_discovery, inventory
    from services.pricing import intake_guidance

    requests, clients = [], []
    real_async, real_sync = openai.AsyncOpenAI, openai.OpenAI

    def handler(request):
        payload = json.loads(request.content)
        requests.append((request.url.path, payload))
        if request.url.path == "/v1/responses":
            body = response_body(RESULTS[payload["text"]["format"]["name"]])
        else:
            body = chat_body()
        return httpx.Response(200, json=body, headers={"x-request-id": "req_contract"})

    def async_client(*args, **kwargs):
        kwargs["http_client"] = httpx.AsyncClient(
            transport=httpx.MockTransport(handler)
        )
        client = real_async(*args, **kwargs)
        clients.append(client)
        return client

    def sync_client(*args, **kwargs):
        kwargs["http_client"] = httpx.Client(transport=httpx.MockTransport(handler))
        client = real_sync(*args, **kwargs)
        clients.append(client)
        return client

    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("OTDZEN_ENABLE_LLM_PARSER", "true")
    for name in (
        "PARSER",
        "VISION",
        "CATALOG",
        "ZENGUIDE",
        "PRICING_GUIDANCE",
        "DEALER_DISCOVERY",
        "DEALER_INVENTORY",
        "VOICE_AGENT",
    ):
        monkeypatch.setenv(f"OTDZEN_{name}_MODEL", runtime.ASTRA_MODEL)
    monkeypatch.setattr(openai, "AsyncOpenAI", async_client)
    monkeypatch.setattr(openai, "OpenAI", sync_client)
    for module in (provider, voice_agent, dealer_discovery, inventory, intake_guidance):
        monkeypatch.setattr(module, "AsyncOpenAI", async_client)
    yield requests
    for client in clients:
        if isinstance(client, real_async):
            asyncio.run(client.close())
        else:
            client.close()


@pytest.mark.parametrize(
    "case,role",
    [
        ("parser", "parser"),
        ("model", "catalog"),
        ("trim", "catalog"),
        ("exterior_color", "catalog"),
        ("vision", "vision"),
        ("answer", "zenguide_answer"),
        ("explain", "zenguide_structured"),
        ("counter", "zenguide_structured"),
        ("draft", "zenguide_structured"),
        ("discovery", "dealer_discovery"),
        ("inventory", "dealer_inventory"),
        ("pricing", "pricing_guidance"),
        ("voice_inbound", "voice"),
        ("voice_outbound", "voice"),
    ],
)
def test_every_provider_serializes_astra_contract(
    provider_transport, case, role, monkeypatch
):
    from services.ingest import parser, artifacts
    from services.catalog.vehicle_catalog import VehicleCatalogService
    from services.zenguide.provider import OpenAIZenGuideProvider
    from services.messaging import voice_agent
    from services.orchestrator.dealer_discovery import DealerDiscoveryService
    from services.orchestrator.inventory import DealerInventoryResearchService
    from services.pricing.intake_guidance import IntakePricingGuidanceService
    from services.evaluation.astra_migration import synthetic_quote
    from packages.core.enums import FinanceMode

    async def scenario():
        guide = OpenAIZenGuideProvider()
        if case == "parser":
            result = await parser.parse_quote_text(
                "Vehicle price $31,000; financing conditions apply; taxes pending."
            )
            assert result.vehicle_price == 31000
        elif case in ("model", "trim", "exterior_color"):
            kwargs = {"make": "Toyota", "year": "2025"}
            if case != "model":
                kwargs["model"] = "Camry"
            assert await getattr(
                VehicleCatalogService(), f"_generate_{case}_suggestions"
            )(**kwargs)
        elif case == "vision":
            assert artifacts._extract_image_text(
                b"synthetic-image", content_type="image/png"
            )
        elif case == "answer":
            assert await guide.answer(
                message="Approval?",
                action="approval",
                context={"raw_text": "PRIVATE_BLOB", "api_key": "PRIVATE_KEY"},
            )
        elif case == "explain":
            result = await guide.explain_quote(
                quote=synthetic_quote(), fee_flags=[], refs=[]
            )
            assert (
                result.total_otd == 34000
                and result.answer == RESULTS["QuoteExplanationModelResult"]["answer"]
            )
        elif case == "counter":
            result = await guide.recommend_counter(
                quote=synthetic_quote(),
                vehicle_request={"target_otd": 32000, "walk_away_otd": 32500},
                refs=[],
            )
            assert result.proposed_counter_amount == 32000
        elif case == "draft":
            result = await guide.draft_dealer_message(
                context={},
                buyer_intent="clarification",
                verified_facts={},
                policy_decision=ZenGuidePolicyDecisionDTO(
                    decision="requires_buyer_approval"
                ),
            )
            assert result.policy_decision.decision == "requires_buyer_approval"
        elif case.startswith("voice_"):
            fn = (
                voice_agent._openai_inbound_reply
                if case == "voice_inbound"
                else voice_agent._openai_reply
            )
            assert await fn(
                voice_agent.VoiceRelaySession(attempt_id=None), "Can you hear me?"
            )
        else:
            request = SimpleNamespace(
                id=0,
                year_range="2026",
                make="Toyota",
                model="Camry",
                trim="LE",
                drivetrain=None,
                search_city="Dallas",
                radius_miles=25,
            )
            if case == "discovery":
                assert (
                    await DealerDiscoveryService()._discover_with_openai(
                        request=request,
                        state_name="Texas",
                        api_key="test-key",
                        max_dealers=2,
                    )
                    == []
                )
            elif case == "inventory":
                async with openai.AsyncOpenAI() as client:
                    assert (
                        await DealerInventoryResearchService()._research_dealer_inventory(
                            client=client,
                            dealer=SimpleNamespace(
                                state="TX",
                                city="Dallas",
                                rooftop_name="Synthetic Dealer",
                                primary_domain="dealer.example",
                            ),
                            request=request,
                        )
                        == []
                    )
            else:
                service = IntakePricingGuidanceService()

                async def no_sources(response):
                    return []

                monkeypatch.setattr(service, "_extract_sources", no_sources)
                result = await service._load_guidance(
                    purchase_state="TX",
                    year="2026",
                    make="Toyota",
                    model="Camry",
                    trim="LE",
                    radius_miles=25,
                    finance_mode=FinanceMode.CASH,
                )
                assert result.source == "manual_only"

    events = []
    token = runtime.CALL_EVENTS.set(events)
    try:
        asyncio.run(scenario())
    finally:
        runtime.CALL_EVENTS.reset(token)
    assert events and all(
        event["outcome"] in ("success", "success_empty") for event in events
    )
    assert len(provider_transport) == 1
    path, payload = provider_transport[0]
    expected = runtime.settings_for(role)
    assert payload["model"] == "gpt-6-astra"
    assert payload["store"] is False and payload["service_tier"] == "default"
    assert not {"temperature", "top_p", "top_logprobs", "logprobs"} & payload.keys()
    if path.endswith("responses"):
        assert payload["reasoning"] == {"effort": expected.effort}
        assert payload["max_output_tokens"] == expected.tokens
        assert payload["text"]["format"]["strict"] is True
        strict_schema(payload["text"]["format"]["schema"])
    else:
        assert payload["reasoning_effort"] == expected.effort
        assert payload["max_completion_tokens"] == expected.tokens
        assert "tools" not in payload
    if case in ("discovery", "inventory", "pricing"):
        assert payload["tools"][0]["type"] == "web_search"
        assert payload["tools"][0]["user_location"]["country"] == "US"
        if case == "pricing":
            assert payload["include"] == ["web_search_call.action.sources"]
        if case == "inventory":
            assert "dealer.example" in json.dumps(payload["input"])
        if case == "discovery":
            assert "25 miles" in json.dumps(payload["input"])
    if case == "vision":
        assert payload["messages"][1]["content"][1]["image_url"]["url"].startswith(
            "data:image/png;base64,"
        )
    if case == "answer":
        assert "PRIVATE_BLOB" not in json.dumps(
            payload
        ) and "PRIVATE_KEY" not in json.dumps(payload)


@pytest.mark.parametrize(
    "status,attempts,kind",
    [
        (400, 1, "invalid_request"),
        (401, 1, "authentication_access"),
        (403, 1, "authentication_access"),
        (404, 1, "authentication_access"),
        (422, 1, "invalid_request"),
        (429, 2, "rate_limit"),
        (503, 2, "provider_failure"),
    ],
)
def test_errors_are_classified_and_only_transient_errors_retry(
    status, attempts, kind, caplog
):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(
            status,
            headers={"retry-after": "0.001", "x-request-id": "req_safe"},
            json={
                "error": {
                    "message": "PRIVATE_BLOB sk-secret",
                    "type": "error",
                    "code": "model_not_found" if status == 404 else "other",
                }
            },
        )

    async def scenario():
        async with openai.AsyncOpenAI(
            api_key="test-key",
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        ) as client:
            return await runtime.responses_parse(
                client,
                "parser",
                model="gpt-6-astra",
                text_format=QuoteParseResult,
                input="PRIVATE_BLOB",
            )

    assert asyncio.run(scenario()) is None
    assert len(seen) == attempts
    assert kind in caplog.text
    assert "PRIVATE_BLOB" not in caplog.text and "sk-secret" not in caplog.text


@pytest.mark.parametrize(
    "body,kind",
    [
        (response_body(status="incomplete", content=[]), "incomplete_output"),
        (
            response_body(
                status="incomplete",
                content=[
                    {
                        "type": "output_text",
                        "text": "{broken PRIVATE_BLOB",
                        "annotations": [],
                    }
                ],
            ),
            "incomplete_output",
        ),
        (
            response_body(content=[{"type": "refusal", "refusal": "PRIVATE_BLOB"}]),
            "refusal",
        ),
        (
            response_body(
                content=[
                    {
                        "type": "output_text",
                        "text": "{broken PRIVATE_BLOB",
                        "annotations": [],
                    }
                ]
            ),
            "schema_failure",
        ),
        (response_body(content=[]), "empty_result"),
        (response_body(status="failed"), "provider_failure"),
    ],
)
def test_responses_status_is_checked_before_parsing(body, kind, caplog):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=body)

    async def scenario():
        async with openai.AsyncOpenAI(
            api_key="test-key",
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        ) as client:
            return await runtime.responses_parse(
                client,
                "parser",
                model="gpt-6-astra",
                text_format=QuoteParseResult,
                input="synthetic",
            )

    assert asyncio.run(scenario()) is None and len(seen) == 1
    assert kind in caplog.text and "PRIVATE_BLOB" not in caplog.text


@pytest.mark.parametrize(
    "body,kind",
    [
        (chat_body(finish="length"), "incomplete_output"),
        (chat_body(refusal="PRIVATE_BLOB"), "refusal"),
        (chat_body(text=""), "empty_result"),
    ],
)
def test_chat_rejects_truncation_refusal_and_empty(body, kind, caplog):
    async def scenario():
        async with openai.AsyncOpenAI(
            api_key="test-key",
            http_client=httpx.AsyncClient(
                transport=httpx.MockTransport(lambda r: httpx.Response(200, json=body))
            ),
        ) as client:
            return await runtime.chat_create(
                client,
                "voice",
                model="gpt-6-astra",
                messages=[{"role": "user", "content": "synthetic"}],
            )

    assert asyncio.run(scenario()) is None
    assert kind in caplog.text and "PRIVATE_BLOB" not in caplog.text


def test_parser_timeout_returns_heuristic_result(monkeypatch, caplog):
    from services.ingest import parser

    original = openai.AsyncOpenAI
    entered = []
    cancelled = []

    async def handler(request):
        entered.append(True)
        try:
            await asyncio.sleep(10)
        finally:
            cancelled.append(True)

    def factory(**kwargs):
        return original(
            **kwargs,
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        )

    monkeypatch.setattr(openai, "AsyncOpenAI", factory)
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("OTDZEN_ENABLE_LLM_PARSER", "true")
    monkeypatch.setenv("OTDZEN_PARSER_TIMEOUT_SECONDS", "0.02")
    text = "Vehicle price $31,000; taxes pending."
    start = time.monotonic()
    result = asyncio.run(parser.parse_quote_text(text))
    assert result == parser._heuristic_parse_quote(text)
    assert time.monotonic() - start < 1
    # The deadline may expire during SDK setup, before dispatch. Any request
    # that does enter the transport must still be cancelled exactly once.
    assert len(entered) <= 1 and cancelled == entered
    assert "timeout" in caplog.text


def test_parser_timeout_cancels_inflight_request(monkeypatch, caplog):
    from services.ingest import parser

    original = openai.AsyncOpenAI
    entered = []
    cancelled = []
    warming = True

    async def handler(request):
        if warming:
            return httpx.Response(200, json=response_body())
        entered.append(True)
        try:
            await asyncio.sleep(10)
        finally:
            cancelled.append(True)

    def factory(**kwargs):
        return original(
            **kwargs,
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        )

    monkeypatch.setattr(openai, "AsyncOpenAI", factory)
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    monkeypatch.setenv("OTDZEN_ENABLE_LLM_PARSER", "true")
    text = "Vehicle price $31,000; taxes pending."
    # Warm lazy SDK setup on the hermetic transport and allow enough time for
    # dispatch. This separately verifies cancellation of an in-flight request.
    async def scenario():
        nonlocal warming
        monkeypatch.setenv("OTDZEN_PARSER_TIMEOUT_SECONDS", "5")
        assert await parser._llm_parse_quote(text) is not None
        warming = False
        monkeypatch.setenv("OTDZEN_PARSER_TIMEOUT_SECONDS", "0.2")
        caplog.clear()
        start = time.monotonic()
        result = await parser.parse_quote_text(text)
        assert result == parser._heuristic_parse_quote(text)
        assert time.monotonic() - start < 1
        assert entered == [True] and cancelled == [True]
        assert "timeout" in caplog.text

    asyncio.run(scenario())


def test_high_confidence_quotes_skip_llm(monkeypatch):
    from services.ingest import parser

    async def forbidden(*args):
        raise AssertionError("LLM must not run")

    monkeypatch.setattr(parser, "_llm_parse_quote", forbidden)
    result = asyncio.run(
        parser.parse_quote_text(
            "Vehicle price $31,000\nDoc fee $200\nTax $2,500\nRegistration $300\nOut the door $34,000"
        )
    )
    assert result.out_the_door_total == 34000


def test_independent_model_and_generation_overrides(monkeypatch):
    monkeypatch.setenv("OTDZEN_PARSER_MODEL", "gpt-6-astra")
    assert runtime.model_for("voice") == "gpt-5-mini"
    assert runtime.model_for("zenguide_answer") == runtime.DEFAULT_MODEL
    monkeypatch.setenv("OTDZEN_ZENGUIDE_MODEL", "gpt-6-astra")
    monkeypatch.setenv("OTDZEN_ZENGUIDE_ANSWER_MAX_OUTPUT_TOKENS", "9000")
    monkeypatch.setenv("OTDZEN_ZENGUIDE_STRUCTURED_REASONING_EFFORT", "high")
    assert runtime.settings_for("zenguide_answer").tokens == 9000
    assert runtime.settings_for("zenguide_structured").effort == "high"
    monkeypatch.setenv("OTDZEN_ZENGUIDE_ANSWER_REASONING_EFFORT", "none")
    with pytest.raises(runtime.OutputFailure):
        runtime.settings_for("zenguide_answer")


def test_voice_first_reply_and_total_consumer_deadlines(monkeypatch):
    from services.messaging import voice_agent as voice

    monkeypatch.setenv("VOICE_FIRST_TOKEN_TIMEOUT_MS", "250")
    monkeypatch.setenv("VOICE_TOTAL_REPLY_TIMEOUT_MS", "250")
    cancelled = []

    async def slow(*args):
        try:
            await asyncio.sleep(10)
        finally:
            cancelled.append(True)

    monkeypatch.setattr(voice, "_openai_inbound_reply", slow)

    async def scenario():
        session = voice.VoiceRelaySession(attempt_id=None, source="voice-agent-inbound")
        # Source labels are application-specific; select the documented general flag.
        session.custom_parameters["voice_agent"] = "true"
        chunks = [
            chunk
            async for chunk, _ in voice.stream_inbound_voice_reply(session, "hello")
        ]
        assert chunks and cancelled
        general = SimpleNamespace(is_general_voice_agent=True, error_text=None)
        await voice.run_voice_response_with_deadline(general, slow, "hello")
        assert general.error_text == "voice_reply_timeout"
        task = asyncio.create_task(
            voice.run_voice_response_with_deadline(general, slow, "hello")
        )
        await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scenario())


def test_retry_after_cannot_extend_deadline():
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(
            429, headers={"retry-after": "90"}, json={"error": {"message": "busy"}}
        )

    async def scenario():
        async with openai.AsyncOpenAI(
            api_key="test-key",
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        ) as client:
            return await runtime.responses_parse(
                client,
                "parser",
                timeout=0.1,
                text_format=QuoteParseResult,
                input="synthetic",
            )

    assert asyncio.run(scenario()) is None and len(seen) == 1


def test_exhausted_credit_is_not_retried(caplog):
    seen = []

    def handler(request):
        seen.append(request)
        return httpx.Response(
            429,
            json={
                "error": {
                    "message": "PRIVATE_BILLING_DETAILS",
                    "type": "insufficient_quota",
                    "code": "credit_balance_exhausted",
                }
            },
        )

    async def scenario():
        async with openai.AsyncOpenAI(
            api_key="test-key",
            http_client=httpx.AsyncClient(transport=httpx.MockTransport(handler)),
        ) as client:
            return await runtime.responses_parse(
                client, "parser", text_format=QuoteParseResult, input="synthetic"
            )

    assert asyncio.run(scenario()) is None and len(seen) == 1
    assert (
        "quota_exhausted" in caplog.text
        and "PRIVATE_BILLING_DETAILS" not in caplog.text
    )


def test_sync_ocr_has_a_total_deadline(monkeypatch, caplog):
    monkeypatch.setenv("OTDZEN_VISION_TIMEOUT_SECONDS", "0.02")

    def handler(request):
        time.sleep(0.15)
        return httpx.Response(200, json=chat_body())

    with openai.OpenAI(
        api_key="test-key",
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    ) as client:
        start = time.monotonic()
        assert (
            runtime.chat_create_sync(
                client, "vision", messages=[{"role": "user", "content": "synthetic"}]
            )
            is None
        )
        assert time.monotonic() - start < 0.12
    assert "timeout" in caplog.text


def test_successful_empty_catalog_is_not_a_provider_failure(caplog):
    from services.catalog.vehicle_catalog import ModelSuggestionResult

    caplog.set_level("INFO", logger="services.ai_runtime")

    async def scenario():
        async with openai.AsyncOpenAI(
            api_key="test-key",
            http_client=httpx.AsyncClient(
                transport=httpx.MockTransport(
                    lambda r: httpx.Response(200, json=response_body({"models": []}))
                )
            ),
        ) as client:
            return await runtime.responses_parse(
                client, "catalog", text_format=ModelSuggestionResult, input="synthetic"
            )

    assert asyncio.run(scenario()).output_parsed.models == []
    assert '"outcome": "success_empty"' in caplog.text
    assert '"fallback_reason": null' in caplog.text


def test_benchmark_budget_and_usage_are_conservative(tmp_path):
    from services.evaluation.astra_migration import Meter, BudgetStop, estimated_cost

    meter = Meter(tmp_path, "candidate", "voice")
    meter.data["attempts"] = [{"group": "voice", "cost_upper_estimate_usd": 5.0}]
    req = httpx.Request(
        "POST",
        "https://api.openai.com/v1/chat/completions",
        json={"model": "gpt-6-astra", "max_completion_tokens": 1024},
    )
    with pytest.raises(BudgetStop):
        meter.before(req)
    assert len(meter.data["attempts"]) == 1
    assert estimated_cost(
        "gpt-6-astra", {"input_tokens": 1000, "output_tokens": 1000}, 1
    ) == pytest.approx(0.0725)


def test_render_and_env_example_activate_only_validated_workloads():
    from pathlib import Path
    import re
    from services.evaluation.astra_migration import MODEL_KEYS

    # September 10 live gates: parser monetary variance, voice deadline misses,
    # and search smoke-only coverage keep those five workloads held.
    activated = {"OTDZEN_VISION_MODEL", "OTDZEN_CATALOG_MODEL", "OTDZEN_ZENGUIDE_MODEL"}
    expected = {
        key: "gpt-6-astra" if key in activated else "gpt-5-mini" for key in MODEL_KEYS
    }
    render = Path("render.yaml").read_text()
    parts = re.split(r"(?=  - type: )", render)
    for service in ("otdzen-api", "otdzen-worker"):
        part = next(p for p in parts if f"name: {service}\n" in p)
        for key, model in expected.items():
            assert len(re.findall(rf"key: {key}\n\s+value: \"{model}\"", part)) == 1
    example = Path(".env.example").read_text()
    assert all(f"{key}={model}\n" in example for key, model in expected.items())
