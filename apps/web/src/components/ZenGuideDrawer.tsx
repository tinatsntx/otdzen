"use client";

import type { FormEvent, ReactNode } from "react";
import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { AlertTriangle, BookOpen, CheckCircle2, FileText, Loader2, MessageSquareText, Send, ShieldCheck, Sparkles, X } from "lucide-react";
import { usePathname, useSearchParams } from "next/navigation";
import type {
  ZenGuideContextType,
  ZenGuideApprovalExplanation,
  ZenGuideDealerMessageDraft,
  ZenGuideFeeTranslation,
  ZenGuideInsightCard,
  ZenGuideMessage,
  ZenGuideMessageResponse,
  ZenGuideOfferComparison,
  ZenGuidePolicyDecision,
  ZenGuideQuoteExplanation,
  ZenGuideRecommendation,
  ZenGuideSession,
} from "@/lib/types";
import { StatusChip } from "@otdzen/ui";

type ZenGuideContext = {
  context_type: ZenGuideContextType;
  context_id?: string | null;
  label: string;
};

type ZenGuideOpenDetail = {
  context_type?: ZenGuideContextType;
  context_id?: string | number | null;
  selected_action?: string;
};

type ZenGuideArticleSuggestion = {
  slug: string;
  title: string;
  reason: string;
};

export default function ZenGuideDrawer({ buyerSessionPresent }: { buyerSessionPresent: boolean }) {
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const searchKey = searchParams.toString();
  const [hash, setHash] = useState("");
  const [open, setOpen] = useState(false);
  const [contextOverride, setContextOverride] = useState<ZenGuideContext | null>(null);
  const [session, setSession] = useState<ZenGuideSession | null>(null);
  const [messages, setMessages] = useState<ZenGuideMessage[]>([]);
  const [recommendations, setRecommendations] = useState<ZenGuideRecommendation[]>([]);
  const [lastResponse, setLastResponse] = useState<ZenGuideMessageResponse | null>(null);
  const [pendingAction, setPendingAction] = useState<string | null>(null);
  const [input, setInput] = useState("");
  const [loadingSession, setLoadingSession] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const updateHash = () => setHash(window.location.hash || "");
    updateHash();
    window.addEventListener("hashchange", updateHash);
    return () => window.removeEventListener("hashchange", updateHash);
  }, []);

  useEffect(() => {
    setContextOverride(null);
  }, [pathname, searchKey, hash]);

  useEffect(() => {
    const handleOpen = (event: Event) => {
      const detail = (event as CustomEvent<ZenGuideOpenDetail>).detail;
      if (detail?.context_type) {
        setContextOverride({
          context_type: detail.context_type,
          context_id: detail.context_id === null || detail.context_id === undefined ? null : String(detail.context_id),
          label: labelForContext(detail.context_type, detail.context_id),
        });
      }
      if (detail?.selected_action) {
        setPendingAction(detail.selected_action);
      }
      setOpen(true);
    };
    window.addEventListener("zenguide:open", handleOpen);
    return () => window.removeEventListener("zenguide:open", handleOpen);
  }, []);

  const routeContext = useMemo(
    () => deriveContext(pathname, searchParams, hash),
    [pathname, searchParams, hash],
  );
  const context = contextOverride ?? routeContext;
  const contextKey = `${context.context_type}:${context.context_id ?? ""}`;

  const loadSession = useCallback(async () => {
    if (!buyerSessionPresent || !open) {
      return;
    }
    setLoadingSession(true);
    setError(null);
    setSession(null);
    setMessages([]);
    setRecommendations([]);
    setLastResponse(null);
    try {
      const created = await fetchJson<ZenGuideSession>("/api/zenguide/sessions", {
        method: "POST",
        body: JSON.stringify({
          context_type: context.context_type,
          context_id: context.context_id ?? null,
        }),
      });
      setSession(created);
      setMessages(created.messages);
      setRecommendations(created.recommendations);
    } catch (loadError) {
      setError(loadError instanceof Error ? loadError.message : "ZenGuide could not open this context.");
    } finally {
      setLoadingSession(false);
    }
  }, [buyerSessionPresent, context.context_id, context.context_type, open]);

  useEffect(() => {
    void loadSession();
  }, [loadSession]);

  const sendAction = useCallback(
    async (text: string, selectedAction?: string) => {
      if (!session || sending) {
        return;
      }
      const localMessageId = -Date.now();
      const buyerMessage: ZenGuideMessage = {
        id: localMessageId,
        role: "buyer",
        content: text,
        structured_payload: { selected_action: selectedAction ?? text },
      };
      setMessages((items) => [...items, buyerMessage]);
      setSending(true);
      setError(null);
      try {
        const response = await fetchJson<ZenGuideMessageResponse>(
          `/api/zenguide/sessions/${session.session_id}/messages`,
          {
            method: "POST",
            body: JSON.stringify({
              message: text,
              selected_action: selectedAction ?? text,
              client_context: {
                pathname,
                hash,
              },
            }),
          },
        );
        setLastResponse(response);
        setMessages((items) => [...items, response.assistant_message]);
        setRecommendations(response.recommendations);
      } catch (sendError) {
        setMessages((items) => items.filter((message) => message.id !== localMessageId));
        setError(sendError instanceof Error ? sendError.message : "ZenGuide could not answer that request.");
      } finally {
        setSending(false);
      }
    },
    [hash, pathname, sending, session],
  );

  useEffect(() => {
    if (!session || !pendingAction || sending) {
      return;
    }
    const sessionKey = `${session.context_type}:${session.context_id ?? ""}`;
    if (sessionKey !== contextKey) {
      return;
    }
    setPendingAction(null);
    void sendAction(pendingAction, pendingAction);
  }, [contextKey, pendingAction, sendAction, sending, session]);

  const quickActions = useMemo(
    () => mergeActions(session?.suggested_actions ?? [], routeQuickActions(context, hash)),
    [context, hash, session?.suggested_actions],
  );
  const articleSuggestions = useMemo(
    () => articleSuggestionsForContext(context, hash, lastResponse),
    [context, hash, lastResponse],
  );
  const insightCards = lastResponse?.insight_cards ?? session?.insight_cards ?? [];

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = input.trim();
    if (!trimmed) {
      return;
    }
    setInput("");
    void sendAction(trimmed);
  }

  if (!buyerSessionPresent) {
    return null;
  }

  return (
    <>
      <button
        type="button"
        title="Ask ZenGuide"
        onClick={() => setOpen(true)}
        className="fixed bottom-5 right-5 z-50 inline-flex min-h-12 items-center gap-2 rounded-full border border-[rgba(18,181,203,0.25)] bg-[var(--brand-navy)] px-5 text-sm font-semibold text-white shadow-[0_18px_40px_rgba(15,23,42,0.22)] transition hover:-translate-y-0.5 hover:bg-[var(--ink-midnight)] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[var(--brand-teal)]"
      >
        <Sparkles className="h-4 w-4" />
        Ask ZenGuide
      </button>

      {open ? (
        <div className="fixed inset-0 z-[70]">
          <button
            type="button"
            aria-label="Close ZenGuide backdrop"
            onClick={() => setOpen(false)}
            className="absolute inset-0 bg-[rgba(15,23,42,0.28)]"
          />
          <aside className="absolute right-0 top-0 flex h-full w-full max-w-[32rem] flex-col border-l border-[var(--border-soft)] bg-white shadow-[0_24px_80px_rgba(15,23,42,0.24)]">
            <header className="border-b border-[var(--border-soft)] px-5 py-4">
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <StatusChip tone="info">ZenGuide by OTDZEN</StatusChip>
                    <StatusChip tone="success">Draft-first</StatusChip>
                  </div>
                  <h2 className="mt-3 text-xl font-semibold text-[var(--brand-navy)]">Your calm AI guide from quote to keys.</h2>
                  <p className="mt-2 text-sm leading-6 text-[var(--brand-slate)]">
                    {session?.context_summary ?? context.label}
                  </p>
                </div>
                <button
                  type="button"
                  title="Close ZenGuide"
                  onClick={() => setOpen(false)}
                  className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-full border border-[var(--border-soft)] text-[var(--brand-slate)] transition hover:bg-[var(--surface-muted)] hover:text-[var(--brand-navy)]"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>
            </header>

            <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4">
              {loadingSession ? (
                <StateRow icon={<Loader2 className="h-4 w-4 animate-spin" />} title="Opening ZenGuide" detail="Building buyer-scoped context." />
              ) : null}

              {error ? (
                <div className="mb-4 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm leading-6 text-red-800">
                  {error}
                </div>
              ) : null}

              <section className="space-y-3">
                <div className="rounded-xl border border-[var(--border-soft)] bg-[var(--surface-faint)] px-4 py-4">
                  <div className="flex items-start gap-3">
                    <ShieldCheck className="mt-1 h-4 w-4 shrink-0 text-[var(--brand-teal)]" />
                    <p className="text-sm leading-6 text-[var(--brand-slate)]">
                      ZenGuide can explain quotes, flag fees, draft next steps, and help you decide what to approve.
                      Protected steps involving money, credit, identity, signature, title, or legal commitment always require your approval.
                    </p>
                  </div>
                </div>

                {session?.source_record_refs.length ? (
                  <div className="flex flex-wrap gap-2">
                    {session.source_record_refs.slice(0, 5).map((ref) => (
                      <span
                        key={`${ref.record_type}-${ref.record_id}`}
                        className="inline-flex max-w-full items-center gap-1 rounded-full border border-[var(--border-soft)] bg-white px-3 py-1 text-xs font-medium text-[var(--brand-slate)]"
                      >
                        <FileText className="h-3 w-3 shrink-0" />
                        <span className="truncate">{ref.label}</span>
                      </span>
                    ))}
                  </div>
                ) : null}
              </section>

              <InsightCards cards={insightCards} onAction={(action) => void sendAction(action, action)} disabled={!session || sending} />

              <section className="mt-5 space-y-3">
                <h3 className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--brand-slate)]">Quick actions</h3>
                <div className="grid gap-2">
                  {quickActions.map((action) => (
                    <button
                      key={action}
                      type="button"
                      onClick={() => void sendAction(action, action)}
                      disabled={!session || sending}
                      className="flex min-h-11 items-center justify-between gap-3 rounded-xl border border-[var(--border-soft)] bg-white px-3 py-2 text-left text-sm font-medium text-[var(--brand-navy)] transition hover:border-[rgba(18,181,203,0.35)] hover:bg-[var(--surface-ice-soft)] disabled:pointer-events-none disabled:opacity-60"
                    >
                      <span>{action}</span>
                      <Sparkles className="h-4 w-4 shrink-0 text-[var(--brand-teal)]" />
                    </button>
                  ))}
                </div>
              </section>

              <RecommendedArticles articles={articleSuggestions} />

              {lastResponse ? (
                <section className="mt-5 space-y-3">
                  <StructuredResponse response={lastResponse} />
                </section>
              ) : recommendations.length ? (
                <section className="mt-5 space-y-3">
                  <h3 className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--brand-slate)]">Current recommendations</h3>
                  {recommendations.slice(0, 3).map((item) => (
                    <RecommendationBlock key={item.id ?? item.title} recommendation={item} />
                  ))}
                </section>
              ) : null}

              <section className="mt-5 space-y-3 pb-3">
                <h3 className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--brand-slate)]">Conversation</h3>
                {messages.length === 0 ? (
                  <StateRow icon={<MessageSquareText className="h-4 w-4" />} title="No ZenGuide messages yet" detail="Choose a quick action or ask a question." />
                ) : (
                  messages.map((message, index) => <MessageBubble key={`${message.id ?? "local"}-${index}`} message={message} />)
                )}
                {sending ? (
                  <StateRow icon={<Loader2 className="h-4 w-4 animate-spin" />} title="ZenGuide is checking the records" detail="Policy checks run before draft or outbound-adjacent recommendations." />
                ) : null}
              </section>
            </div>

            <form onSubmit={handleSubmit} className="border-t border-[var(--border-soft)] bg-white p-4">
              <div className="flex items-end gap-2">
                <label className="min-w-0 flex-1">
                  <span className="sr-only">Ask ZenGuide</span>
                  <textarea
                    value={input}
                    onChange={(event) => setInput(event.target.value)}
                    rows={2}
                    placeholder="Ask about this quote, offer, thread, or approval..."
                    className="min-h-16 w-full resize-none rounded-xl border border-[var(--border-soft)] bg-[var(--surface-faint)] px-3 py-3 text-sm leading-6 text-[var(--brand-navy)] outline-none transition placeholder:text-[var(--slate-dusty)] focus:border-[rgba(18,181,203,0.55)] focus:bg-white focus:ring-4 focus:ring-[rgba(18,181,203,0.12)]"
                  />
                </label>
                <button
                  type="submit"
                  title="Send to ZenGuide"
                  disabled={!session || sending || input.trim().length === 0}
                  className="inline-flex h-12 w-12 shrink-0 items-center justify-center rounded-full bg-[var(--brand-teal)] text-white transition hover:bg-[var(--teal-bright)] disabled:pointer-events-none disabled:opacity-50"
                >
                  {sending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />}
                </button>
              </div>
            </form>
          </aside>
        </div>
      ) : null}
    </>
  );
}

function InsightCards({
  cards,
  onAction,
  disabled,
}: {
  cards: ZenGuideInsightCard[];
  onAction: (action: string) => void;
  disabled: boolean;
}) {
  if (cards.length === 0) {
    return null;
  }

  return (
    <section className="mt-5 space-y-3">
      <h3 className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--brand-slate)]">ZenGuide cards</h3>
      {cards.slice(0, 4).map((card) => (
        <div key={card.id ?? `${card.card_type}-${card.title}`} className={`rounded-xl border px-4 py-3 ${insightCardClassName(card.severity)}`}>
          <div className="flex items-start justify-between gap-3">
            <div className="min-w-0">
              <p className="font-semibold text-[var(--brand-navy)]">{card.title}</p>
              <p className="mt-1 text-sm leading-6 text-[var(--brand-slate)]">{card.body}</p>
            </div>
            <StatusChip tone={insightTone(card.severity)}>{card.severity}</StatusChip>
          </div>
          {card.action_label ? (
            <button
              type="button"
              disabled={disabled}
              onClick={() => onAction(cardAction(card))}
              className="mt-3 inline-flex min-h-9 items-center rounded-full border border-[var(--border-soft)] bg-white px-3 text-xs font-semibold text-[var(--brand-navy)] transition hover:border-[rgba(18,181,203,0.35)] disabled:pointer-events-none disabled:opacity-60"
            >
              {card.action_label}
            </button>
          ) : null}
        </div>
      ))}
    </section>
  );
}

function RecommendedArticles({ articles }: { articles: ZenGuideArticleSuggestion[] }) {
  if (articles.length === 0) {
    return null;
  }

  return (
    <section className="mt-5 space-y-3">
      <h3 className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--brand-slate)]">Helpful articles</h3>
      <div className="grid gap-2">
        {articles.map((article) => (
          <Link
            key={article.slug}
            href={`/articles/${article.slug}`}
            className="group flex items-start gap-3 rounded-xl border border-[var(--border-soft)] bg-white px-3 py-3 transition hover:border-[rgba(18,181,203,0.35)] hover:bg-[var(--surface-ice-soft)]"
          >
            <span className="mt-0.5 inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-[rgba(18,181,203,0.2)] bg-[var(--surface-ice-soft)] text-[var(--brand-teal)]">
              <BookOpen className="h-4 w-4" />
            </span>
            <span className="min-w-0">
              <span className="block text-sm font-semibold leading-5 text-[var(--brand-navy)] group-hover:text-[var(--teal-deep)]">{article.title}</span>
              <span className="mt-1 block text-xs leading-5 text-[var(--brand-slate)]">{article.reason}</span>
            </span>
          </Link>
        ))}
      </div>
    </section>
  );
}

function StructuredResponse({ response }: { response: ZenGuideMessageResponse }) {
  return (
    <>
      {response.policy_decision ? <PolicyDecisionBlock decision={response.policy_decision} /> : null}
      {response.quote_explanation ? <QuoteExplanationBlock explanation={response.quote_explanation} /> : null}
      {response.fee_translation ? <FeeTranslationBlock translation={response.fee_translation} /> : null}
      {response.offer_comparison ? <OfferComparisonBlock comparison={response.offer_comparison} /> : null}
      {response.approval_explanation ? <ApprovalExplanationBlock explanation={response.approval_explanation} /> : null}
      {response.counter_recommendation ? (
        <div className="rounded-xl border border-[var(--border-soft)] bg-white px-4 py-4">
          <div className="flex items-start gap-3">
            <CheckCircle2 className="mt-1 h-4 w-4 shrink-0 text-[var(--brand-success)]" />
            <div>
              <h3 className="font-semibold text-[var(--brand-navy)]">Counter recommendation</h3>
              <p className="mt-2 text-sm leading-6 text-[var(--brand-slate)]">{response.counter_recommendation.recommendation}</p>
              <p className="mt-2 text-sm leading-6 text-[var(--brand-slate)]">{response.counter_recommendation.rationale}</p>
              {response.counter_recommendation.risks.length ? (
                <ul className="mt-3 space-y-1 text-sm leading-6 text-[var(--brand-slate)]">
                  {response.counter_recommendation.risks.map((risk) => (
                    <li key={risk}>- {risk}</li>
                  ))}
                </ul>
              ) : null}
            </div>
          </div>
        </div>
      ) : null}
      {response.dealer_message_draft ? <DealerDraftBlock draft={response.dealer_message_draft} /> : null}
      {response.recommendations.map((item) => (
        <RecommendationBlock key={item.id ?? item.title} recommendation={item} />
      ))}
    </>
  );
}

function FeeTranslationBlock({ translation }: { translation: ZenGuideFeeTranslation }) {
  return (
    <div className="rounded-xl border border-[var(--border-soft)] bg-white px-4 py-4">
      <h3 className="font-semibold text-[var(--brand-navy)]">Fee translator</h3>
      <p className="mt-2 text-sm leading-6 text-[var(--brand-slate)]">{translation.answer}</p>
      <div className="mt-3 space-y-2">
        {translation.lines.slice(0, 6).map((line) => (
          <div key={`${line.fee_line_id ?? line.label}-${line.label}`} className="rounded-lg border border-[var(--border-soft)] bg-[var(--surface-faint)] px-3 py-2">
            <div className="flex items-start justify-between gap-3">
              <p className="font-medium text-[var(--brand-navy)]">{line.label}</p>
              <span className="shrink-0 text-sm font-semibold text-[var(--brand-navy)]">{formatMoney(line.amount)}</span>
            </div>
            <p className="mt-1 text-xs font-semibold uppercase tracking-[0.14em] text-[var(--brand-slate)]">
              {line.control_type} controlled | {line.status}
            </p>
            <p className="mt-1 text-sm leading-6 text-[var(--brand-slate)]">{line.explanation}</p>
            {line.clarification_request ? (
              <p className="mt-1 text-sm leading-6 text-amber-800">{line.clarification_request}</p>
            ) : null}
          </div>
        ))}
      </div>
    </div>
  );
}

function OfferComparisonBlock({ comparison }: { comparison: ZenGuideOfferComparison }) {
  return (
    <div className="rounded-xl border border-[var(--border-soft)] bg-white px-4 py-4">
      <h3 className="font-semibold text-[var(--brand-navy)]">Offer comparison</h3>
      <p className="mt-2 text-sm leading-6 text-[var(--brand-slate)]">{comparison.answer}</p>
      <div className="mt-3 grid gap-2">
        {comparison.rows.slice(0, 5).map((row) => (
          <div key={row.quote_id} className="rounded-lg border border-[var(--border-soft)] bg-[var(--surface-faint)] px-3 py-2">
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="font-medium text-[var(--brand-navy)]">Quote #{row.quote_id}{row.dealer_name ? ` | ${row.dealer_name}` : ""}</p>
                <p className="mt-1 text-xs text-[var(--brand-slate)]">
                  {row.comparable ? "Comparable on clean OTD" : "This offer is not comparable yet"}
                </p>
              </div>
              <span className="shrink-0 font-semibold text-[var(--brand-navy)]">{formatMoney(row.clean_otd ?? row.total_otd)}</span>
            </div>
            {row.non_comparable_reasons.length ? (
              <p className="mt-1 text-sm leading-6 text-amber-800">{row.non_comparable_reasons.join(", ")}</p>
            ) : null}
          </div>
        ))}
      </div>
    </div>
  );
}

function ApprovalExplanationBlock({ explanation }: { explanation: ZenGuideApprovalExplanation }) {
  return (
    <div className="rounded-xl border border-amber-200 bg-amber-50 px-4 py-4">
      <StatusChip tone="warning">Buyer approval required</StatusChip>
      <h3 className="mt-3 font-semibold text-amber-950">Approval #{explanation.approval_gate_id}</h3>
      <p className="mt-2 text-sm leading-6 text-amber-900">{explanation.answer}</p>
      <div className="mt-3 space-y-2 text-sm leading-6 text-amber-900">
        <p><strong>Why:</strong> {explanation.why_required}</p>
        <p><strong>If approved:</strong> {explanation.what_happens_if_approved}</p>
        <p><strong>If rejected:</strong> {explanation.what_happens_if_rejected}</p>
        <p><strong>If waiting:</strong> {explanation.what_happens_if_waits}</p>
      </div>
    </div>
  );
}

function QuoteExplanationBlock({ explanation }: { explanation: ZenGuideQuoteExplanation }) {
  return (
    <div className="rounded-xl border border-[rgba(18,181,203,0.2)] bg-[var(--surface-ice-soft)] px-4 py-4">
      <div className="flex items-start gap-3">
        <FileText className="mt-1 h-4 w-4 shrink-0 text-[var(--brand-teal)]" />
        <div className="min-w-0 flex-1">
          <h3 className="font-semibold text-[var(--brand-navy)]">Quote #{explanation.quote_id} explained</h3>
          <p className="mt-2 text-sm leading-6 text-[var(--brand-slate)]">{explanation.answer}</p>
          <div className="mt-4 grid grid-cols-2 gap-2 text-sm">
            <Metric label="Quoted OTD" value={formatMoney(explanation.total_otd)} />
            <Metric label="Clean OTD" value={formatMoney(explanation.clean_otd)} />
            <Metric label="Dealer fees" value={formatMoney(explanation.dealer_controlled_fees)} />
            <Metric label="Tax/title" value={formatMoney(explanation.government_fees)} />
          </div>
          {explanation.fee_flags.length ? (
            <div className="mt-4 space-y-2">
              <h4 className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--brand-slate)]">Fee flags</h4>
              {explanation.fee_flags.map((flag) => (
                <div key={`${flag.fee_line_id}-${flag.label}`} className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2">
                  <div className="flex items-start justify-between gap-3">
                    <p className="font-medium text-amber-950">{flag.label}</p>
                    <span className="shrink-0 text-sm font-semibold text-amber-950">{formatMoney(flag.amount)}</span>
                  </div>
                  <p className="mt-1 text-sm leading-6 text-amber-900">{flag.reason}</p>
                </div>
              ))}
            </div>
          ) : null}
        </div>
      </div>
    </div>
  );
}

function DealerDraftBlock({ draft }: { draft: ZenGuideDealerMessageDraft }) {
  return (
    <div className="rounded-xl border border-[var(--border-soft)] bg-white px-4 py-4">
      <div className="flex items-start justify-between gap-3">
        <div>
          <StatusChip tone={draft.policy_decision.decision === "block" || draft.policy_decision.decision === "requires_buyer_approval" ? "warning" : "info"}>
            {draftLabel(draft)}
          </StatusChip>
          <h3 className="mt-3 font-semibold text-[var(--brand-navy)]">ZenGuide drafted this, but it has not been sent</h3>
        </div>
        <MessageSquareText className="h-4 w-4 shrink-0 text-[var(--brand-teal)]" />
      </div>
      <div className="mt-4 rounded-lg border border-[var(--border-soft)] bg-[var(--surface-faint)] px-3 py-3">
        <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--brand-slate)]">Subject</p>
        <p className="mt-2 text-sm font-medium text-[var(--brand-navy)]">{draft.subject}</p>
        <p className="mt-4 whitespace-pre-wrap text-sm leading-6 text-[var(--brand-slate)]">{draft.body}</p>
      </div>
      <PolicyDecisionBlock decision={draft.policy_decision} compact />
    </div>
  );
}

function PolicyDecisionBlock({ decision, compact = false }: { decision: ZenGuidePolicyDecision; compact?: boolean }) {
  const tone = decision.decision === "allow" || decision.decision === "inject_disclosure" ? "success" : decision.decision === "requires_buyer_approval" ? "warning" : "danger";
  return (
    <div className={`${compact ? "mt-3" : ""} rounded-xl border border-[var(--border-soft)] bg-white px-4 py-3`}>
      <div className="flex items-start gap-3">
        {decision.decision === "block" ? (
          <AlertTriangle className="mt-1 h-4 w-4 shrink-0 text-red-600" />
        ) : (
          <ShieldCheck className="mt-1 h-4 w-4 shrink-0 text-[var(--brand-teal)]" />
        )}
        <div className="min-w-0">
          <StatusChip tone={tone}>Policy: {decision.decision.replace(/_/g, " ")}</StatusChip>
          {decision.approval_gate_id ? (
            <a
              href="/app/approvals"
              className="ml-2 inline-flex rounded-full border border-[var(--border-soft)] px-3 py-1 text-xs font-medium text-[var(--brand-navy)] hover:border-[var(--brand-teal)]/35"
            >
              Approval #{decision.approval_gate_id}
            </a>
          ) : null}
          {decision.reasons.length ? (
            <p className="mt-2 text-sm leading-6 text-[var(--brand-slate)]">{decision.reasons.join(", ")}</p>
          ) : null}
          {decision.safe_alternative ? (
            <p className="mt-2 text-sm leading-6 text-[var(--brand-slate)]">{decision.safe_alternative}</p>
          ) : null}
        </div>
      </div>
    </div>
  );
}

function RecommendationBlock({ recommendation }: { recommendation: ZenGuideRecommendation }) {
  return (
    <div className="rounded-xl border border-[var(--border-soft)] bg-white px-4 py-3">
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="font-semibold text-[var(--brand-navy)]">{recommendation.title}</p>
          <p className="mt-1 text-sm leading-6 text-[var(--brand-slate)]">{recommendation.summary}</p>
        </div>
        <span className="shrink-0 text-xs font-semibold text-[var(--brand-teal)]">
          {Math.round(recommendation.confidence * 100)}%
        </span>
      </div>
    </div>
  );
}

function MessageBubble({ message }: { message: ZenGuideMessage }) {
  const assistant = message.role === "assistant";
  return (
    <div className={`flex ${assistant ? "justify-start" : "justify-end"}`}>
      <div
        className={`max-w-[88%] rounded-2xl px-4 py-3 text-sm leading-6 ${
          assistant
            ? "border border-[var(--border-soft)] bg-[var(--surface-faint)] text-[var(--brand-slate)]"
            : "bg-[var(--brand-navy)] text-white"
        }`}
      >
        {message.content}
      </div>
    </div>
  );
}

function StateRow({ icon, title, detail }: { icon: ReactNode; title: string; detail: string }) {
  return (
    <div className="rounded-xl border border-[var(--border-soft)] bg-white px-4 py-3">
      <div className="flex items-start gap-3">
        <span className="mt-1 text-[var(--brand-teal)]">{icon}</span>
        <div>
          <p className="font-semibold text-[var(--brand-navy)]">{title}</p>
          <p className="mt-1 text-sm leading-6 text-[var(--brand-slate)]">{detail}</p>
        </div>
      </div>
    </div>
  );
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg border border-[var(--border-soft)] bg-white px-3 py-3">
      <p className="text-xs font-semibold uppercase tracking-[0.14em] text-[var(--brand-slate)]">{label}</p>
      <p className="mt-2 font-semibold text-[var(--brand-navy)]">{value}</p>
    </div>
  );
}

function deriveContext(pathname: string, searchParams: { get(name: string): string | null }, hash: string): ZenGuideContext {
  const requestMatch = pathname.match(/^\/app\/requests\/(\d+)$/);
  if (requestMatch) {
    if (hash.includes("closing-audit")) {
      return { context_type: "close_readiness", context_id: requestMatch[1], label: "Close-readiness review" };
    }
    if (hash.includes("upload") || hash.includes("quote-artifacts")) {
      return { context_type: "upload", context_id: requestMatch[1], label: "Quote upload coach" };
    }
    if (hash.includes("compare-board")) {
      return { context_type: "leaderboard", context_id: requestMatch[1], label: "Compare table for this request" };
    }
    return { context_type: "vehicle_request", context_id: requestMatch[1], label: "Vehicle request workspace" };
  }
  if (pathname.startsWith("/app/compare")) {
    return {
      context_type: "leaderboard",
      context_id: searchParams.get("request_id"),
      label: "Compare offers",
    };
  }
  if (pathname.startsWith("/app/activity")) {
    return { context_type: "support", context_id: "activity", label: "App support context" };
  }
  return { context_type: "dashboard", context_id: null, label: "Buyer dashboard" };
}

function routeQuickActions(context: ZenGuideContext, hash: string) {
  if (context.context_type === "upload") {
    return ["What should I upload?", "Is this enough to compare?", "Ask the dealer for an itemized OTD quote", "Why did parsing confidence come back low?"];
  }
  if (context.context_type === "close_readiness") {
    return ["Am I close-ready?", "What should I verify before going in?", "Compare buyer's order to quote", "Create my close checklist"];
  }
  if (context.context_type === "support") {
    return ["Why is my quote pending?", "Why did ZenGuide block this?", "Where do I upload another quote?", "What does this status mean?"];
  }
  if (context.context_type === "leaderboard") {
    return ["Which offer is best on clean OTD?", "Why is this offer not comparable?", "Draft a safe counter using verified data"];
  }
  if (context.context_type === "quote") {
    return ["Explain this quote in plain English", "Flag suspicious or negotiable fees", "What should I ask the dealer to clarify?"];
  }
  if (context.context_type === "conversation") {
    return ["Summarize this dealer thread", "Draft the next reply", "Check whether this message needs approval"];
  }
  if (context.context_type === "approval_gate") {
    return ["Explain why approval is required", "What happens if I approve?", "What happens if I reject?"];
  }
  if (hash.includes("approval")) {
    return ["Show anything that needs my approval", "Explain the approval queue", "What should I review before approving?"];
  }
  if (context.context_type === "vehicle_request") {
    return ["Review my target OTD", "What details are missing?", "Explain the latest quote in plain English", "Draft a safe dealer clarification"];
  }
  return ["What should I do next?", "Explain my current buying status", "Show anything that needs my approval"];
}

const ZENGUIDE_ARTICLES = {
  firstTime: {
    slug: "first-time-car-buyer-playbook",
    title: "First-time car buyer playbook",
    reason: "A buyer-first walkthrough for staying prepared before contacting dealers or signing anything.",
  },
  otdEmail: {
    slug: "how-to-ask-for-an-out-the-door-price-by-email",
    title: "How to ask for an out-the-door price by email",
    reason: "Useful when a dealer quote is incomplete, monthly-payment focused, or missing itemized OTD.",
  },
  financeFlags: {
    slug: "finance-office-red-flags-rate-markups-and-add-ons",
    title: "Finance office red flags",
    reason: "Helpful when ZenGuide flags dealer-controlled add-ons, markups, or pressure before signing.",
  },
} satisfies Record<string, ZenGuideArticleSuggestion>;

const ARTICLE_KEYS_BY_CONTEXT: Record<ZenGuideContextType, Array<keyof typeof ZENGUIDE_ARTICLES>> = {
  dashboard: ["firstTime", "otdEmail"],
  vehicle_request: ["firstTime", "otdEmail"],
  upload: ["otdEmail", "firstTime"],
  quote: ["financeFlags", "otdEmail"],
  leaderboard: ["otdEmail", "financeFlags"],
  conversation: ["otdEmail", "financeFlags"],
  approval_gate: ["financeFlags", "firstTime"],
  close_readiness: ["financeFlags", "firstTime"],
  support: ["firstTime", "otdEmail"],
};

function articleSuggestionsForContext(
  context: ZenGuideContext,
  hash: string,
  response: ZenGuideMessageResponse | null,
): ZenGuideArticleSuggestion[] {
  const keys: Array<keyof typeof ZENGUIDE_ARTICLES> = [];
  if (response?.quote_explanation?.fee_flags.length || response?.policy_decision?.decision === "requires_buyer_approval") {
    keys.push("financeFlags");
  }
  if (hash.includes("approval")) {
    keys.push("financeFlags", "firstTime");
  }
  keys.push(...(ARTICLE_KEYS_BY_CONTEXT[context.context_type] ?? ARTICLE_KEYS_BY_CONTEXT.dashboard));
  return mergeArticleKeys(keys)
    .map((key) => ZENGUIDE_ARTICLES[key])
    .slice(0, 3);
}

function mergeArticleKeys(keys: Array<keyof typeof ZENGUIDE_ARTICLES>) {
  return Array.from(new Set(keys));
}

function mergeActions(primary: string[], secondary: string[]) {
  return Array.from(new Set([...primary, ...secondary])).slice(0, 6);
}

function labelForContext(contextType: ZenGuideContextType, contextId: string | number | null | undefined) {
  const id = contextId === null || contextId === undefined ? "" : ` #${contextId}`;
  return `${contextType.replace(/_/g, " ")}${id}`;
}

function draftLabel(draft: ZenGuideDealerMessageDraft) {
  if (draft.policy_decision.decision === "requires_buyer_approval") {
    return "Buyer approval required";
  }
  if (draft.policy_decision.decision === "block") {
    return "Blocked by policy";
  }
  if (draft.policy_decision.decision === "inject_disclosure") {
    return "Disclosure included";
  }
  return "Draft only";
}

function cardAction(card: ZenGuideInsightCard) {
  const payload = card.action_payload ?? {};
  const selected = payload.selected_action;
  return typeof selected === "string" && selected.trim() ? selected : card.action_label ?? "What should I do next?";
}

function insightTone(severity: string) {
  if (severity === "blocked") {
    return "danger" as const;
  }
  if (severity === "important" || severity === "caution") {
    return "warning" as const;
  }
  return "info" as const;
}

function insightCardClassName(severity: string) {
  if (severity === "blocked") {
    return "border-red-200 bg-red-50";
  }
  if (severity === "important") {
    return "border-amber-200 bg-amber-50";
  }
  if (severity === "caution") {
    return "border-[rgba(245,158,11,0.28)] bg-[var(--amber-tint)]";
  }
  return "border-[var(--border-soft)] bg-white";
}

async function fetchJson<T>(path: string, init: RequestInit): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("content-type", "application/json");
  const response = await fetch(path, {
    ...init,
    headers,
  });
  if (!response.ok) {
    const body = await response.text();
    throw new Error(body.slice(0, 240) || `Request failed with ${response.status}`);
  }
  return (await response.json()) as T;
}

function formatMoney(value: number | null | undefined) {
  if (value === null || value === undefined) {
    return "--";
  }
  return `$${Math.round(value).toLocaleString()}`;
}
