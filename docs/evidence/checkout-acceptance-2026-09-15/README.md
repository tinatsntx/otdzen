# September 15 checkout acceptance evidence

All four successful journeys ran against acceptance code commit
`5a99dd71c0a7c52c8d0ffe3ccbd30976ddf78680`. See `summary.json` for the package,
viewport, buyer/request/purchase/audit IDs, actual Stripe IDs and UTC times.

- `manifest.json` references all 48 required step receipts with SHA-256 hashes,
  environment, commit and observation time. Sixteen screenshots are included.
- `*-final-database.json` contain allowlisted records from bounded protected-shell
  read-only transactions. No raw documents, customer details or secrets appear.
- `*-webhook-deliveries.json` contain sanitized API logs: five real POST deliveries
  per journey, all 200. Actual paid/refund events were resent; no fabricated
  provider event or direct payment-state edit was used.
- `coordinator-reconciliation.json` reconciles all steps and records and performs
  eight actual Stripe GET event reads. It reports 115 passed, zero failed and
  one unverified check: strict database certificate verification.
- `preflight-final-service.json` passed 34/34. The strict audit/verify CLI receipts
  remain unverified because the private Render certificate is not verifiable by
  the configured trusted roots. The coordinator receipt is separate evidence;
  it does not turn that strict check into a pass.
- `archive-source-receipt.json` and `archive-restore-receipt.json` establish an
  actual private dump/restore with all 92 table counts and the schema revision
  matching. The archive and synthetic account credentials remain private and
  ignored locally; they are not part of this directory.

Browser evidence records measured CSS dimensions: desktop 1440×900 and mobile
390×844 with mobile/touch emulation. The browser capture service returns JPEG
bytes and can scale desktop screenshots; original bytes and their recorded
`.png` filenames are retained unchanged so their hashes stay valid. Screenshot
pixel dimensions are not used to assert CSS viewport dimensions.

Sessions were fresh tabs with distinct synthetic buyers, after explicit sign-out
of the preceding buyer. They were not separate incognito profiles. Only the
official Stripe test card was used, and saving checkout information was disabled.
The quote and closing document are synthetic text. Deterministic analysis found
the $1,500 total drift/protection add-on; this does not evaluate paid model/OCR
providers or establish broad parser accuracy. Negated finance/authorization text
also produced conservative flags; that broader quote-evidence work is deferred.

Excluded setup attempts remain in the private archive: buyer/request 1 reproduced
the optional-target SSR crash on `2826258`; buyer/request 2 was an incomplete
viewport/capture setup with an abandoned unpaid Checkout. Neither is counted in
the four-journey matrix. An early coordinator receipt for desktop paid state
incorrectly overwrote the observed null request binding with scenario context;
the helper was corrected and the manifest references a fresh receipt preserving
the actual null binding before first use. The superseded file is not included.

`preflight-final-local.json` is an intentionally retained failed observation:
after sign-out, the old synthetic cookie was invalid. A fresh sign-in preceded
the final service preflight, which passed. No failed or absent evidence is counted
as passing. Account-profile display inconsistencies observed during checkout are
deferred UI follow-up; the paid entitlement and useful result were independently
verified through the existing interfaces.

The readiness ledger remains the status of record. Four Stripe **test-mode**
provider/browser journeys passed. The milestone is not launch-approved or fully
accepted: the strict database check and missing production Sentry source remain
open. Production money movement, dealer sends and inbox-canary execution were not
performed. The temporary stack/test webhook are retained for the unresolved
verification work; their exact identifiers are in `summary.json`.
