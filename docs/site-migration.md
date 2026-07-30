# OTDZEN Sites migration runbook

Status: Phase 1 preview build. Updated 2026-07-29. This file is a change plan and
inventory; it does not authorize Phase 2.

## Non-negotiable Phase 1 boundary

- No custom domain was attached.
- No DNS record, Render resource, email record, cookie domain, OAuth redirect,
  webhook, billing-return URL, or `.app` route was changed.
- The Sites deployment remains owner-only and every page is `noindex, nofollow`.
- `otdzen.app` remains the operational application origin.

## Architecture and publishing

The public Site is a standalone Astro static build in `site/`. A small
Cloudflare-compatible Worker serves the generated assets, applies redirects and
security headers, returns a real 404 status, and writes the founding-access form
to the Sites D1 binding `DB`. The Site has its own package and lockfile and is
excluded from the root pnpm workspace.

Phase 1 source URL: `https://otdzen-buyer-guide.tinatsntx.chatgpt.site`.

Required legacy redirects in the Worker:

| Source | Destination | Status | Reason |
|---|---|---:|---|
| `/sample-teardown` | `/teardown` | 301 | Canonical path changed |
| `/out-the-door-price-calculator` | `/calculator` | 301 | Canonical path changed |
| `/audit` | `/teardown` | 302 | The Site does not upload or analyze real documents |

The root Site route is canonical on its own origin. A future `www.otdzen.com`
request is redirected to `otdzen.com` by the Worker, but that code has no effect
until Phase 2 attaches those domains.

## DNS inventory and evidence boundary

Authoritative delegation reported by the `.com` registry on 2026-07-29:
`PDNS1.REGISTRAR-SERVERS.COM` and `PDNS2.REGISTRAR-SERVERS.COM`. The connected
Cloudflare account contains no `otdzen.com` zone. The table below records every
public record found through explicit queries for the required web, email, DKIM,
DMARC, reply, SendGrid link-branding, and verification categories.

Important limitation: public DNS is not an authoritative control-panel export,
and zone transfer is unavailable. The apex is published as a CNAME, which means
normal public MX and TXT queries follow the Render chain rather than exposing
apex mail records. A complete provider export from the authoritative DNS
account is therefore a mandatory Phase 2 review input. An absent row below means
“not returned publicly,” not permission to create or replace it.

TTL values are observed and can count down or vary by recursive resolver.

| Record type | Host/name | Value | TTL | Purpose | Owner system | Safe to change in Phase 2? | Reason |
|---|---|---|---:|---|---|---|---|
| CNAME (apex/flattened) | `otdzen.com` | `otdzen-web.onrender.com` | 30–564 | Public web origin | Authoritative DNS / Render | yes, only after Phase 2 approval | Web-routing record; current public response is a redirect |
| CNAME | `www.otdzen.com` | `otdzen-web.onrender.com` | 81–1,784 | `www` web origin | Authoritative DNS / Render | yes, only after Phase 2 approval | Web-routing record |
| A (resolved target) | Render/Cloudflare target chain | `216.24.57.7` | 285–300 | Resolved Render CDN address | Render / Cloudflare | no | Derived target, not an OTDZEN-controlled record |
| A (resolved target) | Render/Cloudflare target chain | `216.24.57.15` | 285–300 | Resolved Render CDN address | Render / Cloudflare | no | Derived target, not an OTDZEN-controlled record |
| AAAA | `otdzen.com` and `www.otdzen.com` | No public AAAA answer beyond the CNAME chain | n/a | IPv6 web routing | Unknown | no | Provider export required before any conclusion |
| MX | `otdzen.com` | No public MX answer; query follows apex CNAME | n/a | Inbound email | Unknown | no | MX is always protected; provider export required |
| TXT (SPF) | `otdzen.com` | No public SPF answer; query follows apex CNAME | n/a | Sender authorization | Unknown | no | SPF is always protected; provider export required |
| TXT | `_dmarc.otdzen.com` | `v=DMARC1; p=none;` | 566–1,785 | DMARC policy | Email | no | Protected email authentication |
| CNAME | `s1._domainkey.otdzen.com` | `s1.domainkey.u56283340.wl091.sendgrid.net` | 567–1,799 | SendGrid DKIM | SendGrid | no | Protected DKIM/domain authentication |
| CNAME | `s2._domainkey.otdzen.com` | `s2.domainkey.u56283340.wl091.sendgrid.net` | 566–1,799 | SendGrid DKIM | SendGrid | no | Protected DKIM/domain authentication |
| TXT (resolved DKIM target) | `s1.domainkey.u56283340.wl091.sendgrid.net` | SendGrid RSA public key | 1,800 | SendGrid DKIM key | SendGrid | no | Provider-managed target |
| TXT (resolved DKIM target) | `s2.domainkey.u56283340.wl091.sendgrid.net` | SendGrid RSA public key | 1,800 | SendGrid DKIM key | SendGrid | no | Provider-managed target |
| A/AAAA/CNAME/MX/TXT | `reply.otdzen.com` | NXDOMAIN in public queries | n/a | Expected inbound-reply/parse host | Email / SendGrid | no | Every future or provider-only record on this host is protected |
| CNAME/TXT | `url.otdzen.com` | NXDOMAIN in public queries | n/a | Common SendGrid link-branding candidate | SendGrid | no | Absence must be confirmed in provider export |
| CNAME/TXT | `em.otdzen.com` | NXDOMAIN in public queries | n/a | Common SendGrid link-branding candidate | SendGrid | no | Absence must be confirmed in provider export |
| TXT | Other verification hosts | No complete public enumeration is possible | n/a | Domain/service verification | Unknown | no | Every verification TXT is protected; provider export required |

Protected in every phase: all MX records; SPF TXT; every DKIM record; DMARC;
all SendGrid domain-authentication and link-branding CNAMEs; every record under
`reply.otdzen.com`; and every domain/private-email verification TXT.

### Phase 2 DNS proposal — not applied

Only after the owner supplies and approves a current authoritative DNS export:

| Type | Host | Current | Required | Purpose | Gate |
|---|---|---|---|---|---|
| Apex value supported by Sites | `@` | CNAME/flattened value to `otdzen-web.onrender.com` | Exact Sites apex A targets returned during the approved domain-attachment flow | Make the static Site canonical | Full QA green, DNS export reviewed, fresh owner approval |
| CNAME | `www` | `otdzen-web.onrender.com` | Exact Sites subdomain target returned during approved attachment | Redirect `www` to apex through the Site Worker | Same gate |

Do not infer the future values from documentation. Use the exact targets Sites
returns when attachment is explicitly approved.

## Current domain behavior

Phase 1 baseline captured 2026-07-29:

| URL | Status | Location |
|---|---:|---|
| `https://otdzen.com/` | 301 | `https://www.otdzen.com/` |
| `https://www.otdzen.com/` | 308 | `https://otdzen.app` |
| `https://otdzen.app/` | 200 | none |

Post-deployment check captured 2026-07-29: all three status/location pairs were
identical to the baseline above. No production hostname was attached to Sites,
and the `.com` and `.app` behavior did not change.

## `.app` to `.com` blockers

`otdzen.app`, `api.otdzen.app`, and their workflows are out of scope. A later
redirect or origin change requires a separate plan for:

- cookies scoped to `.otdzen.app` through `SESSION_COOKIE_DOMAIN`;
- `GOOGLE_OAUTH_REDIRECT_URI` and `APPLE_REDIRECT_URI`;
- `FRONTEND_URL`, `OTDZEN_APP_URL`, `OTDZEN_ALLOWED_ORIGINS`, and
  `AUTH_ALLOWED_ORIGINS`;
- `TWILIO_WEBHOOK_BASE_URL` and `TWILIO_CONVERSATION_RELAY_WS_URL`;
- `OTDZEN_PACKAGE_CHECKOUT_PUBLIC_BASE_URL` and
  `OTDZEN_AUTOPILOT_STRIPE_RETURN_BASE_URL`;
- the three redirect rules in `apps/web/next.config.ts`;
- authenticated routes `/app`, `/auth`, `/dashboard`, `/intake`, and `/compare`,
  none of which the static Site replaces;
- Stripe checkout returns currently built as
  `/app/account?checkout=success` and `/app/account?checkout=cancelled`.

## `EMAIL_BASE_URL` collision and decision

`render.yaml` sets `EMAIL_BASE_URL=https://otdzen.com` on both `otdzen-api` and
`otdzen-worker`. The checked-in code loads and validates that value as
`EmailBranding.base_url`. A repository-wide search found no current renderer or
template dereferencing `branding.base_url`; current messaging templates contain
no Site/account CTA assembled from it. Therefore there is no confirmed affected
path in the current source, despite the environment variable’s apparent intent.

This is still a release blocker for Phase 2: before making `otdzen.com` static,
capture rendered samples for every active outbound template and inspect live
configuration. If operational emails are intended to link to authenticated
paths such as `/app`, `/auth`, `/dashboard`, `/intake`, `/compare`, or
`/app/account`, choose an operational application origin (currently
`https://otdzen.app`) for those links. Keep public informational links on
`https://otdzen.com`. Do not change `EMAIL_BASE_URL` without that decision and
template tests.

## Founding-access storage

Sites D1 binding: `DB`. Table: `founding_access_submissions`.

Stored fields:

1. `first_name`
2. `email`
3. `zip`
4. `shopping_timeframe`
5. `referral_source`
6. `consent_accepted_at` (ISO 8601 UTC)
7. `consent_version` (the exact displayed consent sentence)
8. `submitted_at` (ISO 8601 UTC)

Not stored: IP address, user agent, referrer, raw query, dealer details, quote
data, or documents. The client and Worker both enforce the honeypot and
3-second/1-hour timing gates. D1 retrieval is through the Site project’s
connected data controls using project ID
`appgprj_6a6a929a6a488191a856ae5097a0366f` and logical binding `DB`. Owners
should query only the named columns and export records only for the consented
launch-notification purpose.

## Analytics

Sites supplies aggregate page-view and unique-visitor analytics. No custom
named-event API was exposed in Step 0, so this build emits no custom analytics
and includes no Meta Pixel, Google Analytics, or third-party tag.

Forward event specification, if Sites later exposes a native event API:

`home_view`, `home_hero_cta_click`, `home_miniature_teardown_click`,
`how_it_works_view`, `teardown_view`, `teardown_worksheet_select`,
`teardown_group_expand`, `teardown_flagged_only_toggle`,
`teardown_comparison_open`, `teardown_comparison_sort`,
`teardown_message_copy`, `calculator_view`, `calculator_recalculate`,
`calculator_reset`, `fee_checker_view`, `fee_checker_search`,
`fee_checker_no_results`, `articles_index_view`, `article_view`, `faq_view`,
`faq_question_expand`, `trust_view`, `access_view`, `access_form_start`,
`access_form_submit_success`, `access_form_submit_error`, and `not_found_view`.

Permitted properties are only `worksheet_id`, `group_id`, `sort_column`, `slug`,
`question_id`, `error_code`, `attempted_path`, and `result_count`. Never send
email, ZIP, name, a raw search query, or a query-bearing URL.

## Suspension candidates — documentation only

No suspension is authorized or executed in Phase 1.

### `otdzen-web` — Render web, `starter`

Serves the public marketing surface and authenticated buyer workspace UI.
Suspension breaks the current `otdzen.app` application and routes `/app`,
`/auth`, `/dashboard`, `/intake`, and `/compare`. Prerequisites: the Site is
approved and live on `otdzen.com`, and the owner has decided how every
authenticated route remains available. Restore by resuming the existing Render
service, verifying its last known good deployment, checking `otdzen.app`, and
restoring the recorded web DNS values if they were changed later.

### `otdzen-worker` — Render worker, `starter`

Runs IMAP ingest, voice escalation, and contact discovery. Suspension stops
inbound dealer-reply ingestion and background workflows. Prerequisites: inspect
queues and recent ingest, document a maintenance window, preserve configuration,
and explicitly accept the paused workflows. Restore by resuming the existing
worker and verifying health, logs, queues, IMAP ingest, and one safe end-to-end
test.

### `otdzen-api` — Render web, `starter`

Serves `api.otdzen.app`, including SendGrid Inbound Parse and event webhook
receivers. Suspension breaks application APIs and may break mail delivery or
reply processing on `reply.otdzen.com`. Prerequisites: prove no live inbound
parse or event traffic depends on it, or move and validate those endpoints under
a separately approved plan. Restore by resuming the service, verifying health
and webhook signatures, and replaying only an approved idempotent test event.

### `otdzen-postgres` — Render PostgreSQL, `basic_1gb`, PostgreSQL 15

The operational API and worker use this database. A verified backup and tested
restore are mandatory before suspension is even proposed. Read the connection
string from the process environment; never write it to a file or command log.
Store the dump outside the repository.

```sh
pg_dump --format=custom --no-owner --no-privileges --verbose \
  --file="otdzen-$(date -u +%Y%m%dT%H%M%SZ).dump" "$DATABASE_URL"
```

Then:

1. run `pg_restore --list` and compare the object list with the expected table
   set;
2. record dump byte size and SHA-256;
3. restore into a scratch PostgreSQL database;
4. compare core-table row counts between source and scratch;
5. remove the scratch database only after the evidence is reviewed;
6. keep the dump outside Git and confirm it is access-controlled.

Suspension breaks all operational persistence. Restore by resuming the existing
database if retained, or provisioning a compatible PostgreSQL 15 instance,
restoring the verified dump, updating approved secret references, running
migrations, and validating row counts and application health before traffic.

Estimated savings if all four are later suspended: three Render `starter`
services plus one Render `basic_1gb` PostgreSQL database. Pricing not retrieved;
no dollar figure is asserted.

## Rollback and verification

Phase 1 rollback:

1. Change the owner-only Sites deployment to a prior saved version or unpublish
   the Phase 1 deployment through Sites controls.
2. Revert the Phase 1 Git commit(s) with `git revert`; do not rewrite history.
3. Re-run the root and Site verification suites.
4. Confirm `otdzen.com`, `www.otdzen.com`, and `otdzen.app` still match the
   baseline table.

Phase 2 rollback, only if Phase 2 is later approved:

1. Restore apex `otdzen.com` to `otdzen-web.onrender.com` using the same
   provider-supported apex record type and recorded TTL.
2. Restore `www.otdzen.com` CNAME to `otdzen-web.onrender.com` with its recorded
   TTL.
3. Detach the custom domains from Sites only after DNS has been restored.
4. Verify the 301/308 chain, `otdzen.app`, `api.otdzen.app`, authentication,
   email rendering, Inbound Parse, webhooks, and authenticated routes.
5. Never alter protected MX, SPF, DKIM, DMARC, SendGrid, reply, or verification
   records during rollback.
