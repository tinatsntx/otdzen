"use client"

import { useState } from "react"
import { Send, Loader2 } from "lucide-react"
import { getApiUrl } from "@/lib/api"

export default function MessageAction({ messageId }: { messageId: number }) {
  const [status, setStatus] = useState<"idle" | "sending" | "sent">("idle")

  const handleSend = async () => {
    setStatus("sending")
    try {
      const res = await fetch(getApiUrl(`/api/messages/${messageId}/send`), {
        method: "POST",
      })
      if (res.ok) {
        setStatus("sent")
      } else {
        setStatus("idle")
        console.error("Failed to send message")
      }
    } catch (e) {
      console.error(e)
      setStatus("idle")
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
      <button 
        onClick={handleSend}
        disabled={status !== "idle"}
        className="bg-blue-600/50 hover:bg-blue-600 text-white px-3 py-1.5 rounded text-xs font-medium transition disabled:opacity-50 flex items-center gap-2 border border-blue-500/30"
      >
        {status === "sending" ? <Loader2 className="w-3 h-3 animate-spin" /> : <Send className="w-3 h-3" />}
        Approve & Send
      </button>
    </div>
  )
}
