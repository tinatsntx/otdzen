# $19/$29 checkout acceptance

Codex implements and coordinates this milestone locally at the owner's request.
The repository contains the isolated Blueprint and read-only verifier. Neither
is a declaration of provider acceptance. Use the five tiers in the dated ledger.

## Isolated deployment

1. Review the diff, run the checks below, publish scoped work to `main`, and wait
   for CI Verification and Pilot PostgreSQL Proof on the exact commit.
2. Create a separate Blueprint using `render.acceptance.yaml` in My Workspace.
   Select only `otdzen-acceptance-api`, `otdzen-acceptance-web`, and
   `otdzen-acceptance-postgres`. Do not attach production environment groups.
   Record IDs and actual service URLs. The verifier intentionally accepts only
   the two named `onrender.com` hosts; a collision requires review, not an alias
   to a production target. API/web use Starter; PostgreSQL uses basic_1gb/15.
3. Provide independent random API internal, buyer-session, password-reset, and
   operator-session secrets through Render. The Blueprint references the API's
   shared acceptance secrets on web. Keep the host-only cookie domain empty.
   The existing Next.js same-origin API proxy carries buyer cookies; never set
   `.onrender.com` as a cookie domain. Do not enable OAuth, SMS or email providers.
4. Use the **existing OTDZEN Stripe account's test mode**. Supply a restricted
   test key with Checkout Session write, PaymentIntent write, and required
   product/price permissions for inline test price data. The coordinator also
   needs Events read and Charges/Refunds write for test refunds. Do not change
   the production key or payment mode. Do not copy the production environment.
5. Add a direct API webhook at
   `https://otdzen-acceptance-api.onrender.com/api/webhooks/stripe/checkout`, with
   `checkout.session.completed`, `checkout.session.async_payment_succeeded`,
   `checkout.session.async_payment_failed`, `checkout.session.expired`, and
   `charge.refunded`. Use the pinned `2026-02-25.clover` API contract. Store its
   signing secret as `OTDZEN_PACKAGE_CHECKOUT_STRIPE_WEBHOOK_SECRET` on acceptance
   API. No new public routes or migrations are required.
6. Auto-deploy stays off. Deploy the selected green SHA manually on both services.
   Verify API `/health` SHA/DB/revision and the Render web deployment SHA. Capture
   the effective runtime controls from the protected API shell:

   ```sh
   python -c 'import json; from services.evaluation.checkout_acceptance import capture_runtime; print(json.dumps(capture_runtime()))'
   ```

   This exports only control values, catalog amounts, database identity and
   checkout availability. Capture a fresh snapshot after configuration changes.
   No worker/cron or paid model/OCR provider belongs in this stack.

## Manifest, evidence and verifier

Copy `docs/checkout-acceptance-manifest.example.json` to a **private** directory.
Replace the expected SHA and database hostname; retain four independent scenario
slots. Credentials never go into the manifest or receipts. Supply them only as:

- `OTDZEN_ACCEPTANCE_DATABASE_URL`: the acceptance PostgreSQL URL, with no query
  parameters; never a production database. `OTDZEN_ACCEPTANCE_DATABASE_CA_FILE`
  optionally points at the authentic server CA chain. The verifier always
  verifies TLS certificates and hostnames and refuses weaker DSN overrides.
- `OTDZEN_ACCEPTANCE_STRIPE_SECRET_KEY`: a restricted test key with Events read.
- `OTDZEN_ACCEPTANCE_BUYER_COOKIE`: an acceptance buyer cookie for the existing
  authenticated checkout-availability GET. A missing credential is unverified.

Run the database phase from a protected service shell if network restrictions
prevent local access. Do not weaken TLS or open the database's access list. A TLS
failure remains a verifier blocker even when other coordinator shell reads work.

Evidence references are relative files beneath the manifest directory, SHA-256
digests, UTC observation times, environment `acceptance`, and the exact commit.
The verifier verifies provenance and file hashes; it does **not** infer the truth
of browser screenshots. Codex must inspect the actual browser and attest steps.
Runtime evidence contains the JSON from `capture_runtime`. Web deployment
evidence is coordinator-recorded JSON with `environment`, `commit`, `status`
(`live`), `service_name` (`otdzen-acceptance-web`), and `url`.

```sh
python -m services.evaluation.checkout_acceptance preflight --manifest manifest.json --receipt preflight-001.json
python -m services.evaluation.checkout_acceptance audit --manifest manifest.json --receipt audit-001.json
python -m services.evaluation.checkout_acceptance verify --manifest manifest.json --receipt verify-001.json
```

Receipt files must be new. Exit 0 means all checks in that phase passed; failed
and unverified both exit 1. Preflight must pass before audit/provider reads.
The verifier only performs bounded GETs and fixed SELECTs in a read-only
transaction (5-second statement timeout, 100-row result bounds). It never sends
email, creates a purchase, refunds a charge, replays a webhook, or changes data.
Receipts contain counts/record IDs, fixed check names and evidence hashes; raw
provider bodies, customer details, secret values and exception messages are
excluded. Missing evidence is never passing.

Observed Render limitation, September 15, 2026: the isolated private PostgreSQL
connection uses a self-signed certificate and the strict verifier cannot establish
certificate trust. The external allowlist is empty. Keep this result unverified;
do not disable TLS verification or broaden network access to make a receipt green.
Render's [internal TLS documentation](https://render.com/docs/postgresql-creating-connecting#ssl-modes-for-internal-connections)
describes this limitation. A separately labeled protected-shell coordinator
reconciliation can preserve bounded application/provider observations, but it is
not a passing strict-verifier receipt. See the dated ledger and evidence package.

## Four independent browser journeys

Use a fresh synthetic buyer and separate browser session for each package at
1440x900 desktop and 390x844 mobile emulation. Record the actual viewport and
mobile flag in the manifest. Use only synthetic text quote/closing documents.

1. Public quote audit; signup and import (`public_audit`, `signup_import`).
2. Before purchase, POST a multipart probe to the existing
   `/api/vehicle-requests/{id}/closing-audits`; require `402` and
   `entitlement_required` (`before_purchase`). An empty file avoids persisting
   an artifact if a gate unexpectedly opens. Stop on unexpected access.
3. Buy the selected $19 Deal Check Pass or $29 Closing Shield Only through the
   actual browser Checkout (`browser_checkout`). Confirm signed Stripe delivery,
   paid purchase and available/active entitlement (`paid_entitlement`).
4. Upload synthetic text through the buyer UI and inspect a useful Closing
   Shield result (`useful_result`); record its durable closing-audit ID.
5. Issue a full Stripe **test** refund (`full_refund`), wait for its signed
   delivery and revoked entitlement, and repeat the 402 probe (`after_refund`).
6. Resend actual paid/refund Stripe events (`replay_paid`, `replay_refund`,
   `paid_after_refund`). Confirm unique application receipts, no extra grant,
   permanent revocation, and the final 402 probe (`after_replays`).

Each `steps` entry has `evidence` and `passed`; 402 steps also have
`status_code: 402` and `error_code: entitlement_required`. Replay steps identify
the actual `event_id`. `useful_result` includes `closing_audit_id`. Fill the
scenario's buyer/request/purchase/Checkout/PaymentIntent/paid/refund event IDs.
Record HTTP outcomes and sanitized screenshots with timestamps. Never fabricate
provider events or directly alter payment state. The verifier reconciles the
final database state with Stripe GET event results and coordinator observations;
test-mode provider verification never establishes production payment acceptance.

## Validation and closure

Run `pytest`, `pytest test_launch_pricing.py`, quote/Closing Shield goldens,
`services.evaluation.live_safety`, `billing_checkout_boundary`,
`public_launch_conversion`, `launch_readiness`, and the OpenAI contract gates.
Run web lint/build and the PostgreSQL workflow. The latter also exercises
concurrent paid/refund/duplicate event handling in a disposable PostgreSQL schema.

Return failures with environment, commit, steps, viewport, expected/actual result,
sanitized evidence and relevant application/provider IDs. Fix reproduced defects
with targeted regressions. Code-ready requires automated checks; acceptance
requires all four real provider/browser journeys plus the production operational
checks in the approved plan. Access failures stay explicit.

Before removing the temporary services or test webhook, preserve sanitized
receipts and a private PostgreSQL custom-format archive of synthetic acceptance
records. Restore that archive into a separate disposable database and verify
record counts/schema revision. Keep archives out of Git and preserve Stripe test
records. Only then remove temporary resources and record their removal. Real
payments, dealer messages, canary inbox execution and launch approvals are deferred.
