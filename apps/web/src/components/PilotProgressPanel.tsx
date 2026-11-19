"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

type Progress = { id: number; status: string; contract_current: boolean; scope: { purchase_within_days: number; new_vehicle: boolean }; payment_status: string; refund_status: string; collection_due_at: string | null; delivery_due_at: string | null; report_available: boolean; exception_code: string | null; actions: { dealer_id: number; kind: string; status: string }[] };
type PilotContract = { version: string; price_cents: number; currency: string; default_radius_miles: number; maximum_radius_miles: number; maximum_dealers: number; maximum_counter_dealers: number; collection_business_days: number; delivery_business_days: number; included: string[]; excluded: string[]; routine_authority: string[]; automatic_refunds: string[]; shortfall_policy: string; scope_changes: string; data_sharing: string; retention: string; calendar: string };
type PilotRequest = { engagement: Progress | null; contract: PilotContract; contract_sha256: string; launch_blockers: string[] };

function refundLabel(status: string): string {
  const statuses = status.split(",").map((value) => value.trim());
  if (statuses.includes("review_required")) return "Under review";
  if (statuses.some((value) => ["pending", "processing", "sending", "reconciling"].includes(value))) return "Refund in progress";
  if (statuses.includes("succeeded")) return "Refunded";
  if (statuses.includes("not_requested")) return "Not requested";
  return "Refund status unavailable";
}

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
      const existingScope = action === "accept" && data.engagement && !data.engagement.contract_current ? data.engagement.scope : null;
      const response = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: action === "cancel" ? undefined : JSON.stringify({ new_vehicle: existingScope?.new_vehicle ?? confirmed, purchase_within_days: existingScope?.purchase_within_days ?? days, contract_sha256: data.contract_sha256 }) });
      const result = await response.json();
      if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "Unable to update this engagement.");
      if (action === "eligibility") setNotice(result.eligible ? `Eligible scope. ${result.dealers.length} verified dealer contacts. Coverage does not confirm inventory.` : result.reasons.join("; ").replaceAll("_", " "));
      else {
        setData({ ...data, engagement: result });
        if (action === "accept") window.dispatchEvent(new Event(`otdzen:pilot-contract-accepted:${requestId}`));
      }
    } catch (error) { setNotice(error instanceof Error ? error.message : "Please try again."); }
    finally { setBusy(false); }
  }
  if (!data) {
    if (!loadError) return null;
    return <section className="rounded-2xl border border-[var(--border-soft)] bg-white p-5 sm:p-6" aria-labelledby="pilot-title">
      <p className="text-xs font-semibold uppercase tracking-widest text-[var(--brand-teal)]">Texas new-car pilot</p>
      <h2 id="pilot-title" className="mt-2 text-2xl font-semibold text-[var(--brand-navy)]">$99. One configuration. Closing Shield included.</h2>
      <p className="mt-2 text-sm font-semibold text-[var(--brand-slate)]">$99 Texas pilot: Not open yet. You can apply.</p>
      <p className="mt-3 rounded-xl bg-amber-50 p-3 text-sm text-amber-950" role="alert">{loadError}</p>
    </section>;
  }
  const engagement = data.engagement;
  const canReaccept = Boolean(engagement && !engagement.contract_current
    && !["paid", "captured", "authorized", "refunded", "credit_issued"].includes(engagement.payment_status)
    && !["cancelled", "completed"].includes(engagement.status));
  const deadline = (value: string | null) => value ? new Date(value.endsWith("Z") ? value : `${value}Z`).toLocaleString("en-US", { timeZone: "America/Chicago", timeZoneName: "short" }) : "Starts after payment and outreach approval";
  return <section className="rounded-2xl border border-[var(--border-soft)] bg-white p-5 sm:p-6" aria-labelledby="pilot-title">
    <p className="text-xs font-semibold uppercase tracking-widest text-[var(--brand-teal)]">Texas new-car pilot</p>
    <h2 id="pilot-title" className="mt-2 text-2xl font-semibold text-[var(--brand-navy)]">{new Intl.NumberFormat("en-US", { style: "currency", currency: data.contract.currency }).format(data.contract.price_cents / 100)}. One configuration. Closing Shield included.</h2>
    <p className="mt-2 text-sm font-semibold text-[var(--brand-slate)]">$99 Texas pilot: Not open yet. You can apply.</p>
    <p className="mt-3 text-sm leading-6">Up to {data.contract.maximum_dealers} Texas dealers in your approved radius, one coordinated counteroffer round to up to {data.contract.maximum_counter_dealers} dealers, and an evidence report within {data.contract.delivery_business_days} business days. No existing quote required.</p>
    {data.launch_blockers.length > 0 && <p className="mt-3 rounded-xl bg-amber-50 p-3 text-sm text-amber-950">Paid pilot unavailable pending qualified Texas legal review and operational acceptance.</p>}
    <details className="mt-4 text-sm leading-6"><summary className="cursor-pointer font-semibold">Proposed scope, refunds and data sharing</summary>
      <p>Contract version: {data.contract.version}. Default radius: {data.contract.default_radius_miles} miles; maximum: {data.contract.maximum_radius_miles} miles.</p>
      <p>Included: {data.contract.included.join(", ")}. Excluded: {data.contract.excluded.join(", ")}.</p>
      <p>Collection: {data.contract.collection_business_days} business days. Report: {data.contract.delivery_business_days} business days. {data.contract.calendar}.</p>
      <p>Routine authority: {data.contract.routine_authority.join(", ")}. Automatic refund cases: {data.contract.automatic_refunds.join(", ")}. {data.contract.shortfall_policy}</p>
      <p>{data.contract.data_sharing} {data.contract.scope_changes} {data.contract.retention}</p>
    </details>
    {engagement ? <div className="mt-5 space-y-3 text-sm">
      <p><strong>Service:</strong> {engagement.status.replaceAll("_", " ")} · <strong>Payment:</strong> {engagement.payment_status} · <strong>Refund:</strong> {refundLabel(engagement.refund_status)}</p>
      <p>Collection: {deadline(engagement.collection_due_at)}<br />Report: {deadline(engagement.delivery_due_at)}</p>
      {engagement.exception_code && <p role="status">Needs review: {engagement.exception_code.replaceAll("_", " ")}</p>}
      <p>{engagement.actions.filter((action) => action.kind === "kickoff" && action.status === "sent").length} dealers contacted.</p>
      {engagement.report_available && <Link className="font-semibold underline" href={`/app/pilot/${engagement.id}`}>View report and PDF</Link>}
      {canReaccept && <div className="rounded-xl border border-amber-200 bg-amber-50 p-4">
        <p className="font-semibold">The Texas pilot terms changed. Review the current proposed scope, refunds and data sharing above before continuing.</p>
        <p className="mt-2">A checkout opened under the earlier terms remains bound to those terms until you accept this version. Accepting closes the earlier checkout first.</p>
        <p className="mt-2">Your existing scope is a new-car purchase within {engagement.scope.purchase_within_days} days. An earlier checkout will be closed before these terms take effect.</p>
        <label className="mt-3 flex items-start gap-3"><input type="checkbox" className="mt-1" checked={confirmed} onChange={(event) => setConfirmed(event.target.checked)} />I reviewed the current proposed scope above and accept the current terms.</label>
        <button className="mt-3 rounded-lg bg-[var(--brand-navy)] px-4 py-2 text-white disabled:opacity-50" disabled={busy || !confirmed} onClick={() => act("accept")}>Accept current terms and continue</button>
      </div>}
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
