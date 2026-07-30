# OTDZEN Investor / Demo Readiness Package v1

## Product One-Liner

OTDZEN helps a buyer understand and control a new-car deal by turning written
dealer quotes, workspace requests, final paperwork, and approval moments into a
calm evidence trail around the real out-the-door number.

## Problem

Car buyers often lose the thread because dealer communication, monthly-payment
talk, add-ons, final paperwork, and approval decisions are scattered across
emails, worksheets, screenshots, web forms, and phone conversations. The buyer
needs one place that keeps the economic facts visible, records what happened,
and prevents money, credit, title, trade, deposit, contract, or signature steps
from moving without explicit buyer approval.

## Current Live Capabilities

- Public quote audit at `/audit` for pasted quote text and supported quote
  uploads.
- Buyer workspace request intake, saved quote context, comparison surfaces, and
  request detail.
- Durable messaging, conversation, attachment, audit-event, product-event, and
  delivery-status records.
- Provider-backed email, inbound parsing, webform, SMS bridge, voice,
  live-chat/contact-discovery, automation-health, and recovery surfaces as
  documented in `docs/channel-runtime-preservation-map.md` and guarded by the
  channel runtime manifest smoke.
- Closing Shield final-paperwork review with durable `ClosingAudit` and
  `ClosingDriftItem` records.
- Pre-live Autopilot readiness, plan, draft, buyer authorization, final
  preflight, staged outreach-run review, target-set review, target-envelope
  review, final outreach readiness, provider approval evidence, and no-op
  execution rehearsal.
- Founding launch pricing copy driven by
  `packages/core/launch_pricing.json`: Free Quote Audit, Deal Check Pass,
  Closing Shield Only, and Autopilot Buy.
- Founding access interest capture on the homepage, with durable idempotent
  `LaunchInterest` records and privacy-safe `launch_interest_submitted` product
  events. The form confirms that no payment was collected and no subscription
  was started.
- Protected operator founding-interest analytics at `/app/admin/analytics`,
  backed by `GET /api/admin/launch-interest/summary`, showing package demand,
  state or ZIP-prefix demand, timing, vehicle-context coverage, idempotent
  update count, and recent masked submissions without full emails or raw ZIPs.
- Protected founding access queue management at `/app/admin/analytics`, backed
  by `GET /api/admin/launch-interest` and
  `PATCH /api/admin/launch-interest/{id}`, letting operators set review status
  and internal notes without sending email, collecting payment, starting
  checkout, or contacting dealers.
- Launch Invite Readiness Queue v1 at `/app/admin/analytics`, exposing
  derived `launch_ready`, `launch_readiness_score`, and
  `launch_readiness_reasons` fields for operator prioritization only. It does
  not add automation, notifications, email generation, queue execution,
  checkout, payment collection, entitlement changes, or dealer outreach.
- Operator Launch Outreach Prep Pack v1 on founding access queue rows,
  summarizing package interest, buyer context, vehicle/timing signals,
  readiness reasons, the recommended manual next step, and no-send safety
  status from existing privacy-safe fields only. It does not create email
  drafts, send invites, start checkout, collect payment, run automation,
  execute a queue, or contact dealers.
- Founding Access Invite Templates v1 on founding access queue rows, rendering
  deterministic invite subject, invite preview, package summary, next step,
  template inputs, and safety boundary as design-gated previews only. It does
  not create editable email drafts, send invites, create notifications,
  integrate with an email provider, execute queues, start Stripe runtime,
  start checkout, collect payment, start subscriptions, or contact dealers.
- Founding Access Invite Approval Gate v1 on founding access queue rows, storing
  `invite_approval_status`, `invite_approval_note`,
  `invite_approval_reviewed_at`, and `invite_approval_reviewer` for durable
  future-send review only. Statuses are `not_reviewed`,
  `approved_for_future_send`, `needs_revision`, and `blocked`; operator copy is
  `Approve preview`, `Needs revision`, `Blocked`, and
  `Future-send approval only`. `approved_for_future_send` requires a
  launch-ready reviewed row; archived, waitlisted, invited, and incomplete rows
  can be marked `needs_revision` or `blocked` but cannot be future-send
  approved. Changes write
  `launch_interest.invite_approval_changed` audit evidence without sending
  invites, creating notifications, starting checkout, collecting payment,
  enabling runtime Stripe billing, or contacting dealers.
- Founding Access Invite Evidence Snapshot v1 on founding access queue rows,
  creating immutable operator-only records with prep-pack, invite-template,
  approval, readiness, safety-boundary, timestamp, and SHA-256 fingerprint
  evidence. The UI copy is `Immutable no-send evidence snapshot.` Detail/list
  responses report stale-state drift with `current_fingerprint`,
  `state_fingerprint_match`, and `stale_readiness`. Snapshots store note
  presence/length instead of internal or approval note text and do not include
  raw email or full ZIP. Creation writes
  `launch_interest.evidence_snapshot_created` audit evidence without email
  drafts, invite sends, provider calls, notification records, queue execution,
  checkout, payment collection, runtime Stripe billing, subscriptions, or
  dealer outreach.
- Founding Access Release Candidate Bundle v1 on founding access queue rows,
  creating immutable operator-only review artifacts with readiness, prep-pack,
  invite-template, approval, evidence snapshot references, release-gate
  blockers/warnings, safety-boundary, timestamp, and SHA-256 fingerprint
  evidence. The UI copy is `Release candidate bundle`,
  `Immutable review artifact`, `Ready for Launch Review`,
  `No Send Capability`, `No Payment Capability`, and
  `No Dealer Outreach Capability`. Detail/list responses report stale-state
  drift with `current_fingerprint`, `state_fingerprint_match`,
  `stale_readiness`, and `stale_snapshot`. Creation writes
  `launch_interest.release_candidate_bundle_created` audit evidence without
  email drafts, invite sends, provider calls, notification records, queue
  execution, checkout, payment collection, runtime Stripe billing,
  subscriptions, or dealer outreach.
- Founding Access Release Gate + Operator Smoke v1, adding GET-only production
  smoke coverage for founding-access summary, queue, evidence-snapshot, and
  release-candidate bundle endpoints. The release gate proves authenticated
  operator access, unauthenticated denial, empty-list-safe responses, and no raw
  email, full ZIP, internal note text, or approval note text before any future
  invite-send or billing milestone.

This package documents the current runtime boundaries and the latest verified
launch-readiness surfaces.

## Demo Flow

### 1. Quote Audit

Start with the public quote audit. Show that a buyer can paste or upload a
dealer quote and receive a normalized view of sale price, discounts, incentives,
fees, taxes, title/registration, quoted OTD, clean OTD, suspicious fee labels,
confidence, and a copyable clarification reply. The public audit itself does
not create dealer contact or bind the buyer to any action.

### 2. Buyer Workspace

Move the saved quote context into the authenticated workspace. Show request
intake, vehicle and search-area context, saved artifacts, comparison surfaces,
dealer-thread visibility, approval cards, automation-health status, and audit
events. The workspace is buyer-scoped; cross-buyer access is expected to return
not found.

### 3. Closing Shield

Upload or select a final-paperwork example. Show durable closing audit records,
drift items, severity, detected evidence snippets, confidence, and approval
gates for sensitive findings. Acknowledgement can mark non-blocking findings as
reviewed, but it cannot resolve approval gates. Clarification requests stay
policy-checked and draft/stub/blocked as applicable.

### 4. Pre-Live Autopilot

Show the Autopilot readiness and operator review path as pre-live control
surfaces: readiness checklist, activation intent, kickoff plan, kickoff draft,
buyer authorization, final preflight, staged run, target set, target envelope
previews, final outreach readiness, and no-op execution rehearsal. The
Autopilot baseline proves the sequence can be reviewed with zero forbidden
side-effect deltas before any later live-provider milestone.

## Current Baseline And Evidence

- Baseline tag: `pre-live-no-outbound-autopilot-baseline`
- Baseline tag commit: `55a3648fb6ad983c7ab2407b292e3c645fbbbfd5`
- Baseline tag evidence: credentialed production Operator Smoke run
  `26723933349`, strict production Pre-Live Gate run `26723950383`, and final
  main CI run `26724167328` are recorded in the tag annotation.
- Latest verified production deploy before this package:
  `0ccf32184acf530cb7c99e6d31c640745b32d1a5`
- Render deploy evidence for `0ccf32184acf530cb7c99e6d31c640745b32d1a5`:
  `otdzen-api`, `otdzen-web`, and `otdzen-worker` were live from `main`.
- CI evidence for `0ccf32184acf530cb7c99e6d31c640745b32d1a5`: GitHub Actions
  run `26772606958` completed successfully.
- Production smoke evidence for `0ccf32184acf530cb7c99e6d31c640745b32d1a5`:
  `https://api.otdzen.app/health`, `https://otdzen.app/`, and
  `https://otdzen.app/audit` returned healthy responses.

The demo package commit itself should be verified by the step report after it
is committed, pushed, deployed, and smoked.

## Safety Proof

- Policy middleware remains before outbound actions.
- Buyer approval remains required for money, credit, title, trade, deposit,
  contract, signature, identity-sensitive, or unsupported savings-claim actions.
- Public audit conversion copy distinguishes creating a buyer workspace from
  copying an audit link, so buyers are not told a copied link saved the quote
  into the workspace.
- Closing Shield audit payloads do not store raw document blobs.
- Product events are privacy-safe and separate from audit events; operator
  funnel summaries exclude events linked to internal/demo/QA buyer or request
  records and disclose the excluded count.
- Founding access queue status and note changes create audit evidence and a
  privacy-safe `launch_interest_operator_updated` product event. Event payloads
  do not include note text, full email addresses, raw ZIP codes, checkout,
  payment, subscription, or dealer-outreach side effects.
- Operator launch outreach prep packs are read-only response fields. They do
  not write metadata, create a draft, send an invite, start checkout, collect
  payment, run automation, or contact dealers.
- Founding access invite templates are design-gated preview response fields.
  They are not email drafts and they do not write metadata, create notification
  records, call an email provider, send an invite, execute queues, start Stripe
  runtime, start checkout, collect payment, start subscriptions, run automation,
  or contact dealers.
- Founding access invite approval state is a durable operator review gate for
  future-send approval only. It records approval status, note, reviewer, and
  reviewed-at evidence plus `launch_interest.invite_approval_changed`; it does
  not send an invite, create a notification, start checkout, collect payment,
  start a subscription, run Stripe runtime, execute a queue, or contact dealers.
  The approved-for-future-send state is rejected unless the row is launch-ready
  and reviewed.
- The operator subscriber API excludes internal/demo/QA buyer records before
  applying the requested list limit, so demo accounts do not crowd out live
  subscriber rows.
- The operator vehicle-request list API excludes requests owned by
  internal/demo/QA buyer records before serialization, so demo requests do not
  reach live operator queues and compare-board candidates.
- Operator direct request-detail access returns not found for requests owned by
  internal/demo/QA buyers, so hidden demo requests cannot be reopened by ID
  through shared detail, conversation, artifact, compare, or activity endpoints.
- Operator approval lists, dashboard pending-approval counts, and audit timelines
  resolve owner buyer/request links before display, hiding internal/demo/QA
  records while preserving ownerless operational events.
- Operator Autopilot activation queues, activation detail reads,
  evidence/readiness reads, and activation-scoped actions resolve owner
  buyer/request links before display or mutation, hiding internal/demo/QA
  activations from live operator workflows.
- Operator Autopilot outreach-run lists, run detail/readiness/lifecycle actions,
  no-op rehearsal surfaces, dealer target sets, and target-envelope sets reuse
  that owner boundary through their activation/run context, hiding
  internal/demo/QA staged runs, pre-live runbooks, release-candidate snapshots,
  and run-derived artifacts before display or mutation.
- Channel runtime preservation is documented separately in
  `docs/channel-runtime-preservation-map.md`; its smoke reports an explicit
  route/model/source-file manifest for the live/proven channel surfaces.
- The live email provider design gate preserves SendGrid and PrivateEmail
  runtime surfaces while keeping them blocked for Autopilot execution-provider
  registration.
- Production public smoke is structured in
  `services.evaluation.production_public_smoke`; it checks API health, public
  launch CTAs, quote-audit copy, and unauthenticated admin denial with GET-only
  probes.
- Autopilot no-op and API-chain evaluations assert zero forbidden side effects
  across conversations, messages, webforms, SMS bridge state, masked numbers,
  voice attempts, contact discovery, webchat transcripts, and email delivery
  events.

## Intentionally Blocked Or Out Of Scope

- No new Autopilot live-execution provider is added by this package.
- Founding Autopilot Beta adds an approved Stripe activation gate for serious-buyer live-outreach eligibility, but it is disabled by default and does not enable live providers by itself.
- Deal Check and Closing Shield Stripe Checkout begin behind a buyer-scoped
  canary that covers both checkout and entitlement enforcement. The flow uses
  server-authoritative catalog prices, signature-validated idempotent webhooks,
  refund revocation, and buyer-scoped entitlement records. It does not
  authorize any dealer money, credit, title, trade, contract, signature, or
  identity action without buyer approval.
- Founding access interest capture is waitlist signal only; it does not create a
  checkout session, collect payment, start a subscription, change entitlements,
  create a buyer account, or start dealer outreach.
- Founding access queue management is internal organization only; it does not
  add outbound email, review automation, dealer outreach, Stripe runtime,
  checkout, payment collection, or entitlement changes.
- Launch outreach prep packs are operator review artifacts only; they are not
  email copy, invite drafts, campaigns, lead resale, payment prompts, or dealer
  outreach instructions.
- Founding access invite templates are preview artifacts only; they are not a
  send surface, editable email composer, notification job, provider integration,
  campaign, drip sequence, urgency tactic, payment prompt, or dealer outreach
  instruction.
- Founding Access Invite Approval Gate v1 is approval state only, not a send
  command or billing step. `approved_for_future_send` means future-send approval
  only and only applies to launch-ready reviewed rows; it does not notify
  buyers, send email, start checkout, collect payment, enable Stripe runtime, or
  contact dealers.
- Founding Access Invite Evidence Snapshot v1 is immutable no-send evidence,
  not an export, send command, billing step, or outreach step. Snapshots preserve
  prep-pack, invite-template, approval, readiness, and safety-boundary evidence
  without raw email, full ZIP, internal note text, or approval note text, and
  they report stale source state without mutating old records.
- Founding Access Release Gate + Operator Smoke v1 is protected operator smoke
  evidence only. It runs read-only GET probes and release-gate checks; it does
  not call mutating founding-access endpoints, send invites, generate email,
  create notifications, start checkout, collect payment, enable Stripe runtime,
  or contact dealers.
- No used-car workflow is added.
- No dealer CRM is added.
- No loan marketplace is added.
- No human-negotiator fallback is added.
- OIDC is not reworked.
- Autonomous negotiation, signing, deposit/payment authorization, credit
  submission, title commitment, trade transfer, contract acceptance, and
  signature actions remain outside buyer approval-free operation.

Existing live/proven channel surfaces should not be disabled or hidden. The
current preservation boundary is `docs/channel-runtime-preservation-map.md`,
with route/model/source-file proof in the channel runtime smoke.

## Demo Script

1. Open `https://otdzen.app/` and state the promise: one car, one clear price,
   with buyer approval for sensitive steps.
2. Show `Request founding access` as package-interest capture only: no checkout,
   no payment, no subscription, and no dealer outreach.
3. Open `/app/admin/analytics` and show the founding access queue as manual
   review only: New, Reviewed, Invited, Waitlisted, Archived, Internal notes,
   Launch Readiness Score, the read-only Launch Outreach Prep Pack, and the
   design-gated Founding Access Invite Template preview. Show Founding Access
   Invite Approval Gate v1 as future-send approval only with `Approve preview`,
   `Needs revision`, and `Blocked` controls that create audit evidence but no
   send, notification, checkout, payment, or dealer action. Show Founding Access
   Invite Evidence Snapshot v1 with `Immutable no-send evidence snapshot.`,
   create/view snapshot controls, fingerprint, current/stale state, and
   no-checkout/no-payment/no-dealer-outreach safety pills. Show Founding Access
   Release Candidate Bundle v1 with `Release candidate bundle`,
   `Immutable review artifact`, bundle status, linked evidence snapshot count,
   blockers/warnings, fingerprint, current/stale state, and no-send/no-payment/
   no-dealer-outreach safety pills. Show the Founding Access Release Gate +
   Operator Smoke v1 artifact as protected operator smoke evidence: authenticated
   access works, unauthenticated access is denied, and privacy checks stayed
   clean.
4. Open `https://otdzen.app/audit` and run a quote teardown example.
5. Show how the audit imports into a buyer workspace request without contacting
   a dealer from the public audit.
6. Open a request detail view and point to quote context, dealer-thread
   visibility, approval cards, automation health, artifacts, and audit trail.
7. Show Closing Shield on a final-paperwork example and identify drift,
   approval gates, acknowledgement, and clarification behavior.
8. Show the operator Autopilot queue as a pre-live review path: readiness,
   draft, buyer authorization, preflight, staging, target reviews, final
   readiness, and no-op rehearsal.
9. Close on the boundary: current product value is evidence-backed deal
   clarity and approval-safe workflow control; future live-provider expansion
   should be separately approved and verified.

## Next Milestone Options

- Phase 2: public launch UX and conversion polish. Covered by
  `services.evaluation.public_launch_conversion`, which now checks the homepage
  CTA, public audit workbench, audit-to-workspace import context, request-detail
  Autopilot readiness entry, current pricing copy, founding access interest
  capture, operator queue readiness/prep-pack markers, durable invite approval
  gate markers, release candidate bundle markers, and channel-runtime boundary
  language.
- Phase 3: Founding Autopilot Beta billing gate. Covered by
  `services.evaluation.billing_checkout_boundary`. It records the approved
  Stripe activation gate while generic public package checkout and
  checkout-driven entitlement enforcement remain blocked.
- Wave 2: live email adapters are code-eligible while production runtime flags remain off.
  Covered by `services.evaluation.live_email_provider_design_gate`.
- Phase 5: live provider implementation only after explicit approval.

Recommended next focus: ask ChatGPT Pro for the next bounded phase decision
after the public launch conversion smoke is committed, pushed, deployed, and
production-smoked. Phase 5 live-provider implementation still requires explicit
approval.
