import asyncio
import hashlib
import hmac
import json
import time

import pytest
from sqlalchemy import select

from packages.db.models import Purchase, PurchaseProviderEvent
from services.api.security import reset_rate_limit_store
from services.api.main import app
from services.billing.checkout import (
    checkout_config,
    package_checkout_buyer_allowed,
    package_checkout_rollout_mode,
)
from test_autopilot_activation_queue import (
    _buyer_headers,
    _client,
    _run_with_db,
    _seed_ready_context,
)


@pytest.fixture(autouse=True)
def _isolate_checkout_environment(monkeypatch):
    # API dependency overrides are process-wide; another route test can leave
    # a database or auth override behind before this test runs.
    app.dependency_overrides.clear()
    reset_rate_limit_store()
    for name in (
        "OTDZEN_PACKAGE_CHECKOUT_MODE",
        "OTDZEN_CHECKOUT_MODE",
        "OTDZEN_PACKAGE_CHECKOUT_STRIPE_SECRET_KEY",
        "OTDZEN_CHECKOUT_STRIPE_SECRET_KEY",
        "OTDZEN_PACKAGE_CHECKOUT_STRIPE_WEBHOOK_SECRET",
        "OTDZEN_CHECKOUT_STRIPE_WEBHOOK_SECRET",
        "OTDZEN_STRIPE_SECRET_KEY",
        "OTDZEN_PACKAGE_CHECKOUT_STRIPE_PRICE_IDS_JSON",
        "OTDZEN_CHECKOUT_STRIPE_PRICE_IDS_JSON",
        "OTDZEN_PACKAGE_CHECKOUT_ROLLOUT_MODE",
        "OTDZEN_PACKAGE_CHECKOUT_CANARY_BUYER_IDS",
    ):
        monkeypatch.delenv(name, raising=False)
    yield
    app.dependency_overrides.clear()
    reset_rate_limit_store()


def _signed_headers(body: bytes, secret: str) -> dict[str, str]:
    timestamp = int(time.time())
    signature = hmac.new(
        secret.encode("utf-8"),
        f"{timestamp}.".encode("utf-8") + body,
        hashlib.sha256,
    ).hexdigest()
    return {
        "content-type": "application/json",
        "Stripe-Signature": f"t={timestamp},v1={signature}",
    }


def _checkout_event(
    purchase: Purchase,
    *,
    event_id: str,
    event_type: str = "checkout.session.completed",
    object_overrides: dict | None = None,
    livemode: bool = False,
) -> dict:
    obj = {
        "object": "checkout.session",
        "id": purchase.checkout_session_id,
        "mode": "payment",
        "client_reference_id": str(purchase.id),
        "livemode": livemode,
        "amount_total": purchase.amount_cents,
        "currency": purchase.currency,
        "payment_status": "paid",
        "payment_intent": f"pi_purchase_{purchase.id}",
        "customer": f"cus_purchase_{purchase.id}",
        "metadata": {
            "purchase_id": str(purchase.id),
            "buyer_id": str(purchase.buyer_id),
            "vehicle_request_id": str(purchase.vehicle_request_id or ""),
            "package_id": purchase.package_id,
            "catalog_version": purchase.package_catalog_version,
            "scope_type": purchase.scope_type,
        },
    }
    obj.update(object_overrides or {})
    return {
        "id": event_id,
        "type": event_type,
        "livemode": livemode,
        "data": {"object": obj},
    }


def _post_event(client, event: dict, secret: str):
    body = json.dumps(event, separators=(",", ":")).encode("utf-8")
    return client.post(
        "/api/webhooks/stripe/checkout",
        content=body,
        headers=_signed_headers(body, secret),
    )


@pytest.mark.parametrize("include_metadata", [True, False])
@pytest.mark.parametrize("refund_override", [None, {"amount": 1}, {"currency": "eur"}, {"livemode": True}, {"payment_intent": "pi_other_buyer"}])
def test_refund_before_paid_never_grants_access(monkeypatch, include_metadata, refund_override):
    secret = "whsec_early_refund_test"
    monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_MODE", "mock")
    monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_STRIPE_WEBHOOK_SECRET", secret)

    async def scenario(session_factory):
        client = _client()
        created = client.post("/api/checkout-sessions", headers=_buyer_headers(1), json={
            "package_id": "deal_check_pass", "idempotency_key": "early-refund", "vehicle_request_id": 1,
        })
        assert created.status_code == 200
        async with session_factory() as session:
            purchase = (await session.execute(select(Purchase))).scalar_one()
        paid = _checkout_event(purchase, event_id="evt_early_refund_paid")
        obj = {
            "object": "charge", "id": "ch_early_refund", "livemode": False,
            "payment_intent": paid["data"]["object"]["payment_intent"],
            "amount": purchase.amount_cents, "amount_refunded": purchase.amount_cents,
            "currency": "usd",
        }
        if include_metadata:
            obj["metadata"] = paid["data"]["object"]["metadata"]
        obj.update(refund_override or {})
        refund = {"id": "evt_refund_before_paid", "type": "charge.refunded", "livemode": False, "data": {"object": obj}}
        assert _post_event(client, refund, secret).status_code == 200
        response = _post_event(client, paid, secret)
        assert response.status_code == 200
        expected_status = "paid" if refund_override else "refunded"
        expected_entitlement = "active" if refund_override else "revoked"
        assert response.json()["purchase"]["status"] == expected_status
        assert response.json()["purchase"]["entitlement_status"] == expected_entitlement
        assert _post_event(client, refund, secret).status_code == 200
        late = _post_event(client, _checkout_event(purchase, event_id="evt_another_late_paid"), secret)
        assert late.json()["purchase"]["entitlement_status"] == expected_entitlement

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_package_checkout_mode_defaults_disabled_and_supports_all_modes(monkeypatch):
    assert checkout_config().mode == "disabled"
    assert checkout_config().checkout_available is False

    for mode in ("disabled", "mock", "test", "live"):
        monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_MODE", mode)
        if mode in {"test", "live"}:
            monkeypatch.setenv(
                "OTDZEN_PACKAGE_CHECKOUT_STRIPE_SECRET_KEY",
                f"sk_{mode}_checkout",
            )
            monkeypatch.setenv(
                "OTDZEN_PACKAGE_CHECKOUT_STRIPE_WEBHOOK_SECRET",
                f"whsec_{mode}_checkout",
            )
        config = checkout_config()
        assert config.mode == mode
        assert config.checkout_available is (mode != "disabled")
        assert config.expected_livemode is (mode == "live")

    monkeypatch.delenv(
        "OTDZEN_PACKAGE_CHECKOUT_STRIPE_WEBHOOK_SECRET",
        raising=False,
    )
    assert checkout_config().checkout_available is False

    monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_MODE", "disabled")
    monkeypatch.setenv("OTDZEN_CHECKOUT_MODE", "live")
    assert checkout_config().mode == "disabled"


def test_live_checkout_fails_closed_until_rollout_is_explicit(monkeypatch):
    monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_MODE", "live")
    monkeypatch.setenv(
        "OTDZEN_PACKAGE_CHECKOUT_STRIPE_SECRET_KEY",
        "sk_live_checkout",
    )
    monkeypatch.setenv(
        "OTDZEN_PACKAGE_CHECKOUT_STRIPE_WEBHOOK_SECRET",
        "whsec_live_checkout",
    )
    config = checkout_config()

    assert config.checkout_available is True
    assert package_checkout_rollout_mode(config) == "disabled"
    assert package_checkout_buyer_allowed(1, config=config) is False

    monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_ROLLOUT_MODE", "canary")
    monkeypatch.setenv(
        "OTDZEN_PACKAGE_CHECKOUT_CANARY_BUYER_IDS",
        "1, invalid, 3",
    )
    assert package_checkout_buyer_allowed(1, config=config) is True
    assert package_checkout_buyer_allowed(2, config=config) is False

    monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_ROLLOUT_MODE", "public")
    assert package_checkout_buyer_allowed(2, config=config) is True


def test_canary_checkout_rejects_non_canary_buyer_without_purchase(monkeypatch):
    monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_MODE", "mock")
    monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_ROLLOUT_MODE", "canary")
    monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_CANARY_BUYER_IDS", "1")

    async def scenario(session_factory):
        client = _client()
        allowed = client.post(
            "/api/checkout-sessions",
            headers=_buyer_headers(1),
            json={
                "package_id": "deal_check_pass",
                "idempotency_key": "canary-buyer-allowed",
            },
        )
        denied = client.post(
            "/api/checkout-sessions",
            headers=_buyer_headers(2),
            json={
                "package_id": "deal_check_pass",
                "idempotency_key": "canary-buyer-denied",
            },
        )

        assert allowed.status_code == 200, allowed.text
        assert denied.status_code == 503, denied.text

        async with session_factory() as session:
            purchases = (await session.execute(select(Purchase))).scalars().all()
        assert [purchase.buyer_id for purchase in purchases] == [1]

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_live_checkout_requires_canonical_price_mapping_before_purchase(
    monkeypatch,
):
    monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_MODE", "live")
    monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_ROLLOUT_MODE", "public")
    monkeypatch.setenv(
        "OTDZEN_PACKAGE_CHECKOUT_STRIPE_SECRET_KEY",
        "sk_live_checkout",
    )
    monkeypatch.setenv(
        "OTDZEN_PACKAGE_CHECKOUT_STRIPE_WEBHOOK_SECRET",
        "whsec_live_checkout",
    )

    async def scenario(session_factory):
        response = _client().post(
            "/api/checkout-sessions",
            headers=_buyer_headers(1),
            json={
                "package_id": "deal_check_pass",
                "idempotency_key": "live-price-map-required",
            },
        )

        assert response.status_code == 503, response.text
        assert "Stripe Price is not configured" in response.text
        async with session_factory() as session:
            purchases = (await session.execute(select(Purchase))).scalars().all()
        assert purchases == []

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_disabled_checkout_is_buyer_only_and_does_not_create_purchase(monkeypatch):
    monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_MODE", "disabled")

    async def scenario(session_factory):
        client = _client()
        anonymous = client.post(
            "/api/checkout-sessions",
            headers={"x-otdzen-internal-key": "topsecret"},
            json={
                "package_id": "deal_check_pass",
                "idempotency_key": "checkout-disabled-1",
            },
        )
        assert anonymous.status_code == 401, anonymous.text

        disabled = client.post(
            "/api/checkout-sessions",
            headers=_buyer_headers(1),
            json={
                "package_id": "deal_check_pass",
                "idempotency_key": "checkout-disabled-1",
            },
        )
        assert disabled.status_code == 503, disabled.text

        async with session_factory() as session:
            purchases = (await session.execute(select(Purchase))).scalars().all()
        assert purchases == []

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_mock_checkout_is_idempotent_scoped_and_excludes_other_catalog_items(
    monkeypatch,
):
    monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_MODE", "mock")

    async def scenario(session_factory):
        client = _client()
        checkout_payload = {
            "package_id": "deal_check_pass",
            "idempotency_key": "buyer-1-deal-check-1",
            "vehicle_request_id": 1,
        }
        first = client.post(
            "/api/checkout-sessions",
            headers=_buyer_headers(1),
            json=checkout_payload,
        )
        second = client.post(
            "/api/checkout-sessions",
            headers=_buyer_headers(1),
            json=checkout_payload,
        )
        assert first.status_code == 200, first.text
        assert second.status_code == 200, second.text
        first_payload = first.json()
        second_payload = second.json()
        assert first_payload["purchase"]["id"] == second_payload["purchase"]["id"]
        assert first_payload["purchase"]["status"] == "checkout_created"
        assert first_payload["purchase"]["entitlement_status"] == "pending"
        assert first_payload["external_provider_called"] is False
        assert second_payload["reused"] is True

        purchase_id = first_payload["purchase"]["id"]
        owned = client.get(
            f"/api/purchases/{purchase_id}",
            headers=_buyer_headers(1),
        )
        other_buyer = client.get(
            f"/api/purchases/{purchase_id}",
            headers=_buyer_headers(2),
        )
        assert owned.status_code == 200, owned.text
        assert other_buyer.status_code == 404, other_buyer.text

        conflict = client.post(
            "/api/checkout-sessions",
            headers=_buyer_headers(1),
            json={
                **checkout_payload,
                "package_id": "closing_shield_only",
            },
        )
        assert conflict.status_code == 409, conflict.text

        excluded_statuses = {}
        for package_id in (
            "free_quote_audit",
            "complex_deal_add_on",
            "autopilot_buy",
        ):
            response = client.post(
                "/api/checkout-sessions",
                headers=_buyer_headers(1),
                json={
                    "package_id": package_id,
                    "idempotency_key": f"excluded-{package_id}",
                },
            )
            excluded_statuses[package_id] = response.status_code
        assert excluded_statuses == {
            "free_quote_audit": 400,
            "complex_deal_add_on": 400,
            "autopilot_buy": 409,
        }

        monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_MODE", "test")
        monkeypatch.setenv(
            "OTDZEN_PACKAGE_CHECKOUT_STRIPE_SECRET_KEY",
            "sk_test_checkout",
        )
        monkeypatch.setenv(
            "OTDZEN_PACKAGE_CHECKOUT_STRIPE_WEBHOOK_SECRET",
            "whsec_test_checkout",
        )
        changed_mode = client.post(
            "/api/checkout-sessions",
            headers=_buyer_headers(1),
            json=checkout_payload,
        )
        assert changed_mode.status_code == 409, changed_mode.text

        async with session_factory() as session:
            purchases = (await session.execute(select(Purchase))).scalars().all()
        assert len(purchases) == 1

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_signed_webhook_rejects_catalog_amount_currency_livemode_and_scope(
    monkeypatch,
):
    secret = "whsec_package_checkout"
    monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_MODE", "mock")
    monkeypatch.setenv(
        "OTDZEN_PACKAGE_CHECKOUT_STRIPE_WEBHOOK_SECRET",
        secret,
    )

    async def scenario(session_factory):
        client = _client()
        created = client.post(
            "/api/checkout-sessions",
            headers=_buyer_headers(1),
            json={
                "package_id": "deal_check_pass",
                "idempotency_key": "strict-checkout-validation",
            },
        )
        assert created.status_code == 200, created.text

        async with session_factory() as session:
            purchase = (await session.execute(select(Purchase))).scalar_one()
            base_snapshot = dict(purchase.package_snapshot_json)

        cases = (
            (
                "evt_wrong_amount",
                {"amount_total": 1},
                False,
                "amount_mismatch",
            ),
            (
                "evt_wrong_currency",
                {"currency": "cad"},
                False,
                "currency_mismatch",
            ),
            (
                "evt_wrong_scope",
                {
                    "metadata": {
                        **_checkout_event(
                            purchase,
                            event_id="unused",
                        )["data"]["object"]["metadata"],
                        "buyer_id": "2",
                    }
                },
                False,
                "scope_mismatch",
            ),
            (
                "evt_wrong_livemode",
                {},
                True,
                "livemode_mismatch",
            ),
            (
                "evt_not_paid",
                {"payment_status": "unpaid"},
                False,
                "payment_not_paid",
            ),
        )
        for event_id, overrides, livemode, expected_reason in cases:
            response = _post_event(
                client,
                _checkout_event(
                    purchase,
                    event_id=event_id,
                    object_overrides=overrides,
                    livemode=livemode,
                ),
                secret,
            )
            assert response.status_code == 200, response.text
            assert response.json()["processed"] is False
            assert response.json()["reason"] == expected_reason

        async with session_factory() as session:
            purchase = (await session.execute(select(Purchase))).scalar_one()
            purchase.package_snapshot_json = {
                key: value
                for key, value in base_snapshot.items()
                if key != "entitlements"
            }
            await session.commit()
        catalog_rejected = _post_event(
            client,
            _checkout_event(purchase, event_id="evt_catalog_mismatch"),
            secret,
        )
        assert catalog_rejected.status_code == 200, catalog_rejected.text
        assert catalog_rejected.json()["reason"] == "catalog_mismatch"

        async with session_factory() as session:
            purchase = (await session.execute(select(Purchase))).scalar_one()
            assert purchase.status == "checkout_created"
            assert purchase.entitlement_status == "pending"
            events = (
                await session.execute(select(PurchaseProviderEvent))
            ).scalars().all()
        assert len(events) == 6
        assert all(event.status == "rejected" for event in events)
        assert all(
            event.payload_summary_json["raw_sensitive_payload_stored"] is False
            for event in events
        )

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))


def test_only_paid_event_grants_and_refund_revocation_wins_over_late_paid(
    monkeypatch,
):
    secret = "whsec_package_checkout"
    monkeypatch.setenv("OTDZEN_PACKAGE_CHECKOUT_MODE", "mock")
    monkeypatch.setenv(
        "OTDZEN_PACKAGE_CHECKOUT_STRIPE_WEBHOOK_SECRET",
        secret,
    )

    async def scenario(session_factory):
        client = _client()
        created = client.post(
            "/api/checkout-sessions",
            headers=_buyer_headers(1),
            json={
                "package_id": "closing_shield_only",
                "idempotency_key": "closing-shield-paid-only",
                "vehicle_request_id": 1,
            },
        )
        assert created.status_code == 200, created.text

        async with session_factory() as session:
            purchase = (await session.execute(select(Purchase))).scalar_one()
            assert (
                purchase.package_snapshot_json["entitlements"][
                    "document_scan_limit"
                ]
                is None
            )

        paid_event = _checkout_event(purchase, event_id="evt_purchase_paid")
        paid = _post_event(client, paid_event, secret)
        duplicate = _post_event(client, paid_event, secret)
        assert paid.status_code == 200, paid.text
        assert paid.json()["processed"] is True
        assert paid.json()["purchase"]["status"] == "paid"
        assert paid.json()["purchase"]["entitlement_status"] == "active"
        assert duplicate.status_code == 200, duplicate.text
        # Re-signing across a one-second timestamp boundary can pass the
        # signature replay guard and reach the durable event-id guard instead.
        assert duplicate.json()["reason"] in {"duplicate_replay", "duplicate_event"}

        refund_event = {
            "id": "evt_purchase_refunded",
            "type": "charge.refunded",
            "livemode": False,
            "data": {
                "object": {
                    "object": "charge",
                    "id": "ch_purchase_refunded",
                    "livemode": False,
                    "payment_intent": f"pi_purchase_{purchase.id}",
                    "amount": purchase.amount_cents,
                    "amount_refunded": purchase.amount_cents,
                    "currency": purchase.currency,
                }
            },
        }
        refunded = _post_event(client, refund_event, secret)
        assert refunded.status_code == 200, refunded.text
        assert refunded.json()["purchase"]["status"] == "refunded"
        assert refunded.json()["purchase"]["entitlement_status"] == "revoked"

        late_paid = _post_event(
            client,
            _checkout_event(purchase, event_id="evt_late_purchase_paid"),
            secret,
        )
        assert late_paid.status_code == 200, late_paid.text
        assert late_paid.json()["reason"] == "permanent_revocation_preserved"
        assert late_paid.json()["purchase"]["status"] == "refunded"
        assert late_paid.json()["purchase"]["entitlement_status"] == "revoked"

        for event_id, event_type in (
            ("evt_late_purchase_failed", "checkout.session.async_payment_failed"),
            ("evt_late_purchase_expired", "checkout.session.expired"),
        ):
            late_terminal = _post_event(
                client,
                _checkout_event(
                    purchase,
                    event_id=event_id,
                    event_type=event_type,
                ),
                secret,
            )
            assert late_terminal.status_code == 200, late_terminal.text
            assert (
                late_terminal.json()["reason"]
                == "permanent_revocation_preserved"
            )
            assert late_terminal.json()["purchase"]["status"] == "refunded"
            assert (
                late_terminal.json()["purchase"]["entitlement_status"]
                == "revoked"
            )

        async with session_factory() as session:
            purchase = (await session.execute(select(Purchase))).scalar_one()
            events = (
                await session.execute(select(PurchaseProviderEvent))
            ).scalars().all()
        assert purchase.status == "refunded"
        assert purchase.entitlement_status == "revoked"
        assert len(events) == 5
        assert all(event.status == "processed" for event in events)

    asyncio.run(_run_with_db(monkeypatch, _seed_ready_context, scenario))
