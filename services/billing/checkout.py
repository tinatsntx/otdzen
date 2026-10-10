from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from typing import Any
from urllib import parse, request

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.time import utc_now
from packages.db.models import Purchase, PurchaseProviderEvent, VehicleRequest
from services.billing.catalog import (
    LaunchPackage,
    LaunchPricingCatalogError,
    load_launch_package_snapshot,
    load_launch_pricing_catalog,
)


STRIPE_API_VERSION = "2026-02-25.clover"
GENERIC_CHECKOUT_PACKAGE_IDS = frozenset(
    {
        "deal_check_pass",
        "closing_shield_only",
    }
)
BLOCKED_GENERIC_CHECKOUT_PACKAGE_IDS = frozenset({"autopilot_buy"})
PACKAGE_CHECKOUT_ROLLOUT_MODE_KEY = "OTDZEN_PACKAGE_CHECKOUT_ROLLOUT_MODE"
PACKAGE_CHECKOUT_CANARY_BUYER_IDS_KEY = (
    "OTDZEN_PACKAGE_CHECKOUT_CANARY_BUYER_IDS"
)
SUPPORTED_CHECKOUT_EVENTS = frozenset(
    {
        "checkout.session.completed",
        "checkout.session.async_payment_succeeded",
        "checkout.session.async_payment_failed",
        "checkout.session.expired",
        "charge.refunded",
    }
)
PAID_CHECKOUT_EVENTS = frozenset(
    {
        "checkout.session.completed",
        "checkout.session.async_payment_succeeded",
    }
)


class CheckoutError(ValueError):
    pass


class CheckoutUnavailableError(CheckoutError):
    pass


class CheckoutConflictError(CheckoutError):
    pass


class CheckoutProviderError(CheckoutError):
    pass


@dataclass(frozen=True)
class CheckoutConfig:
    mode: str
    api_version: str
    secret_key: str | None
    webhook_secret: str | None
    public_base_url: str
    price_ids: dict[str, str]

    @property
    def checkout_available(self) -> bool:
        if self.mode == "mock":
            return True
        if not self.secret_key or not self.webhook_secret:
            return False
        if self.mode == "test":
            return self.secret_key.startswith(("sk_test_", "rk_test_"))
        if self.mode == "live":
            return self.secret_key.startswith(("sk_live_", "rk_live_"))
        return False

    @property
    def expected_livemode(self) -> bool:
        return self.mode == "live"


def checkout_config() -> CheckoutConfig:
    package_mode = os.environ.get("OTDZEN_PACKAGE_CHECKOUT_MODE")
    mode = (
        package_mode
        if package_mode is not None
        else os.environ.get("OTDZEN_CHECKOUT_MODE", "disabled")
    ).strip().lower()
    if mode not in {"disabled", "mock", "test", "live"}:
        mode = "disabled"

    raw_price_ids = os.environ.get(
        "OTDZEN_PACKAGE_CHECKOUT_STRIPE_PRICE_IDS_JSON",
        os.environ.get("OTDZEN_CHECKOUT_STRIPE_PRICE_IDS_JSON", ""),
    ).strip()
    price_ids: dict[str, str] = {}
    if raw_price_ids:
        try:
            parsed_price_ids = json.loads(raw_price_ids)
        except json.JSONDecodeError:
            parsed_price_ids = None
        if isinstance(parsed_price_ids, dict):
            price_ids = {
                str(package_id).strip(): str(price_id).strip()
                for package_id, price_id in parsed_price_ids.items()
                if str(package_id).strip() and str(price_id).strip()
            }

    public_base_url = (
        os.environ.get("OTDZEN_PACKAGE_CHECKOUT_PUBLIC_BASE_URL")
        or os.environ.get("OTDZEN_CHECKOUT_PUBLIC_BASE_URL")
        or os.environ.get("OTDZEN_FRONTEND_URL")
        or os.environ.get("OTDZEN_APP_URL")
        or "https://otdzen.app"
    ).strip().rstrip("/")

    return CheckoutConfig(
        mode=mode,
        api_version=(
            os.environ.get("OTDZEN_STRIPE_API_VERSION", STRIPE_API_VERSION).strip()
            or STRIPE_API_VERSION
        ),
        secret_key=(
            os.environ.get("OTDZEN_PACKAGE_CHECKOUT_STRIPE_SECRET_KEY")
            or os.environ.get("OTDZEN_CHECKOUT_STRIPE_SECRET_KEY")
            or os.environ.get("OTDZEN_STRIPE_SECRET_KEY")
            or ""
        ).strip()
        or None,
        webhook_secret=(
            (
                os.environ.get("OTDZEN_PACKAGE_CHECKOUT_STRIPE_WEBHOOK_SECRET")
                or os.environ.get("OTDZEN_CHECKOUT_STRIPE_WEBHOOK_SECRET")
                or ""
            ).strip()
            or None
        ),
        public_base_url=public_base_url,
        price_ids=price_ids,
    )


def package_checkout_rollout_mode(
    config: CheckoutConfig | None = None,
) -> str:
    configured = os.environ.get(PACKAGE_CHECKOUT_ROLLOUT_MODE_KEY)
    if configured is None:
        return "disabled" if (config or checkout_config()).mode == "live" else "public"
    mode = configured.strip().lower()
    return mode if mode in {"disabled", "canary", "public"} else "disabled"


def package_checkout_canary_buyer_ids() -> frozenset[int]:
    buyer_ids: set[int] = set()
    for value in os.environ.get(
        PACKAGE_CHECKOUT_CANARY_BUYER_IDS_KEY,
        "",
    ).split(","):
        normalized = value.strip()
        if not normalized:
            continue
        try:
            buyer_id = int(normalized)
        except ValueError:
            continue
        if buyer_id > 0:
            buyer_ids.add(buyer_id)
    return frozenset(buyer_ids)


def package_checkout_buyer_allowed(
    buyer_id: int,
    *,
    config: CheckoutConfig | None = None,
) -> bool:
    rollout_mode = package_checkout_rollout_mode(config)
    if rollout_mode == "public":
        return True
    return (
        rollout_mode == "canary"
        and buyer_id in package_checkout_canary_buyer_ids()
    )


def _checkout_package(package_id: str) -> tuple[Any, LaunchPackage]:
    normalized_package_id = str(package_id or "").strip()
    if normalized_package_id in BLOCKED_GENERIC_CHECKOUT_PACKAGE_IDS:
        raise CheckoutConflictError(
            "Autopilot Buy uses its dedicated activation checkout"
        )
    if normalized_package_id not in GENERIC_CHECKOUT_PACKAGE_IDS:
        raise CheckoutError("Package is not eligible for generic checkout")
    catalog = load_launch_pricing_catalog()
    try:
        package = catalog.get_checkout_package(normalized_package_id)
    except LaunchPricingCatalogError as exc:
        raise CheckoutError(str(exc)) from exc
    return catalog, package


def _normalize_idempotency_key(idempotency_key: str) -> str:
    normalized = str(idempotency_key or "").strip()
    if len(normalized) < 8 or len(normalized) > 200:
        raise CheckoutError("Idempotency key must be between 8 and 200 characters")
    return normalized


def _stripe_idempotency_key(*, buyer_id: int, idempotency_key: str) -> str:
    digest = hashlib.sha256(
        f"{buyer_id}:{idempotency_key}".encode("utf-8")
    ).hexdigest()
    return f"otdzen-purchase-{digest}"


def _default_checkout_urls(config: CheckoutConfig) -> tuple[str, str]:
    return (
        f"{config.public_base_url}/app/account?checkout=success"
        "&session_id={CHECKOUT_SESSION_ID}",
        f"{config.public_base_url}/app/account?checkout=cancelled",
    )


def _stripe_form_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _create_stripe_checkout_session(
    *,
    purchase: Purchase,
    package: LaunchPackage,
    buyer_email: str,
    config: CheckoutConfig,
) -> dict[str, Any]:
    if not config.secret_key or config.mode not in {"test", "live"}:
        raise CheckoutUnavailableError("Stripe checkout is not configured")

    success_url, cancel_url = _default_checkout_urls(config)
    metadata = {
        "purchase_id": purchase.id,
        "buyer_id": purchase.buyer_id,
        "vehicle_request_id": purchase.vehicle_request_id or "",
        "package_id": purchase.package_id,
        "catalog_version": purchase.package_catalog_version,
        "scope_type": purchase.scope_type,
    }
    form: dict[str, Any] = {
        "mode": "payment",
        "success_url": success_url,
        "cancel_url": cancel_url,
        "customer_email": buyer_email,
        "client_reference_id": purchase.id,
        "line_items[0][quantity]": 1,
    }
    provider_price_id = config.price_ids.get(package.package_id)
    if config.mode == "live" and not provider_price_id:
        raise CheckoutUnavailableError(
            f"Stripe Price is not configured for {package.package_id}"
        )
    if provider_price_id:
        form["line_items[0][price]"] = provider_price_id
    else:
        form.update(
            {
                "line_items[0][price_data][currency]": package.currency,
                "line_items[0][price_data][unit_amount]": package.price_cents,
                "line_items[0][price_data][product_data][name]": package.name,
            }
        )
    for key, value in metadata.items():
        form[f"metadata[{key}]"] = value
        form[f"payment_intent_data[metadata][{key}]"] = value

    encoded = parse.urlencode(
        {key: _stripe_form_value(value) for key, value in form.items()}
    ).encode("utf-8")
    stripe_request = request.Request(
        "https://api.stripe.com/v1/checkout/sessions",
        data=encoded,
        headers={
            "Authorization": f"Bearer {config.secret_key}",
            "Content-Type": "application/x-www-form-urlencoded",
            "Idempotency-Key": _stripe_idempotency_key(
                buyer_id=purchase.buyer_id,
                idempotency_key=purchase.idempotency_key,
            ),
            "Stripe-Version": config.api_version,
        },
        method="POST",
    )
    with request.urlopen(stripe_request, timeout=15) as response:
        payload = json.loads(response.read().decode("utf-8"))
    if (
        not isinstance(payload, dict)
        or not str(payload.get("id") or "").strip()
        or not str(payload.get("url") or "").strip()
    ):
        raise CheckoutProviderError("Stripe checkout returned an invalid payload")
    if (
        str(payload.get("mode") or "") != "payment"
        or payload.get("livemode") is not config.expected_livemode
        or _safe_int(payload.get("amount_total")) != package.price_cents
        or str(payload.get("currency") or "").strip().lower() != package.currency
    ):
        raise CheckoutProviderError(
            "Stripe checkout response did not match the purchase"
        )
    return payload


def serialize_purchase(purchase: Purchase) -> dict[str, Any]:
    return {
        "id": purchase.id,
        "buyer_id": purchase.buyer_id,
        "vehicle_request_id": purchase.vehicle_request_id,
        "package_id": purchase.package_id,
        "package_catalog_version": purchase.package_catalog_version,
        "package_snapshot": (
            dict(purchase.package_snapshot_json)
            if isinstance(purchase.package_snapshot_json, dict)
            else {}
        ),
        "scope_type": purchase.scope_type,
        "provider": purchase.provider,
        "status": purchase.status,
        "entitlement_status": purchase.entitlement_status,
        "mode": purchase.mode,
        "amount_cents": purchase.amount_cents,
        "currency": purchase.currency,
        "checkout_url": purchase.checkout_url,
        "checkout_created_at": purchase.checkout_created_at,
        "paid_at": purchase.paid_at,
        "expired_at": purchase.expired_at,
        "failed_at": purchase.failed_at,
        "created_at": purchase.created_at,
        "updated_at": purchase.updated_at,
    }


async def get_buyer_checkout_purchase(
    db: AsyncSession,
    *,
    buyer_id: int,
    checkout_session_id: str,
) -> Purchase | None:
    # A return URL is a lookup hint, never proof of payment or ownership.
    result = await db.execute(
        select(Purchase).where(
            Purchase.buyer_id == buyer_id,
            Purchase.provider == "stripe",
            Purchase.checkout_session_id == checkout_session_id,
            Purchase.package_id.in_(GENERIC_CHECKOUT_PACKAGE_IDS),
        )
    )
    return result.scalar_one_or_none()


async def get_buyer_purchase(
    db: AsyncSession,
    *,
    buyer_id: int,
    purchase_id: int,
) -> Purchase | None:
    result = await db.execute(
        select(Purchase).where(
            Purchase.id == purchase_id,
            Purchase.buyer_id == buyer_id,
        )
    )
    return result.scalar_one_or_none()


def _purchase_matches_request(
    purchase: Purchase,
    *,
    package: LaunchPackage,
    vehicle_request_id: int | None,
    config: CheckoutConfig,
) -> bool:
    return (
        purchase.package_id == package.package_id
        and purchase.package_catalog_version == package.catalog_version
        and purchase.amount_cents == package.price_cents
        and str(purchase.currency or "").lower() == package.currency
        and purchase.scope_type == package.entitlements.scope_type
        and purchase.vehicle_request_id == vehicle_request_id
        and purchase.mode == config.mode
        and bool(purchase.expected_livemode) is config.expected_livemode
        and purchase.expected_provider_price_id
        == config.price_ids.get(package.package_id)
    )


async def create_checkout_session(
    db: AsyncSession,
    *,
    buyer_id: int,
    buyer_email: str,
    package_id: str,
    idempotency_key: str,
    vehicle_request_id: int | None = None,
    config: CheckoutConfig | None = None,
) -> dict[str, Any]:
    config = config or checkout_config()
    if not config.checkout_available:
        raise CheckoutUnavailableError("Checkout is disabled")
    if not package_checkout_buyer_allowed(buyer_id, config=config):
        raise CheckoutUnavailableError("Checkout is not available for this buyer")

    catalog, package = _checkout_package(package_id)
    if config.mode == "live" and not config.price_ids.get(package.package_id):
        raise CheckoutUnavailableError(
            f"Stripe Price is not configured for {package.package_id}"
        )
    normalized_key = _normalize_idempotency_key(idempotency_key)

    if vehicle_request_id is not None:
        vehicle_request = await db.get(VehicleRequest, vehicle_request_id)
        if vehicle_request is None or vehicle_request.buyer_id != buyer_id:
            raise CheckoutError("Vehicle request not found")

    existing_result = await db.execute(
        select(Purchase).where(
            Purchase.buyer_id == buyer_id,
            Purchase.idempotency_key == normalized_key,
        )
    )
    purchase = existing_result.scalar_one_or_none()
    reused = purchase is not None
    if purchase is not None and not _purchase_matches_request(
        purchase,
        package=package,
        vehicle_request_id=vehicle_request_id,
        config=config,
    ):
        raise CheckoutConflictError(
            "Idempotency key was already used for a different checkout"
        )

    if purchase is None:
        purchase = Purchase(
            buyer_id=buyer_id,
            vehicle_request_id=vehicle_request_id,
            package_id=package.package_id,
            package_catalog_version=catalog.version,
            package_snapshot_json=package.snapshot(),
            scope_type=package.entitlements.scope_type,
            provider="stripe",
            expected_provider_price_id=config.price_ids.get(package.package_id),
            expected_livemode=config.expected_livemode,
            status="pending",
            entitlement_status="pending",
            mode=config.mode,
            amount_cents=package.price_cents,
            currency=package.currency,
            idempotency_key=normalized_key,
            metadata_json={"raw_sensitive_payload_stored": False},
        )
        db.add(purchase)
        try:
            await db.flush()
        except IntegrityError:
            await db.rollback()
            purchase = (
                await db.execute(
                    select(Purchase).where(
                        Purchase.buyer_id == buyer_id,
                        Purchase.idempotency_key == normalized_key,
                    )
                )
            ).scalar_one_or_none()
            if purchase is None:
                raise
            reused = True
            if not _purchase_matches_request(
                purchase,
                package=package,
                vehicle_request_id=vehicle_request_id,
                config=config,
            ):
                raise CheckoutConflictError(
                    "Idempotency key was already used for a different checkout"
                )

    if purchase.checkout_session_id and purchase.checkout_url:
        return {
            "purchase": purchase,
            "checkout_url": purchase.checkout_url,
            "checkout_available": True,
            "external_provider_called": False,
            "reused": True,
        }

    now = utc_now()
    if config.mode == "mock":
        session_id = f"cs_mock_purchase_{purchase.id}"
        purchase.checkout_session_id = session_id
        purchase.checkout_url = (
            f"https://checkout.stripe.test/mock/purchases/{purchase.id}"
        )
        purchase.status = "checkout_created"
        purchase.checkout_created_at = now
        purchase.provider_payload_summary_json = {
            "object": "checkout.session",
            "id": session_id,
            "mode": "payment",
            "livemode": False,
            "external_provider_called": False,
            "raw_sensitive_payload_stored": False,
        }
        purchase.updated_at = now
        await db.flush()
        return {
            "purchase": purchase,
            "checkout_url": purchase.checkout_url,
            "checkout_available": True,
            "external_provider_called": False,
            "reused": reused,
        }

    try:
        session_payload = _create_stripe_checkout_session(
            purchase=purchase,
            package=package,
            buyer_email=buyer_email,
            config=config,
        )
    except Exception as exc:
        purchase.status = "failed"
        purchase.failed_at = now
        purchase.updated_at = now
        purchase.provider_payload_summary_json = {
            "external_provider_called": True,
            "error_type": type(exc).__name__,
            "raw_sensitive_payload_stored": False,
        }
        await db.flush()
        if isinstance(exc, CheckoutError):
            raise
        raise CheckoutProviderError("Stripe checkout session creation failed") from exc

    purchase.checkout_session_id = str(session_payload.get("id") or "")
    purchase.checkout_url = str(session_payload.get("url") or "")
    purchase.customer_id = str(session_payload.get("customer") or "") or None
    purchase.status = "checkout_created"
    purchase.checkout_created_at = now
    purchase.updated_at = now
    purchase.provider_payload_summary_json = {
        "object": "checkout.session",
        "id": purchase.checkout_session_id,
        "mode": str(session_payload.get("mode") or "payment"),
        "livemode": bool(session_payload.get("livemode")),
        "external_provider_called": True,
        "raw_sensitive_payload_stored": False,
    }
    await db.flush()
    return {
        "purchase": purchase,
        "checkout_url": purchase.checkout_url,
        "checkout_available": bool(purchase.checkout_url),
        "external_provider_called": True,
        "reused": reused,
    }


def _metadata_dict(obj: dict[str, Any]) -> dict[str, Any]:
    metadata = obj.get("metadata")
    return metadata if isinstance(metadata, dict) else {}


def _safe_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _event_summary(
    *,
    event: dict[str, Any],
    event_type: str,
    obj: dict[str, Any],
    reason: str,
) -> dict[str, Any]:
    return {
        "event_type": event_type,
        "object": str(obj.get("object") or ""),
        "object_id": str(obj.get("id") or ""),
        "livemode": event.get("livemode"),
        "object_livemode": obj.get("livemode"),
        "payment_intent": str(obj.get("payment_intent") or ""),
        "amount_total": _safe_int(obj.get("amount_total")),
        "amount": _safe_int(obj.get("amount")),
        "amount_refunded": _safe_int(obj.get("amount_refunded")),
        "currency": str(obj.get("currency") or "").lower(),
        "payment_status": str(obj.get("payment_status") or ""),
        "reason": reason,
        "raw_sensitive_payload_stored": False,
    }


async def _find_purchase_for_checkout_object(
    db: AsyncSession,
    obj: dict[str, Any],
) -> Purchase | None:
    object_id = str(obj.get("id") or "").strip()
    object_type = str(obj.get("object") or "").strip()
    payment_intent_id = str(obj.get("payment_intent") or "").strip()
    metadata = _metadata_dict(obj)
    metadata_purchase_id = _safe_int(metadata.get("purchase_id"))
    filters = []
    if object_id and object_type == "checkout.session":
        filters.append(Purchase.checkout_session_id == object_id)
    if payment_intent_id:
        filters.append(Purchase.payment_intent_id == payment_intent_id)
    if metadata_purchase_id is not None:
        filters.append(Purchase.id == metadata_purchase_id)
    if not filters:
        return None
    result = await db.execute(
        select(Purchase)
        .where(or_(*filters))
        .order_by(
            (Purchase.checkout_session_id == object_id).desc()
            if object_type == "checkout.session"
            else (Purchase.payment_intent_id == payment_intent_id).desc(),
            Purchase.id.asc(),
        )
        .with_for_update()
        .limit(1)
    )
    return result.scalar_one_or_none()


def _validate_purchase_catalog(purchase: Purchase) -> str | None:
    if purchase.package_id not in GENERIC_CHECKOUT_PACKAGE_IDS:
        return "catalog_mismatch"
    snapshot = (
        purchase.package_snapshot_json
        if isinstance(purchase.package_snapshot_json, dict)
        else {}
    )
    try:
        package = load_launch_package_snapshot(
            snapshot,
            expected_package_id=purchase.package_id,
            expected_catalog_version=purchase.package_catalog_version,
        )
    except LaunchPricingCatalogError:
        return "catalog_mismatch"
    if (
        not package.checkout_eligible
        or package.is_add_on
        or package.price_cents != purchase.amount_cents
        or package.currency != str(purchase.currency or "").strip().lower()
        or package.entitlements.scope_type != purchase.scope_type
    ):
        return "catalog_mismatch"
    return None


def _validate_checkout_event(
    purchase: Purchase,
    *,
    event: dict[str, Any],
    event_type: str,
    obj: dict[str, Any],
) -> str | None:
    catalog_failure = _validate_purchase_catalog(purchase)
    if catalog_failure:
        return catalog_failure
    if event_type not in SUPPORTED_CHECKOUT_EVENTS:
        return "unsupported_event"

    expected_livemode = bool(purchase.expected_livemode)
    if not isinstance(event.get("livemode"), bool):
        return "livemode_mismatch"
    if event.get("livemode") is not expected_livemode:
        return "livemode_mismatch"
    if (
        not isinstance(obj.get("livemode"), bool)
        or obj.get("livemode") is not expected_livemode
    ):
        return "livemode_mismatch"

    if str(obj.get("currency") or "").strip().lower() != str(
        purchase.currency or ""
    ).strip().lower():
        return "currency_mismatch"

    if event_type == "charge.refunded":
        if obj.get("object") != "charge":
            return "object_type_mismatch"
        if not purchase.payment_intent_id or str(
            obj.get("payment_intent") or ""
        ) != str(purchase.payment_intent_id):
            return "scope_mismatch"
        amount = _safe_int(obj.get("amount"))
        amount_refunded = _safe_int(obj.get("amount_refunded"))
        if amount != purchase.amount_cents:
            return "amount_mismatch"
        if (
            amount_refunded is None
            or amount_refunded <= 0
            or amount_refunded > purchase.amount_cents
        ):
            return "amount_mismatch"
        return None

    if obj.get("object") != "checkout.session":
        return "object_type_mismatch"
    if str(obj.get("id") or "") != str(purchase.checkout_session_id or ""):
        return "scope_mismatch"
    if str(obj.get("mode") or "") != "payment":
        return "scope_mismatch"
    if str(obj.get("client_reference_id") or "") != str(purchase.id):
        return "scope_mismatch"
    if _safe_int(obj.get("amount_total")) != purchase.amount_cents:
        return "amount_mismatch"

    metadata = _metadata_dict(obj)
    expected_scope = {
        "purchase_id": purchase.id,
        "buyer_id": purchase.buyer_id,
        "vehicle_request_id": purchase.vehicle_request_id or "",
        "package_id": purchase.package_id,
        "catalog_version": purchase.package_catalog_version,
        "scope_type": purchase.scope_type,
    }
    if any(
        str(metadata.get(key) if metadata.get(key) is not None else "")
        != str(value if value is not None else "")
        for key, value in expected_scope.items()
    ):
        return "scope_mismatch"

    if event_type in PAID_CHECKOUT_EVENTS and obj.get("payment_status") != "paid":
        return "payment_not_paid"
    return None


async def apply_stripe_checkout_event(
    db: AsyncSession,
    event: dict[str, Any],
) -> dict[str, Any]:
    event_id = str(event.get("id") or "").strip()
    event_type = str(event.get("type") or "").strip()
    data = event.get("data") if isinstance(event.get("data"), dict) else {}
    obj = data.get("object") if isinstance(data.get("object"), dict) else {}
    if not event_id or not event_type or not obj:
        return {
            "processed": False,
            "reason": "invalid_event",
            "purchase": None,
        }

    # Serialize the refund/paid race even before a purchase knows its Stripe
    # PaymentIntent. Purchase row locks alone cannot lock an unmatched refund.
    payment_intent = str(obj.get("payment_intent") or "").strip()
    if payment_intent and db.get_bind().dialect.name == "postgresql":
        from sqlalchemy import text
        await db.execute(text(
            "SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"
        ), {"key": "package-checkout:" + payment_intent})

    existing_event = (
        await db.execute(
            select(PurchaseProviderEvent).where(
                PurchaseProviderEvent.provider == "stripe",
                PurchaseProviderEvent.event_id == event_id,
            )
        )
    ).scalar_one_or_none()
    if existing_event is not None:
        purchase = (
            await db.get(Purchase, existing_event.purchase_id)
            if existing_event.purchase_id is not None
            else None
        )
        return {
            "processed": existing_event.status == "processed",
            "reason": "duplicate_event",
            "purchase": purchase,
        }

    purchase = await _find_purchase_for_checkout_object(db, obj)
    if purchase is not None:
        existing_event = (
            await db.execute(
                select(PurchaseProviderEvent).where(
                    PurchaseProviderEvent.provider == "stripe",
                    PurchaseProviderEvent.event_id == event_id,
                )
            )
        ).scalar_one_or_none()
        if existing_event is not None:
            return {
                "processed": existing_event.status == "processed",
                "reason": "duplicate_event",
                "purchase": purchase,
            }
    reason = (
        "purchase_not_found"
        if purchase is None
        else _validate_checkout_event(
            purchase,
            event=event,
            event_type=event_type,
            obj=obj,
        )
    )
    provider_event = PurchaseProviderEvent(
        purchase_id=purchase.id if purchase is not None else None,
        provider="stripe",
        event_id=event_id,
        event_type=event_type,
        status="rejected" if reason else "received",
        payload_summary_json=_event_summary(
            event=event,
            event_type=event_type,
            obj=obj,
            reason=reason or "validated",
        ),
    )
    db.add(provider_event)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        existing_event = (
            await db.execute(
                select(PurchaseProviderEvent).where(
                    PurchaseProviderEvent.provider == "stripe",
                    PurchaseProviderEvent.event_id == event_id,
                )
            )
        ).scalar_one_or_none()
        if existing_event is None:
            raise
        purchase = (
            await db.get(Purchase, existing_event.purchase_id)
            if existing_event.purchase_id is not None
            else None
        )
        return {
            "processed": existing_event.status == "processed",
            "reason": "duplicate_event",
            "purchase": purchase,
        }

    if purchase is None or reason is not None:
        provider_event.processed_at = utc_now()
        return {
            "processed": False,
            "reason": reason or "validation_failed",
            "purchase": purchase,
        }

    now = utc_now()
    transition_reason = "status_updated"
    if purchase.status == "refunded" and event_type != "charge.refunded":
        purchase.entitlement_status = "revoked"
        transition_reason = "permanent_revocation_preserved"
    elif event_type == "charge.refunded":
        purchase.status = "refunded"
        purchase.entitlement_status = "revoked"
        purchase.refunded_at = purchase.refunded_at or now
    elif event_type in PAID_CHECKOUT_EVENTS:
        purchase.payment_intent_id = (
            str(obj.get("payment_intent") or "") or purchase.payment_intent_id
        )
        purchase.customer_id = str(obj.get("customer") or "") or purchase.customer_id
        purchase.status = "paid"
        purchase.entitlement_status = (
            "active"
            if purchase.vehicle_request_id is not None
            else "available"
        )
        purchase.paid_at = purchase.paid_at or now
        # A signed refund may arrive before Checkout's paid event, when its
        # PaymentIntent cannot yet be mapped. Reconcile its redacted receipt
        # only after the paid event establishes that exact provider identity.
        earlier_refunds = (await db.execute(
            select(PurchaseProviderEvent).where(
                PurchaseProviderEvent.provider == "stripe",
                PurchaseProviderEvent.event_type == "charge.refunded",
                PurchaseProviderEvent.status == "rejected",
                PurchaseProviderEvent.payload_summary_json["payment_intent"].as_string()
                == purchase.payment_intent_id,
                or_(PurchaseProviderEvent.purchase_id.is_(None),
                    PurchaseProviderEvent.purchase_id == purchase.id),
            ).order_by(PurchaseProviderEvent.id).limit(101)
        )).scalars().all()
        if len(earlier_refunds) > 100:
            raise CheckoutError("Refund reconciliation requires review")
        for receipt in earlier_refunds:
            summary = receipt.payload_summary_json or {}
            refund_object = {
                "object": summary.get("object"),
                "id": summary.get("object_id"),
                "livemode": summary.get("object_livemode"),
                "payment_intent": summary.get("payment_intent"),
                "amount": summary.get("amount"),
                "amount_refunded": summary.get("amount_refunded"),
                "currency": summary.get("currency"),
            }
            if _validate_checkout_event(
                purchase, event={"livemode": summary.get("livemode")},
                event_type="charge.refunded", obj=refund_object,
            ) is None:
                purchase.status = "refunded"
                purchase.entitlement_status = "revoked"
                purchase.refunded_at = purchase.refunded_at or receipt.created_at
                receipt.purchase_id = purchase.id
                receipt.status = "processed"
                receipt.processed_at = now
                receipt.payload_summary_json = {**summary, "reason": "early_refund_reconciled"}
                transition_reason = "permanent_revocation_preserved"
    elif event_type == "checkout.session.expired" and purchase.status != "paid":
        purchase.status = "expired"
        purchase.entitlement_status = "pending"
        purchase.expired_at = purchase.expired_at or now
    elif (
        event_type == "checkout.session.async_payment_failed"
        and purchase.status != "paid"
    ):
        purchase.status = "failed"
        purchase.entitlement_status = "pending"
        purchase.failed_at = purchase.failed_at or now

    purchase.provider_payload_summary_json = _event_summary(
        event=event,
        event_type=event_type,
        obj=obj,
        reason="processed",
    )
    purchase.updated_at = now
    provider_event.status = "processed"
    provider_event.processed_at = now
    await db.flush()
    return {
        "processed": True,
        "reason": transition_reason,
        "purchase": purchase,
    }
