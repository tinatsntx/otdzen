import { Fingerprint, ShieldCheck } from "lucide-react";
import { fetchApiJson } from "@/lib/server-api";
import type { AuditEventRecord } from "@/lib/types";

export const dynamic = "force-dynamic";

async function getAuditEvents() {
  try {
    return (await fetchApiJson<AuditEventRecord[]>("/api/audit-events?limit=50")) ?? [];
  } catch (error) {
    console.error("Failed to fetch audit events:", error);
    return [];
  }
}

function formatTimestamp(value: string | null): string {
  if (!value) {
    return "Unknown time";
  }

  const parsed = new Date(value);
  if (Number.isNaN(parsed.valueOf())) {
    return value;
  }

  return parsed.toLocaleString("en-US", {
    dateStyle: "medium",
    timeStyle: "short",
  });
}

function formatEventLabel(value: string): string {
  return value.replace(/\./g, " | ").replace(/_/g, " ");
}

export default async function ActivityPage() {
  const events = await getAuditEvents();

  return (
    <div className="space-y-6 animate-in fade-in slide-in-from-bottom-4 duration-1000">
      <header className="rounded-[1.75rem] border border-white/10 bg-[rgba(15,23,42,0.74)] p-6 backdrop-blur-sm">
        <p className="text-xs font-semibold uppercase tracking-[0.26em] text-[var(--brand-teal)]">
          Audit trail
        </p>
        <h2 className="mt-2 flex items-center gap-3 text-3xl font-semibold text-white">
          <Fingerprint className="h-7 w-7 text-emerald-300" />
          Buyer, system, and approval activity
        </h2>
        <p className="mt-3 max-w-3xl text-sm leading-7 text-slate-300">
          Sign-ins, request creation, quote ingestion, approvals, and outbound sends are recorded
          here so Deal Rescue has an accountable operational trail.
        </p>
      </header>

      {events.length === 0 ? (
        <div className="rounded-[1.5rem] border border-white/10 bg-[rgba(15,23,42,0.72)] p-8 text-center text-sm text-slate-500 backdrop-blur-sm">
          No activity has been recorded yet.
        </div>
      ) : (
        <div className="space-y-4">
          {events.map((event) => (
            <article
              key={event.id}
              className="rounded-[1.5rem] border border-white/10 bg-[rgba(15,23,42,0.76)] p-5 backdrop-blur-sm"
            >
              <div className="flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
                <div className="space-y-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="inline-flex items-center gap-2 rounded-full border border-emerald-300/20 bg-emerald-300/10 px-3 py-1 text-xs font-semibold uppercase tracking-[0.18em] text-emerald-200">
                      <ShieldCheck className="h-3.5 w-3.5" />
                      {event.actor_type}
                    </span>
                    <span className="text-sm text-slate-400">{event.actor_label}</span>
                  </div>
                  <h3 className="text-lg font-semibold text-white">{formatEventLabel(event.event_type)}</h3>
                  <p className="text-sm text-slate-400">
                    {event.entity_type} #{event.entity_id}
                  </p>
                </div>
                <p className="text-sm text-slate-500">{formatTimestamp(event.created_at)}</p>
              </div>

              {Object.keys(event.payload_json ?? {}).length > 0 ? (
                <div className="mt-4 overflow-hidden rounded-2xl border border-white/5 bg-black/20">
                  <pre className="overflow-x-auto p-4 text-xs leading-6 text-slate-300">
                    {JSON.stringify(event.payload_json, null, 2)}
                  </pre>
                </div>
              ) : null}
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
