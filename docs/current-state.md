# OTDZEN Current State

See the [September 11 review and remediation](next-steps-2026-09-11.md) for the
verified baseline, fixes, and remaining acceptance work. The feature inventory below
does not by itself establish provider verification or launch approval.

## Baseline

OTDZEN is a working buyer-side platform: public launch pricing, package
checkout, Autopilot pilot activation, dealer outreach with policy gates, quote
parsing, closing audits, and a buyer workspace — deployed on Render
(`otdzen.app` / `api.otdzen.app`) with a Python worker service.

## What Is Live

- **Launch pricing** driven by `packages/core/launch_pricing.json`:
  Free Quote Audit ($0), Deal Check Pass ($19), Closing Shield ($29),
  Texas Autopilot pilot ($99).
- **Purchases** via Stripe Checkout with durable entitlements, refund
  revocation, and replay-protected webhooks (checkout, Identity, and autopilot
  activation all claim `AuthenticatedWebhookReceipt` rows).
- **Auth**: email+password register/login/reset plus Apple and Google;
  operator admin behind HMAC-signed session tokens validated by FastAPI.
- **Intake**: three required fields (year, make, model) with pricing guidance
  defaults and draft autosave.
- **Pilot**: $99 activation → launch review → outreach runs → dealer targets →
  policy-checked dispatch → evidence pack + report (PDF + JSON), surfaced on
  request detail, pilot progress, and report pages.
- **Buyer UX**: strict server fetches (failures surface instead of silent
  empty states), route-level error/loading boundaries, tokenized palette,
  mobile navigation, and mobile compare cards.
- **Privacy**: `/api/account/export` (JSON export) and `DELETE /api/account`
  (confirmed, buyer-scoped deletion with foreign-key enforcement; payment and
  launch-review records require a reviewed retention process).
- **Observability**: Sentry on API/web/worker (`OTDZEN_SENTRY_DSN`), real
  `/health` (DB probe + Alembic revision + git SHA), scheduled post-deploy
  production smoke cron.

## Key Invariants

- Policy middleware precedes every outbound dealer action; money/credit/
  title/registration/trade/identity/deposit/signature/legal steps require
  explicit buyer approval.
- New-car, digital-first, draft-first ZenGuide; no autonomous voice, no
  human impersonation, no unsupported savings claims.
- Dealer outreach never advertises SMS opt-in without a `MaskedNumberBinding`;
  search radius is enforced before candidates become eligible.
- Closing Shield acknowledgements never resolve approval gates; audit
  payloads never store raw document blobs.
- Frontend must not silently swallow API failures; primary resources throw to
  route error boundaries, secondary sections show localized failure banners.
- Raw hex colors, `location.reload()`, and `window.confirm` are banned in
  `apps/web/src` — enforced by `test_web_design_system.py`.

## Deployment

- `render.yaml`: `otdzen-api` (FastAPI, `preDeployCommand: alembic upgrade
  head`, `pip install --require-hashes`), `otdzen-worker`, `otdzen-web`
  (Node 22), `otdzen-production-smoke` cron (every 30 min).
- `requirements.txt` is hash-locked via `uv pip compile --generate-hashes`.

## Verification

- `pytest` — full backend + static suite
- `pnpm --dir apps/web lint && pnpm --dir apps/web build`
- Golden evals: `eval:quotes`, `eval:closing`, live-safety eval
- Post-deploy: `python -m services.evaluation.production_public_smoke`
