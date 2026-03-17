"use client"

import { useState } from "react"
import { Send, Loader2 } from "lucide-react"
import { getApiUrl } from "@/lib/api"

export default function MessageAction({ messageId }: { messageId: number }) {
  const [status, setStatus] = useState<"idle" | "sending" | "sent">("idle")
  const [error, setError] = useState<string | null>(null)

  const handleSend = async () => {
    setStatus("sending")
    setError(null)
    try {
      const res = await fetch(getApiUrl(`/api/messages/${messageId}/send`), {
        method: "POST",
      })
      if (res.ok) {
        setStatus("sent")
      } else {
        const payload = (await res.json().catch(() => null)) as {
          detail?: string | { message?: string; gate_required?: string }
        } | null
        setStatus("idle")
        const detail = payload?.detail
        if (typeof detail === "string") {
          setError(detail)
        } else if (detail?.message && detail?.gate_required) {
          setError(`${detail.message} (${detail.gate_required.replace(/_/g, " ")})`)
        } else {
          setError("Failed to send message.")
        }
      }
    } catch (e) {
      console.error(e)
      setStatus("idle")
      setError("Failed to send message.")
    }
  }

  if (status === "sent") {
    return (
      <div className="mt-3 flex items-center text-green-400 text-xs font-medium">
        Message sent successfully.
      </div>
    )
  }

  return (
    <div className="mt-4 pt-3 border-t border-blue-500/20 flex justify-end">
      <div className="flex flex-col items-end gap-2">
        {error ? (
          <div className="max-w-xs text-right text-[11px] text-rose-300">{error}</div>
        ) : null}
        <button 
          onClick={handleSend}
          disabled={status !== "idle"}
          className="bg-blue-600/50 hover:bg-blue-600 text-white px-3 py-1.5 rounded text-xs font-medium transition disabled:opacity-50 flex items-center gap-2 border border-blue-500/30"
        >
          {status === "sending" ? <Loader2 className="w-3 h-3 animate-spin" /> : <Send className="w-3 h-3" />}
          Send / Request Approval
        </button>
      </div>
    </div>
  )
}
