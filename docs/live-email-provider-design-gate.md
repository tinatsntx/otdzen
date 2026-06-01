# Live Email Provider Design Gate v1

## Purpose

This Phase 4 gate protects OTDZEN's existing production-oriented email runtime
while keeping future Autopilot live email execution behind a separate approval
milestone.

No provider enablement is introduced by this gate. It does not approve
Autopilot execution, and it does not approve Autopilot execution-provider
registration. It does not send production email, call SendGrid, connect to SMTP
or IMAP, create delivery records, or require live email credentials in CI.

## Current Email Runtime To Preserve

- SendGrid provider code in `services/messaging/adapter.py`.
- PrivateEmail SMTP/IMAP provider code in `services/messaging/adapter.py`.
- Stub email provider for safe no-network paths.
- Provider-agnostic `MessagingAdapter` selection.
- SendGrid Event Webhook and Inbound Parse routes.
- Legacy inbound-email route.
- Policy-before-delivery paths in `prepare_outbound_message_via_policy` and
  `send_message_via_policy`.
- IMAP polling, mark-seen, sent-folder append, archive BCC, threading headers,
  and non-PII SendGrid `custom_args`.
- Worker IMAP polling and outbound retry loops, behind their existing config
  controls.

## Autopilot Boundary

`sendgrid` and `private_email` remain governance-only providers for Autopilot.
They must stay:

- `blocked_pending_review` in the execution-provider manifest.
- absent from `REGISTERED_EXECUTION_PROVIDERS`.
- without approved live email channels.
- `live_outbound_enabled=false`.
- `external_provider_enabled=false`.
- `creates_outbound_records=false`.

Approval evidence may satisfy review checklist items, but evidence must not
change provider approval status or make either email provider executable. A
later provider implementation still needs explicit product, policy, compliance,
and deployment approval.

## Required Evidence Before Any Later Enablement

SendGrid review must include:

- counsel and compliance approval for email delivery, disclosures, retention,
  suppressions, and buyer-authorization boundaries.
- deliverability controls for domain auth, link branding, bounce handling,
  unsubscribe/suppression handling, complaints, and rollback.
- policy middleware proof before delivery.
- no-outbound regression proof for blocked validation.
- CI-backed evaluator coverage.
- draft-only fallback proof when provider configuration is absent or disabled.

PrivateEmail review must include:

- mailbox owner authorization, credential storage, revocation, and least
  privilege.
- SMTP/IMAP failure handling and archive continuity.
- inbound thread reconciliation and replay protection.
- policy middleware proof before delivery.
- no-outbound regression proof for blocked validation.
- CI-backed evaluator coverage.

## Read-Only Audit

Run the design gate with:

```powershell
python -m services.evaluation.live_email_provider_design_gate
pnpm audit:live-email-provider
```

The audit checks runtime symbols, email routes, policy-before-delivery ordering,
configuration/secret boundaries, blocked Autopilot email providers, approval
packet evidence keys, and this documentation. It must remain read-only and
non-executing.
