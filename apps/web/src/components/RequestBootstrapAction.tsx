"use client"

import { useState } from "react"
import { Loader2, RefreshCcw } from "lucide-react"
import { useRouter } from "next/navigation"
import { getApiUrl } from "@/lib/api"

export default function RequestBootstrapAction({
  requestId,
  compact = false,
}: {
  requestId: number
  compact?: boolean
}) {
  const router = useRouter()
  const [status, setStatus] = useState<"idle" | "working">("idle")
  const [error, setError] = useState<string | null>(null)

  const handleClick = async () => {
    setStatus("working")
    setError(null)
    try {
      const response = await fetch(getApiUrl(`/api/vehicle-requests/${requestId}/bootstrap`), {
        method: "POST",
        credentials: "same-origin",
      })
      if (!response.ok) {
        const payload = (await response.json().catch(() => null)) as { detail?: string | { message?: string } } | null
        setStatus("idle")
        setError(
          typeof payload?.detail === "string"
            ? payload.detail
            : payload?.detail?.message ?? "Failed to retry dealer sourcing.",
        )
        return
      }
      router.refresh()
    } catch (caughtError) {
      console.error(caughtError)
      setStatus("idle")
      setError("Failed to retry dealer sourcing.")
    }
  }

  const buttonClassName = compact
    ? "inline-flex items-center gap-2 rounded-full border border-[var(--brand-teal)]/30 bg-[var(--brand-teal)]/10 px-3 py-1.5 text-xs font-medium text-[var(--brand-teal)] transition hover:bg-[var(--brand-teal)]/15 disabled:opacity-60"
    : "inline-flex w-full items-center justify-center gap-2 rounded-full border border-[var(--brand-navy)] bg-[var(--brand-navy)] px-4 py-2 text-sm font-medium text-white transition hover:bg-[var(--ink-deep)] disabled:opacity-60 sm:w-auto"

  return (
    <div className={compact ? "mt-3 flex flex-col items-start gap-2" : "mt-4 flex flex-col items-start gap-2"}>
      {error ? <p className="text-xs text-rose-700">{error}</p> : null}
      <button onClick={handleClick} disabled={status !== "idle"} className={buttonClassName}>
        {status === "working" ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCcw className="h-4 w-4" />}
        Restart sourcing scan
      </button>
    </div>
  )
}
