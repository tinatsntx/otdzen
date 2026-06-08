# Existing Channel Runtime Preservation Map + Smoke v1

## Purpose

This document records the current OTDZEN channel-runtime boundary so future
work does not accidentally treat proven channel surfaces as forbidden or break
them while preserving the pre-live no-outbound Autopilot baseline.

No runtime behavior changes are introduced by this map. It is documentation and
verification scaffolding only.

## Baseline

- Current milestone tag: `pre-live-no-outbound-autopilot-baseline`
- Last pre-live proof commit recorded by the tag: `55a3648fb6ad983c7ab2407b292e3c645fbbbfd5`
- Deployment source: `render.yaml` deploys `otdzen-api`, `otdzen-worker`, and
  `otdzen-web` from `main` with auto-deploy enabled.

The no-outbound Autopilot baseline is narrow: it blocks newly introduced
Autopilot live-execution provider work unless that later milestone is explicitly
approved. It is not a global ban on OTDZEN's existing channel runtime.

## Preservation Rule

Preserve the existing channel surfaces unless a later scoped task explicitly
changes them:

- dealer outreach and conversation records
- production email behavior
- dealer webforms
- SMS surfaces
- voice surfaces
- live chat surfaces
- contact discovery
- `Conversation` records
- `Message` records

Do not disable, remove, weaken, or hide those surfaces as part of Autopilot
readiness work. If a future task touches a channel, it must prove that the
existing behavior still works or clearly document why the scoped change is
intentional.

## Runtime Surface Map

| Surface | Current source of truth | Preservation requirement |
| --- | --- | --- |
| Dealer outreach and inventory sourcing | `Dealer`, `DealerContactPoint`, `RouteStrategy`, `SourcingJob`, and `OutreachHook` models in `packages/db/models.py`; sourcing orchestration in `services/orchestrator/sourcing.py`; inventory hook generation in `services/messaging/inventory_hooks.py`; `/api/vehicle-requests/{id}/sourcing-jobs` and `/api/conversations/bootstrap-with-inventory-hook` routes | Preserve new-car dealer sourcing, contact routing, and inventory-backed outreach hook generation behind request access and policy checks. Do not remove dealer outreach surfaces because Autopilot live execution remains separately gated. |
| Dealer conversations and messages | `Conversation` and `Message` models in `packages/db/models.py`; conversation bootstrap and send endpoints in `services/api/main.py`; request UI dealer-thread surfaces in `apps/web/src/app/app/requests/[id]/page.tsx` | Keep buyer-scoped `Conversation` and `Message` persistence available. Do not bypass policy middleware before outbound sends. |
| Production email | SendGrid and PrivateEmail providers in `services/messaging/adapter.py`; SendGrid event and inbound webhooks in `services/api/main.py`; `OTDZEN_COMMS_PROVIDER=sendgrid` in `render.yaml` and `.env.example` | Preserve provider-agnostic email sending, inbound parsing, event ingestion, Sent/archive continuity, and non-PII delivery metadata. |
| Dealer webforms | Webform recipes and attempts in `services/messaging/webforms.py`, `WebformAttempt`, and `/api/conversations/{id}/webform/*` endpoints | Preserve prepared and executable webform attempts with evidence artifacts. Do not add an Autopilot webform execution path without explicit approval. |
| SMS bridge | `MaskedNumberBinding` and `SmsBridgeState`; `/twilio/sms/*` webhook routes; `services/messaging/sms_bridge.py`; buyer SMS opt-in copy and evidence in `apps/web/src/lib/sms-consent.ts` and legal pages | Preserve inbound SMS, status handling, masked-number allocation, opt-out enforcement, and email handoff. Dealer SMS discovery remains outside the default route unless explicitly scoped. |
| Voice | `VoiceCallAttempt`; `/api/admin/voice/calls`; `/twilio/voice/*`; `/voice/*`; ConversationRelay WebSocket; `services/messaging/twilio_gateway.py`; `services/messaging/voice_agent.py`; `services/orchestrator/voice_escalation.py` | Preserve voice contact-acquisition surfaces, disclosure, do-not-call suppression, business-hours/cooldown controls, and transcript logging defaults. Do not expand voice into autonomous negotiation. |
| Live chat and contact discovery | `ContactDiscoveryAttempt`, `WebchatTranscript`, contact-discovery endpoints, worker loop controls, and `services/messaging/webchat_discovery/*` | Preserve bounded website chat/contact-discovery intake, transcript/artifact capture, trusted email extraction, and cooldown/kill-switch controls. |
| Automation health and recovery | `/api/vehicle-requests/{id}/automation-health`, `/api/admin/automation-health`, `services/automation/health.py`, and operator recovery endpoints | Preserve observational health and narrow recovery controls. Recovery must remain idempotent, audited, and policy-respecting. |
| Autopilot no-outbound baseline | `services/orchestrator/autopilot_*`, `services/evaluation/autopilot_*`, and operator Autopilot UI copy | Preserve record-only Autopilot readiness, staging, evidence, no-op execution, and side-effect counters until a live-provider milestone is explicitly approved. |
| Billing and payment | Launch pricing data in `packages/core/launch_pricing.json`; Stripe is the planned billing provider; Founding Autopilot Beta has a disabled-by-default Stripe activation gate; no checkout-driven entitlement enforcement in this milestone | Keep generic billing/payment collection out of scope unless separately approved, and keep Autopilot live outreach blocked unless the activation gate, buyer scope approvals, allowlists, provider flags, provider approval evidence, and final readiness all pass. |
| Live email provider design gate | `docs/live-email-provider-design-gate.md`; `services/evaluation/live_email_provider_design_gate.py`; SendGrid and PrivateEmail approval packets | Preserve live email runtime surfaces while keeping `sendgrid` and `private_email` blocked from Autopilot execution-provider registration. |

## Policy And Audit Invariants

Channel work must preserve these invariants:

- Policy middleware runs before outbound messages or channel actions.
- Buyer approval gates remain required for money, credit, title, trade, deposit,
  contract, signature, identity-sensitive, and unsupported savings-claim actions.
- Audit events and product events remain privacy-safe and buyer-scoped.
- SMS opt-out, do-not-call, business-hours, contact-discovery cooldown, route
  selection, and provider configuration checks are not bypassed.
- No raw document blobs, secrets, provider tokens, or full raw transcripts are
  added to audit payloads.
- OIDC remains authentication-only and is not reworked by channel changes.

## Autopilot Boundary

Existing channel surfaces may exist, be visible, and operate in their current
scoped flows. Autopilot no-outbound work remains a separate pre-live track.

For Autopilot specifically, do not add a new live execution provider, delivery
button, send path, webform submission path, SMS-send path, voice-call path,
live-chat path, contact-discovery launch path, billing path, or provider-call
path without explicit approval for that later phase.

This boundary prevents two regressions at once:

- It protects the no-outbound Autopilot baseline from silent live execution.
- It protects existing channel runtime from being deleted or hidden because it
  was mistaken for prohibited Autopilot behavior.

## Smoke v1 Checklist

`services.evaluation.channel_runtime_preservation` is the executable version of
this map. Its first check emits a preserved-surface manifest tying each channel
family to concrete persistence models, API routes, and source files:

- dealer conversations and messages
- dealer outreach and inventory sourcing
- production email
- dealer webforms
- SMS bridge
- voice
- live chat and contact discovery
- automation health and recovery
- Autopilot no-outbound baseline

The remaining checks verify model columns, implementation symbols, registered
routes, Render/env controls, Autopilot execution-provider blocking, and this
documentation.

Local verification for this map should include:

```powershell
git status --short --branch
git tag -n99 pre-live-no-outbound-autopilot-baseline
python -m pytest -q
pytest test_launch_pricing.py
python -m services.evaluation.quote_parser --fixtures tests/fixtures/quotes/golden_quotes.json
python -m services.evaluation.closing_audit --fixtures tests/fixtures/closing/golden_closing_audits.json
python -m services.evaluation.autopilot_noop_simulation --fixtures tests/fixtures/autopilot/noop_simulations.json
python -m services.evaluation.autopilot_api_noop_simulation
python -m services.evaluation.channel_runtime_preservation
python -m services.evaluation.live_email_provider_design_gate
python -m services.evaluation.billing_checkout_boundary
python -m services.evaluation.public_launch_conversion
python -m services.evaluation.production_public_smoke --compact
pnpm --dir apps/web lint
pnpm --dir apps/web build
git diff --check
rg "send|submit|call|SMS|voice|webform|ConversationRelay|SendGrid|checkout|Stripe|payment" docs README.md apps services packages
```

Production smoke after the committed docs deploy:

```powershell
python -m services.evaluation.production_public_smoke --compact
```

Optional manual curl probes can still check `https://api.otdzen.app/health`,
`https://otdzen.app/`, and `https://otdzen.app/audit`, but the structured smoke
also verifies canonical launch copy and unauthenticated admin denial.

Do not use smoke verification to perform live dealer sends, webform submits,
SMS sends, voice calls, live-chat prompts, contact-discovery runs, checkout
creation, or payment collection.

## Reporting Shape

After each preservation-map pass, report:

- completed step
- files changed
- verification performed
- production smoke result
- commit SHA
- push status
- deploy status
- safety confirmations
- current git status
- recommended next focus

Then stop for review before proceeding to a later phase.
