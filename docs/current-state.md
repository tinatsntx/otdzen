# OTDZEN Current State

## Baseline

This repo is a partial implementation of the original OTDZEN handoff, not a finished product.

It currently covers:

- monorepo-shaped project structure
- Next.js web shell with dashboard, request intake, compare view, and request detail view
- FastAPI API surface for requests, approvals, uploads, quote parsing, and inbound email webhook handling
- SQLAlchemy domain models and Alembic migration scaffold
- mock dealer sourcing, outbound draft creation, and approval-gate flow

It does **not** yet satisfy the v1 acceptance criteria from the action plan.

## What Was Repaired In This Pass

- aligned the web shell and key copy to the March 2026 brand kit:
  - deep navy + teal palette
  - OTDZEN mark in the app shell
  - homepage and intake language updated to match the approved positioning
- removed hardcoded frontend typing gaps:
  - added typed web data contracts
  - replaced `any` usage in the dashboard and request detail flow
  - added `year_range` and `drivetrain` intake fields so request creation matches the intended request model
- made the frontend build-clean:
  - `pnpm --dir apps/web lint`
  - `pnpm --dir apps/web build`
- replaced the parser stub with deterministic quote extraction:
  - extracts OTD totals, vehicle price, dealer discount, incentives, doc fee, tax, registration, and suspicious add-ons
  - only falls back to an LLM parser if explicitly enabled with `OTDZEN_ENABLE_LLM_PARSER`
- improved inbound email persistence:
  - quote records now store normalized fee buckets instead of only total OTD
- wired in the March 31 email dealer-tag taxonomy handoff:
  - inbound messages now persist dealer tactic tags at the message level and roll them up to the conversation
  - primary tactic tags can auto-draft the next deterministic email instead of always defaulting to the generic counter path
- converted the old manual-script tests into real unit tests for the parser path

## Current Product Milestone

The project is roughly between the action plan's "product brief" and "messaging and parsing" stages.

More concretely:

- foundation scaffold: present
- buyer dashboard shell: present
- request intake: present
- parsing path: now functional at a deterministic baseline
- email conversation model: present but still mock-driven
- policy/approval center: present but still simplified
- compare/leaderboard: UI present, still missing full backend scoring and live aggregation

## Still Missing For V1

- buyer auth and real user/account model wiring
- file upload to durable storage and artifact-backed parsing workflow
- real Postgres/Redis runtime hardening and local bootstrap scripts
- real email provider integration, mailbox threading, bounce/delivery state, and aliasing
- dealer webform adapter
- audit event writes on every sensitive action
- policy checks on every outbound send path, not just one action endpoint
- live leaderboard scoring from normalized quotes
- deployment blueprint and environment setup

## Recommended Next Build Sequence

1. Harden runtime and dev bootstrap.
   - add root-level run instructions
   - verify DB startup path
   - add a stable local/dev environment contract

2. Finish the uploads-to-quote flow.
   - persist uploaded artifacts
   - parse from file/text intake into structured quote rows
   - show normalized quote detail in the request view

3. Make the leaderboard real.
   - compute best clean OTD from quotes
   - surface suspicious-fee flags and confidence in the compare experience

4. Tighten messaging and policy enforcement.
   - route every outbound draft through policy validation
   - log audit events
   - attach real dealer targets and alias threading

5. Add deployment shape.
   - define environment variables
   - add deployment config for web + API + data services

## Verification Performed

- `pnpm --dir apps/web lint`
- `pnpm --dir apps/web build`
- `.\\.venv\\Scripts\\python.exe -m pytest -q`
