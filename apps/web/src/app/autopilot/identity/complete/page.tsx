"use client";

import { Suspense, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { CheckCircle2, CircleAlert, IdCard, Loader2, MessageSquareText } from "lucide-react";
import {
  identityRequestQuery,
  parseRequestId,
  readStoredIdentityRequestId,
  rememberIdentityRequestId,
} from "@/lib/autopilot-identity-context";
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
  const router = useRouter();
  const searchParams = useSearchParams();
  const urlRequestId = useMemo(() => parseRequestId(searchParams.get("request_id") ?? searchParams.get("vehicle_request_id")), [searchParams]);
  const [requestId, setRequestId] = useState<number | null>(urlRequestId);
  const [identityGate, setIdentityGate] = useState<AutopilotIdentityGateRecord | null>(null);
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState<string | null>(null);

  useEffect(() => {
    setRequestId(urlRequestId);
    void loadStatus(urlRequestId, { allowStoredFallback: urlRequestId === null });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [urlRequestId]);

  async function loadStatus(activeRequestId: number | null, options: { allowStoredFallback: boolean }) {
    setLoading(true);
    setMessage(activeRequestId === null ? "Looking for your latest Autopilot Identity request." : null);
    try {
      const statusPath =
        activeRequestId === null
          ? "/api/identity/status"
          : `/api/identity/status?vehicle_request_id=${activeRequestId}`;
      const response = await fetch(getApiUrl(statusPath), {
        credentials: "same-origin",
      });
      const payload = (await response.json().catch(() => null)) as StripeIdentityStatusRecord | ApiErrorPayload | null;
      if (!response.ok || !payload || isApiErrorPayload(payload)) {
        const storedRequestId = options.allowStoredFallback ? readStoredIdentityRequestId() : null;
        if (storedRequestId !== null) {
          setRequestId(storedRequestId);
          await loadStatus(storedRequestId, { allowStoredFallback: false });
          return;
        }
        setIdentityGate(null);
        setRequestId(activeRequestId);
        setMessage((isApiErrorPayload(payload) ? payload.detail : null) ?? "Open your Autopilot request, then return to Identity verification.");
        return;
      }
      const resolvedRequestId = parseRequestId(payload.vehicle_request_id ?? activeRequestId);
      if (resolvedRequestId !== null) {
        setRequestId(resolvedRequestId);
        rememberIdentityRequestId(resolvedRequestId);
        if (typeof window !== "undefined" && urlRequestId === null) {
          window.history.replaceState(null, "", `/autopilot/identity/complete?request_id=${resolvedRequestId}`);
        }
      }
      setIdentityGate(payload.identity_gate);
      setMessage(null);
    } catch (error) {
      console.error(error);
      setMessage("Identity status could not be loaded.");
    } finally {
      setLoading(false);
    }
  }

  const identityVerified = identityGate?.identity_status === "verified";
  const contactVerified = identityGate?.email_verified === true && identityGate.phone_verified === true;
  const gateVerified = identityVerified && contactVerified;
  const canContinue = identityVerified && requestId !== null;
  const continueHref =
    requestId === null
      ? "/app/requests"
      : identityGate?.sms_consent_decided
        ? `/app/requests/${requestId}`
        : `/autopilot/sms-preferences?request_id=${requestId}`;

  useEffect(() => {
    if (!gateVerified || requestId === null) {
      return;
    }
    const timer = window.setTimeout(() => {
      router.replace(continueHref);
    }, 1200);
    return () => window.clearTimeout(timer);
  }, [continueHref, gateVerified, requestId, router]);

  return (
    <main className="min-h-screen bg-[var(--surface-frost)] px-4 py-6 text-[var(--brand-navy)] sm:px-6 lg:px-8">
      <section className="mx-auto max-w-3xl">
        <div className="rounded-xl border border-[var(--border-soft)] bg-white p-5 shadow-[0_1px_2px_rgba(15,23,42,0.05)] sm:p-6">
          <div className="flex items-start gap-3">
            <div className={`rounded-xl p-3 ${identityVerified ? "bg-emerald-50 text-emerald-700" : "bg-amber-50 text-amber-700"}`}>
              {loading ? <Loader2 className="h-5 w-5 animate-spin" /> : identityVerified ? <CheckCircle2 className="h-5 w-5" /> : <CircleAlert className="h-5 w-5" />}
            </div>
            <div>
              <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">Autopilot Identity</p>
              <h1 className="mt-1 text-2xl font-semibold">{identityVerified ? "Identity verified" : "Identity pending"}</h1>
              <p className="mt-2 text-sm leading-6 text-[var(--brand-slate)]">
                {identityVerified
                  ? contactVerified
                    ? identityGate?.sms_consent_decided
                      ? "Stripe Identity has verified this Autopilot request. Returning you to the request now."
                      : "Stripe Identity has verified this Autopilot request. Taking you to SMS preferences now."
                    : "Stripe Identity verified this session. Contact ownership still needs to be completed before live Autopilot outreach."
                  : "Stripe Identity may still be processing or waiting for more input."}
              </p>
            </div>
          </div>

          <div className="mt-5 grid gap-3 sm:grid-cols-2">
            <StatusLine label="Identity" value={loading ? "Loading" : identityGate?.label ?? "Not started"} complete={identityVerified === true} />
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
            {canContinue ? (
              <Link
                href={continueHref}
                className="inline-flex items-center justify-center gap-2 rounded-xl border border-[var(--brand-navy)] bg-[var(--brand-navy)] px-4 py-3 text-sm font-semibold text-white transition hover:bg-[var(--ink-deep)]"
              >
                <CheckCircle2 className="h-4 w-4" />
                Continue
              </Link>
            ) : null}
            {requestId !== null ? (
              <>
                <Link
                  href={`/autopilot/identity/start${identityRequestQuery(requestId)}`}
                  className={`inline-flex items-center justify-center gap-2 rounded-xl border px-4 py-3 text-sm font-semibold transition ${
                    canContinue
                      ? "border-[var(--border-soft)] bg-white text-[var(--brand-navy)] hover:border-[var(--brand-navy)]"
                      : "border-[var(--brand-navy)] bg-[var(--brand-navy)] text-white hover:bg-[var(--ink-deep)]"
                  }`}
                >
                  <IdCard className="h-4 w-4" />
                  Verification page
                </Link>
                <Link
                  href={`/autopilot/sms-preferences${identityRequestQuery(requestId)}`}
                  className="inline-flex items-center justify-center gap-2 rounded-xl border border-[var(--border-soft)] bg-white px-4 py-3 text-sm font-semibold text-[var(--brand-navy)] transition hover:border-[var(--brand-navy)]"
                >
                  <MessageSquareText className="h-4 w-4" />
                  SMS preference
                </Link>
              </>
            ) : null}
            <Link
              href={requestId === null ? "/app/requests" : `/app/requests/${requestId}`}
              className="inline-flex items-center justify-center rounded-xl border border-[var(--border-soft)] bg-white px-4 py-3 text-sm font-semibold text-[var(--brand-navy)] transition hover:border-[var(--brand-navy)]"
            >
              {requestId === null ? "Open requests" : "Request"}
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

function StatusLine({ label, value, complete }: { label: string; value: string; complete: boolean }) {
  return (
    <div className="min-h-[5.5rem] rounded-lg border border-[var(--border-soft)] bg-[var(--surface-faint)] p-3">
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
