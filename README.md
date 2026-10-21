# OTDZEN Messaging Stack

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

## Buyer identity provider setup

OTDZEN uses Google OAuth 2.0 / OpenID Connect and Sign in with Apple as identity
providers only. The provider's stable subject claim links to an OTDZEN-owned
buyer identity; Buyer
records, vehicle requests, approvals, policy gates, Stripe/autopilot state, and
audit events remain OTDZEN-owned. Google must request only these scopes:

```text
openid email profile
```

Apple web sign-in must request only:

```text
name email
```

Do not request Gmail, Drive, Calendar, dealer CRM, financing marketplace,
deposit, voice, or other non-identity API scopes for buyer sign-in.

### Google Cloud

In Google Cloud, configure OAuth app branding/consent first, then create a Web
application OAuth client. The production branding should use the OTDZEN app
name, OTDZEN support email, production homepage, privacy-policy, and terms URLs
on `otdzen.app`, with `otdzen.app` registered as the authorized domain. While
the app is in Testing publishing status, add every QA/developer Gmail account
under Test users before attempting login; move to production only after the
branding, support contact, app links, logo, authorized domain, and production
redirect have been reviewed.

Authorized JavaScript origins:

```text
https://otdzen.app
https://www.otdzen.app
http://localhost:3000
http://localhost:5173
```

Authorized redirect URIs:

```text
https://api.otdzen.app/api/auth/google/callback
http://localhost:8000/api/auth/google/callback
```

### Apple Developer

In Apple Developer, enable Sign in with Apple for the app identifier and create
the web Services ID:

- Team ID: `QF8ZNP3F9Y`
- Bundle ID: `app.otdzen.ios`
- Services ID / client ID: `com.otdzen.web.login`

Configure the Services ID for web sign-in with the OTDZEN domains and production
return URL:

```text
Domains and Subdomains:
otdzen.app
www.otdzen.app

Return URL:
https://otdzen.app/api/auth/apple/callback
```

Create a Sign in with Apple private key, save its Key ID, and store the `.p8`
private key only as a Render secret. Apple returns the user's name only during
the first successful authorization, so production tests should use a fresh Apple
test account or revoke the app from the Apple ID before retesting profile-name
capture. Complete the Services ID website configuration, privacy-policy and
terms links, support contact, and production app branding before public launch.

### Render environment variables

Set these on `otdzen-api`:

- `GOOGLE_OAUTH_CLIENT_ID`: Google Web application OAuth client ID.
- `GOOGLE_OAUTH_CLIENT_SECRET`: Google OAuth client secret; keep it
  Render-managed and never expose it through `NEXT_PUBLIC_*` or the frontend
  bundle.
- `GOOGLE_OAUTH_REDIRECT_URI`: `https://api.otdzen.app/api/auth/google/callback`
  in production.
- `GOOGLE_OIDC_ISSUER`: `https://accounts.google.com`.
- `APPLE_TEAM_ID`: `QF8ZNP3F9Y`.
- `APPLE_CLIENT_ID`: `com.otdzen.web.login`.
- `APPLE_KEY_ID`: Key ID for the Sign in with Apple private key.
- `APPLE_PRIVATE_KEY`: full `.p8` private key text, stored as a secret. Preserve
  newlines or use escaped `\n` line breaks. Do not include the leading
  `APPLE_PRIVATE_KEY=` label in the Render value.
- `APPLE_PRIVATE_KEY_FILE`: optional Render Secret File path, for example
  `/etc/secrets/AuthKey_ABC123DEFG.p8`, when storing the `.p8` as a secret file
  instead of an environment variable.
- `APPLE_PRIVATE_KEY_BASE64`: optional base64-encoded `.p8` contents if Render
  multiline entry is inconvenient. Leave `APPLE_PRIVATE_KEY` blank when using
  this.
- `APPLE_REDIRECT_URI`: `https://otdzen.app/api/auth/apple/callback`.
- `APPLE_ISSUER`: `https://appleid.apple.com`.
- `APPLE_AUTH_URL`: `https://appleid.apple.com/auth/authorize`.
- `APPLE_TOKEN_URL`: `https://appleid.apple.com/auth/token`.
- `FRONTEND_URL`: `https://otdzen.app` in production.
- `SESSION_COOKIE_DOMAIN`: `.otdzen.app` in production; leave blank for local
  localhost testing so the API omits the cookie Domain attribute.
- `AUTH_ALLOWED_ORIGINS`: `https://otdzen.app,https://www.otdzen.app` in
  production. Local `.env` may use `http://localhost:3000,http://localhost:5173`.
- `OTDZEN_BUYER_SESSION_SECRET`: shared by the API and web services so the
  backend-issued provider session cookie can be verified by the Next.js app.
  This is required in production.
- `ALLOW_PASSWORD_AUTH=true` and `ALLOW_PASSWORD_SIGNUP=true` so public
  buyer auth includes email and password alongside provider sign-in.

Set `OTDZEN_BUYER_SESSION_SECRET`, `ALLOW_PASSWORD_AUTH=true`, and
`ALLOW_PASSWORD_SIGNUP=true` on `otdzen-web` as well. The Google and Apple
client secrets must never be set with `NEXT_PUBLIC_*` names.

Keep production auth CORS/origin allowlists scoped to OTDZEN-owned domains. For
local Google testing, copy `.env.example`, use the localhost redirect URI above,
and use a Google OAuth client that includes the localhost origins and redirect
URI. For local Apple testing, use automated tests or an HTTPS tunnel/return URL
registered on the Apple Services ID; production Apple web sign-in should use the
`https://otdzen.app/api/auth/apple/callback` return URL.
Primary Google references: [OAuth web server flow](https://developers.google.com/identity/protocols/oauth2/web-server),
[OAuth app branding](https://support.google.com/cloud/answer/15549049), and
[OAuth consent/verification setup](https://support.google.com/cloud/answer/13461325).
Primary Apple references: [Sign in with Apple REST API](https://developer.apple.com/documentation/signinwithapplerestapi),
[web authorization request](https://developer.apple.com/documentation/signinwithapplerestapi/request-an-authorization-to-the-sign-in-with-apple-server.),
[webpage configuration](https://developer.apple.com/documentation/signinwithapple/configuring-your-webpage-for-sign-in-with-apple),
and [token validation](https://developer.apple.com/documentation/signinwithapplerestapi/generate-and-validate-tokens).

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
OTDZEN_ZENGUIDE_MODEL=gpt-6-astra
```

Use the API model identifier here. ZenGuide and voice have independent model
settings and do not inherit the parser model. OCR, catalog, and ZenGuide use
`gpt-6-astra` after passing their live validation cases. The quote parser remains
held for monetary consistency, voice for latency, and research for representative
quality validation; those workloads remain on `gpt-5-mini`. See the
[Astra migration runbook](docs/astra-migration.md) for workload budgets, required
contract tests, synthetic benchmark receipts, activation gates, and rollback.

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

- `OTDZEN_VISION_MODEL=gpt-6-astra`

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
- `POST /api/vehicle-requests/:id/request-autopilot`
- `GET /api/vehicle-requests/{request_id}/autopilot-outreach-plan`
- `POST /api/vehicle-requests/{request_id}/autopilot-outreach-plan/approve`
- `POST /api/vehicle-requests/{request_id}/autopilot-outreach-plan/reject`
- `GET /api/admin/autopilot-activations`
- `GET /api/admin/autopilot-activations/:id`
- `GET /api/admin/autopilot-activations/:id/evidence-pack`
- `GET /api/admin/autopilot-activations/:id/execution-readiness`
- `GET /api/admin/autopilot-activations/:id/preflight-reports`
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
- `GET /api/admin/autopilot-outreach-runs/:id/dealer-target-set`
- `GET /api/admin/autopilot-dealer-target-sets/:id`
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

The operator-only `/app/admin/autopilot` page shows the activation queue.
Kickoff plans and draft packets are preview-only: they do not create
conversations, outbound messages, webforms, SMS, calls, live chat, contact
discovery, or dealer outreach. Draft packets are stored on the activation
queue item with subject,
body preview, webform preview, policy decision, missing-context or blocked
state, and explicit forbidden-side-effect confirmation. Each packet also carries
static template metadata from `services/messaging/template_registry.py`,
including `autopilot.kickoff_itemized_otd` version `v1`, a privacy-safe template
input summary, and a deterministic `draft_fingerprint` built from the template
ID, template version, draft text, disclosure, webform preview, and recommended
first channel.

Buyers review and decide one outreach plan with
`GET /api/vehicle-requests/{request_id}/autopilot-outreach-plan`,
`POST /api/vehicle-requests/{request_id}/autopilot-outreach-plan/approve`, and
`POST /api/vehicle-requests/{request_id}/autopilot-outreach-plan/reject`. The
plan reuses the existing `ApprovalGate` wall with an `outbound_message` gate
and Autopilot metadata; no migration is required. Rejection records the gate
decision plus `AuditEvent` and privacy-safe `ProductEvent` evidence and does
not execute. Approval records that consent evidence and an
`AutopilotApprovalDigest`, then
`decide_vehicle_request_autopilot_outreach_plan` calls `execute_autopilot_run`
when dispatch is requested. Every non-stub execution provider requests
dispatch. The stub provider dispatches only when
`OTDZEN_AUTOPILOT_STUB_DISPATCH_ENABLED` is on. `render.yaml` sets
`OTDZEN_AUTOPILOT_EXECUTION_PROVIDER=sendgrid` on the API and the worker, so
deployed approval resolves `SendGridExecutionTransport` and can email the
approved dealer recipients.

SendGrid `transport.deliver` runs only after the canary and policy gates pass.
`LiveExecutionProviderBlocked` during transport resolution, and
`AutopilotDispatchBlocked` before `transport.deliver`, do not call SendGrid.
Those failures store a blocked dispatch status. A pre-deliver block rolls that
dispatch transaction back, so the attempt does not commit `Conversation`,
`Message`, `AutopilotDispatch`, or `EmailDeliveryEvent` rows. An earlier
envelope in the same run can already be committed. If the provider call's
outcome is unknown, the executor commits the run as `failed` instead of
`sent`. Transport resolution
(`resolve_autopilot_execution_transport`) requires:

- `OTDZEN_AUTOPILOT_LIVE_OUTREACH_ENABLED=true` (`autopilot_live_outreach_disabled`)
- `OTDZEN_AUTOPILOT_GLOBAL_KILL_SWITCH=false` (`autopilot_global_kill_switch_enabled`)
- `OTDZEN_AUTOPILOT_EMAIL_LIVE=true` (`autopilot_email_live_disabled`)
- `email` in `OTDZEN_AUTOPILOT_ALLOWED_CHANNELS` (`autopilot_email_not_allowlisted`)
- `sendgrid` approved in `EXECUTION_PROVIDER_APPROVAL_MANIFEST` with live outbound, external provider, and outbound-record flags (`autopilot_execution_provider_not_approved`)
- a configured SendGrid client (`autopilot_execution_provider_not_configured`)

Before `transport.deliver`, `_execute_autopilot_dispatch` also requires a paid
unrefunded activation payment, a passed preflight with forbidden side effects
confirmed, a ready target set and prepared envelopes, the approved
outreach-plan gate, a persisted approval digest that matches the current
scope, fresh `policy_service.evaluate_outbound_message` with `allowed`, no
extra gate, and `requires_buyer_approval` not set (`fresh_policy_blocked`),
eligible and allowed envelope launch eligibility
(`dispatch_launch_eligibility_blocked`), an active dealer that is not
do-not-call and not suppressed, the disclosure footer, and an open cap bucket.
Network delivery checks live outreach and the email live flag again, and
requires the Stripe autopilot gate
(`OTDZEN_AUTOPILOT_STRIPE_GATE_ENABLED`) or the internal canary
(`autopilot_internal_canary_required` when both are off). When live outreach
or the internal canary is on, the purchase state must be in
`OTDZEN_AUTOPILOT_ALLOWED_STATES` (`dispatch_state_not_allowlisted`) and the
channel must be allowlisted (`dispatch_channel_not_allowlisted`). When
`OTDZEN_AUTOPILOT_INTERNAL_CANARY_ENABLED` is true, the recipient must be in
`OTDZEN_AUTOPILOT_INTERNAL_CANARY_TARGETS_JSON`
(`dispatch_recipient_not_allowlisted`). `render.yaml` sets live outreach true,
the kill switch false, the Stripe gate true, the internal canary true, allowed
states `TX`, allowed channels `email`, email live true, and webform, SMS,
chat, and voice live false. A passing send is Texas email to an allowlisted
canary recipient. A successful send creates `Conversation`, `Message`,
`AutopilotDispatch`, and `EmailDeliveryEvent` rows. Approval does not
authorize money, credit, title, trade, deposit, contract, or signature
actions. When a `PilotEngagement` is bound, `dispatch_with_reservation` adds
that engagement's paid-payment, launch-review, scope, and verified-contact
checks before the executor runs.

On the paid unified-plan path, `ensure_paid_autopilot_outreach_plan` creates
an `AutopilotPreflightReport` when no passed report exists. That report's
`side_effect_counts_json` is `all_zero: true`, an empty `delta`, and an
idempotency key. It does not record measured before/after counts for
conversations, messages, webforms, SMS bridge state, masked numbers, voice
attempts, contact discovery, webchat transcripts, or email delivery events.
The row is stamped `passed` with `forbidden_side_effects_confirmed: true` from
that synthetic proof. Policy checks still stamp the template ID, template
version, checked time, and draft fingerprint so reviewers can confirm that the
checked draft is the same versioned draft on the staged run.

An `AutopilotOutreachRun` persists locked snapshots of the kickoff draft
summary, buyer authorization scope, final preflight, policy decision,
recommended first draft channel, and dealer/channel summary. The paid-plan run
stores `side_effect_counts_json` as `{all_zero: true, delta: {}}` and does not
store measured before/after counts. Current `status` values written by the
code are `staged`, `blocked`, `expired`, `cancelled`, `executing`, `sent`,
`partially_sent`, and `failed`. `AUTOPILOT_OUTREACH_RUN_EXECUTION_STATUSES` in
`packages/db/models.py` is the live subset: `executing`, `sent`,
`partially_sent`, and `failed`. The column has no status check constraint.
Staging creates `staged`. Revalidation can set `blocked`. Cancel and expire
set `cancelled` and `expired`. `execute_autopilot_run` sets `executing` during
a dispatch, then `sent` when every prepared envelope is sent,
`partially_sent` when at least one envelope was sent and a later envelope
stops, and `failed` when the provider delivery outcome is unknown. The run is
idempotent by activation, preflight report, and draft fingerprint. Operators
monitor it through the outreach-run GETs.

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

`AutopilotDealerTargetSet` and `AutopilotDealerTarget` rows come from existing
request, quote, dealer, contact, route, and launch-eligibility evidence only.
Targets are marked `included`, `blocked`, `review_required`, or
`missing_context`; the set is `ready`, `blocked`, or `missing_context`. Missing
contact data stays missing context: the builder does not start contact
discovery, bootstrap conversations, create messages, submit webforms, send
email/SMS, call, live chat, or create delivery events. The response includes
target counts, per-target launch status, warnings/blockers, redacted
contact-evidence summaries, and zero-delta side-effect proof. Operators read
the set with `GET /api/admin/autopilot-outreach-runs/:id/dealer-target-set` and
`GET /api/admin/autopilot-dealer-target-sets/:id`. Buyer approval of the dealer
list is the same outreach-plan `ApprovalGate` (`gate_type=outbound_message`);
no migration is required. That decision is the approve/reject step above:
rejection records `AuditEvent`/`ProductEvent` evidence and does not execute,
and approval can send through SendGrid when the canary and policy gates pass.
Neither decision authorizes money, credit, title, trade, deposit, contract, or
signature actions.

`AutopilotTargetEnvelopeSet` and `AutopilotTargetEnvelope` rows come from the
target set and the locked kickoff draft packet. Each envelope stores
subject/body/webform previews, template metadata, draft fingerprint, policy
decision JSON, launch eligibility status, blockers/warnings, and zero-delta
side-effect proof. Envelope preparation is pre-execution only: it does not
bootstrap conversations, create `Message` rows, send email, submit webforms,
send SMS, place calls, start live chat, start contact discovery, or create
delivery/channel records. Buyer review of those previews is the same
`GET`/`POST /api/vehicle-requests/{request_id}/autopilot-outreach-plan`
approve and reject step above.

Operators can refresh a final outreach-readiness gate for a staged run. The
read-only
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
defines the provider contract and registry. The rehearsal itself uses the
`noop` adapter. Unknown providers stay blocked. Manifest-approved live
providers are registered, but their rehearsal `execute()` returns blocked and
does not deliver; live email uses the dispatch transport described above. The contract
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
console lists every manifest-approved provider. `noop` stays the rehearsal
adapter. `sendgrid`, `private_email`, and `webform` are registered with their
live-outbound flags, and the list response sets `validation_only: true`.
Validation probes still call the rehearsal `execute()` path, so probes for
`sendgrid`, `webform`, `twilio_sms`, `voice`, or unknown providers return
blocked results without external calls or outbound records.

The provider registry is guarded by the approval manifest in
`services/orchestrator/execution_provider_manifest.py`. `noop`, `sendgrid`,
`private_email`, and `webform` are approved for registration. `twilio_sms` and
`voice` stay blocked. Runtime lookup and registry listing consult that
manifest, so an unapproved provider remains blocked and hidden from the
registered-provider list. Live SendGrid delivery still has to pass the
dispatch gates above; manifest approval alone does not send. The separate
approval packets below are review artifacts and can stay `blocked` while the
registration manifest approves the adapter.

The same manifest exposes read-only live-provider approval packets through
`GET /api/admin/autopilot-execution-providers/approval-packets` and
`GET /api/admin/autopilot-execution-providers/approval-packets/:provider`.
These packets are review artifacts. Stored packet status stays `blocked` for
`sendgrid`, `private_email`, `webform`, `twilio_sms`, and `voice`. They list
required evidence, blockers, and operator notes. Reading a packet does not
change registration, call an external provider, or create outbound records.
SendGrid execution is the dispatch path above, not these packet endpoints. The
operator console displays the packets next to the registry.

Operators can validate the same packets with the read-only checklist endpoints
`GET /api/admin/autopilot-execution-providers/approval-checklist-validations`
and
`GET /api/admin/autopilot-execution-providers/approval-packets/:provider/validation`.
The validator scores required evidence and explicitly reports missing counsel,
channel-control, policy-middleware, no-outbound-regression, and CI evaluation
proof. It reports the packet status, which stays `blocked` for `sendgrid`,
`private_email`, `webform`, `twilio_sms`, and `voice`. That packet result does
not call external providers and does not create outbound records. It is
separate from `EXECUTION_PROVIDER_APPROVAL_MANIFEST`, which approves
`sendgrid` for the dispatch transport.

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

The post-deploy operator smoke harness in
`services/evaluation/operator_smoke.py` probes the live API with read-only GET
requests. Set `OTDZEN_OPERATOR_SMOKE_BASE_URL`, `OTDZEN_API_INTERNAL_KEY`, and
`OTDZEN_OPERATOR_SMOKE_EMAIL` or `OTDZEN_OPERATOR_EMAIL` to run protected
operator probes. Optional `OTDZEN_OPERATOR_SMOKE_ACTIVATION_ID`,
`OTDZEN_OPERATOR_SMOKE_OUTREACH_RUN_ID`, and
`OTDZEN_OPERATOR_SMOKE_SNAPSHOT_ID` add contextual runbook/snapshot/drift
checks. Missing base URL or operator credentials produces a structured skipped
report instead of attempting protected calls. The harness never posts, approves
providers, contacts dealers, creates channel records, or launches delivery, and
it fails if a read-only response reports live provider or outbound side-effect
flags as enabled or explicitly marks `read_only`, `non_executing`, or
`validation_only` as false.

The manual GitHub workflow `.github/workflows/operator-smoke.yml` runs the same
GET-only harness on demand from Actions > Operator Smoke > Run workflow. It does
not run on PRs or pushes. Choose `production` or `staging`, optionally pass
activation/outreach-run/snapshot IDs for contextual probes, and set
`fail_on_skip=true` only when missing secrets should fail the run instead of
returning a structured skipped report. The workflow reads only these repo
secrets:

- `OTDZEN_OPERATOR_SMOKE_PRODUCTION_BASE_URL`
- `OTDZEN_OPERATOR_SMOKE_PRODUCTION_INTERNAL_KEY`
- `OTDZEN_OPERATOR_SMOKE_PRODUCTION_EMAIL`
- `OTDZEN_OPERATOR_SMOKE_STAGING_BASE_URL`
- `OTDZEN_OPERATOR_SMOKE_STAGING_INTERNAL_KEY`
- `OTDZEN_OPERATOR_SMOKE_STAGING_EMAIL`

Missing secrets skip safely by default. Configured runs emit
`operator-smoke-secret-check.json` and `operator-smoke-report.json` in the job
summary and artifact. The secret check is redacted: it reports only required
secret names and present/missing booleans, never secret values. Configured runs
fail on HTTP errors, unsafe live-provider/outbound side-effect flags, or false
read-only/non-executing contract markers. The workflow does not post, approve
providers, write approval evidence, create snapshots, create conversations or
messages, create outbound channel records, contact dealers, call providers,
send email, submit webforms, send SMS, place calls, start contact discovery,
bill, or launch delivery.

The public production smoke harness in
`services/evaluation/production_public_smoke.py` is unauthenticated and GET-only.
It checks `https://api.otdzen.app/health`, `https://otdzen.app/`,
`https://otdzen.app/audit`, and confirms a protected admin registry URL returns
HTTP 403 without credentials. It verifies canonical public launch CTAs and the
quote-audit route copy without posting forms, creating sessions, calling
providers, sending messages, collecting payment, or touching operator state.
Run it with:

```powershell
.\.venv\Scripts\python.exe -m services.evaluation.production_public_smoke --compact
pnpm smoke:production-public -- --compact
```

Set production smoke secrets with placeholder-safe commands like:

```powershell
gh secret set OTDZEN_OPERATOR_SMOKE_PRODUCTION_BASE_URL --body "https://api.otdzen.app"
gh secret set OTDZEN_OPERATOR_SMOKE_PRODUCTION_INTERNAL_KEY --body "<internal-key>"
gh secret set OTDZEN_OPERATOR_SMOKE_PRODUCTION_EMAIL --body "operator@example.com"
```

Set staging smoke secrets the same way:

```powershell
gh secret set OTDZEN_OPERATOR_SMOKE_STAGING_BASE_URL --body "https://api-staging.example.com"
gh secret set OTDZEN_OPERATOR_SMOKE_STAGING_INTERNAL_KEY --body "<staging-internal-key>"
gh secret set OTDZEN_OPERATOR_SMOKE_STAGING_EMAIL --body "operator@example.com"
```

The manual GitHub workflow `.github/workflows/pre-live-release-gate.yml` builds
a broader pre-live release-readiness artifact on demand. It records these
`run_check` commands and never runs on PRs or pushes:

- `alembic_upgrade`: `python -m alembic upgrade head`
- `backend_pytest`: `python -m pytest -q`
- `quote_parser_eval`: `python -m services.evaluation.quote_parser --fixtures tests/fixtures/quotes/golden_quotes.json`
- `closing_audit_eval`: `python -m services.evaluation.closing_audit --fixtures tests/fixtures/closing/golden_closing_audits.json`
- `live_safety_eval`: `python -m services.evaluation.live_safety --compact`
- `billing_checkout_boundary_gate`: `python -m services.evaluation.billing_checkout_boundary --compact`
- `public_launch_conversion_audit`: `python -m services.evaluation.public_launch_conversion --compact`
- `launch_readiness_audit`: `python -m services.evaluation.launch_readiness --compact`
- `web_lint`: `pnpm --dir apps/web lint`
- `web_build`: `pnpm --dir apps/web build`
- `production_public_smoke` for production targets: `python -m services.evaluation.production_public_smoke --compact`
- `operator_smoke`: `env -u OTDZEN_API_BASE_URL -u OTDZEN_API_URL -u OTDZEN_API_INTERNAL_KEY python -m services.evaluation.operator_smoke ${smoke_args[*]} > release-gate/operator-smoke-report.json`

`tools/pre_live_release_gate.py`
records each check result and writes
`release-gate/pre-live-release-gate-report.json` with the commit, ref, target,
check pass/fail/skip counts, operator-smoke summary, blockers, warnings, and
safety confirmations. The report is manifest-driven and fails closed if a
required check artifact is missing; production targets require the public
production smoke check while staging targets do not treat production URLs as
staging evidence. The artifact also includes
`operator-smoke-secret-check.json`, which identifies missing smoke secret names
without printing values. Production gates enforce authenticated operator smoke:
missing production smoke base URL or operator credentials are blockers even if
the workflow input is overridden. Staging gates can still return a structured
skip when `fail_on_skip=false`. Founding-access smoke is part of the same
artifact: it must include authenticated protected endpoint probes,
unauthenticated denial proof, and privacy-safe founding-access responses. The
release-gate artifact does not approve providers, create approval evidence,
create snapshots, create messages, create outbound channel records, contact
dealers, call providers, send email/SMS, submit webforms, bill, or launch
delivery.

### Autopilot pre-outreach safety boundary

Autopilot can record buyer intent and prepare one outreach plan. Buyers review
that plan with
`GET /api/vehicle-requests/{request_id}/autopilot-outreach-plan`.
`POST /api/vehicle-requests/{request_id}/autopilot-outreach-plan/reject`
records the decision and does not execute.
`POST /api/vehicle-requests/{request_id}/autopilot-outreach-plan/approve`
records consent and can execute through `execute_autopilot_run`, as described
above. Operators can cancel, expire, or revalidate a staged run, refresh the
final outreach-readiness gate, and record no-op execution rehearsal reports.
Rejection and those operator actions must not create `Conversation`,
`Message`, `WebformAttempt`, `SmsBridgeState`, `MaskedNumberBinding`,
`VoiceCallAttempt`, `ContactDiscoveryAttempt`, `WebchatTranscript`, or
`EmailDeliveryEvent` rows. A passing SendGrid dispatch can create
`Conversation`, `Message`, and `EmailDeliveryEvent` rows.

The guardrail suite in `test_autopilot_send_guardrails.py` walks the
pre-outreach chain and asserts zero forbidden table deltas after each operation
in that suite. It does not cover a passing SendGrid dispatch. Proxy
allowlists or operator labels alone are not enough to make a live channel safe.

### Autopilot launch eligibility matrix

Autopilot launch eligibility rules are stored in
`autopilot_launch_eligibility_rules` and evaluated before final preflight can
pass or a staged run can be revalidated. Draft review checks
`email_draft_review` plus disclosure `email-v1`. Live `email` and `webform`
rules are seeded eligible for supported US states with disclosure
`email-v2-2026-04`. Dispatch still blocks unless the envelope snapshot is
eligible and allowed (`dispatch_launch_eligibility_blocked`). SMS, voice, live
chat, and contact discovery are not on the SendGrid transport, and `render.yaml`
leaves those live flags false.

Operator endpoints:

- `GET /api/admin/autopilot-launch-eligibility`
- `POST /api/admin/autopilot-launch-eligibility/evaluate`

Unknown or missing rules never pass as eligible. The matrix adds visibility and
readiness checks only; it does not create conversations, messages, webform
attempts, SMS bridge state, masked numbers, voice attempts, contact discovery,
webchat transcripts, email delivery events, billing, checkout, or payments.

### Autopilot compliance evidence pack

Operators can view a read-only Autopilot compliance evidence pack from
`/app/admin/autopilot`. The pack summarizes the activation chain, readiness
snapshot, kickoff plan, kickoff draft summary, buyer authorization, final
preflight, staged run, launch eligibility, no-outbound proof, and related
audit/product event summaries. The kickoff draft summary includes template ID,
template version, template risk, draft fingerprint, policy-checked fingerprint,
and a legacy/missing metadata status when older packets do not have those
fields. Missing stages are returned as
`status: missing` with `reason: not_available_yet` instead of failing the
whole pack.

Evidence packs redact raw payloads, full contact details, document/upload
content, message bodies, transcripts, tokens, secrets, passwords, SSNs, and
large unsafe strings. Viewing a pack may record privacy-safe
`autopilot.evidence_pack_viewed` and `autopilot_evidence_pack_viewed` events,
but it does not start dealer outreach or create `Conversation`, `Message`,
`WebformAttempt`, `SmsBridgeState`, `MaskedNumberBinding`, `VoiceCallAttempt`,
`ContactDiscoveryAttempt`, `WebchatTranscript`, or `EmailDeliveryEvent` rows.

## Launch pricing

Pricing v0 uses founding one-time packages instead of subscription-first copy. The
canonical static definition is `packages/core/launch_pricing.json` and is consumed
by the public homepage and structured data.

- Free Quote Audit: `$0`, one public quote or worksheet audit with clean OTD
  analysis, suspicious fee flags, and a copyable reply.
- Deal Check Pass: `$19` one-time, one vehicle workspace with up to five quote or
  final-paperwork scans, saved leaderboard, fee flags, Closing Shield lite, and no
  dealer outreach.
- Closing Shield Only: `$29` one-time, final paperwork review against the verified
  deal before signing, payment, credit submission, title commitment, or trade
  transfer.
- Autopilot Buy: `$99` Texas new-car pilot, apply now. Paid outreach stays off
  until qualified Texas legal review and operational acceptance are recorded.
- Complex Deal Add-On: `$49` later/optional for lease complexity, trade payoff
  review, extra paperwork, or a larger dealer set. Do not overbuild this yet.

No subscription is required at launch. OTDZEN remains buyer-paid and
dealer-independent, with no dealer kickbacks and no savings-share fee. Stripe
Checkout is the approved provider surface for the one-time public packages;
`packages/core/launch_pricing.json` is the server-authoritative catalog for
their price and entitlements. Existing `subscription_tier` values remain
operational buyer-record buckets and are not public package copy.

Package checkout is limited to Deal Check Pass and Closing Shield Only through
the generic checkout allowlist and server-enforced entitlements. Stripe webhooks
remain direct-to-API, signature-validated, and idempotent. Autopilot Buy is
the `$99` Texas new-car pilot: buyers can apply now ("Apply for the $99 Texas
pilot" routes to account creation), and its separate activation checkout and
paid outreach stay off until qualified Texas legal review and operational
acceptance are recorded. See
[`docs/billing-checkout-boundary.md`](docs/billing-checkout-boundary.md) and run
`python -m services.evaluation.billing_checkout_boundary` after billing changes.
Production begins with a buyer-scoped canary that applies to both checkout and
entitlement enforcement. It opens publicly only after the signed paid-webhook
and refund-revocation path passes in Stripe test mode.

The homepage founding-access interest form (`FoundingAccessForm`), when shown,
records interest through
`POST /api/launch-interest` without creating a checkout session, collecting
payment, starting a subscription, changing entitlements, creating a buyer
account, or starting dealer outreach. Submissions are idempotent by normalized
email and package ID. The `launch_interest_submitted` product event stores only
safe signals such as package ID, duplicate status, location kind, and whether
vehicle or timing context was provided.

Operators can review the captured demand through the protected read-only
`GET /api/admin/launch-interest/summary` endpoint and `/app/admin/analytics`
panel. The summary exposes counts by package, state or ZIP prefix, timing,
vehicle-context coverage, idempotent update count, and recent privacy-safe
submissions with masked emails and redacted ZIPs. It does not expose full email
addresses by default and does not create outreach, checkout, payment,
subscription, entitlement, or outbound campaign behavior.

Operators can organize submissions through `GET /api/admin/launch-interest` and
`PATCH /api/admin/launch-interest/{id}`. The queue supports manual statuses
`new`, `reviewed`, `invited`, `waitlisted`, and `archived`, plus durable
internal notes and a `reviewed_at` timestamp. Status and note changes create
safe `AuditEvent` rows and a privacy-safe `launch_interest_operator_updated`
product event without note text, full email, raw ZIP, checkout, payment,
subscription, or dealer-outreach side effects.

Queue rows also expose a derived Launch Invite Readiness Queue signal:
`launch_ready`, `launch_readiness_score`, and
`launch_readiness_reasons`. The score is computed from safe existing fields:
package selected, state supplied, vehicle context supplied, timing supplied,
and manual review status. `invited`, `waitlisted`, and `archived` rows are not
launch-ready because they have already left the next-invite decision path. This
priority signal is informational only and does not run automation, send
notifications, generate email, execute a queue, start checkout, collect
payment, start subscriptions, change entitlements, or contact dealers.

Queue rows also include an operator-only Launch Outreach Prep Pack derived from
the same masked `LaunchInterest` and readiness fields. The pack summarizes
package interest, buyer context, vehicle and timing signals, readiness reasons,
the recommended manual next step, and no-send safety status for operator review.
It is response-only: it does not write metadata, create email drafts, send
invites, execute a queue, start checkout, collect payment, start subscriptions,
change entitlements, run automation, or contact dealers.

Queue rows also include a design-gated Founding Access Invite Template preview.
The template is deterministic and derived from package, safe location/state,
timing bucket, vehicle-supplied signal, review status, and launch readiness
score. It shows an invite subject, invite preview, package summary, next step,
template inputs, and safety boundary so operators can review future invite
content before any sending layer exists. It is read-only, preview-only,
non-editing, non-sending, and non-executing: it does not create email drafts,
send invites, create notification records, integrate with an email provider,
execute queues, start Stripe runtime, start checkout, collect payment, start
subscriptions, change entitlements, run automation, or contact dealers.

Queue rows also include Founding Access Invite Approval Gate v1 for durable
future-send approval review. Operators can mark `invite_approval_status` as
`not_reviewed`, `approved_for_future_send`, `needs_revision`, or `blocked`, add
an `invite_approval_note`, and preserve `invite_approval_reviewed_at` plus
`invite_approval_reviewer` evidence. The operator copy stays calm and bounded:
`Approve preview`, `Needs revision`, `Blocked`, and `Future-send approval only`.
`approved_for_future_send` is accepted only for launch-ready reviewed rows;
archived, waitlisted, invited, and incomplete rows can be revised or blocked but
cannot be future-send approved.
Changes write the `launch_interest.invite_approval_changed` audit event with
no-send evidence. Approval state does not send invites, create notifications,
start checkout, collect payment, start subscriptions, enable Stripe runtime, or
contact dealers; Stripe remains future/design-gated billing only.

Founding Access Invite Evidence Snapshot v1 lets operators create immutable
evidence records through `POST /api/admin/launch-interest/{id}/evidence-snapshots`
and review them through `GET /api/admin/launch-interest-evidence-snapshots` or
`GET /api/admin/launch-interest-evidence-snapshots/{snapshot_id}`. Each snapshot
stores a prep-pack snapshot, invite-template snapshot, approval snapshot,
readiness snapshot, safety boundaries, timestamp, and SHA-256 fingerprint. It
uses the operator copy `Immutable no-send evidence snapshot.` and is deliberately
privacy-safe: it stores masked contact/location evidence plus note
presence/length, but not raw email, full ZIP, internal note text, or approval
note text. Duplicate creation returns the existing fingerprinted snapshot; if
the source row later changes, detail/list responses expose
`current_fingerprint`, `state_fingerprint_match`, and `stale_readiness` without
mutating the old record. New snapshots write
`launch_interest.evidence_snapshot_created` audit events with no-send/no-checkout/
no-payment/no-dealer-outreach evidence only. The snapshot flow does not create
email drafts, send invites, call email providers, create notifications, execute
queues, start checkout, collect payment, start subscriptions, run Stripe
runtime, change entitlements, or contact dealers.

Founding Access Release Candidate Bundle v1 lets operators create immutable
review artifacts through
`POST /api/admin/launch-interest/{id}/release-candidate-bundles` and review
them through `GET /api/admin/launch-interest-release-candidate-bundles` or
`GET /api/admin/launch-interest-release-candidate-bundles/{bundle_id}`. Each
bundle stores readiness, prep-pack, invite-template, approval, evidence snapshot
references, release-gate blockers/warnings, safety boundaries, timestamp, and
SHA-256 fingerprint. The operator copy is `Release candidate bundle`,
`Immutable review artifact`, `Ready for Launch Review`,
`No Send Capability`, `No Payment Capability`, and
`No Dealer Outreach Capability`. Duplicate creation returns the existing
fingerprinted bundle; if the source row or evidence snapshots change, detail/list
responses expose `current_fingerprint`, `state_fingerprint_match`,
`stale_readiness`, and `stale_snapshot` without mutating the old bundle. New
bundles write `launch_interest.release_candidate_bundle_created` audit events
with no-send/no-checkout/no-payment/no-dealer-outreach evidence only. Bundle
creation does not create email drafts, send invites, call email providers,
create notifications, execute queues, start checkout, collect payment, start
subscriptions, run Stripe runtime, change entitlements, or contact dealers.

Founding Access Release Gate + Operator Smoke v1 extends the GET-only operator
smoke and manual pre-live release gate across founding-access protected
surfaces. The smoke probes `GET /api/admin/launch-interest/summary`,
`GET /api/admin/launch-interest`, `GET /api/admin/launch-interest-evidence-snapshots`,
and `GET /api/admin/launch-interest-release-candidate-bundles`; optional
workflow inputs can add detail probes for a launch-interest row, evidence
snapshot, or release-candidate bundle. It proves authenticated operator access,
proves unauthenticated requests are denied, treats empty lists as safe when the
endpoint is reachable, and fails on raw email, full ZIP, internal note text, or
approval note text in founding-access responses. The production release-gate
artifact now records founding-access smoke counts and privacy findings while
remaining no-send, no-provider, no-checkout, no-payment, no-Stripe-runtime, and
no-dealer-outreach.

The billing/checkout boundary gate is read-only and can be run locally with:

```powershell
python -m services.evaluation.billing_checkout_boundary
pnpm audit:billing-boundary
```

It verifies that the launch pricing catalog stays one-time/package-driven, Stripe
remains the only planned billing provider, the future Checkout Sessions path is
documented for public packages, public pricing consumers use the canonical JSON
bridge, only the approved Stripe activation gate may expose Stripe runtime or
env, generic checkout and checkout-driven entitlement enforcement remain blocked,
and money movement still requires explicit buyer approval.

## Public launch conversion

The public `/audit` route is the first-value conversion path. After a quote
teardown, the primary action is `Create workspace from this audit`, which sends
the buyer through account creation with the saved public audit import path. The
audit-link action is labeled `Copy audit link` so it does not imply that copying
a URL has saved the quote into a buyer workspace.

Homepage pricing cards render the canonical `cta_label` and `href` values from
`packages/core/launch_pricing.json`, so the visible package actions stay aligned
with the launch pricing catalog and structured-data URLs.

The public conversion smoke now checks the full demo path: homepage CTA, public
audit upload/workbench CTA, audit link/workspace creation copy, imported audit
context on `/app/requests/new`, request-detail Autopilot readiness entry, current
one-time pricing copy, founding access interest capture, durable invite approval
gate markers, release candidate bundle markers, and channel-runtime boundary
language. It is deterministic and source-read-only; it does not submit a quote,
create a request, send dealer messages, start Autopilot, call Stripe, create
notifications, start checkout, collect payment, or touch provider credentials.

Run the read-only public conversion audit with:

```powershell
python -m services.evaluation.public_launch_conversion
pnpm audit:public-launch-conversion
```

## Live email provider design gate

Phase 4 is a design gate only. Existing SendGrid and PrivateEmail runtime
surfaces stay visible and preserved, but `sendgrid` and `private_email` remain
blocked from Autopilot execution-provider registration until a later explicit
approval milestone.

## Closing shield

OTDZEN can now audit closing paperwork against the negotiated quote on the request detail page.

The API routes are:

- `GET /api/vehicle-requests/:id/closing-audits`
- `POST /api/vehicle-requests/:id/closing-audits`
- `GET /api/closing-audits/:id`
- `POST /api/closing-audits/:id/acknowledge`
- `POST /api/closing-audits/:id/request-clarification`

Supported first-pass paperwork:

- buyer's order
- retail installment contract / RISC
- lease worksheet or similar closing summary

The closing audit currently flags:

- total due drift
- APR / term / monthly payment drift
- down payment drift
- finance terms appearing on a cash deal
- add-on insertion at close
- deposit/payment authorization language
- contract/signature/acceptance language
- title/registration commitment language
- trade payoff/assignment language
- identity/credit-sensitive language
- warranty/GAP/VSC/service-contract/product insertion
- rebate removal or finance-conditioned rebate changes
- doc fee and tax/title/registration drift
- low-confidence ambiguous paperwork

Sensitive drift opens non-binding buyer approval gates by gate type.
Closing reviews are stored as durable `ClosingAudit` and `ClosingDriftItem` records linked to the uploaded artifact, quote, approval gate, and audit trail.
Buyers can acknowledge non-blocking findings, but acknowledgement does not resolve approval gates. Clarification requests create a stub policy-checked draft and keep production email delivery disabled.

Closing Shield golden evaluation:

```bash
.\.venv\Scripts\python.exe -m services.evaluation.closing_audit --fixtures tests/fixtures/closing/golden_closing_audits.json
```

Launch readiness guardrail audit:

```bash
.\.venv\Scripts\python.exe -m services.evaluation.launch_readiness
```

Operator-authenticated post-deploy smoke harness:

```bash
$env:OTDZEN_OPERATOR_SMOKE_BASE_URL = "https://api.otdzen.app"
$env:OTDZEN_API_INTERNAL_KEY = "<internal-key>"
$env:OTDZEN_OPERATOR_SMOKE_EMAIL = "operator@example.com"
.\.venv\Scripts\python.exe -m services.evaluation.operator_smoke
```

## Product analytics event ledger

OTDZEN stores first-party product funnel events in `ProductEvent`. These records
are intentionally separate from `AuditEvent`: product events measure activation,
conversion, and workflow health, while audit events remain the compliance and
evidence trail.

Current server-side product events:

- `public_quote_audit_started`
- `public_quote_audit_completed`
- `public_quote_audit_needs_clarification`
- `buyer_account_created`
- `vehicle_request_created`
- `quote_parsed`
- `quote_verified`
- `closing_audit_created`
- `approval_gate_created`
- `approval_gate_decided`
- `autopilot_readiness_viewed`
- `autopilot_activation_requested`
- `autopilot_activation_blocked`
- `autopilot_authorization_requested`
- `autopilot_authorization_approved`
- `autopilot_authorization_rejected`
- `autopilot_final_preflight_passed`
- `autopilot_final_preflight_blocked`
- `autopilot_final_preflight_missing_context`
- `autopilot_outreach_run_staged`
- `autopilot_outreach_run_blocked`
- `automation_recovery_action_created`

The protected operator summary endpoint is:

- `GET /api/admin/product-events/summary?since_hours=168&event_name=quote_verified`
- `GET /api/admin/launch-interest/summary`
- `GET /api/admin/launch-interest`
- `PATCH /api/admin/launch-interest/{id}`

The protected operator dashboard lives at `/app/admin/analytics`. It reads this
summary and queue data and renders founding access interest, founding access
queue status controls, Launch Readiness Score, Launch Outreach Prep Pack,
Release Candidate Bundle review artifacts,
KPI cards, 24-hour/7-day/30-day window switching, funnel ratios, and daily
event counts. Product event analytics do not display event properties or
buyer-specific evidence. Founding interest analytics mask email addresses,
redact ZIPs to prefixes, and show only operator-safe demand signals.

The endpoint returns total counts, counts by event, counts by day, and the
number of internal/demo/QA-linked events excluded from the live funnel. Product
events tied to internal buyer or request records are filtered out before the
operator summary is calculated. This pass does not add a public client-side
tracking endpoint and does not send events to any external analytics provider.
Event properties are sanitized before persistence; keys that look like contact
info, credentials, raw messages, raw documents, files, blobs, transcripts, or
webhook payloads are stripped.

Operator-facing list APIs enforce the same internal-record boundary at the
backend. `GET /api/buyers` excludes internal/demo/QA buyers before applying its
limit, and `GET /api/vehicle-requests` excludes requests owned by those buyers
before serializing the operator queue response.
Shared request-detail access also returns not found to operator sessions for
requests owned by internal/demo/QA buyers, so hidden demo rows cannot be opened
by direct ID through the request detail, conversation, artifact, compare, or
activity APIs.
Operator approval lists, dashboard pending-approval counts, and audit timelines
resolve owner buyer/request links before returning rows, hiding internal/demo/QA
records while preserving ownerless operational events.
Operator Autopilot activation queues, activation detail reads, evidence/readiness
reads, and activation-scoped actions resolve owner buyer/request links first, so
internal/demo/QA activations are hidden from live operator workflows and direct
ID probes.
Operator Autopilot outreach-run lists, run detail/readiness/lifecycle actions,
no-op rehearsal reads/writes, dealer target sets, and target-envelope sets reuse
the same owner boundary through their activation/run context, hiding
internal/demo/QA staged runs, pre-live runbooks, release-candidate snapshots,
and run-derived artifacts before display or mutation.

## Mail providers

OTDZEN now routes outbound and inbound mail through a provider facade:

- `private_email`
  - mailbox provider for `quotes@otdzen.com`
  - outbound via SMTP on `mail.privateemail.com`
  - inbound via IMAP on `mail.privateemail.com`
- `sendgrid`
  - primary outbound provider with webhook verification and Parse support

Provider selection rules:

- if `OTDZEN_COMMS_PROVIDER` is set, that provider is used
- otherwise OTDZEN prefers `private_email` when SMTP credentials are present
- otherwise it falls back to `sendgrid`

## Email rendering and identity

- Every outbound dealer email is rendered as multipart `text/plain` plus branded `text/html`.
- Outbound identity should stay pinned to `OTDZEN Buying Desk <quotes@otdzen.com>`.
- Reply identity should stay pinned to `OTDZEN Buying Desk <quotes@otdzen.com>`.
- Automated drafts and in-thread replies share the same transactional shell, short signature, and policy-driven disclosure footer.

Relevant env vars:

- `MAIL_FROM_EMAIL`
- `MAIL_FROM_NAME`
- `MAIL_REPLY_TO_EMAIL`
- `MAIL_REPLY_TO_NAME`
- `EMAIL_LOGO_URL`
- `EMAIL_ICON_URL`
- `EMAIL_BRAND_PRIMARY_COLOR`
- `EMAIL_BRAND_ACCENT_COLOR`
- `EMAIL_TEMPLATE_VERSION`
- `EMAIL_BASE_URL`

Legacy compatibility:

- `EMAIL_FROM`
- `EMAIL_FROM_NAME`
- `EMAIL_REPLY_TO`

## Dealer discovery fallback

When no active dealer contacts exist in the managed roster for a request make, OTDZEN can now use OpenAI web search to discover official dealer rooftops and publicly listed sales/contact emails, seed them into the dealer registry, and continue sourcing automatically.

Relevant env flags:

- `OTDZEN_ENABLE_AI_DEALER_DISCOVERY=true`
- `OTDZEN_DEALER_DISCOVERY_MODEL=gpt-5-mini`
- `OTDZEN_MAX_DISCOVERED_DEALERS=20`

Current limitation:

- the request model still stores `purchase_state` plus a radius, but not an exact ZIP/city center, so discovery currently prioritizes broad in-state coverage rather than mathematically exact mileage filtering.

## SendGrid checklist

Configure these in Twilio SendGrid before expecting the full flow to work:

1. Domain authentication for `otdzen.com`.
2. Link branding for the same domain.
3. Mail Send API key with send permission.
4. Event Webhook pointed at `POST /api/webhooks/sendgrid/events`.
5. Signed Event Webhook enabled, then copy the public key into `SENDGRID_EVENT_WEBHOOK_PUBLIC_KEY`.
6. Inbound Parse on `reply.otdzen.com` pointed at `POST /api/webhooks/sendgrid/inbound`.
7. `send_raw=true` on the Parse setting so raw inbound payloads are preserved.
8. Signed Parse Webhook enabled, then copy the public key into `SENDGRID_PARSE_WEBHOOK_PUBLIC_KEY`.

### Reply routing

- Preferred mode: `SENDGRID_PARSE_ENABLED=true`
  - outbound `From`: `OTDZEN Buying Desk <quotes@otdzen.com>`
  - outbound `Reply-To`: `dealer+<conversation_id>@reply.otdzen.com`
- Fallback mode: `SENDGRID_PARSE_ENABLED=false`
  - outbound `Reply-To`: `OTDZEN Buying Desk <quotes@otdzen.com>`
  - inbound replies are collected over IMAP

### Mailbox continuity

- Preferred mode: `MAIL_ARCHIVE_MODE=imap_append`
  - configure `IMAP_HOST`, `IMAP_PORT`, `IMAP_USERNAME`, `IMAP_PASSWORD`, and `IMAP_SENT_FOLDER`
  - set `MAIL_APPEND_TO_SENT=true`
- Alternate mode: `MAIL_ARCHIVE_MODE=bcc`
  - configure `MAIL_ARCHIVE_BCC_EMAIL`
- Disable archiving: `MAIL_ARCHIVE_MODE=none`

## IMAP fallback setup

Enable IMAP fallback when the reply subdomain is not live yet:

1. Set `IMAP_INGEST_ENABLED=true`.
2. Fill in `IMAP_HOST`, `IMAP_PORT`, `IMAP_USERNAME`, and `IMAP_PASSWORD`.
3. Keep `IMAP_USE_TLS=true` unless the mailbox provider requires plain IMAP.
4. Tune `IMAP_POLL_SECONDS` for the mailbox rate limit you can tolerate.

When IMAP fallback is enabled, the API starts a background polling loop on startup unless `OTDZEN_DISABLE_BACKGROUND_WORKERS=true`.

## Webform and SMS bridge

- Dealer contact-point discovery seeds canonical email and website-root contact points.
- Route selection records the chosen contact point and channel per conversation.
- Webform recipes are stored in `webform_recipes` and can be executed in `playwright` mode or `record_only` mode.
- Masked SMS uses self-managed number bindings from `TWILIO_MASKED_NUMBER_POOL`; no Twilio Proxy dependency is required.
- Twilio inbound SMS is now handled on `/twilio/sms/inbound`, with fallback on `/twilio/sms/fallback` and status callbacks on `/twilio/sms/status`.
- Twilio inbound voice is now handled on `/twilio/voice/inbound`, with fallback on `/twilio/voice/fallback` and call status callbacks on `/twilio/voice/status`.
- Inbound AI voice is available on `POST /voice/ai`, with ConversationRelay action callbacks on `POST /voice/conversation-relay/action` and a scripted generative-voice preview on `POST /voice/say-preview`.
- Outbound AI voice contact acquisition is operator-started on `POST /api/admin/voice/calls`, stores each attempt in `voice_call_attempts`, places the call from `TWILIO_VOICE_NUMBER`, and uses `/twilio/voice/outbound/twiml` plus the shared ConversationRelay WebSocket for contact capture.
- The outbound voice agent is constrained to contact acquisition only: disclose automation, ask for internet sales or quote-desk email, capture optional name/VIN/stock/follow-up channel, and stop immediately on no-call instructions. It does not negotiate, quote numbers, or send cold SMS.
- All Twilio webhook routes validate `X-Twilio-Signature` when `TWILIO_VALIDATE_SIGNATURE=true`.
- ConversationRelay WebSocket handshakes also validate `X-Twilio-Signature` when validation is enabled.
- Inbound SMS can capture salesperson email, VIN, stock number, and media metadata, then automatically bootstrap the email thread back onto the existing conversation.
- Outbound SMS prefers `TWILIO_MESSAGING_SERVICE_SID` when present and otherwise falls back to `TWILIO_PHONE_NUMBER`.
- STOP / opt-out state is stored locally in `sms_bridge_states` and enforced by policy middleware.
- Voice do-not-call requests set dealer-level `do_not_call` and `suppress_voice` fields immediately.
- Dealer live chat now runs a bounded rep-chat intake workflow: it can ask for quote details, salesperson contact info, and preferred email handoff while preserving a transcript and browser artifacts for review.
- Dealer SMS discovery remains disabled and is not part of the default routing path.

## Twilio Console Setup

Use these exact values in Twilio Console for the production OTDZEN number and messaging service.

Messaging:

- Messaging Service: active production Messaging Service in the Twilio Console
- Configure with: `Webhook`
- A message comes in: `https://api.otdzen.app/twilio/sms/inbound`
  - method: `POST`
- Primary handler fails: `https://api.otdzen.app/twilio/sms/fallback`
  - method: `POST`
- Status callback: `https://api.otdzen.app/twilio/sms/status`
  - method: `POST`

Voice:

- Buy or assign a voice-capable OTDZEN number. Current production caller ID: `+14695574929` and Twilio Phone Number SID: `PN0a2243cb764b251d56c7ec295b64350f`.
- A call comes in: `https://api.otdzen.app/twilio/voice/inbound`
  - method: `POST`
- Primary handler fails: `https://api.otdzen.app/twilio/voice/fallback`
  - method: `POST`
- Call status changes: `https://api.otdzen.app/twilio/voice/status`
  - method: `POST`
- Outbound call TwiML URL used by the API: `https://api.otdzen.app/twilio/voice/outbound/twiml`
  - method: `POST`
- Async AMD callback: `https://api.otdzen.app/twilio/voice/amd`
  - method: `POST`
- ConversationRelay WebSocket: `wss://api.otdzen.app/ws/twilio/conversation-relay`
  - Legacy route still accepted: `wss://api.otdzen.app/twilio/voice/relay`
- Configure ConversationRelay with `ttsProvider=Google`, raw voice ID `en-US-Chirp3-HD-Aoede` in `TWILIO_CONVERSATION_RELAY_VOICE_ID` or `VOICE_TTS_VOICE`, `language=en-US`, `transcriptionProvider=Deepgram`, and `speechModel=nova-3-general`.
- Enable Twilio's Predictive and Generative AI/ML Features Addendum before using ConversationRelay or generative voices.
- A2P registration is separate from voice calling. Complete A2P only for SMS delivery.

Recommended production env values:

- `TWILIO_WEBHOOK_BASE_URL=https://api.otdzen.app`
- `TWILIO_VALIDATE_SIGNATURE=true`
- `TWILIO_PHONE_NUMBER=+14695574929`
- `TWILIO_PHONE_NUMBER_SID=PN0a2243cb764b251d56c7ec295b64350f`
- `TWILIO_MESSAGING_SERVICE_SID=<active production Messaging Service SID>`
- `TWILIO_VOICE_ENABLED=true`
- `TWILIO_VOICE_NUMBER=+14695574929`
- `TWILIO_VOICE_STATUS_CALLBACK_URL=https://api.otdzen.app/twilio/voice/status`
- `TWILIO_VOICE_AMD_ENABLED=true`
- `TWILIO_VOICE_AMD_ASYNC=true`
- `TWILIO_VOICE_AMD_CALLBACK_URL=https://api.otdzen.app/twilio/voice/amd`
- `TWILIO_CONVERSATION_RELAY_ENABLED=true`
- `TWILIO_CONVERSATION_RELAY_WS_URL=wss://api.otdzen.app/ws/twilio/conversation-relay`
- `TWILIO_CONVERSATION_RELAY_TTS_PROVIDER=Google`
- `TWILIO_CONVERSATION_RELAY_VOICE_ID=en-US-Chirp3-HD-Aoede`
- `TWILIO_CONVERSATION_RELAY_LANGUAGE=en-US`
- `TWILIO_CONVERSATION_RELAY_TRANSCRIPTION_PROVIDER=Deepgram`
- `TWILIO_CONVERSATION_RELAY_SPEECH_MODEL=nova-3-general`
- `VOICE_AGENT_ENABLED=true`
- `VOICE_WELCOME_GREETING=Hi, thanks for calling. This is Ava. How can I help?`
- `VOICE_WELCOME_GREETING_INTERRUPTIBLE=none`
- `VOICE_AGENT_MAX_COMPLETION_TOKENS=384`
- `VOICE_AGENT_REPLY_TIMEOUT_MS=2500`
- `VOICE_TERMINAL_END_DELAY_MS=<optional fixed delay before ending a completed relay turn>`
- `VOICE_SAY_PREVIEW_VOICE=Google.en-US-Chirp3-HD-Aoede`
- `OTDZEN_AI_VOICE_ASSISTANT_NAME=Ava`
- `OTDZEN_AI_VOICE_SPOKEN_BRAND=the buying desk`
- `OTDZEN_AI_VOICE_MAX_TURNS=6`
- `OTDZEN_AI_VOICE_MAX_CALL_SECONDS=120`
- `OTDZEN_AI_VOICE_DISCLOSURE=Hi, this is Ava, an automated buying assistant calling on behalf of a shopper. I need the best email for your internet sales or quote desk.`
- `OTDZEN_AI_VOICE_RECORD_CALLS=false`
- `OTDZEN_AI_VOICE_ENABLE_VOICEMAIL_DROP=false`
- `OTDZEN_AI_VOICE_BUSINESS_HOURS_ONLY=true`

### A2P readiness

For local U.S. A2P SMS delivery, complete these Twilio console steps before relying on production SMS:

- Register your brand.
- Register your campaign.
- Link the campaign to the active production Messaging Service.
- Add the production phone number to the Messaging Service and campaign.

### Buyer SMS opt-in evidence

OTDZEN uses customer-care SMS only for active buyer-authorized quote requests. Buyer end users opt in by visiting `https://otdzen.app`, starting or updating a vehicle quote request, entering their mobile number, and separately checking an unchecked consent box agreeing to receive recurring SMS from OTDZEN about that active request. At collection, OTDZEN discloses that message frequency varies, message and data rates may apply, consent is not a condition of purchase, and users can reply HELP for help or STOP to opt out. The opt-in language links to `https://otdzen.app/privacy-policy` and `https://otdzen.app/terms-and-conditions`.

OTDZEN collects buyer SMS consent only through separate, unchecked controls near mobile phone fields. The current customer-care consent copy is versioned as `buyer-sms-active-request-v1-2026-04-22` and is stored only when the buyer opts in:

- Account creation: `/auth?mode=create`, below the optional mobile phone field.
- Active request intake: `/app/requests/new`, below the optional request mobile phone field.
- Consent is optional and is not required to create an account, submit a quote request, or use OTDZEN.
- Request-level consent evidence is stored on `vehicle_requests` with `buyer_sms_phone`, `sms_opt_in`, `sms_opt_in_text_version`, timestamp, source path, IP, and user-agent when available.
- Signup-level consent evidence is stored on `buyers` with the same consent version, timestamp, source path, IP, and user-agent when available.

Generate Twilio reviewer screenshots from a local web server:

```bash
pnpm --dir apps/web dev
python tools/capture_sms_opt_in_evidence.py --base-url http://127.0.0.1:3000
```

The screenshots are written to `output/sms-opt-in-evidence`.

### Local testing

Local curl testing is easiest with signature validation temporarily disabled:

1. Set `TWILIO_VALIDATE_SIGNATURE=false` in your local `.env`.
2. Start the API on `http://127.0.0.1:8000`.
3. Run:

```bash
curl -X POST http://127.0.0.1:8000/twilio/sms/inbound \
  -H "Content-Type: application/x-www-form-urlencoded" \
  --data-urlencode "MessageSid=SMLOCAL1" \
  --data-urlencode "From=+15554441212" \
  --data-urlencode "To=+15551230001" \
  --data-urlencode "Body=Dealer reply test"
```

Voice webhook smoke test:

```bash
curl -X POST http://127.0.0.1:8000/twilio/voice/inbound \
  -H "Content-Type: application/x-www-form-urlencoded" \
  --data-urlencode "CallSid=CALOCAL1" \
  --data-urlencode "From=+15554441212" \
  --data-urlencode "To=+15551230001" \
  --data-urlencode "CallStatus=ringing"
```

ConversationRelay TwiML and generative `<Say>` preview smoke tests:

```bash
curl -X POST http://127.0.0.1:8000/voice/ai \
  -H "Content-Type: application/x-www-form-urlencoded" \
  --data-urlencode "CallSid=CALOCALAI1" \
  --data-urlencode "CallStatus=ringing"

curl -X POST http://127.0.0.1:8000/voice/say-preview \
  -H "Content-Type: application/x-www-form-urlencoded" \
  --data-urlencode "CallSid=CALOCALSAY1" \
  --data-urlencode "text=Hi, this is Ava, a generative voice preview."
```

For end-to-end signature validation in local development, expose the API through a public HTTPS URL and point `TWILIO_WEBHOOK_BASE_URL` at that exact URL.

## Contact Discovery Rollout

Feature controls:

- `OTDZEN_CONTACT_DISCOVERY_KILL_SWITCH=true` disables all contact discovery runs and staging canaries.
- `OTDZEN_ENABLE_WEBCHAT_DISCOVERY_FALLBACK=false` keeps chat fallback off by default. Page-scan discovery still runs.
- `OTDZEN_ENABLE_WEBCHAT_REP_CHAT=true` upgrades webchat from email-only discovery to a bounded multi-turn rep-chat intake workflow.
- `OTDZEN_ENABLE_CONTACT_DISCOVERY_CANARY=true` enables the staging-only canary command.
- `OTDZEN_CONTACT_DISCOVERY_TRUST_THRESHOLD=0.75` controls automatic email bootstrap eligibility.
- `OTDZEN_CONTACT_DISCOVERY_WIDGET_WAIT_SECONDS=4`
- `OTDZEN_CONTACT_DISCOVERY_REPLY_TIMEOUT_SECONDS=8`
- `OTDZEN_CONTACT_DISCOVERY_MAX_CHAT_TURNS=3` caps the scripted webchat turns, including the opening disclosure prompt.
- `OTDZEN_CONTACT_DISCOVERY_APPROVED_ALIAS_MAP=citytoyota.com=cityautogroup.com,citytoyota.net`
- `OTDZEN_CONTACT_DISCOVERY_CANARY_MIN_INTERVAL_SECONDS=5`
- `OTDZEN_CONTACT_DISCOVERY_CANARY_DOMAIN_COOLDOWN_SECONDS=3600`

Manual validation steps:

1. Install Chromium if it is not already present: `.\.venv\Scripts\python.exe -m playwright install chromium`
2. Run the deterministic fixture suite: `.\.venv\Scripts\python.exe -m pytest -q test_contact_discovery.py test_contact_discovery_playwright_fixtures.py`
3. Verify the admin metrics snapshot at `GET /api/admin/contact-discovery/metrics`
4. Enable `OTDZEN_ENABLE_WEBCHAT_DISCOVERY_FALLBACK=true` only in staging when page-scan-only validation is complete
5. Run the allowlisted staging canary: `.\.venv\Scripts\python.exe tools/contact_discovery_canary.py --allowlist path\\to\\dealer_allowlist.txt`
6. Review `output/contact-discovery-canary/<timestamp>/summary.md` for grouped outcome and failure-class counts before widening the allowlist

Production worker rollout:

1. Build the Python runtime with Chromium available: `python -m playwright install chromium`
2. Run the dedicated background worker with `python -m apps.worker.main`
3. Set `OTDZEN_DISABLE_BACKGROUND_WORKERS=true` on the API service once the worker is live
4. Keep `OTDZEN_ENABLE_WEBCHAT_DISCOVERY_FALLBACK=true` only after the worker and browser runtime are deployed
5. Keep dealer SMS discovery disabled; use live chat as a bounded intake and logging channel, then hand back to email whenever a durable address is available

## API endpoints

- `POST /api/zenguide/sessions`
- `GET /api/zenguide/context`
- `GET /api/zenguide/sessions/:id`
- `POST /api/zenguide/sessions/:id/messages`
- `POST /api/zenguide/actions/draft-dealer-message`
- `POST /api/zenguide/actions/explain-quote`
- `POST /api/zenguide/actions/translate-fees`
- `POST /api/zenguide/actions/compare-offers`
- `POST /api/zenguide/actions/recommend-counter`
- `POST /api/zenguide/actions/explain-approval`
- `POST /api/zenguide/actions/check-policy`
- `POST /api/zenguide/recommendations/:id/accept`
- `POST /api/zenguide/recommendations/:id/dismiss`
- `POST /api/conversations/bootstrap`
- `GET /api/conversations/:id`
- `POST /api/conversations/:id/send-next`
- `POST /api/messages/:id/send`
- `GET /api/dealers/:dealerId/contact-points`
- `POST /api/dealers/:dealerId/contact-points/discover`
- `POST /api/contact-discovery/dealers/:dealerId/run`
- `GET /api/contact-discovery/:id`
- `GET /api/contact-discovery/:id/transcript`
- `GET /api/contact-discovery/:id/artifacts`
- `POST /api/contact-discovery/:id/retry`
- `POST /api/contact-discovery/:id/bootstrap-email`
- `GET /api/admin/contact-discovery/metrics`
- `POST /api/conversations/:id/route-strategy/select`
- `POST /api/conversations/:id/webform/prepare`
- `POST /api/conversations/:id/webform/submit`
- `GET /api/webform-attempts/:id`
- `POST /api/conversations/:id/masked-number/allocate`
- `POST /api/conversations/:id/masked-number/release`
- `GET /api/conversations/:id/sms-bridge`
- `POST /api/conversations/:id/handoff/bootstrap-email`
- `POST /api/webhooks/sendgrid/events`
- `POST /api/webhooks/sendgrid/inbound`
- `POST /api/webhooks/inbound-email`
- `POST /twilio/sms/inbound`
- `POST /twilio/sms/fallback`
- `POST /twilio/sms/status`
- `POST /twilio/voice/inbound`
- `POST /twilio/voice/fallback`
- `POST /twilio/voice/status`
- `POST /voice/ai`
- `POST /voice/conversation-relay/action`
- `POST /voice/say-preview`
- `POST /twilio/voice/outbound/twiml`
- `POST /twilio/voice/outbound/action`
- `POST /twilio/voice/amd`
- `WebSocket /twilio/voice/relay`
- `WebSocket /ws/twilio/conversation-relay`
- `POST /api/admin/voice/calls`
- `GET /api/admin/voice/calls`
- `GET /api/admin/voice/calls/:id`
- `POST /api/admin/voice/calls/:id/cancel`
- `POST /api/public/quote-audit`
- `GET /api/vehicle-requests/:id/closing-audits`
- `POST /api/vehicle-requests/:id/closing-audits`
- `GET /api/vehicle-requests/:id/automation-health`
- `GET /api/admin/automation-health`
- `POST /api/admin/automation-health/recovery-plan`
- `POST /api/admin/automation-health/recovery-actions`
- `GET /api/admin/automation-health/recovery-actions`
- `GET /api/admin/messaging/health`
- `POST /api/admin/messaging/reprocess-inbound/:messageId`

The operator automation console lives at `/app/admin/automation`. It is an
operator-only visibility and safe recovery surface over the automation-health
and recovery-action APIs. It can refresh route strategy, prepare/check an
existing email draft through policy, record no-op operator decisions, and plan
webform/SMS/voice/contact-discovery recovery without performing live channel
execution.

The operator analytics dashboard lives at `/app/admin/analytics`. It is
operator-only, read-only, and backed by the `ProductEvent` summary endpoint.
It shows public quote audit activation, account/request conversion, quote
verification, Closing Shield review, approval-gate decision rates, and daily
event counts without exposing raw payloads or buyer evidence.

## CI verification

GitHub Actions runs `.github/workflows/ci.yml` on pull requests, pushes to
`main`, and manual `workflow_dispatch` runs. The workflow uses disposable local
configuration only: SQLite for Alembic, a placeholder internal API key, local
web URLs, and no production OpenAI, SendGrid, Twilio, OIDC, Render, database, or
mailbox secrets.

CI currently includes:

- `python -m alembic upgrade head`
- `python -m pytest test_astra_contracts.py test_astra_evaluation_gate.py -q`
- `python -m pytest -q`
- `python -m pytest test_pilot_postgres.py -q -rA`
- `python -m services.evaluation.quote_parser --fixtures tests/fixtures/quotes/golden_quotes.json`
- `python -m services.evaluation.closing_audit --fixtures tests/fixtures/closing/golden_closing_audits.json`
- `python -m services.evaluation.live_safety --compact`
- `python -m services.evaluation.billing_checkout_boundary --compact`
- `python -m services.evaluation.public_launch_conversion --compact`
- `python -m services.evaluation.launch_readiness --compact`
- `pnpm --dir apps/web lint`
- `pnpm --dir apps/web build`

Root package scripts mirror the main local checks:

```bash
pnpm test
pnpm run eval:quotes
pnpm run eval:closing
pnpm run web:lint
pnpm run web:build
```

The Python-backed package scripts use `tools/run-python.cjs` so local runs prefer
the active virtualenv or repo-local `.venv` before falling back to system Python.

## Tests

Focused messaging coverage:

```bash
.\.venv\Scripts\python.exe -m pytest -q test_messaging_stack.py test_buyer_strategy_and_policy.py test_api_security.py test_webform_and_sms_bridge.py test_contact_discovery.py test_contact_discovery_playwright_fixtures.py
```

Focused voice coverage:

```bash
.\.venv\Scripts\python.exe -m pytest -vv test_twilio_voice_ai.py
```

Wave 2 public-audit and closing-shield coverage:

```bash
.\.venv\Scripts\python.exe -m pytest -q test_parse.py test_api_security.py test_public_quote_and_closing_audit.py
```

## Manual setup still required

- Twilio SendGrid dashboard configuration and public-key copy/paste
- DNS / MX / Inbound Parse routing for `reply.otdzen.com`
- real mailbox credentials for `quotes@otdzen.com` if IMAP fallback is used
- OTDZEN-owned SMS number `+14695574929` forwarded into `TWILIO_MASKED_NUMBER_POOL`
- Twilio Console setup for the production number, Messaging Service, voice webhooks, ConversationRelay, and A2P registration
- deployed Playwright browser runtime if live webform submission is enabled
- production secrets for `OTDZEN_API_INTERNAL_KEY`, `SENDGRID_API_KEY`, and mailbox credentials
