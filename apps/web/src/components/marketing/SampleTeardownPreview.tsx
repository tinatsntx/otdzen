import type { ReactNode } from "react";
import {
  AlertTriangle,
  ArrowRight,
  BadgeCheck,
  ClipboardCheck,
  FileText,
  Flag,
  Gift,
  LockKeyhole,
  MessageSquareText,
  ShieldCheck,
  Upload,
} from "lucide-react";
import { MarketingTrackedLink } from "@/components/marketing/MarketingTrackedLink";
import {
  type SampleFeeFlag,
  type SampleLeaderboardRow,
  type SampleScenarioCard,
  type SampleTeardownStep,
  sampleTeardown,
} from "@/lib/marketing/sampleTeardown";
import { type GrowthEventName, growthEvents } from "@/lib/growth-events";
import { ButtonLink, StatusChip, Surface } from "@otdzen/ui";

type SampleTeardownPreviewProps = {
  compact?: boolean;
  sourceSection?: string;
};

type PreviewCta = {
  eventName: GrowthEventName;
  href: string;
  label: string;
};

export function SampleTeardownPreview({
  compact = false,
  sourceSection = compact ? "homepage_wow_module" : "sample_teardown_page",
}: SampleTeardownPreviewProps) {
  const primaryCta: PreviewCta = compact
    ? {
        eventName: growthEvents.HOMEPAGE_SAMPLE_TEARDOWN_CLICK,
        href: "/sample-teardown",
        label: "Run sample teardown",
      }
    : {
        eventName: growthEvents.SAMPLE_TEARDOWN_UPLOAD_CLICK,
        href: "/audit",
        label: "Upload my quote",
      };
  const secondaryCta: PreviewCta = compact
    ? {
        eventName: growthEvents.HOMEPAGE_UPLOAD_QUOTE_CLICK,
        href: "/audit",
        label: "Upload my quote",
      }
    : {
        eventName: growthEvents.TRUST_CENTER_CLICK,
        href: "/trust",
        label: "See how OTDZEN protects buyers",
      };

  if (compact) {
    return (
      <CompactSampleTeardownPreview
        primaryCta={primaryCta}
        secondaryCta={secondaryCta}
        sourceSection={sourceSection}
      />
    );
  }

  return (
    <Surface tone="default" padding={compact ? "md" : "lg"} className="overflow-hidden">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
            Sample quote teardown
          </p>
          <h2 className="mt-3 text-2xl font-semibold text-[var(--brand-navy)] sm:text-3xl">
            Messy dealer worksheet to clean OTD board.
          </h2>
          <p className="mt-3 max-w-2xl text-sm leading-7 text-[var(--brand-slate)]">
            Sample data only. OTDZEN separates price, fees, add-ons, and conditions before the
            buyer spends hours at the store.
          </p>
        </div>
        <StatusChip tone="info">{sampleTeardown.vehicle}</StatusChip>
      </div>

      <div className="mt-6 grid gap-5 xl:grid-cols-[minmax(0,1.12fr)_minmax(18rem,0.88fr)]">
        <BeforeAfterQuotePanel />
        <div className="grid gap-5">
          <QuoteDecodeTimeline compact={compact} />
          <ApprovalWallMini compact />
        </div>
      </div>

      <div className="mt-6 flex flex-wrap gap-3">
        <MarketingTrackedLink
          href={primaryCta.href}
          eventName={primaryCta.eventName}
          eventProperties={{
            cta_label: primaryCta.label,
            route: compact ? "/" : "/sample-teardown",
            sample_vehicle: sampleTeardown.vehicle,
            source_section: sourceSection,
          }}
          size={compact ? "md" : "lg"}
        >
          {primaryCta.label}
          <ArrowRight className="h-4 w-4" />
        </MarketingTrackedLink>
        <MarketingTrackedLink
          href={secondaryCta.href}
          eventName={secondaryCta.eventName}
          eventProperties={{
            cta_label: secondaryCta.label,
            route: compact ? "/" : "/sample-teardown",
            source_section: sourceSection,
          }}
          tone="secondary"
          size={compact ? "md" : "lg"}
        >
          {compact ? <Upload className="h-4 w-4" /> : <ShieldCheck className="h-4 w-4" />}
          {secondaryCta.label}
        </MarketingTrackedLink>
      </div>
    </Surface>
  );
}

function CompactSampleTeardownPreview({
  primaryCta,
  secondaryCta,
  sourceSection,
}: {
  primaryCta: PreviewCta;
  secondaryCta: PreviewCta;
  sourceSection: string;
}) {
  const compactFlags = sampleTeardown.flags.slice(0, 3);

  return (
    <Surface tone="default" padding="lg" className="overflow-hidden" data-testid="compact-sample-teardown">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
            Sample quote teardown
          </p>
          <h2 className="mt-3 max-w-xl text-2xl font-semibold leading-tight text-[var(--brand-navy)] sm:text-3xl">
            Messy quote in. Clean OTD out.
          </h2>
          <p className="mt-3 max-w-2xl text-sm leading-7 text-[var(--brand-slate)]">
            Sample data only. The homepage view shows the outcome; the full teardown shows the
            evidence trail.
          </p>
        </div>
        <StatusChip tone="info">{sampleTeardown.vehicle}</StatusChip>
      </div>

      <div className="mt-6 grid gap-4 xl:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] xl:items-stretch">
        <div className="rounded-[1.25rem] border border-[var(--border-soft)] bg-[var(--surface-ice)] p-5">
          <div className="flex items-center justify-between gap-3">
            <div>
              <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--brand-slate)]">
                Messy worksheet
              </p>
              <h3 className="mt-2 text-base font-semibold text-[var(--brand-navy)]">
                {sampleTeardown.dealer}
              </h3>
            </div>
            <FileText className="h-5 w-5 shrink-0 text-[var(--brand-teal)]" />
          </div>
          <div className="mt-5 rounded-[1rem] bg-[var(--brand-navy)] px-4 py-4 text-white">
            <p className="text-xs font-semibold uppercase tracking-[0.16em] text-white/70">
              Displayed OTD
            </p>
            <p className="mt-2 text-3xl font-semibold leading-none">
              {formatMoney(sampleTeardown.displayedQuote.displayedOtd)}
            </p>
          </div>
          <div className="mt-4 space-y-2">
            {[
              ["Sale price", sampleTeardown.displayedQuote.salePrice],
              ["Dealer add-ons", sampleTeardown.displayedQuote.dealerAddons],
              ["Conditional rebate", sampleTeardown.displayedQuote.conditionalRebate],
            ].map(([label, amount]) => (
              <div
                key={label}
                className="flex items-center justify-between gap-3 rounded-[0.9rem] bg-white px-3 py-2 text-sm"
              >
                <span className="font-medium text-[var(--brand-slate)]">{label}</span>
                <span className="font-semibold text-[var(--brand-navy)]">
                  {formatMoney(Number(amount))}
                </span>
              </div>
            ))}
          </div>
        </div>

        <div className="hidden items-center justify-center text-[var(--brand-teal)] xl:flex">
          <ArrowRight className="h-6 w-6" />
        </div>

        <div className="rounded-[1.25rem] border border-[rgba(18,181,203,0.2)] bg-[var(--surface-ice-soft)] p-5">
          <div className="flex items-center justify-between gap-3">
            <div>
              <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--brand-slate)]">
                Clean OTD board
              </p>
              <h3 className="mt-2 text-base font-semibold text-[var(--brand-navy)]">
                Comparable total
              </h3>
            </div>
            <ClipboardCheck className="h-5 w-5 shrink-0 text-[var(--brand-teal)]" />
          </div>
          <div className="mt-5 rounded-[1rem] bg-white px-4 py-4 shadow-[0_16px_36px_rgba(15,23,42,0.06)]">
            <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--brand-slate)]">
              Clean comparable OTD
            </p>
            <p className="mt-2 text-4xl font-semibold leading-none text-[var(--brand-navy)]">
              {formatMoney(sampleTeardown.cleanComparable.cleanOtd)}
            </p>
            <p className="mt-3 text-sm leading-6 text-[var(--brand-slate)]">
              Optional add-ons separated. Rebate condition marked for clarification.
            </p>
          </div>
          <div className="mt-4 flex flex-wrap gap-2">
            <StatusChip tone="success">Medium-high confidence</StatusChip>
            <StatusChip tone="warning">3 fee flags</StatusChip>
          </div>
        </div>
      </div>

      <div className="mt-5 grid gap-3 sm:grid-cols-3">
        {compactFlags.map((flag) => (
          <div key={flag.label} className="rounded-[1rem] border border-[var(--border-soft)] bg-white p-4">
            <p className="text-sm font-semibold text-[var(--brand-navy)]">{flag.label}</p>
            <p className="mt-1 text-xs font-semibold uppercase tracking-[0.14em] text-[var(--brand-slate)]">
              {flag.classification}
            </p>
            <p className="mt-3 text-lg font-semibold text-[var(--brand-navy)]">
              {flag.amount === null ? "Needs line" : formatMoney(flag.amount)}
            </p>
          </div>
        ))}
      </div>

      <div className="mt-5 rounded-[1.15rem] border border-[rgba(18,181,203,0.2)] bg-[rgba(18,181,203,0.08)] px-4 py-4">
        <div className="flex flex-wrap items-center gap-3">
          <LockKeyhole className="h-5 w-5 shrink-0 text-[var(--brand-teal)]" />
          <p className="text-sm font-semibold text-[var(--brand-navy)]">
            Approval wall active: no money, credit, identity, trade/title, contract, or signature move without buyer approval.
          </p>
        </div>
      </div>

      <div className="mt-6 flex flex-wrap gap-3">
        <MarketingTrackedLink
          href={primaryCta.href}
          eventName={primaryCta.eventName}
          eventProperties={{
            cta_label: primaryCta.label,
            route: "/",
            sample_vehicle: sampleTeardown.vehicle,
            source_section: sourceSection,
          }}
        >
          {primaryCta.label}
          <ArrowRight className="h-4 w-4" />
        </MarketingTrackedLink>
        <MarketingTrackedLink
          href={secondaryCta.href}
          eventName={secondaryCta.eventName}
          eventProperties={{
            cta_label: secondaryCta.label,
            route: "/",
            source_section: sourceSection,
          }}
          tone="secondary"
        >
          <Upload className="h-4 w-4" />
          {secondaryCta.label}
        </MarketingTrackedLink>
      </div>
    </Surface>
  );
}

export function BeforeAfterQuotePanel() {
  return (
    <div className="grid min-w-0 gap-5 lg:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] lg:items-stretch">
      <Surface tone="muted" padding="md" className="min-w-0">
        <div className="flex items-center justify-between gap-3">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-slate)]">
              Messy worksheet
            </p>
            <h3 className="mt-2 text-lg font-semibold text-[var(--brand-navy)]">
              {sampleTeardown.dealer}
            </h3>
          </div>
          <FileText className="h-5 w-5 shrink-0 text-[var(--brand-teal)]" />
        </div>

        <div className="mt-5 space-y-3">
          {sampleTeardown.messyQuoteLines.map((line) => (
            <div
              key={line.label}
              className="grid gap-2 rounded-[1rem] border border-[var(--border-soft)] bg-white px-4 py-3 text-sm sm:grid-cols-[1fr_auto]"
            >
              <div>
                <p className="font-semibold text-[var(--brand-navy)]">{line.label}</p>
                <p className="mt-1 text-xs leading-5 text-[var(--brand-slate)]">{line.note}</p>
              </div>
              <p className="font-semibold text-[var(--brand-navy)] sm:text-right">{formatMoney(line.amount)}</p>
            </div>
          ))}
        </div>

        <div className="mt-5 rounded-[1rem] bg-[var(--brand-navy)] px-4 py-4 text-white">
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-white/70">Displayed OTD</p>
          <p className="mt-2 text-3xl font-semibold">{formatMoney(sampleTeardown.displayedQuote.displayedOtd)}</p>
        </div>
      </Surface>

      <div className="hidden items-center justify-center text-[var(--brand-teal)] lg:flex">
        <ArrowRight className="h-6 w-6" />
      </div>

      <CleanOtdBoard />
    </div>
  );
}

export function CleanOtdBoard() {
  return (
    <Surface tone="accent" padding="md" className="min-w-0">
      <div className="flex items-center justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-slate)]">
            Clean OTD board
          </p>
          <h3 className="mt-2 text-lg font-semibold text-[var(--brand-navy)]">
            {sampleTeardown.requestLabel}
          </h3>
        </div>
        <ClipboardCheck className="h-5 w-5 shrink-0 text-[var(--brand-teal)]" />
      </div>

      <div className="mt-5 rounded-[1.2rem] bg-white px-5 py-5 shadow-[0_18px_42px_rgba(15,23,42,0.08)]">
        <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-slate)]">
          Clean comparable OTD
        </p>
        <p className="mt-3 text-4xl font-semibold leading-none text-[var(--brand-navy)]">
          {formatMoney(sampleTeardown.cleanComparable.cleanOtd)}
        </p>
        <p className="mt-3 text-sm leading-7 text-[var(--brand-slate)]">
          {sampleTeardown.cleanComparable.reason}
        </p>
        <StatusChip tone="success" className="mt-4">
          {sampleTeardown.cleanComparable.confidence} confidence
        </StatusChip>
      </div>

      <div className="mt-5 grid gap-3">
        {sampleTeardown.flags.slice(0, 3).map((flag) => (
          <FeeFlagCard key={flag.label} flag={flag} compact />
        ))}
      </div>
    </Surface>
  );
}

export function QuoteDecodeTimeline({
  compact = false,
  steps = sampleTeardown.timeline,
}: {
  compact?: boolean;
  steps?: readonly SampleTeardownStep[];
}) {
  const visibleSteps = compact ? steps.slice(0, 4) : steps;

  return (
    <Surface tone="muted" padding="md">
      <div className="flex items-center gap-3">
        <div className="rounded-2xl bg-white p-2 text-[var(--brand-teal)]">
          <BadgeCheck className="h-5 w-5" />
        </div>
        <h3 className="text-lg font-semibold text-[var(--brand-navy)]">Decoding timeline</h3>
      </div>
      <ol className="mt-5 space-y-4">
        {visibleSteps.map((step, index) => (
          <li key={step.title} className="grid grid-cols-[auto_1fr] gap-3">
            <span className="flex h-8 w-8 items-center justify-center rounded-full bg-[var(--brand-teal)] text-xs font-semibold text-white">
              {index + 1}
            </span>
            <div>
              <p className="text-sm font-semibold text-[var(--brand-navy)]">{step.title}</p>
              <p className="mt-1 text-sm leading-6 text-[var(--brand-slate)]">{step.body}</p>
            </div>
          </li>
        ))}
      </ol>
    </Surface>
  );
}

export function FeeFlagCard({
  flag,
  compact = false,
}: {
  flag: SampleFeeFlag;
  compact?: boolean;
}) {
  const tone = flag.severity === "info" ? "info" : flag.severity === "warn" ? "warning" : "danger";

  return (
    <div className="rounded-[1.05rem] border border-[var(--border-soft)] bg-white p-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h3 className={`${compact ? "text-sm" : "text-lg"} font-semibold text-[var(--brand-navy)]`}>
            {flag.label}
          </h3>
          <p className="mt-1 text-xs font-semibold uppercase tracking-[0.14em] text-[var(--brand-slate)]">
            {flag.classification}
          </p>
        </div>
        <StatusChip tone={tone}>{flag.amount === null ? "Needs line" : formatMoney(flag.amount)}</StatusChip>
      </div>
      <p className="mt-3 text-sm leading-7 text-[var(--brand-slate)]">{flag.explanation}</p>
    </div>
  );
}

export function CounterDraftCard() {
  return (
    <Surface tone="default" padding="lg">
      <div className="flex items-center gap-3">
        <div className="rounded-2xl bg-[rgba(18,181,203,0.12)] p-3 text-[var(--brand-teal)]">
          <MessageSquareText className="h-5 w-5" />
        </div>
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
            Counter draft preview
          </p>
          <h2 className="mt-1 text-2xl font-semibold text-[var(--brand-navy)]">
            Professional, itemized, and approval-safe.
          </h2>
        </div>
      </div>
      <blockquote className="mt-6 rounded-[1.2rem] border-l-4 border-[var(--brand-teal)] bg-[var(--surface-ice)] px-5 py-4 text-sm leading-7 text-[var(--brand-slate)]">
        {sampleTeardown.counterDraft}
      </blockquote>
      <p className="mt-4 text-sm leading-7 text-[var(--brand-slate)]">
        The draft asks for facts. It does not invent leverage, fake another offer, or move the
        buyer into a money, credit, identity, trade/title, contract, or signature step.
      </p>
    </Surface>
  );
}

export function ApprovalWallMini({ compact = false }: { compact?: boolean }) {
  return (
    <Surface tone="accent" padding="md">
      <div className="flex items-center gap-3">
        <div className="rounded-2xl bg-white p-2 text-[var(--brand-teal)]">
          <LockKeyhole className="h-5 w-5" />
        </div>
        <h3 className="text-lg font-semibold text-[var(--brand-navy)]">Approval wall preview</h3>
      </div>
      <p className="mt-3 text-sm leading-7 text-[var(--brand-slate)]">
        Sensitive actions stay blocked until the buyer explicitly approves the next step.
      </p>
      <div className="mt-4 flex flex-wrap gap-2">
        {sampleTeardown.approvalWall.slice(0, compact ? 4 : sampleTeardown.approvalWall.length).map((item) => (
          <StatusChip key={item} tone="warning">
            {item}
          </StatusChip>
        ))}
      </div>
    </Surface>
  );
}

export function LeaderboardPreview({
  rows = sampleTeardown.leaderboard,
}: {
  rows?: readonly SampleLeaderboardRow[];
}) {
  return (
    <Surface tone="default" padding="lg" className="overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
            Clean OTD leaderboard preview
          </p>
          <h2 className="mt-3 text-2xl font-semibold text-[var(--brand-navy)]">
            The best deal is the clean total, not the lowest ad price.
          </h2>
        </div>
        <StatusChip tone="info">Sample-only comparison</StatusChip>
      </div>

      <div className="mt-6 overflow-x-auto">
        <div className="min-w-[42rem] space-y-3">
          <div className="grid grid-cols-[1.1fr_1fr_1fr_1.2fr] gap-3 px-4 text-xs font-semibold uppercase tracking-[0.16em] text-[var(--brand-slate)]">
            <span>Dealer</span>
            <span className="text-right">Ad price</span>
            <span className="text-right">Clean OTD</span>
            <span>Status</span>
          </div>
          {rows.map((row) => (
            <div
              key={row.dealer}
              className={`grid grid-cols-[1.1fr_1fr_1fr_1.2fr] items-center gap-3 rounded-[1.1rem] border px-4 py-4 text-sm ${
                row.highlight
                  ? "border-[rgba(18,181,203,0.24)] bg-[rgba(18,181,203,0.08)]"
                  : "border-[var(--border-soft)] bg-[var(--surface-ice)]"
              }`}
            >
              <div>
                <p className="font-semibold text-[var(--brand-navy)]">{row.dealer}</p>
                <p className="mt-1 text-xs leading-5 text-[var(--brand-slate)]">{row.note}</p>
              </div>
              <span className="text-right font-medium text-[var(--brand-navy)]">
                {row.advertisedPrice === null ? "Missing" : formatMoney(row.advertisedPrice)}
              </span>
              <span className="text-right text-lg font-semibold text-[var(--brand-navy)]">
                {row.cleanOtd === null ? "Unclear" : formatMoney(row.cleanOtd)}
              </span>
              <span className="font-medium text-[var(--brand-slate)]">{row.status}</span>
            </div>
          ))}
        </div>
      </div>
    </Surface>
  );
}

export function FunnelCtaLadder() {
  const ladder = [
    { label: "Cold visitor", action: "Run sample teardown", href: "/sample-teardown" },
    { label: "Problem-aware visitor", action: "Upload my quote", href: "/audit" },
    { label: "High-intent visitor", action: "Start Autopilot Buy", href: "/auth?mode=create&next=/app/requests/new" },
    { label: "Existing buyer", action: "Go to dashboard", href: "/app" },
    { label: "Referral moment", action: "Send a free audit to a friend", href: "/audit" },
  ];

  return (
    <Surface tone="muted" padding="lg">
      <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
        CTA ladder
      </p>
      <h2 className="mt-3 text-2xl font-semibold text-[var(--brand-navy)]">
        Visitors can go from demo to quote scan without losing buyer control.
      </h2>
      <div className="mt-6 grid gap-3 md:grid-cols-5">
        {ladder.map((item) => (
          <ButtonLink key={item.label} href={item.href} tone="secondary" size="sm" className="h-full flex-col items-start rounded-[1rem] py-4 text-left">
            <span className="text-[0.68rem] uppercase tracking-[0.14em] text-[var(--brand-slate)]">
              {item.label}
            </span>
            <span className="mt-1 text-sm font-semibold text-[var(--brand-navy)]">{item.action}</span>
          </ButtonLink>
        ))}
      </div>
    </Surface>
  );
}

export function SampleTeardownCard({
  card,
  icon,
}: {
  card: SampleScenarioCard;
  icon?: ReactNode;
}) {
  return (
    <Surface tone="muted" padding="md" className="h-full">
      <div className="flex items-start gap-3">
        <div className="rounded-2xl bg-white p-2 text-[var(--brand-teal)]">
          {icon ?? <Flag className="h-5 w-5" />}
        </div>
        <div>
          <h3 className="text-base font-semibold text-[var(--brand-navy)]">{card.title}</h3>
          <p className="mt-3 text-sm leading-7 text-[var(--brand-slate)]">{card.body}</p>
        </div>
      </div>
    </Surface>
  );
}

export function ReferralCta() {
  return (
    <Surface tone="accent" padding="lg">
      <div className="grid gap-6 lg:grid-cols-[1fr_auto] lg:items-center">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
            Referral moment
          </p>
          <h2 className="mt-3 text-2xl font-semibold text-[var(--brand-navy)]">
            Send a free audit to a friend who is staring at a dealer worksheet.
          </h2>
          <p className="mt-3 text-sm leading-7 text-[var(--brand-slate)]">
            The first teardown can run without a buyer account. No dealer kickbacks. No hidden
            contact sharing.
          </p>
        </div>
        <MarketingTrackedLink
          href="/audit"
          eventName={growthEvents.REFERRAL_CTA_CLICK}
          eventProperties={{
            cta_label: "Send a free audit to a friend",
            route: "/sample-teardown",
            source_section: "referral_cta",
          }}
          tone="secondary"
          size="lg"
        >
          <Gift className="h-4 w-4" />
          Send a free audit to a friend
        </MarketingTrackedLink>
      </div>
    </Surface>
  );
}

export function FeeFlagGrid() {
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      {sampleTeardown.flags.map((flag) => (
        <FeeFlagCard key={flag.label} flag={flag} />
      ))}
    </div>
  );
}

export function TrustBoundaryStrip() {
  return (
    <div className="grid gap-3 sm:grid-cols-3">
      {[
        {
          icon: ShieldCheck,
          title: "Buyer-paid",
          body: "OTDZEN is dealer-independent.",
        },
        {
          icon: AlertTriangle,
          title: "Sample-only",
          body: "No savings guarantee.",
        },
        {
          icon: LockKeyhole,
          title: "Approval-gated",
          body: "Sensitive actions stay buyer-controlled.",
        },
      ].map((item) => {
        const Icon = item.icon;
        return (
          <Surface key={item.title} tone="muted" padding="sm">
            <div className="flex items-start gap-3">
              <Icon className="mt-0.5 h-5 w-5 shrink-0 text-[var(--brand-teal)]" />
              <div>
                <p className="text-sm font-semibold text-[var(--brand-navy)]">{item.title}</p>
                <p className="mt-1 text-sm leading-6 text-[var(--brand-slate)]">{item.body}</p>
              </div>
            </div>
          </Surface>
        );
      })}
    </div>
  );
}

function formatMoney(value: number) {
  return new Intl.NumberFormat("en-US", {
    currency: "USD",
    maximumFractionDigits: 0,
    style: "currency",
  }).format(value);
}
