"use client";

import { useState } from "react";
import { CheckCircle2, CircleAlert, Loader2, ShieldCheck } from "lucide-react";
import { getApiUrl } from "@/lib/api";
import type { AutopilotReadinessRecord } from "@/lib/types";

type ApiErrorPayload = { detail?: string };

export default function AutopilotReadinessPanel({
  requestId,
  initialReadiness,
}: {
  requestId: number;
  initialReadiness: AutopilotReadinessRecord | null;
}) {
  const [readiness, setReadiness] = useState(initialReadiness);
  const [isRequesting, setIsRequesting] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);

  const isReady = readiness?.ready === true;
  const activation = readiness?.activation ?? null;
  const isRequested = readiness?.activation_requested === true || Boolean(activation) || readiness?.status === "requested";
  const missingItems = readiness?.checklist.filter((item) => item.required && item.status !== "complete") ?? [];
  const warnings = readiness?.warnings ?? [];

  async function requestAutopilot() {
    if (!readiness || !isReady || isRequested) {
      return;
    }

    setIsRequesting(true);
    setStatusMessage(null);

    try {
      const response = await fetch(getApiUrl(`/api/vehicle-requests/${requestId}/request-autopilot`), {
        method: "POST",
        headers: { "content-type": "application/json" },
      });
      const payload = (await response.json().catch(() => null)) as AutopilotReadinessRecord | ApiErrorPayload | null;
      if (!response.ok || !payload || isApiErrorPayload(payload)) {
        setStatusMessage((isApiErrorPayload(payload) ? payload.detail : null) ?? "Could not record Autopilot intent.");
        return;
      }

      setReadiness(payload);
      setStatusMessage(
        payload.activation_requested
          ? "Autopilot intent recorded. No dealer outreach has started from this action."
          : payload.recommended_next_action,
      );
    } catch (error) {
      console.error(error);
      setStatusMessage("Could not record Autopilot intent.");
    } finally {
      setIsRequesting(false);
    }
  }

  return (
    <section className="rounded-[1.15rem] border border-[var(--border-soft)] bg-white p-4 shadow-[0_1px_2px_rgba(15,23,42,0.05)] sm:rounded-[1.35rem] sm:p-6">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div className="flex items-start gap-3">
          <div className="rounded-xl bg-[var(--brand-teal)]/10 p-3 text-[var(--brand-teal)]">
            <ShieldCheck className="h-5 w-5" />
          </div>
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.2em] text-[var(--brand-teal)]">
              Autopilot readiness
            </p>
            <h2 className="mt-1 text-xl font-semibold text-[var(--brand-navy)] sm:text-2xl">
              {isRequested ? "Autopilot activation requested" : isReady ? "Ready for buyer intent" : "Complete missing items"}
            </h2>
            <div className="mt-3 space-y-1 text-sm leading-6 text-[var(--brand-slate)]">
              <p>Autopilot has not contacted dealers yet.</p>
              <p>You stay in control.</p>
              <p>No subscription is required to record intent, and OTDZEN does not take dealer kickbacks.</p>
              <p>Nothing involving money, credit, title, trade, deposit, contract, or signature happens without your approval.</p>
            </div>
          </div>
        </div>
        <span className={statusBadgeClassName(readiness?.status)}>
          {readiness ? formatStatusLabel(readiness.status) : "Unavailable"}
        </span>
      </div>

      {readiness ? (
        <>
          <div className="mt-5 grid gap-3 md:grid-cols-2 xl:grid-cols-5">
            {readiness.checklist.map((item) => (
              <div key={item.key} className="rounded-xl border border-[var(--border-soft)] bg-[#f8fafc] p-3">
                <div className="flex items-center gap-2">
                  {item.status === "complete" ? (
                    <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
                  ) : (
                    <CircleAlert className="h-4 w-4 shrink-0 text-amber-600" />
                  )}
                  <p className="text-sm font-semibold text-[var(--brand-navy)]">{item.label}</p>
                </div>
                <p className="mt-2 text-xs leading-5 text-[var(--brand-slate)]">{item.message}</p>
              </div>
            ))}
          </div>

          {missingItems.length > 0 ? (
            <div className="mt-4 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
              <p className="font-semibold">Missing before activation</p>
              <ul className="mt-2 space-y-1">
                {missingItems.map((item) => (
                  <li key={item.key}>{item.message}</li>
                ))}
              </ul>
            </div>
          ) : null}

          {warnings.length > 0 ? (
            <div className="mt-4 rounded-xl border border-[var(--border-soft)] bg-[#f8fafc] px-4 py-3 text-sm text-[var(--brand-slate)]">
              <p className="font-semibold text-[var(--brand-navy)]">Review notes</p>
              <ul className="mt-2 space-y-1">
                {warnings.map((warning) => (
                  <li key={warning}>{warning}</li>
                ))}
              </ul>
            </div>
          ) : null}

          {activation ? (
            <div className="mt-4 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
              <p className="font-semibold">Activation queue status: {formatStatusLabel(activation.status)}</p>
              <p className="mt-1 leading-6">
                Your request is queued for internal operator review only. No dealer email, webform, SMS, call, live chat, or
                contact discovery has started from this action.
              </p>
            </div>
          ) : null}

          <div className="mt-5 flex flex-col gap-3 border-t border-[var(--border-soft)] pt-4 md:flex-row md:items-center md:justify-between">
            <p className="text-sm leading-6 text-[var(--brand-slate)]">{readiness.recommended_next_action}</p>
            <button
              type="button"
              onClick={requestAutopilot}
              disabled={!isReady || isRequested || isRequesting}
              className="inline-flex shrink-0 items-center justify-center gap-2 rounded-xl border border-[var(--brand-navy)] bg-[var(--brand-navy)] px-4 py-3 text-sm font-semibold text-white transition hover:bg-[#17233a] disabled:cursor-not-allowed disabled:opacity-50"
            >
              {isRequesting ? <Loader2 className="h-4 w-4 animate-spin" /> : <ShieldCheck className="h-4 w-4" />}
              {isRequested ? "Autopilot activation requested" : isReady ? "Request Autopilot activation" : "Complete missing items"}
            </button>
          </div>
        </>
      ) : (
        <div className="mt-5 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
          Autopilot readiness could not be loaded. Review the request details, then refresh this page.
        </div>
      )}

      {statusMessage ? (
        <div className="mt-4 rounded-xl border border-[var(--border-soft)] bg-[#f8fafc] px-4 py-3 text-sm text-[var(--brand-slate)]">
          {statusMessage}
        </div>
      ) : null}
    </section>
  );
}

function isApiErrorPayload(payload: unknown): payload is ApiErrorPayload {
  return Boolean(payload && typeof payload === "object" && "detail" in payload);
}

function formatStatusLabel(status: string) {
  if (status === "requested") {
    return "Requested";
  }
  if (status === "ready") {
    return "Ready";
  }
  if (status === "needs_input") {
    return "Not ready";
  }
  return status.replaceAll("_", " ");
}

function statusBadgeClassName(status: string | undefined) {
  const base = "inline-flex rounded-full border px-3 py-1 text-xs font-semibold";
  if (status === "requested") {
    return `${base} border-emerald-200 bg-emerald-50 text-emerald-700`;
  }
  if (status === "ready") {
    return `${base} border-[var(--brand-teal)]/25 bg-[var(--brand-teal)]/10 text-[var(--brand-teal)]`;
  }
  return `${base} border-amber-200 bg-amber-50 text-amber-700`;
}
