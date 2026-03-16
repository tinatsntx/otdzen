"use client"

import { useState } from "react"
import { ShieldCheck, Loader2 } from "lucide-react"
import { getApiUrl } from "@/lib/api"
import type { ApprovalRecord } from "@/lib/types"

export default function ApprovalCard({ approval }: { approval: ApprovalRecord }) {
  const [status, setStatus] = useState<"pending" | "resolved">("pending")
  const [loadingAction, setLoadingAction] = useState<string | null>(null)

  const handleResolve = async (action: "approve" | "reject") => {
    setLoadingAction(action)
    try {
      const res = await fetch(getApiUrl(`/api/approvals/${approval.id}/resolve`), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action })
      })
      if (res.ok) {
        setStatus("resolved")
      } else {
        console.error("Failed to resolve approval")
      }
    } catch (e) {
      console.error(e)
    }
    setLoadingAction(null)
  }

  if (status === "resolved") return null;

  return (
    <div className="relative overflow-hidden rounded-[1.4rem] border border-amber-300/25 bg-[rgba(15,23,42,0.78)] p-5 shadow-lg shadow-amber-500/5 backdrop-blur-sm">
      <div className="absolute left-0 top-0 h-full w-1 bg-amber-300"></div>
      <div className="flex items-start gap-3">
        <ShieldCheck className="mt-1 h-5 w-5 shrink-0 text-amber-300" />
        <div>
          <h4 className="text-white font-medium capitalize flex items-center gap-2">
            Action Blocked: {approval.gate_type.replace(/_/g, " ")}
          </h4>
          <p className="mb-4 mt-1 text-sm text-slate-400">{approval.summary}</p>
          <div className="flex gap-2">
            <button 
              onClick={() => handleResolve("approve")}
              disabled={loadingAction !== null}
              className="flex items-center rounded-full bg-white px-4 py-2 text-sm font-semibold text-black transition hover:bg-slate-100 disabled:opacity-50"
            >
              {loadingAction === "approve" ? <Loader2 className="w-4 h-4 animate-spin mr-2" /> : null}
              Review & Approve
            </button>
            <button 
              onClick={() => handleResolve("reject")}
              disabled={loadingAction !== null}
              className="flex items-center rounded-full border border-white/10 bg-white/5 px-4 py-2 text-sm text-slate-300 transition hover:bg-white/8 disabled:opacity-50"
            >
              {loadingAction === "reject" ? <Loader2 className="w-4 h-4 animate-spin mr-2" /> : null}
              Deny Action
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}
