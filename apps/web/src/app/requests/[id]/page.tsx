import Link from "next/link";
import { ArrowLeft, CarFront, MessagesSquare } from "lucide-react";
import MessageAction from "@/components/MessageAction";
import { getApiUrl } from "@/lib/api";
import type {
  ConversationRecord,
  VehicleRequestSummary,
} from "@/lib/types";

export const dynamic = "force-dynamic";

async function getRequestDetail(id: string) {
  try {
    const res = await fetch(getApiUrl(`/api/vehicle-requests/${id}`), { cache: "no-store" });
    if (!res.ok) return null;
    return (await res.json()) as VehicleRequestSummary;
  } catch (error) {
    console.error("Failed to fetch request detail:", error);
    return null;
  }
}

async function getRequestConversations(id: string) {
  try {
    const res = await fetch(getApiUrl(`/api/vehicle-requests/${id}/conversations`), { cache: "no-store" });
    if (!res.ok) return [];
    return (await res.json()) as ConversationRecord[];
  } catch (error) {
    console.error("Failed to fetch conversations:", error);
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

  if (!request) {
    return (
      <div className="py-20 text-center">
        <h2 className="mb-4 text-2xl font-bold">Request Not Found</h2>
        <Link href="/" className="text-[var(--brand-teal)] hover:underline">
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
    <div className="mx-auto max-w-5xl space-y-8 animate-in fade-in slide-in-from-bottom-4 duration-1000">
      <Link href="/" className="inline-flex items-center text-sm font-medium text-slate-400 transition hover:text-white">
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
            Target OTD: <span className="text-white">${request.target_otd.toLocaleString()}</span> • Mode:{" "}
            <span className="capitalize text-white">{request.finance_mode}</span>
          </p>
        </div>
        <div className="rounded-full border border-[var(--brand-teal)]/20 bg-[var(--brand-teal)]/10 px-4 py-2 text-sm font-medium capitalize text-[var(--brand-teal)]">
          Status: {request.status.replace(/_/g, " ")}
        </div>
      </header>

      <div className="mt-8 grid grid-cols-1 gap-8 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          <h2 className="flex items-center gap-2 text-2xl font-semibold">
            <MessagesSquare className="h-6 w-6 text-slate-400" />
            Active Negotiations
          </h2>

          {conversations.length === 0 ? (
            <div className="rounded-[1.5rem] border border-white/10 bg-[rgba(15,23,42,0.78)] p-8 text-center backdrop-blur-sm">
              <p className="text-slate-300">No active conversations yet.</p>
              <p className="mt-2 text-sm text-slate-500">The agent is sourcing dealers.</p>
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
          <h2 className="text-2xl font-semibold">Leaderboard</h2>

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
        </div>
      </div>
    </div>
  );
}
