import Link from "next/link";
import { ApiRequestError, fetchApiJsonStrict } from "@/lib/server-api";
export const dynamic = "force-dynamic";

type Queue = { launch_blockers: string[]; engagements: { id: number; vehicle_request_id: number; status: string; exception_code: string | null; owner_minutes: number; provider_cost_cents: number; reserved_cost_cents: number; payment_status: string; refund_status: string }[] };
type RefundReport = { events: { audit_event_id: number; created_at: string | null; payment_id: string; buyer_id: number | null; activation_request_id: number | null; recording_reason: string | null; webhook_event_id: string | null }[]; next_before_id: number | null };
export default async function PilotOperationsPage({ searchParams }: { searchParams: Promise<{ before_refund_event_id?: string }> }) {
  const params = await searchParams;
  const candidate = Number(params.before_refund_event_id);
  const beforeId = Number.isSafeInteger(candidate) && candidate > 0 ? candidate : null;
  let queue: Queue | null = null;
  let refundReport: RefundReport | null = null;
  try {
    queue = await fetchApiJsonStrict<Queue>("/api/pilot/operator/exceptions");
    refundReport = await fetchApiJsonStrict<RefundReport>(`/api/pilot/operator/refund-recording-failures${beforeId ? `?before_id=${beforeId}` : ""}`);
  } catch (error) {
    if (error instanceof ApiRequestError && (error.status === 401 || error.status === 403)) {
      queue = null;
      refundReport = null;
    } else {
      throw error;
    }
  }
  return <section className="space-y-5"><h1 className="text-3xl font-semibold">Pilot operations</h1>
    <p className="text-sm">One active paid engagement. $10 provider budget. Initial target: 15 owner minutes. Actual costs are separate from unreconciled reserves.</p>
    {queue ? <><p className="rounded-xl bg-amber-50 p-4 text-sm">Launch blockers: {queue.launch_blockers.join(", ").replaceAll("_", " ") || "None recorded; existing outreach kill switches still apply."}</p>
      {refundReport && <section className="space-y-3 rounded-2xl border bg-white p-5">
        <h2 className="text-xl font-semibold">Refund recording exceptions</h2>
        <p className="text-sm">Stripe confirmed these refunds, but the local refund record could not be saved. These are historical audit events; review current bookkeeping and buyer notification status.</p>
        {!refundReport.events.length && <p className="text-sm">No refund recording exceptions in this report.</p>}
        {refundReport.events.map((event) => <article key={event.audit_event_id} className="space-y-1 border-t pt-3 text-sm">
          <h3 className="font-semibold">Payment {event.payment_id} · Audit event {event.audit_event_id}</h3>
          <p>Buyer: {event.buyer_id ?? "Unknown"} · Activation request: {event.activation_request_id ?? "Unknown"}</p>
          <p>Recording reason: <code>{event.recording_reason ?? "unknown_recording_reason"}</code></p>
          <p>Webhook event: {event.webhook_event_id ?? "Unknown"}</p>
          <p>Recorded: <time dateTime={event.created_at ?? undefined}>{event.created_at ?? "Unknown"}</time></p>
        </article>)}
        <nav aria-label="Refund recording report pages" className="flex gap-4 text-sm underline">
          {beforeId && <Link href="/app/admin/pilot">Latest refund events</Link>}
          {refundReport.next_before_id && <Link href={`/app/admin/pilot?before_refund_event_id=${refundReport.next_before_id}`}>Older refund events</Link>}
        </nav>
      </section>}
      {!queue.engagements.length && <p>No pilot engagements.</p>}
      <div className="grid gap-4 md:grid-cols-2">{queue.engagements.map((row) => <article key={row.id} className="space-y-2 rounded-2xl border bg-white p-5">
        <h2 className="text-xl font-semibold">Engagement {row.id}</h2><p>{row.status.replaceAll("_", " ")}</p>
        <p className="text-sm">Payment: {row.payment_status} · Refund: {row.refund_status}</p>
        <p className="text-sm">Owner: {row.owner_minutes} minutes · Actual: ${(row.provider_cost_cents / 100).toFixed(2)} · Reserved: ${(row.reserved_cost_cents / 100).toFixed(2)}</p>
        <p className="text-sm">{row.exception_code?.replaceAll("_", " ") || "No recorded exception"}</p>
        <Link className="text-sm underline" href={`/app/requests/${row.vehicle_request_id}`}>Open request and allowed actions</Link>
      </article>)}</div></> : <p>Operator authentication is required to view this queue.</p>}
  </section>;
}
