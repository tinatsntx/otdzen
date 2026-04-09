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

### 3. The public quote audit is now a real entry product

The public `/audit` route is no longer just copy. It now returns:

- normalized economics
- quoted OTD vs clean OTD when the math is grounded
- suspicious fee and add-on flags
- confidence with reasons
- targeted clarification when the quote is too incomplete
- a copyable recommended reply
- an import path into the buyer workspace

### 4. Content foundation

The article set is genuinely useful and aligned with the product thesis. For example:

- `apps/web/content/articles/finance-office-red-flags-rate-markups-and-add-ons.md`

The content already points toward a deeper trust moat.

## What Still Needs Tightening

### 1. Closing-stage protection is still the next obvious trust unlock

The public audit now proves value early, but the product still gets weaker again near buyer paperwork and signing.

### 2. Dealer truth remains backend-first

Dealer signal events are now persisted from public audits, but the compounding dealer reputation layer is still not a first-class product surface.

### 3. The hidden staff icon is intentionally still present

The public shell no longer advertises “Operator access” in obvious copy, but the hidden footer icon still exists by explicit product decision so staff can reach `/access` discreetly.

## Auth Surface Read

Observed live:

- buyer auth uses buyer-facing copy
- operator access is separated at `/access`

This is much better than leaking operator/admin language into the buyer login flow.

## Biggest Public UX Opportunity

The next public step-function move is no longer the first quote teardown. That is now live.

The next strongest move is:

> Carry the same calm, evidence-backed protection from quote cleanup through final paperwork and signing.

## Public Experience Verdict

The public site now has a real first-value moment instead of just explaining one. The remaining gap is to extend that same trust standard from quote teardown into close-stage paperwork protection.
