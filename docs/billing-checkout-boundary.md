# Billing / Checkout Boundary Gate v2

## Purpose

This gate records the current OTDZEN launch-pricing and billing boundary.
It is a design and release-safety guardrail only. No checkout or payment
collection is implemented by this gate.

Planned billing provider: Stripe.

Stripe is the intended provider for a later checkout milestone. This design gate
does not add Stripe dependencies, Stripe env vars, Stripe checkout routes,
Stripe payment intents, hosted checkout, webhooks, or card collection.

## Future Stripe Contract

The canonical static pricing file now carries a non-executing future checkout
contract:

- Provider: Stripe.
- Stripe API version to use when implementation is approved:
  `2026-02-25.clover`.
- Recommended future surface: Checkout Sessions for on-session, one-time
  package payments.
- Future mode: `payment`, not recurring subscription billing.
- Eligible paid items when approved: Deal Check Pass, Closing Shield Only,
  Autopilot Buy, and the later Complex Deal Add-On.

The contract is deliberately not executable. During this phase it blocks Stripe
dependency installation, Stripe environment variables, checkout routes, webhook
routes, checkout session creation, payment intent creation, card collection,
payment collection, and entitlement enforcement.

No checkout session is created, no payment is collected, and no entitlement
changes until a buyer-facing offer and checkout implementation is explicitly
approved.

## Source Of Truth

- Public launch pricing lives in `packages/core/launch_pricing.json`.
- Public homepage and structured-data pricing must consume
  `apps/web/src/lib/launch-pricing.ts`.
- Existing `subscription_tier` and `services/billing/membership.py` values are
  operational entitlement buckets for buyer records. They are not public launch
  pricing copy.

## Current Boundary

- Launch packages are one-time per vehicle.
- Stripe is the only planned billing provider.
- No active Stripe checkout runtime exists yet.
- No checkout or payment collection is implemented.
- No entitlement enforcement is implemented from checkout state.
- Founding access interest capture is allowed because it records package
  interest only; it does not create checkout sessions, payment intents, card
  collection, payment collection, subscriptions, or entitlement changes.
- No non-Stripe payment provider dependency, route, env var, or runtime is
  present.
- Browser payment permission remains disabled through the public web security
  header.
- Money movement still requires explicit buyer approval.

## Verification

Run the local gate:

```powershell
python -m services.evaluation.billing_checkout_boundary
pnpm audit:billing-boundary
```

The gate checks canonical launch pricing, the future Stripe Checkout Sessions
contract, public pricing consumers, package and Python dependencies,
Render/example env files, API and web route surfaces, current-phase Stripe
runtime signatures, non-Stripe provider signatures, approval-sensitive money
movement invariants, and this documentation.

## Out Of Scope Until Explicit Approval

- Stripe checkout session creation
- Payment intent creation
- Card collection
- Hosted payment links
- Billing provider webhooks
- Checkout-driven entitlement enforcement
- Refund or dispute automation
- Any buyer money movement without explicit buyer approval
