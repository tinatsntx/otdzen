# Billing / Checkout Safety Gate v4

## Purpose

OTDZEN has a real Stripe Checkout surface for its one-time launch packages. It is
**dormant by default**: deployment configuration must keep
`OTDZEN_PACKAGE_CHECKOUT_MODE=disabled` until the owner explicitly enables the
package checkout mode. This is a release dial, not a reason to remove checkout
or entitlement code.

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

Paying OTDZEN does not authorize a dealer deposit, card charge, payment hold,
credit application, title action, trade transfer, contract, signature, or
identity release. Those remain explicit buyer-approval decisions enforced by
policy middleware.

## Verification

Run the safety gate after billing changes:

```powershell
python -m services.evaluation.billing_checkout_boundary
pnpm audit:billing-boundary
```

The gate fails if a client can become price-authoritative, the checkout default
is enabled, a Stripe checkout webhook lacks signature validation or durable
idempotency, a webhook is exposed through the browser proxy, or a billing change
weakens the buyer approval boundary.
