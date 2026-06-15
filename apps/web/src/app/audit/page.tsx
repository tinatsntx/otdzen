import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";
import { JsonLd } from "@/components/JsonLd";
import PublicQuoteAuditWorkbench from "@/components/PublicQuoteAuditWorkbench";
import { MarketingFooter } from "@/components/MarketingFooter";
import { MarketingHeader } from "@/components/MarketingHeader";
import { quoteAuditCopy } from "@/content/marketingCopy";
import { buildPageMetadata } from "@/lib/seo";
import { buildBreadcrumbJsonLd, buildServiceJsonLd } from "@/lib/structured-data";
import { ButtonLink, Surface } from "@otdzen/ui";

const auditPathSteps = [
  "Upload quote",
  "See clean OTD",
  "Save audit link",
  "Create workspace",
  "Start Autopilot when ready",
];

export const metadata: Metadata = buildPageMetadata({
  description:
    "Upload a dealer quote or screenshot and see the clean out-the-door number, suspicious fees, and what to push back on next.",
  path: "/audit",
  title: "Free Dealer Quote Audit: Clean OTD, Fees, and Add-Ons | OTDZEN",
});

function AuditWorkbenchFallback() {
  return (
    <div className="rounded-[1.8rem] border border-[var(--border-soft)] bg-white/80 px-6 py-16 text-center shadow-[0_24px_60px_rgba(15,23,42,0.06)]">
      <p className="text-xs font-semibold uppercase tracking-[0.22em] text-[var(--brand-teal)]">
        Loading quote audit
      </p>
      <p className="mt-3 text-sm leading-7 text-[var(--brand-slate)]">
        {quoteAuditCopy.loadingState}
      </p>
    </div>
  );
}

export default function PublicQuoteAuditPage() {
  return (
    <div className="pb-16">
      <JsonLd
        data={[
          buildBreadcrumbJsonLd([
            { name: "Home", path: "/" },
            { name: "Free Quote Audit", path: "/audit" },
          ]),
          buildServiceJsonLd(),
        ]}
      />
      <MarketingHeader activeSection="home" />

      <main>
        <section className="mx-auto max-w-[80rem] px-4 pb-10 pt-12 sm:px-6 lg:px-8 lg:pb-16 lg:pt-16">
          <div className="max-w-4xl space-y-4">
            <p className="text-[0.72rem] font-semibold uppercase tracking-[0.22em] text-[var(--brand-teal)]">
              Public quote audit
            </p>
            <h1 className="text-4xl font-semibold tracking-tight text-[var(--brand-navy)] sm:text-5xl">
              Upload the quote before the dealer visit.
            </h1>
            <p className="max-w-3xl text-base leading-8 text-[var(--brand-slate)] sm:text-lg">
              OTDZEN turns a dealer worksheet, email, screenshot, or pasted offer into a clean OTD
              breakdown with fee flags and the next question to ask. No buyer login required for the first teardown.
            </p>
            <p className="max-w-3xl text-sm font-semibold leading-7 text-[var(--brand-navy)]">
              No dealer kickbacks. No hidden contact sharing. Sensitive actions stay approval-gated.
            </p>
            <div className="grid gap-1 text-sm leading-7 text-[var(--brand-slate)]">
              <p>{quoteAuditCopy.acceptedFormats}</p>
              <p>{quoteAuditCopy.noAccount}</p>
            </div>
          </div>
          <Surface tone="muted" padding="md" className="mt-8">
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
              From teardown to workspace
            </p>
            <ol className="mt-4 grid gap-3 text-sm leading-7 text-[var(--brand-slate)] sm:grid-cols-5">
              {auditPathSteps.map((step, index) => (
                <li key={step} className="flex items-start gap-2">
                  <span className="font-semibold text-[var(--brand-navy)]">{index + 1}.</span>
                  <span>{step}</span>
                </li>
              ))}
            </ol>
          </Surface>
          <div className="mt-10">
            <Suspense fallback={<AuditWorkbenchFallback />}>
              <PublicQuoteAuditWorkbench />
            </Suspense>
          </div>
        </section>

        <section className="mx-auto max-w-[80rem] px-4 py-10 sm:px-6 lg:px-8 lg:py-16">
          <div className="grid gap-5 lg:grid-cols-[1.05fr_0.95fr]">
            <Surface tone="default" padding="lg">
              <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
                What happens next
              </p>
              <h2 className="mt-3 text-3xl font-semibold text-[var(--brand-navy)]">
                Bring the quote into a full buyer workspace only if the deal is worth chasing.
              </h2>
              <p className="mt-4 max-w-2xl text-sm leading-7 text-[var(--brand-slate)]">
                Once the quote is clean enough to pursue, move it into the structured workspace for
                dealer threading, compare-board tracking, approval gates, and close-stage review.
              </p>
              <div className="mt-6 flex flex-wrap gap-3">
                <ButtonLink href="/auth?mode=create&next=/app/requests/new" size="sm">
                  Create buyer account
                </ButtonLink>
                <ButtonLink href="/trust" tone="secondary" size="sm">
                  Read trust center
                </ButtonLink>
              </div>
            </Surface>

            <Surface tone="muted" padding="lg">
              <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
                Audit standard
              </p>
              <div className="mt-4 space-y-3 text-sm leading-7 text-[var(--brand-slate)]">
                <p>We separate clean OTD from suspicious dealer-controlled charges.</p>
                <p>We call out missing pricing lines that make a quote incomparable.</p>
                <p>We keep the reply buyer-side and disclosure-safe instead of bluffing the dealer.</p>
              </div>
              <div className="mt-6 rounded-[1.2rem] border border-[var(--border-soft)] bg-white px-4 py-4 text-sm leading-7 text-[var(--brand-slate)]">
                Need the full system instead? <Link href="/#product" className="font-medium text-[var(--brand-teal)] hover:underline">See how the buyer workspace works.</Link>
              </div>
            </Surface>
          </div>
        </section>
      </main>

      <MarketingFooter />
    </div>
  );
}
