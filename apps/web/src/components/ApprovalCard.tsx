"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Loader2, ShieldCheck, Sparkles } from "lucide-react";
import { getApiUrl } from "@/lib/api";
import type { ApprovalRecord } from "@/lib/types";
import { buttonClassName, StatusChip, Surface } from "@otdzen/ui";

export default function ApprovalCard({ approval }: { approval: ApprovalRecord }) {
  const router = useRouter();
  const [resolvedStatus, setResolvedStatus] = useState<"approved" | "rejected" | null>(null);
  const [loadingAction, setLoadingAction] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [successMessage, setSuccessMessage] = useState<string | null>(null);
  const effectiveStatus = resolvedStatus ?? approval.status;
  const isPendingApproval = effectiveStatus === "pending";

  const handleResolve = async (action: "approve" | "reject") => {
    setLoadingAction(action);
    setErrorMessage(null);
    setSuccessMessage(null);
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
        const nextStatus = action === "approve" ? "approved" : "rejected";
        setResolvedStatus(nextStatus);
        setSuccessMessage(action === "approve" ? "Approval recorded." : "Decision recorded.");
        router.refresh();
      } else {
        const payload = (await res.json().catch(() => null)) as { detail?: string } | null;
        setErrorMessage(payload?.detail ?? "Your approval decision could not be saved. Please try again.");
      }
    } catch (error) {
      console.error(error);
      setErrorMessage("Your approval decision could not be saved. Please check your connection and try again.");
    } finally {
      setLoadingAction(null);
    }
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
              <StatusChip tone={isPendingApproval ? "info" : approvalStatusTone(effectiveStatus)}>
                {isPendingApproval ? "Approval needed" : approvalStatusLabel(effectiveStatus)}
              </StatusChip>
            </div>
            <div>
              <h4 className="text-lg font-semibold text-[var(--brand-navy)]">
                {isPendingApproval ? "Buyer review required" : "Decision recorded"}
              </h4>
              <p className="mt-2 text-sm leading-7 text-[var(--brand-slate)]">{approval.summary}</p>
              <p className="mt-2 text-xs leading-6 text-[var(--brand-slate)]">
                Approval records your decision only; it does not submit credit, authorize deposits, accept contracts, transfer trades, or make title commitments.
              </p>
            </div>
          </div>

          {Object.entries(approval.metadata_json ?? {})
            .filter(([, value]) => typeof value === "string" || typeof value === "number" || typeof value === "boolean")
            .slice(0, 8).length > 0 ? (
            <div className="rounded-[1.2rem] border border-[var(--border-soft)] bg-white px-4 py-4">
              <p className="text-[0.72rem] font-semibold uppercase tracking-[0.18em] text-[var(--brand-slate)]">
                Supporting context
              </p>
              <dl className="mt-3 grid gap-2 sm:grid-cols-2">
                {Object.entries(approval.metadata_json ?? {})
                  .filter(([, value]) => typeof value === "string" || typeof value === "number" || typeof value === "boolean")
                  .slice(0, 8)
                  .map(([key, value]) => (
                    <div key={key} className="min-w-0">
                      <dt className="text-[0.68rem] font-semibold uppercase tracking-[0.14em] text-[var(--brand-slate)]">
                        {key.replaceAll("_", " ")}
                      </dt>
                      <dd className="mt-0.5 break-words text-xs leading-6 text-[var(--brand-navy)]">
                        {String(value)}
                      </dd>
                    </div>
                  ))}
              </dl>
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
            {isPendingApproval ? (
              <>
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
              </>
            ) : null}
          </div>
          {errorMessage ? (
            <p
              role="alert"
              className="rounded-[1rem] border border-red-200 bg-red-50 px-4 py-3 text-sm leading-6 text-red-700"
            >
              {errorMessage}
            </p>
          ) : null}
          {successMessage ? (
            <p
              role="status"
              className="rounded-[1rem] border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm leading-6 text-emerald-800"
            >
              {successMessage}
            </p>
          ) : null}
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

function approvalStatusLabel(status: string) {
  if (status === "approved") {
    return "Approved";
  }
  if (status === "rejected") {
    return "Not approved";
  }
  if (status === "expired") {
    return "Expired";
  }
  return "Decision recorded";
}

function approvalStatusTone(status: string) {
  if (status === "approved") {
    return "success";
  }
  if (status === "rejected") {
    return "warning";
  }
  return "neutral";
}
