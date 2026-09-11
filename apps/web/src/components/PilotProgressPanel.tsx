"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

type Progress = { id: number; status: string; payment_status: string; refund_status: string; collection_due_at: string | null; delivery_due_at: string | null; report_available: boolean; exception_code: string | null; actions: { dealer_id: number; kind: string; status: string }[] };
type PilotRequest = { engagement: Progress | null; contract_sha256: string; launch_blockers: string[] };

export default function PilotProgressPanel({ requestId }: { requestId: number }) {
  const [data, setData] = useState<PilotRequest | null>(null);
  const [loadError, setLoadError] = useState("");
  const [notice, setNotice] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [days, setDays] = useState(30);
  useEffect(() => {
    const controller = new AbortController();
    fetch(`/api/pilot/requests/${requestId}`, { signal: controller.signal, cache: "no-store" })
      .then(async (response) => {
        if (response.ok) {
          setData(await response.json());
        } else {
          setLoadError("The pilot status could not be loaded. Refresh to try again.");
        }
      })
      .catch((error) => {
        if (error instanceof DOMException && error.name === "AbortError") return;
        setLoadError("The pilot status could not be loaded. Check your connection and refresh.");
      });
    return () => controller.abort();
  }, [requestId]);
  async function act(action: "eligibility" | "accept" | "cancel") {
    if (!data) return;
    setBusy(true); setNotice("");
    try {
      const url = action === "cancel" ? `/api/pilot/engagements/${data.engagement?.id}/cancel` : `/api/pilot/requests/${requestId}/${action}`;
      const response = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: action === "cancel" ? undefined : JSON.stringify({ new_vehicle: confirmed, purchase_within_days: days, contract_sha256: data.contract_sha256 }) });
      const result = await response.json();
      if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "Unable to update this engagement.");
      if (action === "eligibility") setNotice(result.eligible ? `Eligible scope. ${result.dealers.length} verified dealer contacts. Coverage does not confirm inventory.` : result.reasons.join("; ").replaceAll("_", " "));
      else setData({ ...data, engagement: result });
    } catch (error) { setNotice(error instanceof Error ? error.message : "Please try again."); }
    finally { setBusy(false); }
  }
  if (!data) {
    if (!loadError) return null;
    return <section className="rounded-2xl border border-[var(--border-soft)] bg-white p-5 sm:p-6" aria-labelledby="pilot-title">
      <p className="text-xs font-semibold uppercase tracking-widest text-[var(--brand-teal)]">Texas new-car pilot</p>
      <h2 id="pilot-title" className="mt-2 text-2xl font-semibold text-[var(--brand-navy)]">$99. One configuration. Closing Shield included.</h2>
      <p className="mt-3 rounded-xl bg-amber-50 p-3 text-sm text-amber-950" role="alert">{loadError}</p>
    </section>;
  }
  const engagement = data.engagement;
  const deadline = (value: string | null) => value ? new Date(value.endsWith("Z") ? value : `${value}Z`).toLocaleString("en-US", { timeZone: "America/Chicago", timeZoneName: "short" }) : "Starts after payment and outreach approval";
  return <section className="rounded-2xl border border-[var(--border-soft)] bg-white p-5 sm:p-6" aria-labelledby="pilot-title">
    <p className="text-xs font-semibold uppercase tracking-widest text-[var(--brand-teal)]">Texas new-car pilot</p>
    <h2 id="pilot-title" className="mt-2 text-2xl font-semibold text-[var(--brand-navy)]">$99. One configuration. Closing Shield included.</h2>
    <p className="mt-3 text-sm leading-6">Up to ten Texas dealers in your approved radius, one coordinated counteroffer round to up to three dealers, and an evidence report within five business days. No existing quote required.</p>
    {data.launch_blockers.length > 0 && <p className="mt-3 rounded-xl bg-amber-50 p-3 text-sm text-amber-950">Paid pilot unavailable pending qualified Texas legal review and operational acceptance.</p>}
    <details className="mt-4 text-sm leading-6"><summary className="cursor-pointer font-semibold">Proposed scope, refunds and data sharing</summary>
      <p>100-mile default radius, 250-mile maximum. One make/model/year/trim/drivetrain with agreed colors and options. No silent expansion, lease or trade negotiation.</p>
      <p>Three collection days plus two counteroffer/report days, Central Time excluding weekends and observed federal holidays. One initial email, one reminder or clarification, and at most one counteroffer per dealer.</p>
      <p>Zero usable quotes or cancellation before first outreach: automatic refund. One or two usable quotes: deliver available evidence. Disputed cases and uncertain sends require review.</p>
      <p>Only the approved vehicle request and masked reply channel are shared. No identity documents, credit, deposits, signing or purchase commitments. Revisions before outreach require fresh approval; a different configuration after outreach requires a new engagement.</p>
    </details>
    {engagement ? <div className="mt-5 space-y-3 text-sm">
      <p><strong>Service:</strong> {engagement.status.replaceAll("_", " ")} · <strong>Payment:</strong> {engagement.payment_status} · <strong>Refund:</strong> {engagement.refund_status.replaceAll("_", " ")}</p>
      <p>Collection: {deadline(engagement.collection_due_at)}<br />Report: {deadline(engagement.delivery_due_at)}</p>
      {engagement.exception_code && <p role="status">Needs review: {engagement.exception_code.replaceAll("_", " ")}</p>}
      <p>{engagement.actions.filter((action) => action.kind === "kickoff" && action.status === "sent").length} dealers contacted.</p>
      {engagement.report_available && <Link className="font-semibold underline" href={`/app/pilot/${engagement.id}`}>View report and PDF</Link>}
      {!["cancelled", "completed"].includes(engagement.status) && <button className="block rounded-lg border px-4 py-2" disabled={busy} onClick={() => act("cancel")}>Cancel engagement and stop pending outreach</button>}
    </div> : <div className="mt-5 space-y-3 text-sm">
      <label className="block">Purchase timeframe <select aria-label="Purchase timeframe" className="ml-3 rounded border p-2" value={days} onChange={(event) => setDays(Number(event.target.value))}><option value={30}>Within 30 days</option><option value={60}>Within 60 days</option><option value={90}>Within 90 days</option></select></label>
      <label className="flex items-start gap-3"><input type="checkbox" className="mt-1" checked={confirmed} onChange={(event) => setConfirmed(event.target.checked)} />I confirm this is a new-car purchase, not a lease or trade negotiation, and I reviewed the proposed scope above.</label>
      <div className="flex flex-wrap gap-3"><button className="rounded-lg border px-4 py-2 disabled:opacity-50" disabled={busy || !confirmed} onClick={() => act("eligibility")}>Check eligibility without paying</button>
      <button className="rounded-lg bg-[var(--brand-navy)] px-4 py-2 text-white disabled:opacity-50" disabled={busy || !confirmed || data.launch_blockers.length > 0} onClick={() => act("accept")}>Accept scope and continue</button></div>
    </div>}
    {notice && <p className="mt-4 text-sm" role="status">{notice}</p>}
  </section>;
}
