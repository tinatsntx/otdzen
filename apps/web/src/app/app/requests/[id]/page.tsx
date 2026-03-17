import Link from "next/link";
import { ArrowLeft, CarFront, FileStack, MessagesSquare } from "lucide-react";
import ArtifactUploadPanel from "@/components/ArtifactUploadPanel";
import MessageAction from "@/components/MessageAction";
import { fetchApiJson } from "@/lib/server-api";
import type {
  ArtifactRecord,
  ConversationRecord,
  VehicleRequestSummary,
} from "@/lib/types";

export const dynamic = "force-dynamic";

async function getRequestDetail(id: string) {
  try {
    return await fetchApiJson<VehicleRequestSummary>(`/api/vehicle-requests/${id}`);
  } catch (error) {
    console.error("Failed to fetch request detail:", error);
    return null;
  }
}

async function getRequestConversations(id: string) {
  try {
    return (await fetchApiJson<ConversationRecord[]>(`/api/vehicle-requests/${id}/conversations`)) ?? [];
  } catch (error) {
    console.error("Failed to fetch conversations:", error);
    return [];
  }
}

async function getRequestArtifacts(id: string) {
  try {
    return (await fetchApiJson<ArtifactRecord[]>(`/api/vehicle-requests/${id}/artifacts`)) ?? [];
  } catch (error) {
    console.error("Failed to fetch artifacts:", error);
    return [];
  }
}

export default async function RequestDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  const request = await getRequestDetail(id);
  const conversations = await getRequestConversations(id);
  const artifacts = await getRequestArtifacts(id);

  if (!request) {
    return (
      <div className="py-20 text-center">
        <h2 className="mb-4 text-2xl font-bold">Request Not Found</h2>
        <Link href="/app" className="text-[var(--brand-teal)] hover:underline">
          Return to Dashboard
        </Link>
      </div>
    );
  }

  const rankedConversations = conversations
    .filter((conversation) => conversation.quotes.length > 0)
    .map((conversation) => ({
      id: conversation.id,
      dealer: conversation.dealer?.rooftop_name ?? "Unknown Dealer",
      otd: conversation.quotes[0].out_the_door_total,
      confidence: conversation.quotes[0].parse_confidence,
    }))
    .sort((left, right) => left.otd - right.otd);

  return (
    <div className="mx-auto max-w-6xl space-y-8 animate-in fade-in slide-in-from-bottom-4 duration-1000">
      <Link
        href="/app"
        className="inline-flex items-center text-sm font-medium text-slate-400 transition hover:text-white"
      >
        <ArrowLeft className="mr-2 h-4 w-4" />
        Back to Dashboard
      </Link>

      <header className="flex flex-col justify-between gap-4 md:flex-row md:items-end">
        <div>
          <p className="mb-2 text-xs font-semibold uppercase tracking-[0.26em] text-[var(--brand-teal)]">
            Negotiation thread
          </p>
          <h1 className="mb-2 flex items-center gap-3 text-3xl font-bold tracking-tight text-white">
            <CarFront className="h-8 w-8 text-[var(--brand-teal)]" />
            {request.year_range ?? "New"} {request.make} {request.model} {request.trim}
          </h1>
          <p className="text-lg text-slate-300">
            Target OTD: <span className="text-white">${request.target_otd.toLocaleString()}</span> | Mode:{" "}
            <span className="capitalize text-white">{request.finance_mode}</span>
          </p>
        </div>
        <div className="rounded-full border border-[var(--brand-teal)]/20 bg-[var(--brand-teal)]/10 px-4 py-2 text-sm font-medium capitalize text-[var(--brand-teal)]">
          Status: {request.status.replace(/_/g, " ")}
        </div>
      </header>

      <div className="grid grid-cols-1 gap-8 lg:grid-cols-[1.7fr_0.95fr]">
        <div className="space-y-6">
          <h2 className="flex items-center gap-2 text-2xl font-semibold">
            <MessagesSquare className="h-6 w-6 text-slate-400" />
            Active Negotiations
          </h2>

          {conversations.length === 0 ? (
            <div className="rounded-[1.5rem] border border-white/10 bg-[rgba(15,23,42,0.78)] p-8 text-center backdrop-blur-sm">
              <p className="text-slate-300">No active conversations yet.</p>
              <p className="mt-2 text-sm text-slate-500">
                Add matching dealers in the registry, then bootstrap outreach drafts.
              </p>
            </div>
          ) : (
            <div className="space-y-6">
              {conversations.map((conversation) => {
                const latestQuote = conversation.quotes[0] ?? null;
                const bestColor =
                  latestQuote && latestQuote.out_the_door_total <= request.target_otd
                    ? "text-emerald-300"
                    : "text-amber-300";

                return (
                  <div
                    key={conversation.id}
                    className="overflow-hidden rounded-[1.5rem] border border-white/10 bg-[rgba(15,23,42,0.78)] backdrop-blur-sm"
                  >
                    <div className="flex items-center justify-between border-b border-white/5 bg-white/[0.02] p-4">
                      <div className="flex flex-col">
                        <h4 className="text-lg font-semibold text-white">
                          {conversation.dealer?.rooftop_name || "Unknown Dealer"}
                        </h4>
                        <span className="text-sm text-slate-500">
                          {conversation.dealer?.city}, {conversation.dealer?.state}
                          {conversation.dealer?.contact_email ? ` | ${conversation.dealer.contact_email}` : ""}
                        </span>
                      </div>
                      <div className="text-right">
                        {latestQuote ? (
                          <div className="flex flex-col items-end">
                            <span className="text-xs font-semibold uppercase text-slate-500">
                              Current Quote
                            </span>
                            <span className={`text-xl font-bold ${bestColor}`}>
                              ${latestQuote.out_the_door_total.toLocaleString()}
                            </span>
                          </div>
                        ) : (
                          <span className="text-sm italic text-slate-400">No quote yet</span>
                        )}
                      </div>
                    </div>

                    <div className="space-y-6 p-6">
                      {latestQuote ? (
                        <div className="grid gap-3 rounded-[1.2rem] border border-white/10 bg-white/[0.03] p-4 md:grid-cols-4">
                          <Metric label="Vehicle" value={formatMoney(latestQuote.vehicle_price)} />
                          <Metric label="Add-ons" value={formatMoney(latestQuote.dealer_addons_total)} />
                          <Metric
                            label="Doc + Other"
                            value={formatMoney((latestQuote.doc_fee ?? 0) + (latestQuote.other_fees_total ?? 0))}
                          />
                          <Metric
                            label="Tax + Reg"
                            value={formatMoney((latestQuote.tax ?? 0) + (latestQuote.registration ?? 0))}
                          />
                          <div className="md:col-span-4">
                            <div className="flex flex-wrap gap-2">
                              <span className="rounded-full border border-white/10 bg-white/5 px-3 py-1 text-xs font-medium uppercase tracking-[0.16em] text-slate-300">
                                {latestQuote.status}
                              </span>
                              <span
                                className={`rounded-full border px-3 py-1 text-xs font-medium uppercase tracking-[0.16em] ${
                                  latestQuote.has_suspicious_fees
                                    ? "border-amber-300/25 bg-amber-300/10 text-amber-200"
                                    : "border-emerald-300/25 bg-emerald-300/10 text-emerald-200"
                                }`}
                              >
                                {latestQuote.has_suspicious_fees ? "Fee review needed" : "Clean fee profile"}
                              </span>
                              {latestQuote.source_artifact_id ? (
                                <span className="rounded-full border border-sky-300/20 bg-sky-300/10 px-3 py-1 text-xs font-medium uppercase tracking-[0.16em] text-sky-200">
                                  Parsed from upload
                                </span>
                              ) : null}
                            </div>
                          </div>
                        </div>
                      ) : null}

                      {conversation.messages.map((message) => (
                        <div
                          key={message.id}
                          className={`flex flex-col ${
                            message.direction === "outbound" ? "items-end" : "items-start"
                          }`}
                        >
                          <p className="mb-1 px-1 text-xs text-slate-500">
                            {message.direction === "outbound"
                              ? "Agent (OTDZEN)"
                              : `${conversation.dealer?.rooftop_name ?? "Dealer"} Sales`}
                          </p>
                          <div
                            className={`max-w-[85%] rounded-2xl p-4 ${
                              message.direction === "outbound"
                                ? "rounded-tr-sm border border-[var(--brand-teal)]/20 bg-[var(--brand-teal)]/12 text-slate-100"
                                : "rounded-tl-sm border border-white/5 bg-white/5 text-slate-300"
                            }`}
                          >
                            <p className="mb-2 border-b border-white/10 pb-2 text-sm font-medium">
                              {message.subject}
                            </p>
                            <p className="whitespace-pre-wrap text-sm">{message.body_text}</p>
                            {message.direction === "outbound" && !message.sent_at ? (
                              <MessageAction messageId={message.id} />
                            ) : null}
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        <div className="space-y-6">
          <section>
            <h2 className="mb-4 text-2xl font-semibold">Leaderboard</h2>

            <div className="overflow-hidden rounded-[1.5rem] border border-white/10 bg-[rgba(15,23,42,0.84)] shadow-lg backdrop-blur-sm">
              {rankedConversations.length === 0 ? (
                <div className="p-6 text-center text-sm text-slate-500">
                  Awaiting quotes from dealers to rank them here.
                </div>
              ) : (
                <div className="divide-y divide-white/5">
                  {rankedConversations.map((rank, index) => (
                    <div
                      key={rank.id}
                      className={`flex items-center justify-between p-4 ${index === 0 ? "bg-white/[0.03]" : ""}`}
                    >
                      <div className="flex items-center gap-3">
                        <div
                          className={`flex h-6 w-6 items-center justify-center rounded-full text-xs font-bold ${
                            index === 0
                              ? "bg-emerald-300/15 text-emerald-300"
                              : "bg-white/5 text-slate-400"
                          }`}
                        >
                          {index + 1}
                        </div>
                        <div>
                          <p className="text-sm font-medium text-white">{rank.dealer}</p>
                          <p className="text-xs text-slate-500">
                            Confidence {(rank.confidence * 100).toFixed(0)}%
                          </p>
                          {index === 0 ? (
                            <p className="text-xs font-medium text-emerald-300">Top Pick</p>
                          ) : null}
                        </div>
                      </div>
                      <div className="text-right">
                        <p className="text-lg font-bold text-white">${rank.otd.toLocaleString()}</p>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </section>

          <section className="rounded-[1.5rem] border border-white/10 bg-[rgba(15,23,42,0.84)] p-5 shadow-lg backdrop-blur-sm">
            <div className="mb-4 flex items-center gap-3">
              <div className="rounded-2xl bg-[var(--brand-teal)]/10 p-3 text-[var(--brand-teal)]">
                <FileStack className="h-5 w-5" />
              </div>
              <div>
                <h3 className="text-lg font-semibold text-white">Artifacts</h3>
                <p className="text-sm text-slate-400">
                  Store dealer PDFs, forwarded emails, and text quotes against this request.
                </p>
              </div>
            </div>

            <ArtifactUploadPanel requestId={request.id} conversations={conversations} />

            <div className="mt-5 space-y-3">
              {artifacts.length === 0 ? (
                <div className="rounded-2xl border border-white/10 bg-white/5 px-4 py-4 text-sm text-slate-500">
                  No uploaded artifacts yet.
                </div>
              ) : (
                artifacts.map((artifact) => (
                  <div
                    key={artifact.id}
                    className="rounded-2xl border border-white/10 bg-white/5 px-4 py-4"
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div>
                        <p className="text-sm font-medium text-white">{artifact.filename}</p>
                        <p className="mt-1 text-xs text-slate-400">
                          {(artifact.size_bytes / 1024).toFixed(1)} KB | {artifact.content_type}
                        </p>
                      </div>
                      <span className="rounded-full border border-white/10 bg-black/20 px-3 py-1 text-[11px] font-medium uppercase tracking-[0.16em] text-slate-300">
                        {artifact.quote_ids.length > 0 ? `Quote ${artifact.quote_ids[0]}` : "Stored"}
                      </span>
                    </div>
                    {artifact.extracted_text ? (
                      <p className="mt-3 line-clamp-5 whitespace-pre-wrap text-xs leading-6 text-slate-400">
                        {artifact.extracted_text}
                      </p>
                    ) : (
                      <p className="mt-3 text-xs text-slate-500">
                        No extractable text was found in this artifact.
                      </p>
                    )}
                  </div>
                ))
              )}
            </div>
          </section>
        </div>
      </div>
    </div>
  );
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-2xl border border-white/10 bg-black/20 px-4 py-3">
      <p className="text-xs font-semibold uppercase tracking-[0.16em] text-slate-500">{label}</p>
      <p className="mt-2 text-base font-semibold text-white">{value}</p>
    </div>
  );
}

function formatMoney(value: number | null | undefined) {
  if (value === null || value === undefined) {
    return "--";
  }

  return `$${value.toLocaleString()}`;
}
