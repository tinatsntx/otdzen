"use client"

import { useState } from "react"
import { Loader2, RefreshCcw } from "lucide-react"
import { useRouter } from "next/navigation"
import { getApiUrl } from "@/lib/api"

export default function MessageReprocessAction({ messageId }: { messageId: number }) {
  const router = useRouter()
  const [status, setStatus] = useState<"idle" | "working" | "done">("idle")
  const [error, setError] = useState<string | null>(null)

  const handleReprocess = async () => {
    setStatus("working")
    setError(null)
    try {
      const response = await fetch(getApiUrl(`/api/admin/messaging/reprocess-inbound/${messageId}`), {
        method: "POST",
      })
      if (!response.ok) {
        const payload = (await response.json().catch(() => null)) as { detail?: string } | null
        setStatus("idle")
        setError(payload?.detail ?? "Failed to reprocess inbound message.")
        return
      }
      setStatus("done")
      router.refresh()
    } catch (caughtError) {
      console.error(caughtError)
      setStatus("idle")
      setError("Failed to reprocess inbound message.")
    }
  }

  return (
    <div className="mt-3 flex flex-col items-end gap-2">
      {error ? <div className="max-w-xs text-right text-[11px] text-rose-300">{error}</div> : null}
      <button
        onClick={handleReprocess}
        disabled={status !== "idle"}
        className="inline-flex items-center gap-2 rounded-full border border-amber-300/20 bg-amber-300/10 px-3 py-1.5 text-[11px] font-medium uppercase tracking-[0.12em] text-amber-100 transition hover:bg-amber-300/15 disabled:opacity-60"
      >
        {status === "working" ? <Loader2 className="h-3 w-3 animate-spin" /> : <RefreshCcw className="h-3 w-3" />}
        Reprocess inbound
      </button>
    </div>
  )
}
