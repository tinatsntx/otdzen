import { ShieldCheck } from "lucide-react";
import type { LaunchInterestRecentSubmissionRecord } from "@/lib/types";

export function SafetyChip({ label, enabled }: { label: string; enabled: boolean }) {
  return (
    <div className="flex items-center gap-2 rounded-xl border border-[var(--border-soft)] bg-[var(--surface-faint)] px-4 py-3 text-sm font-semibold text-[var(--brand-navy)]">
      <ShieldCheck className={`h-4 w-4 ${enabled ? "text-emerald-700" : "text-rose-700"}`} />
      {label}
    </div>
  );
}

export function InlineNote({ children }: { children: React.ReactNode }) {
  return (
    <div className="rounded-xl border border-[var(--border-soft)] bg-[var(--surface-faint)] px-4 py-3 text-sm leading-6 text-[var(--brand-slate)]">
      {children}
    </div>
  );
}

export function pruneBySubmissionId<T>(
  current: Record<number, T>,
  submissions: ReadonlyArray<{ id: number }>,
): Record<number, T> {
  const ids = new Set(submissions.map((submission) => submission.id));
  return Object.fromEntries(Object.entries(current).filter(([id]) => ids.has(Number(id))));
}

export function formatPackage(value: string) {
  return value
    .split("_")
    .filter(Boolean)
    .map((part) => part[0]?.toUpperCase() + part.slice(1))
    .join(" ");
}

export function formatVehicle(submission: LaunchInterestRecentSubmissionRecord) {
  if (!submission.vehicle_context_provided) {
    return "Not provided";
  }
  return [submission.vehicle_year, submission.vehicle_make, submission.vehicle_model]
    .filter(Boolean)
    .join(" ");
}
