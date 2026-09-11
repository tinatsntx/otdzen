# $99 pilot implementation and release gates

Gated implementation increment, September 5, 2026. This is NOT a completed
paid-pilot launch. No legal approval, real-customer acceptance, or live
paid-outreach authorization is implied by a deployed build.

## Approved contract

- $99 per new-car configuration, Texas buyer and Texas dealers only.
- Up to ten attributable dealerships in the approved radius (100 miles default,
  250 maximum). No silent geographic expansion; no lease or trade negotiation.
- Five Central Time business days after payment and outreach authorization,
  excluding weekends and observed federal holidays: three collection days,
  two counteroffer/report days.
- Initial request plus one reminder or clarification per dealer; one coordinated
  counteroffer round to no more than three dealers, one counter each.
- Automatic refunds for zero usable quotes, cancellation before first outreach,
  and confirmed duplicate charges. One or two usable quotes fulfill best effort.
- $10 provider budget, three retryable attempts; unknown outcomes require
  reconciliation. One active paid engagement until the pilot is measured.

## Implemented and locally verified

- Next.js and eslint-config-next 16.3.4; compatible patched transitive overrides.
  Full `pnpm audit --json` and production-only audit report zero advisories.
  Audit applicability: production Next.js/parser/image paths were prioritized;
  remaining YAML/glob/copy advisories were development tooling, also patched.
- Reproducible universal Python hash lock from pinned `requirements.in`;
  test bootstrap excludes host credentials and local dotenv overrides.
- Full Python suite: 821 passed, one PostgreSQL-only skip locally. All nine
  existing evaluation suites pass, including 15/15 Closing Shield goldens.
- Web lint has zero errors and one Next.js navigation warning in the existing
  PackageCheckoutButton. Clean isolated production build passes. The original
  local `.next/dev/types` cache was stale; it was not deleted or committed.
- Additive migration upgrades a fresh disposable SQLite database. Existing
  paid activations are not silently enrolled or re-contracted.
- Buyer-scoped lifecycle, contract/search snapshots, no-quote eligibility,
  five-business-day calendar, payment synchronization and cancellation.
- Reused Autopilot payment authority. Included Closing Shield/workspace benefits
  are zero-dollar, buyer/request-scoped entitlement grants, not another charge.
  Refunded payments invalidate these grants; historical purchases are unchanged.
- Guarded provider resolver and dispatcher with durable dealer/action reservations,
  one coordinated counter round, retry bounds and unknown-outcome holds.
- Written totals are preserved; disputed mandatory add-ons are not deducted.
  Pilot reports, counter selection and refunds share quote usability checks.
- Immutable web/PDF report snapshots, notification-outbox delivery, separate
  service/payment/refund status, idempotent refund records and duplicate-charge handling.
- Synthetic approved runtime: ten initial dealer sends, three counters, replay
  protection and report completion. Zero/one/two/three quote reports, lost refund
  responses, duplicate charges, scope/access boundaries and delayed opt-outs tested.
- Operator exception/cost/minute view and idempotent usage-reconciliation API.
  Public landing page checked at 390x844 and 1440x1000; no horizontal overflow.

## Operations evidence

- Two stale production notification deliveries (IDs 1 and 2, from July 31)
  were quarantined as failed with `stale_notification_requires_review`, not
  resent or deleted. An audit event records the bounded queue reconciliation.
- Shared notification signing configuration was merged into API and worker.
  API runtime confirms signing configured, `EMAIL_BASE_URL=https://otdzen.app`,
  pilot disabled, and both stale messages still held. No secret is stored here.
- Render Recovery shows a seven-day point-in-time window. A fresh logical export
  dated 2026-09-05 17:13 UTC is available in the database Recovery page. No
  production database was replaced, exposed publicly, or copied into the repo.
- `Pilot PostgreSQL Proof` runs real PostgreSQL migration/concurrency checks and
  restores a synthetic database into a separate disposable database in CI.
  This is not evidence of a successful restore of the production export.
- Exact-SHA GitHub CI and API/web/worker deployment verification must be completed
  after publication and reported separately from application health.

## Engineering acceptance still required before operational approval

- Complete provider-backed intake/payment/email/reply/report/refund acceptance,
  including threading, signatures, delivery, bounce and suppression behavior.
- Complete the authenticated desktop/mobile buyer journey, not only the public
  landing page and buyer-scoped HTTP/API tests.
- Complete automatic evidence enrichment from actual dealer replies, including
  VIN/configuration, itemization, expiry, conditional offers and explicit offer
  replacement/retraction. Current safe assessment rejects unconfirmed identities;
  synthetic fixtures supply verified evidence and do not prove real extraction.
- Reconcile actual provider billing and meter all AI/parser/identity workloads
  against the engagement budget. Current action budget covers email reservations
  and recorded actual costs; it is not yet comprehensive automatic cost metering.
- Exercise payment/refund/cancellation races and restart recovery on PostgreSQL
  beyond the implemented concurrent action/cap tests. Unknown sends/refunds require
  operator reconciliation; there is deliberately no blind retry button.
- Verify a restore of the production backup in a separately approved isolated
  environment, including access, retention and any service cost before creation.

Do not record operational acceptance until these items have attributable proof.
Stub transports cannot fulfill provider-paid pilot engagements. Checkout also
requires legal records and worker configuration readiness.

## Pass 6 — Texas canary configuration (current)

Production flags are now set for a controlled Texas canary, not general paid
outreach:

- `OTDZEN_PILOT_ENABLED=true` and `OTDZEN_PILOT_REFUNDS_ENABLED=true` on API and
  worker so lifecycle, refund, and readiness machinery runs.
- `OTDZEN_AUTOPILOT_EXECUTION_PROVIDER=sendgrid`, kill switch off,
  `OTDZEN_AUTOPILOT_LIVE_OUTREACH_ENABLED=true`,
  `OTDZEN_AUTOPILOT_ALLOWED_STATES=TX`, `OTDZEN_AUTOPILOT_ALLOWED_CHANNELS=email`,
  `OTDZEN_AUTOPILOT_EMAIL_LIVE=true`. Other channel live flags stay off.
- `OTDZEN_AUTOPILOT_INTERNAL_CANARY_ENABLED=true`. Live sends additionally
  require `OTDZEN_AUTOPILOT_INTERNAL_CANARY_TARGETS_JSON` to name an
  OTDZEN-controlled dealer inbox/target — set it in the Render console; it is
  deliberately not committed.
- `OTDZEN_WORKER_ENABLE_AUTOPILOT_LOOP=true`, `OTDZEN_WORKER_ENABLE_IMAP=true`,
  outbound retry and buyer-notification loops on. IMAP mailbox credentials stay
  console-managed (`sync: false`).
- Stripe Identity is re-anchored: ID+selfie verification gates the
  identity-release/deposit/credit/contract steps, not live outreach.

Canary runbook:

1. Owner sets `OTDZEN_AUTOPILOT_INTERNAL_CANARY_TARGETS_JSON` to refs for an
   OTDZEN-controlled dealer inbox (e.g. `channel:email`, `state:tx`, the
   canary `buyer:`/`vehicle_request:`/`run:` refs).
2. Owner records the two launch reviews through
   `POST /api/pilot/operator/launch-reviews` or
   `tools/record_pilot_launch_review.py` (`qualified_texas_legal` and
   `operational_acceptance`, each bound to the current contract digest and an
   evidence artifact). Checkout stays blocked until both are approved.
3. Create one internal-comp engagement to the canary dealer inbox and verify a
   real reply lands: conversation → verified quote → leaderboard score →
   `new_quote` notification → delivered report. Collect the redacted evidence
   pack from the admin surface before widening.

## Owner/external gates (remain closed)

- Qualified Texas review of the actual compensated new-car negotiation workflow
  under Occupations Code 2301.002(3) and 2301.006, with an attributable written
  determination and approved communications, payment, refund and data disclosures.
  This review is recorded in code via `PilotLaunchReview` rows; until both
  required kinds are approved, $99 checkout and live outreach stay blocked.
- Controlled Stripe and email acceptance, including refunds and suppression.
- Reviewed retention policy before destructive retention/deletion jobs.
- An explicitly approved recruitment channel and one qualified consenting buyer.
- Completed pilot economics before expansion or paid advertising.

Keep the separate Sites preview, existing purchase entitlements, historical
approvals, and public-VDP defaults intact. The global kill switch is off but
live outreach remains confined to the internal canary target allowlist until
the recorded reviews and canary evidence justify widening.
