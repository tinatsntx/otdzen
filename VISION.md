# OTDZEN Vision

OTDZEN is the policy-controlled AI buying desk for new-car buyers. It turns dealer chaos into clean out-the-door decisions by collecting exact buyer intent, getting itemized digital quotes, normalizing every quote into comparable economics, negotiating inside buyer-approved boundaries, and escalating only when the buyer must make a real financial or legal decision.

The product is not a generic chatbot, lead marketplace, broker network, or hidden human concierge. It is a buyer-side transaction agent with structured economics, durable evidence, and a deterministic policy layer before any outward-facing action.

## North star

A buyer should be able to say what vehicle they want, set a target and walk-away OTD, authorize a digital buying desk, and stay calm while OTDZEN compares dealers on the only number that matters: verified clean out-the-door total.

Success looks like this:

- the buyer sees the true OTD number, not a vague advertised price
- dealer add-ons, doc fees, tax, registration, rebates, and financing conditions are separated cleanly
- the system asks dealers for itemized quotes and clarifications through approved digital channels
- counters use verified evidence and buyer strategy only
- the buyer approves every money, credit, title, trade, deposit, contract, identity-release, and signature step before it happens
- every message, quote, policy decision, approval, and state transition leaves an audit trail

## Product doctrine

1. **Buyer loyalty is the business model.** OTDZEN is buyer-paid and dealer-independent. No dealer kickbacks, hidden lead resale, or incentive layer may override buyer economics.
2. **Clean OTD is the source of truth.** The leaderboard compares verified out-the-door totals, not MSRP discounts, monthly payments, or non-comparable dealer claims.
3. **Policy before prose.** No LLM, template, workflow, or provider sends directly. Planned actions pass through policy, approval, launch-eligibility, and audit gates.
4. **Autonomy does not mean recklessness.** OTDZEN can negotiate inside pre-authorized buyer strategy, but anything that moves money, credit, legal obligation, title, trade, deposit, contract, signature, or buyer identity is blocked until buyer approval.
5. **Transparency beats impersonation.** OTDZEN may mask direct buyer contact details, but must not pretend to be a human buyer, salesperson, dealer employee, or attorney.
6. **Evidence compounds.** Dealer behavior, response times, fee patterns, quotes, counter outcomes, policy decisions, and approval outcomes become structured product data.
7. **No silent human negotiator.** The service loop should not depend on a production human operator negotiating for the buyer. Operator tooling is for review, release control, and safety gates unless a later approved task changes that boundary.

## V1 boundaries

In scope:

- new-car purchase workflows
- buyer auth, dashboard, vehicle request creation, quote upload, normalized quote parsing, compare table, approval center, audit trail
- email-first dealer conversation model
- webform and webchat preparation where policy and preservation boundaries are respected
- policy-gated Autopilot readiness, target review, envelope preview, preflight, and no-op execution rehearsal
- versioned prompts, DTOs, migrations, tests, seed data, and eval fixtures

Out of scope unless a later approved task explicitly changes the boundary:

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
- **Core services:** ingest, quote normalization, pricing, leaderboard, messaging, orchestrator, policy, evaluation, audit, analytics.
- **Artifacts:** preserve raw quotes, screenshots, emails, policy decisions, approval decisions, provider proofs, and evidence snapshots.
- **Evaluation:** every parser, policy, pricing, or Autopilot change should add or update a deterministic test, golden fixture, type check, migration check, or no-side-effect proof.

## Codex source-control rules

Codex must work directly from `main` and push directly to `origin/main`.

Required git discipline for every coding pass:

1. Start from main only:
   ```bash
   git fetch origin
   git checkout main
   git pull --ff-only origin main
   ```
2. Do not create a branch.
3. Do not open a PR.
4. Do not leave work only in local files.
5. Run the relevant tests, type checks, migrations, builds, smoke audits, and guardrail/eval suites for the touched area.
6. If a validation cannot run because the environment is missing a secret, service, dependency, or external credential, record the exact command attempted and the exact blocker. Do not claim it passed.
7. After validation, commit on `main` with a clear message:
   ```bash
   git status --short
   git add <changed-files>
   git commit -m "<type(scope): concise outcome>"
   ```
8. Push the committed work to `origin/main`:
   ```bash
   git push origin main
   ```
9. End with a handoff that includes commit SHA, files changed, validation commands/results, policy impact, approval impact, side-effect impact, and next smallest loop.

## Multi-agent operating model

Use multiple agents when the task has separable planning, implementation, validation, and review work. Keep one lead agent responsible for source-control state, final integration, test selection, commit, push, and handoff.

Agent roles:

- **Lead:** owns main, task split, final patch, validation, commit, push, and handoff
- **Scout:** reads current code, docs, schemas, tests, migrations, and risks before edits
- **Builder:** implements the smallest vertical slice behind existing boundaries
- **Tester:** runs focused tests, type checks, migrations, builds, smoke audits, and evals
- **Reviewer:** checks policy, approval, side effects, data exposure, and user-visible copy

Multi-agent rules:

- Every agent goal must be under 400 characters.
- Every loop brief must be under 400 characters.
- Support agents may inspect, reason, and propose patches.
- The lead agent must serialize edits and own the final commit.
- No agent may create a branch or PR.
- No agent may push untested work.
- If agents disagree, the test, type check, policy gate, migration, eval, or side-effect proof wins.

## The OTDZEN goal loop

Every Codex pass should be a loop with a thing that can say no. A loop without a failing test, type check, policy gate, migration constraint, eval fixture, or side-effect proof is just the agent agreeing with itself.

Keep each `Goal:` line under 400 characters. Keep each `Loop:` line under 400 characters.

Use this loop for each task:

1. **Name the buyer outcome.** State the user-visible improvement in one sentence.
2. **Read the current state.** Inspect `vision.md`, `README.md`, relevant docs, schemas, services, routes, migrations, tests, and fixtures before editing.
3. **Find the smallest vertical slice.** Prefer one end-to-end slice over broad refactors.
4. **Add pushback first or alongside the change.** Add a test, type check, policy rule, migration constraint, eval fixture, or no-side-effect assertion that can block bad work.
5. **Implement behind the right boundary.** Respect v1 scope, launch eligibility, provider manifests, buyer approval gates, audit logging, and channel safety boundaries.
6. **Test everything touched.** Run focused tests for the changed surface plus relevant type checks, migrations, builds, smoke audits, and guardrail/evaluation suites. For broad changes, run the full available local suite.
7. **Commit and push.** Commit directly on `main` and push to `origin/main` after validation.
8. **Leave a handoff.** Summarize changed files, validation, policy/approval impact, side-effect proof, risks, and the next loop.

## Codex handoff prompt

Use this when starting a coding pass:

```text
You are Codex working on OTDZEN. Read vision.md first, then inspect the repo before editing.

Goal: <under 400 chars; one buyer/operator outcome>
Loop: <under 400 chars; smallest slice plus what can say no>

Hard rules:
- Use multiple agents for scout/build/test/review when useful.
- One lead agent owns final integration.
- Work on main only.
- Do not create branches.
- Do not open PRs.
- Start with: git fetch origin && git checkout main && git pull --ff-only origin main
- Preserve existing runtime surfaces unless asked to remove them.
- Add pushback: tests, type checks, policy checks, migrations, evals, or no-side-effect proof.
- Keep outbound-looking work preview-only or no-op unless live execution is approved by policy, provider manifest, buyer approval, launch eligibility, and release review.
- Do not build used-car condition underwriting or autonomous voice features for v1.
- Run all relevant validation for touched code.
- If validation cannot run, record the exact command and blocker.
- Commit on main and push to origin/main.
- Handoff with commit SHA, changed files, validation, policy impact, approval impact, side-effect impact, risks, and next loop.
```

## Agent task card template

Use this for every agent. Keep each field under 400 characters.

```text
Agent: <Lead|Scout|Builder|Tester|Reviewer>
Goal: <under 400 chars>
Loop: <under 400 chars>
Can say no: <test/type/policy/migration/eval/side-effect proof>
Files: <expected files or directories>
Handoff: <finding, patch, validation result, or blocker>
```

Example:

```text
Agent: Tester
Goal: Prove the public quote audit import creates no dealer outreach or payment side effects.
Loop: Run focused public conversion and no-outbound checks; report exact commands and blockers.
Can say no: public launch conversion audit plus forbidden side-effect assertions.
Files: services/evaluation, tests/fixtures, README.md
Handoff: Commands, pass/fail, blockers, and next smallest loop.
```

## Direct-main handoff contract

OTDZEN does not use PR handoff for Codex loops unless a human explicitly changes this rule. Replace PR summaries with direct-main commit handoffs.

Every direct-main handoff should answer:

- What buyer/operator outcome changed?
- What files and services changed?
- What can now say no?
- What validation ran?
- What policy, approval, launch-eligibility, or provider-manifest behavior changed?
- Did the change create any outbound side effects, payment side effects, dealer contact, live provider calls, or buyer-sensitive actions?
- What is the next smallest loop?

## Definition of good work

Good OTDZEN work makes the buyer calmer, the economics clearer, and the system safer. It reduces ambiguity, adds evidence, respects approval boundaries, and makes the next action easier to validate.
