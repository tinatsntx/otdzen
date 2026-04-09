## Wave 2 Implementation Note

### What shipped

- Public pre-auth quote teardown at `/audit` with clean OTD, suspicious-fee flags, confidence, and a copyable next-reply prompt.
- Public Trust Center at `/trust`, plus homepage and footer CTA updates so buyer value starts before auth.
- Cleaner buyer auth copy that no longer advertises internal access from the buyer sign-in screen.
- Stronger buyer mission-control surfacing on the workspace dashboard and request detail pages.
- Closing shield upload and diff flow on request detail, with approval gating on material closing drift.
- Dealer-truth scoring hooks so closing drift and paperwork behavior can influence future dealer routing.

### Key files changed

- API and parsing:
  - `services/api/main.py`
  - `services/api/security.py`
  - `services/ingest/parser.py`
  - `services/ingest/artifacts.py`
  - `services/ingest/public_audit.py`
  - `services/ingest/quote_review.py`
  - `services/closing/audit.py`
- Schemas and scoring:
  - `packages/schemas/core.py`
  - `services/messaging/dealer_tags.py`
  - `services/orchestrator/sourcing.py`
- Web:
  - `apps/web/src/app/page.tsx`
  - `apps/web/src/app/audit/page.tsx`
  - `apps/web/src/app/trust/page.tsx`
  - `apps/web/src/app/auth/page.tsx`
  - `apps/web/src/app/app/page.tsx`
  - `apps/web/src/app/app/requests/[id]/page.tsx`
  - `apps/web/src/components/PublicQuoteAuditWorkbench.tsx`
  - `apps/web/src/components/ClosingAuditPanel.tsx`
  - `apps/web/src/lib/types.ts`
- Docs/config:
  - `.env.example`
  - `README.md`
  - `render.yaml`

### How to test

- TypeScript:
  - `pnpm --dir apps/web exec tsc --noEmit`
- Full backend suite:
  - `.\.venv\Scripts\python.exe -m pytest -q`
- Focused Wave 2 coverage:
  - `.\.venv\Scripts\python.exe -m pytest -q test_parse.py test_api_security.py test_public_quote_and_closing_audit.py`
- Manual public audit smoke:
  - Open `/audit`
  - Paste a dealer quote with sale price, taxes, fees, and add-ons
  - Confirm the verdict, clean OTD, suspicious-fee list, and copyable dealer reply render correctly
- Manual closing shield smoke:
  - Open a buyer request detail page
  - Upload a closing worksheet or buyer's order
  - Confirm material drift creates an approval-required result

### Known limitations / next follow-ups

- OCR on screenshots and image uploads depends on `OPENAI_API_KEY`; without it, text-based uploads still work but image extraction is limited.
- Closing shield is first-pass text extraction. It is useful now, but richer contract templates and lease-specific parsing are still follow-up work.
- No schema migration was needed for this wave because closing audits are persisted as artifacts plus audit events, and dealer-truth signals reuse existing tag infrastructure.
