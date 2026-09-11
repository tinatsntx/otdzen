import Link from "next/link";
import { ApiRequestError, fetchApiJsonStrict } from "@/lib/server-api";
export const dynamic = "force-dynamic";

type Queue = { launch_blockers: string[]; engagements: { id: number; vehicle_request_id: number; status: string; exception_code: string | null; owner_minutes: number; provider_cost_cents: number; reserved_cost_cents: number; payment_status: string; refund_status: string }[] };
export default async function PilotOperationsPage() {
  let queue: Queue | null = null;
  try {
    queue = await fetchApiJsonStrict<Queue>("/api/pilot/operator/exceptions");
  } catch (error) {
    if (error instanceof ApiRequestError && (error.status === 401 || error.status === 403)) {
      queue = null;
    } else {
      throw error;
    }
  }
  return <section className="space-y-5"><h1 className="text-3xl font-semibold">Pilot operations</h1>
    <p className="text-sm">One active paid engagement. $10 provider budget. Initial target: 15 owner minutes. Actual costs are separate from unreconciled reserves.</p>
    {queue ? <><p className="rounded-xl bg-amber-50 p-4 text-sm">Launch blockers: {queue.launch_blockers.join(", ").replaceAll("_", " ") || "None recorded; existing outreach kill switches still apply."}</p>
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
