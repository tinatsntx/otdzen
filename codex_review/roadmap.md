# OTDZEN Recommended Roadmap

## Priority Order

If the goal is to make OTDZEN feel 1000x better, the roadmap should optimize for:

1. fastest proof of value
2. deepest trust moat
3. compounding data moat
4. operational reliability
5. measurable business loops

## Phase 0: Immediate Ship Fixes

These are not product reinventions. They are production-hardening items that reduce avoidable drift.

### 0.1 Align Twilio webhook defaults with the real live API host

Why:

- repo defaults currently point at `https://api.otdzen.com`
- reachable production host is currently `https://api.otdzen.app`
- future deploys should not revert to a dead webhook base URL

### 0.2 Keep internal QA/demo traffic hidden from live buyer/operator views

Why:

- synthetic data erodes trust fast in operations surfaces
- the app already leans heavily on visible queue confidence

## Phase 1: Public Quote Teardown

### Status

Shipped on the existing public `/audit` route.

### Product

- paste dealer email
- upload screenshot / PDF / forwarded `.eml`
- instant output:
  - clean OTD
  - fee stack
  - suspicious items
  - MSRP basis
  - comparable vs suspicious judgment
  - exact reply draft

### Why this is first

- highest conversion leverage
- fastest “saved me money” moment
- perfect use of the existing parser/pricing stack
- converts articles into a tool, not just content marketing

### What landed

- public paste/upload quote audit before auth
- normalized economics with confidence and evidence
- low-confidence clarification instead of forced totals
- copyable recommended reply
- import path from public audit into the buyer workspace
- dealer signal persistence from public audit results

### Follow-on work

- richer PDF/image evidence spans
- stronger dealer-name resolution
- deeper signed-in import flow that can bootstrap a request from the audit seed with less manual cleanup

## Phase 2: Closing Shield

### Goal

Extend OTDZEN from quote intelligence to signing-stage protection.

### Product

- upload buyer’s order / lease worksheet / RIC / F&I menu
- diff against negotiated state
- flag:
  - APR markup
  - term stretching
  - changed down payment
  - changed fees
  - add-on insertion
  - rebate drift
  - trade-value changes
- require explicit final approval on material variance

### Why this matters

- biggest trust moat
- hardest part for buyers to self-audit
- makes OTDZEN protect the buyer all the way to signature

### Code hotspots

- new contract/paperwork models in `packages/db/models.py`
- policy/approval layer in `services/policy/middleware.py`
- request detail + approval UI in `apps/web/src/app/app/requests/[id]/page.tsx`

## Phase 3: Dealer Truth Layer

### Goal

Turn dealer interactions into a compounding intelligence asset.

### Product

- per-dealer trust profile
- written-quote reliability
- add-on patterns
- normal doc fee by market
- finance-office behavior
- response speed and channel success
- store group rollups

### Why this matters

- strongest compounding moat after closing shield
- improves routing, pricing guidance, and buyer leverage

### Code hotspots

- `packages/db/models.py`
- `services/orchestrator/sourcing.py`
- `services/messaging/*`
- dealer/admin UI views

## Phase 4: Supply Intelligence

### Goal

Make OTDZEN smarter about what to buy next, not just how to negotiate the current quote.

### Product

- exact-unit and near-equivalent unit suggestions
- in-transit awareness
- trim/package substitution
- radius expansion based on real supply
- pressure score combining inventory + dealer behavior

### Why this matters

- lets OTDZEN create leverage instead of only analyzing dealer behavior
- gives buyers actionable alternatives before they overpay

### Code hotspots

- `services/orchestrator/inventory.py`
- local-market helpers in `packages/core`
- request creation / compare UI

## Phase 5: Instrumentation, Billing, and Proof

### Goal

Make the product measurable and monetizable.

### Product / system

- conversion instrumentation
- outcome metrics by request/dealer/channel
- saved-money proof trails
- real billing/subscription integration
- subscriber lifecycle events

### Why this matters

- supports pricing
- supports operator prioritization
- supports investor/founder confidence
- supports a public “proof of value” loop

### Code hotspots

- `services/billing/membership.py`
- buyer signup/subscriber flows
- API events and audit surfaces

## Sequence Recommendation

If the team can only do three major things next, do them in this order:

1. Public quote teardown
2. Closing Shield
3. Dealer truth layer

That sequence gives OTDZEN:

- faster acquisition
- deeper trust
- stronger moat

without abandoning the good operational backbone that is already in place.
