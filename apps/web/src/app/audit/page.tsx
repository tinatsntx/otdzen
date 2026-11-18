import type { Metadata } from "next";
import Link from "next/link";
import { JsonLd } from "@/components/JsonLd";
import PublicQuoteAuditWorkbench from "@/components/PublicQuoteAuditWorkbench";
import { MarketingFooter } from "@/components/MarketingFooter";
import { MarketingHeader } from "@/components/MarketingHeader";
import { PackageCheckoutButton } from "@/components/PackageCheckoutButton";
import { DealCheckIntent } from "@/components/marketing/DealCheckIntent";
import { DealCheckPricingDetails } from "@/components/marketing/DealCheckPricingDetails";
import { quoteAuditCopy } from "@/content/marketingCopy";
import { buildPageMetadata } from "@/lib/seo";
import { publicLaunchPricingPackages } from "@/lib/launch-pricing";
import { buildBreadcrumbJsonLd, buildServiceJsonLd } from "@/lib/structured-data";
import { ButtonLink, Surface } from "@otdzen/ui";

const auditPathSteps = [
  "Upload quote",
  "See clean OTD",
  "Save audit link",
  "Create workspace",
  "Apply for the $99 Texas pilot (not yet open)",
];

const proofChips = [
  "PDF",
  "Screenshot",
  "Dealer email",
  "Worksheet",
  "Pasted offer",
  "Clean OTD",
  "Fee flags",
  "Copyable reply",
];

export const metadata: Metadata = buildPageMetadata({
  description:
    "Upload a dealer quote or screenshot and see the clean out-the-door number, suspicious fees, and what to push back on next.",
  path: "/audit",
  title: "Free Dealer Quote Audit: Clean OTD, Fees, and Add-Ons | OTDZEN",
});

export default async function PublicQuoteAuditPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  // Resolve query state on the server so useSearchParams cannot replace the
  // entire form with a disabled Suspense shell on a cold visit.
  const params = await searchParams;
  const dealCheckPackage = publicLaunchPricingPackages.find((tier) => tier.id === "deal_check_pass");
  const pilotPackage = publicLaunchPricingPackages.find((tier) => tier.id === "autopilot_buy");
  const auditParams = new URLSearchParams();
  for (const key of ["session", "utm_source", "traffic_type"]) {
    const value = params[key];
    if (typeof value === "string") auditParams.set(key, value);
  }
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
        <section className="mx-auto max-w-[80rem] px-4 pb-8 pt-4 sm:px-6 sm:pt-10 lg:px-8 lg:pb-12 lg:pt-14">
          <div className="max-w-4xl space-y-2 sm:space-y-3">
            <p className="text-[0.68rem] font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)] sm:text-[0.72rem]">
              FREE DEALER QUOTE AUDIT · NO LOGIN FOR FIRST TEARDOWN
            </p>
            <h1 className="text-[1.82rem] font-semibold leading-[1.04] tracking-tight text-[var(--brand-navy)] min-[390px]:text-[2rem] sm:text-5xl">
              <span className="sm:hidden">Check your dealer quote before you walk in.</span>
              <span className="hidden sm:inline">
                Dealer quote in hand? Check the clean out-the-door price before you walk in.
              </span>
            </h1>
            <p className="max-w-3xl text-sm leading-6 text-[var(--brand-slate)] min-[390px]:text-base min-[390px]:leading-7 sm:text-lg sm:leading-8">
              <span className="sm:hidden">
                Upload or paste a dealer quote. OTDZEN flags add-ons, missing lines, and what to ask next.
              </span>
              <span className="hidden sm:inline">
                Upload a worksheet, email, screenshot, PDF, or paste the offer. OTDZEN flags add-ons,
                missing pricing lines, and the next question to ask the dealer.
              </span>
            </p>
          </div>

          <div className="mt-4 sm:mt-7">
            <PublicQuoteAuditWorkbench searchParamKey={auditParams.toString()} />
            <noscript>
              <p className="mt-4 text-sm">Enable JavaScript to run the audit, then <a href="/audit" className="underline">reload the audit</a>. Your quote has not been submitted.</p>
            </noscript>
          </div>

          <div className="mt-5 space-y-4">
            <p className="max-w-3xl text-sm font-semibold leading-7 text-[var(--brand-navy)]">
              {quoteAuditCopy.privacyNote}
            </p>
            <div className="flex flex-wrap gap-2">
              {proofChips.map((chip) => (
                <span
                  key={chip}
                  className="rounded-full border border-[var(--border-soft)] bg-white px-3 py-1.5 text-xs font-semibold text-[var(--brand-navy)] shadow-[0_4px_14px_rgba(15,23,42,0.04)]"
                >
                  {chip}
                </span>
              ))}
            </div>
            <Link
              href="#run-sample-teardown"
              className="inline-flex min-h-11 items-center rounded-lg border border-[var(--border-soft)] bg-white px-4 text-sm font-semibold text-[var(--brand-navy)] transition hover:border-[var(--brand-teal)] hover:text-[var(--brand-teal)]"
            >
              Run sample teardown
            </Link>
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
          {/* Reuse the corrected text; the existing raster still promises scans are free for pasted offers. */}
          {dealCheckPackage && pilotPackage ? (
            <DealCheckPricingDetails
              showSample={false}
              checkoutButton={
                <DealCheckIntent sourceSection="audit_deal_check_details">
                  <PackageCheckoutButton pricingPackage={dealCheckPackage} />
                </DealCheckIntent>
              }
              pilotButton={<PackageCheckoutButton pricingPackage={pilotPackage} tone="secondary" />}
            />
          ) : null}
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
