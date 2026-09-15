# OTDZEN Readiness Ledger — September 15, 2026

Single reconciled status ledger, per `docs/next-steps-2026-09-11.md`.
Deployed code: `main` / `origin/main` at `3e1e026` (CI Verification +
Pilot PostgreSQL Proof green; API, worker, and web live on this SHA).

Status tiers used here:

- **Implemented** — code exists and is wired.
- **Locally verified** — tests/evals prove the behavior on synthetic data.
- **Deployed** — present in the running production services.
- **Provider-verified** — proven end-to-end against the real provider
  (Stripe, SendGrid, IMAP, Twilio, Stripe Identity) in production.
- **Launch-approved** — the corresponding recorded gate/review is complete.

## Package checkout and entitlements

| Capability | Implemented | Locally verified | Deployed | Provider-verified |
|---|---|---|---|---|
| Free Quote Audit intake | yes | yes | yes | n/a (no provider) |
| $19 / $29 Stripe checkout + entitlements | yes | yes | yes | **not yet** — fresh-buyer journey pending |
| Refund → entitlement revocation | yes | yes | yes | not yet |
| $99 activation checkout (blocked until reviews) | yes | yes | yes | intentionally closed |
| Webhook replay receipts (Stripe ×3, Twilio ×4) | yes | yes | yes | partially — real deliveries untested |

## Auth and operator access

| Capability | Status |
|---|---|
| Email/password register, login, reset | deployed; reset tokens bound to password hash + session version |
| Apple / Google OIDC | deployed |
| Operator HMAC session tokens | deployed; **fails closed in production when the secret is unset** |
| `OTDZEN_OPERATOR_SESSION_SECRET` | `sync:false` — must be the **same value on API and web** services; confirm in Render dashboard |

## Dealer outreach safety

| Guardrail | Status |
|---|---|
| Legacy non-pilot send path | **disabled** — worker retry loop off; API auto-sends + manual send require `autopilot_request` entitlement; 3-attempt cap; messages stay drafts |
| Pilot dispatcher | gated on paid engagement, approval, suppression, caps, canary allowlist (fails closed when unset), kill switch |
| `resolve_gate` high-risk approvals | live Stripe Identity re-check (`identity_release_allowed`) |
| Inbound reply handling | ingests into conversations/quotes; auto-reply send path shares the retired legacy sender → replies land, auto-responses don't send |

**Open audit item:** inspect `dealer_outreach.auto_sent` audit events between
the `e1eb545` deploy (~02:53 UTC Sep 11) and the `287063a`/`bc1b7d1`
deploys — the only window where unpaid ungated sends were possible.

## Quote evidence and pilot engine

| Capability | Status |
|---|---|
| Parser enrichment (VIN check-digit validated, validity windows, conditions) | implemented + golden-verified; unresolved conditions now block usable counts |
| Report conditions separated from review reasons | done in web + PDF |
| Real dealer-reply extraction end-to-end | **not provider-verified** — synthetic fixtures only |
| Usage metering against the $10 engagement budget | wired around dispatch; **measures zero — no model calls inside the scope yet** |
| Offer retraction / alternate-VIN / expired-offer handling | partially open per next-steps acceptance |

## Buyer privacy and data lifecycle

| Capability | Status |
|---|---|
| `GET /api/account/export` | deployed; secrets/blob bytes stripped |
| `DELETE /api/account` | deployed; `confirm=DELETE` + password re-auth; **409s when payment, activation-payment, or launch-review records exist** — those require a reviewed retention process |
| Retention sweep (delivery events 90d, receipts 30d) | deployed, `OTDZEN_WORKER_ENABLE_DATA_RETENTION=true` |
| External blob erasure (artifact storage `filesystem` mode) | not implemented — DB blob mode only for now |

## Observability and deployment

| Item | Status |
|---|---|
| `/health` (DB probe, Alembic revision, git SHA) | deployed; verified reporting `3e1e026` |
| Sentry | wired API/worker/web; **`OTDZEN_SENTRY_DSN` `sync:false` — set in dashboard or it stays a no-op** |
| `alembic upgrade head` pre-deploy + hash-locked pip | in `render.yaml`; **dashboard build/start commands reportedly diverge from portions of render.yaml — reconcile** |
| Production smoke cron (30 min) | configured; 8/8 checks reported passing on the final commit |

## Launch gates (closed by design)

| Gate | State |
|---|---|
| `qualified_texas_legal` review | not recorded — blocks $99 checkout + live outreach |
| `operational_acceptance` review | not recorded — same block |
| Internal-canary provider round trip | requires `OTDZEN_AUTOPILOT_INTERNAL_CANARY_TARGETS_JSON` (dashboard-only) pointing at an OTDZEN-owned dealer inbox |
| Measured first paid Texas engagement | after canary evidence |
| Isolated restore of a production backup | not yet performed |

## Next acceptance path (requires live services — owner action)

Fresh non-canary buyer: signup → quote audit import → **test-mode** $19
purchase → entitlement granted → result visible → operator-signed refund →
access revoked. Then repeat/reorder webhook deliveries. Run on desktop and
mobile web. Do **not** run a $99 engagement until the canary path above is
proven.

## Document map (after this ledger)

- `docs/next-steps-2026-09-11.md` — the controlling review/remediation record.
- `docs/codex-review.md`, `docs/launch-readiness-review.md` — implementation
  history for the `e1eb545` + `287063a` work.
- `docs/current-state.md`, `docs/pilot-implementation-status.md` — feature
  inventory and pilot gates; this ledger is the dated status of record.
- Older handoffs (`CHATGPT_CODEX_HANDOFF.md`, `codex_review/*`,
  `CODEX_LAUNCH_HANDOFF.md`) — historical; don't rebuild features from them.
