"use client";

import { Suspense, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { IdCard, Loader2, ShieldCheck } from "lucide-react";
import { parseRequestId, rememberIdentityRequestId } from "@/lib/autopilot-identity-context";
import { getApiUrl } from "@/lib/api";
import type { AutopilotIdentityGateRecord, StripeIdentitySessionRecord, StripeIdentityStatusRecord } from "@/lib/types";

type ApiErrorPayload = { detail?: string };

function isApiErrorPayload(payload: unknown): payload is ApiErrorPayload {
  return typeof payload === "object" && payload !== null && "detail" in payload;
}

export default function AutopilotIdentityStartPage() {
  return (
    <Suspense fallback={<PageLoading label="Loading Identity verification" />}>
      <AutopilotIdentityStartContent />
    </Suspense>
  );
}

function AutopilotIdentityStartContent() {
  const searchParams = useSearchParams();
  const requestId = useMemo(() => parseRequestId(searchParams.get("request_id") ?? searchParams.get("vehicle_request_id")), [searchParams]);
  const [identityGate, setIdentityGate] = useState<AutopilotIdentityGateRecord | null>(null);
  const [loading, setLoading] = useState(true);
  const [starting, setStarting] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    rememberIdentityRequestId(requestId);
    void loadStatus();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [requestId]);

  async function loadStatus() {
    if (requestId === null) {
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

  async function startVerification() {
    if (requestId === null) {
      setMessage("Missing request.");
      return;
    }
    rememberIdentityRequestId(requestId);
    setStarting(true);
    setMessage(null);
    try {
      const returnUrl = `${window.location.origin}/autopilot/identity/complete?request_id=${requestId}`;
      const response = await fetch(getApiUrl("/api/identity/verification-session"), {
        method: "POST",
        credentials: "same-origin",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ vehicle_request_id: requestId, return_url: returnUrl }),
      });
      const payload = (await response.json().catch(() => null)) as StripeIdentitySessionRecord | ApiErrorPayload | null;
      if (!response.ok || !payload || isApiErrorPayload(payload)) {
        setMessage((isApiErrorPayload(payload) ? payload.detail : null) ?? "Identity verification could not be started.");
        return;
      }
      setIdentityGate(payload.identity_gate);
      if (payload.verification_url) {
        window.location.assign(payload.verification_url);
        return;
      }
      setMessage(payload.blocked_reasons[0] ?? "Identity verification is not available yet.");
    } catch (error) {
      console.error(error);
      setMessage("Identity verification could not be started.");
    } finally {
      setStarting(false);
    }
  }

  return (
    <main className="min-h-screen bg-[var(--surface-frost)] px-4 py-6 text-[var(--brand-navy)] sm:px-6 lg:px-8">
      <section className="mx-auto max-w-3xl">
        <div className="rounded-xl border border-[var(--border-soft)] bg-white p-5 shadow-[0_1px_2px_rgba(15,23,42,0.05)] sm:p-6">
          <div className="flex items-start gap-3">
            <div className="rounded-xl bg-[var(--brand-teal)]/10 p-3 text-[var(--brand-teal)]">
              <IdCard className="h-5 w-5" />
            </div>
            <div>
              <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">Autopilot Identity</p>
              <h1 className="mt-1 text-2xl font-semibold">Stripe Identity verification</h1>
              <p className="mt-2 text-sm leading-6 text-[var(--brand-slate)]">
                Verify your identity to activate Autopilot Buy. OTDZEN uses this step to confirm that you are the authorized buyer before opening dealer outreach through a masked buyer alias.
              </p>
              <p className="mt-2 text-sm leading-6 text-[var(--brand-slate)]">
                This verification includes your government ID, a live capture, a selfie match, email ownership, and phone ownership.
              </p>
            </div>
          </div>

          <div className="mt-5 grid gap-3 sm:grid-cols-3">
            <StatusCell label="Identity" value={loading ? "Loading" : identityGate?.label ?? "Not started"} complete={identityGate?.identity_status === "verified"} />
            <StatusCell label="Email" value={identityGate?.email_verified ? "Verified" : "Pending"} complete={identityGate?.email_verified === true} />
            <StatusCell label="Phone" value={identityGate?.phone_verified ? "Verified" : "Pending"} complete={identityGate?.phone_verified === true} />
          </div>

          {message ? <p className="mt-4 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800">{message}</p> : null}

          <div className="mt-5 flex flex-col gap-3 sm:flex-row">
            <button
              type="button"
              onClick={startVerification}
              disabled={starting || identityGate?.identity_status === "verified"}
              className="inline-flex items-center justify-center gap-2 rounded-xl border border-[var(--brand-navy)] bg-[var(--brand-navy)] px-4 py-3 text-sm font-semibold text-white transition hover:bg-[var(--ink-deep)] disabled:cursor-not-allowed disabled:opacity-50"
            >
              {starting ? <Loader2 className="h-4 w-4 animate-spin" /> : <ShieldCheck className="h-4 w-4" />}
              {identityGate?.identity_status === "verified" ? "Identity verified" : "Start verification"}
            </button>
            <Link
              href={requestId === null ? "/app/requests" : `/app/requests/${requestId}`}
              className="inline-flex items-center justify-center rounded-xl border border-[var(--border-soft)] bg-white px-4 py-3 text-sm font-semibold text-[var(--brand-navy)] transition hover:border-[var(--brand-navy)]"
            >
              Back to request
            </Link>
          </div>
        </div>
      </section>
    </main>
  );
}

function PageLoading({ label }: { label: string }) {
  return (
    <main className="min-h-screen bg-[var(--surface-frost)] px-4 py-6 text-[var(--brand-navy)] sm:px-6 lg:px-8">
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

function StatusCell({ label, value, complete }: { label: string; value: string; complete: boolean }) {
  return (
    <div className="min-h-[5.5rem] rounded-lg border border-[var(--border-soft)] bg-[var(--surface-faint)] p-3">
      <div className={`flex items-center gap-2 text-xs font-semibold ${complete ? "text-emerald-700" : "text-amber-700"}`}>
        {complete ? <ShieldCheck className="h-4 w-4" /> : <IdCard className="h-4 w-4" />}
        {label}
      </div>
      <p className="mt-2 text-sm font-semibold text-[var(--brand-navy)]">{value}</p>
    </div>
  );
}
