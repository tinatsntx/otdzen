# Billing / Checkout Boundary Gate v1

## Purpose

This gate records the current OTDZEN launch-pricing and billing boundary.
It is a design and release-safety guardrail only. No checkout or payment
collection is implemented by this gate.

Planned billing provider: Stripe.

Stripe is the intended provider for a later checkout milestone. This design gate
does not add Stripe dependencies, Stripe env vars, Stripe checkout routes,
Stripe payment intents, hosted checkout, webhooks, or card collection.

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

The gate checks canonical launch pricing, public pricing consumers, package and
Python dependencies, Render/example env files, API and web route surfaces,
current-phase Stripe runtime signatures, non-Stripe provider signatures,
approval-sensitive money movement invariants, and this documentation.

## Out Of Scope Until Explicit Approval

- Stripe checkout session creation
- Payment intent creation
- Card collection
- Hosted payment links
- Billing provider webhooks
- Refund or dispute automation
- Any buyer money movement without explicit buyer approval
