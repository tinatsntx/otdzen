# Billing / Checkout Safety Gate v4

## Purpose

OTDZEN has a real Stripe Checkout surface for its one-time launch packages. It is
limited to Deal Check Pass (`$19`) and Closing Shield Only (`$29`). Autopilot
Buy (`$99`) remains waitlist-only with its dedicated checkout disabled.

Stripe is the only approved billing provider. Checkout uses Stripe Checkout
Sessions at API version `2026-02-25.clover`; OTDZEN never collects or stores raw
card data.

## Safe Live Contract

- `packages/core/launch_pricing.json` is the server-authoritative catalog for
  package identity, amount, currency, and entitlement scope. The browser may
  choose a package ID but cannot choose a price or entitlement.
- `POST /api/checkout-sessions` creates an authenticated buyer checkout only
  after resolving that package from the catalog. `GET /api/purchases/{purchase_id}`
  is buyer-scoped.
- `POST /api/webhooks/stripe/checkout` is direct to the API, never browser
  proxied. It validates the Stripe signature against the raw request body before
  reading the event.
- Provider event IDs and buyer checkout idempotency keys are durable unique,
  idempotent records. Replayed webhooks and retried checkout requests must not
  grant an entitlement twice.
- A paid purchase records a catalog snapshot and can unlock only its purchased
  entitlement. Entitlement limits resolve from that immutable purchase snapshot,
  not a later catalog edit; a missing limit fails closed and only an explicit
  `null` document-scan limit means unlimited. Refund or revocation events are
  applied under a purchase row lock before access is removed. Generic checkout
  deliberately excludes `autopilot_buy` while its separate activation ledger
  remains authoritative.
- Live package checkout requires `OTDZEN_PACKAGE_CHECKOUT_MODE=live`,
  `OTDZEN_PACKAGE_ENTITLEMENT_ENFORCEMENT_ENABLED=true`, a live Stripe secret,
  `OTDZEN_PACKAGE_CHECKOUT_STRIPE_WEBHOOK_SECRET`, and an
  `OTDZEN_PACKAGE_CHECKOUT_STRIPE_PRICE_IDS_JSON` map containing only
  `deal_check_pass` and `closing_shield_only`.
- Before public opening, `OTDZEN_PACKAGE_CHECKOUT_ROLLOUT_MODE=canary` and
  `OTDZEN_PACKAGE_CHECKOUT_CANARY_BUYER_IDS` restrict both checkout creation and
  entitlement enforcement to a buyer-scoped canary. Live mode fails closed when
  the rollout mode or canonical Stripe Price mapping is missing.

Paying OTDZEN does not authorize a dealer deposit, card charge, payment hold,
credit application, title action, trade transfer, contract, signature, or
identity release. Those remain explicit buyer-approval decisions enforced by
policy middleware.

## Refund verification

Before changing the rollout mode from `canary` to `public`, complete a Stripe
test-mode purchase for each live package contract, observe the signed paid
webhook, prove the entitlement gate opens, issue a full test-mode refund, and
observe `charge.refunded` revoke the entitlement. The post-refund gate must
return `402 entitlement_required`. The purchase and provider-event rows remain
immutable audit evidence; do not delete them after the canary.

The live account readiness probe creates and cancels an unpaid Checkout Session
whose line item uses the configured live Price ID. Test card details must never
be entered in live mode. Autopilot checkout stays disabled throughout.

## Verification

Run the safety gate after billing changes:

```powershell
python -m services.evaluation.billing_checkout_boundary
pnpm audit:billing-boundary
```

The gate fails if a client can become price-authoritative, a package outside the
two-package rollout reaches generic checkout, a Stripe checkout webhook lacks
signature validation or durable idempotency, a webhook is exposed through the
browser proxy, or a billing change weakens the buyer approval boundary.
