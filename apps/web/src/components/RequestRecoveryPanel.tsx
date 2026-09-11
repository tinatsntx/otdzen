"use client"

import { useState } from "react"
import { Loader2, MapPinned } from "lucide-react"
import { useRouter } from "next/navigation"
import { getApiUrl } from "@/lib/api"
import RequestBootstrapAction from "@/components/RequestBootstrapAction"

export default function RequestRecoveryPanel({
  requestId,
  purchaseState,
  searchCity,
  radiusMiles,
}: {
  requestId: number
  purchaseState: string | null
  searchCity?: string | null
  radiusMiles: number
}) {
  const router = useRouter()
  const [stateCode, setStateCode] = useState(purchaseState ?? "")
  const [city, setCity] = useState(searchCity ?? "")
  const [radius, setRadius] = useState(String(radiusMiles))
  const [status, setStatus] = useState<"idle" | "saving">("idle")
  const [error, setError] = useState<string | null>(null)

  const handleSubmit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const normalizedState = stateCode.trim().toUpperCase()
    const normalizedRadius = Number(radius)

    if (normalizedState.length !== 2) {
      setError("Use a 2-letter state code.")
      return
    }
    if (!Number.isFinite(normalizedRadius) || normalizedRadius < 25 || normalizedRadius > 1000) {
      setError("Approximate expansion must be between 25 and 1000 miles.")
      return
    }

    setStatus("saving")
    setError(null)
    try {
      const response = await fetch(getApiUrl(`/api/vehicle-requests/${requestId}/search-area`), {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          purchase_state: normalizedState,
          search_city: city.trim() || null,
          radius_miles: normalizedRadius,
        }),
      })
      if (!response.ok) {
        const payload = (await response.json().catch(() => null)) as { detail?: string | { message?: string } } | null
        setStatus("idle")
        setError(
          typeof payload?.detail === "string"
            ? payload.detail
            : payload?.detail?.message ?? "Failed to update search area.",
        )
        return
      }
      router.refresh()
    } catch (caughtError) {
      console.error(caughtError)
      setStatus("idle")
      setError("Failed to update search area.")
    }
  }

  return (
    <section className="rounded-[1.15rem] border border-amber-200 bg-amber-50 p-4 sm:rounded-[1.35rem] sm:p-5">
      <h2 className="text-lg font-semibold text-[var(--brand-navy)]">Dealer coverage recovery</h2>
      <p className="mt-2 max-w-3xl text-sm leading-7 text-amber-900">
        No dealer threads have started yet. Restart sourcing to rescan dealer websites for internet-sales contacts, or adjust the preferred local market and approximate expansion from here.
      </p>

      <div className="mt-4">
        <RequestBootstrapAction requestId={requestId} />
      </div>

      <form onSubmit={handleSubmit} className="mt-5 grid gap-4 rounded-xl border border-amber-200 bg-white p-4 md:grid-cols-[0.5fr_0.7fr_0.7fr_auto] md:items-end">
        <label className="space-y-2">
          <span className="text-sm font-medium text-[var(--brand-navy)]">Purchase state</span>
          <input
            value={stateCode}
            onChange={(event) => setStateCode(event.target.value)}
            maxLength={2}
            placeholder="TX"
            className={inputClassName}
          />
        </label>

        <label className="space-y-2">
          <span className="text-sm font-medium text-[var(--brand-navy)]">Primary city or local market</span>
          <input
            value={city}
            onChange={(event) => setCity(event.target.value)}
            placeholder="Dallas"
            className={inputClassName}
          />
        </label>

        <label className="space-y-2">
          <span className="text-sm font-medium text-[var(--brand-navy)]">Approximate expansion (miles)</span>
          <input
            value={radius}
            onChange={(event) => setRadius(event.target.value)}
            type="number"
            min={25}
            max={1000}
            step={25}
            className={inputClassName}
          />
        </label>

        <button
          type="submit"
          disabled={status !== "idle"}
          className="inline-flex w-full items-center justify-center gap-2 rounded-full border border-[var(--brand-navy)] bg-[var(--brand-navy)] px-4 py-3 text-sm font-medium text-white transition hover:bg-[var(--ink-deep)] disabled:opacity-60 md:w-auto"
        >
          {status === "saving" ? <Loader2 className="h-4 w-4 animate-spin" /> : <MapPinned className="h-4 w-4" />}
          Update coverage
        </button>
      </form>

      <p className="mt-3 text-xs leading-6 text-amber-900">
        OTDZEN now prefers the selected local market first, then widens only when needed. This mileage value is still an approximate expansion limit until exact ZIP or map-centered radius search is live.
      </p>

      {error ? <p className="mt-3 text-xs text-rose-700">{error}</p> : null}
    </section>
  )
}

const inputClassName =
  "w-full rounded-xl border border-amber-200 bg-white px-4 py-3 text-[var(--brand-navy)] placeholder:text-[var(--slate-cool)] transition focus:border-[rgba(18,181,203,0.65)] focus:outline-none focus:ring-4 focus:ring-[rgba(18,181,203,0.12)]"
