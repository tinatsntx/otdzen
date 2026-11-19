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
import { PackageCheckoutButton } from "@/components/PackageCheckoutButton";
import { JsonLd } from "@/components/JsonLd";
import { MarketingFooter } from "@/components/MarketingFooter";
import { MarketingHeader } from "@/components/MarketingHeader";
import { DealCheckIntent } from "@/components/marketing/DealCheckIntent";
import { DealCheckPricingDetails } from "@/components/marketing/DealCheckPricingDetails";
import { SampleTeardownPreview } from "@/components/marketing/SampleTeardownPreview";
import { homePageCopy } from "@/content/marketingCopy";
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
    "Upload your dealer quotes, catch added fees, and compare them on the clean out-the-door number. Then get counter suggestions you send yourself.",
  path: "/",
  title: "OTDZEN - Compare Dealer Quotes by Clean Out-the-Door Price",
});

export default async function LandingPage() {
  const featuredArticles = await getFeaturedArticles();
  const heroTrustPoints = [
    "No dealer kickbacks",
    "Private contact handoff",
    "Approval-gated sensitive steps",
  ];
  const signalIcons = [
    <Upload key="quote-scan" className="h-5 w-5" />,
    <ShieldCheck key="fee-flags" className="h-5 w-5" />,
    <Waypoints key="leaderboard" className="h-5 w-5" />,
    <LockKeyhole key="approval-gates" className="h-5 w-5" />,
  ];
  const heroWinner =
    homePageCopy.productMock.comparison.offers.find((offer) => offer.highlight) ??
    homePageCopy.productMock.comparison.offers[0];
  const dealCheckPackage = publicLaunchPricingPackages.find((tier) => tier.id === "deal_check_pass");
  const pilotPackage = publicLaunchPricingPackages.find((tier) => tier.id === "autopilot_buy");

  return (
    <div className="pb-16">
      <JsonLd data={buildSoftwareApplicationJsonLd()} />
      <MarketingHeader activeSection="home" />

      <main>
        <section className="mx-auto grid max-w-[80rem] gap-10 px-4 pb-10 pt-10 sm:px-6 lg:grid-cols-[minmax(0,0.96fr)_minmax(0,1.04fr)] lg:px-8 lg:pb-14 lg:pt-14">
          <div className="space-y-7">
            <StatusChip tone="info">{homePageCopy.hero.eyebrow}</StatusChip>
            <div className="space-y-5">
              <h1 className="max-w-3xl text-5xl font-semibold leading-[0.98] text-[var(--brand-navy)] sm:text-6xl lg:text-7xl">
                {homePageCopy.hero.headline}
              </h1>
              <div className="max-w-2xl border-l-4 border-[var(--brand-teal)] pl-5">
                <p className="text-2xl font-semibold leading-9 text-[var(--brand-navy)] sm:text-3xl sm:leading-10">
                  {homePageCopy.hero.subheadline}
                </p>
              </div>
              <p className="max-w-2xl text-sm leading-7 text-[var(--brand-slate)] sm:text-base">
                {homePageCopy.hero.body}
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-3">
              {dealCheckPackage ? (
                <DealCheckIntent sourceSection="home_hero">
                  <PackageCheckoutButton
                    pricingPackage={{ ...dealCheckPackage, cta_label: homePageCopy.hero.primaryCta.label }}
                    tone="primary"
                    size="lg"
                  />
                </DealCheckIntent>
              ) : null}
              <ButtonLink href={homePageCopy.hero.secondaryCta.href} tone="secondary" size="lg">
                {homePageCopy.hero.secondaryCta.label}
              </ButtonLink>
              <Link
                href={homePageCopy.hero.tertiaryCta.href}
                className="inline-flex items-center gap-2 text-sm font-medium text-[var(--brand-navy)] transition hover:text-[var(--brand-teal)]"
              >
                {homePageCopy.hero.tertiaryCta.label}
                <ArrowRight className="h-4 w-4" />
              </Link>
            </div>
            <div className="grid max-w-2xl gap-1 text-xs leading-6 text-[var(--brand-slate)] sm:text-sm">
              <p>{homePageCopy.hero.ctaBoundary.accountRequired}</p>
              <p>{homePageCopy.hero.ctaBoundary.dealCheckTerms}</p>
              <p>{homePageCopy.hero.ctaBoundary.pilotStatus}</p>
            </div>

            <div className="rounded-[1.35rem] border border-[rgba(18,181,203,0.22)] bg-[var(--surface-ice-soft)] p-5">
              <div className="grid gap-3 sm:grid-cols-3">
                {heroTrustPoints.map((point) => (
                  <div
                    key={point}
                    className="rounded-2xl border border-[rgba(18,181,203,0.18)] bg-white px-4 py-3 text-sm font-semibold text-[var(--brand-navy)]"
                  >
                    {point}
                  </div>
                ))}
              </div>
              <p className="mt-4 text-sm font-semibold leading-7 text-[var(--brand-navy)]">
                {homePageCopy.hero.trustRow}
              </p>
            </div>
          </div>

          <div className="relative">
            <div className="absolute inset-x-8 top-8 h-40 rounded-full bg-[rgba(18,181,203,0.12)] blur-3xl" />
            <Surface tone="accent" padding="lg" className="relative overflow-hidden">
              <BrandMark
                className="pointer-events-none absolute -right-8 -top-8 h-32 w-32 opacity-[0.08] sm:h-44 sm:w-44"
                title=""
              />
              <div className="flex flex-wrap items-start justify-between gap-4">
                <div>
                  <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-slate)]">
                    {homePageCopy.productMock.comparison.requestLabel}
                  </p>
                  <h2 className="mt-2 text-2xl font-semibold text-[var(--brand-navy)]">
                    {homePageCopy.productMock.comparison.heading}
                  </h2>
                </div>
                <StatusChip tone="info">{homePageCopy.productMock.comparison.badge}</StatusChip>
                <p className="mt-3 text-sm text-[var(--brand-slate)]">Illustrative reductions are hypothetical until confirmed in a revised dealer-written offer.</p>
              </div>

              <div className="mt-6 rounded-[1.4rem] bg-[var(--brand-navy)] p-5 text-white shadow-[0_24px_60px_rgba(12,21,48,0.18)]">
                <p className="text-xs font-semibold uppercase tracking-[0.18em] text-white/70">
                  Current clean winner
                </p>
                <div className="mt-3 flex flex-wrap items-end justify-between gap-4">
                  <div>
                    <p className="text-4xl font-semibold leading-none sm:text-5xl">{heroWinner.clean}</p>
                    <p className="mt-3 text-sm font-medium text-white/80">{heroWinner.dealer}</p>
                  </div>
                  <p className="rounded-full border border-white/18 bg-white/10 px-4 py-2 text-sm font-semibold">
                    {heroWinner.flags}
                  </p>
                </div>
              </div>

              <div className="mt-5 grid gap-4 sm:grid-cols-2">
                {homePageCopy.productMock.signals.map((signal, index) => (
                  <HeroSignal
                    key={signal.label}
                    icon={signalIcons[index]}
                    label={signal.label}
                    value={signal.value}
                  />
                ))}
              </div>

              <div className="mt-6 space-y-4">
                <Surface tone="default" padding="md" className="rounded-[1.5rem]">
                  <div className="grid gap-3">
                    {homePageCopy.productMock.comparison.offers.map((offer) => (
                      <QuotePreview
                        key={offer.dealer}
                        dealer={offer.dealer}
                        quoted={offer.quoted}
                        clean={offer.clean}
                        flags={offer.flags}
                        highlight={offer.highlight}
                      />
                    ))}
                  </div>
                </Surface>

                <div className="grid gap-4 sm:grid-cols-[1.1fr_0.9fr]">
                  <Surface tone="default" padding="md" className="rounded-[1.5rem]">
                    <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-slate)]">
                      {homePageCopy.productMock.approval.title}
                    </p>
                    <p className="mt-3 text-lg font-semibold text-[var(--brand-navy)]">
                      {homePageCopy.productMock.approval.body}
                    </p>
                    <p className="mt-2 text-sm leading-7 text-[var(--brand-slate)]">
                      {homePageCopy.productMock.approval.explainer}
                    </p>
                  </Surface>
                  <Surface tone="muted" padding="md" className="rounded-[1.5rem]">
                    <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-slate)]">
                      {homePageCopy.productMock.conversation.title}
                    </p>
                    <div className="mt-4 space-y-3 text-sm leading-7 text-[var(--brand-slate)]">
                      {homePageCopy.productMock.conversation.lines.map((line) => (
                        <p key={line}>{line}</p>
                      ))}
                    </div>
                  </Surface>
                </div>
              </div>
            </Surface>
          </div>
        </section>

        <section className="mx-auto max-w-[80rem] px-4 pt-6 sm:px-6 lg:px-8" aria-label="Pilot availability">
          <div className="rounded-2xl border border-[var(--brand-teal)]/30 bg-[var(--brand-teal)]/5 p-5 text-[var(--brand-navy)]">
            <p className="text-lg font-semibold">$99 Texas pilot: Not open yet. You can apply.</p>
            <p className="mt-2 text-sm leading-6">Texas buyers, Texas dealers, new vehicles only. When it opens, OTDZEN sends written requests to dealers you approve: up to ten dealers in your approved radius, one coordinated counteroffer round, Closing Shield, and a report in five business days. Paid outreach stays off until qualified Texas legal review and operational acceptance are recorded. The free audit, $19 Deal Check, and $29 Closing Shield are available now and don&apos;t contact dealers.</p>
          </div>
        </section>

        <section className="mx-auto max-w-[80rem] px-4 py-10 sm:px-6 lg:px-8 lg:py-16">
          <div className="grid gap-8 lg:grid-cols-[0.86fr_1.14fr] lg:items-start">
            <div className="space-y-6">
              <div>
                <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
                  {homePageCopy.teardownDemo.eyebrow}
                </p>
                <h2 className="mt-3 text-3xl font-semibold text-[var(--brand-navy)] sm:text-4xl">
                  {homePageCopy.teardownDemo.heading}
                </h2>
                <p className="mt-4 text-sm leading-7 text-[var(--brand-slate)] sm:text-base">
                  {homePageCopy.teardownDemo.body}
                </p>
              </div>

              <ol className="grid gap-3">
                {homePageCopy.teardownDemo.steps.map((step, index) => (
                  <li
                    key={step.title}
                    className="grid grid-cols-[auto_1fr] gap-3 rounded-[1.1rem] border border-[var(--border-soft)] bg-white px-4 py-3 shadow-[0_1px_2px_rgba(15,23,42,0.04)]"
                  >
                    <span className="flex h-8 w-8 items-center justify-center rounded-full bg-[rgba(18,181,203,0.12)] text-xs font-semibold text-[var(--brand-teal)]">
                      {index + 1}
                    </span>
                    <span>
                      <span className="block text-sm font-semibold text-[var(--brand-navy)]">
                        {step.title}
                      </span>
                      <span className="mt-1 block text-sm leading-6 text-[var(--brand-slate)]">
                        {step.body}
                      </span>
                    </span>
                  </li>
                ))}
              </ol>
            </div>

            <SampleTeardownPreview compact />
          </div>

          <div className="mt-6 grid gap-3 lg:grid-cols-3">
            {homePageCopy.teardownDemo.proofCards.map((card) => (
              <Surface key={card.title} tone="muted" padding="sm" className="h-full">
                <div className="flex items-start gap-3">
                  <BadgeCheck className="mt-0.5 h-5 w-5 shrink-0 text-[var(--brand-teal)]" />
                  <div>
                    <h3 className="text-sm font-semibold text-[var(--brand-navy)]">{card.title}</h3>
                    <p className="mt-2 text-sm leading-7 text-[var(--brand-slate)]">{card.body}</p>
                  </div>
                </div>
              </Surface>
            ))}
          </div>
        </section>

        <section className="mx-auto max-w-[80rem] px-4 py-8 sm:px-6 lg:px-8 lg:py-12">
          <Surface tone="accent" padding="lg">
            <div className="grid gap-8 lg:grid-cols-[0.82fr_1.18fr] lg:items-center">
              <div>
                <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
                  {homePageCopy.cleanNumber.eyebrow}
                </p>
                <h2 className="mt-3 text-3xl font-semibold text-[var(--brand-navy)] sm:text-4xl">
                  {homePageCopy.cleanNumber.heading}
                </h2>
                <p className="mt-4 text-sm leading-7 text-[var(--brand-slate)] sm:text-base">
                  {homePageCopy.cleanNumber.body}
                </p>
                <p className="mt-5 text-sm font-semibold text-[var(--brand-navy)]">
                  {homePageCopy.cleanNumber.supportingLine}
                </p>
              </div>
              <ol className="grid gap-3 text-sm leading-7 text-[var(--brand-slate)] sm:grid-cols-5">
                {homePageCopy.cleanNumber.steps.map((step, index) => (
                  <li
                    key={step}
                    className="flex min-h-28 flex-col justify-between rounded-[1.1rem] border border-[rgba(18,181,203,0.18)] bg-white p-4"
                  >
                    <span className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--brand-teal)]">
                      Step {index + 1}
                    </span>
                    <span className="mt-5 font-semibold text-[var(--brand-navy)]">{step}</span>
                  </li>
                ))}
              </ol>
            </div>
          </Surface>

          <div className="mt-6 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
            {homePageCopy.proofCards.map((card) => (
              <Surface key={card.title} tone="muted" padding="sm" className="h-full">
                <div className="flex items-start gap-3">
                  <BadgeCheck className="mt-0.5 h-5 w-5 shrink-0 text-[var(--brand-teal)]" />
                  <div>
                    <h3 className="text-sm font-semibold text-[var(--brand-navy)]">{card.title}</h3>
                    <p className="mt-2 text-sm leading-7 text-[var(--brand-slate)]">{card.body}</p>
                  </div>
                </div>
              </Surface>
            ))}
          </div>
        </section>

        <section id="how-it-works" className="mx-auto max-w-[80rem] px-4 py-16 sm:px-6 lg:px-8 lg:py-24">
          <SectionHeader
            eyebrow={homePageCopy.education.eyebrow}
            title={homePageCopy.education.heading}
            description={homePageCopy.education.body}
          />
          <div className="mt-10 grid gap-5 lg:grid-cols-3">
            {homePageCopy.education.bullets.map((bullet) => (
              <Surface key={bullet} tone="default" padding="md" className="h-full">
                <div className="flex items-start gap-3">
                  <BadgeCheck className="mt-1 h-5 w-5 shrink-0 text-[var(--brand-teal)]" />
                  <p className="text-sm leading-7 text-[var(--brand-slate)]">{bullet}</p>
                </div>
              </Surface>
            ))}
          </div>
        </section>

        <section id="trust" className="mx-auto max-w-[80rem] px-4 py-16 sm:px-6 lg:px-8 lg:py-24">
          <SectionHeader
            eyebrow={homePageCopy.trust.eyebrow}
            title={homePageCopy.trust.heading}
            description={homePageCopy.trust.body}
          />
          <div className="mt-10 grid gap-5 lg:grid-cols-[1.1fr_0.9fr]">
            <div className="grid gap-5 md:grid-cols-2">
              {homePageCopy.trust.modules.slice(0, 4).map((module) => (
                <FeatureCard
                  key={module.title}
                  icon={<Sparkles className="h-5 w-5" />}
                  title={module.title}
                  body={module.body}
                />
              ))}
            </div>
            <InfoCard
              title={homePageCopy.trust.modules[4].title}
              body={homePageCopy.trust.modules[4].body}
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
            eyebrow={homePageCopy.productPreview.eyebrow}
            title={homePageCopy.productPreview.heading}
            description={homePageCopy.productPreview.body}
          />
          <div className="mt-10 grid min-w-0 gap-5 lg:grid-cols-[minmax(0,1.05fr)_minmax(0,0.95fr)]">
            <Surface tone="default" padding="lg" className="min-w-0">
              <div className="max-w-full overflow-x-auto">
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

            <div className="grid min-w-0 gap-5">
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
            title="Practical articles for cleaner pricing, calmer counteroffers, and smarter decisions."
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
                  {tier.id === "autopilot_buy" ? "$99 Texas pilot (apply, not yet open)" : tier.name}
                </p>
                <p className="mt-4 text-3xl font-semibold text-[var(--brand-navy)]">{tier.price_label}</p>
                <p className="mt-2 text-xs font-semibold uppercase tracking-[0.16em] text-[var(--brand-slate)]">
                  {tier.billing_label}
                </p>
                <div className="mt-4 rounded-[1rem] border border-[var(--border-soft)] bg-white/70 px-3 py-3">
                  <p className="text-[0.68rem] font-semibold uppercase tracking-[0.16em] text-[var(--brand-teal)]">
                    Best for
                  </p>
                  <p className="mt-2 text-sm leading-6 text-[var(--brand-navy)]">{tier.buyer_moment}</p>
                </div>
                <p className="mt-4 text-sm leading-7 text-[var(--brand-slate)]">{tier.short_description}</p>
                <ul className="mt-5 space-y-2 text-sm leading-7 text-[var(--brand-slate)]">
                  {tier.included.map((item) => (
                    <li key={item} className="rounded-[1rem] border border-[var(--border-soft)] bg-white/70 px-3 py-2">
                      {item}
                    </li>
                  ))}
                </ul>
                <div className="mt-6">
                  {tier.id === "deal_check_pass" ? (
                    <DealCheckIntent sourceSection="home_pricing_card">
                      <PackageCheckoutButton pricingPackage={tier} fullWidth />
                    </DealCheckIntent>
                  ) : <PackageCheckoutButton pricingPackage={tier} fullWidth />}
                </div>
              </Surface>
            ))}
          </div>
          {dealCheckPackage && pilotPackage ? (
            <DealCheckPricingDetails
              checkoutButton={
                <DealCheckIntent sourceSection="home_deal_check_details">
                  <PackageCheckoutButton pricingPackage={dealCheckPackage} />
                </DealCheckIntent>
              }
              pilotButton={<PackageCheckoutButton pricingPackage={pilotPackage} tone="secondary" />}
            />
          ) : null}
          <FoundingAccessForm packages={publicLaunchPricingPackages} />
          <p className="mt-6 max-w-3xl text-sm leading-7 text-[var(--brand-slate)]">
            Complex lease, trade-payoff, extra-paperwork, or larger-dealer-set work is reserved
            for a later optional add-on. The $99 Texas pilot is a separate purchase. The $19 and
            $29 packages don&apos;t start it, don&apos;t contact dealers, and aren&apos;t credited toward it. $99 Texas pilot: Not open yet. You can apply.
          </p>
        </section>

        <section className="mx-auto max-w-[80rem] px-4 py-16 sm:px-6 lg:px-8 lg:py-20">
          <Surface tone="accent" padding="lg">
            <div className="grid gap-8 lg:grid-cols-[1fr_auto] lg:items-center">
              <div>
                <h2 className="text-3xl font-semibold text-[var(--brand-navy)] sm:text-4xl">
                  {homePageCopy.finalCta.heading}
                </h2>
                <p className="mt-4 max-w-3xl text-sm leading-7 text-[var(--brand-slate)] sm:text-base">
                  {homePageCopy.finalCta.body}
                </p>
                <p className="mt-3 max-w-3xl text-sm leading-7 text-[var(--brand-slate)]">
                  {homePageCopy.hero.ctaBoundary.acceptedFormats}
                </p>
                <p className="mt-4 max-w-3xl text-sm font-semibold leading-7 text-[var(--brand-navy)]">
                  {homePageCopy.finalCta.trustMicrocopy}
                </p>
              </div>
              <div className="flex flex-wrap gap-3 lg:justify-end">
                <ButtonLink href={homePageCopy.finalCta.primaryCta.href} size="lg">
                  {homePageCopy.finalCta.primaryCta.label}
                </ButtonLink>
                <ButtonLink href={homePageCopy.finalCta.secondaryCta.href} tone="secondary" size="lg">
                  {homePageCopy.finalCta.secondaryCta.label}
                </ButtonLink>
                <p className="w-full text-xs leading-6 text-[var(--brand-slate)] lg:text-right">
                  {homePageCopy.finalCta.pilotStatus}
                </p>
              </div>
            </div>
          </Surface>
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
