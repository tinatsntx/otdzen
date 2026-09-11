"use client";

import { useState } from "react";
import { Mail, Store, UserPlus, UserRoundX } from "lucide-react";
import { getApiUrl } from "@/lib/api";
import { isInternalDealerRecord } from "@/lib/internal-records";
import type { DealerRecord } from "@/lib/types";

export default function DealerDirectory({
  initialDealers,
}: {
  initialDealers: DealerRecord[];
}) {
  const [dealers, setDealers] = useState(initialDealers);
  const [createForm, setCreateForm] = useState({
    rooftop_name: "",
    group_name: "",
    franchise_brand: "",
    city: "",
    state: "",
    primary_domain: "",
    contact_name: "",
    contact_email: "",
    response_score: "0.75",
  });
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [busyDealerId, setBusyDealerId] = useState<number | null>(null);
  const liveDealers = dealers.filter((dealer) => !isInternalDealerRecord(dealer));
  const internalDealers = dealers.filter((dealer) => isInternalDealerRecord(dealer));

  async function createDealer(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setIsSubmitting(true);
    setStatusMessage(null);

    try {
      const response = await fetch(getApiUrl("/api/dealers"), {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          ...createForm,
          response_score: Number(createForm.response_score),
        }),
      });

      if (!response.ok) {
        const payload = (await response.json().catch(() => null)) as { detail?: string } | null;
        setStatusMessage(payload?.detail ?? "Failed to create dealer.");
        return;
      }

      const created = (await response.json()) as DealerRecord;
      setDealers((current) =>
        [...current, created].sort((left, right) => Number(right.response_score) - Number(left.response_score)),
      );
      setCreateForm({
        rooftop_name: "",
        group_name: "",
        franchise_brand: "",
        city: "",
        state: "",
        primary_domain: "",
        contact_name: "",
        contact_email: "",
        response_score: "0.75",
      });
      const replayedRequestCount = created.replayed_request_ids?.length ?? 0;
      const bootstrappedConversationCount = created.bootstrapped_conversations ?? 0;
      const sentConversationCount = created.sent_conversations ?? 0;
      setStatusMessage(
        replayedRequestCount > 0 || bootstrappedConversationCount > 0
          ? `Dealer contact added. Replayed ${replayedRequestCount} request(s), bootstrapped ${bootstrappedConversationCount} conversation(s), and sent ${sentConversationCount} outreach message(s).`
          : "Dealer contact added. No pending matching requests were found.",
      );
    } catch (error) {
      console.error(error);
      setStatusMessage("Failed to create dealer.");
    } finally {
      setIsSubmitting(false);
    }
  }

  async function updateStatus(dealerId: number, active: boolean) {
    setBusyDealerId(dealerId);

    try {
      const response = await fetch(getApiUrl(`/api/dealers/${dealerId}/status`), {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({ active }),
      });

      if (!response.ok) {
        return;
      }

      const updated = (await response.json()) as DealerRecord;
      setDealers((current) =>
        current.map((dealer) => (dealer.id === dealerId ? updated : dealer)),
      );
      const replayedRequestCount = updated.replayed_request_ids?.length ?? 0;
      const bootstrappedConversationCount = updated.bootstrapped_conversations ?? 0;
      const sentConversationCount = updated.sent_conversations ?? 0;
      setStatusMessage(
        replayedRequestCount > 0 || bootstrappedConversationCount > 0
          ? `Dealer status updated. Replayed ${replayedRequestCount} request(s), bootstrapped ${bootstrappedConversationCount} conversation(s), and sent ${sentConversationCount} outreach message(s).`
          : "Dealer status updated.",
      );
    } catch (error) {
      console.error(error);
    } finally {
      setBusyDealerId(null);
    }
  }

  return (
    <div className="grid gap-6 xl:grid-cols-[0.95fr_1.25fr]">
      <section className="rounded-[1.15rem] border border-[var(--border-soft)] bg-white p-6 shadow-[0_1px_2px_rgba(15,23,42,0.05)] sm:rounded-[1.35rem]">
        <div className="mb-6 flex items-center gap-3">
          <div className="rounded-xl bg-[var(--brand-teal)]/10 p-3 text-[var(--brand-teal)]">
            <UserPlus className="h-5 w-5" />
          </div>
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.22em] text-[var(--brand-teal)]">
              Dealer registry
            </p>
            <h2 className="text-2xl font-semibold text-[var(--brand-navy)]">
              Add fallback dealer route
            </h2>
          </div>
        </div>

        <form className="space-y-4" onSubmit={createDealer}>
          <Field
            label="Rooftop name"
            value={createForm.rooftop_name}
            onChange={(value) => setCreateForm((current) => ({ ...current, rooftop_name: value }))}
            placeholder="Austin Honda North"
          />
          <Field
            label="Group name"
            value={createForm.group_name}
            onChange={(value) => setCreateForm((current) => ({ ...current, group_name: value }))}
            placeholder="Regional Auto Group"
          />

          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-2">
              <Field
                label="Brand"
                value={createForm.franchise_brand}
                onChange={(value) => setCreateForm((current) => ({ ...current, franchise_brand: value }))}
                placeholder="Honda"
              />
              <p className="text-xs text-[var(--brand-slate)]">
                Use the OEM make or a close variant like &quot;Honda of Plano&quot;.
              </p>
            </div>
            <Field
              label="Domain"
              value={createForm.primary_domain}
              onChange={(value) => setCreateForm((current) => ({ ...current, primary_domain: value }))}
              placeholder="austinhonda.com"
            />
          </div>

          <div className="grid gap-4 sm:grid-cols-[1.3fr_0.7fr]">
            <Field
              label="City"
              value={createForm.city}
              onChange={(value) => setCreateForm((current) => ({ ...current, city: value }))}
              placeholder="Austin"
            />
            <Field
              label="State"
              value={createForm.state}
              onChange={(value) => setCreateForm((current) => ({ ...current, state: value }))}
              placeholder="TX"
            />
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <Field
              label="Contact name"
              value={createForm.contact_name}
              onChange={(value) => setCreateForm((current) => ({ ...current, contact_name: value }))}
              placeholder="Jordan Lee"
              required={false}
            />
            <Field
              label="Fallback email"
              type="email"
              value={createForm.contact_email}
              onChange={(value) => setCreateForm((current) => ({ ...current, contact_email: value }))}
              placeholder="internet.sales@dealer.com"
            />
          </div>

          <Field
            label="Response score"
            type="number"
            step="0.01"
            min="0"
            max="1"
            value={createForm.response_score}
            onChange={(value) => setCreateForm((current) => ({ ...current, response_score: value }))}
            placeholder="0.75"
          />

          {statusMessage ? (
            <div className="rounded-xl border border-[var(--border-soft)] bg-[var(--surface-faint)] px-4 py-3 text-sm text-[var(--brand-slate)]">
              {statusMessage}
            </div>
          ) : null}

          <button
            type="submit"
            disabled={isSubmitting}
            className="inline-flex w-full items-center justify-center gap-2 rounded-xl border border-[var(--brand-navy)] bg-[var(--brand-navy)] px-4 py-3 text-sm font-semibold text-white transition hover:bg-[var(--ink-deep)] disabled:opacity-50"
          >
            <UserPlus className="h-4 w-4" />
            {isSubmitting ? "Saving..." : "Save dealer contact"}
          </button>
        </form>
      </section>

      <section className="rounded-[1.15rem] border border-[var(--border-soft)] bg-white p-6 shadow-[0_1px_2px_rgba(15,23,42,0.05)] sm:rounded-[1.35rem]">
        <div className="mb-6 flex items-center gap-3">
          <div className="rounded-xl bg-[var(--surface-mist)] p-3 text-[var(--brand-navy)]">
            <Store className="h-5 w-5" />
          </div>
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.22em] text-[var(--brand-slate)]">
              Routing roster
            </p>
            <h2 className="text-2xl font-semibold text-[var(--brand-navy)]">
              Live dealer routing
            </h2>
          </div>
        </div>

        <div className="space-y-4">
          <div className="flex flex-wrap gap-2 text-xs uppercase tracking-[0.16em] text-[var(--brand-slate)]">
            <span className="rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1 text-emerald-700">
              {liveDealers.length} live rooftops
            </span>
            {internalDealers.length > 0 ? (
              <span className="rounded-full border border-[var(--border-soft)] bg-[var(--surface-faint)] px-3 py-1 text-[var(--brand-slate)]">
                {internalDealers.length} internal QA record{internalDealers.length === 1 ? "" : "s"}
              </span>
            ) : null}
          </div>

          {dealers.length === 0 ? (
            <div className="rounded-xl border border-[var(--border-soft)] bg-[var(--surface-faint)] p-6 text-sm text-[var(--brand-slate)]">
              No dealer routes yet. Add a live rooftop here so website-first sourcing has a domain and a fallback contact route.
            </div>
          ) : (
            <>
              {liveDealers.map((dealer) => (
                <DealerCard
                  key={dealer.id}
                  dealer={dealer}
                  busy={busyDealerId === dealer.id}
                  onToggle={() => updateStatus(dealer.id, !dealer.active)}
                />
              ))}

              {internalDealers.length > 0 ? (
                <details className="rounded-xl border border-[var(--border-soft)] bg-[var(--surface-faint)] p-5">
                  <summary className="cursor-pointer text-sm font-semibold uppercase tracking-[0.16em] text-[var(--brand-navy)]">
                    Internal QA dealer records
                  </summary>
                  <p className="mt-3 text-sm leading-7 text-[var(--brand-slate)]">
                    Synthetic, test, and QA rooftops stay available for verification, but they are separated from the live roster by default.
                  </p>
                  <div className="mt-4 space-y-4">
                    {internalDealers.map((dealer) => (
                      <DealerCard
                        key={dealer.id}
                        dealer={dealer}
                        busy={busyDealerId === dealer.id}
                        onToggle={() => updateStatus(dealer.id, !dealer.active)}
                        internal
                      />
                    ))}
                  </div>
                </details>
              ) : null}
            </>
          )}
        </div>
      </section>
    </div>
  );
}

function Field({
  label,
  value,
  onChange,
  placeholder,
  type = "text",
  step,
  min,
  max,
  required = true,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  placeholder: string;
  type?: string;
  step?: string;
  min?: string;
  max?: string;
  required?: boolean;
}) {
  return (
    <div className="space-y-2">
      <label className="text-sm font-medium text-[var(--brand-navy)]">{label}</label>
      <input
        required={required}
        type={type}
        step={step}
        min={min}
        max={max}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        placeholder={placeholder}
        className={inputClassName}
      />
    </div>
  );
}

const inputClassName =
  "w-full rounded-xl border border-[var(--border-soft)] bg-white px-4 py-3 text-[var(--brand-navy)] placeholder:text-[var(--slate-cool)] transition focus:border-[rgba(18,181,203,0.65)] focus:outline-none focus:ring-4 focus:ring-[rgba(18,181,203,0.12)]";

function DealerCard({
  dealer,
  busy,
  onToggle,
  internal = false,
}: {
  dealer: DealerRecord;
  busy: boolean;
  onToggle: () => void;
  internal?: boolean;
}) {
  return (
    <article className="rounded-xl border border-[var(--border-soft)] bg-white p-5 shadow-[0_1px_2px_rgba(15,23,42,0.04)]">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div>
          <div className="flex flex-wrap items-center gap-3">
            <h3 className="text-lg font-semibold text-[var(--brand-navy)]">{dealer.rooftop_name}</h3>
            <span
              className={`rounded-full border px-3 py-1 text-xs font-semibold uppercase tracking-[0.16em] ${
                dealer.active
                  ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                  : "border-rose-200 bg-rose-50 text-rose-700"
              }`}
            >
              {dealer.active ? "Active" : "Paused"}
            </span>
            <span className="rounded-full border border-[var(--border-soft)] bg-[var(--surface-faint)] px-3 py-1 text-xs font-semibold uppercase tracking-[0.16em] text-[var(--brand-slate)]">
              {dealer.franchise_brand}
            </span>
            {internal ? (
              <span className="rounded-full border border-amber-200 bg-amber-50 px-3 py-1 text-xs font-semibold uppercase tracking-[0.16em] text-amber-800">
                Internal QA
              </span>
            ) : null}
          </div>
          <p className="mt-2 text-sm text-[var(--brand-slate)]">
            {dealer.group_name} | {dealer.city}, {dealer.state}
          </p>
          <div className="mt-4 flex flex-wrap items-center gap-4 text-sm text-[var(--brand-slate)]">
            <span className="inline-flex items-center gap-2">
              <Mail className="h-4 w-4 text-[var(--brand-teal)]" />
              {dealer.contact_email ? `Fallback email ${dealer.contact_email}` : "No fallback email on file"}
            </span>
            <span>Website {dealer.primary_domain}</span>
            <span>Score {(dealer.response_score * 100).toFixed(0)}%</span>
          </div>
        </div>

        <button
          type="button"
          disabled={busy}
          onClick={onToggle}
          className="inline-flex items-center gap-2 rounded-full border border-[var(--border-soft)] bg-white px-4 py-2 text-sm font-medium text-[var(--brand-navy)] transition hover:bg-[var(--surface-mist)] disabled:opacity-50"
        >
          <UserRoundX className="h-4 w-4 text-amber-600" />
          {dealer.active ? "Pause sourcing" : "Re-enable"}
        </button>
      </div>
    </article>
  );
}
