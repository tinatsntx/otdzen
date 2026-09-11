# Launch Readiness Implementation — Review Document

**Commit:** `e1eb545` on `main` (pushed to `origin/main`)
**Scope:** 159 files, +8,801/−3,449
**Purpose:** This document summarizes everything implemented so an
independent reviewer (Claude or human) can audit the changes against the
13-pass launch-readiness plan in `# OTDZEN what is missing to be full.txt`.

All three GitHub checks passed on the pushed commit: **CI Verification**
(backend tests + all evals + web lint/build), **Pilot PostgreSQL Proof**
(Alembic up/down on real Postgres), and **iPhone unsigned IPA** (device build).

---

## Pass 1 — Revenue switch-on

- Email+password register/login/reset alongside Apple/Google:
  - `services/api/password_reset.py` — signed reset tokens, single-use,
    time-boxed
  - `/api/auth/register`, `/api/auth/login`, `/api/auth/reset-password`,
    `/api/auth/reset-password/confirm` in `services/api/main.py`
  - Rewrote `apps/web/src/app/auth/page.tsx` (create/sign-in/reset forms)
    and `apps/web/src/app/auth/reset/page.tsx` (token confirm)
  - `apps/web/src/app/api/buyer-session/route.ts` proxies reset flow with
    honeypot + Turnstile guard
- `GET /api/checkout-sessions/availability` so the frontend can probe
  Stripe readiness before offering checkout
- Proxy allowlist additions in
  `apps/web/src/app/api/[...path]/route.ts` for the new buyer-facing paths
- `render.yaml`: password-auth flags flipped to live values
- `services/evaluation/production_public_smoke.py` gained an authenticated
  checkout-availability probe
- **Static canary:** `test_web_proxy_allowlist.py` scans every
  browser-visible `/api/...` literal and fails if it isn't allowlisted or
  covered by a dedicated route handler — the "can say no" for this bug class

## Pass 2 — $99 pilot purchasable

- `packages/core/launch_pricing.json`: `autopilot_buy.availability` →
  `"available"`; CTA + href updated
- `services/api/pilot.py`: operator launch-review endpoints
  (`/api/pilot/operator/launch-reviews` list/record)
- `tools/record_pilot_launch_review.py` — CLI to record qualified Texas
  legal/ops reviews that unblock the $99 activation checkout
- `render.yaml`: `OTDZEN_AUTOPILOT_STRIPE_ENABLED` on both API and worker
- Homepage banner, FoundingAccessForm copy, smoke fixtures updated to the
  new pilot state; `test_pilot_boundaries.py` covers launch-review endpoints

## Pass 3 — Reply ingestion live

- IMAP polling envs declared on both services in `render.yaml`
- Dealer replies flow into conversations/quotes/leaderboards/reports via
  existing `poll_imap_inbox` + `ingest_inbound_message` paths
- `dealer_reply_no_quote` notification enqueued on inbound replies

## Pass 4 — Evidence enrichment

- `QuoteParseResult` extended: `valid_until`, `vin`, itemized conditions
- `services/ingest/parser.py`: heuristic extraction for validity windows,
  VINs, and fee conditions; LLM path backfills the same fields
- Persistence: VIN → `vehicle_identity_snapshots`; supersession ordering
- `tests/fixtures/quotes/golden_quotes.json` + eval extended — all 15
  fixtures pass
- `test_quote_evidence_enrichment.py` covers persistence-level behavior

## Pass 5 — Engine completeness

- New notification types (migration `c0d1e2f3a4b5`): `payment_receipt`,
  `refund_issued`, `pilot_cancelled`, `dealer_reply_no_quote`,
  `report_ready` — templates in
  `services/messaging/buyer_notification_templates.py`, enqueue points in
  reports/lifecycle/refunds/webhooks
- `SendGridSendError.transient` drives retry; bounce suppression via
  `process_delivery_events`
- `services/pilot/metering.py` — AI usage/cost metering wired into
  `dispatch_with_reservation`
- `services/pilot/worker.py` — stale-`sending` sweeper; reserve release on
  `stop_runs`; refund notification on success

## Pass 6 — Turn it on (Texas)

- `render.yaml` (API + worker): `OTDZEN_AUTOPILOT_LIVE_OUTREACH_ENABLED=true`,
  `OTDZEN_AUTOPILOT_INTERNAL_CANARY_ENABLED=true`,
  `OTDZEN_AUTOPILOT_ALLOWED_STATES=TX`,
  `OTDZEN_AUTOPILOT_EXECUTION_PROVIDER=sendgrid`,
  `OTDZEN_AUTOPILOT_GLOBAL_KILL_SWITCH=false`
- Canary evidence probe exists in the operator-smoke path; evals updated to
  assert the live flags rather than pin the disabled state

## Pass 7 — CI swap + live-safety eval + registry collapse

- `services/evaluation/live_safety.py` — replaces obsolete anti-launch
  checks; verifies kill switch, canary allowlist, policy middleware,
  approval gates on live send paths
- `test_autopilot_send_guardrails.py` — send-guardrail coverage including
  kill-switch and canary allowlist (renamed from no-outbound-guardrails)
- `.github/workflows/ci.yml` and `pre-live-release-gate.yml` run the
  live-safety eval instead of the anti-launch evals
- Execution-provider registry collapsed in
  `services/orchestrator/execution_provider.py`; noop rehearsal routes are
  operator-gated and parked

## Pass 8 — Buyer experience + stop failing silently

- `apps/web/src/lib/server-api.ts`: `fetchApiJsonStrict` throws
  `ApiRequestError`; primary fetches across all app pages are strict
- Route boundaries: `app/error.tsx`, `app/loading.tsx`,
  `app/not-found.tsx`, plus the root group — failures render real error
  states instead of empty data
- Request detail, pilot report, dashboard, compare, and admin pages render
  localized failure banners for secondary sections
- Removed raw JSON/debug dumps from buyer-facing surfaces
- `test_web_error_surfaces.py` bans silent-catch patterns

## Pass 9 — Intake to 3 fields + draft autosave

- Year/make/model are the only required fields; pricing/trim/finance/radius
  default from catalog + `pricingGuidance` server-side
- Draft autosave/resume on `app/requests/new` with a restored-draft notice
- `test_minimal_intake.py` covers the three-field create path

## Pass 10 — Operator auth + observability + deploy

- **Operator HMAC tokens:** Next signs `{payload, signature}`; proxy
  forwards `x-otdzen-operator-token`; FastAPI validates signature, expiry,
  and claim-match — forged unsigned headers rejected
- **Sentry:** `services/observability.py` (`init_sentry`, `send_default_pii`
  off) on API + worker; `@sentry/nextjs` `instrumentation.ts` +
  `instrumentation-client.ts` on web; `sentry-sdk[fastapi]==2.43.0` added
  and `requirements.txt` recompiled hash-locked
- **Real `/health`:** DB probe + Alembic revision + git SHA; 503 on failure
- **Webhook replay receipts:** `AuthenticatedWebhookReceipt` claims on
  Stripe checkout/Identity/autopilot-activation and all four Twilio SMS
  webhooks; `stripe_signature_timestamp()` parses `t=` from the header;
  replayed requests return `duplicate_replay` (distinct from app-level
  `duplicate_event`)
- **render.yaml:** `preDeployCommand: alembic upgrade head`,
  `pip install --require-hashes`, `NODE_VERSION=22` (+ `.nvmrc` and
  `engines` in package.json), `OTDZEN_OPERATOR_SESSION_SECRET` (API,
  `sync:false`), `OTDZEN_SENTRY_DSN` (API + worker, `sync:false`),
  `otdzen-production-smoke` cron every 30 min
- `test_operator_token_and_health.py` — 8 tests

## Pass 11 — Design system + mobile

- ~273 raw hex literals replaced with named CSS tokens across
  `apps/web/src` (`globals.css` gained the token definitions)
- `location.reload()` → `router.refresh()`; `window.confirm` → two-step
  inline confirms; internal `window.location.assign` → `router.push`
- `CompareBoard` mobile card layout (table is `lg`-only)
- `test_web_design_system.py`: bans raw hexes, `location.reload()`,
  `window.confirm()`; verifies every `var(--token)` used exists in
  `globals.css`

## Pass 12 — Data + cleanup

- `services/privacy/account_lifecycle.py` — metadata-driven cascade:
  reaches all 74 buyer-scoped tables via FK graph, NULLs nullable
  cycle edges, deletes leaf-first, deletes buyer last
- `GET /api/account/export` (JSON, strips `password_hash`, `blob_bytes`,
  OAuth tokens) and `DELETE /api/account` (requires `confirm: "DELETE"`,
  clears session cookie)
- `AccountPrivacyPanel` on the account page; proxy allowlist extended
- `services/privacy/retention.py` + `data_retention` worker loop: purges
  `email_delivery_events` (90d) and `authenticated_webhook_receipts` (30d),
  both env-tunable
- `services/ingest/artifact_storage.py` — pluggable blob backend
  (`OTDZEN_ARTIFACT_STORAGE=database|filesystem`); `persist_blob_artifact`
  and all content readers (`/api/artifacts/{id}/content`, pilot report PDF)
  go through it
- Removed dead `INVENTORY_PROVIDER` (render.yaml + .env.example),
  `api.otdzen.com` (allowed hosts, security defaults, .env.example),
  `webhooks.txt` robots disallow
- `test_account_lifecycle.py` — export sanity + deletion round-trip +
  retention sweep
- `docs/current-state.md` rewritten to reflect live state

## Pass 13 — iPhone

- In-app approve/reject: `ApprovalsView` buttons call
  `POST /api/approvals/{id}/approve|reject` via `AppStore.resolveApproval`,
  then refresh
- `tools/macos/verify_local.sh` (`ios`/`api`/`all` checks) and
  `start_local.sh` — satisfies the plan's `verify_local.sh ios` gate
- Unsigned IPA workflow built green including the new code

---

## Verification evidence

| Check | Result |
|---|---|
| `pytest` (full) | 917 passed, 1 skipped; 1 pre-existing flaky parser-timeout test (fails locally on both stash-baseline and new code, passes in CI) |
| `pnpm run eval:quotes` | 15 golden fixtures pass |
| `pnpm run eval:closing` | pass |
| `services.evaluation.live_safety` | pass |
| `audit:billing-boundary` | pass |
| `audit:public-launch-conversion` | pass |
| `pnpm --dir apps/web lint` | clean |
| `pnpm --dir apps/web build` | clean |
| `tools/macos/verify_local.sh ios` | pass |
| CI Verification (run 34556337212) | success |
| Pilot PostgreSQL Proof (run 34556337215) | success |
| iPhone unsigned IPA (run 34556337222) | success |

## Post-review fixes (independent review follow-up)

An independent review of `e1eb545` found issues; the following fixes were
applied on top:

- **Unguarded dealer send path closed.** The worker outbound-retry loop was
  live (`OTDZEN_WORKER_ENABLE_OUTBOUND_RETRY`) and the API background task
  `source_created_vehicle_request_background` also auto-sends sourcing
  drafts. Dealer outreach is now paid-pilot only:
  - `auto_send_bootstrapped_messages` skips messages whose request lacks a
    qualifying `autopilot_request` entitlement (when enforcement is live)
    and caps auto-send at 3 attempts per message.
  - `POST /api/messages/{id}/send` requires the `autopilot_request`
    entitlement.
  - `render.yaml`: `OTDZEN_WORKER_ENABLE_OUTBOUND_RETRY=false`.
- **Meta Pixel scoped to public pages.** `MetaPixel.tsx` no longer renders
  on `/auth`, `/app`, or `/api` paths — PageView sends the full URL
  (including `?token=`) to Meta, which previously leaked password-reset
  tokens.
- **Operator identity fails closed in production.** Header-only operator
  assertions (no signed token) are now rejected when `RENDER`/
  `OTDZEN_ENV=production` is set and `OTDZEN_OPERATOR_SESSION_SECRET` is
  unset. The secret must be set identically on the API and web services.
- **Stripe Identity enforced on high-risk approvals.** `resolve_gate`
  re-checks `identity_release_allowed` live before approving gates whose
  metadata marks `identity_verification_required` (deposit, credit,
  contract, identity release).
- **Launch reviews are admin-only.** `build_pilot_router` takes
  `require_admin_operator`; the launch-review endpoints require the
  `admin` role.
- **Account deletion hardened.** Requires `confirm=DELETE`, the current
  password for password accounts, and refuses while a pilot engagement is
  active or a purchase is pending.
- **Retention sweep behind a flag.** `OTDZEN_WORKER_ENABLE_DATA_RETENTION`
  gates the daily purge (declared `true` in `render.yaml`, default off).
- **Intake no longer blocks on the paid web-search call** — bounded to
  `OTDZEN_INTAKE_GUIDANCE_TIMEOUT_SECONDS` (default 8s), falls back to
  `manual_only`.
- **Honest $99 CTA.** "Start the $99 Texas pilot" → "Apply for the $99
  Texas pilot" (checkout remains blocked until launch reviews; Texas-only).
- **VIN extraction** now validates the VIN check digit — bare 17-char
  alnum strings no longer count.

## Known follow-ups / operational notes

- `OTDZEN_OPERATOR_SESSION_SECRET` (API) and `OTDZEN_SENTRY_DSN`
  (API + worker) are `sync: false` in `render.yaml` — values must be set
  in the Render dashboard before the next deploy picks them up
- AI metering (`services/pilot/metering.py`) is wired around the dispatch
  path but currently measures zero — no model calls run inside it yet.
  Wire it to real call sites when AI touch-drafting lands.
- Check worker/audit logs for `dealer_outreach.auto_sent` events between
  the `e1eb545` deploy and the retry-loop disable — any sends there were
  unpaid and ungated.
- `OTDZEN_ARTIFACT_STORAGE` defaults to `database` (unchanged behavior);
  set `filesystem` + `OTDZEN_ARTIFACT_STORAGE_DIR` to move blobs off the DB
- `test_parser_timeout_returns_heuristic_result` is timing-flaky on
  Windows but green in CI — worth hardening later
- The $99 activation checkout stays blocked in production until a
  `PilotLaunchReview` records qualified Texas legal + ops reviews
  (`tools/record_pilot_launch_review.py`)
