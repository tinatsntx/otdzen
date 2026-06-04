import type { Metadata } from "next";
import Link from "next/link";
import {
  ArrowRight,
  BadgeCheck,
  KeyRound,
  LockKeyhole,
  MessagesSquare,
  ShieldCheck,
  Sparkles,
  Upload,
  Waypoints,
} from "lucide-react";
import { ArticleCard } from "@/components/ArticleCard";
import BrandMark from "@/components/BrandMark";
import { FoundingAccessForm } from "@/components/FoundingAccessForm";
import { JsonLd } from "@/components/JsonLd";
import { MarketingFooter } from "@/components/MarketingFooter";
import { MarketingHeader } from "@/components/MarketingHeader";
import { getFeaturedArticles } from "@/lib/articles";
import { launchPricing, publicLaunchPricingPackages } from "@/lib/launch-pricing";
import { buildPageMetadata } from "@/lib/seo";
import { buildSoftwareApplicationJsonLd } from "@/lib/structured-data";
import {
  ButtonLink,
  FeatureCard,
  InfoCard,
  SectionHeader,
  StatusChip,
  Surface,
} from "@otdzen/ui";

export const metadata: Metadata = buildPageMetadata({
  description:
    "OTDZEN helps car buyers get clean out-the-door quotes, catch dealer add-ons, negotiate digitally, and keep direct contact information private until they are ready.",
  path: "/",
  title: "OTDZEN - AI Car Buying Negotiation for Clean Out-the-Door Quotes",
});

const proofBullets = [
  "Run a real quote teardown before you create a buyer account",
  "Compare dealers on the number that matters: total OTD",
  "See fee flags before you ever step into the finance office",
  "Approve only the moments that involve money, credit, paperwork, or signature",
];

const workflowSteps = [
  {
    step: "01",
    title: "Audit a real quote first",
    body: "Paste the dealer email or upload the screenshot, PDF, or forwarded message to see whether the written OTD is actually clean.",
  },
  {
    step: "02",
    title: "Get clean quote structure",
    body: "Pricing, fees, and conditions are normalized into something you can compare without guessing what the dealer buried.",
  },
  {
    step: "03",
    title: "Let Autopilot negotiate digitally",
    body: "Dealer replies stay in structured, trackable threads while OTDZEN pushes for a clean number instead of teaser pricing.",
  },
  {
    step: "04",
    title: "Approve only what matters",
    body: "Money, credit, identity, title, and signature moments stay explicitly buyer-controlled.",
  },
];

const launchPathSteps = [
  "Upload quote",
  "See clean OTD",
  "Save audit link",
  "Create workspace",
  "Start Autopilot when ready",
];

const trustModules = [
  {
    title: "Clean OTD, not gimmick pricing",
    body: "OTDZEN ranks quotes on the real out-the-door number instead of low sale-price bait.",
  },
  {
    title: "Fee flags and suspicious line items",
    body: "Doc fees, mandatory add-ons, and unclear charges are pulled forward before they become a finance-office surprise.",
  },
  {
    title: "Masked dealer communication",
    body: "Your direct contact details stay protected until you decide it is time to move forward.",
  },
  {
    title: "Buyer approval wall",
    body: "The system can negotiate and compare, but it does not cross money, credit, identity, or signature boundaries without you.",
  },
  {
    title: "Audit trail and quote evidence",
    body: "Messages, pricing changes, and approvals remain attributable and reviewable instead of disappearing into a chatbot transcript.",
  },
];

export default async function LandingPage() {
  const featuredArticles = await getFeaturedArticles();

  return (
    <div className="pb-16">
      <JsonLd data={buildSoftwareApplicationJsonLd()} />
      <MarketingHeader activeSection="home" />

      <main>
        <section className="mx-auto grid max-w-[80rem] gap-12 px-4 pb-16 pt-12 sm:px-6 lg:grid-cols-[minmax(0,1.08fr)_minmax(0,0.92fr)] lg:px-8 lg:pb-24 lg:pt-20">
          <div className="space-y-8">
            <div className="space-y-5">
              <BrandMark
                className="h-20 w-auto max-w-full sm:h-24 lg:h-28"
                priority
                title="OTDZEN - Let AI haggle. You drive."
                variant="horizontal"
              />
              <StatusChip tone="info">Protected contact info. Clean OTD. Buyer approvals.</StatusChip>
            </div>
            <div className="space-y-6">
              <h1 className="max-w-3xl text-5xl font-semibold leading-[0.95] tracking-tight text-[var(--brand-navy)] sm:text-6xl lg:text-7xl">
                Let AI haggle. You drive.
              </h1>
              <p className="max-w-2xl text-lg leading-8 text-[var(--brand-slate)] sm:text-xl">
                OTDZEN gets clean out-the-door quotes, catches dealer add-ons, and negotiates
                digitally while keeping your direct contact info private until you&apos;re ready.
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-3">
              <ButtonLink href="/audit" size="lg">
                Upload my quote
              </ButtonLink>
              <ButtonLink href="/auth?next=/app/requests/new" tone="secondary" size="lg">
                Start Autopilot Buy
              </ButtonLink>
              <Link
                href="/articles"
                className="inline-flex items-center gap-2 text-sm font-medium text-[var(--brand-navy)] transition hover:text-[var(--brand-teal)]"
              >
                Browse buyer guides
                <ArrowRight className="h-4 w-4" />
              </Link>
            </div>

            <Surface tone="muted" padding="md">
              <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
                Public launch path
              </p>
              <ol className="mt-4 grid gap-3 text-sm leading-7 text-[var(--brand-slate)] sm:grid-cols-5">
                {launchPathSteps.map((step, index) => (
                  <li key={step} className="flex items-start gap-2">
                    <span className="font-semibold text-[var(--brand-navy)]">{index + 1}.</span>
                    <span>{step}</span>
                  </li>
                ))}
              </ol>
            </Surface>

            <div className="grid gap-3 sm:grid-cols-3">
              {proofBullets.map((bullet) => (
                <Surface key={bullet} tone="muted" padding="sm" className="h-full">
                  <div className="flex items-start gap-3">
                    <BadgeCheck className="mt-0.5 h-5 w-5 shrink-0 text-[var(--brand-teal)]" />
                    <p className="text-sm leading-7 text-[var(--brand-slate)]">{bullet}</p>
                  </div>
                </Surface>
              ))}
            </div>
          </div>

          <div className="relative">
            <div className="absolute inset-x-8 top-8 h-40 rounded-full bg-[rgba(18,181,203,0.12)] blur-3xl" />
            <Surface tone="accent" padding="lg" className="relative overflow-hidden">
              <BrandMark
                className="pointer-events-none absolute -right-8 -top-8 h-32 w-32 opacity-[0.08] sm:h-44 sm:w-44"
                title=""
              />
              <div className="grid gap-4 sm:grid-cols-2">
                <HeroSignal
                  icon={<Upload className="h-5 w-5" />}
                  label="Quote intake"
                  value="Email, PDF, or pasted offer"
                />
                <HeroSignal
                  icon={<Waypoints className="h-5 w-5" />}
                  label="Negotiation mode"
                  value="Structured dealer threads"
                />
                <HeroSignal
                  icon={<LockKeyhole className="h-5 w-5" />}
                  label="Identity policy"
                  value="Masked until buyer release"
                />
                <HeroSignal
                  icon={<ShieldCheck className="h-5 w-5" />}
                  label="Approval model"
                  value="Money and signature gated"
                />
              </div>

              <div className="mt-6 space-y-4">
                <Surface tone="default" padding="md" className="rounded-[1.5rem]">
                  <div className="flex items-start justify-between gap-4">
                    <div>
                      <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-slate)]">
                        Compare offers
                      </p>
                      <h2 className="mt-2 text-xl font-semibold text-[var(--brand-navy)]">
                        Camry XSE AWD request
                      </h2>
                    </div>
                    <StatusChip tone="success">Best clean offer</StatusChip>
                  </div>
                  <div className="mt-5 grid gap-3">
                    <QuotePreview dealer="North City Toyota" quoted="$41,980" clean="$40,860" flags="Clear" highlight />
                    <QuotePreview dealer="River Bend Toyota" quoted="$42,490" clean="$41,720" flags="$495 add-on" />
                    <QuotePreview dealer="West Loop Toyota" quoted="$42,640" clean="$42,110" flags="$399 add-on" />
                  </div>
                </Surface>

                <div className="grid gap-4 sm:grid-cols-[1.1fr_0.9fr]">
                  <Surface tone="default" padding="md" className="rounded-[1.5rem]">
                    <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-slate)]">
                      Approval needed
                    </p>
                    <p className="mt-3 text-lg font-semibold text-[var(--brand-navy)]">
                      Dealer wants a refundable deposit to hold inbound inventory.
                    </p>
                    <p className="mt-2 text-sm leading-7 text-[var(--brand-slate)]">
                      OTDZEN explains the request, what changes if you approve it, and what happens
                      if you wait.
                    </p>
                  </Surface>
                  <Surface tone="muted" padding="md" className="rounded-[1.5rem]">
                    <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-slate)]">
                      Conversation summary
                    </p>
                    <div className="mt-4 space-y-3 text-sm leading-7 text-[var(--brand-slate)]">
                      <p>Dealer reduced add-ons after fee challenge.</p>
                      <p>Target OTD is now within $360 of buyer threshold.</p>
                      <p>Next step is buyer approval, not another back-and-forth.</p>
                    </div>
                  </Surface>
                </div>
              </div>
            </Surface>
          </div>
        </section>

        <section id="how-it-works" className="mx-auto max-w-[80rem] px-4 py-16 sm:px-6 lg:px-8 lg:py-24">
          <SectionHeader
            eyebrow="How it works"
            title="A calmer buying workflow with one obvious next step."
            description="OTDZEN does the repetitive dealer work, keeps the economics comparable, and leaves the consequential approvals with the buyer."
          />
          <div className="mt-10 grid gap-5 lg:grid-cols-4">
            {workflowSteps.map((step) => (
              <Surface key={step.step} tone="default" padding="md" className="h-full">
                <p className="text-sm font-semibold uppercase tracking-[0.2em] text-[var(--brand-teal)]">
                  {step.step}
                </p>
                <h3 className="mt-4 text-2xl font-semibold text-[var(--brand-navy)]">{step.title}</h3>
                <p className="mt-4 text-sm leading-7 text-[var(--brand-slate)]">{step.body}</p>
              </Surface>
            ))}
          </div>
        </section>

        <section id="trust" className="mx-auto max-w-[80rem] px-4 py-16 sm:px-6 lg:px-8 lg:py-24">
          <SectionHeader
            eyebrow="Trust"
            title="Evidence-backed buying, not chatbot theater."
            description="The product differentiates by making commercial reality clearer: clean totals, visible flags, protected identity, and approvals that stay explicit."
          />
          <div className="mt-10 grid gap-5 lg:grid-cols-[1.1fr_0.9fr]">
            <div className="grid gap-5 md:grid-cols-2">
              {trustModules.slice(0, 4).map((module) => (
                <FeatureCard
                  key={module.title}
                  icon={<Sparkles className="h-5 w-5" />}
                  title={module.title}
                  body={module.body}
                />
              ))}
            </div>
            <InfoCard
              title={trustModules[4].title}
              body={trustModules[4].body}
              action={
                <div className="flex flex-wrap gap-2">
                  <StatusChip tone="success">Quote evidence</StatusChip>
                  <StatusChip tone="warning">Fee flag detail</StatusChip>
                  <StatusChip tone="info">Approval history</StatusChip>
                </div>
              }
              className="min-h-full"
            />
          </div>
          <div className="mt-6">
            <ButtonLink href="/trust" tone="secondary" size="sm">
              Open Trust Center
            </ButtonLink>
          </div>
        </section>

        <section id="product" className="mx-auto max-w-[80rem] px-4 py-16 sm:px-6 lg:px-8 lg:py-24">
          <SectionHeader
            eyebrow="Product preview"
            title="The buyer workspace is a serious operating system for buying."
            description="OTDZEN is not a generic chat box. The flagship surfaces are compare, approvals, conversation tracking, and auditable quote structure."
          />
          <div className="mt-10 grid gap-5 lg:grid-cols-[1.05fr_0.95fr]">
            <Surface tone="default" padding="lg">
              <div className="overflow-x-auto">
                <div className="grid min-w-[44rem] gap-4">
                  <div className="grid grid-cols-[1.3fr_repeat(4,minmax(0,1fr))] gap-3 text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-slate)]">
                    <span>Dealer</span>
                    <span className="text-right">Sale</span>
                    <span className="text-right">Add-ons</span>
                    <span className="text-right">Doc fee</span>
                    <span className="text-right">Total OTD</span>
                  </div>
                  {[
                    ["North City Toyota", "$38,420", "$0", "$387", "$40,860"],
                    ["River Bend Toyota", "$38,995", "$495", "$387", "$41,720"],
                    ["West Loop Toyota", "$39,110", "$399", "$422", "$42,110"],
                  ].map((row, index) => (
                    <div
                      key={row[0]}
                      className={`grid grid-cols-[1.3fr_repeat(4,minmax(0,1fr))] items-center gap-3 rounded-[1.4rem] border px-4 py-4 text-sm ${
                        index === 0
                          ? "border-[rgba(18,181,203,0.2)] bg-[rgba(18,181,203,0.08)]"
                          : "border-[var(--border-soft)] bg-[var(--surface-ice)]"
                      }`}
                    >
                      <div>
                        <p className="font-semibold text-[var(--brand-navy)]">{row[0]}</p>
                        <p className="mt-1 text-xs text-[var(--brand-slate)]">
                          {index === 0 ? "Best clean offer" : "Comparable quote"}
                        </p>
                      </div>
                      <span className="text-right text-[var(--brand-slate)]">{row[1]}</span>
                      <span className="text-right text-[var(--brand-slate)]">{row[2]}</span>
                      <span className="text-right text-[var(--brand-slate)]">{row[3]}</span>
                      <span className="text-right text-lg font-semibold text-[var(--brand-navy)]">{row[4]}</span>
                    </div>
                  ))}
                </div>
              </div>
            </Surface>

            <div className="grid gap-5">
              <Surface tone="muted" padding="md">
                <div className="flex items-center gap-3">
                  <MessagesSquare className="h-5 w-5 text-[var(--brand-teal)]" />
                  <h3 className="text-lg font-semibold text-[var(--brand-navy)]">Conversation tracking</h3>
                </div>
                <p className="mt-3 text-sm leading-7 text-[var(--brand-slate)]">
                  Dealer replies stay attached to pricing context instead of floating as raw chat.
                </p>
              </Surface>
              <Surface tone="muted" padding="md">
                <div className="flex items-center gap-3">
                  <ShieldCheck className="h-5 w-5 text-[var(--brand-teal)]" />
                  <h3 className="text-lg font-semibold text-[var(--brand-navy)]">Approval center</h3>
                </div>
                <p className="mt-3 text-sm leading-7 text-[var(--brand-slate)]">
                  Every high-risk request explains what changes if you approve, decline, or wait.
                </p>
              </Surface>
              <Surface tone="muted" padding="md">
                <div className="flex items-center gap-3">
                  <Upload className="h-5 w-5 text-[var(--brand-teal)]" />
                  <h3 className="text-lg font-semibold text-[var(--brand-navy)]">Quote detail</h3>
                </div>
                <p className="mt-3 text-sm leading-7 text-[var(--brand-slate)]">
                  Uploaded artifacts become normalized pricing lines with evidence instead of unreadable PDF screenshots.
                </p>
              </Surface>
            </div>
          </div>
        </section>

        <section id="articles" className="mx-auto max-w-[80rem] px-4 py-16 sm:px-6 lg:px-8 lg:py-24">
          <SectionHeader
            eyebrow="Buyer guides"
            title="Practical articles for cleaner pricing, calmer negotiation, and smarter decisions."
            description="The OTDZEN article library turns the same buyer-side principles in the product into concrete how-tos you can use before you contact a dealer or sign paperwork."
            actions={
              <ButtonLink href="/articles" tone="secondary">
                See all articles
              </ButtonLink>
            }
          />
          <div className="mt-10 grid gap-5 lg:grid-cols-3">
            {featuredArticles.map((article, index) => (
              <ArticleCard
                key={article.slug}
                article={article}
                featured={index === 0}
              />
            ))}
          </div>
        </section>

        <section id="pricing" className="mx-auto max-w-[80rem] px-4 py-16 sm:px-6 lg:px-8 lg:py-24">
          <SectionHeader
            eyebrow="Pricing"
            title="Start free. Pay once only if this car is worth chasing."
            description={`${launchPricing.headline} ${launchPricing.subheadline} Every package is buyer-paid, dealer-independent, and guarded by explicit buyer approvals.`}
          />
          <div className="mt-6 flex flex-wrap gap-2">
            {launchPricing.assurances.map((assurance) => (
              <StatusChip key={assurance} tone="info">
                {assurance}
              </StatusChip>
            ))}
          </div>
          <div className="mt-10 grid gap-5 lg:grid-cols-4">
            {publicLaunchPricingPackages.map((tier) => (
              <Surface key={tier.id} tone={tier.is_primary ? "accent" : "default"} padding="lg">
                <p className="text-sm font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
                  {tier.name}
                </p>
                <p className="mt-4 text-3xl font-semibold text-[var(--brand-navy)]">{tier.price_label}</p>
                <p className="mt-2 text-xs font-semibold uppercase tracking-[0.16em] text-[var(--brand-slate)]">
                  {tier.billing_label}
                </p>
                <p className="mt-4 text-sm leading-7 text-[var(--brand-slate)]">{tier.short_description}</p>
                <ul className="mt-5 space-y-2 text-sm leading-7 text-[var(--brand-slate)]">
                  {tier.included.map((item) => (
                    <li key={item} className="rounded-[1rem] border border-[var(--border-soft)] bg-white/70 px-3 py-2">
                      {item}
                    </li>
                  ))}
                </ul>
                <div className="mt-6">
                  <ButtonLink href={tier.href} tone={tier.is_primary ? "primary" : "secondary"} fullWidth>
                    {tier.cta_label}
                  </ButtonLink>
                </div>
              </Surface>
            ))}
          </div>
          <FoundingAccessForm packages={publicLaunchPricingPackages} />
          <p className="mt-6 max-w-3xl text-sm leading-7 text-[var(--brand-slate)]">
            Complex lease, trade-payoff, extra-paperwork, or larger-dealer-set work is reserved
            for a later optional add-on. Pricing v0 does not add checkout or payment-provider code.
          </p>
        </section>
      </main>

      <MarketingFooter />
      <div className="mx-auto flex max-w-[80rem] justify-end px-4 pb-3 pt-2 sm:px-6 lg:px-8">
        <Link
          href="/access?next=/app"
          aria-label="Secure access"
          title="Secure access"
          className="inline-flex h-8 w-8 items-center justify-center rounded-full text-[color:rgba(99,114,139,0.34)] transition hover:text-[color:rgba(12,21,48,0.68)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--brand-teal)]"
        >
          <KeyRound className="h-3.5 w-3.5" />
          <span className="sr-only">Secure access</span>
        </Link>
      </div>
    </div>
  );
}

function HeroSignal({
  icon,
  label,
  value,
}: {
  icon: React.ReactNode;
  label: string;
  value: string;
}) {
  return (
    <div className="rounded-[1.35rem] border border-[var(--border-soft)] bg-white px-4 py-4 shadow-[0_14px_30px_rgba(15,23,42,0.05)]">
      <div className="flex items-center gap-3">
        <div className="flex h-10 w-10 items-center justify-center rounded-2xl bg-[var(--surface-muted)] text-[var(--brand-teal)]">
          {icon}
        </div>
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--brand-slate)]">
            {label}
          </p>
          <p className="mt-1 text-sm font-medium text-[var(--brand-navy)]">{value}</p>
        </div>
      </div>
    </div>
  );
}

function QuotePreview({
  dealer,
  quoted,
  clean,
  flags,
  highlight = false,
}: {
  dealer: string;
  quoted: string;
  clean: string;
  flags: string;
  highlight?: boolean;
}) {
  return (
    <div
      className={`grid gap-3 rounded-[1.25rem] border px-4 py-3 text-sm md:grid-cols-[1.2fr_repeat(3,minmax(0,1fr))] md:items-center ${
        highlight
          ? "border-[rgba(18,181,203,0.2)] bg-[rgba(18,181,203,0.08)]"
          : "border-[var(--border-soft)] bg-[var(--surface-ice)]"
      }`}
    >
      <div>
        <p className="font-semibold text-[var(--brand-navy)]">{dealer}</p>
        {highlight ? (
          <StatusChip tone="success" className="mt-2">
            Best clean offer
          </StatusChip>
        ) : null}
      </div>
      <div className="md:text-right">
        <p className="text-[0.68rem] uppercase tracking-[0.16em] text-[var(--brand-slate)]">Quoted</p>
        <p className="mt-1 font-medium text-[var(--brand-navy)]">{quoted}</p>
      </div>
      <div className="md:text-right">
        <p className="text-[0.68rem] uppercase tracking-[0.16em] text-[var(--brand-slate)]">Clean OTD</p>
        <p className="mt-1 text-lg font-semibold text-[var(--brand-navy)]">{clean}</p>
      </div>
      <div className="md:text-right">
        <p className="text-[0.68rem] uppercase tracking-[0.16em] text-[var(--brand-slate)]">Flags</p>
        <p className="mt-1 font-medium text-[var(--brand-navy)]">{flags}</p>
      </div>
    </div>
  );
}
