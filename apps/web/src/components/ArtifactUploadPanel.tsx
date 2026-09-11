"use client";

import { useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { FileUp, Loader2, Sparkles } from "lucide-react";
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
  const [statusTone, setStatusTone] = useState<"info" | "error" | "success">("info");
  const [isUploading, setIsUploading] = useState(false);

  async function uploadArtifact(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file) {
      setStatusMessage("Choose a file before uploading.");
      setStatusTone("error");
      return;
    }

    setIsUploading(true);
    setStatusMessage(parseQuote ? "Uploading and parsing quote..." : "Uploading artifact...");
    setStatusTone("info");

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
        setStatusTone("error");
        return;
      }

      const payload = (await response.json()) as { quote?: { id: number } | null };
      setFile(null);
      setStatusMessage(
        payload.quote
          ? `Artifact stored and parsed into quote #${payload.quote.id}.`
          : "Artifact stored.",
      );
      setStatusTone("success");
      router.refresh();
    } catch (error) {
      console.error(error);
      setStatusMessage("Upload failed.");
      setStatusTone("error");
    } finally {
      setIsUploading(false);
    }
  }

  function openUploadGuide() {
    window.dispatchEvent(
      new CustomEvent("zenguide:open", {
        detail: {
          context_type: "upload",
          context_id: requestId,
          selected_action: "What should I upload?",
        },
      }),
    );
  }

  return (
    <form className="space-y-4" onSubmit={uploadArtifact}>
      <button
        type="button"
        onClick={openUploadGuide}
        className="inline-flex min-h-10 items-center gap-2 rounded-full border border-[rgba(18,181,203,0.25)] bg-white px-4 text-sm font-semibold text-[var(--brand-navy)] transition hover:border-[var(--brand-teal)]/40 hover:bg-[var(--surface-ice-soft)]"
      >
        <Sparkles className="h-4 w-4 text-[var(--brand-teal)]" />
        Ask ZenGuide about uploads
      </button>

      <div className="space-y-2">
        <label className="text-sm font-medium text-[var(--brand-navy)]">Attach to conversation</label>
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
        <label className="text-sm font-medium text-[var(--brand-navy)]">Quote artifact</label>
        <input
          required
          type="file"
          accept=".pdf,.txt,.html,.htm,.eml,.png,.jpg,.jpeg,.webp,text/plain,text/html,application/pdf,message/rfc822,image/png,image/jpeg,image/webp"
          onChange={(event) => setFile(event.target.files?.[0] ?? null)}
          className={inputClassName}
        />
        <p className="text-xs text-[var(--brand-slate)]">
          PDF, image, EML, HTML, and plain-text uploads are stored durably and parsed into a request-level quote when possible.
        </p>
      </div>

      <label className="flex items-center gap-3 rounded-xl border border-[var(--border-soft)] bg-[var(--surface-faint)] px-4 py-3 text-sm text-[var(--brand-navy)]">
        <input
          type="checkbox"
          checked={parseQuote}
          onChange={(event) => setParseQuote(event.target.checked)}
          className="h-4 w-4 rounded border-[var(--border-soft)] bg-white text-[var(--brand-teal)]"
        />
        Parse into a normalized quote when possible
      </label>

      {statusMessage ? (
        <div className={`rounded-xl border px-4 py-3 text-sm ${statusMessageClassName(statusTone)}`}>
          {statusMessage}
        </div>
      ) : null}

      <button
        type="submit"
        disabled={isUploading || !file}
        className="inline-flex w-full items-center justify-center gap-2 rounded-xl border border-[var(--brand-navy)] bg-[var(--brand-navy)] px-4 py-3 text-sm font-semibold text-white transition hover:bg-[var(--ink-deep)] disabled:opacity-50"
      >
        {isUploading ? <Loader2 className="h-4 w-4 animate-spin" /> : <FileUp className="h-4 w-4" />}
        {isUploading ? "Uploading..." : "Store artifact"}
      </button>
    </form>
  );
}

const inputClassName =
  "w-full rounded-xl border border-[var(--border-soft)] bg-white px-4 py-3 text-[var(--brand-navy)] transition file:mr-3 file:rounded-full file:border-0 file:bg-[var(--brand-teal)]/15 file:px-3 file:py-1.5 file:text-sm file:font-medium file:text-[var(--brand-navy)] focus:border-[rgba(18,181,203,0.65)] focus:outline-none focus:ring-4 focus:ring-[rgba(18,181,203,0.12)]";

function statusMessageClassName(tone: "info" | "error" | "success") {
  if (tone === "error") {
    return "border-rose-200 bg-rose-50 text-rose-700";
  }
  if (tone === "success") {
    return "border-[rgba(34,197,94,0.22)] bg-[rgba(34,197,94,0.1)] text-[var(--green-deep)]";
  }
  return "border-[var(--border-soft)] bg-[var(--surface-faint)] text-[var(--brand-slate)]";
}

function formatConversationOptionLabel(conversation: ConversationRecord, duplicateRooftopNames: Set<string>) {
  const rooftopName = conversation.dealer?.rooftop_name ?? `Conversation ${conversation.id}`;
  if (!duplicateRooftopNames.has(rooftopName)) {
    return rooftopName;
  }
  const target = conversation.contact_target ?? conversation.dealer_email ?? null;
  return target ? `${rooftopName} | ${target}` : rooftopName;
}
