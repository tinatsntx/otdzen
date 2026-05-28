# OTDZEN Buyer Vertical Slice Dev Notes

## Auth expectations

Buyer API endpoints resolve the authenticated buyer through the existing OIDC/AuthIdentity path or the existing local development buyer headers. Request bodies and spoofable headers must not override an already resolved OIDC buyer. OIDC is authentication only; approval, consent, policy, quote, request, conversation, and audit state stays in OTDZEN domain tables.

## Endpoints

- `GET /api/vehicle-requests`, `POST /api/vehicle-requests`, `GET/PATCH /api/vehicle-requests/{id}`
- `POST /api/uploads`, `POST /api/quotes/parse`, `GET /api/quotes/{id}`, `POST /api/quotes/{id}/verify`
- `GET /api/vehicle-requests/{id}/leaderboard`, `GET /api/vehicle-requests/{id}/compare-table`
- `POST /api/conversations/bootstrap`, `GET /api/conversations/{id}`, `POST /api/conversations/{id}/send-next`, pause/resume endpoints
- `GET /api/vehicle-requests/{id}/approvals`, `POST /api/approvals/{id}/approve`, `POST /api/approvals/{id}/reject`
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

## Email stub

Production dealer email delivery remains disabled for the buyer vertical slice. Outbound actions create or update `Message` rows with stub/draft/blocked state and are audited. A real provider can replace the adapter later, but delivery must still pass policy middleware first.

## Policy gates

Every outbound action is evaluated by policy middleware before it can be drafted or queued. Sensitive actions remain gated by `ApprovalGate`, including credit applications, deposits/payments, title/registration commitments, trade transfer decisions, contract acceptance, identity release, unsupported savings claims, autonomous voice, and human impersonation.

Approval decisions mark gates approved/rejected and create audit events. Approval does not automatically submit credit, authorize deposits, accept contracts, transfer trades, make title/registration commitments, or create binding purchase obligations.

## Seed data

Development seed data is safe to rerun and includes multiple buyers, OIDC identities, vehicle requests, dealers, quotes, suspicious/low-confidence fee lines, conversations/messages, pending/approved/rejected approval gates, artifacts, delivery events, and audit events.

Run seed data:

```powershell
.\.venv\Scripts\python.exe seed_db.py
```
