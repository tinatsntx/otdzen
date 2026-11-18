# Minimum funnel measurement (proposed schema for Riley)

This schema implements the accepted measurement scope. Its individual field names
are proposed for Riley's review, not represented as previously individually
approved. Everything outside the lists below is excluded from the new funnel.
No vendor, new service, migration, background job or configuration is added.

## Audit event allowlist

The existing `record_product_event` path enforces the following property schema for
`public_quote_audit_started` and `public_quote_audit_completed`. Unknown keys,
nested values, wrong types and out-of-range values are dropped, not coerced.

| Field | Events | Type / allowed values |
| --- | --- | --- |
| `acquisition_source` | both | string enum: `unattributed`, `direct`, `google`, `bing`, `facebook`, `instagram`, `x`, `referral`, `other` |
| `traffic_type` | both | string enum: `public`, `internal`, `test` |
| `pasted_text_present`, `upload_present`, `vehicle_hint_present` | started only | strict boolean |
| `artifact_present`, `quoted_otd_present`, `clean_otd_present`, `useful_result` | completed only | strict boolean |
| `confidence_tier` | completed only | string enum: `low`, `medium`, `high` |
| `source_kind` | completed only | string enum: `text`, `file`, `application/pdf`, `image/png`, `image/jpeg`, `image/webp`, `text/plain`, `text/html`, `message/rfc822` |
| `suspicious_flag_count`, `missing_line_count` | completed only | strict integer, 0–100 inclusive (booleans excluded) |

The audit envelope is closed too:

- `event_name`: the two event names above.
- `actor_type`: constant `system`; `buyer_id` and `vehicle_request_id`: null.
- `anonymous_id` and `entity_id`: the same **existing**, server-generated random
  audit reference matching `pa_[A-Za-z0-9_-]{16}`, or null when invalid. These are
  existing operational correlation fields, not a new visitor identifier.
- `entity_type`: `public_audit_session`; `source`: `public_quote_audit`;
  `route`: `/api/public/quote-audit` (fixed path without query).
- `id` and `created_at`: database-generated integer and UTC timestamp.
- `properties_json`: only the event-specific properties above.

The existing growth helper classifies `utm_source` on `/audit` into the enum. It
trims/case-folds only for exact matching; the two fixed labels `x` and `twitter`
map to the single canonical `x` category. Raw domains, URLs, handles and arbitrary
strings are not aliases. An unrecognized nonempty source becomes
`other`, absent source becomes `unattributed`. `traffic_type=internal|test` marks
QA visits; everything else becomes `public`. The audit request carries only
`acquisition_source_category` and `traffic_type_category`. The server validates
enums again, defaulting invalid categories to `unattributed` / `public`.
No raw UTM, click ID, referrer, URL, sensitive query, filename, document, quote
content, email, phone or other personal field is added to analytics. Existing
unrelated product events retain their existing sanitizer; this is not a ledger
rewrite or historical data cleanup.

## First-party Deal Check buy intent

`POST /api/public/deal-check-intent` accepts a best-effort JSON event from the
existing $19 checkout buttons; it returns 204 without requiring a buyer account.
A capture-phase listener queues the beacon (or starts a keepalive fetch if the
beacon cannot be queued) before the existing checkout click handler starts its
POST. Delivery is not guaranteed, and neither a slow nor a failed beacon blocks
checkout. The checkout POST and logged-out redirect are unchanged. A synthetic
401 test checks request initiation order, not backend arrival or commit order.

`deal_check_buy_intent` has three allowed properties:

| Field | Allowed values |
| --- | --- |
| `source_section` | `home_hero`, `home_pricing_card`, `home_deal_check_details`, `audit_deal_check_details` |
| `acquisition_source` | Same closed enum as audit events |
| `traffic_type` | `public`, `internal`, `test` |

No buyer or visitor ID, names, email, VIN, raw UTM parameters, referrer or URL
is recorded as an event property. Attribution is classified from the current page
URL only; internal links do not carry UTM tags and no storage bridges navigation.
Use the X, Facebook, Instagram and email audit-link helpers for off-site links.
They generate campaign tags for arrival at `/audit`; only a classified source
and traffic type can enter the event with the CTA's fixed section.

The dashboard's `deal_check_buy_intent` counter shows public recorded clicks by
source within the selected activity window, not unique buyers or checkout starts.
One visitor can click more than once; with no identifiers there is no
person-level deduplication or attribution to an individual checkout. The gap
between buy intent and checkout activity can guide investigation but is not a
cohort conversion rate. Use `traffic_type=test` for synthetic manual checks.

## Read-only payment projection and aggregate allowlist

The protected existing product summary API and operator dashboard expose
`funnel_by_source`. Each row contains **only** `acquisition_source` (enum above)
and these nonnegative integer counters:

`audit_started`, `audit_completed`, `useful_result`,
`deal_check_buy_intent`, `deal_check_checkout_started`, `deal_check_paid`, `deal_check_refunded`,
`pilot_checkout_started`, `pilot_paid`, `pilot_refunded`.

`checkout_created_at`, `paid_at` and `refunded_at` on the existing `Purchase` ($19
`deal_check_pass`) and `AutopilotActivationPayment` ($99) rows supply the payment
stages. Only Stripe, live mode, USD, 1900/9900-cent records are included. No
checkout/payment/refund payload or new payment event is written. Existing
buyer/request references select the appropriate import and exclude internal
buyers; existing PaymentIntent references deduplicate payment/refund stages in
memory, falling back to the operational row key when absent. None of these
references, provider metadata, personal fields or timestamps is exported in a
funnel row. Existing billing, webhook validation, entitlements, refund execution,
Stripe settings and production configuration are untouched.

## Counting and attribution rules

- Start means an audit POST entered processing. Only the closed-schema
  `ProductEvent` start commits before validation/parsing, before the operational
  `AuditEvent` is created. A failed submission leaves that safe product start,
  with no operational audit row, visitor IP, raw hint, or upload artifact made
  durable by measurement. Successful submissions retain their pre-existing
  operational records and saved result through the final commit. Completion
  means the server produced an audit. Each random audit reference counts once
  per stage; sample views and saved-result GETs do not create stages.
- A useful result has quoted and clean OTD totals, medium/high confidence, and
  no clarification. Legacy completions without the new boolean do not receive
  an invented useful-result classification.
- Each stage uses its own UTC timestamp in the selected window. The displayed
  paid/checkout ratios are **activity-window ratios**, not cohort conversions;
  they can exceed 100% when older checkouts pay during the window. Zero checkout
  denominator displays no rate. Refunds count confirmed refunded rows, including
  partial refunds where the existing ledger marks them; they are not refund
  amounts and do not subtract historical payments.
- Attribution is the latest workspace import at/before checkout, matching the
  request for request-scoped purchases or the buyer for account-scoped purchases.
  Later imports never backfill a purchase. Purchases without a prior linked
  import, untagged audits and historical records remain `unattributed`.
- Internal/demo/QA buyer detection reuses the existing helper. A linked internal
  import also excludes its earlier anonymous audit. Marked internal/test audit
  journeys and test/mock payments are excluded. Anonymous, unmarked QA visits
  cannot be recognized; use `/audit?traffic_type=test` for synthetic manual checks.
- A replayed signed delivery, a second event ID for the same payment, or a
  repeated workspace import does not multiply stages. Payment count means
  confirmed payment truth, even if existing entitlement policy holds access.
- Audit and payment attribution still begin at audit entry/workspace import;
  the separately counted buy intent reads only its current page. Navigation that
  drops a source tag and checkout before a linked workspace import remain
  unattributed for their respective stages. There is no cross-device tracking
  or new browser identifier/storage.
- Audit stages and payment timestamps are read only within the inclusive
  `[since, until]` activity window. Older context is limited to the latest
  request/buyer import at each selected payment's checkout cutoff, the first
  start per relevant session, and one record per distinct session/owner link for
  internal exclusion. No unrelated historical events or old completions are
  materialized; repeated imports are grouped in SQL. A checkout/import from
  before the window can still attribute a current payment/refund correctly.
  No arbitrary lookback or new retention period is introduced. Production-scale
  load/performance and PostgreSQL behavior were not measured locally.

## Local verification, 2026-10-19

Synthetic API journeys (separately for `google` and `x`): audit → workspace import
→ checkout (provider adapter replaced, no Stripe network call) → signed paid
webhook → replay and alternate event ID → signed refund webhook/replay.
Expected source row: the same canonical source, one each
audit start/completion/useful result/$19 checkout/payment/refund; all $99 counts
zero. Additional fixtures cover $99 deduplication, time windows, internal/marked
QA traffic, mock/test modes, missing links, rejected fields and non-useful audits.

Frontend checks use existing installed packages. The global pnpm shim initially
attempted an install outside the writable workspace and failed; lint/TypeScript
were also verified with the retained pnpm 10.32.1 via the saved runtime script.
`node --test tests/*.test.mjs`, ESLint and TypeScript checks pass. The normal
Next production build fails downloading Inter WOFF2 files from
`fonts.gstatic.com`; no source/config/font bypass was made. PostgreSQL-specific
refund locking coverage needs the isolated `PILOT_TEST_POSTGRES_URL` and is
skipped locally. No real payment, refund, production data or production config
was used. The full backend suite and a production-scale performance test were
not run.

During test development a timestamp fixture initially placed checkout before
its import, and the synthetic checkout credential initially lacked the required
fake `sk_live_` prefix. Those fixture failures were corrected; neither required
a billing implementation change. Exact final commands/counts are in the PR.

## Review corrections: failed-request privacy and bounded reads

The first implementation's early commit also committed the preceding
operational `AuditEvent`, including the visitor IP and free-text `vehicle_hint`.
That was an unintended new persistence path on failed submissions; filtering
the product-event DTO alone did not protect the operational ledger. Moving the
operational record after the safe-only commit restores rollback on failure.
Successful text/upload audits preserve their existing operational records,
artifacts and saved-result retrieval; no existing successful-request permission
or billing behavior changes.

`test_funnel_review_regressions.py` reproduces the original findings before the
fix: eight failed submission cases retain sensitive audit rows, and two summary
tests materialize unrelated historical rows (10 failures, 2 success controls
passed). The failure cases cover empty text/file, oversized upload, unsupported
binary, unreadable PDF, empty extraction, parser rejection and parser exception.
Tests inspect fresh database sessions across `ProductEvent`, `AuditEvent`, and
`Artifact`, not just the serialized analytics response. After the correction,
each failed request retains exactly one allowlisted product start and no
operational audit row or upload artifact.

Query regressions check inclusive window edges, microseconds outside the
window, 60-day-old attribution, internal/test exclusion across windows, latest
import timestamp/ID ties, request vs account scopes, empty windows, and 100
repeated imports. The repeated-import fixture materializes at most four needed
product records; an empty window materializes none. The read fix does not write
or remove data, change retention, or alter payment execution.
