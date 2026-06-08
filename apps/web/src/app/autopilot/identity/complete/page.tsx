"use client";

import { Suspense, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { CheckCircle2, CircleAlert, IdCard, Loader2, MessageSquareText } from "lucide-react";
import { getApiUrl } from "@/lib/api";
import type { AutopilotIdentityGateRecord, StripeIdentityStatusRecord } from "@/lib/types";

type ApiErrorPayload = { detail?: string };

function isApiErrorPayload(payload: unknown): payload is ApiErrorPayload {
  return typeof payload === "object" && payload !== null && "detail" in payload;
}

export default function AutopilotIdentityCompletePage() {
  return (
    <Suspense fallback={<PageLoading label="Loading Identity status" />}>
      <AutopilotIdentityCompleteContent />
    </Suspense>
  );
}

function AutopilotIdentityCompleteContent() {
  const searchParams = useSearchParams();
  const requestId = useMemo(() => Number(searchParams.get("request_id") ?? searchParams.get("vehicle_request_id") ?? ""), [searchParams]);
  const [identityGate, setIdentityGate] = useState<AutopilotIdentityGateRecord | null>(null);
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    void loadStatus();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [requestId]);

  async function loadStatus() {
    if (!Number.isFinite(requestId) || requestId <= 0) {
      setMessage("Missing request.");
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      const response = await fetch(getApiUrl(`/api/identity/status?vehicle_request_id=${requestId}`), {
        credentials: "same-origin",
      });
      const payload = (await response.json().catch(() => null)) as StripeIdentityStatusRecord | ApiErrorPayload | null;
      if (!response.ok || !payload || isApiErrorPayload(payload)) {
        setMessage((isApiErrorPayload(payload) ? payload.detail : null) ?? "Identity status could not be loaded.");
        return;
      }
      setIdentityGate(payload.identity_gate);
    } catch (error) {
      console.error(error);
      setMessage("Identity status could not be loaded.");
    } finally {
      setLoading(false);
    }
  }

  const verified = identityGate?.identity_status === "verified" && identityGate.email_verified && identityGate.phone_verified;

  return (
    <main className="min-h-screen bg-[#f7faf9] px-4 py-6 text-[var(--brand-navy)] sm:px-6 lg:px-8">
      <section className="mx-auto max-w-3xl">
        <div className="rounded-xl border border-[var(--border-soft)] bg-white p-5 shadow-[0_1px_2px_rgba(15,23,42,0.05)] sm:p-6">
          <div className="flex items-start gap-3">
            <div className={`rounded-xl p-3 ${verified ? "bg-emerald-50 text-emerald-700" : "bg-amber-50 text-amber-700"}`}>
              {loading ? <Loader2 className="h-5 w-5 animate-spin" /> : verified ? <CheckCircle2 className="h-5 w-5" /> : <CircleAlert className="h-5 w-5" />}
            </div>
            <div>
              <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">Autopilot Identity</p>
              <h1 className="mt-1 text-2xl font-semibold">{verified ? "Identity verified" : "Identity pending"}</h1>
              <p className="mt-2 text-sm leading-6 text-[var(--brand-slate)]">
                {verified
                  ? "Stripe Identity has verified the buyer Identity gate for this Autopilot request."
                  : "Stripe Identity may still be processing or waiting for more input."}
              </p>
            </div>
          </div>

          <div className="mt-5 grid gap-3 sm:grid-cols-2">
            <StatusLine label="Identity" value={loading ? "Loading" : identityGate?.label ?? "Not started"} complete={identityGate?.identity_status === "verified"} />
            <StatusLine label="SMS preference" value={formatStatusLabel(identityGate?.sms_consent_status ?? "not_set")} complete={identityGate?.sms_consent_decided === true} />
          </div>

          {identityGate?.blocked_reasons.length ? (
            <div className="mt-4 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800">
              <p className="font-semibold">Still needed</p>
              <ul className="mt-2 space-y-1">
                {identityGate.blocked_reasons.slice(0, 5).map((reason) => (
                  <li key={reason}>{reason}</li>
                ))}
              </ul>
            </div>
          ) : null}

          {message ? <p className="mt-4 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800">{message}</p> : null}

          <div className="mt-5 flex flex-col gap-3 sm:flex-row">
            <Link
              href={`/autopilot/identity/start?request_id=${requestId}`}
              className="inline-flex items-center justify-center gap-2 rounded-xl border border-[var(--brand-navy)] bg-[var(--brand-navy)] px-4 py-3 text-sm font-semibold text-white transition hover:bg-[#17233a]"
            >
              <IdCard className="h-4 w-4" />
              Verification page
            </Link>
            <Link
              href={`/autopilot/sms-preferences?request_id=${requestId}`}
              className="inline-flex items-center justify-center gap-2 rounded-xl border border-[var(--border-soft)] bg-white px-4 py-3 text-sm font-semibold text-[var(--brand-navy)] transition hover:border-[var(--brand-navy)]"
            >
              <MessageSquareText className="h-4 w-4" />
              SMS preference
            </Link>
            <Link
              href={Number.isFinite(requestId) && requestId > 0 ? `/app/requests/${requestId}` : "/app/requests"}
              className="inline-flex items-center justify-center rounded-xl border border-[var(--border-soft)] bg-white px-4 py-3 text-sm font-semibold text-[var(--brand-navy)] transition hover:border-[var(--brand-navy)]"
            >
              Request
            </Link>
          </div>
        </div>
      </section>
    </main>
  );
}

function PageLoading({ label }: { label: string }) {
  return (
    <main className="min-h-screen bg-[#f7faf9] px-4 py-6 text-[var(--brand-navy)] sm:px-6 lg:px-8">
      <section className="mx-auto max-w-3xl">
        <div className="rounded-xl border border-[var(--border-soft)] bg-white p-5 shadow-[0_1px_2px_rgba(15,23,42,0.05)] sm:p-6">
          <div className="flex items-center gap-3 text-sm font-semibold text-[var(--brand-slate)]">
            <Loader2 className="h-4 w-4 animate-spin" />
            {label}
          </div>
        </div>
      </section>
    </main>
  );
}

function StatusLine({ label, value, complete }: { label: string; value: string; complete: boolean }) {
  return (
    <div className="min-h-[5.5rem] rounded-lg border border-[var(--border-soft)] bg-[#f8fafc] p-3">
      <div className={`flex items-center gap-2 text-xs font-semibold ${complete ? "text-emerald-700" : "text-amber-700"}`}>
        {complete ? <CheckCircle2 className="h-4 w-4" /> : <CircleAlert className="h-4 w-4" />}
        {label}
      </div>
      <p className="mt-2 text-sm font-semibold text-[var(--brand-navy)]">{value}</p>
    </div>
  );
}

function formatStatusLabel(status: string) {
  return status.replaceAll("_", " ");
}
