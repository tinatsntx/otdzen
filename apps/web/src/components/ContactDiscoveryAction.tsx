"use client"

import { useState } from "react"
import { Loader2, MessagesSquare } from "lucide-react"
import { useRouter } from "next/navigation"
import { getApiUrl } from "@/lib/api"

export default function ContactDiscoveryAction({
  dealerId,
  requestId,
  compact = false,
}: {
  dealerId: number
  requestId: number
  compact?: boolean
}) {
  const router = useRouter()
  const [status, setStatus] = useState<"idle" | "working">("idle")
  const [error, setError] = useState<string | null>(null)

  const handleRun = async () => {
    setStatus("working")
    setError(null)
    try {
      const response = await fetch(getApiUrl(`/api/contact-discovery/dealers/${dealerId}/run`), {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          vehicle_request_id: requestId,
          auto_send_email: true,
          force_refresh: true,
        }),
      })
      if (!response.ok) {
        const payload = (await response.json().catch(() => null)) as { detail?: string } | null
        setStatus("idle")
        setError(payload?.detail ?? "Failed to retry website chat.")
        return
      }
      router.refresh()
    } catch (caughtError) {
      console.error(caughtError)
      setStatus("idle")
      setError("Failed to retry website chat.")
    }
  }

  const buttonClassName = compact
    ? "inline-flex items-center gap-2 rounded-full border border-[var(--brand-teal)]/25 bg-[var(--brand-teal)]/10 px-3 py-1.5 text-xs font-medium text-[var(--brand-teal)] transition hover:bg-[var(--brand-teal)]/15 disabled:opacity-60"
    : "inline-flex items-center gap-2 rounded-full border border-[var(--brand-teal)]/25 bg-[var(--brand-teal)]/10 px-3 py-2 text-xs font-medium uppercase tracking-[0.14em] text-[var(--brand-teal)] transition hover:bg-[var(--brand-teal)]/15 disabled:opacity-60"

  return (
    <div className="mt-3 flex flex-col items-start gap-2">
      {error ? <p className="text-xs text-rose-300">{error}</p> : null}
      <button onClick={handleRun} disabled={status !== "idle"} className={buttonClassName}>
        {status === "working" ? <Loader2 className="h-4 w-4 animate-spin" /> : <MessagesSquare className="h-4 w-4" />}
        Retry website chat
      </button>
    </div>
  )
}
