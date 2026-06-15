"use client";

import type { ReactNode } from "react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import {
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Copy,
  FileUp,
  Loader2,
  ShieldAlert,
} from "lucide-react";
import { quoteAuditCopy } from "@/content/marketingCopy";
import { getPublicApiUrl } from "@/lib/api";
import { growthEvents, trackGrowthEvent } from "@/lib/growth-events";
import type { PublicAuditLineItem, PublicQuoteAuditResponse } from "@/lib/types";

async function fetchPublicAudit(sessionId: string) {
  const response = await fetch(getPublicApiUrl(`/api/public/quote-audit/${encodeURIComponent(sessionId)}`), {
    method: "GET",
    cache: "no-store",
  });
  const payload = (await response.json().catch(() => null)) as PublicQuoteAuditResponse | { detail?: string } | null;
  if (!response.ok) {
    throw new Error((payload as { detail?: string } | null)?.detail ?? "Saved audit could not be loaded.");
  }
  return payload as PublicQuoteAuditResponse;
}

export default function PublicQuoteAuditWorkbench() {
  const router = useRouter();
  const searchParams = useSearchParams();
  const savedAuditSessionId = searchParams.get("session");
  const [rawText, setRawText] = useState("");
  const [vehicleHint, setVehicleHint] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [audit, setAudit] = useState<PublicQuoteAuditResponse | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [copyState, setCopyState] = useState<"idle" | "copied">("idle");
  const [copyLinkState, setCopyLinkState] = useState<"idle" | "copied">("idle");
  const [isLoadingSavedAudit, setIsLoadingSavedAudit] = useState(false);
  const loadedSessionIdRef = useRef<string | null>(null);

  useEffect(() => {
    trackGrowthEvent(growthEvents.QUOTE_AUDIT_VIEW, {
      source_page: "audit",
    });
  }, []);

  useEffect(() => {
    let cancelled = false;

    if (!savedAuditSessionId || loadedSessionIdRef.current === savedAuditSessionId) {
      return () => {
        cancelled = true;
      };
    }

    loadedSessionIdRef.current = savedAuditSessionId;

    const loadSavedAudit = async () => {
      setIsLoadingSavedAudit(true);
      setErrorMessage(null);
      try {
        const payload = await fetchPublicAudit(savedAuditSessionId);
        if (!cancelled) {
          setAudit(payload);
        }
      } catch (error) {
        console.error(error);
        if (!cancelled) {
          setAudit(null);
          setErrorMessage(error instanceof Error ? error.message : "Saved audit could not be loaded.");
        }
      } finally {
        if (!cancelled) {
          setIsLoadingSavedAudit(false);
        }
      }
    };

    void loadSavedAudit();
    return () => {
      cancelled = true;
    };
  }, [savedAuditSessionId]);

  async function submitAudit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const inputType = getAuditInputType(rawText, file);
    const fileType = getSafeFileType(file);
    trackGrowthEvent(growthEvents.QUOTE_UPLOAD_START, {
      source_page: "audit",
      input_type: inputType,
      file_type: fileType,
    });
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
        trackGrowthEvent(growthEvents.QUOTE_PARSE_FAILED, {
          source_page: "audit",
          input_type: inputType,
          file_type: fileType,
        });
        void payload;
        setErrorMessage(quoteAuditCopy.parseFailure);
        return;
      }
      const resolvedAudit = payload as PublicQuoteAuditResponse;
      setAudit(resolvedAudit);
      trackGrowthEvent(growthEvents.QUOTE_UPLOAD_SUCCESS, {
        source_page: "audit",
        input_type: inputType,
        file_type: fileType,
      });
      trackGrowthEvent(growthEvents.QUOTE_PARSE_COMPLETED, {
        source_page: "audit",
        input_type: inputType,
        file_type: fileType,
        confidence_bucket: resolvedAudit.confidence.tier,
        missing_lines_count: resolvedAudit.missing_lines.length,
      });
      if (resolvedAudit.clean_otd !== null) {
        trackGrowthEvent(growthEvents.CLEAN_OTD_VIEWED, {
          source_page: "audit",
          confidence_bucket: resolvedAudit.confidence.tier,
          missing_lines_count: resolvedAudit.missing_lines.length,
        });
      }
      if (resolvedAudit.audit_session_id) {
        loadedSessionIdRef.current = resolvedAudit.audit_session_id;
        const nextSearchParams = new URLSearchParams(searchParams.toString());
        nextSearchParams.set("session", resolvedAudit.audit_session_id);
        router.replace(`/audit?${nextSearchParams.toString()}`, { scroll: false });
      }
    } catch (error) {
      console.error(error);
      trackGrowthEvent(growthEvents.QUOTE_PARSE_FAILED, {
        source_page: "audit",
        input_type: inputType,
        file_type: fileType,
      });
      setErrorMessage(quoteAuditCopy.parseFailure);
    } finally {
      setIsSubmitting(false);
    }
  }

  async function copyReply() {
    if (!audit) {
      return;
    }
    const replyText = [audit.recommended_reply.subject ? `Subject: ${audit.recommended_reply.subject}` : null, audit.recommended_reply.body]
      .filter(Boolean)
      .join("\n\n");
    try {
      await navigator.clipboard.writeText(replyText);
    } catch {
      return;
    }
    setCopyState("copied");
    window.setTimeout(() => setCopyState("idle"), 1500);
  }

  async function copyAuditLink() {
    if (!audit?.audit_session_id) {
      return;
    }
    const url = new URL(window.location.href);
    url.searchParams.set("session", audit.audit_session_id);
    await navigator.clipboard.writeText(url.toString());
    setCopyLinkState("copied");
    window.setTimeout(() => setCopyLinkState("idle"), 1500);
  }

  const incentiveTotal = sumLineAmounts(audit?.incentives ?? []);
  const addOnTotal = sumLineAmounts(audit?.add_ons ?? []);
  const workspaceImportPath = audit?.import_path ?? "/app/requests/new";
  const createWorkspaceHref = `/auth?mode=create&next=${encodeURIComponent(workspaceImportPath)}`;

  return (
    <div className="grid gap-6 xl:grid-cols-[0.9fr_1.1fr]">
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
              OTDZEN will normalize the economics, flag dealer-controlled padding, and tell you what
              still needs to be answered before the quote is safe to compare.
            </p>
            <div className="mt-3 grid gap-1 text-xs leading-6 text-[var(--brand-slate)]">
              <p>{quoteAuditCopy.acceptedFormats}</p>
              <p>{quoteAuditCopy.noAccount}</p>
            </div>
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
              {quoteAuditCopy.acceptedFormats}
            </p>
          </label>
          <div className="rounded-[1.2rem] border border-[var(--border-soft)] bg-[var(--surface-ice)] px-4 py-3 text-xs leading-6 text-[var(--brand-slate)]">
            {quoteAuditCopy.privacyNote}
          </div>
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
          {isSubmitting ? quoteAuditCopy.loadingState : "Audit this quote"}
        </button>

        <div className="mt-6 grid gap-3 text-left sm:grid-cols-3">
          <EmptyStateCard
            title="Real clean OTD"
            body="See the dealer number next to the cleaner number only when the math is actually grounded."
          />
          <EmptyStateCard
            title="Flags that matter"
            body="Doc-fee spikes, forced products, finance-only conditions, and missing lines are called out explicitly."
          />
          <EmptyStateCard
            title="Import if it matters"
            body="Bring the audit into the buyer workspace only after the quote is worth chasing."
          />
        </div>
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
                <p className="mt-2 text-sm font-medium text-[var(--brand-slate)]">
                  {audit.dealer_name ?? "Dealer name not resolved"} • {formatSourceType(audit.source_type)}
                </p>
                <p className="mt-3 max-w-2xl text-sm leading-7 text-[var(--brand-slate)]">
                  {audit.summary} {audit.next_step_recommendation}
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                <div className={confidenceBadgeClassName(audit.confidence.tier)}>
                  Confidence {Math.round(audit.confidence.score * 100)}%
                </div>
                <div className={verdictBadgeClassName(audit.verdict)}>
                  {audit.verdict === "clean_enough" ? <CheckCircle2 className="h-4 w-4" /> : <AlertTriangle className="h-4 w-4" />}
                  {formatVerdictLabel(audit.verdict)}
                </div>
              </div>
            </div>

            {audit.clarification ? (
              <Panel title="Clarification before trusting the total" tone="warning">
                <p className="text-lg font-semibold text-[var(--brand-navy)]">{audit.clarification.question}</p>
                <p className="mt-3 text-sm leading-7 text-[var(--brand-slate)]">
                  {audit.clarification.why_it_matters}
                </p>
                <div className="mt-4 flex flex-wrap gap-2">
                  {audit.clarification.fields_blocked.map((field) => (
                    <span
                      key={field}
                      className="rounded-full border border-[rgba(245,158,11,0.22)] bg-[rgba(245,158,11,0.12)] px-3 py-1 text-xs font-semibold uppercase tracking-[0.14em] text-[#b45309]"
                    >
                      Blocks {field}
                    </span>
                  ))}
                </div>
              </Panel>
            ) : null}

            <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
              <MetricCard
                label="Quoted OTD"
                value={formatMoney(audit.quoted_otd)}
                detail={audit.quoted_otd === null ? "No grounded total yet" : "Dealer-stated or evidence-backed total"}
              />
              <MetricCard
                label="Clean OTD"
                value={formatMoney(audit.clean_otd)}
                detail={audit.clean_otd === null ? "Held until clarification" : "Suspicious padding removed"}
              />
              <MetricCard
                label="Delta from clean"
                value={formatMoney(audit.delta_from_clean)}
                detail={audit.delta_from_clean === null ? "Need one more answer first" : "Dealer-controlled spread"}
              />
              <MetricCard
                label="Parse confidence"
                value={`${Math.round(audit.confidence.score * 100)}%`}
                detail={audit.confidence.tier}
              />
            </div>

            <div className="grid gap-4 lg:grid-cols-[1.02fr_0.98fr]">
              <Panel title="Normalized economics">
                <DetailRow label="Sale price" value={formatMoney(audit.sale_price)} />
                <DetailRow label="Incentives" value={formatMoney(incentiveTotal)} />
                <DetailRow label="Doc fee" value={formatMoney(audit.totals.doc_fee)} />
                <DetailRow label="Tax" value={formatMoney(audit.taxes?.amount ?? audit.totals.tax)} />
                <DetailRow label="Registration" value={formatMoney(audit.registration?.amount ?? audit.totals.registration)} />
                <DetailRow label="Add-ons" value={formatMoney(addOnTotal)} />
                <DetailRow label="Other fees" value={formatMoney(audit.totals.other_fees_total)} />
              </Panel>

              <Panel title="Flags and missing lines">
                {audit.suspicious_flags.length > 0 ? (
                  <ul className="space-y-3">
                    {audit.suspicious_flags.map((flag) => (
                      <li key={`${flag.code}-${flag.title}`} className="rounded-[1rem] bg-white/70 px-3 py-3">
                        <p className="text-sm font-semibold text-[var(--brand-navy)]">{flag.title}</p>
                        <p className="mt-1 text-sm leading-7 text-[var(--brand-slate)]">{flag.explanation}</p>
                        {flag.amount !== null ? (
                          <p className="mt-2 text-xs font-semibold uppercase tracking-[0.16em] text-[var(--brand-slate)]">
                            Amount {formatMoney(flag.amount)}
                          </p>
                        ) : null}
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-sm leading-7 text-[var(--brand-slate)]">
                    No obvious dealer-controlled fee trap was detected in this quote.
                  </p>
                )}
                {audit.missing_lines.length > 0 ? (
                  <div className="mt-4 space-y-2">
                    {audit.missing_lines.map((item) => (
                      <div key={item.field} className="rounded-[1rem] border border-[var(--border-soft)] bg-white/70 px-3 py-3">
                        <p className="text-sm font-semibold text-[var(--brand-navy)]">{item.field}</p>
                        <p className="mt-1 text-sm leading-7 text-[var(--brand-slate)]">{item.detail}</p>
                      </div>
                    ))}
                  </div>
                ) : null}
              </Panel>
            </div>

            <div className="grid gap-4 lg:grid-cols-[0.98fr_1.02fr]">
              <Panel title="Evidence trail">
                {audit.evidence.length > 0 ? (
                  <ul className="space-y-2 text-sm leading-7 text-[var(--brand-slate)]">
                    {audit.evidence.map((item) => (
                      <li key={item.id} className="rounded-[1rem] bg-white/70 px-3 py-3">
                        <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--brand-teal)]">
                          {humanizeField(item.field)}
                        </p>
                        <p className="mt-2 whitespace-pre-wrap">{item.snippet}</p>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="text-sm leading-7 text-[var(--brand-slate)]">
                    This audit did not recover any quote lines worth trusting yet.
                  </p>
                )}
              </Panel>

              <Panel title="Recommended reply">
                <div className="rounded-[1rem] bg-white/75 px-4 py-4">
                  {audit.recommended_reply.subject ? (
                    <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-slate)]">
                      {audit.recommended_reply.subject}
                    </p>
                  ) : null}
                  <p className="mt-3 text-sm leading-7 text-[var(--brand-slate)]">{audit.recommended_reply.body}</p>
                </div>
                <div className="mt-3 flex flex-wrap gap-3">
                  <button
                    type="button"
                    onClick={copyReply}
                    className="inline-flex items-center gap-2 rounded-full border border-[var(--border-soft)] bg-white px-4 py-2 text-sm font-medium text-[var(--brand-navy)] transition hover:border-[var(--brand-teal)] hover:text-[var(--brand-teal)]"
                  >
                    <Copy className="h-4 w-4" />
                    {copyState === "copied" ? "Copied" : "Copy reply"}
                  </button>
                  {audit.audit_session_id ? (
                    <button
                      type="button"
                      onClick={copyAuditLink}
                      className="inline-flex items-center gap-2 rounded-full border border-[var(--border-soft)] bg-white px-4 py-2 text-sm font-medium text-[var(--brand-navy)] transition hover:border-[var(--brand-teal)] hover:text-[var(--brand-teal)]"
                    >
                      <Copy className="h-4 w-4" />
                      {copyLinkState === "copied" ? "Link copied" : "Copy audit link"}
                    </button>
                  ) : null}
                </div>
                {audit.assumptions.length > 0 ? (
                  <div className="mt-4 rounded-[1rem] border border-[var(--border-soft)] bg-white/70 px-4 py-4">
                    <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-slate)]">
                      Assumptions
                    </p>
                    <ul className="mt-3 space-y-2 text-sm leading-7 text-[var(--brand-slate)]">
                      {audit.assumptions.map((assumption) => (
                        <li key={assumption}>{assumption}</li>
                      ))}
                    </ul>
                  </div>
                ) : null}
              </Panel>
            </div>

            <div className="grid gap-4 lg:grid-cols-[0.95fr_1.05fr]">
              <Panel title="Create buyer workspace from this audit">
                <p className="text-sm leading-7 text-[var(--brand-slate)]">
                  {quoteAuditCopy.resultBridge} OTDZEN carries over the safe economics, flags,
                  clarification state, and evidence trail. Nothing has been sent to a dealer yet.
                </p>
                <div className="mt-4 grid gap-2 text-sm leading-7 text-[var(--brand-slate)] sm:grid-cols-2">
                  <div className="rounded-[1rem] border border-[var(--border-soft)] bg-white/70 px-3 py-3">
                    <p className="font-semibold text-[var(--brand-navy)]">Track this quote</p>
                    <p>Compare it against other dealers from a saved request.</p>
                  </div>
                  <div className="rounded-[1rem] border border-[var(--border-soft)] bg-white/70 px-3 py-3">
                    <p className="font-semibold text-[var(--brand-navy)]">Start Autopilot when ready</p>
                    <p>Autopilot starts from the saved workspace after buyer approval gates stay visible.</p>
                  </div>
                </div>
                <ul className="mt-4 grid gap-2 text-sm leading-6 text-[var(--brand-slate)] sm:grid-cols-3">
                  <li>No subscription required.</li>
                  <li>No dealer kickbacks.</li>
                  <li>Buyer approval stays in OTDZEN.</li>
                </ul>
                <div className="mt-4 flex flex-wrap gap-3">
                  <Link
                    href={createWorkspaceHref}
                    className="inline-flex items-center gap-2 rounded-full bg-[var(--brand-navy)] px-4 py-2 text-sm font-semibold text-white transition hover:bg-[#102d63]"
                  >
                    Create workspace from this audit
                    <ArrowRight className="h-4 w-4" />
                  </Link>
                  {audit.audit_session_id ? (
                    <button
                      type="button"
                      onClick={copyAuditLink}
                      className="inline-flex items-center gap-2 rounded-full border border-[var(--border-soft)] bg-white px-4 py-2 text-sm font-medium text-[var(--brand-navy)] transition hover:border-[var(--brand-teal)] hover:text-[var(--brand-teal)]"
                    >
                      <Copy className="h-4 w-4" />
                      {copyLinkState === "copied" ? "Audit link copied" : "Copy audit link"}
                    </button>
                  ) : null}
                  <button
                    type="button"
                    onClick={() => {
                      setAudit(null);
                      setRawText("");
                      setFile(null);
                      router.replace("/audit", { scroll: false });
                    }}
                    className="inline-flex items-center gap-2 rounded-full border border-[var(--border-soft)] bg-white px-4 py-2 text-sm font-medium text-[var(--brand-navy)] transition hover:border-[var(--brand-teal)] hover:text-[var(--brand-teal)]"
                  >
                    Compare another quote
                  </button>
                  <Link
                    href="/trust"
                    className="inline-flex items-center gap-2 rounded-full border border-[var(--border-soft)] bg-white px-4 py-2 text-sm font-medium text-[var(--brand-navy)] transition hover:border-[var(--brand-teal)] hover:text-[var(--brand-teal)]"
                  >
                    Read trust center
                  </Link>
                </div>
              </Panel>

              {audit.extracted_text_preview ? (
                <details className="rounded-[1.3rem] border border-[var(--border-soft)] bg-white/65 p-4">
                  <summary className="cursor-pointer text-sm font-semibold text-[var(--brand-navy)]">
                    Review extracted text
                  </summary>
                  <pre className="mt-4 whitespace-pre-wrap text-sm leading-7 text-[var(--brand-slate)]">
                    {audit.extracted_text_preview}
                  </pre>
                </details>
              ) : (
                <Panel title="Why confidence landed here">
                  <ul className="space-y-2 text-sm leading-7 text-[var(--brand-slate)]">
                    {audit.confidence.reasons.map((reason) => (
                      <li key={reason}>{reason}</li>
                    ))}
                  </ul>
                </Panel>
              )}
            </div>
          </div>
        ) : (
          <div className="flex h-full min-h-[24rem] flex-col justify-center rounded-[1.4rem] border border-dashed border-[var(--border-soft)] bg-white/65 px-6 py-8 text-center">
            {isLoadingSavedAudit ? (
              <>
                <Loader2 className="mx-auto h-6 w-6 animate-spin text-[var(--brand-teal)]" />
                <p className="mt-4 text-xs font-semibold uppercase tracking-[0.22em] text-[var(--brand-teal)]">
                  Restoring saved audit
                </p>
                <p className="mt-3 text-sm leading-7 text-[var(--brand-slate)]">
                  Reloading the saved quote teardown from the shareable audit link.
                </p>
              </>
            ) : (
              <>
                <p className="text-xs font-semibold uppercase tracking-[0.22em] text-[var(--brand-teal)]">
                  What you get
                </p>
                <h2 className="mt-3 text-3xl font-semibold text-[var(--brand-navy)]">
                  Clean OTD math before you create an account.
                </h2>
                <div className="mt-6 grid gap-3 text-left sm:grid-cols-3">
                  <EmptyStateCard
                    title="Evidence-backed totals"
                    body="Every surfaced number should map back to a real quote line instead of a hand-wavy summary."
                  />
                  <EmptyStateCard
                    title="Targeted clarification"
                    body="If the quote is too incomplete to trust, the audit asks the one question that unblocks the economics."
                  />
                  <EmptyStateCard
                    title="Safe next message"
                    body="Leave with a calm written reply that pushes back on the real problem instead of bluffing the dealer."
                  />
                </div>
              </>
            )}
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

function Panel({
  title,
  children,
  tone = "default",
}: {
  title: string;
  children: ReactNode;
  tone?: "default" | "warning";
}) {
  return (
    <section
      className={`rounded-[1.3rem] border p-4 ${
        tone === "warning"
          ? "border-[rgba(245,158,11,0.2)] bg-[rgba(255,247,237,0.8)]"
          : "border-[var(--border-soft)] bg-[rgba(255,255,255,0.72)]"
      }`}
    >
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

function confidenceBadgeClassName(tier: string) {
  const base = "inline-flex items-center rounded-full border px-3 py-2 text-xs font-semibold uppercase tracking-[0.14em]";
  if (tier === "high") {
    return `${base} border-emerald-200 bg-emerald-50 text-emerald-700`;
  }
  if (tier === "medium") {
    return `${base} border-sky-200 bg-sky-50 text-sky-700`;
  }
  return `${base} border-amber-200 bg-amber-50 text-amber-700`;
}

function formatMoney(value: number | null | undefined) {
  if (value === null || value === undefined) {
    return "--";
  }
  return `$${value.toLocaleString()}`;
}

function sumLineAmounts(lines: PublicAuditLineItem[]) {
  return lines.reduce((total, line) => total + (line.amount ?? 0), 0);
}

function humanizeField(field: string) {
  return field.replaceAll("_", " ");
}

function formatSourceType(sourceType: string) {
  if (sourceType === "pdf") {
    return "PDF upload";
  }
  if (sourceType === "image") {
    return "Screenshot or image";
  }
  if (sourceType === "email") {
    return "Forwarded email";
  }
  if (sourceType === "html") {
    return "HTML source";
  }
  return "Pasted text";
}

function getAuditInputType(rawText: string, file: File | null) {
  if (rawText.trim() && file) {
    return "mixed";
  }
  if (file) {
    return "file";
  }
  return "paste";
}

function getSafeFileType(file: File | null) {
  if (!file) {
    return undefined;
  }
  if (file.type) {
    return file.type;
  }
  return "unknown";
}

const inputClassName =
  "w-full rounded-[1.15rem] border border-[var(--border-soft)] bg-[var(--surface-ice)] px-4 py-3 text-[var(--brand-navy)] transition file:mr-3 file:rounded-full file:border-0 file:bg-[rgba(18,181,203,0.12)] file:px-3 file:py-1.5 file:text-sm file:font-medium file:text-[var(--brand-navy)] focus:border-[rgba(18,181,203,0.4)] focus:outline-none focus:ring-2 focus:ring-[rgba(18,181,203,0.14)]";
