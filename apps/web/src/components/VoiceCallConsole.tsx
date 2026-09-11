"use client";

import { useState } from "react";
import { Ban, PhoneCall, RefreshCw, Square } from "lucide-react";
import { getApiUrl } from "@/lib/api";
import type { VoiceCallAttemptRecord } from "@/lib/types";

type VoiceCallConsoleProps = {
  initialCalls: VoiceCallAttemptRecord[];
};

type StartFormState = {
  conversation_id: string;
  dealer_id: string;
  vehicle_request_id: string;
  target_phone: string;
  call_purpose: string;
};

const emptyForm: StartFormState = {
  conversation_id: "",
  dealer_id: "",
  vehicle_request_id: "",
  target_phone: "",
  call_purpose: "contact_acquisition",
};

export default function VoiceCallConsole({ initialCalls }: VoiceCallConsoleProps) {
  const [calls, setCalls] = useState(initialCalls);
  const [form, setForm] = useState<StartFormState>(emptyForm);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [isStarting, setIsStarting] = useState(false);
  const [busyCallId, setBusyCallId] = useState<number | null>(null);
  const activeCalls = calls.filter((call) =>
    ["created", "queued", "initiated", "ringing", "answered", "in-progress", "connecting"].includes(call.status),
  );

  async function refreshCalls() {
    setBusyCallId(-1);
    try {
      const response = await fetch(getApiUrl("/api/admin/voice/calls"), { cache: "no-store" });
      if (!response.ok) {
        setStatusMessage("Voice attempts could not be refreshed.");
        return;
      }
      setCalls((await response.json()) as VoiceCallAttemptRecord[]);
    } finally {
      setBusyCallId(null);
    }
  }

  async function startCall(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setIsStarting(true);
    setStatusMessage(null);
    try {
      const response = await fetch(getApiUrl("/api/admin/voice/calls"), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          conversation_id: Number(form.conversation_id),
          dealer_id: Number(form.dealer_id),
          vehicle_request_id: form.vehicle_request_id ? Number(form.vehicle_request_id) : null,
          target_phone: form.target_phone,
          call_purpose: form.call_purpose || "contact_acquisition",
        }),
      });
      const payload = (await response.json().catch(() => null)) as VoiceCallAttemptRecord | { detail?: string } | null;
      if (!response.ok) {
        setStatusMessage((payload as { detail?: string } | null)?.detail ?? "Voice call could not be started.");
        return;
      }
      const created = payload as VoiceCallAttemptRecord;
      setCalls((current) => [created, ...current.filter((call) => call.id !== created.id)]);
      setForm(emptyForm);
      setStatusMessage("Voice call started.");
    } finally {
      setIsStarting(false);
    }
  }

  async function cancelCall(callId: number) {
    setBusyCallId(callId);
    try {
      const response = await fetch(getApiUrl(`/api/admin/voice/calls/${callId}/cancel`), {
        method: "POST",
      });
      if (!response.ok) {
        setStatusMessage("Voice call could not be canceled.");
        return;
      }
      const updated = (await response.json()) as VoiceCallAttemptRecord;
      setCalls((current) => current.map((call) => (call.id === updated.id ? updated : call)));
      setStatusMessage("Voice call canceled.");
    } finally {
      setBusyCallId(null);
    }
  }

  return (
    <div className="grid gap-6 xl:grid-cols-[0.85fr_1.35fr]">
      <section className="rounded-[1.15rem] border border-[var(--border-soft)] bg-white p-6 shadow-[0_1px_2px_rgba(15,23,42,0.05)] sm:rounded-[1.35rem]">
        <div className="mb-6 flex items-center gap-3">
          <div className="rounded-xl bg-[var(--brand-teal)]/10 p-3 text-[var(--brand-teal)]">
            <PhoneCall className="h-5 w-5" />
          </div>
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
              Voice operator
            </p>
            <h2 className="text-2xl font-semibold text-[var(--brand-navy)]">Start dealership call</h2>
          </div>
        </div>

        <form className="space-y-4" onSubmit={startCall}>
          <Field
            label="Conversation ID"
            value={form.conversation_id}
            onChange={(value) => setForm((current) => ({ ...current, conversation_id: value }))}
            inputMode="numeric"
          />
          <Field
            label="Dealer ID"
            value={form.dealer_id}
            onChange={(value) => setForm((current) => ({ ...current, dealer_id: value }))}
            inputMode="numeric"
          />
          <Field
            label="Vehicle request ID"
            value={form.vehicle_request_id}
            onChange={(value) => setForm((current) => ({ ...current, vehicle_request_id: value }))}
            inputMode="numeric"
            required={false}
          />
          <Field
            label="Target phone"
            value={form.target_phone}
            onChange={(value) => setForm((current) => ({ ...current, target_phone: value }))}
            placeholder="+14695550123"
          />
          <Field
            label="Purpose"
            value={form.call_purpose}
            onChange={(value) => setForm((current) => ({ ...current, call_purpose: value }))}
          />

          {statusMessage ? (
            <div className="rounded-xl border border-[var(--border-soft)] bg-[var(--surface-faint)] px-4 py-3 text-sm leading-6 text-[var(--brand-slate)]">
              {statusMessage}
            </div>
          ) : null}

          <button
            type="submit"
            disabled={isStarting}
            className="inline-flex w-full items-center justify-center gap-2 rounded-xl border border-[var(--brand-navy)] bg-[var(--brand-navy)] px-4 py-3 text-sm font-semibold text-white transition hover:bg-[var(--ink-deep)] disabled:opacity-50"
          >
            <PhoneCall className="h-4 w-4" />
            {isStarting ? "Starting..." : "Start call"}
          </button>
        </form>
      </section>

      <section className="rounded-[1.15rem] border border-[var(--border-soft)] bg-white p-6 shadow-[0_1px_2px_rgba(15,23,42,0.05)] sm:rounded-[1.35rem]">
        <div className="mb-6 flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-slate)]">
              Attempts
            </p>
            <h2 className="text-2xl font-semibold text-[var(--brand-navy)]">Voice call history</h2>
          </div>
          <div className="flex flex-wrap gap-2">
            <span className="inline-flex items-center gap-2 rounded-full border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs font-semibold uppercase tracking-[0.14em] text-emerald-700">
              <PhoneCall className="h-4 w-4" />
              {activeCalls.length} active
            </span>
            <button
              type="button"
              disabled={busyCallId === -1}
              onClick={refreshCalls}
              className="inline-flex items-center gap-2 rounded-full border border-[var(--border-soft)] bg-white px-3 py-2 text-xs font-semibold uppercase tracking-[0.14em] text-[var(--brand-navy)] transition hover:bg-[var(--surface-mist)] disabled:opacity-50"
            >
              <RefreshCw className="h-4 w-4" />
              Refresh
            </button>
          </div>
        </div>

        {calls.length === 0 ? (
          <div className="rounded-xl border border-dashed border-[var(--border-soft)] bg-[var(--surface-faint)] px-5 py-8 text-sm leading-7 text-[var(--brand-slate)]">
            No voice call attempts have been recorded yet.
          </div>
        ) : (
          <div className="space-y-4">
            {calls.map((call) => (
              <article key={call.id} className="rounded-xl border border-[var(--border-soft)] bg-white p-5 shadow-[0_1px_2px_rgba(15,23,42,0.04)]">
                <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <StatusLabel value={call.status} />
                      {call.call_result ? <StatusLabel value={call.call_result} muted /> : null}
                      {call.do_not_call ? (
                        <span className="inline-flex items-center gap-1 rounded-full border border-rose-200 bg-rose-50 px-3 py-1 text-xs font-semibold uppercase tracking-[0.14em] text-rose-700">
                          <Ban className="h-3.5 w-3.5" />
                          Do not call
                        </span>
                      ) : null}
                    </div>
                    <h3 className="mt-3 text-lg font-semibold text-[var(--brand-navy)]">
                      Call #{call.id} to {call.target_phone}
                    </h3>
                    <p className="mt-2 text-sm leading-6 text-[var(--brand-slate)]">
                      Conversation {call.conversation_id ?? "-"} | Dealer {call.dealer_id ?? "-"} | Attempt {call.attempt_number}
                    </p>
                    {call.summary ? (
                      <p className="mt-3 text-sm leading-7 text-[var(--brand-slate)]">{call.summary}</p>
                    ) : null}
                    <div className="mt-4 flex flex-wrap gap-3 text-sm text-[var(--brand-slate)]">
                      {call.followup_contact_email ? <span>Email {call.followup_contact_email}</span> : null}
                      {call.followup_contact_name ? <span>Name {call.followup_contact_name}</span> : null}
                      {call.stock_number ? <span>Stock {call.stock_number}</span> : null}
                      {call.vin ? <span>VIN {call.vin}</span> : null}
                    </div>
                    {call.transcript_preview ? (
                      <p className="mt-4 line-clamp-3 text-sm leading-7 text-[var(--brand-slate)]">
                        {call.transcript_preview}
                      </p>
                    ) : null}
                  </div>

                  {activeCalls.some((activeCall) => activeCall.id === call.id) ? (
                    <button
                      type="button"
                      disabled={busyCallId === call.id}
                      onClick={() => cancelCall(call.id)}
                      className="inline-flex items-center justify-center gap-2 rounded-full border border-rose-200 bg-rose-50 px-4 py-2 text-sm font-medium text-rose-700 transition hover:bg-rose-100 disabled:opacity-50"
                    >
                      <Square className="h-4 w-4" />
                      Cancel
                    </button>
                  ) : null}
                </div>
              </article>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

function Field({
  label,
  value,
  onChange,
  placeholder,
  inputMode,
  required = true,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  placeholder?: string;
  inputMode?: "numeric" | "text" | "tel";
  required?: boolean;
}) {
  return (
    <label className="block space-y-2 text-sm font-medium text-[var(--brand-navy)]">
      <span>{label}</span>
      <input
        required={required}
        value={value}
        inputMode={inputMode}
        onChange={(event) => onChange(event.target.value)}
        placeholder={placeholder}
        className="w-full rounded-xl border border-[var(--border-soft)] bg-white px-4 py-3 text-[var(--brand-navy)] placeholder:text-[var(--slate-cool)] transition focus:border-[rgba(18,181,203,0.65)] focus:outline-none focus:ring-4 focus:ring-[rgba(18,181,203,0.12)]"
      />
    </label>
  );
}

function StatusLabel({ value, muted = false }: { value: string; muted?: boolean }) {
  return (
    <span
      className={`rounded-full border px-3 py-1 text-xs font-semibold uppercase tracking-[0.14em] ${
        muted
          ? "border-[var(--border-soft)] bg-[var(--surface-faint)] text-[var(--brand-slate)]"
          : "border-[var(--brand-teal)]/25 bg-[var(--brand-teal)]/10 text-[var(--brand-teal)]"
      }`}
    >
      {value.replace(/_/g, " ")}
    </span>
  );
}
