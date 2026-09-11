"use client"

import { useState } from "react"
import { FileText, Loader2, MessageSquarePlus, Radar } from "lucide-react"
import { useRouter } from "next/navigation"
import { getApiUrl } from "@/lib/api"
import type { InventoryCandidateRecord, OutreachHookResponse } from "@/lib/types"

export default function InventoryHookActions({
  requestId,
  dealerId,
  candidate,
}: {
  requestId: number
  dealerId: number | null
  candidate: InventoryCandidateRecord
}) {
  const router = useRouter()
  const [working, setWorking] = useState<"gap" | "hook" | "conversation" | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [hook, setHook] = useState<OutreachHookResponse | null>(null)

  const marketGapId =
    candidate.market_gap_summary?.allowed_claim_level === "market_gap"
      ? candidate.market_gap_summary.market_comparable_set_id
      : null

  const computeMarketGap = async () => {
    setWorking("gap")
    setError(null)
    try {
      const response = await fetch(getApiUrl(`/api/inventory-snapshots/${candidate.inventory_snapshot_id}/market-comparables`), {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({}),
      })
      if (!response.ok) {
        const payload = (await response.json().catch(() => null)) as { detail?: string } | null
        setError(payload?.detail ?? "Failed to compute market comparables.")
        setWorking(null)
        return
      }
      router.refresh()
    } catch (caughtError) {
      console.error(caughtError)
      setError("Failed to compute market comparables.")
      setWorking(null)
    }
  }

  const generateHook = async (createConversation: boolean) => {
    if (!dealerId) {
      setError("Dealer record is required for outreach.")
      return
    }
    setWorking(createConversation ? "conversation" : "hook")
    setError(null)
    try {
      const response = await fetch(getApiUrl("/api/conversations/bootstrap-with-inventory-hook"), {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          vehicle_request_id: requestId,
          dealer_id: dealerId,
          inventory_snapshot_id: candidate.inventory_snapshot_id,
          market_comparable_set_id: marketGapId,
          preferred_hook_type: marketGapId ? "market_gap" : "stock_specific",
          create_conversation: createConversation,
        }),
      })
      const payload = (await response.json().catch(() => null)) as OutreachHookResponse | { detail?: string } | null
      if (!response.ok) {
        setError((payload as { detail?: string } | null)?.detail ?? "Failed to generate outreach hook.")
        setWorking(null)
        return
      }
      setHook(payload as OutreachHookResponse)
      setWorking(null)
    } catch (caughtError) {
      console.error(caughtError)
      setError("Failed to generate outreach hook.")
      setWorking(null)
    }
  }

  return (
    <div className="mt-3 space-y-3">
      {error ? <p className="text-xs text-rose-700">{error}</p> : null}
      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          onClick={computeMarketGap}
          disabled={working !== null}
          className="inline-flex items-center gap-2 rounded-full border border-[var(--border-soft)] bg-white px-3 py-1.5 text-xs font-medium text-[var(--brand-slate)] transition hover:border-[var(--brand-teal)]/35 hover:text-[var(--brand-navy)] disabled:opacity-60"
        >
          {working === "gap" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Radar className="h-4 w-4" />}
          Compute gap
        </button>
        <button
          type="button"
          onClick={() => generateHook(false)}
          disabled={!candidate.can_use_for_outreach || working !== null}
          className="inline-flex items-center gap-2 rounded-full border border-[var(--brand-teal)]/25 bg-[var(--brand-teal)]/10 px-3 py-1.5 text-xs font-medium text-[var(--brand-teal)] transition hover:bg-[var(--brand-teal)]/15 disabled:opacity-60"
        >
          {working === "hook" ? <Loader2 className="h-4 w-4 animate-spin" /> : <FileText className="h-4 w-4" />}
          Generate hook
        </button>
        <button
          type="button"
          onClick={() => generateHook(true)}
          disabled={!candidate.can_use_for_outreach || working !== null}
          className="inline-flex items-center gap-2 rounded-full bg-[var(--brand-navy)] px-3 py-1.5 text-xs font-semibold text-white transition hover:bg-[var(--ink-deep)] disabled:opacity-60"
        >
          {working === "conversation" ? <Loader2 className="h-4 w-4 animate-spin" /> : <MessageSquarePlus className="h-4 w-4" />}
          Start dealer conversation
        </button>
      </div>

      {hook ? (
        <div className="rounded-2xl border border-[var(--border-soft)] bg-white p-3 text-xs leading-6 text-[var(--brand-slate)]">
          <div className="flex flex-wrap items-center gap-2">
            <span className="rounded-full bg-[var(--brand-teal)]/10 px-2 py-1 font-semibold text-[var(--brand-teal)]">
              {hook.policy_status}
            </span>
            <span>{hook.hook_type.replace(/_/g, " ")}</span>
            {hook.message_id ? <span>Draft #{hook.message_id}</span> : null}
          </div>
          <p className="mt-2 font-semibold text-[var(--brand-navy)]">{hook.subject}</p>
          <p className="mt-1 whitespace-pre-line">{hook.body_text}</p>
        </div>
      ) : null}
    </div>
  )
}
