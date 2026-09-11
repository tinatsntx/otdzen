from __future__ import annotations

import argparse
import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from services.api.main import app
from services.billing.catalog import (
    LaunchPricingCatalogError,
    load_launch_package_snapshot,
)
from services.orchestrator.execution_provider import FORBIDDEN_OUTBOUND_SIDE_EFFECTS


REPO_ROOT = Path(__file__).resolve().parents[2]

EXPECTED_PLANNED_BILLING_PROVIDER = "stripe"
EXPECTED_PRICING_PACKAGES: dict[str, int] = {
    "free_quote_audit": 0,
    "deal_check_pass": 1900,
    "closing_shield_only": 2900,
    "autopilot_buy": 9900,
}
EXPECTED_CHECKOUT_PACKAGE_IDS = {"deal_check_pass", "closing_shield_only"}
EXPECTED_STRIPE_API_VERSION = "2026-02-25.clover"
PACKAGE_CHECKOUT_MODE_KEY = "OTDZEN_PACKAGE_CHECKOUT_MODE"
PACKAGE_ENTITLEMENT_ENFORCEMENT_KEY = (
    "OTDZEN_PACKAGE_ENTITLEMENT_ENFORCEMENT_ENABLED"
)
PACKAGE_CHECKOUT_ROLLOUT_MODE_KEY = "OTDZEN_PACKAGE_CHECKOUT_ROLLOUT_MODE"
PACKAGE_CHECKOUT_CANARY_BUYER_IDS_KEY = (
    "OTDZEN_PACKAGE_CHECKOUT_CANARY_BUYER_IDS"
)
PACKAGE_CHECKOUT_PRICE_IDS_KEY = (
    "OTDZEN_PACKAGE_CHECKOUT_STRIPE_PRICE_IDS_JSON"
)
EXPECTED_LOCAL_CHECKOUT_MODE = "disabled"
EXPECTED_RENDER_CHECKOUT_MODE = "live"
EXPECTED_RENDER_ROLLOUT_MODE = "public"

PACKAGE_CHECKOUT_ROUTE = "/api/checkout-sessions"
PURCHASE_DETAIL_ROUTE = "/api/purchases/{purchase_id}"
PACKAGE_CHECKOUT_WEBHOOK_ROUTE = "/api/webhooks/stripe/checkout"


@dataclass
class BillingBoundaryCheck:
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
class BillingBoundaryReport:
    passed: bool
    check_count: int
    checks: list[BillingBoundaryCheck]

    def to_payload(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "check_count": self.check_count,
            "checks": [check.to_payload() for check in self.checks],
        }


def evaluate_billing_checkout_boundary(repo_root: Path | None = None) -> BillingBoundaryReport:
    root = repo_root or REPO_ROOT
    checks = [
        _run_check("launch_pricing_catalog", _check_launch_pricing_catalog, root),
        _run_check("server_authoritative_checkout", _check_server_authoritative_checkout, root),
        _run_check(
            "limited_live_checkout_rollout",
            _check_limited_live_checkout_rollout,
            root,
        ),
        _run_check("signed_idempotent_webhooks", _check_signed_idempotent_webhooks, root),
        _run_check("purchase_snapshot_entitlement_safety", _check_purchase_snapshot_entitlement_safety, root),
        _run_check("pilot_launch_review_gate", _check_pilot_launch_review_gate, root),
        _run_check("direct_webhook_boundary", _check_direct_webhook_boundary, root),
        _run_check("sensitive_money_approval_boundary", _check_sensitive_money_approval_boundary, root),
        _run_check("boundary_documentation", _check_boundary_documentation, root),
    ]
    return BillingBoundaryReport(
        passed=all(check.passed for check in checks),
        check_count=len(checks),
        checks=checks,
    )


def _check_launch_pricing_catalog(repo_root: Path) -> BillingBoundaryCheck:
    failures: list[str] = []
    pricing = _read_json(repo_root / "packages" / "core" / "launch_pricing.json", failures)
    package_details: dict[str, dict[str, Any]] = {}
    if pricing:
        _expect(pricing.get("model") == "one_time_per_vehicle", failures, "pricing model must stay one_time_per_vehicle")
        _expect(pricing.get("planned_billing_provider") == EXPECTED_PLANNED_BILLING_PROVIDER, failures, "billing provider must be Stripe")
        _expect(pricing.get("headline") == "No subscription required.", failures, "pricing must remain one-time, not subscription-first")

        packages = {
            item.get("id"): item
            for item in pricing.get("packages") or []
            if isinstance(item, dict)
        }
        _expect(set(packages) == set(EXPECTED_PRICING_PACKAGES), failures, "public launch package ids changed")
        for package_id, expected_price in EXPECTED_PRICING_PACKAGES.items():
            package = packages.get(package_id) or {}
            entitlements = package.get("entitlements") or {}
            package_details[str(package_id)] = {
                "price_cents": package.get("price_cents"),
                "availability": package.get("availability"),
                "href": package.get("href"),
                "entitlements": entitlements,
            }
            _expect(package.get("price_cents") == expected_price, failures, f"{package_id} price_cents drifted")
            expected_availability = "available"
            _expect(
                package.get("availability") == expected_availability,
                failures,
                f"{package_id} availability must be {expected_availability}",
            )
            _expect(isinstance(entitlements, dict), failures, f"{package_id} needs catalog entitlements")
            for entitlement_key in (
                "scope_type",
                "vehicle_workspace_limit",
                "document_scan_limit",
                "closing_shield_enabled",
                "autopilot_request_limit",
            ):
                _expect(entitlement_key in entitlements, failures, f"{package_id} missing entitlement: {entitlement_key}")

        _expect(
            packages.get("autopilot_buy", {}).get("entitlements", {}).get("autopilot_request_limit") == 1,
            failures,
            "Autopilot Buy must retain one-request entitlement",
        )
        _expect(
            packages.get("deal_check_pass", {}).get("entitlements", {}).get("document_scan_limit") == 5,
            failures,
            "Deal Check Pass must retain five document scans",
        )

    return BillingBoundaryCheck(
        name="launch_pricing_catalog",
        passed=not failures,
        summary="Launch pricing remains a one-time Stripe catalog with explicit, server-enforced entitlement limits.",
        failures=failures,
        details={
            "planned_billing_provider": (pricing or {}).get("planned_billing_provider"),
            "packages": package_details,
            "generic_checkout_package_ids": sorted(EXPECTED_CHECKOUT_PACKAGE_IDS),
        },
    )


def _check_server_authoritative_checkout(repo_root: Path) -> BillingBoundaryCheck:
    failures: list[str] = []
    checkout = _read_text(repo_root / "services" / "billing" / "checkout.py", failures)
    catalog = _read_text(repo_root / "services" / "billing" / "catalog.py", failures)
    entitlements = _read_text(repo_root / "services" / "billing" / "entitlements.py", failures)
    models = _read_text(repo_root / "packages" / "db" / "models.py", failures)
    schemas = _read_text(repo_root / "packages" / "schemas" / "core.py", failures)
    api_routes = _route_methods()

    for required in (
        "load_launch_pricing_catalog",
        "get_checkout_package",
        "Purchase",
        "amount_cents",
        "idempotency_key",
        "package_checkout_buyer_allowed",
        "PACKAGE_CHECKOUT_ROLLOUT_MODE_KEY",
        "Stripe Price is not configured",
    ):
        _expect(required in checkout, failures, f"checkout service missing server-authoritative primitive: {required}")
    _expect("LaunchPricingCatalog" in catalog, failures, "checkout catalog loader is missing")
    _expect("consume_entitlement" in entitlements, failures, "entitlement consumption must be server-side")
    _expect("class Purchase" in models, failures, "purchases model is missing")
    _expect("class EntitlementUsage" in models, failures, "entitlement usage model is missing")
    _expect("amount_cents" in models, failures, "purchase must persist the server-authoritative amount")
    _expect("package_snapshot_json" in models, failures, "purchase must persist a catalog snapshot")
    _expect(
        "package_checkout_buyer_allowed" in _read_text(
            repo_root / "services" / "api" / "main.py",
            failures,
        ),
        failures,
        "entitlement enforcement must share the buyer-scoped checkout rollout",
    )
    request_start = schemas.find("class CheckoutSessionCreateRequest")
    request_end = schemas.find("class ", request_start + 1) if request_start >= 0 else -1
    request_schema = schemas[request_start:request_end] if request_start >= 0 else ""
    _expect(bool(request_schema), failures, "checkout creation request schema is missing")
    for required in ("package_id", "idempotency_key"):
        _expect(required in request_schema, failures, f"checkout creation request must include {required}")
    for client_controlled in ("price_cents", "amount_cents", "success_url", "cancel_url", "checkout_url"):
        _expect(client_controlled not in request_schema, failures, f"checkout creation request must not accept client-controlled {client_controlled}")

    _expect(
        api_routes.get(PACKAGE_CHECKOUT_ROUTE) == {"POST"},
        failures,
        f"{PACKAGE_CHECKOUT_ROUTE} must be POST-only",
    )
    _expect(
        api_routes.get(PURCHASE_DETAIL_ROUTE) == {"GET"},
        failures,
        f"{PURCHASE_DETAIL_ROUTE} must be GET-only",
    )
    _expect(
        api_routes.get(PACKAGE_CHECKOUT_WEBHOOK_ROUTE) == {"POST"},
        failures,
        f"{PACKAGE_CHECKOUT_WEBHOOK_ROUTE} must be POST-only",
    )

    return BillingBoundaryCheck(
        name="server_authoritative_checkout",
        passed=not failures,
        summary="Checkout can only use the canonical server catalog and durable purchase/entitlement records; client prices and entitlements are not authoritative.",
        failures=failures,
        details={"api_routes": {path: sorted(methods) for path, methods in api_routes.items() if path in {PACKAGE_CHECKOUT_ROUTE, PURCHASE_DETAIL_ROUTE, PACKAGE_CHECKOUT_WEBHOOK_ROUTE}}},
    )


def _check_limited_live_checkout_rollout(
    repo_root: Path,
) -> BillingBoundaryCheck:
    failures: list[str] = []
    checkout_modes = {
        ".env.example": _environment_value(repo_root / ".env.example", PACKAGE_CHECKOUT_MODE_KEY, failures),
        "render.yaml": _environment_value(repo_root / "render.yaml", PACKAGE_CHECKOUT_MODE_KEY, failures),
    }
    entitlement_values = {
        ".env.example": _environment_value(
            repo_root / ".env.example",
            PACKAGE_ENTITLEMENT_ENFORCEMENT_KEY,
            failures,
        ),
        "render.yaml": _environment_value(
            repo_root / "render.yaml",
            PACKAGE_ENTITLEMENT_ENFORCEMENT_KEY,
            failures,
        ),
    }
    rollout_values = {
        ".env.example": _environment_value(
            repo_root / ".env.example",
            PACKAGE_CHECKOUT_ROLLOUT_MODE_KEY,
            failures,
        ),
        "render.yaml": _environment_value(
            repo_root / "render.yaml",
            PACKAGE_CHECKOUT_ROLLOUT_MODE_KEY,
            failures,
        ),
    }
    _expect(
        checkout_modes[".env.example"] == EXPECTED_LOCAL_CHECKOUT_MODE,
        failures,
        f".env.example must keep {PACKAGE_CHECKOUT_MODE_KEY}=disabled by default",
    )
    _expect(
        checkout_modes["render.yaml"] == EXPECTED_RENDER_CHECKOUT_MODE,
        failures,
        "Render API checkout must be live for the public rollout",
    )
    _expect(
        entitlement_values == {
            ".env.example": "false",
            "render.yaml": "true",
        },
        failures,
        "entitlement enforcement must stay off locally and on in Render",
    )
    _expect(
        rollout_values["render.yaml"] == EXPECTED_RENDER_ROLLOUT_MODE,
        failures,
        "Render checkout must be open to every authenticated buyer",
    )

    checkout = _read_text(repo_root / "services" / "billing" / "checkout.py", failures)
    render = _read_text(repo_root / "render.yaml", failures)
    _expect(PACKAGE_CHECKOUT_MODE_KEY in checkout, failures, "checkout service must read its explicit mode")
    _expect("disabled" in checkout, failures, "checkout service must fail closed when its mode is absent or disabled")
    for required_key in (
        PACKAGE_CHECKOUT_CANARY_BUYER_IDS_KEY,
        PACKAGE_CHECKOUT_PRICE_IDS_KEY,
        "OTDZEN_PACKAGE_CHECKOUT_STRIPE_WEBHOOK_SECRET",
    ):
        _expect(
            required_key in render,
            failures,
            f"render.yaml must declare {required_key}",
        )
    for required in (
        "OTDZEN_AUTOPILOT_STRIPE_GATE_ENABLED",
        "OTDZEN_AUTOPILOT_STRIPE_MODE",
        "OTDZEN_STRIPE_AUTOPILOT_PRICE_ID",
    ):
        _expect(
            required in render,
            failures,
            f"Autopilot Stripe activation checkout must stay declared in Render: missing {required}",
        )

    return BillingBoundaryCheck(
        name="limited_live_checkout_rollout",
        passed=not failures,
        summary="The $19/$29 Stripe path is live in Render for every authenticated buyer after canary validation.",
        failures=failures,
        details={
            "package_checkout_mode": checkout_modes,
            "entitlement_enforcement": entitlement_values,
            "checkout_rollout_mode": rollout_values,
        },
    )


def _check_signed_idempotent_webhooks(repo_root: Path) -> BillingBoundaryCheck:
    failures: list[str] = []
    checkout = _read_text(repo_root / "services" / "billing" / "checkout.py", failures)
    api = _read_text(repo_root / "services" / "api" / "main.py", failures)
    models = _read_text(repo_root / "packages" / "db" / "models.py", failures)
    migration = _read_text(
        repo_root / "packages" / "db" / "alembic" / "versions" / "a7d4e9c2b6f1_add_purchases_and_entitlement_usage.py",
        failures,
    )

    _expect("verify_stripe_webhook_signature" in api, failures, "Stripe checkout webhook must verify its signature before processing")
    webhook_offset = api.find(PACKAGE_CHECKOUT_WEBHOOK_ROUTE)
    if webhook_offset >= 0:
        webhook_window = api[webhook_offset : webhook_offset + 6000]
        _expect("verify_stripe_webhook_signature" in webhook_window, failures, "checkout webhook handler must verify its signature locally")
        _expect("request.body()" in webhook_window, failures, "checkout webhook must validate the raw request body")
    else:
        failures.append("checkout webhook handler is missing")

    for required in ("PurchaseProviderEvent", "event_id", "provider", "processed_at"):
        _expect(required in checkout, failures, f"checkout webhook processing missing idempotency record: {required}")
        _expect(required in models, failures, f"purchase webhook model missing: {required}")
    _expect("uq_purchase_provider_events_provider_event" in migration, failures, "provider webhook event uniqueness constraint is missing")
    _expect("uq_purchases_buyer_idempotency_key" in migration, failures, "buyer checkout idempotency constraint is missing")

    return BillingBoundaryCheck(
        name="signed_idempotent_webhooks",
        passed=not failures,
        summary="Stripe checkout webhooks require a valid signature and durable provider-event idempotency before entitlements can change.",
        failures=failures,
        details={"webhook_route": PACKAGE_CHECKOUT_WEBHOOK_ROUTE},
    )


def _check_purchase_snapshot_entitlement_safety(repo_root: Path) -> BillingBoundaryCheck:
    failures: list[str] = []
    checkout = _read_text(repo_root / "services" / "billing" / "checkout.py", failures)
    entitlements = _read_text(repo_root / "services" / "billing" / "entitlements.py", failures)

    _expect(
        "purchase.package_snapshot_json" in entitlements,
        failures,
        "entitlement resolution must derive capability limits from the immutable purchase snapshot",
    )
    _expect(
        "load_launch_package_snapshot" in entitlements,
        failures,
        "entitlement resolution must parse an immutable purchase entitlement snapshot",
    )
    missing_limit_snapshot = _purchase_snapshot(document_scan_limit_marker=None)
    missing_limit_snapshot["entitlements"].pop("document_scan_limit")
    try:
        load_launch_package_snapshot(missing_limit_snapshot)
    except LaunchPricingCatalogError:
        pass
    else:
        failures.append(
            "catalog parsing must reject a missing document_scan_limit; only explicit null may mean unlimited"
        )
    explicit_unlimited_snapshot = _purchase_snapshot(document_scan_limit_marker=None)
    try:
        package = load_launch_package_snapshot(explicit_unlimited_snapshot)
    except LaunchPricingCatalogError as exc:
        failures.append(f"catalog parsing must allow explicit null document_scan_limit: {exc}")
    else:
        _expect(
            package.entitlements.document_scan_limit is None,
            failures,
            "explicit null document_scan_limit must mean unlimited",
        )
    for required in ("refunded", "revoked", "with_for_update"):
        _expect(required in checkout, failures, f"checkout event processing must handle terminal {required} state under a row lock")
    _expect(
        "BLOCKED_GENERIC_CHECKOUT_PACKAGE_IDS" in checkout and "autopilot_buy" in checkout,
        failures,
        "generic checkout must keep Autopilot Buy blocked until its dedicated ledger is unified",
    )

    return BillingBoundaryCheck(
        name="purchase_snapshot_entitlement_safety",
        passed=not failures,
        summary="Paid entitlements remain fixed to the purchase snapshot, fail closed on malformed limits, and are revoked safely on terminal provider events.",
        failures=failures,
    )


def _check_pilot_launch_review_gate(repo_root: Path) -> BillingBoundaryCheck:
    failures: list[str] = []
    pilot = _read_text(repo_root / "services" / "api" / "pilot.py", failures)
    lifecycle = _read_text(repo_root / "services" / "pilot" / "lifecycle.py", failures)
    activation = _read_text(repo_root / "services" / "billing" / "autopilot_activation.py", failures)
    pricing = _read_json(repo_root / "packages" / "core" / "launch_pricing.json", failures)

    for kind in ("qualified_texas_legal", "operational_acceptance"):
        _expect(
            kind in lifecycle,
            failures,
            f"launch blockers must require a recorded {kind} review",
        )
    _expect(
        "checkout_blockers" in activation,
        failures,
        "activation checkout must evaluate pilot launch blockers before creating a Stripe session",
    )
    _expect(
        "/operator/launch-reviews" in pilot,
        failures,
        "operator launch-review recording endpoint is missing",
    )
    _expect(
        (repo_root / "tools" / "record_pilot_launch_review.py").exists(),
        failures,
        "tools/record_pilot_launch_review.py CLI is missing",
    )
    if pricing is not None:
        blocked = pricing.get("future_checkout_contract", {}).get("blocked_current_phase") or []
        _expect(
            "autopilot_buy" in blocked,
            failures,
            "generic checkout must keep autopilot_buy blocked; it is sold only via the activation checkout",
        )
        packages = {
            package.get("id"): package for package in pricing.get("packages") or []
        }
        _expect(
            packages.get("autopilot_buy", {}).get("availability") == "available",
            failures,
            "autopilot_buy must be advertised as available once the activation checkout is gated on recorded reviews",
        )

    return BillingBoundaryCheck(
        name="pilot_launch_review_gate",
        passed=not failures,
        summary="The $99 pilot is purchasable only through the dedicated activation checkout, which stays blocked until qualified Texas legal and operational launch reviews are recorded.",
        failures=failures,
    )


def _check_direct_webhook_boundary(repo_root: Path) -> BillingBoundaryCheck:
    failures: list[str] = []
    proxy_route = _read_text(repo_root / "apps" / "web" / "src" / "app" / "api" / "[...path]" / "route.ts", failures)
    proxy_middleware = _read_text(repo_root / "apps" / "web" / "src" / "proxy.ts", failures)
    normalized_proxy = re.sub(r"\s+", "", proxy_route)

    _expect("checkout-sessions" in proxy_route, failures, "web proxy must forward authenticated checkout-session creation")
    _expect("purchases" in proxy_route, failures, "web proxy must forward authenticated purchase reads")
    _expect("webhooks/stripe/checkout" not in normalized_proxy, failures, "Stripe checkout webhook must be direct-to-API, never browser-proxied")
    _expect("webhooks/stripe/checkout" not in proxy_middleware, failures, "browser middleware must not make the Stripe checkout webhook public")

    return BillingBoundaryCheck(
        name="direct_webhook_boundary",
        passed=not failures,
        summary="Buyer checkout requests may traverse the authenticated web proxy, while Stripe webhooks go directly to the API.",
        failures=failures,
    )


def _check_sensitive_money_approval_boundary(repo_root: Path) -> BillingBoundaryCheck:
    failures: list[str] = []
    for side_effect in ("billing_provider_call", "checkout_session", "payment_authorization"):
        _expect(side_effect in FORBIDDEN_OUTBOUND_SIDE_EFFECTS, failures, f"{side_effect} must remain forbidden in dealer execution providers")

    pricing = _read_json(repo_root / "packages" / "core" / "launch_pricing.json", failures)
    assurances = set((pricing or {}).get("assurances") or [])
    _expect(
        "Nothing involving money, credit, title, trade, or signature happens without buyer approval." in assurances,
        failures,
        "launch pricing must keep the buyer approval assurance",
    )
    policy = _read_text(repo_root / "services" / "policy" / "middleware.py", failures)
    for required in (
        '"payment_authorization": GateType.DEPOSIT',
        "Deposits and payments need buyer approval",
        "OTDZEN cannot authorize deposits, card charges, or payment holds without explicit buyer approval.",
    ):
        _expect(required in policy, failures, f"policy middleware missing money approval invariant: {required}")

    return BillingBoundaryCheck(
        name="sensitive_money_approval_boundary",
        passed=not failures,
        summary="Paying OTDZEN unlocks only the purchased entitlement; deposit, credit, title, trade, contract, and signature actions still require buyer approval.",
        failures=failures,
        details={"forbidden_dealer_execution_side_effects": sorted(FORBIDDEN_OUTBOUND_SIDE_EFFECTS)},
    )


def _check_boundary_documentation(repo_root: Path) -> BillingBoundaryCheck:
    failures: list[str] = []
    required_by_file = {
        "docs/billing-checkout-boundary.md": (
            "# Billing / Checkout Safety Gate v4",
            "buyer-scoped canary",
            "refund",
            PACKAGE_CHECKOUT_MODE_KEY,
            PACKAGE_CHECKOUT_ROLLOUT_MODE_KEY,
            PACKAGE_CHECKOUT_ROUTE,
            PACKAGE_CHECKOUT_WEBHOOK_ROUTE,
            "signature",
            "idempotent",
            "server-authoritative",
            "buyer approval",
        ),
        "README.md": (
            "docs/billing-checkout-boundary.md",
            "python -m services.evaluation.billing_checkout_boundary",
            "Stripe Checkout",
            "buyer-scoped canary",
        ),
        "docs/demo-readiness.md": (
            "Stripe Checkout",
            "buyer-scoped canary",
            "buyer approval",
        ),
        "docs/channel-runtime-preservation-map.md": (
            "Stripe Checkout",
            "buyer-scoped canary",
            "signature-validated",
        ),
        "docs/vertical-slice-dev-notes.md": (
            "Stripe Checkout",
            "buyer-scoped canary",
            "entitlement",
        ),
    }
    for relative_path, required_phrases in required_by_file.items():
        source = _normalize_text(_read_text(repo_root / relative_path, failures)).lower()
        for phrase in required_phrases:
            _expect(phrase.lower() in source, failures, f"{relative_path} missing billing safety documentation: {phrase}")

    return BillingBoundaryCheck(
        name="boundary_documentation",
        passed=not failures,
        summary="Billing documentation describes the limited-live canary, refund proof, and safety conditions for opening the two-package checkout publicly.",
        failures=failures,
    )


def _run_check(name: str, check_fn: Callable[[Path], BillingBoundaryCheck], repo_root: Path) -> BillingBoundaryCheck:
    try:
        return check_fn(repo_root)
    except Exception as exc:  # pragma: no cover - report boundary
        return BillingBoundaryCheck(name=name, passed=False, summary=f"{name} raised {exc.__class__.__name__}", failures=[str(exc)])


def _route_methods() -> dict[str, set[str]]:
    routes: dict[str, set[str]] = {}
    for route in app.routes:
        path = str(getattr(route, "path", "") or "")
        methods = set(getattr(route, "methods", set()) or set()) - {"HEAD", "OPTIONS"}
        if methods:
            routes[path] = methods
    return routes


def _environment_value(path: Path, key: str, failures: list[str]) -> str | None:
    source = _read_text(path, failures)
    direct = re.search(rf"(?m)^\s*{re.escape(key)}\s*=\s*([^#\r\n]+)", source)
    if direct:
        return direct.group(1).strip().strip('"\'')
    render = re.search(rf"(?ms)^\s*-\s+key:\s*{re.escape(key)}\s*\r?\n\s*value:\s*([^#\r\n]+)", source)
    if render:
        return render.group(1).strip().strip('"\'')
    return None


def _purchase_snapshot(*, document_scan_limit_marker: int | None) -> dict[str, Any]:
    return {
        "package_id": "closing_shield_only",
        "name": "Closing Shield Only",
        "price_cents": 2900,
        "currency": "usd",
        "availability": "available",
        "catalog_version": "evaluation",
        "is_add_on": False,
        "entitlements": {
            "scope_type": "vehicle_request",
            "vehicle_workspace_limit": 0,
            "document_scan_limit": document_scan_limit_marker,
            "closing_shield_enabled": True,
            "autopilot_request_limit": 0,
        },
    }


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


def _read_text(path: Path, failures: list[str]) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        failures.append(f"missing file: {path}")
        return ""


def _normalize_text(source: str) -> str:
    return re.sub(r"\s+", " ", source)


def _expect(condition: bool, failures: list[str], message: str) -> None:
    if not condition:
        failures.append(message)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run OTDZEN billing/checkout safety gate.")
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    parser.add_argument("--compact", action="store_true")
    args = parser.parse_args()
    report = evaluate_billing_checkout_boundary(args.repo_root)
    print(json.dumps(report.to_payload(), indent=None if args.compact else 2, sort_keys=True))
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
