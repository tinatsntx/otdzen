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
  const [confirming, setConfirming] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const handleArchive = async () => {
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
    ? "inline-flex items-center gap-2 rounded-full border border-[var(--border-soft)] bg-white px-3 py-1.5 text-xs font-medium text-[var(--brand-navy)] transition hover:bg-[var(--surface-mist)] disabled:opacity-60"
    : "inline-flex items-center gap-2 rounded-full border border-[var(--border-soft)] bg-white px-4 py-2 text-sm font-medium text-[var(--brand-navy)] transition hover:bg-[var(--surface-mist)] disabled:opacity-60"

  return (
    <div className={compact ? "flex flex-col items-start gap-2" : "flex flex-col items-start gap-2"}>
      {error ? <p className="text-xs text-rose-700">{error}</p> : null}
      {confirming ? (
        <div className="flex items-center gap-2">
          <button onClick={handleArchive} disabled={status !== "idle"} className={buttonClassName}>
            {status === "working" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Archive className="h-4 w-4" />}
            Confirm archive
          </button>
          <button
            type="button"
            onClick={() => setConfirming(false)}
            className={buttonClassName}
          >
            Cancel
          </button>
          <p className="text-xs text-[var(--brand-slate)]">Removes the request from the active workspace; it stays in the audit trail.</p>
        </div>
      ) : (
        <button onClick={() => setConfirming(true)} className={buttonClassName}>
          <Archive className="h-4 w-4" />
          Archive request
        </button>
      )}
    </div>
  )
}
