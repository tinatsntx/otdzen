"use client";

import { useState } from "react";
import { Loader2, ShieldCheck, Sparkles } from "lucide-react";
import { getApiUrl } from "@/lib/api";
import type { ApprovalRecord } from "@/lib/types";
import { buttonClassName, StatusChip, Surface } from "@otdzen/ui";

export default function ApprovalCard({ approval }: { approval: ApprovalRecord }) {
  const [status, setStatus] = useState<"pending" | "resolved">("pending");
  const [loadingAction, setLoadingAction] = useState<string | null>(null);

  const handleResolve = async (action: "approve" | "reject") => {
    setLoadingAction(action);
    try {
      const res = await fetch(getApiUrl(`/api/approvals/${approval.id}/${action}`), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          reason:
            action === "approve"
              ? "Buyer approved this gate for later explicit action."
              : "Buyer rejected this gate.",
        }),
      });
      if (res.ok) {
        setStatus("resolved");
      } else {
        console.error("Failed to resolve approval");
      }
    } catch (error) {
      console.error(error);
    }
    setLoadingAction(null);
  };

  function openApprovalGuide() {
    window.dispatchEvent(
      new CustomEvent("zenguide:open", {
        detail: {
          context_type: "approval_gate",
          context_id: approval.id,
          selected_action: "Explain why approval is required",
        },
      }),
    );
  }

  if (status === "resolved") {
    return null;
  }

  return (
    <Surface tone="accent" padding="md" className="rounded-[1.5rem]">
      <div className="flex items-start gap-3">
        <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-2xl bg-white text-[var(--brand-teal)] shadow-[0_10px_18px_rgba(15,23,42,0.06)]">
          <ShieldCheck className="h-5 w-5" />
        </div>
        <div className="min-w-0 flex-1 space-y-4">
          <div className="space-y-3">
            <div className="flex flex-wrap gap-2">
              <StatusChip tone={gateTone(approval.gate_type)}>{approval.gate_type.replace(/_/g, " ")}</StatusChip>
              <StatusChip tone="info">Approval needed</StatusChip>
            </div>
            <div>
              <h4 className="text-lg font-semibold text-[var(--brand-navy)]">Buyer review required</h4>
              <p className="mt-2 text-sm leading-7 text-[var(--brand-slate)]">{approval.summary}</p>
              <p className="mt-2 text-xs leading-6 text-[var(--brand-slate)]">
                Approval records your decision only; it does not submit credit, authorize deposits, accept contracts, transfer trades, or make title commitments.
              </p>
            </div>
          </div>

          {Object.keys(approval.metadata_json ?? {}).length > 0 ? (
            <div className="rounded-[1.2rem] border border-[var(--border-soft)] bg-white px-4 py-4">
              <p className="text-[0.72rem] font-semibold uppercase tracking-[0.18em] text-[var(--brand-slate)]">
                Supporting context
              </p>
              <pre className="mt-3 overflow-x-auto whitespace-pre-wrap text-xs leading-6 text-[var(--brand-slate)]">
                {JSON.stringify(approval.metadata_json, null, 2)}
              </pre>
            </div>
          ) : null}

          <div className="flex flex-wrap gap-3">
            <button
              type="button"
              onClick={openApprovalGuide}
              disabled={loadingAction !== null}
              className={buttonClassName({ tone: "secondary", size: "sm" })}
            >
              <Sparkles className="h-4 w-4" />
              Ask ZenGuide
            </button>
            <button
              onClick={() => handleResolve("approve")}
              disabled={loadingAction !== null}
              className={buttonClassName({ tone: "primary", size: "sm" })}
            >
              {loadingAction === "approve" ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
              Approve
            </button>
            <button
              onClick={() => handleResolve("reject")}
              disabled={loadingAction !== null}
              className={buttonClassName({ tone: "secondary", size: "sm" })}
            >
              {loadingAction === "reject" ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
              Not now
            </button>
          </div>
        </div>
      </div>
    </Surface>
  );
}

function gateTone(gateType: string) {
  if (/(credit|deposit|money|payment)/i.test(gateType)) {
    return "warning";
  }
  if (/(identity|title|signature|contract)/i.test(gateType)) {
    return "info";
  }
  return "neutral";
}
