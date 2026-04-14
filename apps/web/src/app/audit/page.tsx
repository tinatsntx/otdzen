import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";
import PublicQuoteAuditWorkbench from "@/components/PublicQuoteAuditWorkbench";
import { MarketingFooter } from "@/components/MarketingFooter";
import { MarketingHeader } from "@/components/MarketingHeader";
import { ButtonLink, SectionHeader, Surface } from "@otdzen/ui";

export const metadata: Metadata = {
  title: "Free Quote Audit | OTDZEN",
  description:
    "Upload a dealer quote or screenshot and see the clean out-the-door number, suspicious fees, and what to push back on next.",
};

function AuditWorkbenchFallback() {
  return (
    <div className="rounded-[1.8rem] border border-[var(--border-soft)] bg-white/80 px-6 py-16 text-center shadow-[0_24px_60px_rgba(15,23,42,0.06)]">
      <p className="text-xs font-semibold uppercase tracking-[0.22em] text-[var(--brand-teal)]">
        Loading quote audit
      </p>
      <p className="mt-3 text-sm leading-7 text-[var(--brand-slate)]">
        Preparing the public audit workspace and any saved quote teardown in the URL.
      </p>
    </div>
  );
}

export default function PublicQuoteAuditPage() {
  return (
    <div className="pb-16">
      <MarketingHeader activeSection="home" />

      <main>
        <section className="mx-auto max-w-[80rem] px-4 pb-10 pt-12 sm:px-6 lg:px-8 lg:pb-16 lg:pt-16">
          <SectionHeader
            eyebrow="Public quote audit"
            title="See whether the dealer quote is actually clean before you create an account."
            description="OTDZEN parses the written quote, surfaces suspicious charges, and gives you a reply you can send back immediately. No buyer login required for the first teardown."
          />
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
