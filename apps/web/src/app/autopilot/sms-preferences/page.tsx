"use client";

import { Suspense, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { CheckCircle2, Loader2, MessageSquareText, Phone, ShieldCheck } from "lucide-react";
import { parseRequestId, rememberIdentityRequestId } from "@/lib/autopilot-identity-context";
import { getApiUrl } from "@/lib/api";
import type { BuyerSmsConsentRecord, StripeIdentityStatusRecord } from "@/lib/types";

type ApiErrorPayload = { detail?: string };

function isApiErrorPayload(payload: unknown): payload is ApiErrorPayload {
  return typeof payload === "object" && payload !== null && "detail" in payload;
}

export default function AutopilotSmsPreferencesPage() {
  return (
    <Suspense fallback={<PageLoading label="Loading SMS preferences" />}>
      <AutopilotSmsPreferencesContent />
    </Suspense>
  );
}

function AutopilotSmsPreferencesContent() {
  const searchParams = useSearchParams();
  const requestId = useMemo(() => parseRequestId(searchParams.get("request_id") ?? searchParams.get("vehicle_request_id")), [searchParams]);
  const [phone, setPhone] = useState("");
  const [status, setStatus] = useState<"opted_in" | "declined">("opted_in");
  const [currentStatus, setCurrentStatus] = useState("not_set");
  const [saving, setSaving] = useState(false);
  const [loading, setLoading] = useState(true);
  const [message, setMessage] = useState<string | null>(null);
  const [preferenceSaved, setPreferenceSaved] = useState(false);
  const requestHref = requestId === null ? "/app/requests" : `/app/requests/${requestId}`;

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
        setMessage((isApiErrorPayload(payload) ? payload.detail : null) ?? "SMS status could not be loaded.");
        return;
      }
      setCurrentStatus(payload.identity_gate.sms_consent_status);
      if (payload.identity_gate.sms_consent_status === "declined") {
        setStatus("declined");
      }
    } catch (error) {
      console.error(error);
      setMessage("SMS status could not be loaded.");
    } finally {
      setLoading(false);
    }
  }

  async function savePreference() {
    if (requestId === null) {
      setMessage("Missing request.");
      return;
    }
    if (status === "opted_in" && !phone.trim()) {
      setMessage("Enter a phone number to opt in.");
      return;
    }
    setSaving(true);
    setMessage(null);
    try {
      if (status === "opted_in") {
        const contactResponse = await fetch(getApiUrl("/api/buyer/contact-methods/phone"), {
          method: "POST",
          credentials: "same-origin",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({ vehicle_request_id: requestId, phone: phone.trim() }),
        });
        if (!contactResponse.ok) {
          const payload = (await contactResponse.json().catch(() => null)) as ApiErrorPayload | null;
          setMessage(payload?.detail ?? "Phone contact could not be saved.");
          return;
        }
      }
      const consentResponse = await fetch(getApiUrl("/api/buyer/sms-consent"), {
        method: "POST",
        credentials: "same-origin",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          vehicle_request_id: requestId,
          status,
          phone: phone.trim() || null,
          source_path: "/autopilot/sms-preferences",
        }),
      });
      const consentPayload = (await consentResponse.json().catch(() => null)) as BuyerSmsConsentRecord | ApiErrorPayload | null;
      if (!consentResponse.ok || !consentPayload || isApiErrorPayload(consentPayload)) {
        setMessage((isApiErrorPayload(consentPayload) ? consentPayload.detail : null) ?? "SMS preference could not be saved.");
        return;
      }
      setCurrentStatus(consentPayload.status);
      setPreferenceSaved(true);
      setMessage(consentPayload.status === "opted_in" ? "SMS preference saved." : "SMS declined for this Autopilot request.");
    } catch (error) {
      console.error(error);
      setMessage("SMS preference could not be saved.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <main className="min-h-screen bg-[var(--surface-frost)] px-4 py-6 text-[var(--brand-navy)] sm:px-6 lg:px-8">
      <section className="mx-auto max-w-3xl">
        <div className="rounded-xl border border-[var(--border-soft)] bg-white p-5 shadow-[0_1px_2px_rgba(15,23,42,0.05)] sm:p-6">
          <div className="flex items-start gap-3">
            <div className="rounded-xl bg-[var(--brand-teal)]/10 p-3 text-[var(--brand-teal)]">
              <MessageSquareText className="h-5 w-5" />
            </div>
            <div>
              <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">Autopilot SMS</p>
              <h1 className="mt-1 text-2xl font-semibold">SMS preference</h1>
              <p className="mt-2 text-sm leading-6 text-[var(--brand-slate)]">
                Choose whether OTDZEN can text status updates for this Autopilot request.
              </p>
            </div>
          </div>

          <div className="mt-5 rounded-lg border border-[var(--border-soft)] bg-[var(--surface-faint)] p-3 text-sm text-[var(--brand-slate)]">
            Current status: <span className="font-semibold text-[var(--brand-navy)]">{loading ? "loading" : currentStatus.replaceAll("_", " ")}</span>
          </div>

          <div className="mt-5 grid gap-3 sm:grid-cols-2">
            <label className={`rounded-lg border p-4 ${status === "opted_in" ? "border-[var(--brand-teal)] bg-[var(--brand-teal)]/10" : "border-[var(--border-soft)] bg-white"}`}>
              <input
                type="radio"
                name="sms_status"
                value="opted_in"
                checked={status === "opted_in"}
                onChange={() => {
                  setStatus("opted_in");
                  setPreferenceSaved(false);
                }}
                className="sr-only"
              />
              <span className="flex items-center gap-2 text-sm font-semibold text-[var(--brand-navy)]">
                <Phone className="h-4 w-4" />
                Text me
              </span>
              <span className="mt-2 block text-sm leading-6 text-[var(--brand-slate)]">
                I agree to receive SMS messages from OTDZEN about my Autopilot Buy request, dealer responses, and approval prompts. Message and data rates may apply. I can opt out at any time.
              </span>
              <span className="mt-2 block text-sm leading-6 text-[var(--brand-slate)]">
                Sensitive purchase actions still require separate buyer approval.
              </span>
            </label>
            <label className={`rounded-lg border p-4 ${status === "declined" ? "border-[var(--brand-teal)] bg-[var(--brand-teal)]/10" : "border-[var(--border-soft)] bg-white"}`}>
              <input
                type="radio"
                name="sms_status"
                value="declined"
                checked={status === "declined"}
                onChange={() => {
                  setStatus("declined");
                  setPreferenceSaved(false);
                }}
                className="sr-only"
              />
              <span className="flex items-center gap-2 text-sm font-semibold text-[var(--brand-navy)]">
                <ShieldCheck className="h-4 w-4" />
                No SMS
              </span>
              <span className="mt-2 block text-sm leading-6 text-[var(--brand-slate)]">
                Keep Autopilot status in the web app and email. This still satisfies the SMS decision gate.
              </span>
            </label>
          </div>

          {status === "opted_in" ? (
            <label className="mt-5 block">
              <span className="text-sm font-semibold text-[var(--brand-navy)]">Mobile number</span>
              <input
                type="tel"
                value={phone}
                onChange={(event) => {
                  setPhone(event.target.value);
                  setPreferenceSaved(false);
                }}
                placeholder="+12145550123"
                className="mt-2 w-full rounded-xl border border-[var(--border-soft)] bg-white px-4 py-3 text-sm text-[var(--brand-navy)] outline-none transition focus:border-[var(--brand-teal)] focus:ring-2 focus:ring-[var(--brand-teal)]/20"
              />
            </label>
          ) : null}

          {message ? (
            <p className={`mt-4 rounded-lg border p-3 text-sm ${message.includes("saved") || message.includes("declined") ? "border-emerald-200 bg-emerald-50 text-emerald-800" : "border-amber-200 bg-amber-50 text-amber-800"}`}>
              {message}
            </p>
          ) : null}

          <div className="mt-5 flex flex-col gap-3 sm:flex-row">
            {preferenceSaved ? (
              <Link
                href={requestHref}
                className="inline-flex items-center justify-center gap-2 rounded-xl border border-[var(--brand-navy)] bg-[var(--brand-navy)] px-4 py-3 text-sm font-semibold text-white transition hover:bg-[var(--ink-deep)]"
              >
                <CheckCircle2 className="h-4 w-4" />
                Continue to request
              </Link>
            ) : (
              <button
                type="button"
                onClick={savePreference}
                disabled={saving}
                className="inline-flex items-center justify-center gap-2 rounded-xl border border-[var(--brand-navy)] bg-[var(--brand-navy)] px-4 py-3 text-sm font-semibold text-white transition hover:bg-[var(--ink-deep)] disabled:cursor-not-allowed disabled:opacity-50"
              >
                {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <CheckCircle2 className="h-4 w-4" />}
                Save preference
              </button>
            )}
            <Link
              href={requestHref}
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
