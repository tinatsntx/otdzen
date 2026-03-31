import { Fingerprint } from "lucide-react";
import { fetchApiJson } from "@/lib/server-api";
import type { AuditEventRecord } from "@/lib/types";
import { SectionHeader, StatusChip, Surface } from "@otdzen/ui";

export const dynamic = "force-dynamic";

async function getAuditEvents() {
  try {
    return (await fetchApiJson<AuditEventRecord[]>("/api/audit-events?limit=50")) ?? [];
  } catch (error) {
    console.error("Failed to fetch audit events:", error);
    return [];
  }
}

export default async function ActivityPage() {
  const events = await getAuditEvents();

  return (
    <div className="space-y-6">
      <Surface tone="default" padding="lg">
        <SectionHeader
          eyebrow="Audit trail"
          title="Buyer, system, and approval activity"
          description="The timeline keeps sourcing, pricing, and approvals attributable without making the default workspace feel technical."
        />
      </Surface>

      <Surface tone="default" padding="lg">
        <div className="flex items-center gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-[var(--surface-muted)] text-[var(--brand-teal)]">
            <Fingerprint className="h-5 w-5" />
          </div>
          <div>
            <h2 className="text-xl font-semibold text-[var(--brand-navy)]">Timeline</h2>
            <p className="text-sm leading-7 text-[var(--brand-slate)]">
              Sign-ins, quote ingestion, messaging, and approvals appear here in chronological order.
            </p>
          </div>
        </div>

        {events.length === 0 ? (
          <div className="mt-8 rounded-[1.5rem] border border-dashed border-[var(--border-soft)] bg-[var(--surface-muted)] px-6 py-10 text-sm leading-7 text-[var(--brand-slate)]">
            No activity has been recorded yet.
          </div>
        ) : (
          <div className="mt-8 space-y-4">
            {events.map((event, index) => (
              <article key={event.id} className="grid gap-4 md:grid-cols-[3rem_minmax(0,1fr)]">
                <div className="flex flex-col items-center">
                  <div className="flex h-11 w-11 items-center justify-center rounded-full bg-[var(--surface-muted)] text-[var(--brand-teal)] shadow-[0_10px_18px_rgba(15,23,42,0.06)]">
                    <Fingerprint className="h-4 w-4" />
                  </div>
                  {index < events.length - 1 ? <div className="mt-3 h-full w-px bg-[var(--border-soft)]" /> : null}
                </div>
                <Surface tone="muted" padding="md" className="rounded-[1.5rem]">
                  <div className="flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
                    <div className="space-y-3">
                      <div className="flex flex-wrap items-center gap-2">
                        <StatusChip tone={actorTone(event.actor_type)}>{event.actor_type}</StatusChip>
                        <span className="text-sm text-[var(--brand-slate)]">{event.actor_label}</span>
                      </div>
                      <div>
                        <h3 className="text-lg font-semibold text-[var(--brand-navy)]">
                          {formatEventLabel(event.event_type)}
                        </h3>
                        <p className="mt-1 text-sm leading-7 text-[var(--brand-slate)]">
                          {event.entity_type} #{event.entity_id}
                        </p>
                      </div>
                    </div>
                    <p className="text-sm text-[var(--brand-slate)]">{formatTimestamp(event.created_at)}</p>
                  </div>

                  {Object.keys(event.payload_json ?? {}).length > 0 ? (
                    <pre className="mt-4 overflow-x-auto rounded-[1.25rem] border border-[var(--border-soft)] bg-white p-4 text-xs leading-6 text-[var(--brand-slate)]">
                      {JSON.stringify(event.payload_json, null, 2)}
                    </pre>
                  ) : null}
                </Surface>
              </article>
            ))}
          </div>
        )}
      </Surface>
    </div>
  );
}

function actorTone(actorType: string) {
  switch (actorType.toLowerCase()) {
    case "buyer":
      return "info";
    case "dealer":
      return "warning";
    case "system":
      return "success";
    default:
      return "neutral";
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
