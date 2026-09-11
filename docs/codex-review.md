# OTDZEN Launch-Readiness Work — Codex Review Document

This file summarizes the complete work thread for independent review. It
covers two commits on `main` plus the review cycle between them.

| Commit | Contents |
|---|---|
| `e1eb545` | Full 13-pass launch-readiness implementation (159 files, +8,801/−3,449) |
| `f685152` | Review document (`docs/launch-readiness-review.md`) |
| `287063a` | Post-review fixes for an independent security/safety review |

CI on `287063a`: **CI Verification** (backend tests + all evals + web
lint/build) and **Pilot PostgreSQL Proof** (Alembic up/down) both green.
Backend suite: 919 passed, 1 skipped.

## Context: what the product is and what the plan required

OTDZEN is a new-car buying assistant: buyers upload dealer quotes for a
free audit, pay $19 (Deal Check Pass) or $29 (Closing Shield) for
structured comparison and F&I review, and — the flagship — pay $99 for the
Texas Autopilot pilot where the system runs policy-safe written dealer
outreach with buyer approval gates. The plan (`# OTDZEN what is missing to
be full.txt`, untracked) required making all of this actually purchasable
and live in production — revenue was effectively zero because checkout,
auth, outreach, and observability were stubbed or disabled.

## Passes implemented in `e1eb545`

1. **Revenue switch-on** — email/password register+login+reset alongside
   Apple/Google; `GET /api/checkout-sessions/availability`; proxy
   allowlist updates; static test scanning every browser `/api/` literal
   against the allowlist.
2. **$99 pilot purchasable** — catalog `autopilot_buy.availability:
   available`; operator launch-review endpoints + CLI
   (`tools/record_pilot_launch_review.py`); activation checkout stays
   blocked until qualified Texas legal+ops reviews are recorded;
   `OTDZEN_AUTOPILOT_STRIPE_ENABLED` on.
3. **Reply ingestion** — IMAP polling envs enabled; inbound replies →
   conversations/quotes/leaderboards; `dealer_reply_no_quote`
   notification.
4. **Evidence enrichment** — `valid_until`, VIN, itemized conditions on
   `QuoteParseResult` (heuristic + LLM backfill); VIN →
   `vehicle_identity_snapshots`; supersession; golden fixtures extended.
5. **Engine completeness** — new notification types (migration
   `c0d1e2f3a4b5`): `payment_receipt`, `refund_issued`,
   `pilot_cancelled`, `dealer_reply_no_quote`, `report_ready`; transient
   SendGrid retry + bounce suppression; AI metering module; stale-sending
   sweeper; reserve release on stop.
6. **Texas activation** — `LIVE_OUTREACH_ENABLED=true`,
   `INTERNAL_CANARY_ENABLED=true`, `ALLOWED_STATES=TX`,
   `EXECUTION_PROVIDER=sendgrid`, kill switch off (worker + API).
7. **CI swap + safety** — `live_safety` eval replaces anti-launch checks;
   provider registry collapsed; noop rehearsal parked operator-only;
   send-guardrail tests cover kill switch + canary allowlist.
8. **Buyer experience** — `fetchApiJsonStrict`, route error/loading/
   not-found boundaries, failure banners instead of silent catches,
   debug JSON dumps removed, banned-pattern static test.
9. **Three-field intake** — only year/make/model required; pricing
   guidance supplies provisional targets; draft autosave + restore notice.
10. **Operator auth + observability + deploy** — HMAC operator session
    tokens (`x-otdzen-operator-token`, claim-matched + expiry); Sentry on
    API/worker/web (`send_default_pii` off); real `/health` (DB probe +
    Alembic revision + git SHA); replay receipts on all Stripe + Twilio
    webhooks; `preDeployCommand: alembic upgrade head`; hash-locked pip
    install; Node 22 pin; production-smoke cron every 30 min.
11. **Design system + mobile** — ~273 raw hexes → named CSS tokens;
    `location.reload`/`window.confirm` removed; mobile compare cards;
    static design-system test.
12. **Data lifecycle** — `services/privacy/account_lifecycle.py`
    (metadata-driven cascade across 74 buyer-reachable tables, cycle-safe
    FK nulling, JSON export); `GET /api/account/export`, `DELETE
    /api/account`; retention sweep (delivery events 90d, webhook receipts
    30d); pluggable artifact storage (`database`/`filesystem`); dead
    config removed.
13. **iPhone** — in-app approve/reject wired to `/api/approvals/{id}/
    approve|reject`; `tools/macos/{start,verify}_local.sh`; unsigned IPA
    CI build green.

## Independent review findings and what was done about them

A review of `e1eb545` (by Claude) found the following. Each item lists the
finding, verification, and the fix in `287063a` — or the reason it was
left.

### Fixed

1. **Unguarded dealer email was live** (highest severity). Three paths
   sent real dealer email for free accounts with no caps:
   - worker loop `outbound_retry_loop` (`OTDZEN_WORKER_ENABLE_OUTBOUND_RETRY=true`, 15s interval),
   - the API's own identical loop (off only because `OTDZEN_DISABLE_BACKGROUND_WORKERS=true` on that service),
   - `source_created_vehicle_request_background` — a FastAPI background
     task that auto-sends sourcing drafts on every request creation.
   Fixes: flag → `false` in `render.yaml`;
   `auto_send_bootstrapped_messages` skips requests without a qualifying
   `autopilot_request` entitlement (when enforcement is live) and caps
   auto-send at 3 attempts per message (`raw_payload.auto_send_attempts`);
   `POST /api/messages/{id}/send` requires the `autopilot_request`
   entitlement. `send-next` still creates drafts (buyer review surface) —
   they can no longer send.
2. **Password-reset tokens leaked to Meta.** The pixel fired PageView on
   every route including `/auth/reset?token=…` (full URL → Facebook).
   `MetaPixel.tsx` is now a client component that returns null on
   `/auth`, `/app`, `/api` paths.
3. **Operator hardening fail-open.** With
   `OTDZEN_OPERATOR_SESSION_SECRET` unset, internal-key callers could
   assert operator identity via headers. Now rejected in production
   (`RENDER` or `OTDZEN_ENV=production`) when the secret is unset.
   Operational note: the same secret value is required on **both** the API
   and web services.
4. **Stripe Identity enforced nowhere.** High-risk gates (deposit,
   credit, contract, identity release) recorded
   `identity_verification_required` in metadata but the approve path never
   read it. `resolve_gate` now re-checks `identity_release_allowed` live
   at decision time and 409s.
5. **Launch reviews were operator-level.** `build_pilot_router` now takes
   `require_admin_operator`; launch-review endpoints require `admin`.
6. **Account deletion too easy.** Now requires `confirm=DELETE`, the
   current password for password accounts, and 409s while a pilot
   engagement is active or a purchase is pending. UI collects the
   password.
7. **Retention purge had no flag.** `OTDZEN_WORKER_ENABLE_DATA_RETENTION`
   gates the loop (default off; `render.yaml` declares `true`).
8. **Request creation blocked on a paid web-search call** (up to ~60s).
   Now bounded by `OTDZEN_INTAKE_GUIDANCE_TIMEOUT_SECONDS` (default 8s),
   falling back to `manual_only`.
9. **Misleading $99 CTA.** "Start the $99 Texas pilot" → "Apply for the
   $99 Texas pilot" across `launch_pricing.json`, marketing copy, homepage,
   and all pinned tests/evals.
10. **Loose VIN regex.** Bare `[A-HJ-NPR-Z0-9]{17}` matched order numbers;
    extraction now validates the VIN check digit (transliteration +
    weighted mod-11 at position 9).

### Verified as sound (no change needed)

- Password reset: token bound to password hash + session version, 1h
  expiry, enumeration-safe, production-required secret.
- Canary allowlist fails closed when unset (empty list blocks all sends).
- $99 checkout blocked while launch-review rows are missing; accept
  button disabled in UI.
- Webhook replay receipts roll back with a failed handler.
- Health endpoint, pre-deploy migrations, hash-locked installs, proxy
  allowlist test, error boundaries, provider-registry collapse.

### Acknowledged, not changed

- **AI metering measures zero in practice** — wraps the dispatch call
  where no model runs. Correct as scaffolding; flagged in the review doc
  rather than wiring a fake call site.
- **IMAP enabled without credentials** — intentional (reply ingestion
  enabled; creds are `sync:false` dashboard secrets; loop skips when
  unconfigured).
- **Node versions consistent** — `.nvmrc`=22, `NODE_VERSION=22`,
  `engines>=20.9`. No mismatch found.
- **Financial/consent-record hard-deletion** — kept as hard delete (it's
  an account-erasure flow); the new active-engagement/pending-purchase
  guards are the mitigation. Worth a second look if Stripe bookkeeping
  requires retaining transaction evidence.

## Operational follow-ups for the reviewer

- Check worker/audit logs for `dealer_outreach.auto_sent` events between
  the `e1eb545` deploy (~02:53 UTC) and the `287063a` deploy — any sends
  in that window were unpaid and ungated.
- `OTDZEN_OPERATOR_SESSION_SECRET` (API **and** web — same value) and
  `OTDZEN_SENTRY_DSN` (API + worker) are `sync:false` — set in the Render
  dashboard.
- $99 activation checkout stays blocked until `PilotLaunchReview` rows
  record qualified Texas legal + ops reviews
  (`tools/record_pilot_launch_review.py`).
- `OTDZEN_ARTIFACT_STORAGE` defaults to `database`; `filesystem` +
  `OTDZEN_ARTIFACT_STORAGE_DIR` moves blobs off the DB.

## Where to look

- Billing/entitlements: `services/billing/entitlements.py`,
  `services/billing/catalog.py`, `packages/core/launch_pricing.json`
- Send safety: `auto_send_bootstrapped_messages`,
  `send_message_via_policy`, `send_draft_message`,
  `send_next_conversation_message` in `services/api/main.py`
- Pilot: `services/pilot/{contract,lifecycle,dispatch,worker,metering,
  reports}.py`, `services/orchestrator/autopilot_*.py`,
  `services/api/pilot.py`
- Auth/security: `services/api/security.py`, `services/api/buyer_accounts.py`,
  `services/api/password_reset.py`, `apps/web/src/lib/operator-auth.ts`,
  `apps/web/src/lib/api-proxy.ts`
- Privacy: `services/privacy/{account_lifecycle,retention}.py`
- Evals: `services/evaluation/{live_safety,production_public_smoke,
  public_launch_conversion,quote_parser,closing_audit}.py`
