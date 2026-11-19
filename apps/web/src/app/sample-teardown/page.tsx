import type { Metadata } from "next";
import { ArrowRight, Upload } from "lucide-react";
import { JsonLd } from "@/components/JsonLd";
import { MarketingFooter } from "@/components/MarketingFooter";
import { MarketingHeader } from "@/components/MarketingHeader";
import { MarketingTrackedLink } from "@/components/marketing/MarketingTrackedLink";
import { MarketingViewTracker } from "@/components/marketing/MarketingViewTracker";
import {
  ApprovalWallMini,
  CounterDraftCard,
  FeeFlagGrid,
  FunnelCtaLadder,
  LeaderboardPreview,
  ReferralCta,
  SampleTeardownCard,
  SampleTeardownPreview,
  TrustBoundaryStrip,
} from "@/components/marketing/SampleTeardownPreview";
import { growthEvents } from "@/lib/growth-events";
import { sampleTeardown } from "@/lib/marketing/sampleTeardown";
import { buildPageMetadata } from "@/lib/seo";
import { buildBreadcrumbJsonLd } from "@/lib/structured-data";
import { ButtonLink, SectionHeader, Surface } from "@otdzen/ui";

export const metadata: Metadata = buildPageMetadata({
  description:
    "Watch OTDZEN turn a sample dealer worksheet into clean out-the-door pricing, fee flags, a counter draft, and approval-gated next steps.",
  path: "/sample-teardown",
  title: "Sample Quote Teardown | OTDZEN",
});

export default function SampleTeardownPage() {
  return (
    <div className="pb-16">
      <MarketingViewTracker
        eventName={growthEvents.SAMPLE_TEARDOWN_VIEW}
        eventProperties={{
          route: "/sample-teardown",
          sample_vehicle: sampleTeardown.vehicle,
          source_section: "page_view",
        }}
      />
      <JsonLd
        data={buildBreadcrumbJsonLd([
          { name: "Home", path: "/" },
          { name: "Sample Quote Teardown", path: "/sample-teardown" },
        ])}
      />
      <MarketingHeader activeSection="home" />

      <main>
        <section className="mx-auto max-w-[80rem] px-4 pb-10 pt-12 sm:px-6 lg:px-8 lg:pb-16 lg:pt-16">
          <div className="grid gap-10 lg:grid-cols-[0.9fr_1.1fr] lg:items-center">
            <div className="space-y-6">
              <p className="text-[0.72rem] font-semibold uppercase tracking-[0.22em] text-[var(--brand-teal)]">
                SAMPLE QUOTE TEARDOWN
              </p>
              <div className="space-y-4">
                <h1 className="text-4xl font-semibold tracking-tight text-[var(--brand-navy)] sm:text-5xl">
                  Watch a messy dealer quote become a clean OTD board.
                </h1>
                <p className="max-w-3xl text-base leading-8 text-[var(--brand-slate)] sm:text-lg">
                  OTDZEN separates the price, fees, add-ons, and conditions so you know what to
                  question before you walk into the dealership.
                </p>
                <p className="max-w-2xl text-sm font-semibold leading-7 text-[var(--brand-navy)]">
                  Sample data only. No savings guarantee. Real audits depend on the quote details you upload.
                </p>
              </div>
              <div className="flex flex-wrap gap-3">
                <MarketingTrackedLink
                  href="/audit"
                  eventName={growthEvents.SAMPLE_TEARDOWN_UPLOAD_CLICK}
                  eventProperties={{
                    cta_label: "Upload my quote",
                    route: "/sample-teardown",
                    source_section: "hero",
                  }}
                  size="lg"
                >
                  <Upload className="h-4 w-4" />
                  Upload my quote
                </MarketingTrackedLink>
                <ButtonLink href="/auth?mode=create&next=/app/requests/new" tone="secondary" size="lg">
                  Apply for the $99 Texas pilot
                </ButtonLink>
                <ButtonLink href="/trust" tone="ghost" size="lg">
                  See how OTDZEN protects buyers
                </ButtonLink>
              </div>
              <p className="text-sm leading-7 text-[var(--brand-slate)]">
                $99 Texas pilot: Not open yet. You can apply.
              </p>
            </div>

            <TrustBoundaryStrip />
          </div>
        </section>

        <section className="mx-auto max-w-[80rem] px-4 py-10 sm:px-6 lg:px-8 lg:py-16">
          <SampleTeardownPreview sourceSection="sample_teardown_demo" />
        </section>

        <section className="mx-auto max-w-[80rem] px-4 py-10 sm:px-6 lg:px-8 lg:py-16">
          <SectionHeader
            eyebrow="Fee flags"
            title="OTDZEN pulls the questionable lines into plain English."
            description="Each flag is sample-only, but the pattern is what matters: the buyer can see what is mandatory, optional, conditional, or too unclear to compare."
          />
          <div className="mt-8">
            <FeeFlagGrid />
          </div>
        </section>

        <section className="mx-auto grid max-w-[80rem] gap-5 px-4 py-10 sm:px-6 lg:grid-cols-[1.06fr_0.94fr] lg:px-8 lg:py-16">
          <LeaderboardPreview />
          <CounterDraftCard />
        </section>

        <section className="mx-auto max-w-[80rem] px-4 py-10 sm:px-6 lg:px-8 lg:py-16">
          <div className="grid gap-5 lg:grid-cols-[0.96fr_1.04fr]">
            <ApprovalWallMini />
            <FunnelCtaLadder />
          </div>
        </section>

        <section className="mx-auto max-w-[80rem] px-4 py-10 sm:px-6 lg:px-8 lg:py-16">
          <SectionHeader
            eyebrow="Sample teardown cards"
            title="Static scenarios show how quote problems become next questions."
            description="These are illustrative examples, not customer outcomes. They show the kinds of paperwork issues a clean OTD board makes easier to discuss."
          />
          <div className="mt-8 grid gap-5 md:grid-cols-2 xl:grid-cols-4">
            {sampleTeardown.scenarios.map((card) => (
              <SampleTeardownCard key={card.title} card={card} />
            ))}
          </div>
        </section>

        <section className="mx-auto max-w-[80rem] px-4 py-10 sm:px-6 lg:px-8 lg:py-16">
          <Surface tone="accent" padding="lg">
            <div className="grid gap-6 lg:grid-cols-[1fr_auto] lg:items-center">
              <div>
                <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
                  Try it on your quote before the dealer visit.
                </p>
                <h2 className="mt-3 text-3xl font-semibold text-[var(--brand-navy)]">
                  Upload the worksheet, email, screenshot, or pasted offer and get a cleaner OTD
                  breakdown.
                </h2>
                <p className="mt-4 max-w-3xl text-sm leading-7 text-[var(--brand-slate)]">
                  No dealer kickbacks. No hidden contact sharing. No money, credit, identity,
                  trade/title, contract, or signature move without buyer approval.
                </p>
              </div>
              <MarketingTrackedLink
                href="/audit"
                eventName={growthEvents.SAMPLE_TEARDOWN_UPLOAD_CLICK}
                eventProperties={{
                  cta_label: "Upload my quote",
                  route: "/sample-teardown",
                  source_section: "final_cta",
                }}
                size="lg"
              >
                Upload my quote
                <ArrowRight className="h-4 w-4" />
              </MarketingTrackedLink>
            </div>
          </Surface>
        </section>

        <section className="mx-auto max-w-[80rem] px-4 py-8 sm:px-6 lg:px-8 lg:py-12">
          <ReferralCta />
        </section>
      </main>

      <MarketingFooter />
    </div>
  );
}
