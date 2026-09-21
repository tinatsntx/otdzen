# In-app user reports — DEV-17 / DEV-18

DEV-17 defines the evidence contract below. DEV-18 implements authenticated pilot
ingest and issue delivery. These are commit/review references only; implementation
and tests do not require contacting Linear or GitHub. DEV-20 remains out of scope.

## Contract v1 (DEV-17)

`POST /api/user-reports`, JSON, authenticated active buyer. Reporting is off by
default. `Idempotency-Key` is a required UUID, scoped to the authenticated buyer.
The client retains the same key and body for retries; changing the draft creates
a new key. Unknown delivery locks editing until its status is reconciled.

| Field | Required | Contract |
| --- | --- | --- |
| `screenshot` | Yes | `{contentType, base64}`; PNG or JPEG; nonempty, signature-checked, at most 4 MiB decoded. Plain base64, without a data-URL prefix. |
| `route` | Yes | Originating pathname, starting with one `/`, at most 2,048 characters. No origin, query, fragment, whitespace, backslash or control characters. |
| `appVersion` | Yes | Actual build/release identifier, 1–100 characters matching `[A-Za-z0-9][A-Za-z0-9._+-]*`. |
| `note` | No | String, default empty, maximum 1,000 characters. |
| `platform` | Yes | `web`, `ios` or `android`; this client sends `web`. |

Unknown fields are rejected. Missing/empty/invalid route or version returns `422`
before storing evidence or calling any provider. Invalid evidence also fails
closed; oversized bodies return `413` (6 MiB JSON request ceiling). No priority,
tracker destination, screenshot URL or buyer ID is accepted from the body.

The web navigation opens a dialog on the current page. Capture requires the
browser's screen-sharing consent; attachment also works without screen capture.
Users can preview the image, supply a note, and review automatic metadata. The
originating route is frozen for that draft. Submission is disabled without valid
metadata and a screenshot. Notes and screenshots stay in component memory on
failure/close/retry and clear after confirmed success; they are not persisted in
browser storage. A full reload discards the local draft.

`201` confirms a created issue; `200` replays the same receipt:

```json
{"reportId": "server-generated-uuid", "status": "submitted"}
```

`401/403` require sign-in/valid origin, `404` means ingest is disabled, `409`
means the key was reused with changed content or all three attempts failed,
`429` indicates a pilot limit,
and `503` indicates unavailable/unconfirmed delivery. Errors never echo the
note, screenshot or provider response. The client keeps its draft on every error.

## Delivery and pilot limits (DEV-18)

- Apply migration `d18a17b09c01` before enabling. The `user_reports` table stores
  buyer ownership, the contract fields, screenshot bytes, a content fingerprint,
  delivery status, provider issue reference, timestamps and attempt count.
- Set `OTDZEN_USER_REPORTS_ENABLED=true` on API **and** web. Set
  `OTDZEN_APP_VERSION` at web build time, or use Render's `RENDER_GIT_COMMIT`.
  There is no placeholder-version fallback. `OTDZEN_APP_URL` must be the web
  origin (HTTPS, or localhost HTTP during development).
- Configure API-only `LINEAR_API_KEY`, `LINEAR_TEAM_ID` (DEV UUID),
  `LINEAR_PROJECT_ID` (OTDZEN UUID), and `LINEAR_USER_REPORT_LABEL_ID`
  (`user-report` UUID). Provision/verify these IDs manually before enabling.
  The server sends those fixed IDs and **Medium (`3`)**, with no client override
  or automatic High escalation. Title: collapsed/truncated note (120 characters),
  otherwise `User report: {route}`. Metadata is formatted as literal text.
- Only an empty `LINEAR_API_KEY` selects GitHub. Set API-only
  `GITHUB_USER_REPORT_TOKEN` and `GITHUB_USER_REPORT_REPOSITORY=owner/repo` for a
  private repository with `user-report` already provisioned. The token needs issue
  write permission. GitHub gets that label and `Priority: Medium` in the body
  (this adapter does not manage GitHub Projects priority fields). A fallback log
  records only the report UUID. Partial/broken Linear configuration never selects
  GitHub, and provider errors never trigger a second tracker write.
- Screenshots are stored in the application database. Both trackers receive a
  link to `GET /api/user-reports/{reportId}/screenshot`; this is an authenticated
  evidence attachment, not a public image or third-party blob upload. The owner
  and authenticated OTDZEN operators may view it. Reviewers need an OTDZEN
  operator session; tracker previews cannot fetch it anonymously. Responses are
  private/no-store with MIME sniffing disabled. Original filenames are discarded.
- Five new reports per buyer per rolling hour; three delivery attempts per report,
  at least 30 seconds apart. Existing API IP limits also apply. Buyer-row locking
  serializes reservations across workers; a unique `(buyer_id, idempotency_key)`
  constraint and fingerprint prevent replay from producing another issue.
- The reservation is committed before outbound I/O. Confirmed success replays
  even when tracker configuration is later removed. Explicit HTTP rejection can
  be retried with the same key; timeouts, 5xx, GraphQL errors or invalid success
  payloads become `unknown` and are never automatically resent. A process crash
  can leave `sending`, which also stays reserved. These states return `503` with
  `detail.code=delivery_pending`; retries check the stored receipt only. An
  operator must reconcile by report UUID in the tracker and repair the receipt
  before another attempt. No automatic worker or reconciliation job is added.
- Buyer account export includes metadata/receipt but excludes screenshot bytes;
  account deletion removes local report evidence via the ownership FK. Copies
  of metadata already delivered to the private tracker require separate tracker
  retention/erasure handling. No automatic retention sweep is introduced here.

Provider contracts: [Linear GraphQL](https://linear.app/developers/graphql) and
[GitHub issue creation](https://docs.github.com/en/rest/issues/issues#create-an-issue).

## Validation and review notes

Targeted checks:

```sh
pytest test_user_reports.py test_user_report_frontend_static.py test_web_proxy_allowlist.py test_api_security.py test_account_lifecycle.py
node --test apps/web/tests/user-reports.test.mjs
pnpm --dir apps/web lint
pnpm --dir apps/web build
```

API tests use HTTP mock transports for both providers and isolated SQLite data.
Coverage includes missing metadata, upload bounds/type checks, auth, cross-buyer
evidence isolation, fixed Medium priority, fallback, replay, failed/ambiguous
delivery, rate limits, account lifecycle and migration upgrade/downgrade. Web
checks cover the navigation entry, required fields and the validation helper.

Local validation on 2026-09-18: seven dependency-free frontend/allowlist/account
assertions passed. Five web validation/proxy tests passed using the installed Bun
transpiler as a temporary substitute for the missing TypeScript package; this
does not establish TypeScript type safety. Python compilation, TypeScript/TSX
syntax compilation and `git diff --check` passed.

The normal pytest and Node test commands, pnpm lint and Next build could not run:
this checkout has no Python/web dependencies, and network restrictions blocked
PyPI/npm installation. The mocked API/migration tests therefore remain unexecuted.
No live tracker calls or deployment verification were performed.

Commit-ready message: `feat(user-reports): implement DEV-17 capture and DEV-18 ingest`.
The local commit attempt was blocked before staging: this sandbox mounts `.git`
read-only (`Unable to create .git/index.lock: Read-only file system`). Changes
live on branch `tinatsntx/dev-18-user-report-ingest` for DEV-17/DEV-18 review; no secrets were added.

## DEV-20 follow-up only

TODO: consume `reportId`, contract v1 metadata and the protected screenshot
reference for a separately reviewed triage workflow. Preserve buyer isolation,
idempotency and the fixed initial Medium priority. Decide retention, operator
reconciliation and any reviewed promotion policy there; no triage agent,
automatic priority promotion, repair or outbound follow-up is implemented here.
