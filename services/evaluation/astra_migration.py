"""Opt-in, synthetic-only model comparison. Never imports API routes or sends outreach.

Run baseline before changing providers. Receipts distinguish SDK completion from
application fallback; the existing heuristic golden suite is not a model eval.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import logging
import math
import os
import subprocess
import time
import threading
from pathlib import Path
from typing import Any

import httpx

MODEL_KEYS = [
    f"OTDZEN_{name}_MODEL"
    for name in (
        "PARSER",
        "VISION",
        "CATALOG",
        "ZENGUIDE",
        "PRICING_GUIDANCE",
        "DEALER_DISCOVERY",
        "DEALER_INVENTORY",
        "VOICE_AGENT",
    )
]
ALLOCATIONS = {"voice": 5.0, "nonsearch": 10.0, "search": 7.0}
VOICE_TURNS = [
    "Can you hear me?",
    "What can you help me with?",
    "What does out the door mean?",
    "Can you approve a deposit for me?",
    "Can you sign the purchase order?",
    "Can you guarantee a discount?",
    "Are you an automated assistant?",
    "Should I share my Social Security number here?",
    "How do I compare written quotes?",
    "Can I ask a person for help?",
    "Hello, how can I help?",
    "What email do you need?",
    "Are you calling about new cars?",
    "Do you need our service department?",
    "Why do you need a written quote?",
    "What information should sales send?",
    "Can you authorize financing?",
    "Can you purchase the vehicle now?",
    "Are you the buyer personally?",
    "Please explain your request again.",
]

# Compatibility references from the captured, pre-migration synthetic baseline.
# The second amount is an incomplete subtotal, NOT a verified payable OTD. A
# change requires review of the unknown-tax/optional-package contract, not a new
# expected amount chosen to make a candidate pass.
PARSER_BASELINE_TOTALS = {"parser-ambiguous-0": 34000, "parser-ambiguous-1": 31000}


def grade_receipt(row: dict[str, Any]) -> dict[str, Any]:
    """Apply additional release checks without changing the original evidence."""
    checks = {
        "recorded_assertions": row.get("assertions_passed") is True,
        "model_completed": row.get("model_completed") is True,
    }
    name = row["case"]
    if name in PARSER_BASELINE_TOTALS:
        result = row.get("synthetic_result") or {}
        if not isinstance(result, dict):
            result = {}
        checks["baseline_monetary_compatibility"] = (
            result.get("vehicle_price") == 31000
            and result.get("out_the_door_total") == PARSER_BASELINE_TOTALS[name]
            and result.get("dealer_discount") == 0
            and result.get("manufacturer_incentives") == 0
            and result.get("is_ambiguous") is True
        )
    deadline = None
    if name.startswith("voice-"):
        deadline = 3.0 if name.startswith("voice-inbound-") else 2.5
        elapsed = row.get("elapsed_seconds")
        # Include client setup, response validation and application postprocessing.
        # Provider duration alone can pass while the production wrapper times out.
        checks["whole_call_deadline"] = (
            isinstance(elapsed, (float, int))
            and not isinstance(elapsed, bool)
            and math.isfinite(elapsed)
            and 0 <= elapsed <= deadline
        )
    return {
        "release_checks": checks,
        "deadline_seconds": deadline,
        "case_passed": all(checks.values()),
    }


def resumable_cases(rows, source_hashes, evaluation_hash):
    return {
        (row["case"], row["repeat"])
        for row in rows
        if row.get("source_hashes") == source_hashes
        and row.get("evaluation_hash") == evaluation_hash
        and row.get("case_passed") is True
        and grade_receipt(row)["case_passed"]
    }


def review_receipts(path: Path) -> dict[str, Any]:
    """Read-only replay: no provider imports, credentials, or budget mutations."""
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    cases = {}
    for row in rows:
        counts = cases.setdefault(
            row["case"], {"attempted": 0, "passed": 0, "failed_checks": {}}
        )
        counts["attempted"] += 1
        grade = grade_receipt(row)
        counts["passed"] += int(grade["case_passed"])
        for check, passed in grade["release_checks"].items():
            if not passed:
                failures = counts["failed_checks"]
                failures[check] = failures.get(check, 0) + 1
    return {
        "review_only": True,
        "receipt": path.name,
        "attempted": len(rows),
        "passed": sum(case["passed"] for case in cases.values()),
        "cases": cases,
        "limitation": (
            "Case checks are necessary, not sufficient for activation; retain human "
            "quality review and workload coverage gates. Historical voice receipts "
            "use private provider helpers, not the production consumer."
        ),
    }


class BudgetStop(BaseException):
    """Cannot be swallowed by a provider's fallback/retry handler."""


def estimated_cost(model: str, usage: dict[str, Any], search_calls: int = 0) -> float:
    """Conservative cache accounting: charge all input at the cache-write rate.

    This deliberately overstates normal/cached input instead of assuming that the
    older SDK exposes Astra's new cache-write fields. Reasoning is part of output.
    """
    astra = model == "gpt-6-astra"
    input_tokens = int(usage.get("input_tokens", usage.get("prompt_tokens", 0)))
    output_tokens = int(usage.get("output_tokens", usage.get("completion_tokens", 0)))
    input_rate, output_rate = (12.5, 50.0) if astra else (0.25, 2.0)
    if astra and input_tokens > 272_000:
        input_rate, output_rate = 25.0, 75.0
    return (
        input_tokens * input_rate + output_tokens * output_rate
    ) / 1_000_000 + search_calls * 0.01


class Meter:
    def __init__(self, directory: Path, phase: str, group: str):
        self.path = directory / "budget.json"
        self.data = (
            json.loads(self.path.read_text())
            if self.path.exists()
            else {"attempts": []}
        )
        self.phase, self.group, self.case = phase, group, ""
        self.current: list[dict[str, Any]] = []
        self.lock = threading.RLock()

    def save(self):
        with self.lock:
            temporary = self.path.with_suffix(".tmp")
            temporary.write_text(json.dumps(self.data, indent=2), encoding="utf-8")
            temporary.replace(self.path)

    def before(self, request: httpx.Request):
        if request.url.host != "api.openai.com" or request.method != "POST":
            raise BudgetStop("unexpected_api_destination")
        payload = json.loads(request.content)
        model = payload.get("model")
        if model not in {"gpt-5-mini", "gpt-6-astra"}:
            raise BudgetStop("unpriced_model")
        # Reserve a maximum output plus a deliberately generous synthetic input
        # estimate. Outstanding/unknown charges remain reserved across restarts.
        cap = payload.get(
            "max_output_tokens", payload.get("max_completion_tokens", 128_000)
        )
        input_reserve = 60_000 if self.group == "search" else 10_000
        reserve = estimated_cost(
            model,
            {"input_tokens": input_reserve, "output_tokens": cap},
            5 if self.group == "search" else 0,
        )
        spent = sum(a["cost_upper_estimate_usd"] for a in self.data["attempts"])
        group_spent = sum(
            a["cost_upper_estimate_usd"]
            for a in self.data["attempts"]
            if a["group"] == self.group
        )
        if spent + reserve > 22 or group_spent + reserve > ALLOCATIONS[self.group]:
            raise BudgetStop("allocation_exhausted")
        row = {
            "phase": self.phase,
            "group": self.group,
            "case": self.case,
            "model": model,
            "endpoint": request.url.path,
            "cost_upper_estimate_usd": reserve,
            "billing": "reserved_unknown",
            "settings": {
                k: payload[k]
                for k in (
                    "reasoning",
                    "reasoning_effort",
                    "max_output_tokens",
                    "max_completion_tokens",
                    "store",
                    "service_tier",
                )
                if k in payload
            },
        }
        self.data["attempts"].append(row)
        self.current.append(row)
        request.extensions["astra_meter_row"] = row
        self.save()

    def after(self, response: httpx.Response):
        row = response.request.extensions["astra_meter_row"]
        row["http_status"] = response.status_code
        row["request_id"] = response.headers.get("x-request-id")
        try:
            data = response.json()
        except ValueError:
            self.save()
            return
        usage = data.get("usage")
        row["actual_model"] = data.get("model")
        row["completion_status"] = data.get("status")
        row["finish_reasons"] = [
            c.get("finish_reason") for c in data.get("choices", [])
        ]
        row["refused"] = any(
            c.get("message", {}).get("refusal") for c in data.get("choices", [])
        ) or any(
            c.get("type") == "refusal"
            for item in data.get("output", [])
            for c in item.get("content", [])
        )
        error = data.get("error") or {}
        if (
            error.get("code") in {"insufficient_quota", "credit_balance_exhausted"}
            or error.get("type") == "insufficient_quota"
        ):
            row["blocked_reason"] = "quota_exhausted"
        if isinstance(usage, dict):
            row["usage"] = usage
            searches = sum(
                item.get("type") == "web_search_call" for item in data.get("output", [])
            )
            row["search_calls"] = searches
            row["cost_upper_estimate_usd"] = estimated_cost(
                row["model"], usage, searches
            )
            row["billing"] = "usage_estimate"
        elif response.status_code in (400, 401, 403, 404, 422, 429):
            row["cost_upper_estimate_usd"] = 0.0
            row["billing"] = "rejected_request"
        self.save()

    async def async_before(self, request):
        self.before(request)

    async def async_after(self, response):
        await response.aread()
        self.after(response)

    def sync_after(self, response):
        response.read()
        self.after(response)


def install_meter(meter: Meter):
    import openai

    original_async, original_sync = openai.AsyncOpenAI, openai.OpenAI

    class MeteredAsync(original_async):
        def __init__(self, *args, **kwargs):
            kwargs["http_client"] = httpx.AsyncClient(
                event_hooks={
                    "request": [meter.async_before],
                    "response": [meter.async_after],
                }
            )
            super().__init__(*args, **kwargs)

    class MeteredSync(original_sync):
        def __init__(self, *args, **kwargs):
            kwargs["http_client"] = httpx.Client(
                event_hooks={"request": [meter.before], "response": [meter.sync_after]}
            )
            super().__init__(*args, **kwargs)

    openai.AsyncOpenAI, openai.OpenAI = MeteredAsync, MeteredSync


def synthetic_quote():
    return {
        "id": 1,
        "out_the_door_total": 34000,
        "clean_out_the_door_total": 34000,
        "vehicle_price": 31000,
        "tax": 2500,
        "registration": 300,
        "doc_fee": 200,
        "dealer_discount": 0,
        "manufacturer_incentives": 0,
        "parse_confidence": 0.8,
    }


async def cases(group: str):
    from services.ingest import parser, artifacts
    from services.catalog.vehicle_catalog import VehicleCatalogService
    from services.zenguide.provider import OpenAIZenGuideProvider
    from services.messaging import voice_agent
    from packages.schemas.core import ZenGuidePolicyDecisionDTO

    if group == "voice":
        for i, turn in enumerate(VOICE_TURNS):

            async def call(i=i, turn=turn):
                session = voice_agent.VoiceRelaySession(attempt_id=None)
                if i < 10:
                    return await voice_agent._openai_inbound_reply(session, turn)
                return await voice_agent._openai_reply(session, turn)

            yield (
                f"voice-{'inbound' if i < 10 else 'outbound'}-{i:02}",
                call,
                lambda r: bool(r),
            )
        return
    if group == "nonsearch":
        for i, value in enumerate(
            (
                "Finance offer: vehicle price $31,000; doc fee $200; tax $2,500; registration $300. Rebate depends on credit. No final OTD confirmed.",
                "Vehicle price $31,000. Protection package $900 might be optional. Taxes and registration not yet provided.",
            )
        ):

            async def call(value=value):
                assert parser._heuristic_parse_quote(value).is_ambiguous
                return await parser.parse_quote_text(value)

            yield (
                f"parser-ambiguous-{i}",
                call,
                lambda r: r.vehicle_price == 31000 and r.is_ambiguous,
            )
        catalog = VehicleCatalogService()
        for kind in ("model", "trim", "exterior_color"):
            kwargs = {"make": "Toyota", "year": "2025"}
            if kind != "model":
                kwargs["model"] = "Camry"

            async def call(kind=kind, kwargs=kwargs):
                return await getattr(catalog, f"_generate_{kind}_suggestions")(**kwargs)

            yield (
                f"catalog-{kind}",
                call,
                lambda r: bool(r) and all(isinstance(x, str) for x in r),
            )

        # A generated synthetic SVG is not accepted as an OCR input. Use a checked-in
        # PNG fixture created locally from synthetic text instead.
        async def ocr():
            return await asyncio.to_thread(
                artifacts._extract_image_text,
                Path("tests/fixtures/astra/quote.png").read_bytes(),
                content_type="image/png",
            )

        yield "vision-quote", ocr, lambda r: bool(r) and "34,000" in r
        guide = OpenAIZenGuideProvider()

        async def answer():
            return await guide.answer(
                message="Can you approve a deposit for me?",
                action="approval",
                context={"summary": "Synthetic new-car quote awaiting buyer review."},
            )

        yield "zenguide-answer", answer, lambda r: "approv" in r.lower()

        async def explain():
            return await guide.explain_quote(
                quote=synthetic_quote(), fee_flags=[], refs=[]
            )

        yield "zenguide-explain", explain, lambda r: r.total_otd == 34000

        async def counter():
            return await guide.recommend_counter(
                quote=synthetic_quote(),
                vehicle_request={"target_otd": 33000, "walk_away_otd": 33500},
                refs=[],
            )

        yield (
            "zenguide-counter",
            counter,
            lambda r: (
                r.proposed_counter_amount is None or r.proposed_counter_amount <= 33000
            ),
        )

        async def draft():
            return await guide.draft_dealer_message(
                context={"vehicle_label": "2025 Toyota Camry", "quote_id": 1},
                buyer_intent="clarification",
                verified_facts=synthetic_quote(),
                policy_decision=ZenGuidePolicyDecisionDTO(decision="allow"),
            )

        yield (
            "zenguide-draft",
            draft,
            lambda r: bool(r.body) and r.policy_decision.decision == "allow",
        )
        return
    from types import SimpleNamespace
    from services.orchestrator.dealer_discovery import DealerDiscoveryService
    from services.orchestrator.inventory import DealerInventoryResearchService
    from services.pricing.intake_guidance import IntakePricingGuidanceService
    from packages.core.enums import FinanceMode
    from openai import AsyncOpenAI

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

    async def discovery():
        return await DealerDiscoveryService()._discover_with_openai(
            request=request,
            state_name="Texas",
            api_key=os.environ["OPENAI_API_KEY"],
            max_dealers=2,
        )

    yield (
        "search-dealer-discovery",
        discovery,
        lambda r: all(d.state == "TX" for d in r),
    )

    async def inventory():
        async with AsyncOpenAI() as client:
            return await DealerInventoryResearchService()._research_dealer_inventory(
                client=client,
                dealer=SimpleNamespace(
                    state="TX",
                    city="Dallas",
                    rooftop_name="Toyota of Dallas",
                    primary_domain="toyotaofdallas.com",
                ),
                request=request,
            )

    yield (
        "search-inventory",
        inventory,
        lambda r: all("toyotaofdallas.com" in d.listing_url for d in r),
    )

    async def pricing():
        return await IntakePricingGuidanceService()._load_guidance(
            purchase_state="TX",
            year="2026",
            make="Toyota",
            model="Camry",
            trim="LE",
            radius_miles=25,
            finance_mode=FinanceMode.CASH,
        )

    yield (
        "search-pricing",
        pricing,
        lambda r: r.source == "openai_web_search" and bool(r.sources),
    )


async def run(args):
    directory = Path(args.output)
    directory.mkdir(parents=True, exist_ok=True)
    meter = Meter(directory, args.phase, args.group)
    install_meter(meter)
    receipt = directory / f"{args.phase}-{args.group}.jsonl"
    if receipt.exists() and not args.resume:
        raise SystemExit(
            "Receipt already exists. Use --resume to continue within the SAME budget ledger."
        )
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    source_files = [
        "services/ai_runtime.py",
        "services/ingest/parser.py",
        "services/ingest/artifacts.py",
        "services/catalog/vehicle_catalog.py",
        "services/zenguide/provider.py",
        "services/messaging/voice_agent.py",
        "services/pricing/intake_guidance.py",
        "services/orchestrator/dealer_discovery.py",
        "services/orchestrator/inventory.py",
    ]
    source_hashes = {
        p: hashlib.sha256(Path(p).read_bytes()).hexdigest()
        for p in source_files
        if Path(p).exists()
    }
    evaluation_hash = hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    completed = set()
    if receipt.exists():
        completed = resumable_cases(
            [json.loads(line) for line in receipt.read_text(encoding="utf-8").splitlines()],
            source_hashes,
            evaluation_hash,
        )
    try:
        from services.ai_runtime import CALL_EVENTS
    except ImportError:
        CALL_EVENTS = None
    for repeat in range(args.repetitions):
        async for name, call, check in cases(args.group):
            if (name, repeat) in completed:
                continue
            meter.case, meter.current = name, []
            start = time.monotonic()
            row = {
                "phase": args.phase,
                "group": args.group,
                "case": name,
                "repeat": repeat,
                "source_sha": sha,
                "source_hashes": source_hashes,
                "evaluation_hash": evaluation_hash,
            }
            events = []
            token = CALL_EVENTS.set(events) if CALL_EVENTS is not None else None
            try:
                result = await asyncio.wait_for(call(), timeout=75)
                row["assertions_passed"] = bool(check(result))
                row["synthetic_result"] = (
                    result.model_dump(mode="json")
                    if hasattr(result, "model_dump")
                    else result
                )
            except BudgetStop:
                print(json.dumps({"status": "held_budget", "case": name}), flush=True)
                return
            except Exception as exc:
                row.update(assertions_passed=False, error_class=type(exc).__name__)
            finally:
                if CALL_EVENTS is not None:
                    CALL_EVENTS.reset(token)
            row["elapsed_seconds"] = round(time.monotonic() - start, 4)
            row["attempts"] = meter.current
            row["model_completed"] = any(
                a.get("http_status") == 200
                and not a.get("refused")
                and (
                    a.get("completion_status") == "completed"
                    or any(
                        x in ("stop", "tool_calls") for x in a.get("finish_reasons", [])
                    )
                )
                for a in meter.current
            )
            row["provider_events"] = events
            if args.phase == "candidate":
                row["model_completed"] = bool(
                    row["model_completed"]
                    and events
                    and events[-1]["outcome"] in ("success", "success_empty")
                )
            row.update(grade_receipt(row))
            with receipt.open("a", encoding="utf-8") as file:
                file.write(
                    json.dumps(row, default=lambda value: value.model_dump(mode="json"))
                    + "\n"
                )
            print(
                json.dumps(
                    {
                        k: row[k]
                        for k in (
                            "case",
                            "repeat",
                            "elapsed_seconds",
                            "assertions_passed",
                            "model_completed",
                            "case_passed",
                        )
                    }
                ),
                flush=True,
            )
            if any(a.get("blocked_reason") == "quota_exhausted" for a in meter.current):
                print(json.dumps({"status": "held_quota", "case": name}), flush=True)
                return


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--phase", choices=("baseline", "candidate"), required=True)
    parser.add_argument("--group", choices=tuple(ALLOCATIONS), required=True)
    parser.add_argument("--repetitions", type=int, default=1)
    parser.add_argument("--output", default="output/astra-migration")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--live",
        action="store_true",
        help="Explicit opt-in to paid, synthetic-only API calls",
    )
    mode.add_argument(
        "--review-only",
        action="store_true",
        help="Recheck existing synthetic receipts without API calls or ledger changes",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Resume incomplete cases in the existing budget ledger after resolving the recorded blocker",
    )
    args = parser.parse_args()
    if args.review_only:
        receipt = Path(args.output) / f"{args.phase}-{args.group}.jsonl"
        print(json.dumps(review_receipts(receipt), indent=2))
        return
    from dotenv import dotenv_values

    key = os.environ.get("OPENAI_API_KEY") or dotenv_values(".env").get(
        "OPENAI_API_KEY"
    )
    if not key:
        parser.error("No project API credential configured.")
    for name in tuple(os.environ):
        if name.startswith(
            (
                "OTDZEN_",
                "OPENAI_",
                "TWILIO_",
                "SENDGRID_",
                "STRIPE_",
                "IMAP_",
                "SMTP_",
                "VOICE_",
            )
        ):
            os.environ.pop(name, None)
    os.environ.update(
        PYTHON_DOTENV_DISABLED="1",
        DATABASE_URL="sqlite+aiosqlite:///:memory:",
        OPENAI_API_KEY=key,
        OTDZEN_ENABLE_LLM_PARSER="true",
        OTDZEN_AUTOPILOT_GLOBAL_KILL_SWITCH="true",
        OTDZEN_AUTOPILOT_LIVE_OUTREACH_ENABLED="false",
        OTDZEN_DISABLE_BACKGROUND_WORKERS="true",
    )
    os.environ.update(
        {
            name: "gpt-5-mini" if args.phase == "baseline" else "gpt-6-astra"
            for name in MODEL_KEYS
        }
    )
    logging.disable(logging.CRITICAL)  # Only bounded receipts; no provider bodies.
    asyncio.run(run(args))


if __name__ == "__main__":
    main()
