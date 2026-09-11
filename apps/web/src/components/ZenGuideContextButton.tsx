"use client";

import { Sparkles } from "lucide-react";
import type { ZenGuideContextType } from "@/lib/types";

export default function ZenGuideContextButton({
  contextType,
  contextId,
  selectedAction,
  label = "Ask ZenGuide",
}: {
  contextType: ZenGuideContextType;
  contextId?: string | number | null;
  selectedAction?: string;
  label?: string;
}) {
  function openZenGuide() {
    window.dispatchEvent(
      new CustomEvent("zenguide:open", {
        detail: {
          context_type: contextType,
          context_id: contextId ?? null,
          selected_action: selectedAction,
        },
      }),
    );
  }

  return (
    <button
      type="button"
      onClick={openZenGuide}
      className="inline-flex min-h-10 items-center gap-2 rounded-full border border-[rgba(18,181,203,0.25)] bg-white px-4 text-sm font-semibold text-[var(--brand-navy)] transition hover:border-[var(--brand-teal)]/40 hover:bg-[var(--surface-ice-soft)]"
    >
      <Sparkles className="h-4 w-4 text-[var(--brand-teal)]" />
      {label}
    </button>
  );
}
