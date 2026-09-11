"use client";

import { useMemo, useState } from "react";
import { CarFront, Inbox, MapPin, PackageCheck, RefreshCw, ShieldCheck, Timer } from "lucide-react";
import LocalTimestamp from "@/components/LocalTimestamp";
import { getApiUrl } from "@/lib/api";
import type { LaunchInterestRecentSubmissionRecord, LaunchInterestSummaryRecord } from "@/lib/types";

type OperatorLaunchInterestSummaryProps = {
  initialSummary: LaunchInterestSummaryRecord | null;
};

type CountEntry = {
  label: string;
  count: number;
};

export default function OperatorLaunchInterestSummary({
  initialSummary,
}: OperatorLaunchInterestSummaryProps) {
  const [summary, setSummary] = useState(initialSummary);
  const [busy, setBusy] = useState(false);
  const [status, setStatus] = useState<string | null>(
    initialSummary ? null : "Founding access interest could not be loaded.",
  );

  const packageEntries = useMemo(() => toCountEntries(summary?.by_package), [summary?.by_package]);
  const locationEntries = useMemo(() => toCountEntries(summary?.by_state), [summary?.by_state]);
  const timingEntries = useMemo(() => toCountEntries(summary?.by_timing), [summary?.by_timing]);
  const recentSubmissions = summary?.recent_submissions ?? [];
  const hasInterest = Boolean(summary && summary.total_count > 0);

  async function loadSummary() {
    setBusy(true);
    setStatus(null);

    try {
      const response = await fetch(getApiUrl("/api/admin/launch-interest/summary"), {
        cache: "no-store",
        credentials: "same-origin",
      });

      if (!response.ok) {
        throw new Error(`Launch interest summary returned ${response.status}`);
      }

      setSummary((await response.json()) as LaunchInterestSummaryRecord);
    } catch {
      setStatus("Founding access interest could not be refreshed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="space-y-5 rounded-[1.15rem] border border-[var(--border-soft)] bg-white p-6 shadow-[0_1px_2px_rgba(15,23,42,0.05)] sm:rounded-[1.35rem]">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
            Founding access interest
          </p>
          <h2 className="mt-2 text-2xl font-semibold text-[var(--brand-navy)]">
            Package demand and early buyer signals
          </h2>
          <p className="mt-2 max-w-3xl text-sm leading-6 text-[var(--brand-slate)]">
            Read-only operator visibility for founding package interest. Recent rows are privacy-safe by default: no full email addresses, no raw ZIP codes, no payment data, and no outreach actions.
          </p>
        </div>
        <button
          type="button"
          onClick={loadSummary}
          disabled={busy}
          className="inline-flex items-center justify-center gap-2 rounded-full border border-[var(--border-soft)] bg-white px-4 py-2 text-sm font-medium text-[var(--brand-navy)] transition hover:bg-[var(--surface-mist)] disabled:opacity-50"
        >
          <RefreshCw className="h-4 w-4" />
          Refresh
        </button>
      </div>

      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
        <SafetyChip label="Interest only - no payment collected" enabled={summary?.no_payment_collected ?? true} />
        <SafetyChip label="No subscription started" enabled={summary?.no_subscription_started ?? true} />
        <SafetyChip label="No checkout session created" enabled={summary?.no_checkout_session_created ?? true} />
        <SafetyChip label="No outbound email campaign started" enabled={summary?.no_outbound_email_campaign_started ?? true} />
      </div>

      {status ? <InlineNote>{status}</InlineNote> : null}

      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <MetricCard
          icon={<Inbox className="h-5 w-5" />}
          label="Total interest"
          value={summary?.total_count ?? 0}
          helper="Unique email/package records"
        />
        <MetricCard
          icon={<CarFront className="h-5 w-5" />}
          label="Vehicle context"
          value={summary?.with_vehicle_count ?? 0}
          helper="Rows with year, make, or model hints"
        />
        <MetricCard
          icon={<RefreshCw className="h-5 w-5" />}
          label="Idempotent updates"
          value={summary?.idempotent_update_count ?? 0}
          helper="Duplicate email/package submissions updated"
        />
        <div className="rounded-xl border border-[var(--border-soft)] bg-[var(--surface-faint)] px-5 py-4">
          <p className="text-xs font-semibold uppercase tracking-[0.12em] text-[var(--brand-slate)]">
            Generated
          </p>
          <p className="mt-2 text-sm font-semibold text-[var(--brand-navy)]">
            <LocalTimestamp value={summary?.generated_at ?? null} fallback="Not loaded" />
          </p>
          <p className="mt-2 text-sm leading-6 text-[var(--brand-slate)]">
            Operator-only summary, not buyer-facing public copy.
          </p>
        </div>
      </div>

      <div className="grid gap-5 xl:grid-cols-3">
        <CountList
          icon={<PackageCheck className="h-5 w-5" />}
          title="Package demand"
          emptyLabel="No package interest yet."
          entries={packageEntries}
        />
        <CountList
          icon={<MapPin className="h-5 w-5" />}
          title="State / ZIP prefix"
          emptyLabel="No location signals yet."
          entries={locationEntries}
        />
        <CountList
          icon={<Timer className="h-5 w-5" />}
          title="Timing"
          emptyLabel="No timing signals yet."
          entries={timingEntries}
        />
      </div>

      <div className="rounded-xl border border-[var(--border-soft)] bg-white">
        <div className="border-b border-[var(--border-soft)] px-5 py-4">
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-slate)]">
            Recent privacy-safe submissions
          </p>
          <p className="mt-1 text-sm leading-6 text-[var(--brand-slate)]">
            Masked contact and redacted location only. This is not an outreach list and does not start follow-up automation.
          </p>
        </div>
        {!hasInterest ? (
          <div className="px-5 py-8 text-sm leading-6 text-[var(--brand-slate)]">
            No founding access interest has been recorded yet.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="min-w-full text-left text-sm">
              <thead className="bg-[var(--surface-faint)] text-xs font-semibold uppercase tracking-[0.12em] text-[var(--brand-slate)]">
                <tr>
                  <th className="px-4 py-3">Package</th>
                  <th className="px-4 py-3">Contact</th>
                  <th className="px-4 py-3">Location</th>
                  <th className="px-4 py-3">Vehicle</th>
                  <th className="px-4 py-3">Timing</th>
                  <th className="px-4 py-3 text-right">Updated</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-soft)]">
                {recentSubmissions.map((submission) => (
                  <RecentRow key={submission.id} submission={submission} />
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </section>
  );
}

function SafetyChip({ label, enabled }: { label: string; enabled: boolean }) {
  return (
    <div className="flex items-center gap-2 rounded-xl border border-[var(--border-soft)] bg-[var(--surface-faint)] px-4 py-3 text-sm font-semibold text-[var(--brand-navy)]">
      <ShieldCheck className={`h-4 w-4 ${enabled ? "text-emerald-700" : "text-rose-700"}`} />
      {label}
    </div>
  );
}

function MetricCard({
  icon,
  label,
  value,
  helper,
}: {
  icon: React.ReactNode;
  label: string;
  value: number;
  helper: string;
}) {
  return (
    <div className="rounded-xl border border-[var(--border-soft)] bg-white px-5 py-4 shadow-[0_1px_2px_rgba(15,23,42,0.04)]">
      <div className="flex items-center justify-between gap-3">
        <p className="text-xs font-semibold uppercase tracking-[0.12em] text-[var(--brand-slate)]">
          {label}
        </p>
        <div className="text-[var(--brand-teal)]">{icon}</div>
      </div>
      <p className="mt-2 text-3xl font-semibold tabular-nums text-[var(--brand-navy)]">
        {formatNumber(value)}
      </p>
      <p className="mt-2 text-sm leading-6 text-[var(--brand-slate)]">{helper}</p>
    </div>
  );
}

function CountList({
  icon,
  title,
  emptyLabel,
  entries,
}: {
  icon: React.ReactNode;
  title: string;
  emptyLabel: string;
  entries: CountEntry[];
}) {
  return (
    <div className="rounded-xl border border-[var(--border-soft)] bg-white p-5">
      <div className="mb-4 flex items-center gap-3">
        <div className="rounded-xl bg-[var(--surface-mist)] p-3 text-[var(--brand-navy)]">{icon}</div>
        <h3 className="text-lg font-semibold text-[var(--brand-navy)]">{title}</h3>
      </div>
      {entries.length === 0 ? (
        <p className="text-sm leading-6 text-[var(--brand-slate)]">{emptyLabel}</p>
      ) : (
        <div className="space-y-2">
          {entries.map((entry) => (
            <div
              key={entry.label}
              className="flex items-center justify-between gap-3 rounded-lg bg-[var(--surface-faint)] px-3 py-2 text-sm"
            >
              <span className="font-medium text-[var(--brand-navy)]">{entry.label}</span>
              <span className="tabular-nums text-[var(--brand-slate)]">{formatNumber(entry.count)}</span>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

function RecentRow({ submission }: { submission: LaunchInterestRecentSubmissionRecord }) {
  return (
    <tr className="text-[var(--brand-slate)]">
      <td className="px-4 py-3 font-medium text-[var(--brand-navy)]">{formatPackage(submission.package_id)}</td>
      <td className="px-4 py-3">
        <div>{submission.masked_email}</div>
        {submission.duplicate_update_recorded ? (
          <div className="mt-1 text-xs uppercase tracking-[0.12em] text-[var(--brand-slate)]">
            Idempotent update
          </div>
        ) : null}
      </td>
      <td className="px-4 py-3">{submission.location_label}</td>
      <td className="px-4 py-3">{formatVehicle(submission)}</td>
      <td className="px-4 py-3">{submission.timing || "Not specified"}</td>
      <td className="px-4 py-3 text-right">
        <LocalTimestamp value={submission.updated_at || submission.created_at} fallback="Unknown" />
      </td>
    </tr>
  );
}

function InlineNote({ children }: { children: React.ReactNode }) {
  return (
    <div className="rounded-xl border border-[var(--border-soft)] bg-[var(--surface-faint)] px-4 py-3 text-sm leading-6 text-[var(--brand-slate)]">
      {children}
    </div>
  );
}

function toCountEntries(counts: Record<string, number> | undefined) {
  return Object.entries(counts ?? {})
    .map(([label, count]) => ({ label: formatPackage(label), count }))
    .sort((a, b) => b.count - a.count || a.label.localeCompare(b.label));
}

function formatPackage(value: string) {
  return value
    .split("_")
    .filter(Boolean)
    .map((part) => part[0]?.toUpperCase() + part.slice(1))
    .join(" ");
}

function formatVehicle(submission: LaunchInterestRecentSubmissionRecord) {
  if (!submission.vehicle_context_provided) {
    return "Not provided";
  }
  return [submission.vehicle_year, submission.vehicle_make, submission.vehicle_model]
    .filter(Boolean)
    .join(" ");
}

function formatNumber(value: number) {
  return new Intl.NumberFormat(undefined, { maximumFractionDigits: 0 }).format(value);
}
