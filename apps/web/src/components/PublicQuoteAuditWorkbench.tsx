"use client";

import type { ReactNode } from "react";
import { useState } from "react";
import { AlertTriangle, CheckCircle2, Copy, FileUp, Loader2, ShieldAlert } from "lucide-react";
import { getPublicApiUrl } from "@/lib/api";
import type { PublicQuoteAuditResponse } from "@/lib/types";

export default function PublicQuoteAuditWorkbench() {
  const [rawText, setRawText] = useState("");
  const [vehicleHint, setVehicleHint] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [audit, setAudit] = useState<PublicQuoteAuditResponse | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [copyState, setCopyState] = useState<"idle" | "copied">("idle");

  async function submitAudit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setIsSubmitting(true);
    setErrorMessage(null);
    setAudit(null);

    try {
      const formData = new FormData();
      if (rawText.trim()) {
        formData.set("raw_text", rawText.trim());
      }
      if (vehicleHint.trim()) {
        formData.set("vehicle_hint", vehicleHint.trim());
      }
      if (file) {
        formData.set("file", file);
      }

      const response = await fetch(getPublicApiUrl("/api/public/quote-audit"), {
        method: "POST",
        body: formData,
      });
      const payload = (await response.json().catch(() => null)) as PublicQuoteAuditResponse | { detail?: string } | null;
      if (!response.ok) {
        setErrorMessage((payload as { detail?: string } | null)?.detail ?? "Quote audit failed.");
        return;
      }
      setAudit(payload as PublicQuoteAuditResponse);
    } catch (error) {
      console.error(error);
      setErrorMessage("Quote audit failed.");
    } finally {
      setIsSubmitting(false);
    }
  }

  async function copyReply() {
    if (!audit) {
      return;
    }
    const replyText = `Subject: ${audit.copyable_reply_subject}\n\n${audit.copyable_reply_body}`;
    await navigator.clipboard.writeText(replyText);
    setCopyState("copied");
    window.setTimeout(() => setCopyState("idle"), 1500);
  }

  return (
    <div className="grid gap-6 lg:grid-cols-[0.92fr_1.08fr]">
      <form
        onSubmit={submitAudit}
        className="rounded-[1.8rem] border border-[var(--border-soft)] bg-white p-6 shadow-[0_28px_80px_rgba(15,23,42,0.08)]"
      >
        <div className="flex items-start gap-3">
          <div className="rounded-2xl bg-[rgba(18,181,203,0.12)] p-3 text-[var(--brand-teal)]">
            <FileUp className="h-5 w-5" />
          </div>
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.22em] text-[var(--brand-teal)]">
              Free quote audit
            </p>
            <h2 className="mt-2 text-2xl font-semibold text-[var(--brand-navy)]">
              Upload the dealer quote or paste the message.
            </h2>
            <p className="mt-3 text-sm leading-7 text-[var(--brand-slate)]">
              OTDZEN will normalize the pricing, strip suspicious add-ons out of the clean OTD,
              and tell you exactly what to push back on before you sign or visit the store.
            </p>
          </div>
        </div>

        <div className="mt-6 space-y-4">
          <label className="block space-y-2">
            <span className="text-sm font-medium text-[var(--brand-navy)]">Vehicle hint (optional)</span>
            <input
              value={vehicleHint}
              onChange={(event) => setVehicleHint(event.target.value)}
              placeholder="Example: 2026 Lexus LX 600 Luxury"
              className={inputClassName}
            />
          </label>

          <label className="block space-y-2">
            <span className="text-sm font-medium text-[var(--brand-navy)]">Paste the quote text</span>
            <textarea
              value={rawText}
              onChange={(event) => setRawText(event.target.value)}
              placeholder="Paste the dealer email, text, or quote body here."
              rows={11}
              className={`${inputClassName} min-h-[15rem] resize-y`}
            />
          </label>

          <label className="block space-y-2">
            <span className="text-sm font-medium text-[var(--brand-navy)]">Or upload a file</span>
            <input
              type="file"
              accept=".pdf,.png,.jpg,.jpeg,.webp,.txt,.eml,.html,.htm,text/plain,text/html,application/pdf,message/rfc822,image/png,image/jpeg,image/webp"
              onChange={(event) => setFile(event.target.files?.[0] ?? null)}
              className={inputClassName}
            />
            <p className="text-xs leading-6 text-[var(--brand-slate)]">
              PDFs, screenshots, forwarded emails, HTML pages, and text files are supported.
            </p>
          </label>
        </div>

        {errorMessage ? (
          <div className="mt-4 rounded-[1.3rem] border border-[rgba(220,38,38,0.16)] bg-[rgba(239,68,68,0.08)] px-4 py-3 text-sm text-[#991b1b]">
            {errorMessage}
          </div>
        ) : null}

        <button
          type="submit"
          disabled={isSubmitting || (!rawText.trim() && !file)}
          className="mt-6 inline-flex w-full items-center justify-center gap-2 rounded-[1.2rem] bg-[var(--brand-navy)] px-5 py-3 text-sm font-semibold text-white transition hover:bg-[#102d63] disabled:cursor-not-allowed disabled:opacity-55"
        >
          {isSubmitting ? <Loader2 className="h-4 w-4 animate-spin" /> : <ShieldAlert className="h-4 w-4" />}
          {isSubmitting ? "Auditing quote..." : "Audit this quote"}
        </button>
      </form>

      <section className="rounded-[1.8rem] border border-[var(--border-soft)] bg-[linear-gradient(180deg,rgba(255,255,255,0.97),rgba(239,250,251,0.97))] p-6 shadow-[0_24px_60px_rgba(15,23,42,0.06)]">
        {audit ? (
          <div className="space-y-6">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <p className="text-xs font-semibold uppercase tracking-[0.22em] text-[var(--brand-teal)]">
                  Audit result
                </p>
                <h2 className="mt-2 text-3xl font-semibold text-[var(--brand-navy)]">
                  {audit.vehicle_hint ?? "Dealer quote review"}
                </h2>
                <p className="mt-3 max-w-2xl text-sm leading-7 text-[var(--brand-slate)]">
                  {audit.summary} {audit.next_step_recommendation}
                </p>
              </div>
              <div className={verdictBadgeClassName(audit.verdict)}>
                {audit.verdict === "clean_enough" ? <CheckCircle2 className="h-4 w-4" /> : <AlertTriangle className="h-4 w-4" />}
                {formatVerdictLabel(audit.verdict)}
              </div>
            </div>

            <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
              <MetricCard label="Quoted OTD" value={formatMoney(audit.totals.quoted_otd)} />
              <MetricCard label="Clean OTD" value={formatMoney(audit.totals.clean_otd)} />
              <MetricCard label="Suspicious fees" value={formatMoney(audit.totals.suspicious_fees_total)} />
              <MetricCard label="Parse confidence" value={`${Math.round(audit.parse_confidence * 100)}%`} detail={audit.confidence_label} />
            </div>

            <div className="grid gap-4 lg:grid-cols-[1.02fr_0.98fr]">
              <Panel title="Fee stack">
                <DetailRow label="Vehicle price" value={formatMoney(audit.totals.vehicle_price)} />
                <DetailRow label="Doc fee" value={formatMoney(audit.totals.doc_fee)} />
                <DetailRow label="Tax" value={formatMoney(audit.totals.tax)} />
                <DetailRow label="Registration" value={formatMoney(audit.totals.registration)} />
                <DetailRow label="Dealer add-ons" value={formatMoney(audit.totals.dealer_addons_total)} />
                <DetailRow label="Other fees" value={formatMoney(audit.totals.other_fees_total)} />
                <DetailRow label="Discounts" value={formatMoney(audit.totals.dealer_discount)} />
                <DetailRow label="Incentives" value={formatMoney(audit.totals.manufacturer_incentives)} />
              </Panel>

              <Panel title="What to challenge">
                {audit.red_flags.length > 0 ? (
                  <ul className="space-y-2 text-sm leading-7 text-[var(--brand-slate)]">
                    {audit.red_flags.map((flag) => (
                      <li key={flag} className="rounded-[1rem] bg-white/70 px-3 py-2">
                        {flag}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-sm leading-7 text-[var(--brand-slate)]">
                    No obvious dealer-controlled fee trap was detected in this quote.
                  </p>
                )}
              </Panel>
            </div>

            <div className="grid gap-4 lg:grid-cols-[0.96fr_1.04fr]">
              <Panel title="Still missing">
                {audit.missing_items.length > 0 ? (
                  <ul className="space-y-2 text-sm leading-7 text-[var(--brand-slate)]">
                    {audit.missing_items.map((item) => (
                      <li key={item} className="rounded-[1rem] bg-white/70 px-3 py-2">
                        {item}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-sm leading-7 text-[var(--brand-slate)]">
                    The quote included the core fields needed for comparison.
                  </p>
                )}
              </Panel>

              <Panel title="Copyable reply">
                <div className="rounded-[1rem] bg-white/75 px-4 py-4">
                  <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-slate)]">
                    {audit.copyable_reply_subject}
                  </p>
                  <p className="mt-3 text-sm leading-7 text-[var(--brand-slate)]">{audit.copyable_reply_body}</p>
                </div>
                <button
                  type="button"
                  onClick={copyReply}
                  className="mt-3 inline-flex items-center gap-2 rounded-full border border-[var(--border-soft)] bg-white px-4 py-2 text-sm font-medium text-[var(--brand-navy)] transition hover:border-[var(--brand-teal)] hover:text-[var(--brand-teal)]"
                >
                  <Copy className="h-4 w-4" />
                  {copyState === "copied" ? "Copied" : "Copy reply"}
                </button>
              </Panel>
            </div>

            {audit.extracted_text_preview ? (
              <details className="rounded-[1.3rem] border border-[var(--border-soft)] bg-white/65 p-4">
                <summary className="cursor-pointer text-sm font-semibold text-[var(--brand-navy)]">
                  Review extracted text
                </summary>
                <pre className="mt-4 whitespace-pre-wrap text-sm leading-7 text-[var(--brand-slate)]">
                  {audit.extracted_text_preview}
                </pre>
              </details>
            ) : null}
          </div>
        ) : (
          <div className="flex h-full min-h-[24rem] flex-col justify-center rounded-[1.4rem] border border-dashed border-[var(--border-soft)] bg-white/65 px-6 py-8 text-center">
            <p className="text-xs font-semibold uppercase tracking-[0.22em] text-[var(--brand-teal)]">
              What you get
            </p>
            <h2 className="mt-3 text-3xl font-semibold text-[var(--brand-navy)]">
              Clean OTD math before you create an account.
            </h2>
            <div className="mt-6 grid gap-3 text-left sm:grid-cols-3">
              <EmptyStateCard
                title="Real clean OTD"
                body="See the dealer's quoted total next to the cleaner total after suspicious add-ons are stripped out."
              />
              <EmptyStateCard
                title="Flags that matter"
                body="Doc-fee spikes, forced products, finance-only conditions, and missing pricing lines are surfaced explicitly."
              />
              <EmptyStateCard
                title="A next message"
                body="Leave with a short written reply you can send back to the dealer immediately."
              />
            </div>
          </div>
        )}
      </section>
    </div>
  );
}

function MetricCard({
  label,
  value,
  detail,
}: {
  label: string;
  value: string;
  detail?: string;
}) {
  return (
    <div className="rounded-[1.25rem] border border-[var(--border-soft)] bg-white px-4 py-4">
      <p className="text-[0.72rem] font-semibold uppercase tracking-[0.18em] text-[var(--brand-slate)]">
        {label}
      </p>
      <p className="mt-3 text-2xl font-semibold text-[var(--brand-navy)]">{value}</p>
      {detail ? <p className="mt-2 text-xs uppercase tracking-[0.16em] text-[var(--brand-slate)]">{detail}</p> : null}
    </div>
  );
}

function Panel({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="rounded-[1.3rem] border border-[var(--border-soft)] bg-[rgba(255,255,255,0.72)] p-4">
      <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-slate)]">{title}</p>
      <div className="mt-4">{children}</div>
    </section>
  );
}

function DetailRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-center justify-between gap-4 border-b border-[rgba(148,163,184,0.18)] py-2 text-sm last:border-b-0">
      <span className="text-[var(--brand-slate)]">{label}</span>
      <span className="font-medium text-[var(--brand-navy)]">{value}</span>
    </div>
  );
}

function EmptyStateCard({ title, body }: { title: string; body: string }) {
  return (
    <div className="rounded-[1.2rem] border border-[var(--border-soft)] bg-white px-4 py-4">
      <p className="text-sm font-semibold text-[var(--brand-navy)]">{title}</p>
      <p className="mt-2 text-sm leading-7 text-[var(--brand-slate)]">{body}</p>
    </div>
  );
}

function formatVerdictLabel(verdict: string) {
  if (verdict === "clean_enough") {
    return "Comparable";
  }
  if (verdict === "flagged") {
    return "Needs pushback";
  }
  return "Needs clarification";
}

function verdictBadgeClassName(verdict: string) {
  const base = "inline-flex items-center gap-2 rounded-full border px-4 py-2 text-sm font-semibold";
  if (verdict === "clean_enough") {
    return `${base} border-emerald-200 bg-emerald-50 text-emerald-700`;
  }
  if (verdict === "flagged") {
    return `${base} border-amber-200 bg-amber-50 text-amber-700`;
  }
  return `${base} border-rose-200 bg-rose-50 text-rose-700`;
}

function formatMoney(value: number | null | undefined) {
  if (value === null || value === undefined) {
    return "--";
  }
  return `$${value.toLocaleString()}`;
}

const inputClassName =
  "w-full rounded-[1.15rem] border border-[var(--border-soft)] bg-[var(--surface-ice)] px-4 py-3 text-[var(--brand-navy)] transition file:mr-3 file:rounded-full file:border-0 file:bg-[rgba(18,181,203,0.12)] file:px-3 file:py-1.5 file:text-sm file:font-medium file:text-[var(--brand-navy)] focus:border-[rgba(18,181,203,0.4)] focus:outline-none focus:ring-2 focus:ring-[rgba(18,181,203,0.14)]";
