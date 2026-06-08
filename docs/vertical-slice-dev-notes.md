# OTDZEN Buyer Vertical Slice Dev Notes

## Auth expectations

Buyer API endpoints resolve the authenticated buyer through the existing OIDC/AuthIdentity path or the existing local development buyer headers. Request bodies and spoofable headers must not override an already resolved OIDC buyer. OIDC is authentication only; approval, consent, policy, quote, request, conversation, and audit state stays in OTDZEN domain tables.

## Endpoints

- `GET /api/vehicle-requests`, `POST /api/vehicle-requests`, `GET/PATCH /api/vehicle-requests/{id}`
- `POST /api/uploads`, `POST /api/quotes/parse`, `GET /api/quotes/{id}`, `POST /api/quotes/{id}/verify`
- `GET /api/vehicle-requests/{id}/leaderboard`, `GET /api/vehicle-requests/{id}/compare-table`
- `GET /api/vehicle-requests/{id}/autopilot-readiness`, `POST /api/vehicle-requests/{id}/request-autopilot`
- `POST /api/conversations/bootstrap`, `GET /api/conversations/{id}`, `POST /api/conversations/{id}/send-next`, pause/resume endpoints
- `GET /api/vehicle-requests/{id}/approvals`, `POST /api/approvals/{id}/approve`, `POST /api/approvals/{id}/reject`
- `GET /api/vehicle-requests/{id}/automation-health`, `GET /api/admin/automation-health`
- `GET /api/policies`

All buyer reads and writes are scoped to the authenticated buyer. Cross-buyer records return not found.

## Upload storage

Local/dev uploads are stored as `Artifact` rows with content bytes in the local database and metadata such as `storage_key`, `artifact_type`, `status`, `buyer_id`, `vehicle_request_id`, and optional `conversation_id`. This is intentionally replaceable by a durable object-store adapter later.

## Parser stub

The deterministic parser extracts MSRP, sale price, dealer discounts, unconditional incentives, dealer add-ons, doc fees, tax, title/registration, other fees, and OTD total. Finance-conditioned rebates are flagged as `finance_condition` and are not counted as unconditional incentives. Missing OTD totals, low-confidence worksheets, and conditional rebates require clarification.

Run the golden parser harness:

```powershell
.\.venv\Scripts\python.exe -m services.evaluation.quote_parser --fixtures tests/fixtures/quotes/golden_quotes.json
```

## Public audit workspace activation

The public `/audit` flow can hand a saved quote teardown into the authenticated
buyer workspace through `import_path` (`/app/requests/new?public_audit=...`).
The auth page preserves that internal `next` path after sign-up or sign-in and
sanitizes unsafe external/recursive redirects before creating the buyer session.

When a buyer creates a request from a public audit, the API loads the persisted
public audit snapshot, imports only safe normalized quote context, attaches the
public upload artifact without exposing raw text in analytics, creates a
workspace quote/conversation context for leaderboard comparison, and writes
`public_audit.imported_to_workspace` plus product analytics events:

- `public_quote_audit_conversion_started`
- `public_quote_audit_converted_to_request`
- `public_quote_audit_conversion_failed`

Import is idempotent for the same buyer: repeat submits return the already
created request instead of duplicating the request, quote, or artifact import.
Once an uploaded public audit artifact is claimed into a buyer workspace it is
not reassigned to another buyer. Missing or already-claimed sessions emit
privacy-safe failure analytics without storing pasted quote text, uploaded
document content, emails, phone numbers, tokens, or raw parser payloads.

The authenticated request form displays the imported audit's quoted OTD, clean
OTD, suspicious-flag count, confidence/clarification state, and explicit copy
that nothing has been sent to a dealer yet.

`services.evaluation.public_launch_conversion` is the deterministic source-read
smoke for this path. It checks homepage and `/audit` CTAs, post-audit workspace
creation and audit-link copy, imported audit context on the request form,
Autopilot readiness visibility on request detail, current no-subscription
pricing language, founding access queue readiness/prep-pack markers, and the
absence of stale monthly-pricing or global disabled-channel copy. It does not
create requests, submit quotes, send messages, start Autopilot, create email
drafts, send invites, execute launch queues, or call payment/provider systems.

## Autopilot readiness

Autopilot readiness is the buyer-scoped, non-binding activation-intent check on
request detail. It answers whether the saved request has enough context for a
future policy-safe Autopilot run, but it does not contact dealers, submit
webforms, send SMS, place voice calls, start live chat, or trigger contact
discovery.

Endpoints:

- `GET /api/vehicle-requests/{id}/autopilot-readiness`
- `POST /api/vehicle-requests/{id}/request-autopilot`

The readiness evaluator lives in `services/orchestrator/autopilot_readiness.py`
and checks vehicle identity, target OTD, walk-away OTD, finance mode, search
area, quote or public audit context, dealer or sourcing context, buyer contact
availability, approval-gate understanding, and policy-channel readiness. The
response includes `ready`, `status`, checklist items, blocking reasons,
warnings, a recommended next action, and whether activation intent has already
been recorded.

`request-autopilot` is idempotent. If the request is not ready, it returns the
same readiness payload and records `autopilot.activation_blocked` plus
`autopilot_activation_blocked`. If ready, it records buyer intent with
`autopilot.activation_requested` plus `autopilot_activation_requested` and marks
the response as requested by reading that audit evidence. It does not change
outbound channel behavior or create messages, webform attempts, SMS records,
voice attempts, live-chat work, billing records, or external analytics events.

## Email stub

Production dealer email delivery remains disabled for the buyer vertical slice. Outbound actions create or update `Message` rows with stub/draft/blocked state and are audited. A real provider can replace the adapter later, but delivery must still pass policy middleware first.

## Channel automation health

`GET /api/vehicle-requests/{id}/automation-health` returns a buyer-scoped,
buyer-safe status summary for existing email, website form, SMS bridge, voice,
and contact-discovery/live-chat records. It reports configuration status, last
attempt/success/failure timestamps, recent success/failure counts, pending and
blocked counts, policy holds, stuck counts, latest safe error reason, stuck
reasons, and a recommended next action. It is observational only and never
sends, retries, disables, or mutates channel automation.

`GET /api/admin/automation-health` returns the same channel summary across the
database for operators with admin access. It uses the existing operator header
guard and does not expose secrets, raw tokens, raw transcripts, or full raw
dealer documents.

Stuck-state detection currently covers outbound messages in draft/queued state
too long, dealer response waits too long, contact discovery running too long,
webform attempts prepared/running too long, SMS bridge waits too long, voice
attempts active too long, and repeated failures for the same voice dealer route.
Policy-blocked outbound states remain policy holds, not automatic recovery
actions.

## Channel automation recovery

Operator-only recovery controls live under `/api/admin/automation-health`.
Recovery is deliberately narrow, idempotent, and audited. It reuses existing
automation paths and never bypasses policy middleware, buyer approval gates, SMS
opt-out, do-not-call handling, contact-discovery cooldowns, or provider
configuration.

Endpoints:

- `POST /api/admin/automation-health/recovery-plan`
- `POST /api/admin/automation-health/recovery-actions`
- `GET /api/admin/automation-health/recovery-actions`

Supported recovery action types are `refresh_route_strategy`,
`prepare_email_retry_draft`, `prepare_webform_retry_plan`,
`prepare_sms_followup_plan`, `prepare_voice_contact_plan`,
`prepare_contact_discovery_plan`, `policy_blocked_no_action`,
`wait_for_dealer`, and `operator_review`. Legacy recovery action names are
normalized to those canonical names for compatibility.

The current executable actions are:

- `refresh_route_strategy`: recomputes the best existing contact route for a conversation.
- `prepare_email_retry_draft`: reuses an existing failed/draft outbound message and runs the existing policy middleware before leaving it draft/blocked.
- `policy_blocked_no_action`, `wait_for_dealer`, and `operator_review`: record-only operator decisions.

`prepare_contact_discovery_plan`, `prepare_webform_retry_plan`,
`prepare_sms_followup_plan`, and `prepare_voice_contact_plan` are plan-only or
blocked unless a future pass selects a safe existing execution hook. Recovery
actions require an `idempotency_key`; duplicate execution requests return the
existing recovery action instead of duplicating sends, route strategies, or
attempts.

The protected operator console at `/app/admin/automation` sits on top of these
APIs. It shows global automation health, recent recovery actions, request-scoped
health lookup, dry-run planning, and the supported recovery controls. Console
copy distinguishes route refresh, prepare-only, plan-only, and record-only
actions; it does not add buyer-facing recovery controls or live channel
execution.

## Launch pricing

Founding pricing is defined in `packages/core/launch_pricing.json` as one-time,
per-vehicle package copy. The public homepage and structured data consume that
static definition so launch copy does not drift back to subscription-first
language.

Current public packages are Free Quote Audit (`$0`), Deal Check Pass (`$19`
one-time), Closing Shield Only (`$29` one-time), and Autopilot Buy (`$99`
founding price, one-time per vehicle). The later Complex Deal Add-On (`$49`) is
documented as optional future scope only. Stripe is the planned billing provider
for a later checkout milestone. The intended future surface is Stripe Checkout
Sessions on API version `2026-02-25.clover` for on-session, one-time package
payments, but pricing v0 does not add Stripe runtime, checkout, or payment
collection. It also does not add checkout-driven entitlement enforcement.

Current Founding Autopilot Beta scope adds an approved Stripe activation gate
for serious-buyer live-outreach eligibility while keeping public package
checkout design-gated. The activation gate is disabled by default, records
durable payment state, and blocks live Autopilot unless payment, buyer-approved
scope, final readiness, allowlists, provider flags, and provider approval
evidence all pass.

The homepage founding access form records buyer interest in one of the current
paid founding packages without creating a checkout session, collecting payment,
starting a subscription, changing entitlements, creating a buyer account, or
starting dealer outreach. Submissions are idempotent by normalized email and
package ID. Analytics for `launch_interest_submitted` records only safe product
signals such as package ID, duplicate status, location kind, and whether vehicle
or timing context was provided.

The public API route is `POST /api/launch-interest`. The request accepts
`email`, `package_id`, `zip_or_state`, optional `vehicle_year_make_model`, and
optional `timing`; the honeypot field `website` is accepted without recording a
row. `package_id` is validated against the available packages in
`packages/core/launch_pricing.json`. Product-event write failures are isolated
from the buyer confirmation, so waitlist capture remains durable even if the
analytics ledger is temporarily unavailable.

The protected operator summary route is `GET /api/admin/launch-interest/summary`.
It is read-only and returns founding-interest totals, package counts, state or
ZIP-prefix counts, timing counts, vehicle-context coverage, idempotent update
count, and recent privacy-safe rows. Recent rows mask email addresses and redact
ZIPs to prefixes by default. The route and `/app/admin/analytics` panel do not
start outreach, create buyer accounts, send email campaigns, create checkout
sessions, collect payment, or change entitlements.

The protected operator queue routes are `GET /api/admin/launch-interest` and
`PATCH /api/admin/launch-interest/{id}`. They let operators manually assign
review status (`new`, `reviewed`, `invited`, `waitlisted`, `archived`) and
store internal notes with `reviewed_at` evidence. Status and note changes
record `launch_interest.status_changed` or `launch_interest.note_changed`
audit events plus a privacy-safe `launch_interest_operator_updated` product
event. These routes do not send email, run review automation, start dealer
outreach, create checkout sessions, collect payment, start subscriptions, or
change entitlements.

Launch Invite Readiness Queue v1 is derived from existing launch-interest
fields and is only returned on protected queue rows. `launch_ready`,
`launch_readiness_score`, and `launch_readiness_reasons` are computed from
package selection, state availability, vehicle context, timing, and manual
review status. Invited, waitlisted, and archived rows stay out of the launch
ready bucket. The signal only prioritizes operator review; it does not write to
metadata, send notifications, generate email, execute queue work, create
checkout sessions, collect payment, change entitlements, or contact dealers.

Operator Launch Outreach Prep Pack v1 is returned on the same protected queue
rows through `launch_prep_pack`. It is derived from the masked contact,
operator-safe location summary, parsed vehicle fields, timing bucket, manual
review status, and launch readiness reasons. The pack includes an invite prep
summary, package interest, buyer context, vehicle/timing signals, readiness
reasons, recommended manual next step, and no-send safety status. It is
response-only: it does not add a route, write metadata, create email drafts,
send invites, run notifications, execute queue work, start checkout, collect
payment, change entitlements, or contact dealers.

Founding Access Invite Templates v1 is returned on the same protected queue rows
through `launch_invite_template`. It is derived from safe package, state or
location label, timing bucket, vehicle-supplied signal, review status, and
launch readiness score. The template includes invite subject, invite preview,
package summary, what happens next, safety boundary, and template inputs. It is
design-gated and response-only: it does not add a route, write metadata, expose
editing controls, create email drafts, create email generation jobs, create
notification records, integrate with an email provider, send invites, execute
queue work, start Stripe runtime, create checkout sessions, collect payment,
start subscriptions, change entitlements, run automation, or contact dealers.

Founding Access Invite Approval Gate v1 is durable operator review state on the
same protected queue rows. It stores `invite_approval_status`,
`invite_approval_note`, `invite_approval_reviewed_at`, and
`invite_approval_reviewer`; the allowed statuses are `not_reviewed`,
`approved_for_future_send`, `needs_revision`, and `blocked`. Operator-facing
copy stays calm and bounded: `Approve preview`, `Needs revision`, `Blocked`, and
`Future-send approval only`. Changes are written through the existing protected
queue update route and record the audit event
`launch_interest.invite_approval_changed` with no-send/no-notification evidence.
`approved_for_future_send` is accepted only when the final row is launch-ready
and reviewed; archived, waitlisted, invited, and incomplete rows can be marked
`needs_revision` or `blocked` but cannot be future-send approved. The approved
state is approval state only: it does not send invites, create email drafts,
create notification records, run email providers, execute queues, start
checkout, collect payment, start subscriptions, enable Stripe runtime, change
entitlements, run automation, or contact dealers. Stripe remains
future/design-gated billing only, not runtime checkout or payment collection.

Founding Access Invite Evidence Snapshot v1 is the immutable evidence layer for
the same protected queue rows. Operators create snapshots with
`POST /api/admin/launch-interest/{id}/evidence-snapshots` and read them through
`GET /api/admin/launch-interest-evidence-snapshots` or
`GET /api/admin/launch-interest-evidence-snapshots/{snapshot_id}`. Each snapshot
stores privacy-safe prep-pack, invite-template, approval, readiness, and
safety-boundary JSON plus `snapshot_key`, timestamp, and SHA-256 `fingerprint`.
Duplicate creation returns the existing fingerprinted row. Detail/list responses
compare the saved fingerprint to the current privacy-safe source fingerprint and
return `current_fingerprint`, `state_fingerprint_match`, and `stale_readiness`
without mutating prior records. The snapshot copy is `Immutable no-send evidence
snapshot.` and the audit event is `launch_interest.evidence_snapshot_created`.
Snapshots do not store raw email, full ZIP, internal note text, or approval note
text; they only store note presence and length. They do not create drafts, send
invites, call providers, create notifications, execute queues, start checkout,
collect payment, start subscriptions, run Stripe runtime, change entitlements,
run automation, or contact dealers.

Founding Access Release Candidate Bundle v1 is the immutable release-review
artifact for the same protected queue rows. Operators create bundles with
`POST /api/admin/launch-interest/{id}/release-candidate-bundles` and read them
through `GET /api/admin/launch-interest-release-candidate-bundles` or
`GET /api/admin/launch-interest-release-candidate-bundles/{bundle_id}`. Each
bundle stores privacy-safe readiness, prep-pack, invite-template, approval,
evidence snapshot references, release-gate blockers/warnings, and
safety-boundary JSON plus `bundle_key`, timestamp, and SHA-256 `fingerprint`.
Duplicate creation returns the existing fingerprinted row. Detail/list responses
compare the saved fingerprint to the current privacy-safe source fingerprint and
return `current_fingerprint`, `state_fingerprint_match`, `stale_readiness`, and
`stale_snapshot` without mutating prior bundles. The bundle copy is
`Release candidate bundle`, `Immutable review artifact`,
`Ready for Launch Review`, `No Send Capability`, `No Payment Capability`, and
`No Dealer Outreach Capability`; the audit event is
`launch_interest.release_candidate_bundle_created`. Bundles do not store raw
email, full ZIP, internal note text, or approval note text. They do not create
drafts, send invites, call providers, create notifications, execute queues,
start checkout, collect payment, start subscriptions, run Stripe runtime, change
entitlements, run automation, or contact dealers.

Founding Access Release Gate + Operator Smoke v1 extends the existing
GET-only operator smoke harness and manual pre-live release gate to the
founding-access protected surfaces. The smoke probes the summary, queue,
evidence snapshot list/detail when configured, and release-candidate bundle
list/detail when configured. It also runs unauthenticated denial probes for the
same founding-access endpoints, treats empty lists as safe when endpoints are
reachable, and fails if responses expose raw email, full ZIP, internal note
text, approval note text, or unsafe side-effect flags. The release-gate artifact
records founding-access smoke counts, denial counts, privacy status, and
privacy findings. The workflow remains read-only: it does not call POST/PATCH
founding-access endpoints, create snapshots or bundles, send invites, generate
email, create notifications, start checkout, collect payment, run Stripe
runtime, or contact dealers.

Existing `subscription_tier` values remain compatibility fields for buyer records
and operational entitlement limits. They are not OIDC claims and they do not move
approval, consent, policy, quote, request, conversation, closing, or audit state
out of OTDZEN domain tables.

## Policy gates

Every outbound action is evaluated by policy middleware before it can be drafted or queued. Sensitive actions remain gated by `ApprovalGate`, including credit applications, deposits/payments, title/registration commitments, trade transfer decisions, contract acceptance, identity release, unsupported savings claims, autonomous voice, and human impersonation.

Approval decisions mark gates approved/rejected and create audit events. Approval does not automatically submit credit, authorize deposits, accept contracts, transfer trades, make title/registration commitments, or create binding purchase obligations.

## Closing Shield

Closing Shield is the authenticated final-paperwork protection flow. Buyers can upload a buyer's order, purchase worksheet, RIC/RISC, lease worksheet, dealer addendum, cash-due summary, final fee sheet, trade-payoff summary, or other closing document from the request detail page.

The current deterministic parser stores the upload as an `Artifact`, creates durable `ClosingAudit` and `ClosingDriftItem` rows, and compares detected terms against the selected or latest verified quote when available. Sensitive drift creates buyer-scoped `ApprovalGate` records by gate type and audit evidence, but it does not sign, accept, pay, submit credit, authorize a deposit, commit title/registration, or transfer trade ownership.

The analyzer flags total due drift, finance terms on cash deals, dealer add-ons, deposit/payment authorization language, contract/signature language, title/registration commitments, trade payoff/assignment language, identity/credit-sensitive language, warranty/GAP/VSC/service-contract insertion, rebate removal/conditioning, doc fee drift, tax/title/registration drift, and low-confidence ambiguous worksheets.

Closing endpoints:

- `GET /api/vehicle-requests/{id}/closing-audits`
- `POST /api/vehicle-requests/{id}/closing-audits`
- `GET /api/closing-audits/{id}`
- `POST /api/closing-audits/{id}/acknowledge`
- `POST /api/closing-audits/{id}/request-clarification`

Supported form fields on create include `file`, optional `conversation_id`, optional `quote_id`, optional `document_type`, and optional expected payment/term overrides. Cross-buyer request, quote, and closing-audit access returns not found. Uploads that cannot produce usable text are persisted as failed closing audits with structured audit events, without storing full raw documents in audit payloads.

Acknowledgement marks non-approval closing findings as reviewed by the buyer and writes a `closing_audit.acknowledged` audit event. It does not approve or resolve approval gates. Clarification requests prepare a safe stub/draft dealer message, run the existing outbound policy middleware first, persist the message policy decision, and write `closing_audit.clarification_requested` plus `closing_audit.policy_checked` events. They do not send production email and do not accept, sign, pay, submit credit, authorize deposits, commit title/registration, or transfer trade ownership.

Run the golden closing harness:

```powershell
.\.venv\Scripts\python.exe -m services.evaluation.closing_audit --fixtures tests/fixtures/closing/golden_closing_audits.json
```

## CI verification scaffold

The repository has a GitHub Actions workflow at `.github/workflows/ci.yml`.
It runs on pull requests, pushes to `main`, and manual dispatch. CI is meant to
catch regressions in the committed vertical slices without requiring production
secrets or live provider credentials.

The backend job installs Python dependencies, installs Chromium for existing
Playwright-backed tests, applies Alembic migrations to a disposable SQLite
database, runs `python -m pytest -q`, and runs the quote-parser and closing-audit
golden evaluation harnesses.

The web job enables Corepack, installs pnpm dependencies with the frozen lockfile,
then runs `pnpm --dir apps/web lint` and `pnpm --dir apps/web build`.

CI uses placeholder/local values for `DATABASE_URL`, `OTDZEN_API_INTERNAL_KEY`,
`NEXT_PUBLIC_OTDZEN_API_URL`, `OTDZEN_API_URL`, and session secrets. It does not
require `OPENAI_API_KEY`, SendGrid, Twilio, production OIDC secrets, Render
credentials, production `DATABASE_URL`, or mailbox credentials.

## Product analytics event ledger

`ProductEvent` is the first-party product metrics ledger. It is separate from
`AuditEvent`: product events answer funnel and workflow questions, while audit
events remain the evidence/compliance record.

The product ledger records server-side events for public quote audit start,
completion, and clarification; buyer account creation; vehicle request creation;
quote parse and verification; Closing Shield audit creation; approval gate
creation and decisions; Autopilot readiness/activation intent; and operator
automation recovery action creation.

Operator-only summary:

- `GET /api/admin/product-events/summary`
- `/app/admin/analytics`

Query parameters:

- `since_hours`, default `168`, bounded to positive values
- optional `event_name`

The response includes `since`, `until`, `total_count`,
`excluded_internal_count`, `counts_by_event`, and `counts_by_day`. Product
events linked to internal/demo/QA buyer or request records are excluded before
the live funnel summary is calculated, and the operator dashboard discloses the
excluded count when it is non-zero. The protected operator dashboard renders the
summary as KPI cards, 24-hour/7-day/30-day windowed views, funnel ratios, and a
daily counts table. It is read-only and does not expose event properties, raw
buyer evidence, or document/message contents. V1 deliberately has no public
browser tracking endpoint and no external analytics provider.

Operator request-list and subscriber-list APIs also enforce the internal record
boundary server-side. `GET /api/vehicle-requests` removes requests owned by
internal/demo/QA buyers before serialization for operator sessions, and
`GET /api/buyers` removes internal/demo/QA buyers before applying its result
limit. Shared request-detail access also returns not found for operator
sessions when the target request belongs to an internal/demo/QA buyer, covering
direct request detail, conversation, artifact, compare, activity, and related
request-scoped reads. Operator approval feeds, dashboard pending-approval
counts, and audit timelines resolve owner buyer/request links before returning
records, hiding internal/demo/QA records while preserving ownerless operational
events. Operator Autopilot activation queues, activation detail reads,
evidence/readiness reads, and activation-scoped actions also resolve activation
buyer/request ownership first, hiding internal/demo/QA activations before
returning rows or mutating state. Operator Autopilot outreach-run lists, run
detail/readiness/lifecycle actions, no-op rehearsal surfaces, dealer target
sets, and target-envelope sets reuse that activation/run ownership boundary,
hiding internal/demo/QA staged runs, pre-live runbooks, release-candidate
snapshots, and run-derived artifacts before display or mutation.

`services.analytics.events.sanitize_product_event_properties` strips keys that
contain contact-info, credential, raw-message, raw-document, file/blob,
transcript, or webhook-payload terms. Product events must not store raw uploaded
documents, full message bodies, tokens, secrets, SSNs, phone numbers, or email
addresses.

## Autopilot activation queue

Autopilot readiness remains buyer-scoped and non-binding. A ready
`POST /api/vehicle-requests/{id}/request-autopilot` creates or updates one
durable `AutopilotActivationRequest` row for that vehicle request. Duplicate
requests return the same activation record. Not-ready requests emit blocked
audit/product events without creating a queue row.

Buyer endpoint:

- `GET /api/vehicle-requests/{id}/autopilot-activation`
- `GET /api/vehicle-requests/{id}/autopilot-authorization`
- `POST /api/vehicle-requests/{id}/autopilot-authorization/approve`
- `POST /api/vehicle-requests/{id}/autopilot-authorization/reject`

Operator endpoints:

- `GET /api/admin/autopilot-activations`
- `GET /api/admin/autopilot-activations/{id}`
- `GET /api/admin/autopilot-activations/{id}/execution-readiness`
- `POST /api/admin/autopilot-activations/{id}/prepare-kickoff-plan`
- `POST /api/admin/autopilot-activations/{id}/prepare-kickoff-draft`
- `POST /api/admin/autopilot-activations/{id}/request-buyer-authorization`
- `POST /api/admin/autopilot-activations/{id}/run-final-preflight`
- `GET /api/admin/autopilot-activations/{id}/preflight-reports`
- `POST /api/admin/autopilot-activations/{id}/stage-outreach-run`
- `GET /api/admin/autopilot-outreach-runs`
- `GET /api/admin/autopilot-outreach-runs/{id}`
- `GET /api/admin/autopilot-outreach-runs/{id}/execution-readiness`
- `POST /api/admin/autopilot-outreach-runs/{id}/cancel`
- `POST /api/admin/autopilot-outreach-runs/{id}/expire`
- `POST /api/admin/autopilot-outreach-runs/{id}/revalidate`

The operator UI is `/app/admin/autopilot`. It shows activation queue status,
readiness snapshots, a plan-only kickoff checklist, and a policy-checked kickoff
draft packet. Preparing a kickoff plan or kickoff draft creates audit/product
events and stores structured preview state on the activation request, but does
not bootstrap conversations, create outbound messages, send email, submit
webforms, send SMS, place voice calls, start live chat, start contact discovery,
or contact dealers. Kickoff draft packets include `draft_status`,
`prepared_at`, `subject`, `body_text`, `webform_message_preview`,
`dealer_set_summary`, `recommended_first_channel`, `policy_decision_json`,
`blocking_reasons`, disclosure text, and forbidden-side-effect confirmation.
They also include static template metadata from
`services/messaging/template_registry.py`: `template_id`,
`template_version`, `template_purpose`, `template_risk_level`,
`requires_policy_check`, `allowed_channels`, a privacy-safe
`template_inputs_summary`, and deterministic `draft_fingerprint`. The v1
registry entry is `autopilot.kickoff_itemized_otd` / `v1` for the first dealer
outreach draft requesting an itemized OTD quote. The input summary excludes raw
quote text, uploaded document contents, message bodies, phone numbers, email
addresses, tokens, secrets, parser payloads, transcripts, and file blobs. Any
future outbound execution must still pass policy middleware and buyer approval
gates where required.

Autopilot outreach authorization reuses `ApprovalGate` with the existing
`outbound_message` gate type and metadata marker
`autopilot_outreach_authorization`. Operators can request buyer authorization
only after a kickoff draft packet is prepared. Buyers can approve or reject the
authorization from the request detail page. Approval means OTDZEN may later
begin policy-checked dealer outreach for that request; it does not send,
submit, text, call, chat, start contact discovery, bootstrap conversations, or
create outbound `Message`/channel attempt records. It also does not authorize
money, credit, title, trade, deposit, contract, or signature actions.

Final preflight is an operator-only dry run after kickoff draft preparation and
buyer authorization. `run-final-preflight` persists an `AutopilotPreflightReport`
with readiness, kickoff draft, authorization, channel health, policy decision,
blocked reasons, warnings, and side-effect counts. The dry run re-runs policy
against the draft text, confirms buyer authorization is approved, checks dealer
or sourcing context, verifies channel health is available, and confirms no
pending approval gates remain except the Autopilot authorization gate. Policy
decisions stamp `policy_checked_at`, `policy_checked_template_id`,
`policy_checked_template_version`, and
`policy_checked_draft_fingerprint`; the preflight and staged-run kickoff
snapshots preserve template metadata and fingerprints without storing raw body
text. It records
before/after/delta counts for `Conversation`, `Message`, `WebformAttempt`,
`SmsBridgeState`, `MaskedNumberBinding`, `VoiceCallAttempt`,
`ContactDiscoveryAttempt`, `WebchatTranscript`, and `EmailDeliveryEvent`.
Passing requires every delta to be zero. The operator UI shows the latest report
and checklist, but still has no live execution control.

Final preflight product/audit events:

- `autopilot_final_preflight_passed` / `autopilot.final_preflight_passed`
- `autopilot_final_preflight_blocked` / `autopilot.final_preflight_blocked`
- `autopilot_final_preflight_missing_context` / `autopilot.final_preflight_missing_context`

## Autopilot outreach run staging

Autopilot outreach run staging is the next operator-only checkpoint after an
approved buyer authorization and a passed final preflight. It persists a durable
`AutopilotOutreachRun` row for review, but it does not start dealer outreach,
send email, submit webforms, send SMS, place calls, start live chat, run contact
discovery, create conversations, create messages, or create channel delivery
records.

The staging endpoint is:

- `POST /api/admin/autopilot-activations/{id}/stage-outreach-run`

Read-only operator endpoints are:

- `GET /api/admin/autopilot-outreach-runs`
- `GET /api/admin/autopilot-outreach-runs/{id}`

Operator lifecycle endpoints are:

- `POST /api/admin/autopilot-outreach-runs/{id}/cancel`
- `POST /api/admin/autopilot-outreach-runs/{id}/expire`
- `POST /api/admin/autopilot-outreach-runs/{id}/revalidate`

Staging requires a prepared kickoff draft packet, approved buyer authorization,
the latest final preflight report with status `passed`, final preflight
forbidden-side-effect confirmation, and zero deltas in the staging action's own
before/after side-effect counts. The persisted run locks safe snapshots of the
kickoff draft summary, authorization scope, preflight report summary,
dealer/channel plan summary, policy decision, recommended first draft channel,
and side-effect proof. It deliberately stores no raw quote text, uploaded
documents, message bodies, email addresses, phone numbers, tokens, file blobs,
or transcripts.

V1 run statuses are restricted to `staged`, `blocked`, `expired`, and
`cancelled`. There is no live execution button or runtime status such as sent,
running, contacting, executed, or delivered.

Lifecycle controls remain record-only. Cancel requires a cancellation reason and
only applies to `staged` or `blocked` runs. Expire also only applies to
`staged` or `blocked` runs. Revalidate only applies to `staged` runs and
rechecks buyer authorization, readiness, policy against the stored kickoff draft
source packet, channel health, newer pending approval gates, recommended first
channel, and zero-delta side-effect counts. A blocked revalidation moves the run
to `blocked`; a passed revalidation keeps it `staged`. None of these endpoints
create `Conversation`, `Message`, `WebformAttempt`, `SmsBridgeState`,
`MaskedNumberBinding`, `VoiceCallAttempt`, `ContactDiscoveryAttempt`,
`WebchatTranscript`, or `EmailDeliveryEvent` rows.

Staging product/audit events:

- `autopilot_outreach_run_staged` / `autopilot.outreach_run_staged`
- `autopilot_outreach_run_blocked` / `autopilot.outreach_run_blocked`

Lifecycle product/audit events:

- `autopilot_outreach_run_cancelled` / `autopilot.outreach_run_cancelled`
- `autopilot_outreach_run_expired` / `autopilot.outreach_run_expired`
- `autopilot_outreach_run_revalidated` / `autopilot.outreach_run_revalidated`
- `autopilot_outreach_run_revalidation_blocked` / `autopilot.outreach_run_revalidation_blocked`

## Autopilot execution readiness gate

`services/orchestrator/autopilot_execution_readiness.py` computes the
operator-facing execution-readiness gate on demand from existing records. It
does not create new tables, conversations, messages, delivery attempts, billing
records, external analytics events, or live channel work.

Operator endpoints:

- `GET /api/admin/autopilot-activations/{id}/execution-readiness`
- `GET /api/admin/autopilot-outreach-runs/{id}/execution-readiness`
- `GET /api/admin/autopilot-outreach-runs/{id}/final-outreach-readiness`

The response includes `status`, `ready`, `blocking_reasons`, `warnings`,
`checklist`, `recommended_next_action`, `generated_at`, `outreach_triggered:
false`, and side-effect confirmation. Checklist items use the canonical shape
`key`, `label`, `status`, `blocking`, `summary`, and optional source entity
links.

The v1 checklist covers activation/request existence, initial Autopilot
readiness, kickoff plan, kickoff draft, static template metadata, draft
fingerprint, policy-checked matching fingerprint, approved buyer authorization,
passed final preflight, zero preflight side effects, staged-run existence,
staged status, staged-run freshness, zero staged side effects, launch
eligibility, and evidence-pack availability.

`ready_for_future_execution_review` is returned only when every blocking check
passes. Missing prerequisites return `not_ready`; policy, authorization, launch
eligibility, side-effect proof, or staged-run status failures return `blocked`;
expired staged runs return `expired`; cancelled runs return `cancelled`. The
operator UI exposes a "Refresh readiness" action with status, blockers,
warnings, checklist, recommended next action, and explicit no-outbound copy.
This GET remains read-only; unlike evidence-pack viewing, it does not currently
record product or audit events.

## Autopilot final outreach-readiness gate

The final readiness gate is a read-only operator check for a staged run after
buyer target-set and target-envelope review. It extends the execution-readiness
proof without changing any live channel behavior.

Operator endpoint:

- `GET /api/admin/autopilot-outreach-runs/{id}/final-outreach-readiness`

The evaluator returns `ready_for_future_execution_review` only when the staged
run exists and is still `staged`, the activation and vehicle request exist, the
kickoff draft is prepared with template metadata and a matching policy-checked
fingerprint, buyer outreach authorization is approved, final preflight passed
with zero side effects, launch eligibility is eligible, the dealer target set is
ready with zero side-effect proof, buyer target-set review is approved, the
target envelope set is prepared with policy-check metadata and zero side-effect
proof, buyer message-preview review is approved, evidence can be generated, and
the final evaluation itself creates no outbound/channel records.

Statuses are intentionally non-executory: `ready_for_future_execution_review`,
`not_ready`, `blocked`, `expired`, and `cancelled`. The operator UI shows a
Final Outreach Readiness section with checklist items, blockers, warnings,
recommended next action, buyer review statuses, and no-outbound proof. Required
copy states that the check does not contact dealers, send email, submit
webforms, send SMS, place calls, start live chat, start contact discovery,
bootstrap conversations, or create messages.

This endpoint does not currently record product or audit events because it is a
read-only view/evaluator and product events were optional for this pass.

## Autopilot dealer target set snapshot

`services/orchestrator/autopilot_targeting.py` builds the v1 dealer target set
after a staged run passes execution readiness. It persists
`AutopilotDealerTargetSet` and `AutopilotDealerTarget` rows using existing
request, quote, dealer, contact, route, and launch-eligibility evidence only.
It does not create outbound channel records or fill missing contact data by
starting discovery.

Operator endpoints:

- `POST /api/admin/autopilot-outreach-runs/{id}/dealer-target-set/build`
- `GET /api/admin/autopilot-outreach-runs/{id}/dealer-target-set`
- `GET /api/admin/autopilot-dealer-target-sets/{id}`
- `POST /api/admin/autopilot-dealer-target-sets/{id}/request-buyer-review`
- `POST /api/admin/autopilot-dealer-target-sets/{id}/target-envelopes/prepare`
- `GET /api/admin/autopilot-dealer-target-sets/{id}/target-envelopes`
- `GET /api/admin/autopilot-target-envelope-sets/{id}`

The builder requires the run to be `staged`, not expired, and
`ready_for_future_execution_review`. It excludes internal/test dealers,
evaluates `email_draft_review` with disclosure `email-v1` per target, redacts
raw contact values from summaries, and marks targets as `included`, `blocked`,
`review_required`, or `missing_context`. Missing contact data stays
`missing_context`; no contact discovery is started.

Target-set statuses are `ready`, `blocked`, and `missing_context`. The response
includes target counts, per-target launch status, blocker/warning summaries,
contact-evidence summaries without raw emails or phone numbers, and
before/after side-effect proof for `Conversation`, `Message`, `WebformAttempt`,
`SmsBridgeState`, `MaskedNumberBinding`, `VoiceCallAttempt`,
`ContactDiscoveryAttempt`, `WebchatTranscript`, and `EmailDeliveryEvent`.

Creation records one privacy-safe product/audit pair:

- `autopilot_dealer_target_set_built` / `autopilot.dealer_target_set_built`
- `autopilot_dealer_target_set_blocked` / `autopilot.dealer_target_set_blocked`

Idempotent rebuilds return the existing target set for the same staged-run
snapshot and do not duplicate target rows or events.

Buyer review reuses the existing `ApprovalGate` table with
`gate_type=outbound_message` and
`metadata_json.kind=autopilot_dealer_target_set_review`. No migration is
required. The operator endpoint creates or reuses one pending/approved gate for
the target set and records `autopilot_dealer_target_set_review_requested` /
`autopilot.dealer_target_set_review_requested`. Buyer-scoped endpoints:

- `GET /api/vehicle-requests/{id}/autopilot-target-set-review`
- `POST /api/vehicle-requests/{id}/autopilot-target-set-review/approve`
- `POST /api/vehicle-requests/{id}/autopilot-target-set-review/reject`

Approval or rejection records
`autopilot_dealer_target_set_review_approved/rejected` product events and
`autopilot.dealer_target_set_review_approved/rejected` audit events. The
decision only approves or holds the proposed dealer/channel list for a future
policy-checked step. It does not send, submit, call, text, start live chat,
start contact discovery, create conversations, create messages, or authorize
money, credit, title, trade, deposit, contract, or signature actions.

## Autopilot target envelope previews

`services/orchestrator/autopilot_envelopes.py` prepares one preview envelope per
`included` or `review_required` dealer target after the buyer approves the
target-set review. It requires the target set to align with a staged,
non-expired run, the activation, and the vehicle request; execution readiness
must still be `ready_for_future_execution_review`; and the kickoff draft packet
must still be prepared.

The persisted `AutopilotTargetEnvelopeSet` has statuses `prepared`, `blocked`,
and `missing_context`. Each `AutopilotTargetEnvelope` stores the dealer target,
channel, subject/body/webform preview, template id/version, draft fingerprint,
policy decision JSON, launch eligibility status, blockers, warnings, and
metadata proving the row is preview-only. The builder is idempotent for the
current target-set, staged-run, review-gate, and draft-fingerprint snapshot.

Every envelope runs policy middleware before it can be marked `prepared`.
Blocked policy or launch eligibility records a blocked preview instead of any
delivery record. Preparation records
`autopilot_target_envelope_set_prepared` /
`autopilot.target_envelope_set_prepared` or
`autopilot_target_envelope_set_blocked` /
`autopilot.target_envelope_set_blocked`.

The builder tracks before/after counts for `Conversation`, `Message`,
`WebformAttempt`, `SmsBridgeState`, `MaskedNumberBinding`, `VoiceCallAttempt`,
`ContactDiscoveryAttempt`, `WebchatTranscript`, and `EmailDeliveryEvent`; all
deltas must remain zero. It does not send email, submit webforms, send SMS,
place voice calls, start live chat, start contact discovery, bootstrap
conversations, create messages, create outbound channel records, bill, or send
external analytics events.

Operators can request buyer review for a prepared target envelope set through
`POST /api/admin/autopilot-target-envelope-sets/{id}/request-buyer-review`.
The flow reuses `ApprovalGate` with `gate_type=outbound_message` and
`metadata_json.kind=autopilot_target_envelope_review`; no migration is required.
Buyer-scoped endpoints are:

- `GET /api/vehicle-requests/{id}/autopilot-target-envelope-review`
- `POST /api/vehicle-requests/{id}/autopilot-target-envelope-review/approve`
- `POST /api/vehicle-requests/{id}/autopilot-target-envelope-review/reject`

The buyer request detail page shows per-dealer preview rows with recommended
channel, launch eligibility, policy status, template version/fingerprint,
subject preview, capped message preview, and blockers/warnings. Buyer approval
or rejection emits
`autopilot_target_envelope_review_requested/approved/rejected` product events
and `autopilot.target_envelope_review_requested/approved/rejected` audit
events. Review decisions are approval state only: they do not send email,
submit webforms, send SMS, place calls, start live chat, start contact
discovery, bootstrap conversations, create messages, create outbound channel
records, bill, use external analytics providers, or authorize money, credit,
title, trade, deposit, contract, or signature actions.

## Autopilot no-op execution rehearsal

`services/orchestrator/autopilot_noop_execution.py` adds the first
execution-shaped rehearsal after final outreach readiness. It is still
pre-outreach. The service requires an existing staged run, dealer target set,
target envelope set, and final readiness snapshot. If final readiness or buyer
target-envelope approval is missing, the rehearsal persists a blocked report
instead of contacting dealers.

The durable tables are:

- `AutopilotNoopExecutionReport`
- `AutopilotNoopExecutionItem`

Reports are idempotent for the staged run, envelope set, final-readiness
signature, and target-envelope fingerprints. Items re-run policy middleware and
launch eligibility per envelope, then call the execution-provider contract in
`services/orchestrator/execution_provider.py`. The only registered provider is
`noop`; unknown or live provider names return a blocked machine-readable
result. The contract declares required inputs, supported channels, forbidden
side effects, and capability flags. It returns `adapter=noop`, contract version
`autopilot-execution-provider-contract-v1`, the template/fingerprint it would
reference, and explicit `external_provider_called=false` and
`outbound_record_created=false`.

Operator endpoints:

- `GET /api/admin/autopilot-execution-providers`
- `GET /api/admin/autopilot-execution-providers/approval-packets`
- `GET /api/admin/autopilot-execution-providers/approval-packets/{provider}`
- `GET /api/admin/autopilot-execution-providers/approval-evidence`
- `POST /api/admin/autopilot-execution-providers/approval-evidence`
- `GET /api/admin/autopilot-execution-providers/approval-checklist-validations`
- `GET /api/admin/autopilot-execution-providers/approval-packets/{provider}/validation`
- `POST /api/admin/autopilot-execution-providers/validate`
- `POST /api/admin/autopilot-outreach-runs/{id}/noop-execution/run`
- `GET /api/admin/autopilot-outreach-runs/{id}/noop-execution`
- `GET /api/admin/autopilot-noop-execution-reports/{id}`

The execution-provider registry endpoints are operator-only and validation-only.
The console shows registered providers, required inputs, supported channels,
forbidden side effects, and blocked validation results for live provider names.
Only `noop` is registered. Probes for `sendgrid`, `webform`, `twilio_sms`,
`voice`, or unknown providers return blocked results and explicitly record
`external_provider_called=false` and `outbound_record_created=false`.

`services/orchestrator/execution_provider_manifest.py` is the registration
guardrail for execution providers. It declares `noop` as the only approved
provider and explicitly marks `sendgrid`, `private_email`, `webform`,
`twilio_sms`, and `voice` as blocked pending review. `get_execution_provider`
and `list_execution_provider_capabilities` consult this manifest, so adding a
live provider object to the registry is not enough to make it executable or
visible as registered. Tests validate the manifest, prove the current registry
passes with only `noop`, and prove an accidentally registered live provider
stays blocked without external calls or outbound records.

The approval-packet endpoints are read-only governance artifacts for future
provider review. They expose blocked packets for `sendgrid`, `private_email`,
`webform`, `twilio_sms`, and `voice`, including required evidence checklists,
approval blockers, operator notes, and manifest linkage. Packet reads do not
create conversations, messages, webform attempts, SMS bindings, voice calls,
delivery events, or any external provider call. The operator UI shows the
packet list beside the registry so live provider risk is inspectable while the
runtime still registers only `noop`.

The approval checklist validator adds a read-only score over those packets. It
reports missing required proof for counsel/compliance review, channel controls,
policy-middleware regressions, no-outbound side-effect regressions, and CI
evaluation gates. Validator reads keep `sendgrid`, `private_email`, `webform`,
`twilio_sms`, and `voice` blocked, do not approve registration, do not call
external providers, and do not create outbound records. The operator console can
load the validator result from each packet card.

Operators can attach checklist evidence through
`POST /api/admin/autopilot-execution-providers/approval-evidence` and read it
with `GET /api/admin/autopilot-execution-providers/approval-evidence`. Evidence
records store provider name, checklist key, status, reviewer, source reference,
brief note, and timestamps. Accepted evidence can satisfy checklist score items,
but it never changes provider approval status: `sendgrid`, `private_email`,
`webform`, `twilio_sms`, and `voice` stay blocked until a separate explicit
approval implementation exists. Evidence writes are operator-only audit events
and must not call providers or create outbound channel records.

The Phase 4 live email provider design gate lives at
`services.evaluation.live_email_provider_design_gate`. It preserves the
SendGrid and PrivateEmail runtime surfaces, signed webhook routes, worker email
loops, policy-before-delivery ordering, config/secret boundaries, and email
approval-packet evidence requirements while confirming `sendgrid` and
`private_email` are still blocked from Autopilot execution-provider
registration. It is read-only and does not send email, call SendGrid, connect
to SMTP/IMAP, approve providers, or create outbound records.

Reports record `autopilot_noop_execution_completed` or
`autopilot_noop_execution_blocked` product events and matching
`autopilot.noop_execution_completed` or `autopilot.noop_execution_blocked`
audit events. Payloads include IDs, counts, adapter name, status,
template/fingerprint summaries, policy/launch summaries, and side-effect
deltas only. They must not include message bodies, raw documents, transcripts,
tokens, secrets, full phone numbers, or full emails.

The golden evaluator in `services/evaluation/autopilot_noop_simulation.py`
keeps this chain regression-testable without touching the database or invoking
providers. It reads `tests/fixtures/autopilot/noop_simulations.json`, reuses the
execution-provider contract, and scores final-readiness status, report status,
item/provider status, expected blocker text, side-effect deltas, external
provider calls, and outbound-record creation. Fixtures currently cover:

- happy path no-op rehearsal
- missing buyer approvals
- blocked launch eligibility
- unknown provider
- expired and cancelled runs
- missing dealer context
- forbidden side-effect delta detection

Run it with:

```bash
.\.venv\Scripts\python.exe -m services.evaluation.autopilot_noop_simulation --fixtures tests/fixtures/autopilot/noop_simulations.json
```

CI runs this evaluator as a named Autopilot no-op golden evaluation gate, so
fixture, provider-contract, or side-effect regressions fail pull requests and
pushes to `main`.

The API-chain evaluator in
`services/evaluation/autopilot_api_noop_simulation.py` complements the golden
fixture harness by exercising the real protected FastAPI endpoints through a
local test client and isolated in-memory database. It covers readiness,
activation, kickoff plan/draft, buyer authorization, final preflight, staging,
dealer target sets, buyer target-set review, target envelope previews, buyer
target-envelope review, final outreach readiness, provider validation, and
no-op execution.

Built-in scenarios cover:

- full happy path through completed no-op execution
- missing buyer authorization blocking final preflight/staging
- missing target-envelope approval blocking final readiness and no-op execution
- blocked launch eligibility before staging can become actionable
- unknown provider validation returning blocked with no external call

Every API call records forbidden outbound/channel table counts before and after
the request. The evaluator fails if any `Conversation`, `Message`,
`WebformAttempt`, `SmsBridgeState`, `MaskedNumberBinding`, `VoiceCallAttempt`,
`ContactDiscoveryAttempt`, `WebchatTranscript`, or `EmailDeliveryEvent` row is
created, or if any API payload reports an external provider call or outbound
record creation.

Run it with:

```bash
.\.venv\Scripts\python.exe -m services.evaluation.autopilot_api_noop_simulation
```

CI also runs this evaluator as a named Autopilot API-chain no-op gate. This
makes protected-endpoint regressions visible separately from the full pytest
suite and from the fixture-only no-op evaluator.

The root `pnpm run eval:autopilot-noop` and
`pnpm run eval:autopilot-api-noop` helpers use `tools/run-python.cjs`, which
prefers the active virtualenv or repo-local `.venv` before falling back to
system Python for local developer runs.

The operator UI labels this as "No-op rehearsal only - no dealer contacted" and
shows per-target simulated results plus zero-delta proof. It does not expose a
live launch control. The rehearsal does not send email, submit webforms, send
SMS, place voice calls, start live chat, start contact discovery, bootstrap
conversations, create messages, create outbound channel records, bill, call
external analytics providers, or use a live provider adapter. Future execution
providers must be registered in the contract and must keep policy/readiness,
buyer approval, audit evidence, and side-effect checks ahead of any outbound
delivery path.

## Autopilot pre-outreach safety boundary

Autopilot can currently record buyer intent, prepare an operator-reviewed plan,
prepare a policy-checked kickoff draft packet, request and record buyer
authorization, run a final preflight, stage an outreach run for review, and
cancel, expire, revalidate, build a dealer target set for that staged run, or
record buyer review of that target set, and prepare per-target envelope
previews, record buyer review of those message previews, refresh final
outreach readiness, and record a no-op execution rehearsal. These actions are
all pre-outreach. They are not dealer contact.

The no-outbound endpoints are:

- `POST /api/vehicle-requests/{id}/request-autopilot`
- `POST /api/admin/autopilot-activations/{id}/prepare-kickoff-plan`
- `POST /api/admin/autopilot-activations/{id}/prepare-kickoff-draft`
- `POST /api/admin/autopilot-activations/{id}/request-buyer-authorization`
- `POST /api/vehicle-requests/{id}/autopilot-authorization/approve`
- `POST /api/vehicle-requests/{id}/autopilot-authorization/reject`
- `POST /api/admin/autopilot-activations/{id}/run-final-preflight`
- `POST /api/admin/autopilot-activations/{id}/stage-outreach-run`
- `GET /api/admin/autopilot-activations/{id}/evidence-pack`
- `GET /api/admin/autopilot-activations/{id}/execution-readiness`
- `GET /api/admin/autopilot-outreach-runs/{id}/evidence-pack`
- `GET /api/admin/autopilot-outreach-runs/{id}/execution-readiness`
- `GET /api/admin/autopilot-outreach-runs/{id}/final-outreach-readiness`
- `GET /api/admin/autopilot-pre-live-runbook`
- `GET /api/admin/autopilot-pre-live-release-candidate-snapshots`
- `POST /api/admin/autopilot-pre-live-release-candidate-snapshots`
- `GET /api/admin/autopilot-pre-live-release-candidate-snapshots/drift-check`
- `GET /api/admin/autopilot-pre-live-release-candidate-snapshots/{id}`
- `POST /api/admin/autopilot-outreach-runs/{id}/dealer-target-set/build`
- `GET /api/admin/autopilot-outreach-runs/{id}/dealer-target-set`
- `GET /api/admin/autopilot-dealer-target-sets/{id}`
- `POST /api/admin/autopilot-dealer-target-sets/{id}/request-buyer-review`
- `POST /api/admin/autopilot-dealer-target-sets/{id}/target-envelopes/prepare`
- `GET /api/admin/autopilot-dealer-target-sets/{id}/target-envelopes`
- `GET /api/admin/autopilot-target-envelope-sets/{id}`
- `POST /api/admin/autopilot-target-envelope-sets/{id}/request-buyer-review`
- `POST /api/admin/autopilot-outreach-runs/{id}/noop-execution/run`
- `GET /api/admin/autopilot-outreach-runs/{id}/noop-execution`
- `GET /api/admin/autopilot-noop-execution-reports/{id}`
- `GET /api/vehicle-requests/{id}/autopilot-target-set-review`
- `POST /api/vehicle-requests/{id}/autopilot-target-set-review/approve`
- `POST /api/vehicle-requests/{id}/autopilot-target-set-review/reject`
- `GET /api/vehicle-requests/{id}/autopilot-target-envelope-review`
- `POST /api/vehicle-requests/{id}/autopilot-target-envelope-review/approve`
- `POST /api/vehicle-requests/{id}/autopilot-target-envelope-review/reject`
- `POST /api/admin/autopilot-outreach-runs/{id}/cancel`
- `POST /api/admin/autopilot-outreach-runs/{id}/expire`
- `POST /api/admin/autopilot-outreach-runs/{id}/revalidate`

Pre-outreach actions must not create `Conversation`, `Message`,
`WebformAttempt`, `SmsBridgeState`, `MaskedNumberBinding`, `VoiceCallAttempt`,
`ContactDiscoveryAttempt`, `WebchatTranscript`, or `EmailDeliveryEvent` rows.
Regression coverage in `test_autopilot_no_outbound_guardrails.py` checks these
tables before and after the full pre-outreach chain.

Future live outreach would require a separate implementation with explicit
buyer authorization, policy middleware, audit/product events, channel health,
provider safety controls, idempotency, and new tests. It must not be exposed by
adding proxy allowlist paths or operator labels alone.

### Autopilot launch eligibility matrix

`AutopilotLaunchEligibilityRule` stores operator-managed readiness rules by
state, channel, disclosure version, status, source, active flag, and effective
dates. Current statuses are `eligible`, `review_required`, `blocked`, and
`unknown`. Unknown or missing rules never pass as eligible.

The current no-outbound Autopilot workflow evaluates the
`email_draft_review` channel with disclosure `email-v1`. This lets the final
preflight and staged-run revalidation prove the staged review path is eligible
without treating live email, webform, SMS, voice, live chat, or contact
discovery as approved. Live channels can be listed in the matrix as
`review_required` or `blocked`, but no live outreach route exists in this pass.

Operator endpoints:

- `GET /api/admin/autopilot-launch-eligibility`
- `POST /api/admin/autopilot-launch-eligibility/evaluate`

The evaluator returns a machine-readable decision with status, allowed flag,
state, channel, disclosure version, reason, matched rule id, operator message,
buyer-safe message, and timestamp. Final preflight and staged-run revalidation
store that decision in their snapshots and block when it is not allowed.

Seed data includes Texas rules for `email_draft_review`, `email`, `webform`,
`sms`, and `voice`. Seeded live-channel rules are review-required; they do not
enable production dealer email, webform submit, SMS send, voice call, live chat,
contact discovery, conversation bootstrap, `Message` creation, or outbound
channel record creation.

### Autopilot compliance evidence pack

`services/orchestrator/autopilot_evidence.py` builds a read-only evidence pack
for operator review. It accepts an `AutopilotActivationRequest` and optional
`AutopilotOutreachRun`, then summarizes the existing pre-outreach chain:
vehicle request, safe buyer summary, activation, readiness, kickoff plan,
kickoff draft, buyer authorization, final preflight, staged run, launch
eligibility, no-outbound side-effect proof, audit events, product events, and
privacy redaction behavior.

Operator endpoints:

- `GET /api/admin/autopilot-activations/{id}/evidence-pack`
- `GET /api/admin/autopilot-outreach-runs/{id}/evidence-pack`

Missing stages return `status: missing` and `reason: not_available_yet`.
The kickoff draft section includes template ID, template version, template
purpose, risk level, allowed channels, template input summary, draft
fingerprint, policy-checked template/fingerprint metadata, and
`policy_alignment_status`. Legacy packets without template metadata return a
safe missing/legacy status instead of failing the pack.
Sensitive and raw content is excluded or preview-capped: quote/document text,
message bodies, transcripts, webhook payloads, full contact details, tokens,
secrets, passwords, SSNs, and file blobs do not appear in the response. Viewing
an evidence pack may record privacy-safe `autopilot.evidence_pack_viewed` and
`autopilot_evidence_pack_viewed` events only. It does not create conversations,
messages, webforms, SMS bridge state, masked numbers, voice attempts, contact
discovery attempts, webchat transcripts, email delivery events, billing,
checkout, payments, or live channel behavior.

### Autopilot pre-live go/no-go runbook

`GET /api/admin/autopilot-pre-live-runbook` is an operator-only, read-only
go/no-go summary. It accepts optional `activation_id` or `outreach_run_id`
query parameters and otherwise summarizes the latest staged run. The runbook
does not write audit records, approve providers, create messages, create
outbound channel records, contact dealers, call external providers, or launch
delivery. It compiles existing durable evidence into sections for:

- no-op-only execution provider registry
- blocked live-provider approval packets
- provider approval evidence records and checklist scoring
- CI/evaluation gate declarations
- launch eligibility for draft review versus live channels
- final readiness and buyer approval gates
- no-outbound proof from final readiness and no-op rehearsal records

The response includes `ready_for_go_review`, `blockers`, `warnings`,
`recommended_next_action`, and explicit safety flags such as
`live_outbound_enabled=false`, `external_provider_called=false`, and
`outbound_record_created=false`. Missing no-op rehearsal proof blocks go/no-go
review; missing live-provider evidence is a warning while live providers remain
blocked.

`POST /api/admin/autopilot-pre-live-release-candidate-snapshots` lets an
operator capture an immutable release-candidate evidence snapshot from the same
runbook source. It accepts optional `activation_id` or `outreach_run_id` query
parameters, persists `AutopilotPreLiveReleaseCandidateSnapshot`, and returns a
strict read-only payload with `snapshot_key`, status, readiness, selected
activation/staged-run IDs, runbook timestamp, provider registry, approval
evidence, CI/evaluation gate summary, final readiness, no-op rehearsal,
no-outbound proof, launch eligibility, blockers, warnings, safety flags, and a
SHA-256 fingerprint. `GET /api/admin/autopilot-pre-live-release-candidate-snapshots`
lists snapshots and
`GET /api/admin/autopilot-pre-live-release-candidate-snapshots/{id}` returns a
single snapshot. There are intentionally no update or delete routes.

Snapshot creation is operator-only and evidence-only. It writes the snapshot and
a privacy-safe `autopilot.pre_live_release_candidate_snapshot_created` audit
event, but it does not approve live providers, create conversations or
messages, create outbound channel records, contact dealers, call provider
adapters, send email, submit webforms, send SMS, place calls, start live chat,
start contact discovery, bill, or launch delivery.

`GET /api/admin/autopilot-pre-live-release-candidate-snapshots/drift-check`
compares a saved release-candidate snapshot with the current pre-live runbook.
Operators can pass `snapshot_id`, `activation_id`, or `outreach_run_id`; without
`snapshot_id`, the latest matching snapshot is used. The response is read-only
and reports `unchanged`, `changed`, `stale`, or `blocked`, plus itemized
comparisons for the timestamped snapshot fingerprint, stable state fingerprint,
runbook verdict, provider registry, approval evidence score, CI/evaluation
gates, launch eligibility, final readiness, no-op rehearsal, no-outbound proof,
and blocker/warning lists. The stable state fingerprint ignores volatile
timestamps so a newly generated runbook is not marked drifted solely because it
was checked later.

Drift checks never create snapshots, approve providers, call providers, create
conversations or messages, create outbound channel records, contact dealers,
send email, submit webforms, send SMS, place calls, start live chat, start
contact discovery, bill, or launch delivery.

### Operator-authenticated smoke harness

`services/evaluation/operator_smoke.py` is a post-deploy, read-only smoke
harness for protected operator/admin endpoints. It reads
`OTDZEN_OPERATOR_SMOKE_BASE_URL`, `OTDZEN_API_INTERNAL_KEY`, and
`OTDZEN_OPERATOR_SMOKE_EMAIL` or `OTDZEN_OPERATOR_EMAIL`, then sends GET-only
probes with the same internal-key/operator headers the API expects.

Default probes cover:

- `GET /health`
- `GET /api/admin/autopilot-execution-providers`
- `GET /api/admin/autopilot-execution-providers/approval-packets`
- `GET /api/admin/autopilot-execution-providers/approval-checklist-validations`
- `GET /api/admin/autopilot-pre-live-runbook`
- `GET /api/admin/autopilot-pre-live-release-candidate-snapshots`
- `GET /api/admin/autopilot-pre-live-release-candidate-snapshots/drift-check`
  when `OTDZEN_OPERATOR_SMOKE_SNAPSHOT_ID`,
  `OTDZEN_OPERATOR_SMOKE_ACTIVATION_ID`, or
  `OTDZEN_OPERATOR_SMOKE_OUTREACH_RUN_ID` is supplied

Missing base URL or operator credentials returns a structured skipped report
and does not attempt protected admin calls. With credentials, the report is a
structured pass/fail ledger of status codes, response summaries, and unsafe
side-effect flags. The harness fails if any read-only response reports
`live_outbound_enabled`, `external_provider_enabled`,
`creates_outbound_records`, `external_provider_called`,
`outbound_record_created`, or `outreach_triggered` as `true`. It also fails if
an endpoint explicitly marks its safety contract as `read_only=false`,
`non_executing=false`, or `validation_only=false`.

Run it after deploy with:

```powershell
$env:OTDZEN_OPERATOR_SMOKE_BASE_URL = "https://api.otdzen.app"
$env:OTDZEN_API_INTERNAL_KEY = "<internal-key>"
$env:OTDZEN_OPERATOR_SMOKE_EMAIL = "operator@example.com"
.\.venv\Scripts\python.exe -m services.evaluation.operator_smoke
```

The smoke harness is evidence-only: it never posts, approves providers, writes
approval evidence, creates snapshots, creates conversations or messages, creates
outbound channel records, contacts dealers, calls providers, sends email,
submits webforms, sends SMS, places calls, starts contact discovery, bills, or
launches delivery.

`services/evaluation/production_public_smoke.py` is the unauthenticated public
production smoke layer. It performs GET-only probes against production API
health, the public homepage, the public quote-audit page, and a protected admin
registry URL without credentials. It expects the admin URL to return HTTP 403,
checks canonical public launch CTA and quote-audit copy, and emits a structured
read-only/non-executing report. It does not create sessions, submit forms, call
providers, send messages, collect payment, or touch operator state. The manual
pre-live release gate requires this check only for `production` targets so a
staging artifact never treats production public URLs as staging evidence.

The manual workflow `.github/workflows/operator-smoke.yml` exposes the same
harness through `workflow_dispatch` only. It intentionally has no `pull_request`
or `push` trigger, so operator-authenticated production/staging smoke probes run
only when an operator starts them from GitHub Actions. Inputs are `target`
(`production` or `staging`), `fail_on_skip`, and optional
`activation_id`/`outreach_run_id`/`snapshot_id` context values.

Secrets are target-specific:

- `OTDZEN_OPERATOR_SMOKE_PRODUCTION_BASE_URL`
- `OTDZEN_OPERATOR_SMOKE_PRODUCTION_INTERNAL_KEY`
- `OTDZEN_OPERATOR_SMOKE_PRODUCTION_EMAIL`
- `OTDZEN_OPERATOR_SMOKE_STAGING_BASE_URL`
- `OTDZEN_OPERATOR_SMOKE_STAGING_INTERNAL_KEY`
- `OTDZEN_OPERATOR_SMOKE_STAGING_EMAIL`

Missing base URL or operator credentials produces the same structured skipped
report as the local CLI unless `fail_on_skip=true`. Configured runs upload
`operator-smoke-secret-check.json` and `operator-smoke-report.json`; the secret
check is redacted and reports only required secret names plus present/missing
booleans. It never prints secret values. Configured runs fail on non-200
protected responses or unsafe live-provider/outbound side-effect flags. The
workflow is still GET-only and does not mutate evidence, snapshots, approvals,
messages, channel records, or provider state.

Set production smoke secrets with:

```powershell
gh secret set OTDZEN_OPERATOR_SMOKE_PRODUCTION_BASE_URL --body "https://api.otdzen.app"
gh secret set OTDZEN_OPERATOR_SMOKE_PRODUCTION_INTERNAL_KEY --body "<internal-key>"
gh secret set OTDZEN_OPERATOR_SMOKE_PRODUCTION_EMAIL --body "operator@example.com"
```

Set staging smoke secrets with:

```powershell
gh secret set OTDZEN_OPERATOR_SMOKE_STAGING_BASE_URL --body "https://api-staging.example.com"
gh secret set OTDZEN_OPERATOR_SMOKE_STAGING_INTERNAL_KEY --body "<staging-internal-key>"
gh secret set OTDZEN_OPERATOR_SMOKE_STAGING_EMAIL --body "operator@example.com"
```

### Manual pre-live release gate

`.github/workflows/pre-live-release-gate.yml` is an operator-triggered
`workflow_dispatch` release gate for the no-live-outreach pre-live path. It has
no `pull_request` or `push` trigger. The workflow installs Python and web
dependencies, then records pass/fail results for:

- Alembic upgrade against a disposable SQLite database
- backend pytest
- quote parser golden evaluation
- Closing Shield golden evaluation
- Autopilot no-op fixture evaluation
- Autopilot API-chain no-op evaluation
- channel runtime preservation smoke with preserved route/model/source-file manifest
- live email provider design gate
- billing checkout boundary gate
- public launch conversion audit
- launch readiness audit
- web lint
- web build
- production public smoke for production targets
- GET-only operator smoke

`tools/pre_live_release_gate.py` writes one JSON result per check and builds
`release-gate/pre-live-release-gate-report.json`. The artifact includes commit,
ref, target, check counts, per-check commands/statuses/log paths, operator-smoke
status, blockers, warnings, artifact fields, and safety confirmations. Operator
smoke uses the same production/staging secrets as the standalone smoke workflow.
The report is manifest-driven and fails closed if a required check JSON artifact
is missing. Production required checks include `production_public_smoke`; staging
required checks omit it so staging gates do not accidentally prove production
public URLs.
The artifact also includes `operator-smoke-secret-check.json`, which identifies
missing smoke secret names without printing secret values. Production release
gates always treat skipped authenticated smoke as a blocker, so missing
production smoke base URL or credentials cannot produce a passing production
readiness artifact. Staging gates can still produce a skipped smoke summary
when `fail_on_skip=false`.
Founding-access smoke is part of the same artifact. A passing production gate
must include authenticated founding-access protected endpoint probes,
unauthenticated denial proof, and privacy-safe founding-access responses.

The release gate is evidence-only. It does not approve providers, write approval
evidence, create release-candidate snapshots, create messages, create outbound
records, contact dealers, call providers, send email, submit webforms, send SMS,
place calls, start contact discovery, bill, or launch delivery.

## Seed data

Development seed data is safe to rerun and includes multiple buyers, OIDC identities, vehicle requests, dealers, quotes, suspicious/low-confidence fee lines, conversations/messages, pending/approved/rejected approval gates, artifacts, closing audits with drift items, delivery events, and audit events.

Run seed data:

```powershell
.\.venv\Scripts\python.exe seed_db.py
```
