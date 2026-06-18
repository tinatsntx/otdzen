from __future__ import annotations

import argparse
import json
import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from services.api.main import app
from services.orchestrator.execution_provider import FORBIDDEN_OUTBOUND_SIDE_EFFECTS


REPO_ROOT = Path(__file__).resolve().parents[2]

EXPECTED_PLANNED_BILLING_PROVIDER = "stripe"
EXPECTED_PRICING_PACKAGES: dict[str, int] = {
    "free_quote_audit": 0,
    "deal_check_pass": 1900,
    "closing_shield_only": 2900,
    "autopilot_buy": 9900,
}
EXPECTED_ADD_ONS: dict[str, int] = {
    "complex_deal_add_on": 4900,
}
EXPECTED_STRIPE_API_VERSION = "2026-02-25.clover"
EXPECTED_FUTURE_CHECKOUT_PACKAGE_IDS = (
    "deal_check_pass",
    "closing_shield_only",
    "autopilot_buy",
    "complex_deal_add_on",
)
EXPECTED_CURRENT_PHASE_CHECKOUT_BLOCKS = (
    "stripe dependency installation",
    "Stripe environment variables",
    "checkout route creation",
    "webhook route creation",
    "checkout session creation",
    "payment intent creation",
    "card collection",
    "payment collection",
    "entitlement enforcement",
)

PACKAGE_MANIFESTS = (
    "package.json",
    "apps/web/package.json",
    "packages/ui/package.json",
)
PYTHON_DEPENDENCY_FILES = ("requirements.txt",)
CURRENT_PHASE_BLOCKED_DEPENDENCY_NAMES = {
    "@paypal/react-paypal-js",
    "@paypal/paypal-js",
    "@square/web-sdk",
    "@square/web-payments-sdk",
    "@stripe/react-stripe-js",
    "@stripe/stripe-js",
    "braintree",
    "paypal",
    "paypalrestsdk",
    "square",
    "stripe",
}
CURRENT_PHASE_BLOCKED_LOCK_MARKERS = (
    "@paypal/",
    "@square/",
    "@stripe/",
    "braintree@",
    "paypal@",
    "paypalrestsdk",
    "square@",
    "stripe@",
)
CURRENT_PHASE_BLOCKED_ENV_MARKERS = (
    "BRAINTREE_",
    "CHECKOUT_SESSION",
    "OTDZEN_PAYMENT_PROVIDER",
    "PAYMENT_PROVIDER",
    "PAYPAL_",
    "SQUARE_",
    "STRIPE_",
)
APPROVED_AUTOPILOT_STRIPE_ENV_KEYS = {
    "OTDZEN_AUTOPILOT_STRIPE_GATE_ENABLED",
    "OTDZEN_AUTOPILOT_STRIPE_MODE",
    "OTDZEN_STRIPE_API_VERSION",
    "STRIPE_SECRET_KEY",
    "STRIPE_WEBHOOK_SECRET",
    "OTDZEN_STRIPE_SECRET_KEY",
    "OTDZEN_STRIPE_WEBHOOK_SECRET",
    "OTDZEN_STRIPE_AUTOPILOT_PRICE_ID",
    "OTDZEN_STRIPE_IDENTITY_GATE_ENABLED",
    "OTDZEN_STRIPE_IDENTITY_MODE",
    "STRIPE_IDENTITY_VERIFICATION_FLOW_ID",
    "STRIPE_IDENTITY_VERIFICATION_LINK",
    "STRIPE_IDENTITY_WEBHOOK_SECRET",
    "OTDZEN_AUTOPILOT_BETA_AMOUNT_CENTS",
    "OTDZEN_AUTOPILOT_BETA_CURRENCY",
    "OTDZEN_AUTOPILOT_BETA_REFUND_WINDOW_HOURS",
    "OTDZEN_AUTOPILOT_STRIPE_CAPTURE_METHOD",
    "OTDZEN_AUTOPILOT_STRIPE_RETURN_BASE_URL",
    "OTDZEN_AUTOPILOT_LIVE_OUTREACH_ENABLED",
    "OTDZEN_AUTOPILOT_GLOBAL_KILL_SWITCH",
    "OTDZEN_AUTOPILOT_INTERNAL_CANARY_ENABLED",
    "OTDZEN_AUTOPILOT_INTERNAL_CANARY_TARGETS_JSON",
    "OTDZEN_AUTOPILOT_ALLOWED_STATES",
    "OTDZEN_AUTOPILOT_ALLOWED_CHANNELS",
    "OTDZEN_AUTOPILOT_EMAIL_LIVE",
    "OTDZEN_AUTOPILOT_WEBFORM_LIVE",
    "OTDZEN_AUTOPILOT_SMS_LIVE",
    "OTDZEN_AUTOPILOT_CHAT_LIVE",
    "OTDZEN_AUTOPILOT_VOICE_CONTACT_ACQUISITION_LIVE",
}
CURRENT_PHASE_BLOCKED_ROUTE_SEGMENTS = {
    "billing",
    "checkout",
    "checkout-session",
    "checkout-sessions",
    "payment",
    "payment-intent",
    "payment-intents",
    "payments",
    "stripe",
}
APPROVED_AUTOPILOT_STRIPE_API_ROUTES = {
    "/api/vehicle-requests/{request_id}/autopilot-payment-gate",
    "/api/vehicle-requests/{request_id}/autopilot-payment-gate/checkout",
    "/api/identity/verification-session",
    "/api/identity/status",
    "/api/buyer/contact-methods/phone",
    "/api/buyer/sms-consent",
    "/api/webhooks/stripe",
    "/api/webhooks/stripe/identity",
    "/api/webhooks/stripe/autopilot-activation",
    "/api/webhooks/sms",
    "/api/webhooks/sms/status",
    "/api/admin/autopilot-outreach-runs/{run_id}/live-execution/run",
}
APPROVED_AUTOPILOT_STRIPE_RUNTIME_FILES = {
    "apps/web/src/app/api/[...path]/route.ts",
    "apps/web/src/components/AutopilotReadinessPanel.tsx",
    "apps/web/src/components/OperatorAutopilotQueue.tsx",
    "apps/web/src/lib/types.ts",
    "packages/db/alembic/versions/f7a6b5c4d3e2_add_autopilot_activation_payments.py",
    "packages/db/alembic/versions/f0c9d8e7a6b5_add_stripe_identity_and_buyer_sms_gate.py",
    "packages/db/models.py",
    "packages/schemas/core.py",
    "services/api/main.py",
    "services/billing/autopilot_activation.py",
    "services/identity/stripe_identity.py",
    "services/orchestrator/autopilot_live_execution_gate.py",
}
CURRENT_PHASE_BLOCKED_RUNTIME_SIGNATURES: dict[str, re.Pattern[str]] = {
    "stripe_python_import": re.compile(r"(?im)^\s*(?:import\s+stripe|from\s+stripe\s+import)\b"),
    "stripe_node_import": re.compile(
        r"(?im)(?:require\([\"']stripe[\"']\)|new\s+Stripe\s*\(|^\s*import\b.*\bfrom\s+[\"']stripe[\"']|^\s*import\s+[\"']stripe[\"'])"
    ),
    "stripe_checkout_runtime": re.compile(
        r"(?i)(?:stripe\.checkout|checkout\.sessions\.create|createCheckoutSession|CheckoutSession)"
    ),
    "stripe_payment_intent_runtime": re.compile(r"(?i)(?:PaymentIntent|payment_intent|paymentIntents\.create)"),
    "stripe_web_runtime": re.compile(r"(?i)(?:@stripe/stripe-js|loadStripe\s*\(|<Elements\b|PaymentElement\b)"),
    "paypal_runtime": re.compile(r"(?i)(?:@paypal/|paypal\.Buttons|paypalrestsdk)"),
    "braintree_runtime": re.compile(r"(?i)(?:@braintree/|\bbraintree\b)"),
    "square_runtime": re.compile(r"(?i)(?:@square/|SquareClient|squareup\.com)"),
}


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
        _run_check("future_stripe_checkout_contract", _check_future_stripe_checkout_contract, root),
        _run_check("public_pricing_consumers", _check_public_pricing_consumers, root),
        _run_check("public_legal_billing_boundary", _check_public_legal_billing_boundary, root),
        _run_check("current_phase_provider_dependencies", _check_current_phase_provider_dependencies, root),
        _run_check("current_phase_runtime_surface", _check_current_phase_runtime_surface, root),
        _run_check("sensitive_money_approval_boundary", _check_sensitive_money_approval_boundary, root),
        _run_check("boundary_documentation", _check_boundary_documentation, root),
    ]
    return BillingBoundaryReport(
        passed=all(check.passed for check in checks),
        check_count=len(checks),
        checks=checks,
    )


def _check_public_legal_billing_boundary(repo_root: Path) -> BillingBoundaryCheck:
    failures: list[str] = []
    legal_source = _read_text(repo_root / "apps" / "web" / "src" / "lib" / "legal-pages.ts", failures)
    normalized_legal = _normalize_text(legal_source)

    for required in (
        "No general public-package checkout or subscription checkout is currently implemented.",
        "Founding Autopilot Beta may use an approved Stripe activation checkout",
        "billing details you provide only through an explicitly launched checkout or account management interface",
        "If a paid checkout milestone is explicitly approved and launched",
        "If you later purchase paid features through an approved checkout",
    ):
        _expect(required in normalized_legal, failures, f"legal pages missing billing boundary phrase: {required}")

    active_checkout_phrases = (
        "billing details you provide through checkout or account management interfaces",
        "Pricing, billing cadence, and any service-specific terms will be disclosed at checkout, on the order page, or in the product interface at the time of purchase.",
        "By purchasing paid features, you authorize OTDZEN and its payment processors to charge",
    )
    for phrase in active_checkout_phrases:
        _expect(phrase not in normalized_legal, failures, f"legal pages contain active checkout/payment wording: {phrase}")

    return BillingBoundaryCheck(
        name="public_legal_billing_boundary",
        passed=not failures,
        summary="Public legal copy now qualifies checkout/payment terms as future-approved while stating no current in-product checkout collection.",
        failures=failures,
        details={"legal_sources": ["apps/web/src/lib/legal-pages.ts"]},
    )


def _check_future_stripe_checkout_contract(repo_root: Path) -> BillingBoundaryCheck:
    failures: list[str] = []
    pricing = _read_json(repo_root / "packages" / "core" / "launch_pricing.json", failures)
    contract = (pricing or {}).get("future_checkout_contract")
    if not isinstance(contract, dict):
        contract = {}
        failures.append("launch pricing must define future_checkout_contract")

    _expect(contract.get("phase") == "design_gate_only", failures, "future checkout contract must stay design_gate_only")
    _expect(contract.get("provider") == EXPECTED_PLANNED_BILLING_PROVIDER, failures, "future checkout provider must be Stripe")
    _expect(
        contract.get("stripe_api_version") == EXPECTED_STRIPE_API_VERSION,
        failures,
        f"future Stripe API version must be {EXPECTED_STRIPE_API_VERSION}",
    )
    _expect(
        contract.get("recommended_surface") == "checkout_sessions",
        failures,
        "future checkout surface must be Stripe Checkout Sessions",
    )
    _expect(contract.get("mode") == "payment", failures, "future checkout mode must stay one-time payment")
    _expect(
        tuple(contract.get("supported_package_ids") or ()) == EXPECTED_FUTURE_CHECKOUT_PACKAGE_IDS,
        failures,
        "future checkout contract must enumerate the paid launch packages and later add-on",
    )

    current_phase_blocks = set(contract.get("blocked_current_phase") or [])
    for blocked in EXPECTED_CURRENT_PHASE_CHECKOUT_BLOCKS:
        _expect(blocked in current_phase_blocks, failures, f"future checkout contract missing current-phase block: {blocked}")

    approval_invariant = str(contract.get("approval_invariant") or "")
    for required in (
        "No checkout session is created",
        "no payment is collected",
        "no entitlement changes",
        "explicitly approved",
    ):
        _expect(required in approval_invariant, failures, f"future checkout approval invariant missing: {required}")

    return BillingBoundaryCheck(
        name="future_stripe_checkout_contract",
        passed=not failures,
        summary="Stripe is documented as a future Checkout Sessions path while checkout, payment, and entitlement runtime stay blocked.",
        failures=failures,
        details={
            "phase": contract.get("phase"),
            "provider": contract.get("provider"),
            "stripe_api_version": contract.get("stripe_api_version"),
            "recommended_surface": contract.get("recommended_surface"),
            "mode": contract.get("mode"),
            "supported_package_ids": contract.get("supported_package_ids"),
            "blocked_current_phase": sorted(current_phase_blocks),
        },
    )


def _run_check(
    name: str,
    check_fn: Callable[[Path], BillingBoundaryCheck],
    repo_root: Path,
) -> BillingBoundaryCheck:
    try:
        return check_fn(repo_root)
    except Exception as exc:  # pragma: no cover - report boundary
        return BillingBoundaryCheck(
            name=name,
            passed=False,
            summary=f"{name} raised {exc.__class__.__name__}",
            failures=[str(exc)],
        )


def _check_launch_pricing_catalog(repo_root: Path) -> BillingBoundaryCheck:
    failures: list[str] = []
    pricing = _read_json(repo_root / "packages" / "core" / "launch_pricing.json", failures)
    package_details: dict[str, dict[str, Any]] = {}
    add_on_details: dict[str, dict[str, Any]] = {}
    if pricing:
        _expect(pricing.get("model") == "one_time_per_vehicle", failures, "pricing model must stay one_time_per_vehicle")
        _expect(pricing.get("planned_billing_provider") == EXPECTED_PLANNED_BILLING_PROVIDER, failures, "planned billing provider must be Stripe")
        _expect(pricing.get("headline") == "No subscription required.", failures, "pricing headline must keep launch no-subscription copy")
        _expect(pricing.get("subheadline") == "One car, one clear price.", failures, "pricing subheadline drifted")
        compatibility_note = str(pricing.get("compatibility_note") or "")
        for required in ("subscription_tier", "Stripe", "does not add Stripe runtime, checkout, or payment collection"):
            _expect(required in compatibility_note, failures, f"compatibility note missing: {required}")

        assurances = set(pricing.get("assurances") or [])
        _expect("No dealer kickbacks." in assurances, failures, "pricing assurances must keep no-dealer-kickbacks copy")
        _expect("Buyer-paid and dealer-independent." in assurances, failures, "pricing assurances must keep buyer-paid copy")
        _expect(
            "Nothing involving money, credit, title, trade, or signature happens without buyer approval." in assurances,
            failures,
            "pricing assurances must keep sensitive-action approval copy",
        )

        packages = {item.get("id"): item for item in pricing.get("packages") or [] if isinstance(item, dict)}
        package_details = {
            str(package_id): {
                "availability": package.get("availability"),
                "billing_label": package.get("billing_label"),
                "href": package.get("href"),
                "price_cents": package.get("price_cents"),
            }
            for package_id, package in packages.items()
        }
        _expect(set(packages) == set(EXPECTED_PRICING_PACKAGES), failures, "public launch package ids changed")
        for package_id, expected_price in EXPECTED_PRICING_PACKAGES.items():
            package = packages.get(package_id) or {}
            _expect(package.get("price_cents") == expected_price, failures, f"{package_id} price_cents drifted")
            _expect(package.get("availability") == "available", failures, f"{package_id} must remain available")
            billing_label = str(package.get("billing_label") or "").lower()
            href = str(package.get("href") or "").lower()
            for forbidden in ("per month", "/mo", "monthly", "subscription"):
                _expect(forbidden not in billing_label, failures, f"{package_id} billing label became subscription-like: {forbidden}")
            _expect("/checkout" not in href, failures, f"{package_id} href must not route to checkout in this phase")
            _expect("/payments" not in href, failures, f"{package_id} href must not route to payments in this phase")

        add_ons = {item.get("id"): item for item in pricing.get("optional_add_ons") or [] if isinstance(item, dict)}
        add_on_details = {
            str(add_on_id): {
                "availability": add_on.get("availability"),
                "billing_label": add_on.get("billing_label"),
                "href": add_on.get("href"),
                "price_cents": add_on.get("price_cents"),
            }
            for add_on_id, add_on in add_ons.items()
        }
        _expect(set(add_ons) == set(EXPECTED_ADD_ONS), failures, "optional launch add-on ids changed")
        for add_on_id, expected_price in EXPECTED_ADD_ONS.items():
            add_on = add_ons.get(add_on_id) or {}
            _expect(add_on.get("price_cents") == expected_price, failures, f"{add_on_id} price_cents drifted")
            _expect(add_on.get("availability") == "later", failures, f"{add_on_id} must remain later")

    return BillingBoundaryCheck(
        name="launch_pricing_catalog",
        passed=not failures,
        summary="Launch pricing remains one-time and package-driven, with Stripe recorded as the later planned billing provider.",
        failures=failures,
        details={
            "planned_billing_provider": (pricing or {}).get("planned_billing_provider"),
            "packages": package_details,
            "optional_add_ons": add_on_details,
        },
    )


def _check_public_pricing_consumers(repo_root: Path) -> BillingBoundaryCheck:
    failures: list[str] = []
    bridge = _read_text(repo_root / "apps" / "web" / "src" / "lib" / "launch-pricing.ts", failures)
    _expect("planned_billing_provider: \"stripe\"" in bridge, failures, "launch-pricing type must record Stripe as planned provider")
    _expect(
        "future_checkout_contract: LaunchPricingCheckoutContract" in bridge,
        failures,
        "launch-pricing type must expose the future checkout contract",
    )
    _expect("phase: \"design_gate_only\"" in bridge, failures, "future checkout contract type must stay design-gate-only")
    _expect(
        "recommended_surface: \"checkout_sessions\"" in bridge,
        failures,
        "future checkout contract type must name Checkout Sessions without runtime code",
    )
    _expect("packages/core/launch_pricing.json" in bridge, failures, "launch-pricing bridge must import canonical JSON")
    _expect("availability === \"available\"" in bridge, failures, "public launch packages must filter by availability")
    _expect("publicLaunchPricingPackages" in bridge, failures, "launch-pricing bridge must expose publicLaunchPricingPackages")

    consumers = {
        "apps/web/src/app/page.tsx": ("launchPricing", "publicLaunchPricingPackages"),
        "apps/web/src/app/app/account/page.tsx": ("launchPricing", "publicLaunchPricingPackages"),
        "apps/web/src/lib/structured-data.ts": ("publicLaunchPricingPackages",),
    }
    blocked_current_phase_public_copy = (
        "$19/mo",
        "$19/month",
        "/checkout",
        "/payments",
        "MEMBERSHIP_PLANS",
        "Pro plan",
        "Concierge plan",
        "subscription_tier",
    )
    for relative_path, required_symbols in consumers.items():
        source = _read_text(repo_root / relative_path, failures)
        _expect("@/lib/launch-pricing" in source, failures, f"{relative_path} must use launch-pricing bridge")
        for symbol in required_symbols:
            _expect(symbol in source, failures, f"{relative_path} missing launch pricing symbol: {symbol}")
        for blocked in blocked_current_phase_public_copy:
            _expect(blocked not in source, failures, f"{relative_path} contains subscription/checkout-first public copy: {blocked}")

    next_config = _read_text(repo_root / "apps" / "web" / "next.config.ts", failures)
    _expect("payment=()" in next_config, failures, "web security headers must keep browser payment permission disabled")

    return BillingBoundaryCheck(
        name="public_pricing_consumers",
        passed=not failures,
        summary="Public pricing surfaces consume canonical launch pricing without subscription-first or checkout links.",
        failures=failures,
        details={"consumers": sorted(consumers)},
    )


def _check_current_phase_provider_dependencies(repo_root: Path) -> BillingBoundaryCheck:
    failures: list[str] = []
    observed_manifests: dict[str, list[str]] = {}
    for relative_path in PACKAGE_MANIFESTS:
        payload = _read_json(repo_root / relative_path, failures)
        names = sorted(_dependency_names(payload or {}))
        observed_manifests[relative_path] = names
        blocked = sorted(name for name in names if _is_current_phase_blocked_dependency_name(name))
        for name in blocked:
            failures.append(f"{relative_path} declares a current-phase blocked payment dependency: {name}")

    observed_python_deps: dict[str, list[str]] = {}
    for relative_path in PYTHON_DEPENDENCY_FILES:
        names = sorted(_python_dependency_names(repo_root / relative_path, failures))
        observed_python_deps[relative_path] = names
        blocked = sorted(name for name in names if _is_current_phase_blocked_dependency_name(name))
        for name in blocked:
            failures.append(f"{relative_path} declares a current-phase blocked payment dependency: {name}")

    lock_text = _read_text(repo_root / "pnpm-lock.yaml", failures).lower()
    lock_hits = sorted(marker for marker in CURRENT_PHASE_BLOCKED_LOCK_MARKERS if marker.lower() in lock_text)
    for marker in lock_hits:
        failures.append(f"pnpm-lock.yaml contains a current-phase blocked payment marker: {marker}")

    return BillingBoundaryCheck(
        name="current_phase_provider_dependencies",
        passed=not failures,
        summary="No Stripe runtime package or non-Stripe payment provider package is present during the design-gate phase.",
        failures=failures,
        details={"package_manifests": observed_manifests, "python_dependencies": observed_python_deps},
    )


def _check_current_phase_runtime_surface(repo_root: Path) -> BillingBoundaryCheck:
    failures: list[str] = []
    env_hits: dict[str, list[str]] = {}
    approved_env_hits: dict[str, list[str]] = {}
    for relative_path in (".env.example", "render.yaml"):
        source = _read_text(repo_root / relative_path, failures)
        hits: list[str] = []
        approved_hits: list[str] = []
        for line in source.splitlines():
            if not any(marker in line for marker in CURRENT_PHASE_BLOCKED_ENV_MARKERS):
                continue
            key = _env_key_from_line(line)
            if key in APPROVED_AUTOPILOT_STRIPE_ENV_KEYS:
                approved_hits.append(key)
                continue
            marker = next(marker for marker in CURRENT_PHASE_BLOCKED_ENV_MARKERS if marker in line)
            hits.append(marker)
            failures.append(f"{relative_path} contains a current-phase blocked payment env marker outside approved Autopilot scope: {line.strip()}")
        env_hits[relative_path] = sorted(set(hits))
        approved_env_hits[relative_path] = sorted(set(approved_hits))

    api_route_hits = sorted(_forbidden_api_routes())
    for route in api_route_hits:
            failures.append(f"FastAPI route adds a billing/checkout/payment/Stripe surface before implementation approval: {route}")

    next_route_hits = sorted(_forbidden_next_routes(repo_root / "apps" / "web" / "src" / "app"))
    for relative_path in next_route_hits:
            failures.append(f"Next route adds a billing/checkout/payment/Stripe surface before implementation approval: {relative_path}")

    runtime_hits: dict[str, list[str]] = {}
    approved_runtime_hits: dict[str, list[str]] = {}
    for path in _source_files(repo_root):
        source = _read_text(path, failures)
        relative_path = path.relative_to(repo_root).as_posix()
        for signature_name, pattern in CURRENT_PHASE_BLOCKED_RUNTIME_SIGNATURES.items():
            if pattern.search(source):
                if relative_path in APPROVED_AUTOPILOT_STRIPE_RUNTIME_FILES:
                    approved_runtime_hits.setdefault(relative_path, []).append(signature_name)
                    continue
                runtime_hits.setdefault(relative_path, []).append(signature_name)
                failures.append(f"{relative_path} contains a current-phase blocked payment runtime signature: {signature_name}")

    return BillingBoundaryCheck(
        name="current_phase_runtime_surface",
        passed=not failures,
        summary="Only the approved disabled-by-default Autopilot Stripe activation gate may expose Stripe env, routes, or runtime; generic checkout and non-Stripe provider surfaces remain blocked.",
        failures=failures,
        details={
            "env_hits": env_hits,
            "approved_autopilot_env_hits": approved_env_hits,
            "api_route_hits": api_route_hits,
            "next_route_hits": next_route_hits,
            "runtime_hits": runtime_hits,
            "approved_autopilot_runtime_files": sorted(APPROVED_AUTOPILOT_STRIPE_RUNTIME_FILES),
            "approved_autopilot_runtime_hits": approved_runtime_hits,
            "approved_autopilot_api_routes": sorted(APPROVED_AUTOPILOT_STRIPE_API_ROUTES),
        },
    )


def _check_sensitive_money_approval_boundary(repo_root: Path) -> BillingBoundaryCheck:
    failures: list[str] = []
    for side_effect in ("billing_provider_call", "checkout_session", "payment_authorization"):
        _expect(
            side_effect in FORBIDDEN_OUTBOUND_SIDE_EFFECTS,
            failures,
            f"{side_effect} must remain an execution-provider forbidden side effect",
        )

    pricing = _read_json(repo_root / "packages" / "core" / "launch_pricing.json", failures)
    assurances = set((pricing or {}).get("assurances") or [])
    _expect(
        "Nothing involving money, credit, title, trade, or signature happens without buyer approval." in assurances,
        failures,
        "launch pricing must keep sensitive money/credit/signature approval assurance",
    )

    policy = _read_text(repo_root / "services" / "policy" / "middleware.py", failures)
    for required in (
        "GateType.DEPOSIT",
        '"payment_authorization": GateType.DEPOSIT',
        "Deposits and payments need buyer approval",
        "OTDZEN cannot authorize deposits, card charges, or payment holds without explicit buyer approval.",
    ):
        _expect(required in policy, failures, f"policy middleware missing deposit/payment approval invariant: {required}")

    closing_audit = _read_text(repo_root / "services" / "closing" / "audit.py", failures)
    for required in (
        "DEPOSIT_TERMS",
        "ClosingDriftType.DEPOSIT_OR_PAYMENT_REQUESTED",
        "approval_gate_type=GateType.DEPOSIT",
    ):
        _expect(required in closing_audit, failures, f"Closing Shield missing deposit/payment drift invariant: {required}")

    templates = _read_text(repo_root / "services" / "messaging" / "templates.py", failures)
    _expect(
        "Buyer approval is required before any deposit, credit, contract, identity, or payment step." in templates,
        failures,
        "dealer-facing messaging templates must keep sensitive payment approval boilerplate",
    )

    membership = _read_text(repo_root / "services" / "billing" / "membership.py", failures)
    _expect(
        "Public founding launch package copy lives in packages/core/launch_pricing.json." in membership,
        failures,
        "membership buckets must stay documented as operational, not public pricing copy",
    )

    return BillingBoundaryCheck(
        name="sensitive_money_approval_boundary",
        passed=not failures,
        summary="Money movement remains buyer-approval gated while checkout and payment side effects remain forbidden.",
        failures=failures,
        details={"forbidden_side_effects": sorted(FORBIDDEN_OUTBOUND_SIDE_EFFECTS)},
    )


def _check_boundary_documentation(repo_root: Path) -> BillingBoundaryCheck:
    failures: list[str] = []
    boundary_doc = _read_text(repo_root / "docs" / "billing-checkout-boundary.md", failures)
    normalized_boundary_doc = _normalize_text(boundary_doc)
    for required in (
        "# Billing / Checkout Boundary Gate v3",
        "Planned and approved billing provider: Stripe.",
        "2026-02-25.clover",
        "Recommended future surface: Checkout Sessions",
        "Future mode: `payment`, not recurring subscription billing.",
        "Founding Autopilot Beta",
        "disabled-by-default Stripe activation gate",
        "AutopilotActivationPayment",
        "authorized",
        "paid",
        "/api/vehicle-requests/{request_id}/autopilot-payment-gate/checkout",
        "/api/webhooks/stripe/autopilot-activation",
        "/api/admin/autopilot-outreach-runs/{run_id}/live-execution/run",
        "No raw card data",
        "packages/core/launch_pricing.json",
        "services.evaluation.billing_checkout_boundary",
        "approved Autopilot activation runtime scope",
        "Checkout-driven entitlement enforcement",
        "No non-Stripe payment provider",
        "Money movement still requires explicit buyer approval",
    ):
        _expect(required in normalized_boundary_doc, failures, f"billing boundary doc missing: {required}")

    readme = _read_text(repo_root / "README.md", failures)
    normalized_readme = _normalize_text(readme)
    for required in (
        "docs/billing-checkout-boundary.md",
        "python -m services.evaluation.billing_checkout_boundary",
        "pnpm audit:billing-boundary",
        "Stripe is",
        "Founding Autopilot Beta",
        "future Checkout Sessions path",
        "approved Stripe activation gate",
        "generic checkout and checkout-driven entitlement enforcement remain blocked",
    ):
        _expect(required in normalized_readme, failures, f"README missing billing boundary reference: {required}")

    demo = _read_text(repo_root / "docs" / "demo-readiness.md", failures)
    normalized_demo = _normalize_text(demo)
    for required in (
        "Founding Autopilot Beta",
        "approved Stripe activation gate",
        "generic public package checkout and checkout-driven entitlement enforcement remain blocked",
    ):
        _expect(required in normalized_demo, failures, f"demo readiness doc missing billing boundary phrase: {required}")

    channel_map = _read_text(repo_root / "docs" / "channel-runtime-preservation-map.md", failures)
    normalized_channel_map = _normalize_text(channel_map)
    for required in (
        "Stripe is the planned billing provider",
        "Founding Autopilot Beta",
        "disabled-by-default Stripe activation gate",
        "no checkout-driven entitlement enforcement",
        "python -m services.evaluation.billing_checkout_boundary",
    ):
        _expect(required in normalized_channel_map, failures, f"channel runtime map missing billing boundary phrase: {required}")

    vertical_notes = _read_text(repo_root / "docs" / "vertical-slice-dev-notes.md", failures)
    normalized_vertical_notes = _normalize_text(vertical_notes)
    for required in (
        "Stripe is the planned billing provider",
        "Stripe Checkout",
        "Sessions on API version `2026-02-25.clover`",
        "2026-02-25.clover",
        "Founding Autopilot Beta",
        "approved Stripe activation gate",
        "checkout-driven entitlement enforcement",
    ):
        _expect(required in normalized_vertical_notes, failures, f"vertical-slice notes missing billing boundary phrase: {required}")

    return BillingBoundaryCheck(
        name="boundary_documentation",
        passed=not failures,
        summary="Docs name Stripe as planned provider, no current checkout collection, the audit command, and the approval-sensitive money rule.",
        failures=failures,
    )


def _dependency_names(payload: dict[str, Any]) -> set[str]:
    names: set[str] = set()
    for key in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies"):
        section = payload.get(key) or {}
        if isinstance(section, dict):
            names.update(str(name).lower() for name in section)
    return names


def _python_dependency_names(path: Path, failures: list[str]) -> set[str]:
    source = _read_text(path, failures)
    names: set[str] = set()
    for line in source.splitlines():
        stripped = line.split("#", 1)[0].strip()
        if not stripped:
            continue
        name = re.split(r"[<>=!~;\[]", stripped, maxsplit=1)[0].strip().lower()
        if name:
            names.add(name)
    return names


def _is_current_phase_blocked_dependency_name(name: str) -> bool:
    normalized = name.lower()
    return normalized in CURRENT_PHASE_BLOCKED_DEPENDENCY_NAMES or normalized.startswith(
        ("@stripe/", "@paypal/", "@square/", "@braintree/")
    )


def _forbidden_api_routes() -> Iterable[str]:
    for route in app.routes:
        path = str(getattr(route, "path", "") or "")
        if path in APPROVED_AUTOPILOT_STRIPE_API_ROUTES:
            continue
        segments = {_normalize_route_segment(segment) for segment in path.split("/") if segment and not segment.startswith("{")}
        if segments & CURRENT_PHASE_BLOCKED_ROUTE_SEGMENTS:
            yield path


def _forbidden_next_routes(app_root: Path) -> Iterable[str]:
    if not app_root.exists():
        return []
    hits: list[str] = []
    for path in app_root.rglob("*"):
        if not path.is_file():
            continue
        relative = path.relative_to(app_root)
        parts = {_normalize_route_segment(part) for part in relative.parts}
        stem_parts = {_normalize_route_segment(relative.stem)}
        if (parts | stem_parts) & CURRENT_PHASE_BLOCKED_ROUTE_SEGMENTS:
            hits.append(relative.as_posix())
    return hits


def _normalize_route_segment(segment: str) -> str:
    return segment.strip("[](){}").replace("_", "-").lower()


def _env_key_from_line(line: str) -> str | None:
    stripped = line.strip()
    if not stripped or stripped.startswith("#"):
        return None
    key_match = re.match(r"^([A-Z0-9_]+)\s*=", stripped)
    if key_match:
        return key_match.group(1)
    render_match = re.match(r"^-\s+key:\s*([A-Z0-9_]+)\s*$", stripped)
    if render_match:
        return render_match.group(1)
    return None


def _source_files(repo_root: Path) -> Iterable[Path]:
    roots = (
        repo_root / "apps" / "web" / "src",
        repo_root / "packages",
        repo_root / "services",
    )
    suffixes = {".cjs", ".js", ".json", ".jsx", ".mjs", ".py", ".ts", ".tsx"}
    ignored_parts = {"__pycache__", "node_modules"}
    for root in roots:
        if not root.exists():
            continue
        for path in root.rglob("*"):
            relative_path = path.relative_to(repo_root).as_posix()
            if relative_path == "services/evaluation/billing_checkout_boundary.py":
                continue
            if path.is_file() and path.suffix in suffixes and not (set(path.parts) & ignored_parts):
                yield path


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
    parser = argparse.ArgumentParser(description="Run OTDZEN billing/checkout boundary gate.")
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    parser.add_argument("--compact", action="store_true")
    args = parser.parse_args()
    report = evaluate_billing_checkout_boundary(args.repo_root)
    print(json.dumps(report.to_payload(), indent=None if args.compact else 2, sort_keys=True))
    return 0 if report.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
