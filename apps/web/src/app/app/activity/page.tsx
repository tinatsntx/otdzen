import Link from "next/link";
import type { ReactNode } from "react";
import { Fingerprint } from "lucide-react";
import LocalTimestamp from "@/components/LocalTimestamp";
import { buildAuditKeyFacts, formatAuditEventLabel, isLowSignalAuditEvent, summarizeAuditEvent } from "@/lib/audit-events";
import { fetchApiJson } from "@/lib/server-api";
import type { AuditEventRecord } from "@/lib/types";
import { SectionHeader, StatusChip, Surface } from "@otdzen/ui";

export const dynamic = "force-dynamic";

async function getAuditEvents(limit: number) {
  // Null renders the explicit "could not be loaded" notice below.
  return fetchApiJson<AuditEventRecord[]>(`/api/audit-events?limit=${limit}`);
}

export default async function ActivityPage({
  searchParams,
}: {
  searchParams: Promise<{ show?: string }>;
}) {
  const params = await searchParams;
  const showAll = params.show === "all";
  const events = await getAuditEvents(showAll ? 100 : 80);
  const filteredEvents = events === null ? null : showAll ? events : events.filter((event) => !isLowSignalAuditEvent(event.event_type));
  const visibleEvents = filteredEvents ?? [];
  const hiddenCount = showAll || events === null ? 0 : events.length - visibleEvents.length;

  return (
    <div className="space-y-6">
      <Surface tone="default" padding="lg">
        <SectionHeader
          eyebrow="Audit trail"
          title="Buyer, system, and approval activity"
          description="The timeline keeps sourcing, pricing, and approvals attributable without forcing routine worker heartbeat noise into the default view."
        />
      </Surface>

      <Surface tone="default" padding="lg">
        <div className="flex flex-col gap-4 md:flex-row md:items-center md:justify-between">
          <div className="flex items-center gap-3">
            <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-[var(--surface-muted)] text-[var(--brand-teal)]">
              <Fingerprint className="h-5 w-5" />
            </div>
            <div>
              <h2 className="text-xl font-semibold text-[var(--brand-navy)]">Timeline</h2>
              <p className="text-sm leading-7 text-[var(--brand-slate)]">
                Sign-ins, sourcing, quote ingestion, messaging, and approvals appear here in chronological order.
              </p>
            </div>
          </div>

          <div className="flex flex-wrap gap-2">
            <TimelineFilterLink href="/app/activity" active={!showAll}>
              Show signal first
            </TimelineFilterLink>
            <TimelineFilterLink href="/app/activity?show=all" active={showAll}>
              Show technical events
            </TimelineFilterLink>
          </div>
        </div>

        {hiddenCount > 0 ? (
          <div className="mt-6 rounded-[1.35rem] border border-[var(--border-soft)] bg-[var(--surface-muted)] px-5 py-4 text-sm leading-7 text-[var(--brand-slate)]">
            Hidden {hiddenCount} low-signal event{hiddenCount === 1 ? "" : "s"} like IMAP polling and policy heartbeat checks. Use{" "}
            <Link href="/app/activity?show=all" className="font-medium text-[var(--brand-teal)] hover:underline">
              technical events
            </Link>{" "}
            if you need the raw stream.
          </div>
        ) : null}

        {events === null ? (
          <div className="mt-8 rounded-[1.5rem] border border-dashed border-[var(--border-soft)] bg-[var(--surface-muted)] px-6 py-10 text-sm leading-7 text-[var(--brand-slate)]">
            Recent audit activity could not be loaded right now. Request-level timelines remain available while the global feed recovers.
          </div>
        ) : visibleEvents.length === 0 && hiddenCount > 0 ? (
          <div className="mt-8 rounded-[1.5rem] border border-dashed border-[var(--border-soft)] bg-[var(--surface-muted)] px-6 py-10 text-sm leading-7 text-[var(--brand-slate)]">
            Only low-signal technical events are present in the current audit window. Open{" "}
            <Link href="/app/activity?show=all" className="font-medium text-[var(--brand-teal)] hover:underline">
              technical events
            </Link>{" "}
            to inspect heartbeat and worker diagnostics directly.
          </div>
        ) : visibleEvents.length === 0 ? (
          <div className="mt-8 rounded-[1.5rem] border border-dashed border-[var(--border-soft)] bg-[var(--surface-muted)] px-6 py-10 text-sm leading-7 text-[var(--brand-slate)]">
            No activity has been recorded yet.
          </div>
        ) : (
          <div className="mt-8 space-y-4">
            {visibleEvents.map((event, index) => {
              const summary = summarizeAuditEvent(event);
              const keyFacts = buildAuditKeyFacts(event);

              return (
                <article key={event.id} className="grid gap-4 md:grid-cols-[3rem_minmax(0,1fr)]">
                  <div className="flex flex-col items-center">
                    <div className="flex h-11 w-11 items-center justify-center rounded-full bg-[var(--surface-muted)] text-[var(--brand-teal)] shadow-[0_10px_18px_rgba(15,23,42,0.06)]">
                      <Fingerprint className="h-4 w-4" />
                    </div>
                    {index < visibleEvents.length - 1 ? <div className="mt-3 h-full w-px bg-[var(--border-soft)]" /> : null}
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
                            {formatAuditEventLabel(event.event_type)}
                          </h3>
                          <p className="mt-1 text-sm leading-7 text-[var(--brand-slate)]">
                            {event.entity_type} #{event.entity_id}
                          </p>
                        </div>
                      </div>
                      <p className="text-sm text-[var(--brand-slate)]">
                        <LocalTimestamp value={event.created_at} />
                      </p>
                    </div>

                    {summary ? (
                      <p className="mt-4 text-sm leading-7 text-[var(--brand-slate)]">{summary}</p>
                    ) : null}

                    {keyFacts.length > 0 ? (
                      <div className="mt-4 flex flex-wrap gap-2">
                        {keyFacts.map((fact) => (
                          <span
                            key={fact}
                            className="rounded-full border border-[var(--border-soft)] bg-white px-3 py-1 text-xs font-medium text-[var(--brand-slate)]"
                          >
                            {fact}
                          </span>
                        ))}
                      </div>
                    ) : null}

                    {Object.entries(event.payload_json ?? {})
                      .filter(([, value]) => typeof value === "string" || typeof value === "number")
                      .slice(0, 6).length > 0 ? (
                      <dl className="mt-4 grid gap-2 rounded-[1.25rem] border border-[var(--border-soft)] bg-white p-4 sm:grid-cols-2">
                        {Object.entries(event.payload_json ?? {})
                          .filter(([, value]) => typeof value === "string" || typeof value === "number")
                          .slice(0, 6)
                          .map(([key, value]) => (
                            <div key={key} className="min-w-0">
                              <dt className="text-[0.68rem] font-semibold uppercase tracking-[0.14em] text-[var(--brand-slate)]">
                                {key.replaceAll("_", " ")}
                              </dt>
                              <dd className="mt-0.5 truncate text-xs leading-6 text-[var(--brand-navy)]">
                                {String(value)}
                              </dd>
                            </div>
                          ))}
                      </dl>
                    ) : null}
                  </Surface>
                </article>
              );
            })}
          </div>
        )}
      </Surface>
    </div>
  );
}

function TimelineFilterLink({
  href,
  active,
  children,
}: {
  href: string;
  active: boolean;
  children: ReactNode;
}) {
  return (
    <Link
      href={href}
      className={`inline-flex rounded-full border px-4 py-2 text-sm font-medium transition ${
        active
          ? "border-[var(--brand-teal)]/25 bg-[var(--brand-teal)]/10 text-[var(--brand-teal)]"
          : "border-[var(--border-soft)] bg-white text-[var(--brand-slate)] hover:border-[var(--brand-teal)]/20 hover:text-[var(--brand-navy)]"
      }`}
    >
      {children}
    </Link>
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
