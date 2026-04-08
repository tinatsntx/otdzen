"use client";

import { useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { FileUp, Loader2 } from "lucide-react";
import { getApiUrl } from "@/lib/api";
import type { ConversationRecord } from "@/lib/types";

export default function ArtifactUploadPanel({
  requestId,
  conversations,
}: {
  requestId: number;
  conversations: ConversationRecord[];
}) {
  const router = useRouter();
  const duplicateRooftopNames = useMemo(() => {
    const counts = new Map<string, number>();
    for (const conversation of conversations) {
      const rooftopName = (conversation.dealer?.rooftop_name ?? "").trim();
      if (!rooftopName) {
        continue;
      }
      counts.set(rooftopName, (counts.get(rooftopName) ?? 0) + 1);
    }
    return new Set(Array.from(counts.entries()).filter(([, count]) => count > 1).map(([name]) => name));
  }, [conversations]);
  const defaultConversationId = useMemo(() => {
    const firstConversation = conversations[0];
    return firstConversation ? String(firstConversation.id) : "";
  }, [conversations]);

  const [selectedConversationId, setSelectedConversationId] = useState(defaultConversationId);
  const [parseQuote, setParseQuote] = useState(true);
  const [file, setFile] = useState<File | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [isUploading, setIsUploading] = useState(false);

  async function uploadArtifact(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file) {
      setStatusMessage("Choose a file before uploading.");
      return;
    }

    setIsUploading(true);
    setStatusMessage(null);

    try {
      const formData = new FormData();
      formData.set("file", file);
      formData.set("vehicle_request_id", String(requestId));
      formData.set("parse_quote", parseQuote ? "true" : "false");
      if (selectedConversationId) {
        formData.set("conversation_id", selectedConversationId);
      }

      const response = await fetch(getApiUrl("/api/uploads"), {
        method: "POST",
        body: formData,
      });

      if (!response.ok) {
        const payload = (await response.json().catch(() => null)) as { detail?: string } | null;
        setStatusMessage(payload?.detail ?? "Upload failed.");
        return;
      }

      const payload = (await response.json()) as { quote?: { id: number } | null };
      setFile(null);
      setStatusMessage(
        payload.quote
          ? `Artifact stored and parsed into quote #${payload.quote.id}.`
          : "Artifact stored.",
      );
      router.refresh();
    } catch (error) {
      console.error(error);
      setStatusMessage("Upload failed.");
    } finally {
      setIsUploading(false);
    }
  }

  return (
    <form className="space-y-4" onSubmit={uploadArtifact}>
      <div className="space-y-2">
        <label className="text-sm font-medium text-slate-300">Attach to conversation</label>
        <select
          value={selectedConversationId}
          onChange={(event) => setSelectedConversationId(event.target.value)}
          className={inputClassName}
        >
          <option value="">Request-level artifact only</option>
          {conversations.map((conversation) => (
            <option key={conversation.id} value={conversation.id}>
              {formatConversationOptionLabel(conversation, duplicateRooftopNames)}
            </option>
          ))}
        </select>
      </div>

      <div className="space-y-2">
        <label className="text-sm font-medium text-slate-300">Quote artifact</label>
        <input
          required
          type="file"
          accept=".pdf,.txt,.html,.htm,.eml,text/plain,text/html,application/pdf,message/rfc822"
          onChange={(event) => setFile(event.target.files?.[0] ?? null)}
          className={inputClassName}
        />
        <p className="text-xs text-slate-500">
          PDF, HTML, EML, and plain-text uploads are stored durably and parsed when a conversation is selected.
        </p>
      </div>

      <label className="flex items-center gap-3 rounded-2xl border border-white/10 bg-white/5 px-4 py-3 text-sm text-slate-200">
        <input
          type="checkbox"
          checked={parseQuote}
          onChange={(event) => setParseQuote(event.target.checked)}
          className="h-4 w-4 rounded border-white/20 bg-black/40 text-[var(--brand-teal)]"
        />
        Parse into a normalized quote when possible
      </label>

      {statusMessage ? (
        <div className="rounded-2xl border border-white/10 bg-white/5 px-4 py-3 text-sm text-slate-300">
          {statusMessage}
        </div>
      ) : null}

      <button
        type="submit"
        disabled={isUploading || !file}
        className="inline-flex w-full items-center justify-center gap-2 rounded-[1.2rem] border border-[var(--brand-teal)]/35 bg-[var(--brand-teal)]/15 px-4 py-3 text-sm font-semibold text-white transition hover:bg-[var(--brand-teal)]/20 disabled:opacity-50"
      >
        {isUploading ? <Loader2 className="h-4 w-4 animate-spin" /> : <FileUp className="h-4 w-4" />}
        {isUploading ? "Uploading..." : "Store artifact"}
      </button>
    </form>
  );
}

const inputClassName =
  "w-full rounded-2xl border border-white/10 bg-black/30 px-4 py-3 text-white transition file:mr-3 file:rounded-full file:border-0 file:bg-[var(--brand-teal)]/20 file:px-3 file:py-1.5 file:text-sm file:font-medium file:text-white focus:border-[var(--brand-teal)] focus:outline-none focus:ring-1 focus:ring-[var(--brand-teal)]";

function formatConversationOptionLabel(conversation: ConversationRecord, duplicateRooftopNames: Set<string>) {
  const rooftopName = conversation.dealer?.rooftop_name ?? `Conversation ${conversation.id}`;
  if (!duplicateRooftopNames.has(rooftopName)) {
    return rooftopName;
  }
  const target = conversation.contact_target ?? conversation.dealer_email ?? null;
  return target ? `${rooftopName} | ${target}` : rooftopName;
}
