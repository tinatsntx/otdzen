# Qualified Texas review packet: proposed $99 pilot

Status: proposed workflow, NOT legal approval or a claim of exemption. Paid pilot
checkout and new live outreach remain disabled. This packet is intended for a
qualified Texas professional to review the actual service, not its software label.

## Decision requested

Assess whether this compensated buyer-side new-car negotiation service may be
offered to Texas buyers purchasing from Texas franchised dealers, including the
application of Texas Occupations Code 2301.002(3) and 2301.006. The statutory
broker definition and prohibition require review of the actual conduct.
[Texas Occupations Code Chapter 2301](https://tcss.legis.texas.gov/Docs/OC/htm/OC.2301.htm).

If prohibited, unsupported, or conditional on a requirement not yet satisfied,
do not approve launch. Revisit the business decision explicitly. Buyer consent,
software branding, a disclaimer, and charging a flat fee are not treated as an
exemption in this implementation.

## Exact commercial workflow

The canonical proposed contract is `packages/core/launch_pricing.json` under
`pilot_contract`. The buyer pays $99 once for one configuration. There are no
dealer-paid referrals, kickbacks, subscription renewals, or savings-share fees.
Scope is Texas buyers, Texas dealers, new vehicles, and cash or finance purchase;
leases and trade negotiation are excluded. Existing $19/$29 products remain
separate purchases. Hosted Stripe identity verification stays in place.

The system verifies configuration, timeframe and attributable dealer contacts
within the approved radius before checkout. Contact coverage is not represented
as confirmed inventory. The accepted contract and configuration are snapshotted
in the dedicated Autopilot payment metadata and engagement. No historic purchase
is enrolled automatically. The pilot has a single concurrent paid-engagement slot.

After payment, the buyer reviews the actual dealer set and email templates and
approves the existing digest-bound outreach plan. This does not authorize a
deposit, credit application, identity release, title/registration commitment,
trade, purchase order, signature, or contract. Changed scope before outreach
requires fresh approval; different configuration after outreach requires a new
engagement. Cancellation stops pending messages; an already in-flight send may
require reconciliation, never a blind retry.

## Communication and negotiation authority

One initial request plus at most one reminder OR clarification per dealership.
At most one counteroffer per dealership, in a coordinated round to up to three
eligible dealers after the three-business-day collection window. No more than
ten distinct dealerships across retries and replacement runs. No geographic
expansion without renewed buyer scope. Written email only in this pilot.

Actual rendered templates are `services/messaging/templates.py` and the approved
Autopilot envelope previews. Example initial request substance: identify the
approved vehicle, request a VIN-specific itemized out-the-door quote, ask for
conditions and expiry, and disclose OTDZEN's buyer-side automated role.

Example counter substance: thank the dealer for its written quote; ask whether
the approved target can be reached with a revised itemized total, VIN and any
conditions. Do not invent competing offers, savings, inventory or buyer readiness
to sign. With one offer, request improvement without claiming competition.

All actual sends still pass existing disclosure, suppression, domain policy,
geography, buyer identity/consent, approval digest, provider manifest, daily cap,
and global/channel kill-switch checks. Unknown delivery outcomes are held.

## Delivery and refunds

Five business days after both payment and outreach authorization. Central Time,
excluding weekends and observed US federal holidays, excluding the starting day,
with the same local clock time on the deadline day. Three collection days and
two counteroffer/report days. This calendar definition requires explicit review.

The immutable buyer report includes dealer actions, written totals, source IDs,
conditions, missing details and next steps. The PDF and web view use the same
snapshot. Hypothetical reductions are not dealer agreements. One or two usable
dealer offers fulfill disclosed best effort. Zero usable offers and cancellation
before first outreach qualify for automatic full refund. Confirmed duplicate
charges also qualify; ambiguous or disputed cases require review. Payment/refund
state remains independent of service completion. Review treatment of expired
offers, provider fees, taxes, refund timing and incomplete delivery before launch.

## Data and operations

Dealer sharing is limited to the approved request and masked reply channel.
Identity documents and credit data are not sent to dealers. Operational records
contain evidence references rather than raw document blobs; original uploads and
generated PDFs use existing buyer-scoped artifact storage. No new destructive
retention job is enabled before the retention policy is reviewed.

Initial provider reserve is $10 per engagement with up to three retryable provider
attempts. Usage records distinguish actual reconciled costs from estimates.
One engagement at a time; target 15 owner minutes and $300 monthly contribution
after operating costs, before personal tax. These are targets, not proven results.

## Evidence required to open the gate

An attributable determination tied to the exact canonical contract SHA-256,
reviewer identity and date, and a durable reviewed evidence artifact. The
`qualified_texas_legal` and `operational_acceptance` records must both be approved
and not revoked, AND the environment gate must be explicitly enabled. Changing
the contract invalidates prior review hashes. No record was fabricated or seeded
as approved by this implementation. Retain the separate existing provider
manifest review and all operational safety gates.
