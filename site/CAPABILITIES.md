# Codex Sites capability verification

Verified from the connected Codex desktop environment on 2026-07-29 before Site implementation.

| # | Capability | Result | Evidence | Degrade path |
|---|---|---|---|---|
| 1 | Static hosting of pre-rendered HTML/CSS/JS | Supported | The connected Sites publishing contract accepts a Worker-compatible build with static client assets, and the official Sites guide supports content-led websites from compatible local projects. | None. Build statically with Astro. |
| 2 | SSR / server functions | Supported | The bundled Sites runtime requires `dist/server/index.js`; the connected starter uses a Cloudflare Worker `fetch` handler and server entry point. | Public pages remain pre-rendered; use a Worker only for routing, headers, and the form endpoint. |
| 3 | Native form submission plus retrievable storage | Supported with a platform primitive | Sites supports a logical D1 binding in `.openai/hosting.json`; the official guide identifies D1 as the Sites-native store for durable structured records. D1 supports prepared writes and queries. | Use D1 only for the founding-access records. No third-party form service and no browser-only persistence. |
| 4 | Deploy from a repository subdirectory | Supported | The Sites package helper accepted `site/` as the project directory, version provenance remained the containing `otdzen` repository commit, and owner-only Sites version 2 deployed successfully. | None. Keep `site/` in the existing repository. |
| 5 | Custom domains including an apex | Supported, not exercised | The connected custom-domain operation explicitly returns A-record targets for apex names and a CNAME target for subdomains. Official Sites documentation also lists apex-domain support. | Document only in Phase 1. Do not attach a domain or change DNS. |
| 6 | Redirect rules, host and path level | Partial | No standalone redirects control is exposed. The supported Worker runtime can return redirects based on the request host and path. | Implement the three requested legacy path redirects in the Worker; document that they are application redirects rather than control-plane rules. |
| 7 | Custom security headers | Partial | No standalone headers control is exposed. The Worker runtime can clone asset responses and set response headers. | Add CSP, HSTS, nosniff, Referrer-Policy, and Permissions-Policy in the Worker response path. |
| 8 | Built-in analytics | Partial | Official Sites documentation confirms automatic unique-visitor and page-view analytics. No custom named-event API is exposed in the connected environment. | Use automatic aggregate traffic analytics only; preserve the named-event plan in migration documentation without emitting events. |
| 9 | Access control on preview | Supported | A new Site is owner/admin-only by default, and connected controls support owner-only, workspace, selected-user, and public access modes. | Keep the Phase 1 deployment owner-only. Preview pages also use `noindex, nofollow`. |
| 10 | Size limits | Partial | Official Sites documentation says current plan-specific limits are shown in the Sites experience and may change during beta; the connector does not expose numeric total/per-file/asset limits. The accepted version-2 deployment archive contained 40 files and was 798,720 bytes. | The measured artifact deployed without a quota error. Keep the site compact and treat any future platform quota error as a hard stop. |

Sources retrieved during Step 0:

- [ChatGPT Sites developer guide](https://learn.chatgpt.com/docs/sites)
- [Creating and managing ChatGPT Sites](https://help.openai.com/en/articles/20001339)
- Connected Sites tool contracts and the bundled `sites-building` / `sites-hosting` runtime templates.

## Step 0 decisions

- Architecture: Astro static pages plus one small Cloudflare Worker for asset routing, redirects, security headers, and the D1 form endpoint.
- Persistence: D1 logical binding `DB`; no R2 binding.
- Phase 1 access: owner-only.
- Analytics: automatic Sites traffic analytics only; no third-party scripts and no custom event payloads.
- Domain work: fully deferred. No `otdzen.com`, `www.otdzen.com`, or `otdzen.app` records will be attached or changed in Phase 1.
