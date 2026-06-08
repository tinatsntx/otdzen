# OTDZEN Messaging Stack

Read [`VISION.md`](VISION.md) first before handing work to Codex or another coding agent. It defines the buyer-first product doctrine, v1 boundaries, policy/approval posture, and the goal loop every implementation pass should use.

This repo now includes a production-oriented first pass of OTDZEN's dealer email stack:

- provider-agnostic mail facade with `SendGrid` and `PrivateEmail` implementations
- branded multipart dealer email rendering with `text/plain` and transactional `text/html`
- standardized sender identity for `OTDZEN Buying Desk <quotes@otdzen.com>`
- subject normalization plus `Message-ID`, `In-Reply-To`, and `References` preservation
- mailbox continuity via IMAP append-to-Sent or archive BCC
- Private Email SMTP/IMAP support for `quotes@otdzen.com`
- SendGrid outbound support with non-PII `custom_args`
- SendGrid Event Webhook delivery ingestion
- SendGrid Inbound Parse ingestion
- IMAP fallback ingestion for `quotes@otdzen.com`
- conversation/message persistence, attachment artifacts, audit events, and policy-gated sends
- deterministic dealer-behavior tag detection with message-level persistence and tag-driven follow-up drafts
- request-detail UI updates for message delivery status, attachment timelines, and inbound reprocessing
- AI fallback dealer discovery when the managed roster is empty
- route-scored dealer contact points with versioned webform recipes
- prepared and executable webform attempts with persisted evidence artifacts
- self-managed masked-number bindings plus Twilio-style SMS bridge ingestion and email bootstrap
- bounded live-chat dealer contact discovery with page-scan-first email extraction, transcript capture, screenshots, and email handoff
- public founding access interest capture backed by durable, idempotent `LaunchInterest` rows
- operator founding access queue management with review status and internal notes, without outbound communication or payment runtime
- operator launch outreach prep packs derived from launch-interest rows for manual review only, without invite sending, email drafts, checkout, payment, or dealer outreach
- founding access invite templates rendered as design-gated previews only, without editing, sending, notification records, provider integration, Stripe runtime, checkout, payment, subscription, or dealer outreach
- founding access invite approval gate state for future-send review only, without sending invites, creating notifications, starting checkout, collecting payment, or contacting dealers
- founding access invite evidence snapshots as immutable, privacy-safe, no-send records with fingerprints and stale-state indicators, without raw emails, raw ZIPs, note text, Stripe runtime, checkout, payment, or dealer outreach
- founding access release candidate bundles as immutable, privacy-safe operator review artifacts combining readiness, invite template, approval, evidence snapshot references, blockers, warnings, and no-send/no-payment/no-dealer safety boundaries

The current preservation boundary for those live/proven channel surfaces is in
[`docs/channel-runtime-preservation-map.md`](docs/channel-runtime-preservation-map.md).
Its smoke audit reports a route/model/source-file manifest for each preserved
surface so Autopilot no-outbound work does not accidentally hide existing
dealer-channel runtime.
The billing and checkout boundary gate is in
[`docs/billing-checkout-boundary.md`](docs/billing-checkout-boundary.md).
The live email provider design gate is in
[`docs/live-email-provider-design-gate.md`](docs/live-email-provider-design-gate.md).
The investor/demo readiness package is in
[`docs/demo-readiness.md`](docs/demo-readiness.md).

## Local setup

1. Create and activate the Python virtualenv.
2. Install dependencies:

```bash
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

3. Copy `.env.example` to `.env` and fill in the required values.
   - For the current production-oriented path, set `OTDZEN_COMMS_PROVIDER=sendgrid`.
   - Keep `MAIL_FROM_EMAIL`, `MAIL_REPLY_TO_EMAIL`, and the legacy `EMAIL_*` aliases aligned on `quotes@otdzen.com`.
   - Configure `SENDGRID_API_KEY` for outbound delivery and the PrivateEmail IMAP credentials for mailbox ingestion and Sent-folder append.
   - If you want Twilio SMS or voice, configure `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_PHONE_NUMBER=+14695574929`, `TWILIO_PHONE_NUMBER_SID=PN0a2243cb764b251d56c7ec295b64350f`, `TWILIO_VOICE_NUMBER=+14695574929`, `TWILIO_WEBHOOK_BASE_URL=https://api.otdzen.app`, and keep `TWILIO_VALIDATE_SIGNATURE=true`.
   - If you want the masked SMS bridge, also configure `TWILIO_MASKED_NUMBER_POOL=+14695574929`. If outbound SMS should use a Twilio Messaging Service, set `TWILIO_MESSAGING_SERVICE_SID`.
4. Run database migrations:

```bash
.\.venv\Scripts\python.exe -m alembic upgrade head
```

5. Optional: seed the demo conversation.

```bash
.\.venv\Scripts\python.exe seed_db.py
```

6. Start the API:

```bash
.\.venv\Scripts\python.exe -m uvicorn services.api.main:app --reload --host 127.0.0.1 --port 8000
```

7. Start the web app:

```bash
pnpm --dir apps/web dev
```

8. Optional: install a Chromium runtime for live Playwright webform submission.

```bash
.\.venv\Scripts\python.exe -m playwright install chromium
```

## ZenGuide local slice

ZenGuide by OTDZEN is the buyer-facing in-app AI guide for new-car workflows.
It is available from the authenticated buyer shell as `Ask ZenGuide` and can:

- summarize the current dashboard/request/quote/compare/conversation/approval context
- guide upload, close-readiness, and support contexts from embedded app surfaces
- explain normalized quote economics and fee flags
- translate fee lines into dealer-controlled, government, manufacturer, or ambiguous buckets
- compare offers on clean OTD and call out non-comparable rows
- draft dealer clarification or counter messages without sending them
- explain approval gates without approving for the buyer
- run policy checks and create approval gates for protected steps
- write audit events for meaningful ZenGuide actions

ZenGuide uses the same OpenAI SDK path as the rest of the service when
`OTDZEN_ZENGUIDE_PROVIDER=openai` and `OPENAI_API_KEY` is configured. If the key
or SDK is unavailable, it falls back to the deterministic provider so local
tests and demos still run without paid external model calls. Use `fake` when you
want to force deterministic offline responses.

```bash
OTDZEN_ZENGUIDE_PROVIDER=openai
OTDZEN_ZENGUIDE_MODEL=gpt-5-mini
```

Use the API model identifier here. `gpt-5-mini` matches the current OTDZEN
parser, catalog, dealer-discovery, and pricing-guidance defaults. If production
is approved for a different OpenAI model such as `gpt-5.5`, set
`OTDZEN_ZENGUIDE_MODEL` to that model ID in the environment rather than changing
code.

Run the migration and seed data to populate the legacy buyer fixture plus a
`demo@otdzen.test` RAV4 Hybrid buyer, three request-scoped dealer quotes, a
pending approval gate, upload/context records, and starter ZenGuide
recommendations:

```bash
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe seed_db.py
```

Focused ZenGuide tests:

```bash
.\.venv\Scripts\python.exe -m pytest -q test_zenguide.py test_zenguide_frontend_static.py
```

Then sign in as the seeded buyer or send local API requests with
`x-otdzen-buyer-id: 1`. In the web app, open `/app/compare?request_id=1`,
select a quote, and use `Ask ZenGuide` or `Safe counter`. The richer seeded
RAV4 demo is available through the seeded buyer record for `demo@otdzen.test`.

## Public quote audit and trust center

Wave 2 adds a real pre-auth buyer wedge on the public site:

- `GET /audit` hosts the public quote teardown flow
- `GET /trust` hosts the Trust Center
- homepage CTA `Upload my quote` now routes to `/audit`

The public quote audit accepts:

- pasted dealer email or quote text
- uploaded PDF
- uploaded screenshot or image
- uploaded `.eml`

The API route is:

- `POST /api/public/quote-audit`

The audit response returns:

- normalized vehicle hint when resolvable
- parsed sale price / discount / incentive / taxes / registration / fees
- quoted OTD and clean OTD
- suspicious fee labels and red flags
- parse confidence plus comparable score
- a buyer-facing verdict and next-step recommendation
- a copyable dealer clarification reply
- a safe `import_path` that preserves the public audit through buyer sign-up or sign-in

When a buyer creates a workspace request from that import path, OTDZEN attaches
the public audit artifact, imports normalized quote context for leaderboard
comparison, and records privacy-safe conversion product events. Repeat submits
by the same buyer return the already-created request; a claimed public upload
artifact is not reassigned to another buyer. Nothing is sent to a dealer by the
public audit import itself.

Image uploads can use OpenAI OCR when `OPENAI_API_KEY` is present. Override the OCR model with:

- `OTDZEN_VISION_MODEL=gpt-5-mini`

Local smoke test:

```bash
curl -X POST http://127.0.0.1:8000/api/public/quote-audit \
  -F "raw_text=2026 Lexus LX 600 Luxury sale price \$116,950 paint protection package \$1,995 doc fee \$225 tax \$7,600 registration \$225 OTD \$127,000"
```

## Autopilot readiness

Request detail now includes an Autopilot readiness panel. It is a buyer-facing
checklist and activation-intent recorder only; it does not start dealer
outreach, send email, submit webforms, send SMS, place voice calls, start live
chat, or run contact discovery.

That no-outbound statement is scoped to Autopilot readiness and pre-live
Autopilot execution work. It does not disable, hide, or globally prohibit the
existing OTDZEN channel surfaces documented in the channel runtime preservation
map.

The API routes are:

- `GET /api/vehicle-requests/:id/autopilot-readiness`
- `GET /api/vehicle-requests/:id/autopilot-activation`
- `GET /api/vehicle-requests/:id/autopilot-authorization`
- `POST /api/vehicle-requests/:id/request-autopilot`
- `POST /api/vehicle-requests/:id/autopilot-authorization/approve`
- `POST /api/vehicle-requests/:id/autopilot-authorization/reject`
- `GET /api/admin/autopilot-activations`
- `GET /api/admin/autopilot-activations/:id`
- `GET /api/admin/autopilot-activations/:id/evidence-pack`
- `GET /api/admin/autopilot-activations/:id/execution-readiness`
- `POST /api/admin/autopilot-activations/:id/prepare-kickoff-plan`
- `POST /api/admin/autopilot-activations/:id/prepare-kickoff-draft`
- `POST /api/admin/autopilot-activations/:id/request-buyer-authorization`
- `POST /api/admin/autopilot-activations/:id/run-final-preflight`
- `GET /api/admin/autopilot-activations/:id/preflight-reports`
- `POST /api/admin/autopilot-activations/:id/stage-outreach-run`
- `GET /api/admin/autopilot-outreach-runs`
- `GET /api/admin/autopilot-outreach-runs/:id`
- `GET /api/admin/autopilot-outreach-runs/:id/evidence-pack`
- `GET /api/admin/autopilot-outreach-runs/:id/execution-readiness`
- `GET /api/admin/autopilot-outreach-runs/:id/final-outreach-readiness`
- `GET /api/admin/autopilot-pre-live-runbook`
- `GET /api/admin/autopilot-pre-live-release-candidate-snapshots`
- `POST /api/admin/autopilot-pre-live-release-candidate-snapshots`
- `GET /api/admin/autopilot-pre-live-release-candidate-snapshots/drift-check`
- `GET /api/admin/autopilot-pre-live-release-candidate-snapshots/:id`
- `POST /api/admin/autopilot-outreach-runs/:id/dealer-target-set/build`
- `GET /api/admin/autopilot-outreach-runs/:id/dealer-target-set`
- `GET /api/admin/autopilot-dealer-target-sets/:id`
- `POST /api/admin/autopilot-dealer-target-sets/:id/request-buyer-review`
- `GET /api/vehicle-requests/:id/autopilot-target-set-review`
- `POST /api/vehicle-requests/:id/autopilot-target-set-review/approve`
- `POST /api/vehicle-requests/:id/autopilot-target-set-review/reject`
- `GET /api/vehicle-requests/:id/autopilot-target-envelope-review`
- `POST /api/vehicle-requests/:id/autopilot-target-envelope-review/approve`
- `POST /api/vehicle-requests/:id/autopilot-target-envelope-review/reject`
- `POST /api/admin/autopilot-outreach-runs/:id/cancel`
- `POST /api/admin/autopilot-outreach-runs/:id/expire`
- `POST /api/admin/autopilot-outreach-runs/:id/revalidate`

Readiness checks vehicle identity, target OTD, walk-away OTD, finance mode,
search area, quote or public-audit context, dealer or sourcing context, buyer
contact availability, approval-gate understanding, and policy-channel
readiness. If ready, the POST records non-binding buyer intent through a durable
`AutopilotActivationRequest` queue row plus `AuditEvent` and privacy-safe
`ProductEvent` rows. If not ready, it records a blocked activation attempt and
returns the missing items without creating a queue row. Activation is idempotent
and never performs money, credit, title, trade, deposit, contract, or signature
actions.

The operator-only `/app/admin/autopilot` page shows the activation queue and can
prepare a kickoff plan and policy-checked kickoff draft packet. Kickoff plans
and draft packets are preview-only: they do not create conversations, outbound
messages, webforms, SMS, calls, live chat, contact discovery, or dealer
outreach. Draft packets are stored on the activation queue item with subject,
body preview, webform preview, policy decision, missing-context or blocked
state, and explicit forbidden-side-effect confirmation. Each packet also carries
static template metadata from `services/messaging/template_registry.py`,
including `autopilot.kickoff_itemized_otd` version `v1`, a privacy-safe template
input summary, and a deterministic `draft_fingerprint` built from the template
ID, template version, draft text, disclosure, webform preview, and recommended
first channel.

Operators can request buyer authorization for a prepared kickoff draft. The
authorization reuses the existing `ApprovalGate` wall with an
`outbound_message` gate and Autopilot metadata. Buyer approval or rejection only
records consent state and audit/product events; it does not contact dealers,
create conversations or messages, submit webforms, send SMS, place calls, start
live chat, run contact discovery, or authorize money, credit, title, trade,
deposit, contract, or signature actions.

After buyer authorization is approved, operators can run a final preflight dry
run. It stores an `AutopilotPreflightReport`, rechecks readiness, buyer
authorization, kickoff draft policy, channel health, dealer/sourcing context,
and pending approval gates, then records before/after side-effect counts for
conversations, messages, webforms, SMS bridge state, masked numbers, voice
attempts, contact discovery, webchat transcripts, and email delivery events. The
preflight report is simulation-only and must have zero side-effect deltas before
it can pass. Policy checks stamp the template ID, template version, checked time,
and draft fingerprint so reviewers can confirm that the checked draft is the
same versioned draft being staged.

After a passed final preflight, operators can stage an Autopilot outreach run
for later review. Staging persists an `AutopilotOutreachRun` with locked
snapshots of the kickoff draft summary, buyer authorization scope, final
preflight, policy decision, recommended first draft channel, dealer/channel
summary, and before/after side-effect counts. The only v1 run statuses are
`staged`, `blocked`, `expired`, and `cancelled`; there is no live execution,
send, contact, or runtime status. Staging is idempotent by activation and
preflight report and remains operator-only.

Operators can cancel, expire, or revalidate staged outreach runs. Lifecycle
actions are still record-only: they recheck or update the staged
`AutopilotOutreachRun`, record `AuditEvent`/`ProductEvent` evidence, and repeat
zero-delta side-effect counts across conversations, messages, webforms, SMS
bridge state, masked numbers, voice attempts, contact discovery, webchat
transcripts, and email delivery events. Revalidation requires the staged run to
remain buyer-authorized, readiness-passing, policy-allowed, channel-health
available, and free of newer blocking approval gates. These controls do not add
live outreach, sends, webform submits, SMS, calls, live chat, contact discovery,
billing, or dealer CRM behavior.

Operators can also refresh an execution-readiness review for either an
activation or a specific staged run. The evaluator is computed on demand from
existing records and returns `ready_for_future_execution_review` only when the
activation exists, the vehicle request exists, initial readiness passed, a
kickoff plan and policy-checked draft are present, static template metadata and
the draft fingerprint match, buyer authorization is approved, final preflight
passed with zero side effects, the staged run exists and is still staged/not
expired, staged side-effect proof is zero, launch eligibility is eligible, and
an evidence pack can be generated. Missing prerequisites return `not_ready`;
policy, authorization, launch-eligibility, side-effect, or staged-run blocks
return `blocked`; stale staged runs return `expired`; cancelled staged runs
return `cancelled`. The check is read-only and does not create outbound channel
records, billing records, external analytics events, conversations, messages,
webform attempts, SMS state, masked numbers, voice attempts, contact discovery,
webchat transcripts, or email delivery events.

After execution readiness passes for a staged run, operators can build a dealer
target set snapshot. This persists `AutopilotDealerTargetSet` and
`AutopilotDealerTarget` rows from existing request, quote, dealer, contact,
route, and launch-eligibility evidence only. Targets are marked `included`,
`blocked`, `review_required`, or `missing_context`; the set is `ready`,
`blocked`, or `missing_context`. Missing contact data stays missing context:
the builder does not start contact discovery, bootstrap conversations, create
messages, submit webforms, send email/SMS, call, live chat, or create delivery
events. The response includes target counts, per-target launch status,
warnings/blockers, redacted contact-evidence summaries, and zero-delta
side-effect proof.

Operators can request buyer review for a built dealer target set. This reuses
the existing `ApprovalGate` table with `gate_type=outbound_message` and
`metadata_json.kind=autopilot_dealer_target_set_review`; no migration is
required. The buyer request detail page can show the proposed dealer/channel
list and lets the buyer approve or hold that target set for a future
policy-checked outreach step only. Approval or rejection records
`AuditEvent`/`ProductEvent` evidence and never contacts dealers, sends email,
submits webforms, sends SMS, places calls, starts live chat, starts contact
discovery, creates conversations or messages, or authorizes money, credit,
title, trade, deposit, contract, or signature actions.

After buyer target-set approval, operators can prepare per-target outreach
envelope previews. This persists `AutopilotTargetEnvelopeSet` and
`AutopilotTargetEnvelope` rows from the approved target set and the locked
kickoff draft packet. Each envelope stores subject/body/webform previews,
template metadata, draft fingerprint, policy decision JSON, launch eligibility
status, blockers/warnings, and zero-delta side-effect proof. Preparing
envelopes is pre-execution only: it does not bootstrap conversations, create
`Message` rows, send email, submit webforms, send SMS, place calls, start live
chat, start contact discovery, or create delivery/channel records.

Operators can request buyer review for a prepared target envelope set. This
reuses `ApprovalGate` with `gate_type=outbound_message` and
`metadata_json.kind=autopilot_target_envelope_review`; no migration is required.
The buyer request detail page shows the exact per-dealer message previews,
policy status, launch eligibility, template version/fingerprint, blockers, and
capped message copy. Buyer approval or rejection records `AuditEvent` and
privacy-safe `ProductEvent` evidence only. It does not send email, submit
webforms, send SMS, place calls, start live chat, start contact discovery,
bootstrap conversations, create `Message` rows, create outbound channel
records, or authorize money, credit, title, trade, deposit, contract, or
signature actions.

After buyer target-set and target-envelope review are approved, operators can
refresh a final outreach-readiness gate for a staged run. The read-only
`GET /api/admin/autopilot-outreach-runs/:id/final-outreach-readiness` endpoint
returns a single operator checklist and `ready_for_future_execution_review`
only when the staged run is still staged, buyer outreach authorization is
approved, final preflight passed, launch eligibility is eligible, the dealer
target set is ready and approved by the buyer, the target envelope set is
prepared and approved by the buyer, evidence can be generated, and final
evaluation side-effect deltas are zero. The operator UI shows a Final Outreach
Readiness section with status, blockers, warnings, recommended next action,
buyer review statuses, and no-outbound proof. This gate does not contact
dealers, send email, submit webforms, send SMS, place calls, start live chat,
start contact discovery, bootstrap conversations, or create messages.

Operators can then run a no-op execution rehearsal for a staged run that is
ready for future execution review. The protected
`POST /api/admin/autopilot-outreach-runs/:id/noop-execution/run` endpoint
persists `AutopilotNoopExecutionReport` and `AutopilotNoopExecutionItem` rows,
re-runs policy and launch eligibility per target envelope, and records what the
no-op execution provider would prepare. `services/orchestrator/execution_provider.py`
defines the provider contract and registry. The only registered provider is
`noop`; unknown or live provider names return blocked results. The contract
records required inputs, supported channels, forbidden side effects, capability
flags, and contract version `autopilot-execution-provider-contract-v1`. The
noop provider is deterministic and never calls an external provider; report
payloads explicitly record `external_provider_called: false` and
`outbound_record_created: false`. Operators can fetch the latest report with
`GET /api/admin/autopilot-outreach-runs/:id/noop-execution` or a specific
report with `GET /api/admin/autopilot-noop-execution-reports/:id`. Completed
or blocked rehearsals record privacy-safe `AuditEvent` and `ProductEvent`
evidence. This rehearsal does not contact dealers, send email, submit webforms,
send SMS, place calls, start live chat, start contact discovery, bootstrap
conversations, create messages, create outbound channel records, bill, or call
external analytics providers.

Operators can also inspect the provider registry through
`GET /api/admin/autopilot-execution-providers` and run validation-only probes
with `POST /api/admin/autopilot-execution-providers/validate`. The operator
console lists only the registered `noop` provider, its required inputs,
supported channel, forbidden side effects, and no-live-provider capability
flags. Validation probes for `sendgrid`, `webform`, `twilio_sms`, `voice`, or
unknown providers return blocked results without external calls or outbound
records.

The provider registry is guarded by the approval manifest in
`services/orchestrator/execution_provider_manifest.py`. Only `noop` is approved
for registration in this manifest. Live provider names such as `sendgrid`,
`private_email`, `webform`, `twilio_sms`, and `voice` are explicitly blocked
pending separate policy, compliance, buyer-approval, and deployment review.
Runtime provider lookup and registry listing consult the manifest, so an
accidentally added non-approved provider remains blocked and hidden from the
registered-provider list.

The same manifest exposes read-only live-provider approval packets through
`GET /api/admin/autopilot-execution-providers/approval-packets` and
`GET /api/admin/autopilot-execution-providers/approval-packets/:provider`.
These packets are review artifacts for future email, webform, SMS, and voice
provider work. They list required evidence, blockers, and operator notes, but
they do not approve registration, enable live outbound, call external
providers, or create outbound records. The operator console displays them next
to the execution-provider registry so blocked providers remain visible without
becoming executable.

Operators can validate the same packets with the read-only checklist endpoints
`GET /api/admin/autopilot-execution-providers/approval-checklist-validations`
and
`GET /api/admin/autopilot-execution-providers/approval-packets/:provider/validation`.
The validator scores required evidence and explicitly reports missing counsel,
channel-control, policy-middleware, no-outbound-regression, and CI evaluation
proof. It keeps `sendgrid`, `private_email`, `webform`, `twilio_sms`, and
`voice` blocked, does not call external providers, and does not create outbound
records.

Operators can attach/read checklist evidence with
`POST /api/admin/autopilot-execution-providers/approval-evidence` and
`GET /api/admin/autopilot-execution-providers/approval-evidence`. Evidence
records include provider, checklist key, status, note, source reference,
reviewer, and timestamps. Accepted evidence can improve checklist scoring, but
it does not approve provider registration or enable live outbound behavior.

Operators can load a consolidated read-only pre-live go/no-go runbook with
`GET /api/admin/autopilot-pre-live-runbook`. The endpoint accepts optional
`activation_id` or `outreach_run_id`, compiles existing provider registry,
blocked live-provider packets, evidence scores, CI/evaluation gate declarations,
launch eligibility, final readiness, buyer approvals, and no-outbound proof,
and returns blockers plus warnings for operator review. It never approves a
provider, creates outbound records, writes audit rows, contacts dealers, or
calls external providers. Missing no-op rehearsal proof blocks go/no-go review;
missing live-provider evidence is a warning while live providers remain
blocked. The operator console shows this as the Pre-live runbook panel.

Operators can freeze the same no-live-outreach evidence into an immutable
release-candidate snapshot with
`POST /api/admin/autopilot-pre-live-release-candidate-snapshots`. The endpoint
accepts optional `activation_id` or `outreach_run_id`, writes a read-only
`AutopilotPreLiveReleaseCandidateSnapshot`, and records a privacy-safe audit
event. Snapshots persist the runbook verdict, provider registry, approval
evidence score, CI/evaluation gate summary, final readiness, no-op rehearsal,
no-outbound proof, launch eligibility, blockers, warnings, and a deterministic
fingerprint. Operators can list or fetch snapshots with the matching GET
endpoints. Snapshot creation does not approve providers, create outbound
records, contact dealers, launch delivery, or call external providers. The
operator console shows this as the Pre-live release candidate snapshot panel.

Operators can run a read-only drift check against the latest or selected
release-candidate snapshot with
`GET /api/admin/autopilot-pre-live-release-candidate-snapshots/drift-check`.
The response compares the saved snapshot to the current runbook state and
reports `unchanged`, `changed`, `stale`, or `blocked`. It compares the stored
timestamped snapshot fingerprint, a stable state fingerprint, runbook verdict,
provider registry, approval evidence score, CI/evaluation gates, final
readiness, no-op rehearsal, launch eligibility, blockers, warnings, and
no-outbound proof. Drift checks are GET-only and never approve providers, call
external providers, create conversations/messages/channel records, contact
dealers, or launch delivery. The operator console shows this as the RC drift
panel.

The Autopilot no-op simulation evaluator in
`services/evaluation/autopilot_noop_simulation.py` scores the pre-outreach
chain against golden fixtures in
`tests/fixtures/autopilot/noop_simulations.json`. The fixtures cover the happy
path, missing buyer approvals, blocked launch eligibility, unknown providers,
expired/cancelled runs, missing dealer context, and forbidden side-effect
deltas. The evaluator reuses the execution-provider contract and asserts
provider status, report status, readiness status, blocking reasons, zero
external calls, and zero outbound records.

The API-chain-backed evaluator in
`services/evaluation/autopilot_api_noop_simulation.py` runs the protected
buyer/operator endpoints through a local test client and in-memory database. It
covers readiness, activation, kickoff plan/draft, buyer authorizations, final
preflight, staging, target sets, envelope previews, final outreach readiness,
provider validation, and no-op execution while checking forbidden outbound table
deltas after every API call. Scenarios cover the happy path, missing buyer
authorization, missing target-envelope approval, blocked launch eligibility, and
unknown provider validation. The evaluator remains no-op only and does not call
external providers or create outbound records.
