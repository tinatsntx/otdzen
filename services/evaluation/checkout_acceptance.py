"""Read-only Stripe TEST acceptance reconciliation; never runs a buyer journey.

Run from the acceptance service shell for private database access. The manifest
and coordinator evidence are inputs, not proof produced by this verifier.
Only GET requests and fixed, bounded SELECT queries are allowed here.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
import re
import ssl
from datetime import datetime, timezone
from typing import Annotated, Literal
from urllib.parse import unquote, urlsplit, urlunsplit
from uuid import uuid4

import asyncpg
import httpx
from pydantic import BaseModel, ConfigDict, Field, model_validator

from services.billing.catalog import load_launch_pricing_catalog

SHA = Annotated[str, Field(pattern=r"^[0-9a-f]{40}$")]
Digest = Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
Identifier = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{1,100}$")]
EventID = Annotated[str, Field(pattern=r"^evt_[A-Za-z0-9]+$")]
Package = Literal["deal_check_pass", "closing_shield_only"]
API_URL = "https://otdzen-acceptance-api.onrender.com"
WEB_URL = "https://otdzen-acceptance-web.onrender.com"
PRODUCTION_DB = "dpg-d6s3sfia214c73bqbb5g-a"
MAX_JSON_BYTES = 1_000_000
MAX_ROWS = 100
STEPS = (
    "public_audit", "signup_import", "before_purchase", "browser_checkout",
    "paid_entitlement", "useful_result", "full_refund", "after_refund",
    "replay_paid", "replay_refund", "paid_after_refund", "after_replays",
)
CONTROLS = {
    "OTDZEN_ENV": "acceptance",
    "OTDZEN_PACKAGE_CHECKOUT_MODE": "test",
    "OTDZEN_PACKAGE_CHECKOUT_ROLLOUT_MODE": "public",
    "OTDZEN_PACKAGE_ENTITLEMENT_ROLLOUT_MODE": "public",
    "OTDZEN_PACKAGE_ENTITLEMENT_ENFORCEMENT_ENABLED": "true",
    "OTDZEN_PILOT_ENABLED": "false",
    "OTDZEN_AUTOPILOT_GLOBAL_KILL_SWITCH": "true",
    "OTDZEN_AUTOPILOT_LIVE_OUTREACH_ENABLED": "false",
    "OTDZEN_AUTOPILOT_INTERNAL_CANARY_ENABLED": "false",
    "OTDZEN_DISABLE_BACKGROUND_WORKERS": "true",
    "OTDZEN_DISABLE_DEALER_DISCOVERY": "true",
    "OTDZEN_COMMS_PROVIDER": "stub",
    "OTDZEN_AUTOPILOT_EXECUTION_PROVIDER": "stub",
    "OTDZEN_AUTOPILOT_EMAIL_LIVE": "false",
    "OTDZEN_AUTOPILOT_SMS_LIVE": "false",
    "OTDZEN_AUTOPILOT_WEBFORM_LIVE": "false",
    "OTDZEN_AUTOPILOT_CHAT_LIVE": "false",
    "OTDZEN_AUTOPILOT_VOICE_CONTACT_ACQUISITION_LIVE": "false",
    "OTDZEN_SMS_OUTBOUND_ENABLED": "false",
    "TWILIO_VOICE_ENABLED": "false",
    "VOICE_AGENT_ENABLED": "false",
    "OTDZEN_ENABLE_LLM_PARSER": "false",
    "OTDZEN_ZENGUIDE_PROVIDER": "fake",
    "OTDZEN_ENABLE_AI_CATALOG_MODELS": "false",
    "OTDZEN_ENABLE_AI_CATALOG_TRIMS": "false",
    "OTDZEN_ENABLE_AI_CATALOG_COLORS": "false",
    "OTDZEN_ENABLE_AI_PRICING_GUIDANCE": "false",
    "INVENTORY_ENABLE_PUBLIC_VDP": "false",
}


class ClosedModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Evidence(ClosedModel):
    path: Annotated[str, Field(pattern=r"^[A-Za-z0-9_./-]{1,240}$")]
    sha256: Digest
    observed_at: datetime
    environment: Literal["acceptance"] = "acceptance"
    commit: SHA

    @model_validator(mode="after")
    def valid_time(self):
        if self.observed_at.tzinfo is None:
            raise ValueError("Evidence must have a timezone")
        if re.search(r"(?:[sr]k_(?:live|test)_|whsec_|password|token)", self.path, re.I):
            raise ValueError("Evidence paths must not contain credentials")
        return self


class Step(ClosedModel):
    evidence: Evidence
    passed: bool
    status_code: int | None = None
    error_code: Literal["entitlement_required"] | None = None
    event_id: EventID | None = None
    closing_audit_id: int | None = Field(default=None, gt=0)


class Scenario(ClosedModel):
    scenario_id: Identifier
    package_id: Package
    viewport: Literal["desktop", "mobile"]
    width: int
    height: int
    mobile_emulation: bool
    # Distinct fresh browser sessions and buyers are coordinator attestations.
    session_id: Identifier
    buyer_id: int | None = Field(default=None, gt=0)
    vehicle_request_id: int | None = Field(default=None, gt=0)
    purchase_id: int | None = Field(default=None, gt=0)
    checkout_session_id: Annotated[str, Field(pattern=r"^cs_test_[A-Za-z0-9]+$")] | None = None
    payment_intent_id: Annotated[str, Field(pattern=r"^pi_[A-Za-z0-9]+$")] | None = None
    paid_event_id: EventID | None = None
    refund_event_id: EventID | None = None
    steps: dict[str, Step] = Field(default_factory=dict)

    @model_validator(mode="after")
    def known_steps(self):
        if set(self.steps) - set(STEPS):
            raise ValueError("Unknown browser step")
        expected = (1440, 900, False) if self.viewport == "desktop" else (390, 844, True)
        if (self.width, self.height, self.mobile_emulation) != expected:
            raise ValueError("Incorrect acceptance viewport")
        return self


class Manifest(ClosedModel):
    environment: Literal["acceptance"]
    expected_sha: SHA
    api_url: Literal[API_URL]
    web_url: Literal[WEB_URL]
    database_host: Annotated[str, Field(pattern=r"^dpg-[a-z0-9-]+(?:\.oregon-postgres\.render\.com)?$")]
    database_name: Literal["otdzen_acceptance"]
    runtime_evidence: Evidence | None = None
    web_deploy_evidence: Evidence | None = None
    scenarios: list[Scenario] = Field(min_length=4, max_length=4)

    @model_validator(mode="after")
    def isolated_matrix(self):
        if self.database_host.startswith(PRODUCTION_DB):
            raise ValueError("Production database refused")
        matrix = {(s.package_id, s.viewport) for s in self.scenarios}
        if matrix != {(p, v) for p in ("deal_check_pass", "closing_shield_only") for v in ("desktop", "mobile")}:
            raise ValueError("Four independent package/viewport scenarios required")
        for field in ("scenario_id", "session_id", "buyer_id", "purchase_id", "vehicle_request_id", "checkout_session_id"):
            values = [getattr(s, field) for s in self.scenarios if getattr(s, field) is not None]
            if len(values) != len(set(values)):
                raise ValueError("Scenario identities must be independent")
        return self


class Refused(ValueError):
    """Safe fixed error codes only; never forward provider/DB exception text."""


def now() -> datetime:
    return datetime.now(timezone.utc)


def read_json(path: Path):
    with path.open("rb") as stream:
        data = stream.read(MAX_JSON_BYTES + 1)
    if len(data) > MAX_JSON_BYTES:
        raise Refused("json_size_limit")
    return json.loads(data)


def evidence_file(evidence: Evidence | None, manifest: Manifest, root: Path) -> Path | None:
    if evidence is None:
        return None
    if evidence.commit != manifest.expected_sha or evidence.observed_at > now():
        raise Refused("evidence_provenance_mismatch")
    root = root.resolve()
    path = (root / evidence.path).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise Refused("evidence_file_unavailable")
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest != evidence.sha256:
        raise Refused("evidence_digest_mismatch")
    return path


def capture_runtime() -> dict:
    """Call in the protected API shell; exports an allowlist, never secret values."""
    from services.billing.checkout import checkout_config
    config = checkout_config()
    catalog = load_launch_pricing_catalog()
    url = urlsplit(os.environ.get("DATABASE_URL", ""))
    return {
        "environment": os.environ.get("OTDZEN_ENV"),
        "commit": os.environ.get("RENDER_GIT_COMMIT"),
        "observed_at": now().isoformat(),
        "controls": {key: os.environ.get(key) for key in CONTROLS},
        "database_host": url.hostname,
        "database_name": unquote(url.path.lstrip("/")),
        "checkout_available": config.checkout_available,
        "catalog": {p: {"amount_cents": catalog.get_package(p).price_cents, "currency": catalog.get_package(p).currency}
                    for p in ("deal_check_pass", "closing_shield_only")},
    }


class Receipt:
    def __init__(self, phase: str, manifest: Manifest | None):
        self.data = {
            "version": "checkout-acceptance-v1", "receipt_id": str(uuid4()),
            "phase": phase, "observed_at": now().isoformat(),
            "environment": "acceptance", "commit": manifest.expected_sha if manifest else None,
            "read_only": True, "production_payment_verified": False,
            "checks": [],
        }

    def check(self, name: str, outcome: bool | None, evidence: Evidence | None = None):
        item = {"name": name, "status": "unverified" if outcome is None else "passed" if outcome else "failed"}
        if evidence:
            # No payload, URL, user text, path, credentials, or exception details.
            item["evidence_sha256"] = evidence.sha256
            item["observed_at"] = evidence.observed_at.isoformat()
        self.data["checks"].append(item)

    def finish(self):
        states = [c["status"] for c in self.data["checks"]]
        self.data["status"] = "failed" if "failed" in states else "unverified" if "unverified" in states or not states else "passed"
        self.data["counts"] = {s: states.count(s) for s in ("passed", "failed", "unverified")}
        return self.data


async def get_json(client: httpx.AsyncClient, url: str, headers: dict | None = None):
    async with client.stream("GET", url, headers=headers) as response:
        if response.status_code != 200:
            raise Refused("http_read_unavailable")
        data = bytearray()
        async for chunk in response.aiter_bytes():
            data.extend(chunk)
            if len(data) > MAX_JSON_BYTES:
                raise Refused("http_size_limit")
    return json.loads(data)


async def preflight(manifest: Manifest, root: Path, receipt: Receipt, client: httpx.AsyncClient):
    runtime_path = evidence_file(manifest.runtime_evidence, manifest, root)
    runtime = read_json(runtime_path) if runtime_path else None
    if runtime:
        identity = (runtime.get("environment") == "acceptance"
                    and runtime.get("commit") == manifest.expected_sha
                    and str(runtime.get("database_host")).split(".")[0] == manifest.database_host.split(".")[0]
                    and runtime.get("database_name") == manifest.database_name
                    and runtime.get("observed_at") == manifest.runtime_evidence.observed_at.isoformat())
        receipt.check("runtime_identity", identity, manifest.runtime_evidence)
        for key, expected in CONTROLS.items():
            receipt.check(key, runtime.get("controls", {}).get(key) == expected, manifest.runtime_evidence)
        receipt.check("checkout_configured", runtime.get("checkout_available") is True, manifest.runtime_evidence)
        receipt.check("catalog_amounts", runtime.get("catalog") == {
            "deal_check_pass": {"amount_cents": 1900, "currency": "usd"},
            "closing_shield_only": {"amount_cents": 2900, "currency": "usd"},
        }, manifest.runtime_evidence)
    else:
        receipt.check("runtime_configuration", None)
    web_path = evidence_file(manifest.web_deploy_evidence, manifest, root)
    web = read_json(web_path) if web_path else None
    receipt.check("web_deployment", bool(web and web.get("environment") == "acceptance"
        and web.get("commit") == manifest.expected_sha and web.get("status") == "live"
        and web.get("service_name") == "otdzen-acceptance-web" and web.get("url") == manifest.web_url)
        if web_path else None, manifest.web_deploy_evidence)
    health = await get_json(client, manifest.api_url + "/health")
    receipt.check("api_health_and_sha", health.get("status") == "ok" and health.get("database") == "ok" and health.get("git_sha") == manifest.expected_sha)
    cookie = os.environ.get("OTDZEN_ACCEPTANCE_BUYER_COOKIE")
    if cookie:
        availability = await get_json(client, manifest.api_url + "/api/checkout-sessions/availability", {"Cookie": cookie})
        receipt.check("buyer_checkout_available", availability == {"checkout_available": True, "buyer_allowed": True, "rollout_mode": "public", "checkout_mode": "test"})
    else:
        receipt.check("buyer_checkout_available", None)


def database_connection_args(manifest: Manifest) -> dict:
    raw = os.environ.get("OTDZEN_ACCEPTANCE_DATABASE_URL", "")
    url = urlsplit(raw.replace("postgresql+asyncpg://", "postgresql://", 1))
    if (url.scheme not in {"postgresql", "postgres"} or url.hostname != manifest.database_host
            or unquote(url.path.lstrip("/")) != manifest.database_name or url.query or url.fragment):
        raise Refused("database_target_refused")
    # Verification cannot be weakened by DSN parameters; trust system roots or
    # the explicitly supplied CA file, and always verify the server hostname.
    context = ssl.create_default_context(cafile=os.environ.get("OTDZEN_ACCEPTANCE_DATABASE_CA_FILE") or None)
    return {"dsn": urlunsplit(url), "ssl": context, "timeout": 10,
            "command_timeout": 10, "server_settings": {
                "default_transaction_read_only": "on", "statement_timeout": "5000",
                "lock_timeout": "2000", "application_name": "otdzen_checkout_acceptance_readonly",
            }}


async def audit(manifest: Manifest, receipt: Receipt):
    ids = [s.purchase_id for s in manifest.scenarios if s.purchase_id is not None]
    if len(ids) != 4:
        receipt.check("database_scenario_ids", None)
        return None
    connection = await asyncpg.connect(**database_connection_args(manifest))
    try:
        async with connection.transaction(readonly=True, isolation="repeatable_read"):
            identity = await connection.fetchval("SELECT current_database()")
            if identity != manifest.database_name:
                raise Refused("database_identity_mismatch")
            purchases = await connection.fetch("""
                SELECT id, buyer_id, vehicle_request_id, package_id, amount_cents,
                       currency, provider, mode, expected_livemode, status,
                       entitlement_status, checkout_session_id, payment_intent_id,
                       paid_at, refunded_at FROM purchases
                WHERE id = ANY($1::integer[]) OR buyer_id = ANY($2::integer[])
                ORDER BY id LIMIT 101""", ids,
                [s.buyer_id for s in manifest.scenarios if s.buyer_id])
            events = await connection.fetch("""
                SELECT id, purchase_id, provider, event_id, event_type, status,
                       payload_summary_json->>'livemode' AS livemode
                FROM purchase_provider_events WHERE purchase_id = ANY($1::integer[])
                ORDER BY id LIMIT 101""", ids)
            usages = await connection.fetch("""
                SELECT id, purchase_id, buyer_id, vehicle_request_id, capability, units,
                       resource_type, resource_id FROM entitlement_usages
                WHERE purchase_id = ANY($1::integer[]) ORDER BY id LIMIT 101""", ids)
            audits = await connection.fetch("""
                SELECT id, buyer_id, vehicle_request_id, status::text AS status
                FROM closing_audits WHERE vehicle_request_id = ANY($1::integer[])
                ORDER BY id LIMIT 101""", [s.vehicle_request_id for s in manifest.scenarios if s.vehicle_request_id])
            if any(len(rows) > MAX_ROWS for rows in (purchases, events, usages, audits)):
                raise Refused("database_row_limit")
            # Reject live or unknown-mode objects before returning any records.
            if any(p["mode"] != "test" or p["expected_livemode"] is not False for p in purchases):
                raise Refused("live_database_object_refused")
            if any(e["livemode"] != "false" for e in events):
                raise Refused("live_database_event_refused")
            receipt.check("database_identity_and_tls", True)
            receipt.check("database_purchases_found", {p["id"] for p in purchases} == set(ids))
            receipt.data["records"] = {name: {"count": len(rows), "ids": [int(r["id"]) for r in rows]}
                                       for name, rows in (("purchases", purchases), ("provider_events", events), ("usages", usages), ("closing_audits", audits))}
            return {"purchases": purchases, "events": events, "usages": usages, "audits": audits}
    finally:
        await connection.close()


def assert_test_object(value):
    if isinstance(value, dict):
        if "livemode" in value and value["livemode"] is not False:
            raise Refused("live_stripe_object_refused")
        for child in value.values():
            assert_test_object(child)
    elif isinstance(value, list):
        for child in value:
            assert_test_object(child)


async def verify(manifest: Manifest, root: Path, receipt: Receipt, rows, client: httpx.AsyncClient):
    key = os.environ.get("OTDZEN_ACCEPTANCE_STRIPE_SECRET_KEY", "")
    if key and not re.fullmatch(r"[sr]k_test_[A-Za-z0-9]+", key):
        raise Refused("live_stripe_key_refused")
    for index, scenario in enumerate(manifest.scenarios):
        prefix = f"scenario_{index + 1}"
        previous_time = None
        for name in STEPS:
            step = scenario.steps.get(name)
            path = evidence_file(step.evidence, manifest, root) if step else None
            outcome = step.passed if step and path else None
            if step:
                if previous_time and step.evidence.observed_at < previous_time:
                    outcome = False
                previous_time = step.evidence.observed_at
                if name in {"before_purchase", "after_refund", "after_replays"}:
                    outcome = bool(outcome and step.status_code == 402 and step.error_code == "entitlement_required")
                if name in {"replay_paid", "paid_after_refund"}:
                    outcome = bool(outcome and step.event_id and step.event_id == scenario.paid_event_id)
                if name == "replay_refund":
                    outcome = bool(outcome and step.event_id and step.event_id == scenario.refund_event_id)
            receipt.check(prefix + "/" + name, outcome, step.evidence if step else None)
        if rows is None:
            receipt.check(prefix + "/database_reconciliation", None)
        else:
            p = next((p for p in rows["purchases"] if p["id"] == scenario.purchase_id), None)
            receipt.check(prefix + "/single_buyer_purchase", sum(
                p["buyer_id"] == scenario.buyer_id for p in rows["purchases"]) == 1)
            amount = 1900 if scenario.package_id == "deal_check_pass" else 2900
            receipt.check(prefix + "/purchase_refunded_and_revoked", bool(p and
                p["buyer_id"] == scenario.buyer_id and p["vehicle_request_id"] == scenario.vehicle_request_id
                and p["package_id"] == scenario.package_id and p["amount_cents"] == amount and p["currency"] == "usd"
                and p["provider"] == "stripe" and p["status"] == "refunded" and p["entitlement_status"] == "revoked"
                and p["paid_at"] and p["refunded_at"] and p["checkout_session_id"] == scenario.checkout_session_id
                and p["payment_intent_id"] == scenario.payment_intent_id))
            for kind, event_id, event_type in (("paid", scenario.paid_event_id, "checkout.session.completed"), ("refund", scenario.refund_event_id, "charge.refunded")):
                matched = [e for e in rows["events"] if e["event_id"] == event_id and e["purchase_id"] == scenario.purchase_id
                           and e["event_type"] == event_type and e["provider"] == "stripe" and e["status"] == "processed"]
                receipt.check(prefix + "/" + kind + "_receipt_unique", len(matched) == 1)
            useful = scenario.steps.get("useful_result")
            audit_id = useful.closing_audit_id if useful else None
            receipt.check(prefix + "/durable_useful_result", bool(audit_id and any(
                a["id"] == audit_id and a["buyer_id"] == scenario.buyer_id and a["vehicle_request_id"] == scenario.vehicle_request_id
                and a["status"].lower() not in {"uploaded", "failed"} for a in rows["audits"])))
            usage = [u for u in rows["usages"] if u["purchase_id"] == scenario.purchase_id]
            receipt.check(prefix + "/scoped_usage", bool(usage) and all(u["buyer_id"] == scenario.buyer_id and u["vehicle_request_id"] == scenario.vehicle_request_id for u in usage)
                          and any(u["capability"] == "document_scan" and u["units"] > 0
                                  and u["resource_type"] == "closing_audit" and u["resource_id"] == str(audit_id) for u in usage))
        if not key or not all((scenario.paid_event_id, scenario.refund_event_id, scenario.checkout_session_id, scenario.payment_intent_id)):
            receipt.check(prefix + "/stripe_provider", None)
            continue
        headers = {"Authorization": "Bearer " + key, "Stripe-Version": "2026-02-25.clover"}
        for kind, event_id in (("paid", scenario.paid_event_id), ("refund", scenario.refund_event_id)):
            event = await get_json(client, "https://api.stripe.com/v1/events/" + event_id, headers)
            assert_test_object(event)
            obj = event.get("data", {}).get("object", {})
            amount = 1900 if scenario.package_id == "deal_check_pass" else 2900
            valid = (event.get("id") == event_id and event.get("livemode") is False and obj.get("livemode") is False
                     and obj.get("currency") == "usd" and obj.get("payment_intent") == scenario.payment_intent_id)
            if kind == "paid":
                valid = valid and event.get("type") == "checkout.session.completed" and obj.get("id") == scenario.checkout_session_id and obj.get("amount_total") == amount and obj.get("payment_status") == "paid" and obj.get("client_reference_id") == str(scenario.purchase_id)
            else:
                valid = valid and event.get("type") == "charge.refunded" and obj.get("amount") == amount and obj.get("amount_refunded") == amount and obj.get("refunded") is True
            receipt.check(prefix + "/stripe_" + kind, bool(valid))


async def run(phase: str, manifest: Manifest, root: Path):
    receipt = Receipt(phase, manifest)
    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=False, trust_env=False) as client:
            await preflight(manifest, root, receipt, client)
            # Missing/failed configuration cannot authorize downstream reads.
            if receipt.finish()["status"] != "passed":
                if phase != "preflight":
                    receipt.check("downstream_preflight_required", None)
                return receipt.finish()
            rows = await audit(manifest, receipt) if phase in {"audit", "verify"} else None
            if phase == "verify":
                await verify(manifest, root, receipt, rows, client)
    except Refused as exc:
        receipt.check(str(exc), False)
    except Exception:
        # DB/HTTP errors can include DSNs, headers or customer data.
        receipt.check("access_or_evidence_unavailable", None)
    return receipt.finish()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("preflight", "audit", "verify"))
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args(argv)
    # Exclusive creation prevents silently replacing earlier evidence.
    with args.receipt.open("x", encoding="utf-8") as output:
        try:
            manifest = Manifest.model_validate(read_json(args.manifest))
            result = asyncio.run(run(args.phase, manifest, args.manifest.parent))
        except Exception:
            receipt = Receipt(args.phase, None)
            receipt.check("manifest_invalid_or_unavailable", False)
            result = receipt.finish()
        json.dump(result, output, indent=2)
        output.write("\n")
    print(json.dumps({k: result[k] for k in ("receipt_id", "status", "counts")}))
    return 0 if result["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
