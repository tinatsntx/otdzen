# Billing / Checkout Boundary Gate v3

## Purpose

This gate records the current OTDZEN launch-pricing and billing boundary.
Public launch packages remain one-time, package-driven, and checkout-design-gated.

Planned and approved billing provider: Stripe.

The approved runtime scope is narrow: Founding Autopilot Beta may use a disabled-by-default Stripe activation gate for live Autopilot eligibility. Generic checkout, public package payment, subscription billing, non-Stripe payment providers, card collection in the app, and checkout-driven entitlement changes remain blocked. No non-Stripe payment provider is approved for runtime, route, dependency, or env configuration.

## Public Launch Pricing Contract

The canonical static pricing file still carries a non-executing future checkout contract:

- Provider: Stripe.
- Stripe API version: `2026-02-25.clover`.
- Recommended future surface: Checkout Sessions for on-session, one-time package payments.
- Future mode: `payment`, not recurring subscription billing.
- Eligible paid items when approved: Deal Check Pass, Closing Shield Only, Autopilot Buy, and the later Complex Deal Add-On.

That public package contract is deliberately not executable. It blocks Stripe dependency installation, generic checkout routes, generic webhook routes, public package checkout session creation, payment intent creation for public packages, card collection, payment collection for launch-interest forms, and entitlement enforcement.

## Approved Autopilot Activation Gate

Founding Autopilot Beta adds a durable `AutopilotActivationPayment` record and an activation-payment state machine:

- `not_started`
- `checkout_created`
- `authorized`
- `paid`
- `refunded`
- `credit_issued`
- `expired`
- `failed`

Live Autopilot execution requires `authorized` or `paid`, buyer-approved target scope, final readiness, state/channel allowlists, provider flags, provider approval evidence, idempotency, and all no-outbound safety checks. The default environment keeps the gate disabled, live outreach disabled, and the global Autopilot kill switch on.

Allowed Stripe runtime is limited to:

- `/api/vehicle-requests/{request_id}/autopilot-payment-gate`
- `/api/vehicle-requests/{request_id}/autopilot-payment-gate/checkout`
- `/api/webhooks/stripe/autopilot-activation`
- `/api/admin/autopilot-outreach-runs/{run_id}/live-execution/run`

No raw card data, provider secrets, or raw webhook payloads are stored in audit or product events.
Money movement still requires explicit buyer approval.

## Source Of Truth

- Public launch pricing lives in `packages/core/launch_pricing.json`.
- Public homepage and structured-data pricing must consume `apps/web/src/lib/launch-pricing.ts`.
- Autopilot activation payment state lives in `autopilot_activation_payments`.
- Existing `subscription_tier` and `services/billing/membership.py` values are operational entitlement buckets for buyer records. They are not public launch pricing copy.

## Verification

Run the local gate:

```powershell
python -m services.evaluation.billing_checkout_boundary
pnpm audit:billing-boundary
```

The gate checks canonical launch pricing, the future Stripe Checkout Sessions contract, public pricing consumers, package and Python dependencies, Render/example env files, API and web route surfaces, approved Autopilot activation runtime scope, non-Stripe provider signatures, approval-sensitive money movement invariants, and this documentation.

## Still Out Of Scope Until Explicit Approval

- Public package checkout session creation
- Public launch-interest payment collection
- Card entry or card collection in the OTDZEN web app
- Hosted payment links
- Generic billing provider webhooks
- Checkout-driven entitlement enforcement
- Refund or dispute automation beyond the documented Autopilot beta policy state
- Any dealer outreach without buyer-approved targets, message scope, payment gate completion, final readiness, allowlists, provider approval, and policy middleware
- Any buyer money, credit, title, trade, deposit, contract, or signature action without explicit buyer approval
