# OTDZEN Architecture Review

## High-Level Shape

OTDZEN is a monorepo with three primary runtime surfaces:

1. `apps/web`: Next.js buyer/operator workspace
2. `services/api`: FastAPI application with all core business routes
3. `apps/worker`: background worker for IMAP ingest, outbound retry, and contact discovery

Supporting packages:

- `packages/db`: SQLAlchemy models + Alembic migrations
- `packages/core`: enums, state/market helpers, shared logic
- `packages/schemas`: API/domain schemas
- `packages/ui`: shared frontend UI primitives

## Runtime Stack

### Frontend

- Next.js App Router in `apps/web/src/app`
- server-side API fetching via `fetchApiJson`
- buyer workspace, operator workspace, compare board, request detail, activity, dealer views

Key user-facing routes:

- public homepage: `apps/web/src/app/page.tsx`
- buyer auth: `apps/web/src/app/auth/page.tsx`
- operator access: `apps/web/src/app/access/page.tsx`
- buyer request creation: `apps/web/src/app/requests/new/page.tsx`
- buyer/operator dashboard: `apps/web/src/app/app/page.tsx`
- compare board: `apps/web/src/app/app/compare/page.tsx`
- request detail: `apps/web/src/app/app/requests/[id]/page.tsx`

### API

The API surface in `services/api/main.py` is broad and product-shaped, not just CRUD:

- buyer auth + buyer accounts
- operator auth + operator users
- vehicle request create/read/update/archive
- request price plan, strategy, compare table, coverage, activity
- dealer registry + status
- artifact upload + quote parsing
- approvals
- messaging health
- SendGrid inbound/event webhooks
- Twilio SMS + voice webhooks
- masked-number bridge endpoints
- webform/contact discovery support

### Worker

`apps/worker/main.py` runs multiple long-lived loops:

- IMAP polling
- outbound retry
- website contact discovery

That gives OTDZEN a real asynchronous backbone for outreach and inbound continuity.

## Data Model Strength

`packages/db/models.py` is the clearest proof that OTDZEN is already more than a landing page plus prompts. It contains first-class entities for:

- buyers
- operator users
- vehicle requests
- dealers
- dealer contact points
- conversations
- messages
- quotes + quote fee lines
- artifacts
- approvals
- masked number bindings
- SMS bridge state
- route strategies
- benchmark snapshots
- pricing intelligence snapshots
- inventory units
- contact discovery attempts
- audit events

This is a strong foundation for a buyer command center because the product already stores evidence, not just generated text.

## Pricing / Deal Intelligence Layer

The pricing stack is real and structured:

- `services/pricing/clean_otd.py`
- `services/pricing/intelligence.py`
- `services/evaluation/benchmarking.py`

Evidence of meaningful capability:

- clean OTD normalization
- MSRP / trim / identity resolution
- state-aware pricing context
- benchmark snapshots
- target-low / target-high strategy generation

Current limitation:

- the benchmark logic is deterministic but still relatively heuristic
- target-only fallback is simplistic when no quotes exist
- there is no downstream paperwork-diff layer attached to this pricing engine

## Messaging / Outreach Layer

This is one of the strongest parts of the current system.

Evidence:

- `services/messaging/adapter.py`: provider abstraction, outbound email construction, reply threading, IMAP support
- `services/messaging/twilio_gateway.py`: Twilio SMS/voice inbound, status callbacks, signature validation
- `services/messaging/sms_bridge.py`: masked number lifecycle, phone normalization, SMS entity capture, bridge state
- `services/messaging/webchat_discovery/runner.py`: browser-driven website chat discovery, phone/email extraction, transcript + artifact capture
- `services/orchestrator/sourcing.py`: routing between website chat, SMS, and email fallback

Architecture verdict:

- channel orchestration is real
- evidence capture is real
- lifecycle/state is real
- reliability against dealer-site anti-bot friction is still a weak point

## Inventory Layer

`services/orchestrator/inventory.py` shows an emerging inventory intelligence system:

- local cached `InventoryUnit` matching
- freshness windows
- request-to-unit matching by year/make/model/trim/drivetrain
- AI web search against official dealer domains for likely inventory matches

This is meaningful, but it is still a first-stage inventory layer rather than a full supply graph.

Missing pieces include:

- in-transit inventory
- equivalent-unit substitution logic
- package-aware alternatives
- systematic ranking of next-best dealer by supply pressure

## Policy / Trust Layer

`services/policy/middleware.py` is important because it gives OTDZEN real buyer-protection boundaries:

- deposit / payment / contract / identity / trade / credit triggers
- disclosure enforcement
- opt-out handling

`services/api/security.py` also provides:

- trusted hosts
- origin allowlists
- security headers
- webhook exceptions
- internal API key support
- rate limiting

This is a credible start, but the public product does not yet surface enough of this as visible trust infrastructure.

## Deployment / Infra

`render.yaml` shows a three-service deployment on Render:

- `otdzen-web`
- `otdzen-api`
- `otdzen-worker`

Other infra dependencies:

- Postgres
- Redis
- SendGrid
- Twilio
- IMAP mailbox provider
- OpenAI API
- Playwright/Chromium runtime

Notable deployment realities:

- the worker and API rely on environment flags heavily
- the repo still contains `.com` assumptions while the reachable production host is currently `.app`
- no GitHub Actions workflows were found in `.github/workflows`

## Hotspots That Matter Most

### 1. `services/api/main.py`

This is the product’s control tower. It decides whether OTDZEN feels like a unified mission-control platform or a collection of stitched endpoints.

### 2. `packages/db/models.py`

This is the system’s truth surface. The moat will come from what gets persisted here, especially around dealer behavior, evidence, approvals, and closing-stage deltas.

### 3. `services/orchestrator/sourcing.py`

This is where dealer contact quality, channel sequencing, fallback logic, and buyer confidence either compound or break down.

### 4. `services/messaging/webchat_discovery/runner.py`

This is the highest-friction real-world integration point. If website chat is central to the product promise, this file is one of the most important operational leverage points in the entire repo.

### 5. `services/pricing/intelligence.py` + `services/evaluation/benchmarking.py`

This is the beginning of the “deal truth engine.” It is already useful, but it needs to extend into paperwork, lender structure, and closing deviations to become a true moat.

## Architecture Bottom Line

OTDZEN already has real system depth. The repo does not read like a fake AI concierge. It reads like an early but serious operations platform for buyer-side car purchasing.

The biggest architectural gap is not “missing backend.” It is that the deepest system already built stops too early:

- it reaches quote normalization
- it reaches dealer outreach
- it reaches guarded approvals
- but it does not yet reach final paperwork truth, compounding dealer memory, or instant pre-signup utility

That is why the product can feel more complete in code than in the buyer’s first ten minutes.
