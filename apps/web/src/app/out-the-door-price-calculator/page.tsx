import type { Metadata } from "next";
import { ArrowRight, Calculator, Upload } from "lucide-react";
import { JsonLd } from "@/components/JsonLd";
import { MarketingFooter } from "@/components/MarketingFooter";
import { MarketingHeader } from "@/components/MarketingHeader";
import { MarketingTrackedLink } from "@/components/marketing/MarketingTrackedLink";
import { OtdCalculator } from "@/components/marketing/OtdCalculator";
import { TrustBoundaryStrip } from "@/components/marketing/SampleTeardownPreview";
import { growthEvents } from "@/lib/growth-events";
import { sampleTeardown } from "@/lib/marketing/sampleTeardown";
import { buildPageMetadata } from "@/lib/seo";
import { buildBreadcrumbJsonLd } from "@/lib/structured-data";
import { SectionHeader, Surface } from "@otdzen/ui";

export const metadata: Metadata = buildPageMetadata({
  description:
    "Estimate a car's out-the-door price and upload a dealer quote for a clean OTD breakdown.",
  path: "/out-the-door-price-calculator",
  title: "Out-the-Door Price Calculator | OTDZEN",
});

const whyOtdMatters = [
  {
    title: "Monthly payment is not the deal",
    body: "A lower payment can hide a longer term, extra products, rate assumptions, and finance-office surprises.",
  },
  {
    title: "Dealer-controlled fees need daylight",
    body: "Add-ons, doc fees, bundles, and other fees should be visible before you compare offers.",
  },
  {
    title: "The written quote still matters",
    body: "Calculator math is only an estimate. The actual quote lets OTDZEN flag conditions and missing lines.",
  },
];

export default function OutTheDoorPriceCalculatorPage() {
  return (
    <div className="pb-16">
      <JsonLd
        data={buildBreadcrumbJsonLd([
          { name: "Home", path: "/" },
          { name: "Out-the-Door Price Calculator", path: "/out-the-door-price-calculator" },
        ])}
      />
      <MarketingHeader activeSection="home" />

      <main>
        <section className="mx-auto max-w-[80rem] px-4 pb-10 pt-12 sm:px-6 lg:px-8 lg:pb-16 lg:pt-16">
          <div className="grid gap-10 lg:grid-cols-[0.9fr_1.1fr] lg:items-center">
            <div className="space-y-6">
              <p className="text-[0.72rem] font-semibold uppercase tracking-[0.22em] text-[var(--brand-teal)]">
                OUT-THE-DOOR PRICE CALCULATOR
              </p>
              <div className="space-y-4">
                <h1 className="text-4xl font-semibold tracking-tight text-[var(--brand-navy)] sm:text-5xl">
                  Estimate the real price before the dealership visit.
                </h1>
                <p className="max-w-3xl text-base leading-8 text-[var(--brand-slate)] sm:text-lg">
                  Add sale price, fees, taxes, registration, add-ons, and rebates to see why the
                  monthly payment is not the deal.
                </p>
              </div>
              <div className="flex flex-wrap gap-3">
                <MarketingTrackedLink
                  href="/audit"
                  eventName={growthEvents.OTD_CALCULATOR_UPLOAD_CLICK}
                  eventProperties={{
                    cta_label: "Upload quote for clean OTD scan",
                    route: "/out-the-door-price-calculator",
                    source_section: "hero",
                  }}
                  size="lg"
                >
                  <Upload className="h-4 w-4" />
                  Upload quote for clean OTD scan
                </MarketingTrackedLink>
                <MarketingTrackedLink
                  href="/sample-teardown"
                  eventName={growthEvents.TEARDOWN_CARD_CLICK}
                  eventProperties={{
                    cta_label: "Run sample teardown",
                    route: "/out-the-door-price-calculator",
                    source_section: "hero",
                    sample_vehicle: sampleTeardown.vehicle,
                  }}
                  tone="secondary"
                  size="lg"
                >
                  Run sample teardown
                  <ArrowRight className="h-4 w-4" />
                </MarketingTrackedLink>
              </div>
            </div>

            <Surface tone="accent" padding="lg">
              <div className="flex items-start gap-4">
                <div className="rounded-2xl bg-white p-3 text-[var(--brand-teal)]">
                  <Calculator className="h-6 w-6" />
                </div>
                <div>
                  <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
                    Clean OTD estimate
                  </p>
                  <h2 className="mt-3 text-2xl font-semibold text-[var(--brand-navy)]">
                    Start with the math, then upload the quote for the flags.
                  </h2>
                  <p className="mt-3 text-sm leading-7 text-[var(--brand-slate)]">
                    This page is a utility, not a checkout or lead form. It helps you see the
                    structure of the deal before OTDZEN reads the actual paperwork.
                  </p>
                </div>
              </div>
              <div className="mt-6">
                <TrustBoundaryStrip />
              </div>
            </Surface>
          </div>
        </section>

        <section className="mx-auto max-w-[80rem] px-4 py-10 sm:px-6 lg:px-8 lg:py-16">
          <OtdCalculator />
          <p className="mt-4 max-w-4xl text-sm leading-7 text-[var(--brand-slate)]">
            This is an estimate, not tax, legal, or financing advice. Upload the actual quote for a cleaner breakdown.
          </p>
        </section>

        <section className="mx-auto max-w-[80rem] px-4 py-10 sm:px-6 lg:px-8 lg:py-16">
          <SectionHeader
            eyebrow="Why clean OTD comes first"
            title="The calculator shows the shape of the deal. The upload shows what to question."
            description="OTDZEN keeps comparison anchored to the complete out-the-door price while keeping sensitive next steps approval-gated."
          />
          <div className="mt-8 grid gap-5 lg:grid-cols-3">
            {whyOtdMatters.map((item) => (
              <Surface key={item.title} tone="default" padding="md" className="h-full">
                <h2 className="text-lg font-semibold text-[var(--brand-navy)]">{item.title}</h2>
                <p className="mt-3 text-sm leading-7 text-[var(--brand-slate)]">{item.body}</p>
              </Surface>
            ))}
          </div>
        </section>

        <section className="mx-auto max-w-[80rem] px-4 py-10 sm:px-6 lg:px-8 lg:py-16">
          <Surface tone="accent" padding="lg">
            <div className="grid gap-6 lg:grid-cols-[1fr_auto] lg:items-center">
              <div>
                <h2 className="text-3xl font-semibold text-[var(--brand-navy)]">
                  Have a written quote already?
                </h2>
                <p className="mt-4 max-w-3xl text-sm leading-7 text-[var(--brand-slate)]">
                  Upload the worksheet, email, screenshot, or pasted offer. OTDZEN separates the
                  lines, flags add-ons and conditions, and keeps approval boundaries visible.
                </p>
              </div>
              <MarketingTrackedLink
                href="/audit"
                eventName={growthEvents.OTD_CALCULATOR_UPLOAD_CLICK}
                eventProperties={{
                  cta_label: "Upload quote for clean OTD scan",
                  route: "/out-the-door-price-calculator",
                  source_section: "final_cta",
                }}
                size="lg"
              >
                Upload quote for clean OTD scan
                <ArrowRight className="h-4 w-4" />
              </MarketingTrackedLink>
            </div>
          </Surface>
        </section>
      </main>

      <MarketingFooter />
    </div>
  );
}
