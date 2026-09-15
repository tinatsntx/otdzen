import asyncio
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import ssl

import httpx
import pytest
import yaml
from pydantic import ValidationError

from services.evaluation import checkout_acceptance as acceptance


def manifest_data():
    return {
        "environment": "acceptance", "expected_sha": "a" * 40,
        "api_url": acceptance.API_URL, "web_url": acceptance.WEB_URL,
        "database_host": "dpg-synthetic-a.oregon-postgres.render.com",
        "database_name": "otdzen_acceptance",
        "scenarios": [
            {"scenario_id": f"scenario-{index}", "session_id": f"browser-{index}",
             "package_id": package, "viewport": viewport,
             "width": 1440 if viewport == "desktop" else 390,
             "height": 900 if viewport == "desktop" else 844,
             "mobile_emulation": viewport == "mobile"}
            for index, (package, viewport) in enumerate(
                (p, v) for p in ("deal_check_pass", "closing_shield_only") for v in ("desktop", "mobile"))
        ],
    }


def write_evidence(root, name, value):
    data = json.dumps(value).encode()
    (root / name).write_bytes(data)
    return {"path": name, "sha256": hashlib.sha256(data).hexdigest(),
            "observed_at": datetime.now(timezone.utc).isoformat(), "commit": "a" * 40}


@pytest.mark.parametrize("field,value", [
    ("environment", "production"), ("api_url", "https://api.otdzen.app"),
    ("web_url", "https://otdzen.app"), ("api_url", "https://otdzen-acceptance-api.onrender.com.evil.test"),
    ("database_name", "otdzen"), ("database_host", acceptance.PRODUCTION_DB),
    ("database_host", acceptance.PRODUCTION_DB + ".oregon-postgres.render.com"),
    ("stripe_secret_key", "sk_live_DO_NOT_ECHO"),
])
def test_rejects_production_targets_and_manifest_credentials(field, value):
    data = manifest_data()
    data[field] = value
    with pytest.raises(ValidationError):
        acceptance.Manifest.model_validate(data)


def test_requires_four_independent_buyers_and_mobile_emulation():
    data = manifest_data()
    data["scenarios"][0]["buyer_id"] = data["scenarios"][1]["buyer_id"] = 1
    with pytest.raises(ValidationError):
        acceptance.Manifest.model_validate(data)
    data = manifest_data()
    data["scenarios"][1]["mobile_emulation"] = False
    with pytest.raises(ValidationError):
        acceptance.Manifest.model_validate(data)


@pytest.mark.parametrize("payload", [{"livemode": True}, {"livemode": "false"}, {"data": [{"livemode": True}]}])
def test_rejects_nested_live_stripe_objects(payload):
    with pytest.raises(acceptance.Refused):
        acceptance.assert_test_object(payload)


def test_tls_and_database_target_cannot_be_weakened(monkeypatch):
    manifest = acceptance.Manifest.model_validate(manifest_data())
    base = "postgresql://synthetic:private-password@" + manifest.database_host + "/otdzen_acceptance"
    monkeypatch.setenv("OTDZEN_ACCEPTANCE_DATABASE_URL", base)
    args = acceptance.database_connection_args(manifest)
    assert args["ssl"].verify_mode == ssl.CERT_REQUIRED
    assert args["ssl"].check_hostname
    assert args["server_settings"]["default_transaction_read_only"] == "on"
    assert int(args["server_settings"]["statement_timeout"]) <= 5000
    for url in (base + "?sslmode=disable", base.replace("otdzen_acceptance", "otdzen"), base.replace(manifest.database_host, "localhost")):
        monkeypatch.setenv("OTDZEN_ACCEPTANCE_DATABASE_URL", url)
        with pytest.raises(acceptance.Refused):
            acceptance.database_connection_args(manifest)


def test_missing_evidence_cannot_pass_or_trigger_database_reads(tmp_path, monkeypatch):
    manifest = acceptance.Manifest.model_validate(manifest_data())

    async def health(*args, **kwargs):
        return {"status": "ok", "database": "ok", "git_sha": manifest.expected_sha}

    async def forbidden(*args, **kwargs):
        pytest.fail("Database must not be touched when preflight is incomplete")

    monkeypatch.setattr(acceptance, "get_json", health)
    monkeypatch.setattr(acceptance, "audit", forbidden)
    result = asyncio.run(acceptance.run("verify", manifest, tmp_path))
    assert result["status"] == "unverified"
    assert result["counts"]["unverified"] > 0


def test_exception_and_invalid_manifest_redaction(tmp_path, monkeypatch, capsys):
    secret = "sk_live_DO_NOT_ECHO_customer@example.test"
    manifest = acceptance.Manifest.model_validate(manifest_data())

    async def broken(*args, **kwargs):
        raise RuntimeError(secret)

    monkeypatch.setattr(acceptance, "get_json", broken)
    result = asyncio.run(acceptance.run("preflight", manifest, tmp_path))
    assert secret not in json.dumps(result)
    assert result["status"] == "unverified"
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps({**manifest_data(), "secret": secret}))
    output = tmp_path / "receipt.json"
    assert acceptance.main(["verify", "--manifest", str(path), "--receipt", str(output)]) == 1
    assert secret not in output.read_text() + capsys.readouterr().out
    with pytest.raises(FileExistsError):
        acceptance.main(["verify", "--manifest", str(path), "--receipt", str(output)])


def test_evidence_digest_and_provenance_fail_closed(tmp_path):
    manifest = acceptance.Manifest.model_validate(manifest_data())
    ref = write_evidence(tmp_path, "proof.json", {"synthetic": True})
    evidence = acceptance.Evidence.model_validate(ref)
    assert acceptance.evidence_file(evidence, manifest, tmp_path)
    (tmp_path / "proof.json").write_text("changed")
    with pytest.raises(acceptance.Refused, match="digest"):
        acceptance.evidence_file(evidence, manifest, tmp_path)
    with pytest.raises(acceptance.Refused, match="provenance"):
        acceptance.evidence_file(evidence.model_copy(update={"commit": "b" * 40}), manifest, tmp_path)
    with pytest.raises(acceptance.Refused):
        acceptance.evidence_file(evidence.model_copy(update={"path": "../outside.json"}), manifest, tmp_path)


def test_http_reader_is_get_only_and_never_follows_redirects():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(302, headers={"Location": "https://api.otdzen.app"})

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler), follow_redirects=False) as client:
            with pytest.raises(acceptance.Refused):
                await acceptance.get_json(client, acceptance.API_URL + "/health")

    asyncio.run(scenario())
    assert len(calls) == 1 and calls[0].method == "GET"


def test_blueprint_disables_outreach_and_uses_separate_database():
    from pathlib import Path
    blueprint = yaml.safe_load(Path("render.acceptance.yaml").read_text())
    assert len(blueprint["services"]) == 2
    api, web = blueprint["services"]
    env = {e["key"]: e.get("value") for e in api["envVars"]}
    assert all(env[k] == v for k, v in acceptance.CONTROLS.items())
    assert all(s["autoDeploy"] is False and s["plan"] == "starter" for s in (api, web))
    assert "--require-hashes" in api["buildCommand"]
    assert api["preDeployCommand"] == "alembic upgrade head"
    assert "alembic" not in api["startCommand"]
    assert blueprint["databases"][0]["databaseName"] == "otdzen_acceptance"
    assert blueprint["databases"][0]["ipAllowList"] == []


def test_complete_reconciliation_requires_provider_records_usage_and_browser_proof(tmp_path, monkeypatch):
    data = manifest_data()
    proof = write_evidence(tmp_path, "synthetic-browser-proof.json", {"fixture": True})
    rows = {"purchases": [], "events": [], "usages": [], "audits": []}
    provider_events = {}
    for index, scenario in enumerate(data["scenarios"], 1):
        scenario.update(buyer_id=index, vehicle_request_id=index, purchase_id=index,
                        checkout_session_id=f"cs_test_{index}", payment_intent_id=f"pi_{index}",
                        paid_event_id=f"evt_paid{index}", refund_event_id=f"evt_refund{index}")
        amount = 1900 if scenario["package_id"] == "deal_check_pass" else 2900
        scenario["steps"] = {name: {"evidence": proof, "passed": True} for name in acceptance.STEPS}
        for name in ("before_purchase", "after_refund", "after_replays"):
            scenario["steps"][name].update(status_code=402, error_code="entitlement_required")
        for name in ("replay_paid", "paid_after_refund"):
            scenario["steps"][name]["event_id"] = scenario["paid_event_id"]
        scenario["steps"]["replay_refund"]["event_id"] = scenario["refund_event_id"]
        scenario["steps"]["useful_result"]["closing_audit_id"] = index
        rows["purchases"].append({"id": index, "buyer_id": index, "vehicle_request_id": index,
            "package_id": scenario["package_id"], "amount_cents": amount, "currency": "usd",
            "provider": "stripe", "status": "refunded", "entitlement_status": "revoked",
            "paid_at": acceptance.now(), "refunded_at": acceptance.now(),
            "checkout_session_id": scenario["checkout_session_id"], "payment_intent_id": scenario["payment_intent_id"]})
        rows["audits"].append({"id": index, "buyer_id": index, "vehicle_request_id": index, "status": "CLEAR"})
        rows["usages"].append({"id": index, "buyer_id": index, "vehicle_request_id": index, "purchase_id": index,
            "resource_type": "closing_audit", "resource_id": str(index), "capability": "document_scan", "units": 1})
        for kind, event_type in (("paid", "checkout.session.completed"), ("refund", "charge.refunded")):
            event_id = scenario[kind + "_event_id"]
            rows["events"].append({"id": len(rows["events"]) + 1, "purchase_id": index, "event_id": event_id,
                                   "event_type": event_type, "provider": "stripe", "status": "processed"})
            provider_events[event_id] = {"id": event_id, "type": event_type, "livemode": False, "data": {"object": {
                "livemode": False, "currency": "usd", "payment_intent": f"pi_{index}",
                "id": f"cs_test_{index}" if kind == "paid" else f"ch_{index}", "amount_total": amount,
                "payment_status": "paid", "client_reference_id": str(index), "amount": amount,
                "amount_refunded": amount, "refunded": True}}}
    manifest = acceptance.Manifest.model_validate(data)
    monkeypatch.setenv("OTDZEN_ACCEPTANCE_STRIPE_SECRET_KEY", "rk_test_syntheticonly")
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json=provider_events[request.url.path.split("/")[-1]])

    async def run(current_rows):
        receipt = acceptance.Receipt("verify", manifest)
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            await acceptance.verify(manifest, tmp_path, receipt, current_rows, client)
        return receipt.finish()

    assert asyncio.run(run(rows))["status"] == "passed"
    assert len(calls) == 8 and all(r.method == "GET" and r.url.host == "api.stripe.com" for r in calls)
    broken = deepcopy(rows)
    broken["usages"][0]["buyer_id"] = 2
    assert asyncio.run(run(broken))["status"] == "failed"
    broken = deepcopy(rows)
    broken["events"].append(broken["events"][0])
    assert asyncio.run(run(broken))["status"] == "failed"
    broken = deepcopy(rows)
    broken["purchases"].append({**broken["purchases"][0], "id": 99, "entitlement_status": "active"})
    assert asyncio.run(run(broken))["status"] == "failed"
    scenario = manifest.scenarios[0]
    scenario.steps.pop("useful_result")
    assert asyncio.run(run(rows))["status"] != "passed"
