"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { FileWarning, Loader2, ShieldCheck, Sparkles } from "lucide-react";
import { getApiUrl } from "@/lib/api";
import type { ClosingAuditRecord, ConversationRecord } from "@/lib/types";

type ApiErrorPayload = { detail?: string };

export default function ClosingAuditPanel({
  requestId,
  conversations,
  audits,
}: {
  requestId: number;
  conversations: ConversationRecord[];
  audits: ClosingAuditRecord[];
}) {
  const router = useRouter();
  const [conversationId, setConversationId] = useState<string>(conversations[0] ? String(conversations[0].id) : "");
  const [documentType, setDocumentType] = useState("buyers_order");
  const [expectedTotalDue, setExpectedTotalDue] = useState("");
  const [expectedMonthlyPayment, setExpectedMonthlyPayment] = useState("");
  const [expectedAprPercent, setExpectedAprPercent] = useState("");
  const [expectedTermMonths, setExpectedTermMonths] = useState("");
  const [expectedDownPayment, setExpectedDownPayment] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [selectedAudit, setSelectedAudit] = useState<ClosingAuditRecord | null>(audits[0] ?? null);
  const [isLoadingDetail, setIsLoadingDetail] = useState(false);
  const [isAcknowledging, setIsAcknowledging] = useState(false);
  const [isRequestingClarification, setIsRequestingClarification] = useState(false);
  const [detailMessage, setDetailMessage] = useState<string | null>(null);

  async function uploadClosingAudit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file) {
      setStatusMessage("Choose the closing paperwork before uploading.");
      return;
    }

    setIsSubmitting(true);
    setStatusMessage(null);

    try {
      const formData = new FormData();
      formData.set("file", file);
      formData.set("document_type", documentType);
      if (conversationId) {
        formData.set("conversation_id", conversationId);
      }
      if (expectedTotalDue.trim()) {
        formData.set("expected_total_due", expectedTotalDue.trim());
      }
      if (expectedMonthlyPayment.trim()) {
        formData.set("expected_monthly_payment", expectedMonthlyPayment.trim());
      }
      if (expectedAprPercent.trim()) {
        formData.set("expected_apr_percent", expectedAprPercent.trim());
      }
      if (expectedTermMonths.trim()) {
        formData.set("expected_term_months", expectedTermMonths.trim());
      }
      if (expectedDownPayment.trim()) {
        formData.set("expected_down_payment", expectedDownPayment.trim());
      }

      const response = await fetch(getApiUrl(`/api/vehicle-requests/${requestId}/closing-audits`), {
        method: "POST",
        body: formData,
      });
      const payload = (await response.json().catch(() => null)) as { detail?: string; summary?: string } | null;
      if (!response.ok) {
        setStatusMessage(payload?.detail ?? "Closing audit failed.");
        return;
      }

      setStatusMessage(payload?.summary ?? "Closing paperwork reviewed.");
      setFile(null);
      router.refresh();
    } catch (error) {
      console.error(error);
      setStatusMessage("Closing audit failed.");
    } finally {
      setIsSubmitting(false);
    }
  }

  async function openAudit(audit: ClosingAuditRecord) {
    setSelectedAudit(audit);
    setDetailMessage(null);
    if (typeof audit.id !== "number") {
      return;
    }
    setIsLoadingDetail(true);
    try {
      const response = await fetch(getApiUrl(`/api/closing-audits/${audit.id}`), { cache: "no-store" });
      const payload = (await response.json().catch(() => null)) as ClosingAuditRecord | { detail?: string } | null;
      if (!response.ok || !payload || isApiErrorPayload(payload)) {
        setDetailMessage((isApiErrorPayload(payload) ? payload.detail : null) ?? "Could not load this review.");
        return;
      }
      setSelectedAudit(payload);
    } catch (error) {
      console.error(error);
      setDetailMessage("Could not load this review.");
    } finally {
      setIsLoadingDetail(false);
    }
  }

  async function acknowledgeAudit() {
    if (!selectedAudit || typeof selectedAudit.id !== "number") {
      return;
    }
    setIsAcknowledging(true);
    setDetailMessage(null);
    try {
      const response = await fetch(getApiUrl(`/api/closing-audits/${selectedAudit.id}/acknowledge`), {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({}),
      });
      const payload = (await response.json().catch(() => null)) as ClosingAuditRecord | { detail?: string } | null;
      if (!response.ok || !payload || isApiErrorPayload(payload)) {
        setDetailMessage((isApiErrorPayload(payload) ? payload.detail : null) ?? "Could not acknowledge this review.");
        return;
      }
      setSelectedAudit(payload);
      setDetailMessage("Informational findings acknowledged. Approval-required items are still gated.");
      router.refresh();
    } catch (error) {
      console.error(error);
      setDetailMessage("Could not acknowledge this review.");
    } finally {
      setIsAcknowledging(false);
    }
  }

  async function requestClarification() {
    if (!selectedAudit || typeof selectedAudit.id !== "number") {
      return;
    }
    setIsRequestingClarification(true);
    setDetailMessage(null);
    try {
      const response = await fetch(getApiUrl(`/api/closing-audits/${selectedAudit.id}/request-clarification`), {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({}),
      });
      const payload = (await response.json().catch(() => null)) as
        | { status?: string; closing_audit?: ClosingAuditRecord; detail?: string }
        | null;
      if (!response.ok || !payload || payload.detail) {
        setDetailMessage(payload?.detail ?? "Could not prepare a clarification draft.");
        return;
      }
      if (payload.closing_audit) {
        setSelectedAudit(payload.closing_audit);
      }
      setDetailMessage(
        payload.status === "blocked"
          ? "Clarification was policy-blocked and kept from sending."
          : "Clarification draft prepared. No production email has been sent."
      );
      router.refresh();
    } catch (error) {
      console.error(error);
      setDetailMessage("Could not prepare a clarification draft.");
    } finally {
      setIsRequestingClarification(false);
    }
  }

  function openCloseGuide() {
    window.dispatchEvent(
      new CustomEvent("zenguide:open", {
        detail: {
          context_type: "close_readiness",
          context_id: requestId,
          selected_action: "Am I close-ready?",
        },
      }),
    );
  }

  return (
    <section className="rounded-[1.15rem] border border-[var(--border-soft)] bg-white p-4 shadow-[0_1px_2px_rgba(15,23,42,0.05)] sm:rounded-[1.35rem] sm:p-6">
      <div className="mb-5 flex flex-wrap items-center gap-3">
        <div className="rounded-xl bg-[var(--brand-teal)]/10 p-3 text-[var(--brand-teal)]">
          <FileWarning className="h-5 w-5" />
        </div>
        <div>
          <h2 className="text-xl font-semibold text-[var(--brand-navy)] sm:text-2xl">Closing shield</h2>
          <p className="text-sm text-[var(--brand-slate)]">
            Upload the buyer worksheet, purchase order, or finance paperwork before signature.
          </p>
        </div>
        <button
          type="button"
          onClick={openCloseGuide}
          className="ml-auto inline-flex min-h-10 items-center gap-2 rounded-full border border-[rgba(18,181,203,0.25)] bg-white px-4 text-sm font-semibold text-[var(--brand-navy)] transition hover:border-[var(--brand-teal)]/40 hover:bg-[var(--surface-ice-soft)]"
        >
          <Sparkles className="h-4 w-4 text-[var(--brand-teal)]" />
          Ask ZenGuide
        </button>
      </div>

      <div className="grid gap-5 xl:grid-cols-[0.95fr_1.05fr]">
        <form onSubmit={uploadClosingAudit} className="space-y-4 rounded-xl border border-[var(--border-soft)] bg-[var(--surface-faint)] p-4">
          <label className="block space-y-2">
            <span className="text-sm font-medium text-[var(--brand-navy)]">Compare against dealer thread</span>
            <select
              value={conversationId}
              onChange={(event) => setConversationId(event.target.value)}
              className={inputClassName}
            >
              <option value="">Best available request quote</option>
              {conversations.map((conversation) => (
                <option key={conversation.id} value={conversation.id}>
                  {conversation.dealer?.rooftop_name ?? `Conversation ${conversation.id}`}
                </option>
              ))}
            </select>
          </label>

          <label className="block space-y-2">
            <span className="text-sm font-medium text-[var(--brand-navy)]">Document type</span>
            <select value={documentType} onChange={(event) => setDocumentType(event.target.value)} className={inputClassName}>
              <option value="buyers_order">Buyer&apos;s order</option>
              <option value="purchase_worksheet">Purchase worksheet</option>
              <option value="retail_installment_contract">Retail installment contract</option>
              <option value="lease_worksheet">Lease worksheet</option>
              <option value="dealer_addendum">Dealer addendum</option>
              <option value="cash_due_summary">Cash due summary</option>
              <option value="final_fee_sheet">Final fee sheet</option>
              <option value="trade_payoff_summary">Trade payoff summary</option>
              <option value="other">Other</option>
            </select>
          </label>

          <div className="grid gap-3 sm:grid-cols-2">
            <InputField label="Expected total due" value={expectedTotalDue} onChange={setExpectedTotalDue} />
            <InputField label="Expected monthly payment" value={expectedMonthlyPayment} onChange={setExpectedMonthlyPayment} />
            <InputField label="Expected APR %" value={expectedAprPercent} onChange={setExpectedAprPercent} />
            <InputField label="Expected term months" value={expectedTermMonths} onChange={setExpectedTermMonths} />
          </div>
          <InputField label="Expected down payment" value={expectedDownPayment} onChange={setExpectedDownPayment} />

          <label className="block space-y-2">
            <span className="text-sm font-medium text-[var(--brand-navy)]">Closing document</span>
            <input
              type="file"
              required
              accept=".pdf,.png,.jpg,.jpeg,.webp,.txt,.html,.htm,.eml,text/plain,text/html,application/pdf,message/rfc822,image/png,image/jpeg,image/webp"
              onChange={(event) => setFile(event.target.files?.[0] ?? null)}
              className={inputClassName}
            />
            <p className="text-xs leading-6 text-[var(--brand-slate)]">
              Upload the buyer worksheet, purchase order, menu, finance sheet, or screenshot.
              {" "}PDFs need selectable text. For scanned paperwork, try a clear JPG/PNG photo instead.
            </p>
          </label>

          {statusMessage ? (
            <div className="rounded-xl border border-[var(--border-soft)] bg-white px-4 py-3 text-sm text-[var(--brand-slate)]">
              {statusMessage}
            </div>
          ) : null}

          <button
            type="submit"
            disabled={isSubmitting || !file}
            className="inline-flex w-full items-center justify-center gap-2 rounded-xl border border-[var(--brand-navy)] bg-[var(--brand-navy)] px-4 py-3 text-sm font-semibold text-white transition hover:bg-[var(--ink-deep)] disabled:opacity-50"
          >
            {isSubmitting ? <Loader2 className="h-4 w-4 animate-spin" /> : <ShieldCheck className="h-4 w-4" />}
            {isSubmitting ? "Reviewing paperwork..." : "Run closing audit"}
          </button>
        </form>

        <div className="space-y-4">
          {audits.length === 0 ? (
            <div className="rounded-xl border border-[var(--border-soft)] bg-[var(--surface-faint)] px-4 py-5 text-sm leading-7 text-[var(--brand-slate)]">
              No closing paperwork has been reviewed yet. Upload the dealer worksheet or purchase order here before any signature step.
            </div>
          ) : (
            audits.map((audit) => (
              <article key={audit.id} className="rounded-xl border border-[var(--border-soft)] bg-white p-4 shadow-[0_1px_2px_rgba(15,23,42,0.04)]">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <h3 className="text-lg font-semibold text-[var(--brand-navy)]">{audit.filename ?? "Closing review"}</h3>
                    <p className="mt-1 text-sm text-[var(--brand-slate)]">{audit.summary}</p>
                  </div>
                  <span className={audit.material_drift ? dangerBadgeClassName : safeBadgeClassName}>
                    {audit.material_drift ? "Approval required" : "No material drift"}
                  </span>
                </div>

                <div className="mt-4 grid gap-3 text-sm text-[var(--brand-slate)] sm:grid-cols-2">
                  <p>Uploaded: {formatLocalTime(audit.created_at)}</p>
                  <p>Document: {formatDocumentType(audit.document_type)}</p>
                  <p>Latest clean OTD baseline: {formatMoney(audit.latest_quote_clean_otd)}</p>
                  <p>Review ID: {audit.id}</p>
                </div>

                <button
                  type="button"
                  onClick={() => openAudit(audit)}
                  className="mt-4 inline-flex items-center justify-center rounded-xl border border-[var(--brand-navy)] px-4 py-2 text-sm font-semibold text-[var(--brand-navy)] transition hover:bg-[var(--brand-navy)] hover:text-white"
                >
                  Open review
                </button>

                <div className="mt-4 space-y-3">
                  {audit.drift_items.length > 0 ? (
                    audit.drift_items.map((item) => (
                      <div key={`${audit.id}-${item.label}`} className="rounded-xl border border-[var(--border-soft)] bg-[var(--surface-faint)] px-4 py-3">
                        <div className="flex flex-wrap items-center justify-between gap-3">
                          <p className="text-sm font-semibold text-[var(--brand-navy)]">{item.label}</p>
                          <span className={isCriticalSeverity(item.severity) ? dangerBadgeClassName : warnBadgeClassName}>
                            {item.severity}
                          </span>
                        </div>
                        <p className="mt-2 text-sm leading-7 text-[var(--brand-slate)]">{item.explanation}</p>
                        {item.requires_approval ? (
                          <p className="mt-2 text-xs font-semibold uppercase tracking-[0.14em] text-rose-700">
                            Requires explicit buyer approval. Nothing has been signed, submitted, paid, or accepted.
                          </p>
                        ) : null}
                        {(item.expected_value || item.observed_value || item.delta_value) ? (
                          <div className="mt-3 grid gap-2 text-xs uppercase tracking-[0.14em] text-[var(--brand-slate)] sm:grid-cols-3">
                            <span>Expected: {item.expected_value ?? "--"}</span>
                            <span>Observed: {item.observed_value ?? "--"}</span>
                            <span>Delta: {item.delta_value ?? "--"}</span>
                          </div>
                        ) : null}
                      </div>
                    ))
                  ) : (
                    <div className="rounded-xl border border-[var(--border-soft)] bg-[var(--surface-faint)] px-4 py-3 text-sm text-[var(--brand-slate)]">
                      {audit.recommended_action}
                    </div>
                  )}
                </div>
              </article>
            ))
          )}

          {selectedAudit ? (
            <ClosingAuditDetail
              audit={selectedAudit}
              isLoading={isLoadingDetail}
              isAcknowledging={isAcknowledging}
              isRequestingClarification={isRequestingClarification}
              detailMessage={detailMessage}
              onAcknowledge={acknowledgeAudit}
              onRequestClarification={requestClarification}
            />
          ) : null}
        </div>
      </div>
    </section>
  );
}

function isApiErrorPayload(payload: unknown): payload is ApiErrorPayload {
  return typeof payload === "object" && payload !== null && "detail" in payload;
}

function ClosingAuditDetail({
  audit,
  isLoading,
  isAcknowledging,
  isRequestingClarification,
  detailMessage,
  onAcknowledge,
  onRequestClarification,
}: {
  audit: ClosingAuditRecord;
  isLoading: boolean;
  isAcknowledging: boolean;
  isRequestingClarification: boolean;
  detailMessage: string | null;
  onAcknowledge: () => void;
  onRequestClarification: () => void;
}) {
  const hasApprovalRequired = audit.drift_items.some((item) => item.requires_approval);
  return (
    <div className="rounded-xl border border-[var(--border-soft)] bg-[var(--surface-faint)] p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.14em] text-[var(--brand-slate)]">Closing Shield review</p>
          <h3 className="mt-1 text-lg font-semibold text-[var(--brand-navy)]">Review before you sign.</h3>
          <p className="mt-1 text-sm leading-7 text-[var(--brand-slate)]">
            Nothing has been signed, submitted, paid, accepted, or sent as production email.
          </p>
        </div>
        <span className={hasApprovalRequired ? dangerBadgeClassName : audit.material_drift ? warnBadgeClassName : safeBadgeClassName}>
          {hasApprovalRequired ? "Approval required" : audit.material_drift ? "Review needed" : "Looks clear"}
        </span>
      </div>

      {isLoading ? (
        <div className="mt-4 inline-flex items-center gap-2 text-sm text-[var(--brand-slate)]">
          <Loader2 className="h-4 w-4 animate-spin" />
          Loading review...
        </div>
      ) : null}

      <div className="mt-4 grid gap-3 text-sm text-[var(--brand-slate)] sm:grid-cols-2">
        <DetailStat label="Document" value={formatDocumentType(audit.document_type)} />
        <DetailStat label="Status" value={formatDocumentType(audit.status)} />
        <DetailStat label="Confidence" value={formatPercentScore(audit.confidence_score)} />
        <DetailStat label="Expected total" value={formatMoney(audit.expected_total_otd ?? audit.latest_quote_clean_otd)} />
        <DetailStat label="Detected total" value={formatMoney(audit.detected_total_due)} />
        <DetailStat label="Clarification" value={audit.clarification_message_id ? `Draft ${audit.clarification_message_id}` : "Not requested"} />
      </div>

      {audit.drift_items.length > 0 ? (
        <div className="mt-4 space-y-3">
          {audit.drift_items.map((item) => (
            <div key={`${audit.id}-${item.id ?? item.label}`} className="rounded-xl border border-[var(--border-soft)] bg-white px-4 py-3">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <p className="text-sm font-semibold text-[var(--brand-navy)]">{item.label}</p>
                <span className={isCriticalSeverity(item.severity) ? dangerBadgeClassName : item.severity === "info" ? safeBadgeClassName : warnBadgeClassName}>
                  {item.severity}
                </span>
              </div>
              <p className="mt-2 text-sm leading-7 text-[var(--brand-slate)]">{item.explanation}</p>
              {item.evidence_text ? (
                <p className="mt-2 rounded-lg bg-[var(--surface-tint)] px-3 py-2 text-xs leading-6 text-[var(--brand-slate)]">
                  {item.evidence_text}
                </p>
              ) : null}
              <div className="mt-3 grid gap-2 text-xs uppercase tracking-[0.14em] text-[var(--brand-slate)] sm:grid-cols-3">
                <span>Expected: {item.expected_value ?? formatMoney(item.expected_amount) ?? "--"}</span>
                <span>Detected: {item.observed_value ?? formatMoney(item.detected_amount) ?? "--"}</span>
                <span>Delta: {item.delta_value ?? formatMoney(item.delta_amount) ?? "--"}</span>
              </div>
              {item.requires_approval ? (
                <p className="mt-3 text-xs font-semibold uppercase tracking-[0.14em] text-rose-700">
                  This requires explicit buyer approval. Gate: {item.approval_gate_status ?? "pending"}.
                </p>
              ) : item.acknowledged_at ? (
                <p className="mt-3 text-xs font-semibold uppercase tracking-[0.14em] text-emerald-700">Acknowledged</p>
              ) : (
                <p className="mt-3 text-xs font-semibold uppercase tracking-[0.14em] text-[var(--brand-slate)]">
                  Informational or non-blocking review item
                </p>
              )}
            </div>
          ))}
        </div>
      ) : (
        <div className="mt-4 rounded-xl border border-[var(--border-soft)] bg-white px-4 py-3 text-sm text-[var(--brand-slate)]">
          No drift items were found in this review.
        </div>
      )}

      {detailMessage ? (
        <div className="mt-4 rounded-xl border border-[var(--border-soft)] bg-white px-4 py-3 text-sm text-[var(--brand-slate)]">
          {detailMessage}
        </div>
      ) : null}

      <div className="mt-4 flex flex-wrap gap-3">
        <button
          type="button"
          disabled={!audit.acknowledgement_available || isAcknowledging}
          onClick={onAcknowledge}
          className="inline-flex items-center justify-center rounded-xl border border-[var(--border-soft)] bg-white px-4 py-2 text-sm font-semibold text-[var(--brand-navy)] transition hover:border-[var(--brand-navy)] disabled:opacity-50"
        >
          {isAcknowledging ? "Acknowledging..." : "Acknowledge non-blocking items"}
        </button>
        <button
          type="button"
          disabled={isRequestingClarification}
          onClick={onRequestClarification}
          className="inline-flex items-center justify-center rounded-xl border border-[var(--brand-navy)] bg-[var(--brand-navy)] px-4 py-2 text-sm font-semibold text-white transition hover:bg-[var(--ink-deep)] disabled:opacity-50"
        >
          {isRequestingClarification ? "Preparing draft..." : "Prepare clarification draft"}
        </button>
      </div>
      <p className="mt-3 text-xs leading-6 text-[var(--brand-slate)]">
        Ask the dealer to clarify this in writing. This creates a policy-checked draft only.
      </p>
    </div>
  );
}

function DetailStat({ label, value }: { label: string; value: string | null | undefined }) {
  return (
    <div className="rounded-lg border border-[var(--border-soft)] bg-white px-3 py-2">
      <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[var(--brand-slate)]">{label}</p>
      <p className="mt-1 text-sm font-semibold text-[var(--brand-navy)]">{value ?? "--"}</p>
    </div>
  );
}

function InputField({
  label,
  value,
  onChange,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
}) {
  return (
    <label className="block space-y-2">
      <span className="text-sm font-medium text-[var(--brand-navy)]">{label}</span>
      <input value={value} onChange={(event) => onChange(event.target.value)} className={inputClassName} />
    </label>
  );
}

function formatMoney(value: number | null | undefined) {
  if (value === null || value === undefined) {
    return "--";
  }
  return `$${value.toLocaleString()}`;
}

function formatPercentScore(value: number | null | undefined) {
  if (value === null || value === undefined) {
    return "--";
  }
  return `${Math.round(value * 100)}%`;
}

function formatLocalTime(value: string | null) {
  if (!value) {
    return "Unknown time";
  }
  try {
    return new Intl.DateTimeFormat(undefined, {
      dateStyle: "medium",
      timeStyle: "short",
    }).format(new Date(value));
  } catch {
    return value;
  }
}

function formatDocumentType(value: string | null | undefined) {
  if (!value) {
    return "Closing paperwork";
  }
  return value
    .split("_")
    .filter(Boolean)
    .map((part) => part[0]?.toUpperCase() + part.slice(1))
    .join(" ");
}

function isCriticalSeverity(value: string | null | undefined) {
  const normalized = (value ?? "").toLowerCase();
  return normalized === "block" || normalized === "critical";
}

const inputClassName =
  "w-full rounded-xl border border-[var(--border-soft)] bg-white px-4 py-3 text-[var(--brand-navy)] transition file:mr-3 file:rounded-full file:border-0 file:bg-[var(--brand-teal)]/15 file:px-3 file:py-1.5 file:text-sm file:font-medium file:text-[var(--brand-navy)] focus:border-[rgba(18,181,203,0.65)] focus:outline-none focus:ring-4 focus:ring-[rgba(18,181,203,0.12)]";

const safeBadgeClassName =
  "inline-flex rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1 text-[11px] font-medium uppercase tracking-[0.14em] text-emerald-700";
const warnBadgeClassName =
  "inline-flex rounded-full border border-amber-200 bg-amber-50 px-3 py-1 text-[11px] font-medium uppercase tracking-[0.14em] text-amber-800";
const dangerBadgeClassName =
  "inline-flex rounded-full border border-rose-200 bg-rose-50 px-3 py-1 text-[11px] font-medium uppercase tracking-[0.14em] text-rose-700";
