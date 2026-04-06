"use client"

import { useState } from "react"
import { Archive, Loader2 } from "lucide-react"
import { useRouter } from "next/navigation"
import { getApiUrl } from "@/lib/api"

export default function ArchiveRequestAction({
  requestId,
  compact = false,
}: {
  requestId: number
  compact?: boolean
}) {
  const router = useRouter()
  const [status, setStatus] = useState<"idle" | "working">("idle")
  const [error, setError] = useState<string | null>(null)

  const handleArchive = async () => {
    const confirmed = window.confirm(
      "Archive this request? It will be removed from the active workspace but kept in the audit trail.",
    )
    if (!confirmed) {
      return
    }

    setStatus("working")
    setError(null)
    try {
      const response = await fetch(getApiUrl(`/api/vehicle-requests/${requestId}`), {
        method: "DELETE",
        credentials: "same-origin",
      })
      if (!response.ok) {
        const payload = (await response.json().catch(() => null)) as { detail?: string } | null
        setStatus("idle")
        setError(payload?.detail ?? "Failed to archive request.")
        return
      }
      router.push("/app")
      router.refresh()
    } catch (caughtError) {
      console.error(caughtError)
      setStatus("idle")
      setError("Failed to archive request.")
    }
  }

  const buttonClassName = compact
    ? "inline-flex items-center gap-2 rounded-full border border-white/15 bg-white/5 px-3 py-1.5 text-xs font-medium text-slate-300 transition hover:border-white/25 hover:text-white disabled:opacity-60"
    : "inline-flex items-center gap-2 rounded-full border border-white/15 bg-white/5 px-4 py-2 text-sm font-medium text-slate-200 transition hover:border-white/25 hover:text-white disabled:opacity-60"

  return (
    <div className={compact ? "flex flex-col items-start gap-2" : "flex flex-col items-start gap-2"}>
      {error ? <p className="text-xs text-rose-300">{error}</p> : null}
      <button onClick={handleArchive} disabled={status !== "idle"} className={buttonClassName}>
        {status === "working" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Archive className="h-4 w-4" />}
        Archive request
      </button>
    </div>
  )
}
