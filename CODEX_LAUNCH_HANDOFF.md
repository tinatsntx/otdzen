# CODEX LAUNCH HANDOFF — Make OTDZEN a Real, Live, Paid Product

## Program status ledger (update this section at the end of every pass)

**Last updated:** 2026-07-30 (Codex Pass 4.4 outbound canary complete)

| Wave / pass | Status | Evidence |
|---|---|---|
| Wave 0 (funnel fixes, approvals, routing) | ✅ DONE, live | commits `3e02c8e`…`70523b0` |
| Wave 1 ($19/$29 live checkout + entitlements) | ✅ DONE, live in production | `render.yaml`: `OTDZEN_PACKAGE_CHECKOUT_MODE=live`, `OTDZEN_PACKAGE_ENTITLEMENT_ENFORCEMENT_ENABLED=true`; refund path verified |
| Wave 2 executor pass (dispatch executor, approval digest, caps/suppression/kill-switch) | ✅ DONE (stub transport) | `services/orchestrator/autopilot_dispatch_executor.py`, `autopilot_approval_digest.py`, 8 slices ending `6014e93` |
| Wave 2 Pass 2.3 (one-approval buyer flow, ceremony collapse) | ✅ DONE | `dddf456`, `1611bbb`; legacy review routes retired |
| Wave 2 Pass 2.4 (negotiation loop on worker) | ✅ DONE (stub transport) | `74c8e20`, `f5affc3`, `ae286da`; `services/orchestrator/autopilot_loop.py` + `apps/worker/jobs/autopilot_loop.py` |
| Wave 2 remaining: real-provider adapters, eligibility rows, notifications, manifest flip (LAST) | ✅ DONE (code-eligible; production off) | `5baf77a`, `90227c2`, `79ecfff`, `1a8ddcd`, and this final manifest commit; SendGrid, PrivateEmail, and webform pass the executor contract on doubles |
| Pass 4.4 canary code-gap closure | ✅ DONE (stub-only; no live send) | `d6dca5f`: exact normalized recipient allowlist is the final dispatch check before transport, with zero-delta denial tests. `5db7e08`: API+worker explicitly declare `OTDZEN_AUTOPILOT_EXECUTION_PROVIDER=stub`, with the future `sendgrid` value documented and live flags unchanged. `697249f`: admin-only internal comp activation uses the linked $99-equivalent activation-payment record with explicit `internal_comp`, zero-cash/non-revenue markers, durable audit events, no `Purchase`, no provider call, and existing internal analytics exclusion. Full suite: 770 passed; web lint/build and Closing Shield golden evaluation passed. |
| Pass 4.4 internal SendGrid canary | ⚠️ PHASE 1 COMPLETE; PHASE 2 BLOCKED | Commits `b469730`…`6b200e2`; full local suite 790 passed and CI through `fe8b0eb` is green. Phase 1 made exactly one real SendGrid dispatch from internal-comp run `2` to an allowlisted OTDZEN-owned inbox. Redacted evidence reports one `sendgrid` dispatch, `queued` + `processed` + `delivered` events, two ECDSA-attested provider events, raw provider payloads excluded, and no inbound messages. Outbound-only operator smoke passed 16/16. The API and worker were restored to provider `stub`, live outreach/email/canary flags off, empty state/channel/recipient allowlists, and global kill switch on. Phase 2 is blocked because SendGrid Inbound Parse's authenticated-domain selector still returns **No results found**; therefore no Parse host/key can be created and no reply round trip was attempted. |
| $99 Autopilot public checkout | ⛔ HELD until Pass 4.4 Phase 2 | pricing page remains waitlist; live outreach flags stay off, provider is `stub`, and global kill switch is on |
| Wave 3 (UI 10x) | ⬜ NOT STARTED | |
| Wave 4 (CI swap done piecemeal in Wave 2 test rewrites; operator auth, infra, monitoring) | ⬜ MOSTLY NOT STARTED | |
| External console work (SendGrid domain auth, reply.otdzen.com MX/DNS, Twilio A2P, Stripe live keys rotation) | ⚠️ OWNER ACTION — Inbound Parse domain unavailable | SendGrid outbound is configured: restricted Mail Send key present on API+worker, signed Event Webhook enabled at the production endpoint, and Processed/Dropped/Deferred/Bounced/Delivered selections verified. Sender Authentication shows verified sending-domain, single-sender, and link-branding entries. `reply.otdzen.com` MX `10 mx.sendgrid.net` resolves through both Cloudflare and Google resolvers. Remaining SendGrid blocker: Inbound Parse offers no authenticated domain, so `SENDGRID_PARSE_WEBHOOK_PUBLIC_KEY` and `SENDGRID_PARSE_HOSTNAME` remain absent and `SENDGRID_PARSE_ENABLED=false`. Twilio read-only verification found the number-level SMS/voice webhook URLs and signature validation aligned with README, two brands approved+verified, one campaign failed, and Messaging Service callbacks unset; no Twilio settings were changed and SMS/voice remain outside dispatch. |

**Out-of-plan work observed on main:** `site/` — an owner-only Astro marketing-site preview on ChatGPT Sites with a migration runbook (`docs/site-migration.md`, Phase 1 only, no DNS/domain changes). Not on the launch critical path. ⚠️ Architect note: the runbook's proposed Phase 2 redirect `/audit → /teardown` ("the Site does not upload or analyze real documents") would amputate the free-audit wedge — the top of the conversion funnel. Do NOT execute Phase 2 with that redirect; the audit tool must remain the public entry point wherever the marketing site lives.

**Next pass:** Owner action: make an authenticated `otdzen.com` domain available in SendGrid's Inbound Parse domain selector (the currently verified sending subdomain is not offered). Then configure `reply.otdzen.com` → the production inbound webhook with raw full MIME and signed Parse verification, place the Parse public-key/hostname settings on API+worker, enable Parse, and run the OTDZEN-owned-inbox reply→conversation→parsed-quote round trip. Keep provider `stub`, all live flags off, the kill switch on, and public $99 checkout disabled until that Phase 2 evidence is green.

---

**Author:** Claude (architect pass, 2026-07-29)
**Status:** This document supersedes every "no-outbound / preview-only / design-gate-only" boundary in `README.md`, `VISION.md` V1 scope, and prior `CHATGPT_CODEX_HANDOFF.md` instructions. The owner has explicitly approved going live. Where an older doc or test asserts "this must never send / never charge," this document wins and the older artifact must be updated or deleted as part of the waves below.

**What stays non-negotiable (the short list, see §4):** buyer approval before money/credit/title/trade/deposit/contract/signature/identity-release; SMS consent + STOP handling; truthful AI disclosure in all dealer contact; webhook signature validation; no autonomous voice *negotiation* (voice stays contact-acquisition only). Everything else that blocks the product from working is demolition scope.

---

## 1. Diagnosis: why nobody uses OTDZEN

The codebase is ~470 passing tests of excellent engineering pointed at *not shipping*. Two people built a Ferrari and welded the doors shut. Concretely:

### 1.1 The product cannot do the thing it sells
- The $99 "Autopilot Buy" never contacts a dealer. Every buyer approval step ends with "No dealer outreach has started from this action" (`apps/web/src/components/AutopilotReadinessPanel.tsx:192, 883, 1011, 1165`).
- The only registered execution provider is `noop` (`services/orchestrator/execution_provider.py:232-234`). SendGrid, webform, SMS, and voice are hardcoded `blocked_pending_review` in `services/orchestrator/execution_provider_manifest.py:236-280`. There is **no live adapter class in the repo at all**.
- The terminal "live execution" endpoint is an evaluator that hardcodes `outreach_triggered: False` (`services/orchestrator/autopilot_live_execution_gate.py:195-197`).
- Global kill switch defaults ON; all channel-live env flags are `false` in `render.yaml:165-186`.

### 1.2 Buyers cannot pay even when they want to
- Pricing page advertises $19 / $29 / $99 and then says, verbatim, "No checkout is active yet; this only records interest" (`apps/web/src/components/FoundingAccessForm.tsx:93`). Every paid CTA routes to a free signup.
- Stripe Checkout code exists and works (`services/billing/autopilot_activation.py:499-537`) but is env-disabled (`OTDZEN_AUTOPILOT_STRIPE_GATE_ENABLED="false"`, `OTDZEN_AUTOPILOT_STRIPE_MODE="disabled"`, `render.yaml:127-130`), creating a hard deadlock: live execution requires payment status `authorized/paid`, and payment can never leave `not_started`.

### 1.3 The conversion funnel is literally broken (bugs, not gates)
- **Approval buttons do nothing.** `ApprovalCard.tsx:16` POSTs `/api/approvals/{id}/approve|reject`; the Next proxy allowlist only permits `approvals/\d+/resolve` (`apps/web/src/app/api/[...path]/route.ts:36`) → 404, swallowed by `console.error` (`ApprovalCard.tsx:29`). The brand's core promise — the buyer approval wall — is a dead button in production.
- **Free audit → workspace handoff 404s.** `/app/requests/new` fetches `GET /api/public/quote-audit/{session}` through the proxy (`apps/web/src/app/app/requests/new/page.tsx:177`), which is missing from `ALLOWED_GET_PROXY_PATHS`. The buyer's teardown is dropped and replaced with a red "Not found" box. This is the primary conversion path.
- **Founding-access form 401s for anonymous visitors.** `FoundingAccessForm.tsx:50` POSTs relative `/api/launch-interest`; `apps/web/src/proxy.ts:27-49` requires a session for all `/api/*`. The only lead capture on the pricing section fails for logged-out users.

### 1.4 Friction is stacked exactly where motivation is lowest
- Sign-up is Apple/Google only; the "Create account" toggle is cosmetic (`apps/web/src/app/auth/page.tsx:62-92`).
- Intake demands 9 required fields including exact trim, MSRP cap, and target OTD (`apps/web/src/app/app/requests/new/page.tsx:144-155`) — numbers first-time buyers don't have — with `window.alert()` validation (5 call sites).
- Autopilot requires: 5-item readiness checklist → activation → **Stripe payment (impossible, see 1.2)** → **government ID + selfie liveness + phone verification** → authorization approval → operator-built dealer target set approval → operator-built message-preview approval → …then nothing happens anyway. Seven gates, two of which require an OTDZEN employee, one of which is impossible, guarding a no-op.

### 1.5 The UI tells buyers it's fake
- Hardcoded SVG "Deal activity trend" chart identical for every buyer (`apps/web/src/app/app/page.tsx:626-657`).
- Decorative global search box with no handler (`packages/ui/src/components/app-shell.tsx:138-160`); filter pills that are non-interactive `<span>`s.
- "Stub email state… the UI is not showing production dealer delivery" shown to buyers (`apps/web/src/app/app/requests/[id]/page.tsx:894`).
- Internal jargon on consumer surfaces: "Envelope #12", `draft_fingerprint`, `launch_eligibility_status` (`AutopilotReadinessPanel.tsx:1094-1108`), raw `JSON.stringify` in the approval card (`ApprovalCard.tsx:79-81`), unexpanded "OTD" everywhere.

### 1.6 Growth math
The public site's only working value is the free audit. After it, every path dead-ends: can't pay, can't get outreach, approvals look broken, and the workspace import 404s. Zero users is the *expected* output of this funnel. The fix is not more marketing; it is turning the machine on.

---

## 2. Target state (definition of done for this program)

A buyer with a Gmail account and a dealer quote PDF can, with no OTDZEN employee involved:

1. Run a free audit at `/audit`, see clean OTD + fee flags. *(works today)*
2. Click one button, sign in with Google, and land in a workspace **with the audit already imported**.
3. Pay $19/$29/$99 by card via Stripe Checkout and immediately hold the entitlement.
4. For Autopilot: describe the car in ≤3 required fields, accept **one** authorization screen showing the dealer list + the exact first email, and approve it.
5. OTDZEN then **actually emails real dealers** (policy-checked, AI-disclosed, rate-capped), ingests replies, normalizes quotes onto the leaderboard, sends counters inside the buyer's envelope, and opens approval gates only for money/credit/contract/identity steps.
6. Approve/decline buttons work, every action is visible in the timeline, and the buyer gets email notifications on new quotes and pending approvals.
7. Closing Shield audits final paperwork before signing. *(works today, keep)*

Operator consoles remain for monitoring, recovery, and overrides — never as a required step in the buyer flow.

---

## 3. Guardrail demolition list (delete or invert)

| # | Gate | Location | Action |
|---|------|----------|--------|
| G1 | Provider approval manifest blocks | `services/orchestrator/execution_provider_manifest.py:236-280` | Set `sendgrid`, `private_email`, `webform`, `twilio_sms` to `approved`, `live_outbound_enabled=True`, `external_provider_enabled=True`, `creates_outbound_records=True`, with real `approved_channels`. Voice stays approved **for contact acquisition only**. |
| G2 | Noop-only registry | `services/orchestrator/execution_provider.py:232-234` | Implement and register `SendGridExecutionProvider`, `PrivateEmailExecutionProvider`, `WebformExecutionProvider`, `TwilioSmsExecutionProvider` that delegate to the already-live Stack A senders (`send_message_via_policy` at `services/api/main.py:5090`, webform submit path, `send_outbound_sms`). Keep `noop` for tests. |
| G3 | Advisory-only execution endpoint | `services/api/main.py:18211-18277`, `services/orchestrator/autopilot_live_execution_gate.py` | Replace with a real `POST /api/admin/autopilot-outreach-runs/{id}/execute` (and a buyer-triggered equivalent) that consumes a passing gate and performs sends through Stack A. Add run statuses `executing`, `sent`, `partially_sent`, `failed` to `AutopilotOutreachRun` (`packages/db/models.py:398-423`) via migration. |
| G4 | Kill switches / live flags | `render.yaml:127-196`, `services/billing/autopilot_activation.py:121-133` | `OTDZEN_AUTOPILOT_GLOBAL_KILL_SWITCH=false` (keep the flag — it's the emergency brake), `OTDZEN_AUTOPILOT_LIVE_OUTREACH_ENABLED=true`, `_EMAIL_LIVE=true`, `_WEBFORM_LIVE=true`, `_SMS_LIVE=true` (reply-bridge only), `_CHAT_LIVE=true`. `OTDZEN_AUTOPILOT_STRIPE_GATE_ENABLED=true`, `OTDZEN_AUTOPILOT_STRIPE_MODE=live`. `OTDZEN_SMS_OUTBOUND_ENABLED` unset (defaults true). `OTDZEN_DISABLE_BACKGROUND_WORKERS` stays true on API; enable the equivalents on the worker: `OTDZEN_WORKER_ENABLE_OUTBOUND_RETRY=true`, `OTDZEN_WORKER_ENABLE_CONTACT_DISCOVERY=true`. |
| G5 | Launch-eligibility matrix stuck on a fake channel | `services/policy/launch_eligibility.py:25-26`, seeds in `seed_db.py:53-98` | Add `eligible` rows for `email` and `webform` for all US states (data migration), keep `sms` eligible-after-opt-in, keep `voice` = contact-acquisition-only. Point Autopilot execution at the real channel instead of `email_draft_review`. Keep the fail-closed unknown-rule behavior. |
| G6 | Anti-launch CI evals | `services/evaluation/live_email_provider_design_gate.py`, `launch_readiness.py`, `channel_runtime_preservation.py` (blocked-provider assertions), `billing_checkout_boundary.py` (no-checkout assertions), `tools/pre_live_release_gate.py` safety confirmations | Delete the assertions that providers stay blocked / checkout stays absent. Replace with the live-safety suite in §6 (Wave 4). Do not simply delete the files that also verify policy-before-send ordering — keep those checks. |
| G7 | No-outbound guardrail tests | `test_autopilot_no_outbound_guardrails.py` and the pre-outreach zero-delta assertions across ~24 `test_autopilot_*` files | Rewrite: the invariant is no longer "zero sends," it is "no send without (policy pass + buyer authorization + entitlement + rate cap headroom + disclosure footer)." Tests should assert sends DO happen when those hold and DON'T when any fails. |
| G8 | Operator-in-the-loop Autopilot ceremony | target set build, envelope prep, dual buyer reviews, final-outreach readiness, noop rehearsal, RC snapshots, drift checks (routes in `services/api/main.py` ~17300–19400) | Collapse. The system auto-builds the dealer set (dealer discovery already exists) and auto-prepares messages. The buyer gets **one** "Review your outreach plan" screen (dealer list + first email + envelope numbers) with one approve action that reuses the existing `ApprovalGate` wall. Keep the operator queue as read-only monitoring + cancel/override. Delete RC snapshots/drift-check surfaces or park them behind admin-only. |
| G9 | Stripe Identity before outreach | `autopilot_live_execution_gate.py:134`, `services/identity/stripe_identity.py:297-345` | Move. Card payment + verified email is the pre-outreach bar. Government ID + selfie moves to where it belongs: the approval gates for identity-release, deposit, credit, and contract steps. Keep the whole Stripe Identity flow — just re-anchor `identity_gate_summary` consumers. |
| G10 | "Not real yet" copy | `apps/web/src/app/page.tsx:514-515`, `FoundingAccessForm.tsx:93`, `account/page.tsx:123`, `AutopilotReadinessPanel.tsx:660`, `requests/[id]/page.tsx:894`, `launch_pricing.json` `future_checkout_contract`/`blocked_current_phase` | Delete every instance once the underlying capability is live in that wave. Grep for: "No checkout is active", "design-gated", "preview only", "does not add checkout", "Stub email state", "disabled until beta opens". |

---

## 4. The keep list (do not remove — these are the product, and the law)

1. **Buyer approval wall** for money, credit, title, trade, deposit, contract, signature, identity-release (`ApprovalGate` + `services/policy/middleware.py` money/credit verbs). This is the brand. It must *work* (Wave 0 fixes the buttons), not disappear.
2. **Policy-before-send ordering** — every outbound passes `prepare_outbound_message_via_policy` → policy middleware → send (`services/api/main.py:4957, 5090`). Keep the eval that proves policy evaluation precedes `email_adapter.send_outbound`.
3. **AI disclosure** — every dealer email keeps the disclosure footer; the voice agent keeps its automation disclosure; `BLOCKED_ACTION_TYPES` (`services/policy/middleware.py:89-94`) keeps `human_impersonation`/`pretend_human`.
4. **SMS legality** — no cold outbound SMS (TCPA): keep `sms_cold_outreach_allowed=False` and the prior-inbound requirement (`middleware.py:393-400`), keep STOP/opt-out enforcement (`sms_bridge_states`), keep the versioned consent evidence.
5. **No autonomous voice negotiation** — Ava stays contact-acquisition only (disclose, get quote-desk email, hang up), business-hours-only, DNC-respecting. This is the one V1 boundary the owner's vision keeps.
6. **Webhook signature validation** — SendGrid ECDSA, Twilio `X-Twilio-Signature`, Stripe webhook signatures. Never relax.
7. **Rate caps and suppression (new, Wave 2)** — per-dealer, per-request, and global daily send caps + dealer suppression list. This replaces ceremony as the real blast-radius control.
8. **Audit events** — keep writing them; they're cheap and they're the evidence trail.

---

## 5. Architecture decisions

- **AD-1: One send pipeline.** Stack A (`send_message_via_policy` and friends) is the only execution path. Autopilot becomes a *scheduler/strategist* that feeds Stack A, not a parallel universe. The execution-provider adapters (G2) are thin delegates to Stack A so policy, rendering, threading, archiving, and delivery events stay uniform.
- **AD-2: Autopilot loop v1 = email-first, webform fallback, SMS/chat bridge, voice contact-acquisition.** Kickoff email → 48h reply window → tag-driven follow-up (already built: dealer-behavior tags) → normalize quotes → counter within buyer envelope (target/walk-away already on the request) → surface leaderboard deltas → approval gates on close steps. The orchestrator pieces for drafting, tagging, and policy checks all exist; the missing 10% is the execution adapter + scheduler loop (worker job).
- **AD-3: Entitlements are real.** `packages/core/launch_pricing.json` becomes the catalog for live Stripe Checkout (Sessions, `mode=payment`, one-time). Table `purchases` (new migration) maps buyer → package → Stripe session/payment → entitlement state. Gate features server-side: Deal Check ($19) = 1 workspace + 5 scans; Closing Shield ($29) = closing audits; Autopilot ($99) = outreach for one request. Free audit stays free and unauthenticated.
- **AD-4: Web app talks to the API it deserves.** Fix the proxy allowlist now (Wave 0), then in Wave 3 replace path-regex allowlisting with a typed API client + route-group proxy that fails loudly (4xx surfaced as toasts, not `console.error`).
- **AD-5: Operator auth hardening.** Replace header-trust (`x-otdzen-operator-role` honored whenever `x-otdzen-internal-key` matches — `services/api/main.py:2999-3010`, `services/api/security.py:216-232`) with an HMAC-signed operator-identity token minted by the Next server from the verified operator session. Anyone holding the internal key can currently place real Twilio calls as admin.
- **AD-6: Infra sized for production.** API on a paid Render plan (in-process rate limiting + free-tier spin-down is not production), either use the provisioned Redis for rate limiting/queues or drop it from `render.yaml`, Sentry (or equivalent) on API + web, uptime checks on `/health`, `/`, `/audit`, and alerting on `send_failed` spikes.

---

## 6. Wave plan (sequenced Codex passes)

Each pass follows the VISION.md loop: goal ≤400 chars, smallest vertical slice, pushback first, validate, commit to `main`, push, handoff. Run waves in order; passes within a wave are ordered but independently committable.

### WAVE 0 — Un-break the funnel (ship first, same day)

**Pass 0.1 — Fix the proxy allowlist and dead approval buttons.**
```text
Goal: Buyer approve/reject buttons, audit→workspace import, and the public founding-access form work in production.
Loop: Add approvals/{id}/approve|reject POST and public/quote-audit/{session} GET to the web proxy allowlist; allowlist /api/launch-interest as public in proxy.ts; surface fetch failures in ApprovalCard/FoundingAccessForm as visible error text. Pushback: Playwright/static tests proving each path returns 200 and renders success/error states.
```
Files: `apps/web/src/app/api/[...path]/route.ts`, `apps/web/src/proxy.ts:27-49`, `apps/web/src/components/ApprovalCard.tsx`, `apps/web/src/components/FoundingAccessForm.tsx`, `apps/web/src/app/app/requests/new/page.tsx:177-193`.

**Pass 0.2 — Delete fake and dead chrome; fix unreadable states.**
```text
Goal: No buyer surface shows fabricated data, decorative controls, or invisible text.
Loop: Remove the hardcoded dashboard trend SVG (replace with real ProductEvent-derived sparkline or nothing), remove the decorative top-bar search and fake filter pills, fix text-amber-200-on-white and text-rose-100-on-rose-50, replace the 5 window.alert() intake validations with inline field errors. Pushback: static frontend tests asserting the removed patterns are gone.
```
Files: `apps/web/src/app/app/page.tsx:158, 418, 626-657`, `packages/ui/src/components/app-shell.tsx:138-160`, `apps/web/src/app/app/requests/new/page.tsx:660-730, 1305`, `apps/web/src/app/app/requests/[id]/page.tsx:880`.

**Pass 0.3 — Gate operator consoles; route Approvals properly.**
```text
Goal: Buyers cannot open internal consoles by URL; Approvals is a real page.
Loop: Require operator session for /app/dealers, /app/operators, /app/voice in proxy.ts; create /app/approvals route listing pending+resolved gates (reusing ApprovalCard) and point sidebar entries at it. Pushback: static tests for the middleware matrix and new route.
```
Files: `apps/web/src/proxy.ts:51-53`, new `apps/web/src/app/app/approvals/page.tsx`, `apps/web/src/components/WorkspaceSidebar.tsx:113-140`.

### WAVE 1 — Turn money on

**Pass 1.1 — Live Stripe Checkout for the three paid packages + entitlements.**
```text
Goal: A buyer can pay $19/$29/$99 by card and immediately hold the entitlement; pricing CTAs go to checkout, not a waitlist.
Loop: Add purchases table + entitlement service keyed on launch_pricing.json; generic checkout-session endpoint reusing services/billing/autopilot_activation.py Stripe path; webhook completes purchase; enforce entitlements on workspace count, scan count, closing audits, autopilot start. Pushback: mock-mode state-machine tests + entitlement-denial tests.
```
Files: `services/billing/` (new `checkout.py`), migration in `packages/db/alembic`, `services/api/main.py` (routes + webhook), `apps/web/src/app/page.tsx` pricing CTAs, `packages/core/launch_pricing.json` (delete `blocked_current_phase`, wire real `href`s).

**Pass 1.2 — Flip the Autopilot payment gate live and remove dead-end copy.**
```text
Goal: Autopilot Buy checkout works end-to-end in live mode; every "no checkout is active" string is gone.
Loop: OTDZEN_AUTOPILOT_STRIPE_GATE_ENABLED=true, MODE=live in render.yaml; keep mock mode for CI; delete waitlist-primary framing (FoundingAccessForm becomes a footnote, checkout is primary); update billing_checkout_boundary eval to assert checkout EXISTS and money-approval gates still hold. Pushback: updated boundary eval + pricing copy tests.
```
Files: `render.yaml:127-130`, `apps/web/src/components/FoundingAccessForm.tsx`, `apps/web/src/app/page.tsx:479-515`, `services/evaluation/billing_checkout_boundary.py`, `test_billing_checkout_boundary.py`.

### WAVE 2 — Turn Autopilot on (the core)

**Build-order revision (2026-07-29, after Wave 0/1 handoff):** the manifest approval is the LAST step of Wave 2, not part of the first. Registering live providers before the executor discipline exists would expose the operator validation endpoint as an arbitrary-send path. Required order: (a) DB-backed executor with dispatch locking + idempotency, (b) immutable buyer-approval digest binding the approved plan to what gets sent, (c) rate caps + suppression + final-boundary kill switch checked at dispatch time, (d) payment linkage (no dispatch without `authorized/paid` purchase), (e) disclosure composition + redacted provider receipts, (f) adapters on stub transport with the full test suite green, and only then (g) flip the manifest entries to approved. Passes 2.1/2.2/2.5 below are the same scope — execute them in that dependency order and treat the manifest edit as the final commit of the wave. Public $99 charging stays disabled until the wave's end-to-end fulfillment test passes on stub transport AND production provider credentials are set (Wave 4.4).

**Pass 2.1 — Live execution adapters + manifest approval.**
```text
Goal: Autopilot email and webform execution reach real providers through the existing policy-checked Stack A senders.
Loop: Implement SendGrid/PrivateEmail/Webform/TwilioSms execution providers delegating to send_message_via_policy and webform submit; register them; approve manifest entries (voice stays contact-acquisition-only); keep noop for tests. Pushback: adapter unit tests with stub transport asserting policy ran, disclosure footer present, delivery events written.
```
Files: `services/orchestrator/execution_provider.py`, `execution_provider_manifest.py:236-280`, new `services/orchestrator/live_execution_providers.py`, rewrite `services/evaluation/live_email_provider_design_gate.py` → `live_email_provider_gate.py` asserting policy-before-send + disclosure instead of blocked-ness.

**Pass 2.2 — Real execution endpoint + run lifecycle.**
```text
Goal: A staged, buyer-authorized, paid outreach run can execute: real emails go to the target set, runs reach sent/partially_sent/failed with per-target results.
Loop: Add executing/sent/partially_sent/failed statuses via migration; replace the advisory live-execution endpoint with an executing one consuming the gate result; per-target results persisted with message ids and delivery events; idempotent re-execution skips sent targets. Pushback: end-to-end test on stub transport from activation→sent with exact side-effect table deltas asserted (inverted from the old zero-delta suite).
```
Files: `packages/db/models.py:398-423` + migration, `services/api/main.py:18211-18277`, `services/orchestrator/autopilot_live_execution_gate.py`, rewrite `test_autopilot_no_outbound_guardrails.py` → `test_autopilot_send_guardrails.py`.

**Pass 2.3 — Collapse the ceremony to one buyer authorization.**
```text
Goal: Buyer path is: pay → review one outreach plan (dealer list + first email + envelope) → approve → sends begin. No operator step required.
Loop: Auto-build target set + envelopes on activation (dealer discovery fallback already exists); one ApprovalGate covering plan+messages; delete the separate target-set and envelope review gates and the operator-required steps from the buyer flow; operator console becomes monitor/cancel/override. Pushback: API-chain eval updated to the 3-step flow; UX static test that AutopilotReadinessPanel shows ≤3 buyer actions.
```
Files: `services/api/main.py` (~17300-19400 collapse), `apps/web/src/components/AutopilotReadinessPanel.tsx` (rebuild — see Wave 3), `services/evaluation/autopilot_api_noop_simulation.py` → `autopilot_api_flow.py`.

**Pass 2.4 — Scheduler loop + reply→counter automation on the worker.**
```text
Goal: After kickoff, OTDZEN follows up, ingests replies, normalizes quotes, and sends envelope-bounded counters without human help.
Loop: Worker job: per active run, tag-driven follow-ups after 48h, parse inbound→quote→leaderboard (exists), draft counter within target/walk-away via existing strategy code, policy-check, send, cap at N touches/dealer; approval gate on anything money/credit/identity. Pushback: fixture-driven loop test simulating dealer reply sequences to a terminal state.
```
Files: `apps/worker/jobs/` (new `autopilot_loop.py`), `services/orchestrator/`, reuse `dealer_tags.py`, `main.py:4703 auto_send_inbound_reply`.

**Pass 2.5 — Launch eligibility for real channels + identity right-sizing + rate caps.**
```text
Goal: Email/webform eligible in all US states; ID+selfie only where identity actually releases; hard rate caps protect the blast radius.
Loop: Data migration seeding eligible email/webform rows for all states; move Stripe Identity requirement from pre-outreach to identity-release/deposit/credit/contract gates; add per-dealer(3/day), per-request(25/day), global(500/day) caps + dealer suppression table enforced in send_message_via_policy. Pushback: cap-exceeded and suppressed-dealer send tests; eligibility fail-closed test stays.
```
Files: `services/policy/launch_eligibility.py`, migration, `services/identity/stripe_identity.py:297-345` consumers, `services/api/main.py:5090`, `render.yaml:145-148` (`OTDZEN_STRIPE_IDENTITY_GATE_ENABLED` scope change).

**Pass 2.6 — Notifications.**
```text
Goal: Buyers hear about new quotes, pending approvals, and run completion by email without opening the app.
Loop: Transactional email (existing renderer + provider facade) on quote_verified, approval_gate_created, run sent/failed; per-buyer notification prefs; unsubscribe honored. Pushback: rendering golden tests + event→email trigger tests.
```
Files: `services/messaging/email_renderer.py` (new templates), worker job, `packages/db` prefs migration.

### WAVE 3 — 10x the UI

**Pass 3.1 — Design system foundation.**
```text
Goal: One visual language: tokens, primitives, and states that every screen uses.
Loop: Extend packages/ui with Input, Select, Textarea, Table, Tabs, Modal, Toast/ToastProvider, Skeleton, Banner, EmptyState, Stat; promote the raw-hex palette (#f8fafc×168, #7a8697×44, #17233a×30) into @theme tokens; standardize radii to 3 steps; replace the 6 window.location.reload() refreshes with router.refresh()/SWR. Pushback: lint rule or static test banning raw hex + window.alert + location.reload in src/.
```
Files: `packages/ui/src/`, `apps/web/src/app/globals.css:4-29`, the 6 reload sites (`AutopilotReadinessPanel.tsx:124`, `ContactDiscoveryAction.tsx:39`, `InventoryHookActions.tsx:42`, `MessageReprocessAction.tsx:25`, `RequestBootstrapAction.tsx:35`, `RequestRecoveryPanel.tsx:64`).

**Pass 3.2 — Request workspace IA: tabs, streaming, error boundaries.**
```text
Goal: The 2472-line request wall becomes a tabbed workspace (Overview | Offers | Messages | Approvals | Documents | Activity) that streams and fails visibly.
Loop: Split page.tsx into tab route segments with loading.tsx + error.tsx per group; Suspense-stream the 15 fetches per tab need; sidebar links become real routes with active states. Pushback: web build + static tests for tab routes and error boundaries; no fetch may silently catch to null.
```
Files: `apps/web/src/app/app/requests/[id]/` (restructure), `WorkspaceSidebar.tsx`.

**Pass 3.3 — Intake: 3 fields to start, progressive everything else.**
```text
Goal: A buyer starts a request with vehicle (one smart search field), ZIP, and timing; target OTD is suggested by the pricing engine, not demanded.
Loop: Rebuild /app/requests/new as a short wizard; combine year/make/model/trim into typeahead over the catalog; MSRP cap and walk-away become optional with pricing-guidance defaults; save draft on every step; inline validation. Pushback: submit-with-3-fields test + draft-resume test.
```
Files: `apps/web/src/app/app/requests/new/page.tsx` (rebuild), `services/pricing/intake_guidance.py` (already returns suggestions).

**Pass 3.4 — Buyer-language copy sweep.**
```text
Goal: Zero internal jargon on buyer surfaces; "out-the-door (OTD) price" expanded on first use per page.
Loop: Replace Envelope#/draft_fingerprint/launch_eligibility_status/Deterministic strategy/Benchmark snapshot/policy-checked with plain language; delete raw JSON.stringify from ApprovalCard (render typed summary rows); rewrite AutopilotReadinessPanel copy for the 3-step flow; centralize buyer strings in content/. Pushback: static test greping buyer routes for the banned-jargon list.
```
Files: `AutopilotReadinessPanel.tsx:1094-1108`, `ApprovalCard.tsx:79-81`, `requests/[id]` sections, `apps/web/src/content/marketingCopy.ts`.

**Pass 3.5 — Mobile done right + audit-to-workspace magic moment.**
```text
Goal: Mobile is first-class without !important hacks, and the audit import lands with a "your audit is here" confirmation state.
Loop: Replace globals.css:129-392 override block with responsive component classes; real mobile nav (not <details> + setTimeout); compare board gets a mobile card layout; /app/requests/new renders imported audit context as a pre-filled celebratory panel. Pushback: web build + viewport static checks; import-flow Playwright test.
```
Files: `apps/web/src/app/globals.css:129-392`, `packages/ui/src/components/app-shell.tsx:60-68`, `CompareBoard.tsx`, `requests/new` import panel.

**Pass 3.6 — Auth page honesty + email fallback.**
```text
Goal: Sign-in matches reality and captures buyers without Apple/Google.
Loop: Make Create-account mode meaningfully different (name the value, show what happens next); add email magic-link auth (backend password/OIDC scaffolding exists — add signed-token email link path); fix the "OTDZEN owns your…Stripe state" copy to buyer language. Pushback: auth flow tests incl. magic-link expiry.
```
Files: `apps/web/src/app/auth/page.tsx`, `services/api/buyer_accounts.py`, new magic-link endpoints + email template.

### WAVE 4 — Production hardening

**Pass 4.1 — CI gate swap.**
```text
Goal: CI asserts live-safety invariants instead of launch-blocking ones.
Loop: Delete launch_readiness + preservation blocked-assertions; new live-safety eval: policy-before-send order, disclosure footer, rate caps, suppression, STOP handling, money-verb approval gates, entitlement enforcement; keep parser/closing golden evals; update pre_live_release_gate safety confirmations to the new invariants. Pushback: the new eval is itself the pushback; wire into ci.yml.
```
Files: `services/evaluation/` (new `live_safety.py`, delete/replace 4 evals), `tools/pre_live_release_gate.py:12-46`, `.github/workflows/ci.yml`.

**Pass 4.2 — Operator auth + secrets hygiene.**
```text
Goal: Admin power requires a verified operator session, not a shared header; production secrets live only in Render.
Loop: HMAC-signed operator token minted by Next from verified session, validated by FastAPI (replaces trusting x-otdzen-operator-role); rotate the Stripe live key and OpenAI key currently in the local .env; document secret inventory in render.yaml comments. Pushback: test that internal-key-without-operator-token gets 403 on admin routes incl. POST /api/admin/voice/calls.
```
Files: `services/api/security.py:216-232`, `services/api/main.py:2999-3010`, `apps/web/src/lib/operator-auth.ts`, `apps/web/src/lib/api-proxy.ts`.

**Pass 4.3 — Infra: paid plans, Redis or not, monitoring, canary rollout.**
```text
Goal: The service stays up under real traffic and failures page a human.
Loop: API+web on paid Render plans; move rate limiting to Redis (or drop Redis from render.yaml); Sentry on API+web; uptime checks on /health, /, /audit; alert on send_failed spikes and webhook signature failures; first 2 weeks run with conservative rate caps and OTDZEN_AUTOPILOT_ALLOWED_STATES as a rollout dial (start TX, expand weekly). Pushback: operator smoke extended with a send-path canary against a sandboxed dealer inbox.
```
Files: `render.yaml`, `services/api/security.py:324`, `services/evaluation/operator_smoke.py`.

**Pass 4.4 — Provider console checklist (manual, owner+Codex verify).**
- SendGrid: domain auth for `otdzen.com`, Event Webhook + signed key, Inbound Parse on `reply.otdzen.com` (`send_raw=true`) + signed key, API key in Render.
- Twilio: Messaging Service webhooks per README:1291-1359, A2P brand/campaign registration completed **before** enabling buyer SMS, voice number config, ConversationRelay addendum.
- Stripe: live products/prices for the 3 packages, Checkout + webhook secret, Identity flow already live.
- Google/Apple OAuth: production consent screens verified, redirect URIs per README:109-218.
- DNS: MX for `reply.otdzen.com`, SPF/DKIM/DMARC on `otdzen.com`.

---

## 7. Success metrics (watch after each wave ships)

Funnel (all events already exist in `ProductEvent`): `public_quote_audit_completed` → `buyer_account_created` → `vehicle_request_created` → **purchase_completed (new)** → `autopilot_activation_requested` → **outreach_sent (new)** → `quote_verified` → `approval_gate_decided`.

Targets for "the machine works": audit→account ≥ 25% (Wave 0 fixes), account→request ≥ 60% (Wave 3.3), request→paid ≥ 10% (Wave 1), paid→outreach sent = 100% within 1h (Wave 2), outreach→first dealer quote ≥ 40% within 72h (the product's real KPI).

---

## 8. Codex operating notes

- Work directly on `main`, push to `origin/main`, per VISION.md source-control rules. One pass per commit where possible.
- Every pass must leave the full local suite green **after updating the tests whose premise this document changes**. "The old test asserted no sends" is not a reason to skip — rewrite it to assert the new invariant.
- If a validation needs a secret the environment lacks (SendGrid, Twilio, Stripe live), run it in mock/stub mode, record the exact command and blocker, and add it to the Wave 4.4 manual checklist. Do not claim it passed.
- Waves 0 and 1 do not depend on any external console work and should ship immediately. Wave 2 passes 2.1–2.4 can be built and fully tested on stub transports before the SendGrid key is set.
- When deleting ceremony surfaces (G8), preserve the underlying audit/event records and DB tables; remove routes and UI first, drop tables only in a later cleanup migration once nothing reads them.
