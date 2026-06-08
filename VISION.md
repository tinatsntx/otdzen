# OTDZEN Vision

OTDZEN is the policy-controlled AI buying desk for new-car buyers. It turns dealer chaos into clean out-the-door decisions by collecting exact buyer intent, getting itemized digital quotes, normalizing every quote into comparable economics, negotiating inside buyer-approved boundaries, and escalating only when the buyer must make a real financial or legal decision.

The product is not a generic chatbot, lead marketplace, broker network, or hidden human concierge. It is a buyer-side transaction agent with structured economics, durable evidence, and a deterministic policy layer before any outward-facing action.

## North star

A buyer should be able to say what vehicle they want, set a target and walk-away OTD, authorize a digital buying desk, and stay calm while OTDZEN compares dealers on the only number that matters: verified clean out-the-door total.

Success looks like this:

- the buyer sees the true OTD number, not a vague advertised price
- dealer add-ons, doc fees, tax, registration, rebates, and financing conditions are separated cleanly
- the system can ask dealers for itemized quotes and clarifications through approved digital channels
- counters are based only on verified evidence and buyer strategy
- money, credit, title, trade, deposit, contract, identity-release, and signature steps always stop for buyer approval
- every message, quote, policy decision, approval, and state transition leaves an audit trail

## Product doctrine

1. **Buyer loyalty is the business model.** OTDZEN is buyer-paid and dealer-independent. No dealer kickbacks, hidden lead resale, or incentive layer may override buyer economics.
2. **Clean OTD is the source of truth.** The leaderboard must compare verified out-the-door totals, not MSRP discounts, monthly payments, or non-comparable dealer claims.
3. **Policy before prose.** No LLM, template, workflow, or provider sends directly. Planned actions pass through policy, approval, launch-eligibility, and audit gates.
4. **Autonomy does not mean recklessness.** The system can negotiate inside pre-authorized buyer strategy, but anything that moves money, credit, legal obligation, title, trade, deposit, contract, signature, or buyer identity is blocked until the buyer approves.
5. **Transparency beats impersonation.** OTDZEN may mask direct buyer contact details, but must not pretend to be a human buyer, salesperson, dealer employee, or attorney.
6. **Evidence compounds.** Dealer behavior, response times, fee patterns, quotes, counter outcomes, policy decisions, and approval outcomes become structured product data.
7. **No silent human negotiator.** The service loop should not depend on a production human operator negotiating on behalf of the buyer. Operator tooling is for review, release control, and safety gates unless explicitly changed later.

## V1 boundaries

In scope:

- new-car purchase workflows
- buyer auth, dashboard, vehicle request creation, quote upload, normalized quote parsing, compare table, approval center, audit trail
- email-first dealer conversation model
- webform and webchat preparation where policy and preservation boundaries are respected
- policy-gated Autopilot readiness, target review, envelope preview, preflight, and no-op execution rehearsal
- versioned prompts, DTOs, migrations, tests, seed data, and eval fixtures

Out of scope unless a later approved issue explicitly changes the boundary:

- used-car condition underwriting
- autonomous outbound voice negotiation
- dealer-side CRM features
- financing marketplace or lender matching
- deposit authorization without explicit buyer action
- credit application submission without explicit buyer action
- contract, title, trade transfer, signature, or identity-release without explicit buyer action
- live provider execution that bypasses provider manifests, policy, buyer approval, no-outbound regression proof, and launch review

## Architecture posture

Build OTDZEN as a workflow product, not a bundle of one-off screens.

- **Frontend:** Next.js, TypeScript, authenticated buyer console, quote upload, compare table, approval center, timelines, operator review surfaces.
- **Backend:** FastAPI, Postgres, migrations, service boundaries, strict DTOs, typed schemas, audit events, deterministic fallbacks for tests.
- **Core services:** ingest, quote normalization, pricing/leaderboard, messaging, orchestrator, policy, evaluation, audit, analytics.
- **Artifacts:** preserve raw quotes, screenshots, emails, policy decisions, approval decisions, provider proofs, and evidence snapshots.
- **Evaluation:** every parser, policy, pricing, or Autopilot change should add or update a deterministic test or golden fixture.

## The OTDZEN goal loop

Every Codex pass should be a loop with a thing that can say no. A loop without a failing test, type check, policy gate, migration constraint, eval fixture, or side-effect proof is just the agent agreeing with itself.

Use this loop for each task:

1. **Name the buyer outcome.** State the specific user-visible improvement in one sentence.
2. **Read the current state.** Inspect `VISION.md`, `README.md`, relevant docs, schemas, services, routes, migrations, and tests before editing.
3. **Find the smallest vertical slice.** Prefer one end-to-end slice over broad refactors.
4. **Add pushback first or alongside the change.** Add a test, type, policy rule, migration constraint, eval fixture, or no-side-effect assertion that can block bad work.
5. **Implement behind the right boundary.** Respect v1 scope, launch eligibility, provider manifests, buyer approval gates, and audit logging.
6. **Prove it.** Run the narrowest relevant validation plus any existing guardrail suite for the touched area.
7. **Leave a handoff.** Summarize changed files, validation, policy/approval impact, side-effect proof, risks, and the next loop.

## Default Codex handoff prompt

Use this when starting a new coding pass:

```text
You are Codex working on OTDZEN. Read VISION.md first, then inspect the current repository before editing.

Goal: <one clear buyer or operator outcome>

Run one goal loop:
1. Identify the smallest production-oriented vertical slice that advances the goal.
2. Preserve existing runtime surfaces unless the task explicitly asks to remove them.
3. Add or update the mechanism that can say no: tests, type checks, policy checks, migration constraints, eval fixtures, or no-side-effect proofs.
4. Implement with strict typing, clear services, DTO/schema validation, migrations when data changes, and audit events for meaningful state transitions.
5. Keep outbound-looking work preview-only or no-op unless live execution is explicitly approved by policy, provider manifest, buyer approval, launch eligibility, and release review.
6. Do not build used-car condition underwriting or autonomous voice features for v1.
7. Run focused validation and report exact commands, results, files changed, policy impact, side-effect impact, and the next recommended loop.
```

## PR contract

Every PR should answer:

- What buyer/operator outcome changed?
- What files and services changed?
- What can now say no?
- What validation ran?
- What policy, approval, launch-eligibility, or provider-manifest behavior changed?
- Did the change create any outbound side effects, payment side effects, dealer contact, live provider calls, or buyer-sensitive actions?
- What is the next smallest loop?

## Definition of good work

Good OTDZEN work makes the buyer calmer, the economics clearer, and the system safer. It reduces ambiguity, adds evidence, respects approval boundaries, and makes the next action easier to validate.
