import type { Metadata } from "next";
import Link from "next/link";
import { ArrowRight, BadgeHelp, Flag, Upload } from "lucide-react";
import { JsonLd } from "@/components/JsonLd";
import { MarketingFooter } from "@/components/MarketingFooter";
import { MarketingHeader } from "@/components/MarketingHeader";
import { MarketingTrackedLink } from "@/components/marketing/MarketingTrackedLink";
import { MarketingViewTracker } from "@/components/marketing/MarketingViewTracker";
import { FeeFlagCard, TrustBoundaryStrip } from "@/components/marketing/SampleTeardownPreview";
import { growthEvents } from "@/lib/growth-events";
import { sampleTeardown } from "@/lib/marketing/sampleTeardown";
import { buildPageMetadata } from "@/lib/seo";
import { buildBreadcrumbJsonLd } from "@/lib/structured-data";
import { SectionHeader, StatusChip, Surface } from "@otdzen/ui";

export const metadata: Metadata = buildPageMetadata({
  description:
    "Upload a dealer quote and see add-ons, conditions, and unclear fees before the dealership visit.",
  path: "/dealer-fee-checker",
  title: "Dealer Fee Checker | OTDZEN",
});

const feeCategories = [
  {
    title: "Doc fee",
    body: "A dealer documentation or processing fee. Include it in the OTD comparison even when it cannot be negotiated.",
  },
  {
    title: "Dealer-installed accessories",
    body: "Accessories, packages, or products added by the store. Ask what is optional and what can be removed before delivery.",
  },
  {
    title: "Protection package",
    body: "Paint, interior, key, wheel, theft, or similar products. Ask whether the quote can be written without non-mandatory add-ons.",
  },
  {
    title: "VIN etching",
    body: "A theft-deterrent product that may be bundled or presented late. Ask whether it is optional and separately priced.",
  },
  {
    title: "Nitrogen/tint bundles",
    body: "Common dealer-controlled bundles. Ask for itemized pricing and whether each item can be declined.",
  },
  {
    title: "Finance-conditioned rebates",
    body: "Discounts that may require dealer financing, a specific lender, or eligibility proof. Confirm the condition in writing.",
  },
  {
    title: "Tax, title, registration",
    body: "Government and filing estimates. They may be required, but they should still be itemized so the total is comparable.",
  },
];

const legend = [
  {
    label: "Mandatory",
    body: "Required government or state-specific line once verified.",
    tone: "success" as const,
  },
  {
    label: "Optional",
    body: "Buyer can usually ask for the quote without it.",
    tone: "info" as const,
  },
  {
    label: "Suspicious",
    body: "Dealer-controlled, late, bundled, or inconsistent with the quote.",
    tone: "warning" as const,
  },
  {
    label: "Unclear",
    body: "Needs written clarification before comparing.",
    tone: "danger" as const,
  },
];

const faq = [
  {
    question: "Can OTDZEN tell me whether every fee is legal?",
    answer:
      "No. OTDZEN is not legal, tax, or financing advice. It helps you organize the quote, flag unclear lines, and ask for a written itemized OTD total.",
  },
  {
    question: "Should I compare the monthly payment or the OTD price?",
    answer:
      "Compare the clean out-the-door price first. Monthly payments can hide term length, add-ons, rate assumptions, and finance-office products.",
  },
  {
    question: "Does uploading a quote contact the dealer?",
    answer:
      "No. The public audit is buyer-side. Nothing is sent to a dealer unless you later choose a workflow that asks for your explicit approval.",
  },
];

export default function DealerFeeCheckerPage() {
  return (
    <div className="pb-16">
      <MarketingViewTracker
        eventName={growthEvents.DEALER_FEE_CHECKER_VIEW}
        eventProperties={{
          route: "/dealer-fee-checker",
          source_section: "page_view",
        }}
      />
      <JsonLd
        data={buildBreadcrumbJsonLd([
          { name: "Home", path: "/" },
          { name: "Dealer Fee Checker", path: "/dealer-fee-checker" },
        ])}
      />
      <MarketingHeader activeSection="home" />

      <main>
        <section className="mx-auto max-w-[80rem] px-4 pb-10 pt-12 sm:px-6 lg:px-8 lg:pb-16 lg:pt-16">
          <div className="grid gap-10 lg:grid-cols-[0.92fr_1.08fr] lg:items-center">
            <div className="space-y-6">
              <p className="text-[0.72rem] font-semibold uppercase tracking-[0.22em] text-[var(--brand-teal)]">
                DEALER FEE CHECKER
              </p>
              <div className="space-y-4">
                <h1 className="text-4xl font-semibold tracking-tight text-[var(--brand-navy)] sm:text-5xl">
                  Check dealer fees before they become your deal.
                </h1>
                <p className="max-w-3xl text-base leading-8 text-[var(--brand-slate)] sm:text-lg">
                  Upload a quote, worksheet, email, or screenshot. OTDZEN flags add-ons,
                  conditions, and unclear line items so you know what to question next.
                </p>
              </div>
              <div className="flex flex-wrap gap-3">
                <MarketingTrackedLink
                  href="/audit"
                  eventName={growthEvents.DEALER_FEE_CHECKER_UPLOAD_CLICK}
                  eventProperties={{
                    cta_label: "Upload my quote",
                    route: "/dealer-fee-checker",
                    source_section: "hero",
                  }}
                  size="lg"
                >
                  <Upload className="h-4 w-4" />
                  Upload my quote
                </MarketingTrackedLink>
                <MarketingTrackedLink
                  href="/sample-teardown"
                  eventName={growthEvents.TEARDOWN_CARD_CLICK}
                  eventProperties={{
                    cta_label: "Run sample teardown",
                    route: "/dealer-fee-checker",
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
              <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
                Sample fee flag
              </p>
              <div className="mt-5">
                <FeeFlagCard flag={sampleTeardown.flags[0]} />
              </div>
              <p className="mt-4 text-sm leading-7 text-[var(--brand-slate)]">
                Sample-only numbers. Upload the actual quote when you want OTDZEN to separate the
                written lines and conditions in your paperwork.
              </p>
            </Surface>
          </div>
        </section>

        <section className="mx-auto max-w-[80rem] px-4 py-10 sm:px-6 lg:px-8 lg:py-16">
          <SectionHeader
            eyebrow="Plain-English fee categories"
            title="Know which lines deserve a question before the finance office."
            description="A fee is not automatically bad. The problem is when mandatory, optional, conditional, and unclear lines are mixed together."
          />
          <div className="mt-8 grid gap-5 md:grid-cols-2 xl:grid-cols-3">
            {feeCategories.map((category) => (
              <Surface key={category.title} tone="default" padding="md" className="h-full">
                <div className="flex items-start gap-3">
                  <div className="rounded-2xl bg-[rgba(18,181,203,0.12)] p-2 text-[var(--brand-teal)]">
                    <Flag className="h-5 w-5" />
                  </div>
                  <div>
                    <h2 className="text-lg font-semibold text-[var(--brand-navy)]">
                      {category.title}
                    </h2>
                    <p className="mt-3 text-sm leading-7 text-[var(--brand-slate)]">
                      {category.body}
                    </p>
                  </div>
                </div>
              </Surface>
            ))}
          </div>
        </section>

        <section className="mx-auto max-w-[80rem] px-4 py-10 sm:px-6 lg:px-8 lg:py-16">
          <div className="grid gap-5 lg:grid-cols-[0.98fr_1.02fr]">
            <Surface tone="muted" padding="lg">
              <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
                Fee flag legend
              </p>
              <h2 className="mt-3 text-2xl font-semibold text-[var(--brand-navy)]">
                Mandatory, optional, suspicious, or unclear.
              </h2>
              <div className="mt-6 grid gap-3 sm:grid-cols-2">
                {legend.map((item) => (
                  <div key={item.label} className="rounded-[1rem] border border-[var(--border-soft)] bg-white p-4">
                    <StatusChip tone={item.tone}>{item.label}</StatusChip>
                    <p className="mt-3 text-sm leading-7 text-[var(--brand-slate)]">{item.body}</p>
                  </div>
                ))}
              </div>
            </Surface>
            <TrustBoundaryStrip />
          </div>
        </section>

        <section className="mx-auto max-w-[80rem] px-4 py-10 sm:px-6 lg:px-8 lg:py-16">
          <SectionHeader
            eyebrow="FAQ"
            title="Short answers before you upload."
            description="The fee checker is a buyer-side audit helper. It organizes the written quote and keeps risky next steps approval-gated."
          />
          <div className="mt-8 grid gap-5 lg:grid-cols-3">
            {faq.map((item) => (
              <Surface key={item.question} tone="default" padding="md" className="h-full">
                <div className="flex items-start gap-3">
                  <BadgeHelp className="mt-1 h-5 w-5 shrink-0 text-[var(--brand-teal)]" />
                  <div>
                    <h2 className="text-lg font-semibold text-[var(--brand-navy)]">
                      {item.question}
                    </h2>
                    <p className="mt-3 text-sm leading-7 text-[var(--brand-slate)]">
                      {item.answer}
                    </p>
                  </div>
                </div>
              </Surface>
            ))}
          </div>
        </section>

        <section className="mx-auto max-w-[80rem] px-4 py-10 sm:px-6 lg:px-8 lg:py-16">
          <Surface tone="accent" padding="lg">
            <div className="grid gap-6 lg:grid-cols-[1fr_auto] lg:items-center">
              <div>
                <h2 className="text-3xl font-semibold text-[var(--brand-navy)]">
                  Upload the quote before the dealer visit.
                </h2>
                <p className="mt-4 max-w-3xl text-sm leading-7 text-[var(--brand-slate)]">
                  OTDZEN turns a dealer worksheet, email, screenshot, or pasted offer into a clean
                  OTD breakdown with fee flags and the next question to ask.
                </p>
                <p className="mt-3 text-sm font-semibold text-[var(--brand-navy)]">
                  No dealer kickbacks. No hidden contact sharing. Sensitive actions stay approval-gated.
                </p>
              </div>
              <div className="flex flex-wrap gap-3 lg:justify-end">
                <MarketingTrackedLink
                  href="/audit"
                  eventName={growthEvents.DEALER_FEE_CHECKER_UPLOAD_CLICK}
                  eventProperties={{
                    cta_label: "Upload my quote",
                    route: "/dealer-fee-checker",
                    source_section: "final_cta",
                  }}
                  size="lg"
                >
                  Upload my quote
                </MarketingTrackedLink>
                <Link
                  href="/sample-teardown"
                  className="inline-flex min-h-12 items-center justify-center gap-2 rounded-full border border-[var(--border-soft)] bg-white px-6 text-base font-medium text-[var(--brand-navy)] transition hover:border-[var(--brand-navy)]/16 hover:bg-[var(--surface-muted)]"
                >
                  Run sample teardown
                  <ArrowRight className="h-4 w-4" />
                </Link>
              </div>
            </div>
          </Surface>
        </section>
      </main>

      <MarketingFooter />
    </div>
  );
}
