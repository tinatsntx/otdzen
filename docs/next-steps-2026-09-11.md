# OTDZEN review and next steps — September 11, 2026

Planning baseline: `main` / `origin/main` at `90f65caaf0efda977140939d305263ad6db62347`.
The original review below records that baseline; its line references and reproduction
results describe the code before this remediation. The three reproduced bugs have
now been fixed locally following the owner's instruction. Production release proof
is recorded separately from local test results.

## Remediation on September 11

- **Dealer sends:** retired the legacy email/SMS send implementation. Manual sends,
  automatic replies, bootstrap jobs, and contact handoffs cannot call its transport;
  their messages remain drafts. Existing paid and internal-comp outreach continues
  through the approved dispatcher and its payment, approval, suppression, cap,
  canary, and kill-switch checks. No new reply approval flow is introduced.
- **Quote conditions:** parser results retain extracted source terms and require
  clarification for unresolved financing, trade, rebate, and other conditions.
  Pilot evidence rechecks conditions even on previously verified quotes, excludes
  those offers from usable counts/counters, and prints the dealer's actual terms
  separately from review reasons in web/PDF report content. Availability-only terms
  such as "While supplies last" remain visible without changing written totals.
- **Account deletion:** delete dependents before parents and capture owned keys
  before clearing nullable links. Legacy rows with NULL buyer IDs remain scoped
  through their conversation/request. Accounts with payment or launch-review records
  receive HTTP 409 directing them to a reviewed retention process; this fix does
  not erase payment evidence. Tests cover two buyers, shared dealers, attachments,
  NULL ownership, and transaction rollback with foreign keys enabled. The same
  deletion scenario is now part of the PostgreSQL CI gate.

The first published commit passed local tests and PostgreSQL CI, but Linux SQLite
reported a parser stack overflow on deeply nested ownership queries. The follow-up
uses common table expressions to flatten those queries without dropping ownership
paths. Its release must pass the complete CI gate as well as PostgreSQL.

Unresolved work from the broader acceptance plan remains below: offer retraction
and alternate-VIN handling, a reviewed financial/audit retention process and external
blob erasure, operational configuration reconciliation, and real buyer/provider
acceptance. Passing these code tests does not establish launch approval.

### Local validation

- The new reproductions failed before the fixes (11 failures across the initial
  send, conditional-offer, and FK scenarios). The corrected focused run passes
  37 tests; approved dispatcher and internal-comp coverage also passed.
- Quote parser golden: 12 fixtures; Closing Shield golden: 15 fixtures.
- Live safety: 10 checks; billing boundary: 9; public conversion: 16;
  launch readiness: 5. These are offline code/fixture evaluations.
- Web lint and production build passed. No web application source changed.
- Full backend suite: 933 passed, 2 skipped (the isolated PostgreSQL tests),
  2 dependency deprecation warnings, in 310.50 seconds. Exact-commit CI and Render
  verification follows publication; the final task receipt records those results.
- Local Docker startup stalled; its processes were stopped. PostgreSQL verification
  will use the existing isolated CI service, without touching production data.

### Verified deployment baseline

After the owner selected My Workspace, Render confirmed API, worker, and web were
all live at `90f65ca`. Their dashboard build/start commands differ from portions of
`render.yaml` (including API migration placement and dependency hash enforcement).
Reconcile that configuration in the next operational-baseline pass.
This remediation does not change service settings, provider credentials, or launch
review records, and sends no dealer messages.

## Original assessment

The recent implementation is substantial: password authentication, package checkout
availability, pilot administration, reply evidence fields, buyer notifications,
error states, mobile comparison, deployment hardening, and account lifecycle APIs
are present. The next milestone should be a verified buyer transaction and service
delivery. Repeating the old broad feature roadmap would obscure the remaining work.

The September 10–11 review documents are useful implementation inventories, but
their completion claims need qualification. Three additional issues were reproduced
locally during this review. All used disposable synthetic data and mocked external
delivery; no dealer email was sent.

## Findings to fix first

### 1. Remaining dealer reply paths bypass the paid-outreach boundary

**Priority: high. Reproduced with a mocked transport.**

`services/api/main.py:5798` (`auto_send_inbound_reply`) calls
`send_message_via_policy` without checking an entitlement. That shared sender
(`:6223`) rejects a request with a `PilotEngagement`, but a non-pilot conversation
can proceed through content policy to the email adapter. It does not apply the
Autopilot execution authority checks. Inbound processing invokes this path at
`:7901` and `:7925`; voice-contact email also reaches the shared sender at `:7127`.

Reproduction: execute the existing
`test_quote_counter_reply_explains_fee_flags_and_auto_sends` fixture with
`OTDZEN_PACKAGE_ENTITLEMENT_ENFORCEMENT_ENABLED=true`, entitlement rollout `public`,
`OTDZEN_AUTOPILOT_GLOBAL_KILL_SWITCH=true`, and live outreach `false`. Its buyer has
no purchase or pilot engagement. The test still reaches its mocked SendGrid adapter
and persists queued delivery. This is evidence of a code path, not evidence that
production has actually sent such messages.

The post-review fix protects the manual send route and bootstrap sender, but does
not cover every caller. The worker also declares entitlement enforcement disabled
in `render.yaml:682`, while the bootstrap check is conditional on that setting.
The disabled retry loop reduces exposure; it does not establish a shared authority
boundary for all other send paths.

**Acceptance:** inventory all dealer-send entry points, apply the intended paid and
buyer-approved authority at the final send boundary, and prove that unpaid,
cancelled/refunded, unapproved, suppressed, and non-allowlisted attempts make zero
transport calls. Cover API, IMAP/webhook replies, voice-contact handoff, and worker
paths using their actual service configurations. Preserve explicitly supported
historical purchases and internal-comp behavior. A valid approved canary must still
send exactly once under replay. Do not disable unrelated inbound support channels.

### 2. Extracted financing conditions do not control quote usability

**Priority: high. Reproduced through parser, persistence, and assessment.**

The parser extracts `Price requires dealer financing.` into `conditions` while
returning `is_ambiguous=false` for an otherwise itemized quote. The condition is
stored by `services/ingest/persistence.py:73`. However,
`services/pilot/evidence.py:25` reads expiry from that metadata, and later checks
only financing fee lines and conditional rebate totals. Its returned `conditions`
field contains rejection reasons rather than the extracted dealer terms.

With an attributable synthetic source and an explicitly supplied matching identity
snapshot, assessment returned `usable=true`, `reasons=[]`, and `conditions=[]` for
that quote. The identity snapshot was a test double; no VIN service or model was
called. This isolates the downstream condition-handling failure.

**Acceptance:** carry extracted terms into assessment and buyer reports; unresolved
financing/rebate/trade conditions cannot qualify a quote for a cash buyer, a counter,
or the offer count used for refund decisions. Add cases for non-price conditions,
expired offers, alternate VINs, explicit retractions, and incomplete follow-ups.
Preserve written totals. A complete new quote must not automatically erase another
still-valid VIN offer merely because both are in one conversation.

### 3. Account deletion fails with foreign-key enforcement

**Priority: high. Reproduced on isolated SQLite with foreign keys enabled.**

`services/privacy/account_lifecycle.py:53` describes leaf-first deletion, but
`_delete_order` returns parents before dependent children. Using the existing
account-lifecycle fixture with `PRAGMA foreign_keys=ON`,
`delete_buyer_account_data` raised `IntegrityError: FOREIGN KEY constraint failed`
at `DELETE FROM conversations` while messages still referenced the conversation.

The existing test engine in `test_account_lifecycle.py:30` does not enable SQLite
foreign keys. Its passing deletion test therefore misses this failure. The
PostgreSQL workflow currently exercises migration, reservation concurrency, and
synthetic restore; it does not run this account-deletion scenario.

**Acceptance:** fix dependency order and preserve buyer scope while breaking nullable
cycles. Test two buyers, nullable links, messages/artifacts, completed purchases,
pilot history, and rollback on failure under PostgreSQL constraints. Verify shared
dealer records and the other buyer survive. Resolve the documented retention
conflict before treating hard deletion of payment/consent/audit evidence as accepted:
the billing boundary calls those records immutable, while the new erasure flow
deletes reachable rows. Any external blob backend must participate in erasure too.

## Execution sequence

| Order | Deliverable | Completion evidence |
|---|---|---|
| 1 | Fix the three reproduced issues in small, scoped changes. Start with the dealer-send boundary, then conditional quote handling and account deletion. | Regression cases fail before the changes and pass afterward; valid purchases, approved sends, quote totals, and buyer isolation remain intact. Run the full backend suite, pricing/Closing Shield checks, and applicable web checks before publishing. |
| 2 | Establish the actual operational baseline and verify the $19/$29 buyer journey. | Inspect service configuration without exposing secrets; verify API/web/worker deployed commits, worker loops, operator auth, Stripe mappings, mailbox readiness, Sentry delivery and smoke scheduling. Prove fresh non-canary signup → audit import → test-mode purchase → entitlement → useful result → signed refund → access revocation on desktop and mobile. Check repeat and reordered webhooks. |
| 3 | Finish pilot evidence, accounting, and recovery. | Reply → conversation → extracted usable quote → leaderboard → notification → immutable web/PDF report is demonstrated without injecting evidence fields. Attribute parser/OCR/ZenGuide and other billable work to durable engagement usage, reserve before calls, retain unknown usage, reconcile provider charges, and enforce the $10 budget. Exercise cancellation/refund/send/restart races on PostgreSQL. |
| 4 | Complete controlled provider acceptance and launch reviews. | An explicitly authorized OTDZEN-owned-inbox canary proves delivery, threaded reply ingestion, suppression, report delivery, and refund behavior. An isolated backup restore is verified. Qualified Texas and operational review records reference real evidence and the exact contract digest. Record operational acceptance after proof exists. |
| 5 | Run one measured Texas paid engagement, then decide whether to expand. | The buyer receives the promised report or qualifying refund; actual costs, provider outcomes, exceptions, owner minutes, and elapsed business days reconcile. Broader recruitment follows this evidence. |

Operational inspection in step 2 should include audit records from the `e1eb545`
deployment onward. The latest handoff asks about the window before `287063a`;
the remaining reply bypass means that review should not assume the exposure ended
with that fix. Inspect counts and bounded redacted records before deciding whether
any follow-up is necessary; this review has not established an actual incident.

The existing canary runbook needs a sequencing clarification: it asks for
operational acceptance before running the provider round trip that is itself
required for acceptance. Specify a bounded internal test path distinct from
paid-customer launch approval. Never manufacture an approved review to run a test.

For an authorized implementation release, follow `AGENTS.md`: confirm and
fast-forward `main`, stage intended files only, push directly to `origin/main`,
and verify exact-SHA CI plus the affected Render deployments. The current request
is review and planning, so this document has not been committed or pushed.

## Documentation reconciliation

Use the documents by purpose rather than treating every historical status as current:

| Documents | How to use them now |
|---|---|
| `AGENTS.md`, `packages/core/launch_pricing.json` | Repository conventions and canonical package/contract definitions. |
| `docs/codex-review.md`, `docs/launch-readiness-review.md` | Recent implementation and review history; amend completion claims with verification evidence and the findings above. |
| `docs/current-state.md`, `docs/pilot-implementation-status.md` | Consolidate into a dated status ledger separating implemented, locally verified, deployed, provider-verified, and launch-approved. |
| `docs/pilot-texas-review-packet.md`, `docs/billing-checkout-boundary.md` | Retain the substantive review, payment, consent, and evidence requirements; update stale disabled/canary wording. |
| `CODEX_LAUNCH_HANDOFF.md` | Retain product intent and buyer acceptance criteria; its July status ledger and next-pass instructions are historical. |
| `CHATGPT_CODEX_HANDOFF.md`, `codex_review/*.md`, older README/dev/demo/provider sections | Mark historical status clearly and point to the dated ledger. Do not rebuild features merely because an April note calls them missing. |
| `docs/astra-migration.md` | Preserve the measured workload boundary: OCR, catalog, and ZenGuide active on Astra; parser, voice, and research held. No additional model migration is needed for the next milestone. |
| `docs/site-migration.md`, `site/CAPABILITIES.md`, `site/evidence/qa-report.md` | Separate marketing-preview history. Domain migration and service retirement are outside the launch sequence. Preserve the working public audit entry point. |
| `apps/ios/README.md`, `apps/web/README.md`, ZenGuide prompts and article Markdown | Platform guidance and product content. The iOS README needs synchronization with in-app approval changes; the web README remains a starter template. These are not launch receipts. |

Specific contradictions to correct: `current-state.md` labels configuration-dependent
features as live; the pilot status still says the outbound retry loop is on after
the latest fix disabled it; the older legal packet says no retention job is enabled
while `render.yaml` enables it. Package price copy must continue to derive from
`launch_pricing.json` rather than scattered historical prose.

Keep broader UI restructuring, dealer intelligence, inventory expansion, Sites/DNS
migration, new states/channels, and additional iPhone features behind the verified
transaction and pilot milestones. Address buyer-blocking UX issues discovered in
the actual journey as part of that verification.

## Verification performed in this review

- Confirmed local branch `main` and remote `origin/main` both at `90f65ca`.
- Reviewed recent handoffs, pilot/review documents, runtime configuration and
  relevant code; surveyed historical Markdown and platform/content guidance.
  This was targeted validation, not an exhaustive audit of the 159-file change.
- Ran 46 existing tests across launch pricing, account lifecycle, send guardrails,
  operator auth/health, pilot boundaries, evidence enrichment, entitlements, and
  checkout: all passed, with two dependency deprecation warnings.
- Ran the three additional reproductions described above. No production writes,
  real model calls, provider payments, or outbound messages were made.
- Verified [CI Verification](https://github.com/tinatsntx/otdzen/actions/runs/34624881996)
  and [Pilot PostgreSQL Proof](https://github.com/tinatsntx/otdzen/actions/runs/34624881993)
  succeeded for `90f65ca`. CI includes backend/evaluations and web lint/build.
  The full suite and web build were not rerun locally during this review.
- Read production API `/health`: `status=ok`, `database=ok`, migration
  `c0d1e2f3a4b5`, SHA `90f65caaf0efda977140939d305263ad6db62347`.
- Render service/deployment enumeration was unavailable because the connector had
  no selected workspace. Worker/web deployment state, dashboard secrets, runtime
  send history, review records, real revenue, and provider acceptance remain
  unverified in this review. API health does not establish those facts.
- Preserved the pre-existing untracked `# OTDZEN what is missing to be full.txt`.

Next assignment after release verification: produce one reconciled readiness ledger
and execute the fresh-buyer $19/$29 acceptance path described above.
