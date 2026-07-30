# OTDZEN Phase 1 QA evidence

Tested against the deployed, owner-only Sites URL
`https://otdzen-buyer-guide.tinatsntx.chatgpt.site` on 2026-07-29
America/Chicago. The browser suite authenticated at the Sites access gate; the
site remained unavailable to unapproved viewers.

## Route and runtime checks

- 16 static content routes returned HTTP 200.
- A deliberate missing route returned HTTP 404 with the custom page.
- Legacy redirects returned 301, 301, and 302 with the required targets.
- Every route had zero console errors and zero console warnings.
- Every route had `document.documentElement.scrollWidth <= 360` at a 360px
  viewport.
- Internal links and same-page fragments had zero 404s or missing fragments.
- No third-party browser request was observed.
- Preview pages carried `noindex, nofollow`; preview `robots.txt` disallowed all.
- Exact CSP, HSTS, nosniff, Referrer-Policy, and Permissions-Policy headers were
  present on the custom 404 response.

Machine-readable detail: [browser-qa.json](./browser-qa.json). One isolated
access-gateway 500 occurred during an earlier high-volume duplicate link pass.
The Worker recorded no error, and a deterministic rerun with each unique URL
checked once (plus one retry for a 5xx) passed every route without a retry.

## Accessibility

| Route | Lighthouse accessibility | axe critical | axe serious |
|---|---:|---:|---:|
| `/` | 100 | 0 | 0 |
| `/teardown` | 100 | 0 | 0 |
| `/calculator` | 100 | 0 | 0 |
| `/dealer-fee-checker` | 100 | 0 | 0 |
| `/access` | 100 | 0 | 0 |

Lighthouse JSON: [home](./lighthouse-home.json),
[teardown](./lighthouse-teardown.json),
[calculator](./lighthouse-calculator.json),
[fee checker](./lighthouse-dealer-fee-checker.json), and
[access](./lighthouse-access.json).

The Windows Lighthouse launcher reported an `EPERM` warning while deleting each
temporary Chrome profile after it had written the accessibility report. Every
JSON report has the deployed final URL, the complete accessibility audit set,
no Lighthouse runtime error, and the scores above.

Reduced-motion emulation found no active animation longer than 1ms at
360/768/1024/1280 on all five audited routes.

## Keyboard-only teardown

Verified without pointer input:

1. Tab reached the selected Worksheet A tab.
2. Arrow Right selected B, C, and D using roving tab focus.
3. Enter toggled flagged-only.
4. Enter expanded all six groups; Enter collapsed all six.
5. Enter expanded a group; Escape collapsed it.
6. Enter opened comparison; Tab reached the OTD sort; Enter changed
   `aria-sort` to descending; Escape closed the dialog.
7. Enter activated Copy message and produced the announced copy outcome.
8. Tab reached the Site footer.

Recorded tab sequence:

`Skip to content → OTDZEN home → How it works → Teardown → Calculator → Fee
checker → Guides → Trust → Founding access → Worksheet A → Show flagged only →
Expand all → Compare all four → Advertised → Dealer-controlled → OTD → Expand
all → Skip to content → OTDZEN home → How it works → Teardown → Calculator →
Fee checker → Guides → Trust → Founding access → Worksheet D → Show flagged
only → Expand all → Compare all four → Advertised price → Discounts → Add-ons →
Dealer fees → Taxes and government → Trade and financing → Copy message →
Sample teardown footer link`

## D1 form

A synthetic QA submission for `codex-qa@example.com` passed through the
deployed D1 endpoint after the 3-second gate. A direct local D1 query against
the production-shaped schema separately confirmed the eight allowed values:
first name, email, ZIP, shopping timeframe, referral source, consent timestamp,
exact consent-version text, and submission timestamp. No IP address, user
agent, or referrer column exists.

## Screenshot index

| Route | 360px | 768px | 1024px | 1280px |
|---|---|---|---|---|
| `/` | [home-360](./screenshots/home-360.png) | [home-768](./screenshots/home-768.png) | [home-1024](./screenshots/home-1024.png) | [home-1280](./screenshots/home-1280.png) |
| `/teardown` | [teardown-360](./screenshots/teardown-360.png) | [teardown-768](./screenshots/teardown-768.png) | [teardown-1024](./screenshots/teardown-1024.png) | [teardown-1280](./screenshots/teardown-1280.png) |
| `/calculator` | [calculator-360](./screenshots/calculator-360.png) | [calculator-768](./screenshots/calculator-768.png) | [calculator-1024](./screenshots/calculator-1024.png) | [calculator-1280](./screenshots/calculator-1280.png) |
| `/dealer-fee-checker` | [fee-360](./screenshots/dealer-fee-checker-360.png) | [fee-768](./screenshots/dealer-fee-checker-768.png) | [fee-1024](./screenshots/dealer-fee-checker-1024.png) | [fee-1280](./screenshots/dealer-fee-checker-1280.png) |
| `/access` | [access-360](./screenshots/access-360.png) | [access-768](./screenshots/access-768.png) | [access-1024](./screenshots/access-1024.png) | [access-1280](./screenshots/access-1280.png) |
