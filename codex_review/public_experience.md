# OTDZEN Public Experience Review

## Live Production Checks

Checked on 2026-04-08 from this review machine:

- `https://otdzen.app/` -> `200`
- `https://www.otdzen.app/` -> `200` and redirects to `https://otdzen.app/`
- `https://api.otdzen.app/health` -> `200 {"status":"ok"}`
- `https://otdzen.app/requests/new` -> redirects to buyer auth
- `https://otdzen.app/access?next=%2Fapp` -> operator access page
- `https://otdzen.com/` -> not resolving cleanly
- `https://api.otdzen.com/health` -> not resolving cleanly

## What Feels Strong

### 1. Tone

The public product tone is calm, buyer-side, and not cringe. That matters.

### 2. Positioning

The product framing is much stronger than “AI negotiates for you.” It leans into:

- buyer protection
- clean OTD truth
- mission-control framing
- approval boundaries

That is the right narrative territory.

### 3. Content foundation

The article set is genuinely useful and aligned with the product thesis. For example:

- `apps/web/content/articles/finance-office-red-flags-rate-markups-and-add-ons.md`

The content already points toward a deeper trust moat.

## What Slows First Value

### 1. The best obvious tool is not the first thing a visitor can use

Observed behavior:

- `https://otdzen.app/requests/new` redirects to buyer auth

Implication:

- a user cannot immediately test the product with the thing they most likely already have: a dealer quote

### 2. The site explains value better than it demonstrates value

The repo and product copy promise:

- clean OTD truth
- approvals
- buyer protection
- structured dealer outreach

But the public site does not yet expose enough proof points like:

- instant quote parse
- live example teardown
- fee-stack reveal
- paperwork diff
- clear “what happens after negotiation” visual

### 3. Trust depth is still underexposed

There is real trust infrastructure in code, but public-facing trust proof is still light.

The public product should more clearly show:

- exactly what OTDZEN can and cannot do autonomously
- what requires buyer approval
- what happens to dealer communications
- how privacy / masking / data retention work

## Auth Surface Read

Observed live:

- buyer auth uses buyer-facing copy
- operator access is separated at `/access`

This is much better than leaking operator/admin language into the buyer login flow.

## Biggest Public UX Opportunity

The public site should make one thing trivially obvious:

> Paste your quote. We will show you what is real, what is padded, and what to send back next.

OTDZEN already has much of the backend needed to support that. The product simply is not leading with it yet.

## Public Experience Verdict

The public site is credible and far better than generic AI car-buying marketing. But the first-value moment is still too delayed. The strongest unlock is to convert existing article intelligence and pricing logic into a low-friction public quote teardown tool.
