# AGENTS.md

## Repository scope
- Python service code and tests live at the repo root and under `services/`.
- The web app lives in `apps/web/` and uses pnpm.
- Deployment configuration is defined in `render.yaml`.

## Standard checks
- Python tests: `pytest`
- Launch pricing regression: `pytest test_launch_pricing.py`
- Closing Shield golden evaluation: `.\.venv\Scripts\python.exe -m services.evaluation.closing_audit --fixtures tests/fixtures/closing/golden_closing_audits.json`
- Web lint: `pnpm --dir apps/web lint`
- Web build: `pnpm --dir apps/web build`
- Before release-sensitive work, inspect `render.yaml` for deployment and environment expectations.

## Project conventions
- Inventory hook work must preserve dealer domain policy/rate limits, keep public VDP ingestion disabled by default unless explicitly enabled, and respect the market-gap minimum comparable/dealer thresholds in `render.yaml` / `.env.example`.
- Dealer outreach paths must not advertise SMS opt-in unless a matching `MaskedNumberBinding` exists or is created first; sourcing jobs that accept `radius_miles` must enforce the request search area before making inventory/outreach candidates eligible.
- Launch pricing public copy and backend package behavior should stay driven by `packages/core/launch_pricing.json`; do not revive subscription-first package copy from legacy `subscription_tier` compatibility fields.
- Closing Shield changes must keep closing audits and drift items durable, buyer-scoped, and approval-safe: acknowledgements cannot resolve approval gates, clarification requests must remain policy-checked stub/draft flows, and audit payloads must not store raw document blobs.
- ZenGuide changes must stay new-car, digital-first, draft-first, and auditable: no used-car underwriting, no autonomous voice, no human impersonation, no unsupported savings claims, no outbound dealer-facing action without policy middleware, and no deposit, credit, identity, title/registration, trade, purchase-order, signature, or legal-commitment step without explicit buyer approval.
- ZenGuide context builders and records must remain buyer-scoped and privacy-safe: never expose another buyer's data through `context_id`, never log provider secrets or raw uploaded document blobs, and prefer structured record references over large raw text.

## Review guidelines
- Focus review comments on correctness, security, data handling, deployment, migration, and test risks.
- Flag missing tests when a changed behavior lacks targeted validation.
- Flag secrets, tokens, credentials, PII/PHI exposure, or unsafe logging as high priority.
- Flag risky changes to auth, permissions, payments, webhooks, background jobs, scheduling, email/SMS, database migrations, and dependency versions.
- Avoid style-only comments unless they hide a real correctness or maintainability risk.
- Prefer minimal, local fixes over broad refactors.
