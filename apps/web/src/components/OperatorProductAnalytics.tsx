"use client";

import { useMemo, useState } from "react";
import { BarChart3, RefreshCw, ShieldCheck, TrendingUp } from "lucide-react";
import LocalTimestamp from "@/components/LocalTimestamp";
import { getApiUrl } from "@/lib/api";
import type { AutopilotQuoteYieldGroupRecord, AutopilotQuoteYieldSummaryRecord, ProductEventSummaryRecord } from "@/lib/types";

type OperatorProductAnalyticsProps = {
  initialSummary: ProductEventSummaryRecord | null;
  initialAutopilotQuoteYieldSummary: AutopilotQuoteYieldSummaryRecord | null;
  initialWindowHours: AnalyticsWindowHours;
};

type AnalyticsWindowHours = 24 | 168 | 720;

type KpiDefinition = {
  eventName: string;
  label: string;
  helper: string;
};

type FunnelDefinition = {
  label: string;
  numeratorEvent: string;
  denominatorEvent: string;
  helper: string;
};

const windows: Array<{ hours: AnalyticsWindowHours; label: string }> = [
  { hours: 24, label: "24 hours" },
  { hours: 168, label: "7 days" },
  { hours: 720, label: "30 days" },
];

const kpis: KpiDefinition[] = [
  {
    eventName: "public_quote_audit_started",
    label: "Public audits started",
    helper: "Free teardown sessions started",
  },
  {
    eventName: "public_quote_audit_completed",
    label: "Public audits completed",
    helper: "Sessions with normalized results",
  },
  {
    eventName: "public_quote_audit_needs_clarification",
    label: "Audits needing clarity",
    helper: "Quotes missing enough detail",
  },
  {
    eventName: "buyer_account_created",
    label: "Buyer accounts created",
    helper: "Workspace accounts opened",
  },
  {
    eventName: "vehicle_request_created",
    label: "Vehicle requests created",
    helper: "Buyer workspaces started",
  },
  {
    eventName: "quote_parsed",
    label: "Quotes parsed",
    helper: "Normalized quote records",
  },
  {
    eventName: "quote_verified",
    label: "Quotes verified",
    helper: "Buyer-confirmed quote data",
  },
  {
    eventName: "closing_audit_created",
    label: "Closing audits created",
    helper: "Final paperwork checks",
  },
  {
    eventName: "approval_gate_created",
    label: "Approval gates created",
    helper: "Sensitive actions gated",
  },
  {
    eventName: "approval_gate_decided",
    label: "Approval gates decided",
    helper: "Buyer decisions recorded",
  },
  {
    eventName: "automation_recovery_action_created",
    label: "Recovery actions created",
    helper: "Operator-safe recovery work",
  },
];

const funnels: FunnelDefinition[] = [
  {
    label: "Audit completion rate",
    numeratorEvent: "public_quote_audit_completed",
    denominatorEvent: "public_quote_audit_started",
    helper: "Completed public teardowns from started sessions",
  },
  {
    label: "Audit-to-account",
    numeratorEvent: "buyer_account_created",
    denominatorEvent: "public_quote_audit_completed",
    helper: "Accounts created after completed audits",
  },
  {
    label: "Account-to-request",
    numeratorEvent: "vehicle_request_created",
    denominatorEvent: "buyer_account_created",
    helper: "Vehicle requests created from new accounts",
  },
  {
    label: "Quote verification rate",
    numeratorEvent: "quote_verified",
    denominatorEvent: "quote_parsed",
    helper: "Verified quotes from parsed quotes",
  },
  {
    label: "Closing review rate",
    numeratorEvent: "closing_audit_created",
    denominatorEvent: "quote_verified",
    helper: "Final paperwork checks from verified quotes",
  },
  {
    label: "Approval decision rate",
    numeratorEvent: "approval_gate_decided",
    denominatorEvent: "approval_gate_created",
    helper: "Buyer decisions from created gates",
  },
];

export default function OperatorProductAnalytics({
  initialSummary,
  initialAutopilotQuoteYieldSummary,
  initialWindowHours,
}: OperatorProductAnalyticsProps) {
  const [summary, setSummary] = useState(initialSummary);
  const [autopilotQuoteYieldSummary, setAutopilotQuoteYieldSummary] = useState(initialAutopilotQuoteYieldSummary);
  const [windowHours, setWindowHours] = useState<AnalyticsWindowHours>(initialWindowHours);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<string | null>(
    initialSummary ? null : "Product event summary could not be loaded.",
  );

  const dailyCounts = useMemo(
    () => (summary?.counts_by_day ?? []).slice().reverse(),
    [summary?.counts_by_day],
  );
  const hasEvents = Boolean(summary && summary.total_count > 0);
  const hasAutopilotAttempts = Boolean(
    autopilotQuoteYieldSummary && autopilotQuoteYieldSummary.dealer_targets_attempted > 0,
  );

  async function loadSummary(nextWindowHours: AnalyticsWindowHours) {
    setBusy(true);
    setStatus(null);
    setWindowHours(nextWindowHours);

    try {
      const [response, autopilotResponse] = await Promise.all([
        fetch(
          getApiUrl(`/api/admin/product-events/summary?since_hours=${nextWindowHours}`),
          {
            cache: "no-store",
            credentials: "same-origin",
          },
        ),
        fetch(
          getApiUrl(`/api/admin/autopilot/quote-yield-summary?since_hours=${nextWindowHours}`),
          {
            cache: "no-store",
            credentials: "same-origin",
          },
        ),
      ]);

      if (!response.ok) {
        throw new Error(`Summary request returned ${response.status}`);
      }
      if (!autopilotResponse.ok) {
        throw new Error(`Autopilot summary request returned ${autopilotResponse.status}`);
      }

      setSummary((await response.json()) as ProductEventSummaryRecord);
      setAutopilotQuoteYieldSummary((await autopilotResponse.json()) as AutopilotQuoteYieldSummaryRecord);
    } catch {
      setStatus("Product event summary could not be refreshed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <section className="rounded-[1.15rem] border border-[var(--border-soft)] bg-white p-6 shadow-[0_1px_2px_rgba(15,23,42,0.05)] sm:rounded-[1.35rem]">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
              Product analytics
            </p>
            <h2 className="mt-2 text-2xl font-semibold text-[var(--brand-navy)]">Funnel and workflow health</h2>
            <p className="mt-2 max-w-3xl text-sm leading-6 text-[var(--brand-slate)]">
              Read-only metrics from the first-party product event ledger. This view shows counts and conversion rates only, without event properties or raw buyer documents.
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {windows.map((windowOption) => (
              <button
                key={windowOption.hours}
                type="button"
                onClick={() => loadSummary(windowOption.hours)}
                disabled={busy && windowHours === windowOption.hours}
                className={`inline-flex items-center justify-center rounded-full border px-4 py-2 text-sm font-semibold transition disabled:opacity-50 ${
                  windowHours === windowOption.hours
                    ? "border-[var(--brand-navy)] bg-[var(--brand-navy)] text-white"
                    : "border-[var(--border-soft)] bg-white text-[var(--brand-navy)] hover:bg-[var(--surface-mist)]"
                }`}
              >
                {windowOption.label}
              </button>
            ))}
            <button
              type="button"
              onClick={() => loadSummary(windowHours)}
              disabled={busy}
              className="inline-flex items-center justify-center gap-2 rounded-full border border-[var(--border-soft)] bg-white px-4 py-2 text-sm font-medium text-[var(--brand-navy)] transition hover:bg-[var(--surface-mist)] disabled:opacity-50"
            >
              <RefreshCw className="h-4 w-4" />
              Refresh
            </button>
          </div>
        </div>

        <div className="mt-5 flex flex-wrap gap-2 text-xs font-semibold uppercase tracking-[0.12em] text-[var(--brand-slate)]">
          <span className="rounded-full border border-[var(--border-soft)] bg-[var(--surface-faint)] px-3 py-1">
            {summary ? summary.total_count : 0} events
          </span>
          {summary && summary.excluded_internal_count > 0 ? (
            <span className="rounded-full border border-[var(--border-soft)] bg-[var(--surface-faint)] px-3 py-1">
              {summary.excluded_internal_count} internal QA excluded
            </span>
          ) : null}
          <span className="rounded-full border border-[var(--border-soft)] bg-[var(--surface-faint)] px-3 py-1">
            Since <LocalTimestamp value={summary?.since ?? null} fallback="not loaded" />
          </span>
          <span className="rounded-full border border-[var(--border-soft)] bg-[var(--surface-faint)] px-3 py-1">
            Through <LocalTimestamp value={summary?.until ?? null} fallback="not loaded" />
          </span>
        </div>

        {status ? <InlineNote>{status}</InlineNote> : null}
        {!hasEvents ? (
          <div className="mt-5 rounded-xl border border-dashed border-[var(--border-soft)] bg-[var(--surface-faint)] px-5 py-8 text-sm leading-6 text-[var(--brand-slate)]">
            No product events in this window yet.
          </div>
        ) : null}
      </section>

      <section className="rounded-2xl border border-[var(--border-soft)] bg-white p-6">
        <h3 className="text-xl font-semibold text-[var(--brand-navy)]">Conversion by acquisition source</h3>
        <p className="mt-2 text-sm leading-6 text-[var(--brand-slate)]">
          Each stage counts activity in the selected window. A useful result has both OTD totals,
          medium or high confidence, and no clarification. Buy intent counts Deal Check button clicks,
          not unique buyers. Live Stripe purchases only; internal and marked test traffic excluded.
          Click source comes from the page URL. Purchase source follows the latest workspace import
          before checkout; unlinked purchases remain unattributed.
        </p>
        <div className="mt-4 overflow-x-auto" role="region" aria-label="Conversion by acquisition source" tabIndex={0}>
          <table className="w-full min-w-[60rem] text-left text-sm">
            <thead><tr>
              {["Source", "Audits started", "Completed", "Useful results", "$19 buy intent", "$19 checkout / paid / refunds", "$19 paid / checkout", "$99 checkout / paid / refunds", "$99 paid / checkout"].map((label) => (
                <th key={label} scope="col" className="p-3">{label}</th>
              ))}
            </tr></thead>
            <tbody>{(summary?.funnel_by_source ?? []).map((row) => (
              <tr key={row.acquisition_source} className="border-t border-[var(--border-soft)]">
                <th scope="row" className="p-3">{row.acquisition_source}</th>
                <td className="p-3">{row.audit_started}</td>
                <td className="p-3">{row.audit_completed}</td>
                <td className="p-3">{row.useful_result}</td>
                <td className="p-3">{row.deal_check_buy_intent ?? 0}</td>
                <td className="p-3">{row.deal_check_checkout_started} / {row.deal_check_paid} / {row.deal_check_refunded}</td>
                <td className="p-3">{formatPercent(row.deal_check_checkout_started ? row.deal_check_paid / row.deal_check_checkout_started : null)}</td>
                <td className="p-3">{row.pilot_checkout_started} / {row.pilot_paid} / {row.pilot_refunded}</td>
                <td className="p-3">{formatPercent(row.pilot_checkout_started ? row.pilot_paid / row.pilot_checkout_started : null)}</td>
              </tr>
            ))}</tbody>
          </table>
        </div>
        {!summary?.funnel_by_source?.length ? <p className="mt-4 text-sm text-[var(--brand-slate)]">No funnel activity in this window.</p> : null}
      </section>

      <section className="space-y-4">
        <div className="flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
              Founding Autopilot Beta
            </p>
            <h3 className="mt-1 text-xl font-semibold text-[var(--brand-navy)]">Response and quote yield</h3>
          </div>
          <span className="text-sm text-[var(--brand-slate)]">
            Refund window: {formatNumber(autopilotQuoteYieldSummary?.refund_or_credit_window_hours ?? 72)} hours
          </span>
        </div>

        <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <KpiCard
            label="Dealer targets attempted"
            value={autopilotQuoteYieldSummary?.dealer_targets_attempted ?? 0}
            helper="Approved envelope attempts represented in durable Autopilot records"
            muted={!hasAutopilotAttempts}
          />
          <KpiCard
            label="First responses"
            value={autopilotQuoteYieldSummary?.first_response_count ?? 0}
            helper={`${formatPercent(autopilotQuoteYieldSummary?.first_response_rate ?? null)} response rate`}
            muted={!hasAutopilotAttempts}
          />
          <KpiCard
            label="Usable quotes"
            value={autopilotQuoteYieldSummary?.usable_quote_count ?? 0}
            helper={`${formatPercent(autopilotQuoteYieldSummary?.usable_quote_yield_rate ?? null)} usable quote yield`}
            muted={!hasAutopilotAttempts}
          />
          <KpiCard
            label="Refund or credit reviews"
            value={autopilotQuoteYieldSummary?.refund_or_credit_eligible_count ?? 0}
            helper="Authorized or paid activations past the beta window without a usable response"
            muted={!hasAutopilotAttempts}
          />
        </section>

        <section className="grid gap-6 xl:grid-cols-[1.1fr_0.9fr]">
          <AutopilotOutcomeTable
            title="Yield by channel"
            rows={autopilotQuoteYieldSummary?.groups.channel ?? []}
          />
          <AutopilotOutcomeTable
            title="Yield by state"
            rows={autopilotQuoteYieldSummary?.groups.state ?? []}
          />
        </section>

        <section className="grid gap-6 xl:grid-cols-3">
          <AutopilotOutcomeList
            title="Dealer tactic tags"
            values={autopilotQuoteYieldSummary?.dealer_tactic_tags ?? {}}
            emptyLabel="No tactic tags recorded"
          />
          <AutopilotOutcomeList
            title="Channel attempts"
            values={autopilotQuoteYieldSummary?.channel_attempts ?? {}}
            emptyLabel="No channel attempts recorded"
          />
          <AutopilotOutcomeList
            title="Quotes per run"
            values={autopilotQuoteYieldSummary?.quote_count_per_run ?? {}}
            emptyLabel="No quote counts recorded"
          />
        </section>
      </section>

      <section className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {kpis.map((kpi) => (
          <KpiCard
            key={kpi.eventName}
            label={kpi.label}
            value={countEvent(summary, kpi.eventName)}
            helper={kpi.helper}
            muted={!hasEvents}
          />
        ))}
      </section>

      <section className="grid gap-6 xl:grid-cols-[0.95fr_1.05fr]">
        <div className="rounded-[1.15rem] border border-[var(--border-soft)] bg-white p-6 shadow-[0_1px_2px_rgba(15,23,42,0.05)] sm:rounded-[1.35rem]">
          <div className="mb-5 flex items-center gap-3">
            <div className="rounded-xl bg-[var(--brand-teal)]/10 p-3 text-[var(--brand-teal)]">
              <TrendingUp className="h-5 w-5" />
            </div>
            <div>
              <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-slate)]">
                Conversion
              </p>
              <h3 className="text-xl font-semibold text-[var(--brand-navy)]">Funnel ratios</h3>
            </div>
          </div>

          <div className="space-y-3">
            {funnels.map((funnel) => (
              <FunnelRow
                key={funnel.label}
                definition={funnel}
                summary={summary}
              />
            ))}
          </div>
        </div>

        <div className="rounded-[1.15rem] border border-[var(--border-soft)] bg-white p-6 shadow-[0_1px_2px_rgba(15,23,42,0.05)] sm:rounded-[1.35rem]">
          <div className="mb-5 flex items-center gap-3">
            <div className="rounded-xl bg-[var(--surface-mist)] p-3 text-[var(--brand-navy)]">
              <BarChart3 className="h-5 w-5" />
            </div>
            <div>
              <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-slate)]">
                Daily counts
              </p>
              <h3 className="text-xl font-semibold text-[var(--brand-navy)]">Events by day</h3>
            </div>
          </div>

          {dailyCounts.length === 0 ? (
            <div className="rounded-xl border border-dashed border-[var(--border-soft)] bg-[var(--surface-faint)] px-5 py-8 text-sm leading-6 text-[var(--brand-slate)]">
              No product events in this window yet.
            </div>
          ) : (
            <div className="overflow-hidden rounded-xl border border-[var(--border-soft)]">
              <div className="grid grid-cols-[1fr_0.55fr] gap-3 bg-[var(--surface-faint)] px-4 py-3 text-xs font-semibold uppercase tracking-[0.12em] text-[var(--brand-slate)]">
                <span>Day</span>
                <span className="text-right">Events</span>
              </div>
              {dailyCounts.map((item) => (
                <div
                  key={item.day}
                  className="grid grid-cols-[1fr_0.55fr] gap-3 border-t border-[var(--border-soft)] px-4 py-3 text-sm text-[var(--brand-slate)]"
                >
                  <span className="font-medium text-[var(--brand-navy)]">{formatDay(item.day)}</span>
                  <span className="text-right tabular-nums">{formatNumber(item.count)}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      </section>

      <section className="rounded-[1.15rem] border border-[var(--border-soft)] bg-white p-6 shadow-[0_1px_2px_rgba(15,23,42,0.05)] sm:rounded-[1.35rem]">
        <div className="flex items-start gap-3">
          <div className="rounded-xl bg-emerald-50 p-3 text-emerald-700">
            <ShieldCheck className="h-5 w-5" />
          </div>
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-slate)]">
              Privacy boundary
            </p>
            <h3 className="text-xl font-semibold text-[var(--brand-navy)]">Metrics without buyer evidence</h3>
            <p className="mt-2 max-w-3xl text-sm leading-6 text-[var(--brand-slate)]">
              <code>ProductEvent</code> answers product funnel questions. <code>AuditEvent</code> remains the compliance trail for buyer-specific evidence, approvals, policy checks, and parser decisions.
            </p>
          </div>
        </div>
      </section>
    </div>
  );
}

function KpiCard({
  label,
  value,
  helper,
  muted,
}: {
  label: string;
  value: number;
  helper: string;
  muted: boolean;
}) {
  return (
    <div className={`rounded-xl border px-5 py-4 shadow-[0_1px_2px_rgba(15,23,42,0.04)] ${
      muted ? "border-[var(--border-soft)] bg-[var(--surface-faint)]" : "border-[var(--border-soft)] bg-white"
    }`}>
      <p className="text-xs font-semibold uppercase tracking-[0.12em] text-[var(--brand-slate)]">
        {label}
      </p>
      <p className="mt-2 text-3xl font-semibold tabular-nums text-[var(--brand-navy)]">
        {formatNumber(value)}
      </p>
      <p className="mt-2 text-sm leading-6 text-[var(--brand-slate)]">{helper}</p>
    </div>
  );
}

function FunnelRow({
  definition,
  summary,
}: {
  definition: FunnelDefinition;
  summary: ProductEventSummaryRecord | null;
}) {
  const numerator = countEvent(summary, definition.numeratorEvent);
  const denominator = countEvent(summary, definition.denominatorEvent);
  const percentage = denominator > 0 ? numerator / denominator : null;

  return (
    <div className="rounded-xl border border-[var(--border-soft)] bg-[var(--surface-faint)] px-4 py-3">
      <div className="flex items-start justify-between gap-4">
        <div>
          <p className="font-semibold text-[var(--brand-navy)]">{definition.label}</p>
          <p className="mt-1 text-sm leading-6 text-[var(--brand-slate)]">{definition.helper}</p>
        </div>
        <span className="rounded-full border border-[var(--border-soft)] bg-white px-3 py-1 text-sm font-semibold tabular-nums text-[var(--brand-navy)]">
          {formatPercent(percentage)}
        </span>
      </div>
      <p className="mt-2 text-xs uppercase tracking-[0.12em] text-[var(--brand-slate)]">
        {formatNumber(numerator)} / {formatNumber(denominator)}
      </p>
    </div>
  );
}

function AutopilotOutcomeTable({
  title,
  rows,
}: {
  title: string;
  rows: AutopilotQuoteYieldGroupRecord[];
}) {
  const visibleRows = rows
    .filter((row) => row.dealer_targets_attempted > 0)
    .slice()
    .sort((a, b) => b.dealer_targets_attempted - a.dealer_targets_attempted || a.value.localeCompare(b.value))
    .slice(0, 8);

  return (
    <div className="rounded-[1.15rem] border border-[var(--border-soft)] bg-white p-5 shadow-[0_1px_2px_rgba(15,23,42,0.04)] sm:rounded-[1.35rem]">
      <div className="mb-4 flex items-start justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.14em] text-[var(--brand-slate)]">
            Autopilot
          </p>
          <h4 className="mt-1 text-lg font-semibold text-[var(--brand-navy)]">{title}</h4>
        </div>
      </div>
      {visibleRows.length === 0 ? (
        <div className="rounded-xl border border-dashed border-[var(--border-soft)] bg-[var(--surface-faint)] px-4 py-6 text-sm text-[var(--brand-slate)]">
          No Autopilot targets in this window.
        </div>
      ) : (
        <div className="overflow-hidden rounded-xl border border-[var(--border-soft)]">
          <div className="grid grid-cols-[1fr_0.42fr_0.42fr_0.42fr] gap-2 bg-[var(--surface-faint)] px-4 py-3 text-xs font-semibold uppercase tracking-[0.12em] text-[var(--brand-slate)]">
            <span>Group</span>
            <span className="text-right">Targets</span>
            <span className="text-right">Response</span>
            <span className="text-right">Quotes</span>
          </div>
          {visibleRows.map((row) => (
            <div
              key={`${row.dimension}-${row.value}`}
              className="grid grid-cols-[1fr_0.42fr_0.42fr_0.42fr] gap-2 border-t border-[var(--border-soft)] px-4 py-3 text-sm text-[var(--brand-slate)]"
            >
              <span className="min-w-0 truncate font-medium text-[var(--brand-navy)]">{row.value}</span>
              <span className="text-right tabular-nums">{formatNumber(row.dealer_targets_attempted)}</span>
              <span className="text-right tabular-nums">{formatPercent(row.first_response_rate)}</span>
              <span className="text-right tabular-nums">{formatPercent(row.usable_quote_yield_rate)}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function AutopilotOutcomeList({
  title,
  values,
  emptyLabel,
}: {
  title: string;
  values: Record<string, number>;
  emptyLabel: string;
}) {
  const entries = Object.entries(values)
    .filter(([, value]) => value > 0)
    .sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]))
    .slice(0, 8);

  return (
    <div className="rounded-[1.15rem] border border-[var(--border-soft)] bg-white p-5 shadow-[0_1px_2px_rgba(15,23,42,0.04)] sm:rounded-[1.35rem]">
      <h4 className="text-lg font-semibold text-[var(--brand-navy)]">{title}</h4>
      {entries.length === 0 ? (
        <p className="mt-3 rounded-xl border border-dashed border-[var(--border-soft)] bg-[var(--surface-faint)] px-4 py-5 text-sm text-[var(--brand-slate)]">
          {emptyLabel}
        </p>
      ) : (
        <div className="mt-3 space-y-2">
          {entries.map(([label, value]) => (
            <div
              key={label}
              className="flex items-center justify-between gap-3 rounded-xl border border-[var(--border-soft)] bg-[var(--surface-faint)] px-4 py-3 text-sm"
            >
              <span className="min-w-0 truncate font-medium text-[var(--brand-navy)]">{label}</span>
              <span className="tabular-nums text-[var(--brand-slate)]">{formatNumber(value)}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function InlineNote({ children }: { children: React.ReactNode }) {
  return (
    <div className="mt-4 rounded-xl border border-[var(--border-soft)] bg-[var(--surface-faint)] px-4 py-3 text-sm leading-6 text-[var(--brand-slate)]">
      {children}
    </div>
  );
}

function countEvent(summary: ProductEventSummaryRecord | null, eventName: string) {
  return summary?.counts_by_event[eventName] ?? 0;
}

function formatNumber(value: number) {
  return new Intl.NumberFormat(undefined, { maximumFractionDigits: 0 }).format(value);
}

function formatPercent(value: number | null) {
  if (value === null) {
    return "-";
  }

  return new Intl.NumberFormat(undefined, {
    style: "percent",
    maximumFractionDigits: 0,
  }).format(value);
}

function formatDay(value: string) {
  const parsed = new Date(`${value}T00:00:00Z`);
  if (Number.isNaN(parsed.valueOf())) {
    return value;
  }

  return new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
    timeZone: "UTC",
  }).format(parsed);
}
