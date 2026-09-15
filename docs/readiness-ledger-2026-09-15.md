# OTDZEN readiness ledger — September 15, 2026

This is the dated status of record. Historical feature inventories are not current provider acceptance evidence. Observation references below point to [sanitized coordinator records](evidence/readiness-2026-09-15.json); each record identifies its environment, full commit, UTC observation time and source.

The application-change baseline is `3e1e026c07b5c117df451db195efe3cb982010b7`. Production API, worker and web were running the later documentation commit `1e0eff0271623bf674dad54155fbe5a5b6e4c228` during these September 15 observations. Do not substitute the application baseline for the deployed commit.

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
| Operator secret | 16:44:08 / 16:46:10 UTC: API missing, web present. At 17:22:53 UTC, `operator-auth-repair`: API populated from existing web secret; valid signature 200, invalid 403, signed web proxy 200. | Shared-secret configuration repaired and verified; web secret preserved. SSR forwarding fix separately awaits publication. |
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

Current local work based on `1e0eff0` adds the isolated acceptance Blueprint, read-only verifier and coordinator runbook. Targeted reproduced fixes cover an early refund arriving before the paid webhook and server-rendered operator requests omitting the signed token. Local verification is recorded at 09/15/2026 17:24:01 for environment local-synthetic, base commit 1e0eff0271623bf674dad54155fbe5a5b6e4c228 plus scoped file hashes in [checkout-local-2026-09-15.json](evidence/checkout-local-2026-09-15.json). Targeted tests, web lint/build and evaluation gates passed. Full runs exposed two timing-sensitive test failures; the exact-replay fixture was corrected and its targeted suite passed. Exact-commit full CI and PostgreSQL proof remain required. These changes are not yet provider-verified.

| Capability | Implemented | Locally verified | Deployed | Provider-verified | Launch-approved |
|---|---|---|---|---|---|
| Existing $19/$29 checkout and entitlement interfaces | Present at `1e0eff0` | Local receipt above; exact-commit full CI pending | Production `1e0eff0` | Stripe test mode: unverified; production payments: unverified | No |
| Early-refund reconciliation and signed operator SSR forwarding | Local changes based on `1e0eff0` | Targeted regressions passed; local receipt above; CI pending | Pending publication | Unverified | No |
| Four package/viewport acceptance journeys | Verifier and runbook prepared locally | Verifier fixtures are synthetic tests only | Temporary stack pending | 0/4 accepted | No |
| Dealer-reply extraction and inbox round trip | Prior implementation inventory | Synthetic evidence only | No fresh provider claim | Unverified; deferred until checkout milestone | No |
| $99 engagement and live outreach | Separate existing gated implementation | Outside this milestone | Existing gates remain | Unverified | No reviews recorded |

The acceptance milestone requires all four real Stripe **test-mode** browser journeys plus required production operational checks. It remains open while service evidence or the Sentry configuration source is missing. No real-money purchase, dealer message, inbox canary, or launch approval follows from a local test result.

## Next execution and document map

Use [checkout-acceptance-runbook.md](checkout-acceptance-runbook.md) for the separate API/web/PostgreSQL stack, exact manifests, four fresh buyers, required 402 checks, useful results, real webhook replay/refund proof and private archive/restore before cleanup. Never copy production credentials wholesale.

- [next-steps-2026-09-11.md](next-steps-2026-09-11.md): controlling earlier review.
- `current-state.md`, `pilot-implementation-status.md`: feature inventory and historical context; not substitutes for dated evidence.
- Older Claude/SWE-2/Codex handoffs: implementation history, not current launch approval or provider receipts.
