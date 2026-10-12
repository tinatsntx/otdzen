"""Zero-dollar entitlement grant; the dedicated Autopilot ledger owns billing."""
from sqlalchemy import select
from packages.db.models import Purchase, AutopilotActivationPayment
from services.billing.catalog import load_launch_pricing_catalog

PROVIDER = "autopilot_entitlement_grant"


async def grant_is_paid(db, purchase):
    if purchase.provider != PROVIDER:
        return True
    payment = await db.get(AutopilotActivationPayment, (purchase.metadata_json or {}).get("activation_payment_id"))
    return bool(payment and not (payment.metadata_json or {}).get("pilot_contract_payment_review_required")
        and payment.status == "paid" and payment.amount_cents == 9900
        and payment.currency == "usd" and payment.buyer_id == purchase.buyer_id
        and payment.vehicle_request_id == purchase.vehicle_request_id)


async def synchronize_benefits(db, row, payment):
    key = f"pilot-included-benefits:{row.id}"
    grant = (await db.execute(select(Purchase).where(Purchase.buyer_id == row.buyer_id, Purchase.idempotency_key == key).with_for_update())).scalar_one_or_none()
    if row.cancelled_at or (payment.metadata_json or {}).get("pilot_contract_payment_review_required"):
        if grant:
            grant.entitlement_status = "revoked"
        return
    if payment.status != "paid":
        if grant and payment.status in {"refunded", "failed", "cancelled"}:
            grant.entitlement_status = "revoked"
        return
    if payment.amount_cents != row.contract_snapshot["price_cents"] or payment.currency != row.contract_snapshot["currency"]:
        return
    if grant:
        return
    package = load_launch_pricing_catalog().get_package("autopilot_buy")
    snapshot = package.snapshot()
    snapshot["price_cents"] = 0
    snapshot["name"] = "Included pilot workspace and Closing Shield"
    snapshot["entitlements"]["autopilot_request_limit"] = 0
    # No second charge, Stripe reference, checkout URL or dealer authority.
    grant = Purchase(buyer_id=row.buyer_id, vehicle_request_id=row.vehicle_request_id,
        package_id=package.package_id, package_catalog_version=package.catalog_version,
        package_snapshot_json=snapshot, scope_type="vehicle_request", provider=PROVIDER,
        status="paid", entitlement_status="active", mode=payment.mode, amount_cents=0, currency="usd",
        idempotency_key=key, paid_at=payment.paid_at,
        metadata_json={"activation_payment_id": payment.id, "pilot_engagement_id": row.id, "billing_authority": False})
    db.add(grant)
    await db.flush()
