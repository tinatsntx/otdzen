# Audit first useful result — local evidence, 2026-10-18

Base: main `1e365fa8b52170150c516c13c3d418af6b843e9a`.

The reported defect was reproduced under controlled failure conditions. On a cold 390px Chromium visit with script chunks held, the static Suspense shell showed disabled upload/paste controls and advised pasting through those disabled controls. With an unanswered POST and the browser clock advanced 100 seconds, submit stayed disabled without an error. Normal local paste and text-file upload already succeeded; no general production outage is asserted.

The server now resolves query state and renders the form without that shell. JavaScript is still required to submit; a noscript message explains that requirement. Query-dependent HTML is removed from the public shared-cache header list; served headers were verified as private/no-store. Both POST and saved-result GET have a 90-second client recovery deadline covering headers and body. This is a recovery mechanism, **not a processing SLA**. Cancellation preserves input, stale responses are ignored, paste recovery removes any selected file, and saved-link failures offer retry. Cancelling a browser request does not promise the server stopped processing.

Local Chromium 151 with fresh contexts: mobile widths 375/390/430 and desktop 1280. `baseline.json` and `fixed.json` record wall-clock navigation-to-control, submit-to-result, and navigation-to-result timings. The latest normal journeys took 438–919ms from navigation to useful result, with no browser errors or horizontal overflow. Inputs were synthetic itemized text and a `.txt` upload; these timings do not measure production cold starts, network latency, image OCR, real devices, or Safari.

Failure verification: held chunks no longer render the getting-ready shell; an unanswered request becomes a recoverable error; timeout then retry, 503 then paste, malformed 200 then paste, and HEIC then paste all reach a useful result. Node regression tests also cover stalled response bodies, cancellation, timer cleanup, late response suppression and saved-effect cleanup/replay. Browser screenshots remain in the task workspace to avoid repository/storage bloat.

Validation:
- `cd apps/web && node --test tests/*.test.mjs`: 38 passed.
- `pytest -q test_public_quote_and_closing_audit.py test_public_launch_conversion.py test_launch_pricing.py test_web_design_system.py`: 32 passed (two existing dependency deprecation warnings).
- `pnpm --dir apps/web lint`: passed.
- Standard `pnpm --dir apps/web build`: failed fetching Google Inter font files. A production Turbopack build including TypeScript passed using `NEXT_FONT_GOOGLE_MOCKED_RESPONSES` with a local HTTP Open Sans font fixture, with repository font configuration unchanged. Browser geometry is therefore not final Inter font validation.
- `git diff --check`: passed.

Run `python tools/verify_public_audit_browser.py fixed /tmp/audit-evidence` against the local web app on 3100 and a disposable deterministic API on 8000. The script blocks external browser requests. Do not point it at production. Local API execution used a throwaway SQLite DB, no credentials, parser LLM disabled, background workers disabled, and an external-socket guard. No live payment/provider calls were required. No merge/deploy or manual Actions dispatch was performed. The review commit uses `[skip ci]` to avoid discretionary Actions consumption while the budget is unknown; required CI may remain pending until the authorized reviewer/merger resolves it. PR99 remains separate and untouched.
