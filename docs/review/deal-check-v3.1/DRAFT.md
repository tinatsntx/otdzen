# OTDZEN: $19 Deal Check Pass, pre-checkout copy (DRAFT v3.1, final for review)

Status: DRAFT for review. Nothing here is published, and no site or repo changes were made.
v1: Fri Oct 16, 2026, 11:50 AM CT · v2: 12:30 PM CT (engineering fact-check Oct 16, Eddie) · v3: 12:45 PM CT (30-day decision, relayed by Casey) · v3.1: 12:47 PM CT (reworded as a minimum-availability promise).
Audience: new-car buyers. Voice: plain buyer advocacy.

Assets in this folder:
- `sample-report.png` (2400×4200, 2x) and `sample-report.pdf` (one page): a redacted **sample of the workspace view**. Every number, dealer, VIN and buyer on it is made up. The image is labeled "SAMPLE REPORT · ILLUSTRATIVE DATA · WORKSPACE VIEW, NOT A DOWNLOAD" in the top ribbon, and it also carries a SAMPLE watermark and a SAMPLE footer stamp. The footer says: "A picture of what you'll see in your OTDZEN workspace, not a downloadable file. The $19 pass does not include a PDF."
  - The PDF is an **internal or marketing asset only**, for review or for embedding. Do not offer it as a download next to the $19 checkout, and do not call it "your report." The $19 pass includes no PDF (see S20).
- `_build/sample.html`: the source for both renders. Commands are at the bottom of this file.

Marker key: **[ASSUMPTION, confirm]** means no source I checked supports the claim. Do not ship that wording until it's confirmed or removed.

---

## 1) Sample: caption and alt text

**Caption (place under the image on the checkout/pricing page):**
> A sample of what you'll see in your OTDZEN workspace, which stays available for at least 30 days. One vehicle, with your dealer quotes compared on the clean out-the-door total. Fee flags explained in plain English, a counter message you copy and send yourself, and the full 17-check closing audit on your final paperwork. *Sample with made-up data. Not a real dealer offer, and not a prediction of your result.*

**Alt text:**
> Sample OTDZEN Deal Check Pass workspace view, labeled illustrative data. It shows a made-up 2026 Honda CR-V EX-L AWD, three redacted dealers ranked by clean out-the-door total, four fee flags, a copyable counter message, a scan-usage tally (3 of 5 used), and a 17-check closing audit with illustrative results: 12 clear, 3 flagged, 1 to review, 1 not applicable.

**How each part of the sample maps to what $19 includes:**
| Sample section | Verified inclusion |
|---|---|
| "One vehicle workspace" header, "Scans used 3 of 5" | One vehicle workspace; up to 5 scans (S2, S18) |
| Saved leaderboard ranked by clean OTD | Saved leaderboard and fee flags (S2) |
| Fee flags, in plain English | Saved leaderboard and fee flags (S2) |
| Counter suggestion, copy and send yourself | Counter suggestions; no dealer outreach (S2) |
| Scan usage: PDF = 1 scan, screenshot = 1 scan, pasted text = no scan, closing audit = 1 scan | Scan counting rules (S18, S19) |
| Closing Shield lite, full 17-check closing audit | Same 17-check audit as the $29 tier, uses 1 scan (S18) |

The sample's scan math: Dealer A's 3-page PDF counts as 1 scan, Dealer B's screenshot as 1, Dealer C's pasted text as 0, and the closing audit as 1. That makes **3 of 5**.

The sample's 17 check names are the closing-audit labels in `services/closing/audit.py` (S21). The pass, flag and review results are illustrative.

---

## 2) Copy block: what you send, when you get it back, what $19 buys

**Headline:** See exactly what $19 gets you before you pay.

**What you send us**
- Your dealer quotes and final paperwork for **one vehicle**. You can upload a PDF, a screenshot, a dealer email or a worksheet, or paste the offer as text.
- **Each uploaded file uses 1 of your 5 scans, no matter how many pages it has. Pasting the text of an offer uses no scan.**
- Create a free OTDZEN account so your workspace is saved.

**When you get it back**
- Results right after upload, in your OTDZEN workspace.
- Your workspace stays available for **at least 30 days**, so you can add quotes as they arrive and check the final paperwork before you sign.

**What $19 buys (one-time, no subscription)**
- Your workspace stays available for at least 30 days
- One vehicle workspace
- Up to 5 scans. One uploaded file = 1 scan; pasted text is free.
- A saved leaderboard that compares dealers on the clean out-the-door number, with fee flags
- **Closing Shield lite:** the same full 17-check closing audit as the $29 Closing Shield, run on your final paperwork. Each audit uses 1 of your 5 scans.
- Counter suggestions you copy and send yourself
- No dealer outreach. OTDZEN does not contact dealers on this pass.
- Available to buyers in any state. It isn't limited to Texas.

**What $19 does not include**
- A PDF or downloadable report. Your results live in your workspace. The evidence report and PDF come only with the $99 Texas pilot.
- Dealer outreach or negotiation on your behalf (that's the separate $99 Texas pilot, see section 3)
- Signing, payment, credit applications, or anything else that moves money for you

**Refunds, in plain terms**
- You get a full refund if you cancel before OTDZEN starts work on your request. Our Terms count request-specific quote analysis as starting work, so once OTDZEN has analyzed your first quote or document, the $19 is generally non-refundable.
- If you're charged in error or charged twice, or a technical problem on our side keeps you from using what you paid for, email quotes@otdzen.com. We may issue a full or partial refund or a service credit.
- **[ASSUMPTION, confirm]** Whether the Stripe order page states any $19-specific refund terms that override the general Terms.

**Fine print line (under the button):**
> One-time $19 for one vehicle. Your workspace stays available for at least 30 days after purchase (refunded or disputed charges excepted). Free account required. Buyer-paid. No dealer kickbacks. OTDZEN is software for buyers. It is not a dealership, lender, broker, or insurer. The sample uses made-up data, and your results depend on the quotes you upload.

**Button:** Start deal check (matches the current live CTA label)

---

## 3) Keeping $19 and $99 clearly separate

**Side-by-side block (pricing or checkout page):**

| | **Deal Check Pass: $19** | **Texas new-car pilot: $99** |
|---|---|---|
| Who does the talking | You. OTDZEN gives you the board and suggested counters, and **no dealer outreach** happens. | OTDZEN sends written requests to dealers you approve |
| Availability | Available now, one-time checkout | **Not open yet.** You can apply. Paid outreach stays off until qualified Texas legal review and operational acceptance are recorded. |
| Where | Any state, not limited to Texas | Texas buyer, Texas dealers, new vehicles only |
| Scope | One vehicle, up to 5 scans (1 uploaded file = 1 scan; pasted text is free); workspace available for at least 30 days | One new-car configuration; up to 10 approved dealers in your radius (100 mi default, 250 max); one coordinated counteroffer round to up to 3 dealers |
| Timing | Results right after upload | Report within 5 Central Time business days after payment and outreach authorization (weekends and federal holidays excluded) |
| Closing paperwork | Closing Shield lite: the full 17-check closing audit, 1 scan per audit | Closing Shield included |
| What you take away | Results in your workspace. **No PDF.** | Evidence report and PDF |
| Not included | Dealer outreach, PDF report | Lease negotiation, trade negotiation, deposits, credit applications, signatures, purchase commitments, phone outreach |
| Refunds | Full refund before work begins on your request; generally non-refundable after (see Terms) | Proposed automatic refund for zero usable quotes, cancellation before first outreach, or a confirmed duplicate charge. One or two usable quotes count as best-effort delivery. |
| Price relationship | **Separate purchase. The $19 is not credited toward the $99.** | **Separate purchase. A $19 pass does not reduce the $99 price.** |

**Separator line (place directly under the $19 button):**
> The $19 Deal Check Pass is its own purchase. It doesn't start the $99 pilot, it doesn't contact any dealer, and it isn't credited toward the $99.

**Short version, for tight layouts:**
> **$19 Deal Check Pass (workspace available for at least 30 days):** you compare quotes and send your own messages. **$99 Texas pilot (apply, not yet open):** OTDZEN sends written requests to dealers you approve. Separate purchases. The $19 isn't credited toward the $99.

**$99 CTA wording to keep:** "Apply for the $99 Texas pilot" (current live label). Avoid "Start" or "Buy" wording for the pilot. Don't present the $99 as an upgrade from the $19.

---

## Copy guardrails applied
- The name is always spelled OTDZEN. OTDZEN is never framed as a dealership, lender, broker, or insurer.
- No savings promises. The sample's "best clean" figure is marked "hypothetical until the dealer confirms it in a revised written quote," mirroring the live homepage disclaimer.
- "Doc fee" means the dealer documentation fee. The sample's check 15 shows "Doc fee changed" with the note "Dealer documentation fee matches." No healthcare language.
- The sample is labeled on the image itself in four places: the ribbon, the watermark, the footer stamp, and the footer text. It is framed as a workspace view, not a downloadable $19 deliverable.

---

## SOURCES
Repo snapshot: `tinatsntx/otdzen` main @ `14debd0` (committed 2026-10-16 10:51 AM CT), read-only clone in `/tmp/otdzen-latest`. It was re-pulled at v2 to `f48b8aa` (12:20 PM CT) and at v3 to `a35582a` (12:43 PM CT). The only cited file that changed is README.md (see the conflict note). Live pages were fetched 2026-10-16 around 11:45 AM CT.

| # | Verified fact | Source |
|---|---|---|
| S1 | The Deal Check Pass is $19 one-time (`price_cents: 1900`, "One-time") | `packages/core/launch_pricing.json` L85-L111; live otdzen.app structured data (`Deal Check Pass`, price 19) |
| S2 | $19 includes: one vehicle workspace; up to 5 quote or final-paperwork scans; saved leaderboard and fee flags; Closing Shield lite; counter suggestions; no dealer outreach | `launch_pricing.json` L92-L99; README.md L781-L783; live otdzen.app pricing card |
| S3 | $19 entitlements: workspace limit 1, scan limit 5, closing_shield_enabled true, autopilot_request_limit 0 | `launch_pricing.json` L104-L110 |
| S4 | $19 CTA label is "Start deal check," and the CTA routes to account creation (`/auth?mode=create&next=/app/requests/new`) | `launch_pricing.json` L100-L101; live homepage |
| S5 | $19 checkout is live in production through Stripe Checkout | `CODEX_LAUNCH_HANDOFF.md` L10; live /terms-and-conditions §6 |
| S6 | Upload formats: PDF, screenshot, dealer email, worksheet, or pasted offer (another variant also lists PNG, JPG, JPEG) | live otdzen.app; `apps/web/src/content/marketingCopy.ts` L22, L234 |
| S7 | Refunds: fully refundable before OTDZEN materially begins work. Material work includes "request-specific quote analysis." Generally non-refundable after that. Billing errors, duplicate charges, or service-side failures: contact quotes@otdzen.com for a possible full or partial refund or service credit. | live https://otdzen.app/terms-and-conditions §6 and "Refund Policy"; `apps/web/src/lib/legal-pages.ts` L334-L355 |
| S8 | No subscription required. Buyer-paid, dealer-independent, no dealer kickbacks. | `launch_pricing.json` "headline"/"assurances"; live homepage |
| S9 | $99 pilot: Texas buyer, Texas dealers, new vehicles, one configuration, up to 10 dealers, 100 mi default and 250 mi max radius, up to 3 counter dealers, one counteroffer round | `launch_pricing.json` `pilot_contract` L3-L22; `docs/pilot-implementation-status.md` L9-L17 |
| S10 | $99 timing: 3 collection business days plus 5 delivery business days, America/Chicago, weekdays excluding observed US federal holidays. Clock starts after payment and outreach authorization. | `launch_pricing.json` L15-L17; live terms pilot notice; live homepage ("a report in five business days") |
| S11 | $99 includes written new-car negotiation, Closing Shield, and an evidence report and PDF. It excludes lease, trade, deposits, credit applications, signatures, purchase commitments, and phone outreach. | `launch_pricing.json` L24-L25 |
| S12 | $99 proposed automatic refunds: zero usable quotes, cancelled before outreach, confirmed duplicate charge. One or two usable quotes count as best effort. | `launch_pricing.json` L26-L27; live terms pilot notice |
| S13 | $99 is not open for paid outreach pending qualified legal review and operational acceptance. CTA: "Apply for the $99 Texas pilot." | live terms pilot notice (Sept 5, 2026); live homepage; `launch_pricing.json` L155; `CODEX_LAUNCH_HANDOFF.md` L17 |
| S14 | $19 and $99 are separate purchases. The homepage says the pilot "is not enabled by the $19 or $29 packages," and the review packet says the $19/$29 products "remain separate purchases." | live homepage pricing note; `apps/web/src/app/page.tsx` L520-L522; `docs/pilot-texas-review-packet.md` L26-L27 |
| S15 | Brand palette: Deep Navy #0F172A, Signal Teal #12B5CB, Ice #EAF6F8, Slate #64748B. Writing style: "lead with the real number," "explain fees plainly." | `/workspace/otzen-brand/brand-kit-page4.png` |
| S16 | Logo used on the sample: `otdzen-logo-horizontal-reverse.svg` | repo `apps/web/public/` |
| S17 | Sample-data framing and disclaimer language ("Synthetic example, not dealer offers"; "Illustrative reductions are hypothetical until confirmed in a revised dealer-written offer"; "No savings guarantee") | live otdzen.app and otdzen.app/sample-teardown |
| S18 | **(was A3)** Closing Shield lite runs the same full 17-check closing audit as the $29 tier. Each audit uses 1 of the 5 scans. | engineering fact-check Oct 16 (Eddie, verified against code) |
| S19 | **(was A5)** One uploaded file counts as 1 scan regardless of page count. Pasted text uses no scan. | engineering fact-check Oct 16 |
| S20 | **(was A4)** The $19 includes no PDF. A PDF comes only with the $99 (consistent with S11, "Evidence report and PDF"). | engineering fact-check Oct 16; `launch_pricing.json` L24 |
| S21 | **(supports S18 in the sample)** The 17 check labels shown on the sample: Closing total drift; Monthly payment drift; APR drift; Term drift; Down payment drift; Finance terms on cash deal; Dealer add-ons present at close; Deposit or payment authorization requested; Contract or signature language; Title or registration commitment language; Trade payoff or transfer language; Identity or credit-sensitive language; Warranty or protection product inserted; Rebate removed or conditioned; Doc fee changed; Tax/title/registration changed; Ambiguous closing worksheet. The results on the sample are illustrative. | `services/closing/audit.py` L372-L674 (17 `label=` values); count matches engineering fact-check Oct 16 |
| S22 | **(was A6)** The $19 is not limited to Texas. | engineering fact-check Oct 16 |
| S23 | **(was A7)** The $19 is not credited toward the $99. | engineering fact-check Oct 16 |
| S24 | **(was A9)** Creating an account is free. | engineering fact-check Oct 16 |
| S25 | **(was A1)** Turnaround wording to use: "results right after upload." | engineering fact-check Oct 16 |
| S26 | **(was A2)** Availability: a **minimum-availability promise**, "Your workspace stays available for at least 30 days." This is consistent with the current code, where paid access is open-ended, so nothing needs to be built or enforced. Decision relayed by Casey Oct 16 12:44 CT. | Decision relayed by Casey, Oct 16 12:44 PM CT; `services/billing/entitlements.py` L25-L26, L203-L209 (`a35582a`). See the availability resolution below. |

**Source conflict, kept on record:** README.md L787 called the $99 "waitlist-only" at `14debd0` and `f48b8aa`. The live site and terms say "apply," with paid outreach gated on reviews, and `launch_pricing.json` marks it `available_after_recorded_qualified_launch_reviews`. This copy follows the live site: apply now, not open yet. *v3 update:* at `a35582a` (pushed 12:43 PM CT), the README now reads "`$99` Texas new-car pilot, apply now. Paid outreach stays off until qualified Texas legal review and operational acceptance are recorded." That matches the live site, so the conflict is reconciled upstream. I made no change to the README.

**Availability resolution (v3.1):** the copy promises a minimum, "at least 30 days," and nothing about a maximum. That matches the product today, so there is no conflict and nothing to enforce.
- **Code (`a35582a`):** a $19 purchase stays usable while its status is `paid` and its entitlement is `available`/`active` (`services/billing/entitlements.py` L25-L26, L203-L209). There is no time limit, so "at least 30 days" is already true.
- **A refund or dispute revokes access.** The entitlement is revoked on refund or dispute (revocation in `services/billing/checkout.py` L878-L928), and `entitlements.py` then denies access because the purchase is no longer `paid`/active. The fine print reflects this with "(refunded or disputed charges excepted)." Keep any future fine print or order-page wording consistent with it: don't promise that the workspace survives a refund or dispute.
- **Terms and privacy (live, checked 12:45 PM CT):** neither states an availability period, and neither conflicts with a minimum promise. Optionally, the same line could also appear on the order page or Stripe Checkout page for consistency. This isn't required to ship.
- **Copy rule:** make no statement about availability beyond the 30-day minimum, and use no time-limit language.
- Unrelated reference: the 72-hour window in `services/billing/autopilot_activation.py` L160 is the $99 pilot refund window, and it has no bearing on $19 availability.

No prior $19 checkout copy was found in `/workspace/marketing`. The local checkouts (`/workspace/otdzen`, `/workspace/otdzen-main`, `/workspace/repos/otdzen`) are older than GitHub main, so main was used.

---

## ASSUMPTIONS (still open)
- **A8. $19-specific refund wording at Stripe checkout.** The general Terms apply "unless a different offer, order page, or plan term says otherwise." Confirm the Stripe order page says nothing different. Also confirm you're comfortable stating plainly that the fee is generally non-refundable once the first quote or document is analyzed. That includes pasted text, which uses no scan but is still analysis.

Resolved and moved to SOURCES: A1 → S25, A3 → S18/S21, A4 → S20, A5 → S19, A6 → S22, A7 → S23, A9 → S24 (all v2); A2 → S26 (v3, ship-blocking until the product enforces it).

---

## Changelog
- **v3.1 (Oct 16, 12:47 PM CT):** reworded the 30-day line everywhere as a minimum guarantee, based on "Your workspace stays available for at least 30 days."
  - **Spots updated:** the caption, the when-you-get-it-back block, the what-$19-buys block, the fine print (adding "refunded or disputed charges excepted"), the comparison table Scope row, and the short version.
  - **Comparison table:** the duplicate in the Timing row was removed.
  - **S26:** updated to a minimum-availability promise that matches current code, with nothing to enforce.
  - **Conflict note:** replaced with the availability resolution, including the refund/dispute note.
- **v3 (Oct 16, 12:45 PM CT):** added a 30-day line from Casey's decision to the copy and comparison table, and resolved A2 as S26.
  - **Conflict found and noted at the time:** the code and terms set no time limit. This was superseded in v3.1.
  - **README:** the waitlist conflict note now records that README was reconciled upstream at `a35582a`.
  - **A8:** kept open.
  - **Renders:** unchanged. The sample doesn't mention access, so `sample.html`, the PNG and the PDF are the v2 files.
- **v2 (Oct 16, 12:30 PM CT):** applied the engineering fact-check from Oct 16.
  - **A3:** Closing Shield lite is now described as the full 17-check audit (1 scan each). Worksheet-only wording is removed. The sample's closing section is now a 17-check grid with illustrative results.
  - **A5:** added the scan rules. Pasted text is no longer counted as a scan anywhere, and the sample's scan tally is now explicit.
  - **A4:** removed any $19 PDF implication. The sample is framed as a workspace view, and a "no PDF" row was added to the comparison.
  - **A6, A7, A9, A1:** written into the copy and the comparison table.
  - **A2:** kept open.
  - README conflict note kept.
- **v1 (Oct 16, 11:50 AM CT):** initial draft.

## Re-render
```
cd /workspace/marketing/2026-10-16/otdzen-19-checkout/_build
google-chrome --headless=new --no-sandbox --hide-scrollbars --force-device-scale-factor=2 --window-size=1200,2100 --screenshot=../sample-report.png "file://$PWD/sample.html"
google-chrome --headless=new --no-sandbox --no-pdf-header-footer --print-to-pdf=../sample-report.pdf "file://$PWD/sample.html"
```

