# OTDZEN readiness ledger — September 15, 2026

This is the dated status of record. Historical feature inventories are not current provider acceptance evidence. Observation references below point to [sanitized coordinator records](evidence/readiness-2026-09-15.json); each record identifies its environment, full commit, UTC observation time and source.

The historical application-change baseline is `3e1e026c07b5c117df451db195efe3cb982010b7`. The initial operational observations below were made on documentation commit `1e0eff0271623bf674dad54155fbe5a5b6e4c228`. At **19:17:39 UTC**, production API/web/worker and acceptance API/web were all live on **`5a99dd71c0a7c52c8d0ffe3ccbd30976ddf78680`**, the reviewed implementation used for all four successful journeys. See [deployment records](evidence/checkout-acceptance-2026-09-15/deployments-before-evidence-publication.json). These are dated deployment observations, not a claim that a later documentation commit is already deployed.

## Five status tiers

- **Implemented:** code exists and is wired; this alone proves no runtime result.
- **Locally verified:** named automated checks passed on a stated revision.
- **Deployed:** the stated commit is present in the named running environment.
- **Provider-verified:** actual provider/browser evidence reconciles with durable application records. Stripe test-mode verification is a separate claim from production payment verification.
- **Launch-approved:** required legal/operational reviews are recorded and valid.

Missing evidence stays unverified. A gate passing locally does not imply the corresponding provider or launch tier has passed.

## Production observations

All entries concern production commit `1e0eff0271623bf674dad54155fbe5a5b6e4c228` on September 15, 2026.

| Item | Dated observation and evidence | Current implication |
|---|---|---|
| API/worker build drift | 16:42:34 UTC, `production-command-repair`: dashboard installs lacked `--require-hashes`; API migrations ran in the start command. Commands corrected to match `render.yaml`, migrations in pre-deploy. | Configuration repaired; code baseline unchanged. |
| Smoke cron | 17:01:30 UTC, `scheduled-smoke`: no deployed cron existed; `crn-dakn5qjl550s73eqklig` provisioned after duplicate check. Actual 17:00 scheduled run passed 8/8 checks. | Deployed and scheduled execution verified; public smoke coverage does not prove a purchase journey. |
| Operator secret | 16:44:08 / 16:46:10 UTC: API missing, web present. At 17:22:53 UTC, `operator-auth-repair`: API populated from existing web secret; valid signature 200, invalid 403, signed web proxy 200. | Shared-secret configuration repaired and verified; web secret preserved. SSR forwarding fix subsequently published and verified by exact-commit Node regressions; deployment is recorded separately above. |
| Health after corrections | 17:22:59 UTC, `health-after-config-repairs`: status/database `ok`, Alembic `c0d1e2f3a4b5`. | Production API healthy at the recorded deployed commit. |
| Sentry | API 16:44:08, web 16:46:10, worker 17:09:56 UTC, corresponding `secret-presence-*` records: DSN absent on all three. | Confirmed gap; no source identified. Owner does not know of an existing project. Configuration open; no secret values recorded. |
| Launch reviews | 16:45:09 UTC, `bounded-send-audit`: no launch-review records in the database. | No qualified Texas legal or operational acceptance review established; launch approval closed. |
| Canary targets | Not inspected in this pass. | Unverified; unchanged and outside checkout acceptance scope. |

## Historical send audit

The audited window is **September 11, 02:53:00 inclusive to 22:58:00 exclusive UTC**. This is a bounded audit, not a claim that sends were possible only in this window or proof about all historical activity.

At 16:45:09 UTC on September 15, protected production API-shell read-only queries found zero matching `dealer_outreach.auto_sent`, `message.auto_reply_sent`, and `message.sent` events; zero outbound messages by `sent_at`; and zero email-delivery records by `created_at`. Database identity was `otdzen_postgres`; the private connection reported TLS enabled. External certificate-verified access failed; TLS and network restrictions were not weakened (`bounded-send-audit`).

At 17:13:56 UTC, protected worker-shell read-only queries also found zero outbound records created in the window, including unsent/provider-linked rows, and zero delivery records by `occurred_at` (`bounded-send-audit-refinement`). There were no matching records to classify: authorized 0, unauthorized 0, indeterminate 0. The bounded application-record audit is complete; absence in retained records does not establish provider-wide or all-history absence.

## Repository implementation and acceptance

The **legacy non-pilot sender is unconditionally retired**. It is not reopened by an entitlement, retry cap, or configuration flag. The separately gated pilot dispatcher retains policy and approval requirements. Implementation source: `services/api/main.py`, `send_message_via_policy`; baseline `3e1e026` inherited by `1e0eff0`. This is an implementation statement, not a dealer-delivery test.

Published implementation adds `render.acceptance.yaml`, the read-only `preflight`/`audit`/`verify` CLI, manifests and coordinator instructions. It also fixes refund-before-paid reconciliation, signed operator SSR forwarding, and a reproduced imported-request crash when optional `target_otd` is null. The last defect was observed against acceptance `2826258c73f5d00fbb1955d5b7d17d0f890e3b33` at 17:52:04 UTC; see [failure evidence](evidence/checkout-import-failure-2026-09-15.json). The successful desktop journey on `5a99dd7` rendered the same null-target case and completed payment/refund acceptance.

Local checks are preserved in [checkout-local-2026-09-15.json](evidence/checkout-local-2026-09-15.json), using base `1e0eff0` plus scoped hashes. Exact implementation commit **`5a99dd7`** then passed [CI Verification 35005238917](https://github.com/tinatsntx/otdzen/actions/runs/35005238917): **962 backend tests passed, 3 skipped**, 53 OpenAI contract tests, pricing/Closing Shield and the evaluation gates, web lint/build and four web regressions. Backend completion was observed at 18:12:03 UTC. [PostgreSQL proof 35005238820](https://github.com/tinatsntx/otdzen/actions/runs/35005238820) also passed on that commit, including concurrent paid/refund/duplicate handling and restore. These hosted synthetic checks establish code readiness; actual test-provider results follow separately.

| Capability | Implemented | Locally verified | Deployed | Provider-verified | Launch-approved |
|---|---|---|---|---|---|
| Existing $19/$29 checkout and entitlement interfaces | Present; fixes included in `5a99dd7` | Local receipt and exact-commit CI above | Production and acceptance `5a99dd7` at 19:17 UTC | **4/4 Stripe test-mode browser journeys passed**; production payments unverified | No |
| Early-refund reconciliation and signed operator SSR forwarding | Published in `e8997fd`, inherited by `5a99dd7` | Targeted tests, full CI and PostgreSQL concurrency proof passed | Production and acceptance `5a99dd7` | Actual paid/refund replays preserve revocation; refund-before-paid concurrency itself remains automated-provider-fixture evidence | No |
| Four package/viewport acceptance journeys | Blueprint, verifier and runbook published | Verifier fixtures and exact-commit CI passed | Separate API/web/PostgreSQL 15; no worker/cron | Browser/provider steps passed; strict certificate-verified DB audit remains unverified | No |
| Dealer-reply extraction and inbox round trip | Prior implementation inventory | Synthetic evidence only | No fresh provider claim | Unverified; deferred until checkout milestone | No |
| $99 engagement and live outreach | Separate existing gated implementation | Outside this milestone | Existing gates remain | Unverified | No reviews recorded |

## Test-provider acceptance evidence

All entries below used acceptance commit **`5a99dd71c0a7c52c8d0ffe3ccbd30976ddf78680`** and actual Stripe Sandbox Checkout, signed direct-API webhooks, full test refunds, and resends of the original paid/refund events. Each buyer used a new tab following sign-out and a distinct synthetic account. Desktop CSS viewport was 1440×900; mobile was 390×844 with mobile and touch emulation. They were separate authenticated sessions, not separate incognito profiles.

| Package / viewport | Buyer / request / purchase / closing audit | Final DB observation (UTC) | Result |
|---|---|---|---|
| $19 desktop | 3 / 3 / 2 / 1 | 18:31:00 | Refunded, revoked, final 402; two unique provider receipts |
| $19 mobile | 4 / 4 / 3 / 2 | 18:41:24 | Refunded, revoked, final 402; two unique provider receipts |
| $29 desktop | 5 / 5 / 4 / 3 | 18:52:59 | Refunded, revoked, final 402; two unique provider receipts |
| $29 mobile | 6 / 6 / 5 / 4 | 19:03:36 | Refunded, revoked, final 402; two unique provider receipts |

The [evidence summary](evidence/checkout-acceptance-2026-09-15/summary.json) supplies exact timestamps, provider IDs and record references. Its [README](evidence/checkout-acceptance-2026-09-15/README.md) explains the 48 step receipts, 16 screenshots, excluded setup attempts and capture limitations. Each useful result displayed a durable Closing Shield audit of the synthetic $1,500 total increase and added protection package with approval gates retained. All **20** actual webhook deliveries returned 200; database reconciliation found four purchases, eight unique provider receipts, eight scoped usage rows and four closing audits.

At 19:06:57 UTC, final acceptance [preflight](evidence/checkout-acceptance-2026-09-15/preflight-final-service.json) passed **34/34**. The strict [audit](evidence/checkout-acceptance-2026-09-15/audit-final-service.json) and [verify](evidence/checkout-acceptance-2026-09-15/verify-final-service.json) receipts remain **unverified**, with the database access check unresolved. A separate [protected-shell coordinator reconciliation](evidence/checkout-acceptance-2026-09-15/coordinator-reconciliation.json) passed **115 checks**, including all eight real Stripe GET event validations and browser/database reconciliation; its strict database certificate check remains explicitly unverified. This does not bypass or claim a pass for the strict verifier.

Render documents that [private Postgres connections use self-signed certificates and do not support `verify-ca`/`verify-full`](https://render.com/docs/postgresql-creating-connecting#ssl-modes-for-internal-connections). The configured external allowlist is empty. No TLS verification or network restrictions were weakened. Certificate-verified database access remains a concrete blocker for the verifier requirement.

The **milestone remains open** because strict database verification and the missing production Sentry source are unresolved. Sentry collects application errors; no existing OTDZEN project/DSN was found, and the owner does not know of one. No new Sentry account, credential or project was created. Production payment verification, paid model/OCR validation, dealer inbox acceptance and launch approval remain outside this result.

## Archive and retained resources

The synthetic database was archived at **19:09:52 UTC** with PostgreSQL 15.19 `pg_dump`. At **19:14:00 UTC**, an actual restore into a separate local PostgreSQL 15.17 container with **no network and no published ports** succeeded: all **92 table counts** and Alembic revision `c0d1e2f3a4b5` matched. See the [restore receipt](evidence/checkout-acceptance-2026-09-15/archive-restore-receipt.json). The private 641,468-byte archive has SHA-256 `784bb44ddd3e5f4e35c2438a6502125cc6e436a2a9eed7bf21e7ead57ef9e8e8` and is retained under the ignored local `output/checkout-acceptance-2026-09-15/` directory with access restricted to the user, SYSTEM and Administrators. Credentials and raw archive data are absent from Git.

The archive includes six synthetic setup buyers and five purchases: four completed/refunded matrix purchases plus one abandoned unpaid setup checkout. Those setup attempts are excluded from acceptance. The three temporary Render resources and test webhook are retained pending strict database verification, with automatic deployment disabled; paid hosting resources remain provisioned. Stripe test records are preserved. Production API health was 200 with database `ok` at **19:17:42 UTC** on `5a99dd7` ([receipt](evidence/checkout-acceptance-2026-09-15/production-health-before-evidence-publication.json)).

## Next execution and document map

Use [checkout-acceptance-runbook.md](checkout-acceptance-runbook.md) for the separate API/web/PostgreSQL stack, exact manifests, four fresh buyers, required 402 checks, useful results, real webhook replay/refund proof and private archive/restore before cleanup. Never copy production credentials wholesale.

- [next-steps-2026-09-11.md](next-steps-2026-09-11.md): controlling earlier review.
- `current-state.md`, `pilot-implementation-status.md`: feature inventory and historical context; not substitutes for dated evidence.
- Older Claude/SWE-2/Codex handoffs: implementation history, not current launch approval or provider receipts.
