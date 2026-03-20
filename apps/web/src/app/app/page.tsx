import type { ReactNode } from "react";
import { cookies } from "next/headers";
import { ArrowUpRight, CalendarClock, CarFront, FileText, ShieldCheck } from "lucide-react";
import Link from "next/link";
import ApprovalCard from "@/components/ApprovalCard";
import RequestBootstrapAction from "@/components/RequestBootstrapAction";
import { BUYER_SESSION_COOKIE, getBuyerSession } from "@/lib/buyer-auth";
import { getOperatorSession, OPERATOR_SESSION_COOKIE } from "@/lib/operator-auth";
import { formatRequestSearchArea, formatRequestStatusLabel } from "@/lib/request-status";
import { fetchApiJson } from "@/lib/server-api";
import type { ApprovalRecord, DashboardStats, VehicleRequestSummary } from "@/lib/types";

export const dynamic = "force-dynamic";

async function getStats() {
  try {
    return await fetchApiJson<DashboardStats>("/api/dashboard/stats");
  } catch (error) {
    console.error("Failed to fetch stats:", error);
    return null;
  }
}

async function getRequests() {
  try {
    return (await fetchApiJson<VehicleRequestSummary[]>("/api/vehicle-requests")) ?? [];
  } catch (error) {
    console.error("Failed to fetch requests:", error);
    return [];
  }
}

async function getApprovals() {
  try {
    return (await fetchApiJson<ApprovalRecord[]>("/api/approvals")) ?? [];
  } catch (error) {
    console.error("Failed to fetch approvals:", error);
    return [];
  }
}

export default async function DashboardPage() {
  const cookieStore = await cookies();
  const operatorSession = await getOperatorSession(cookieStore.get(OPERATOR_SESSION_COOKIE)?.value);
  const buyerSession = await getBuyerSession(cookieStore.get(BUYER_SESSION_COOKIE)?.value);
  const stats = (await getStats()) ?? {
    active_requests: 0,
    pending_approvals: 0,
    quotes_received: 0,
    last_activity: "N/A",
  };
  const requests = await getRequests();
  const approvals = await getApprovals();

  if (operatorSession) {
    return (
      <OperatorDashboard
        approvals={approvals}
        buyerSessionPresent={Boolean(buyerSession)}
        requests={requests}
        stats={stats}
      />
    );
  }

  return (
    <div className="space-y-8 animate-in fade-in slide-in-from-bottom-4 duration-1000">
      <header className="grid gap-6 rounded-[2rem] border border-white/10 bg-[linear-gradient(135deg,rgba(15,23,42,0.96),rgba(18,181,203,0.18))] p-8 shadow-[0_24px_80px_rgba(7,20,42,0.32)] lg:grid-cols-[1.4fr_0.8fr]">
        <div>
          <p className="mb-3 text-xs font-semibold uppercase tracking-[0.28em] text-[var(--brand-teal)]">
            Deal Rescue buyer dashboard
          </p>
          <h1 className="mb-4 text-4xl font-bold tracking-tight text-white sm:text-5xl">
            Let AI pressure the dealership. You keep the approvals.
          </h1>
          <p className="max-w-2xl text-lg leading-8 text-slate-300">
            OTDZEN ranks quotes on clean out-the-door value, rescues messy dealer offers into a
            comparable table, and keeps every risky action behind an approval gate.
          </p>
          <div className="mt-6 flex flex-wrap gap-3 text-sm text-slate-200">
            <span className="rounded-full border border-white/10 bg-white/5 px-3 py-1.5">Clean OTD compare table</span>
            <span className="rounded-full border border-white/10 bg-white/5 px-3 py-1.5">Deterministic target strategy</span>
            <span className="rounded-full border border-white/10 bg-white/5 px-3 py-1.5">Deposits and identity stay gated</span>
          </div>
        </div>

        <div className="rounded-[1.5rem] border border-white/10 bg-[rgba(7,20,42,0.72)] p-6">
          <p className="text-sm font-semibold uppercase tracking-[0.22em] text-slate-400">
            Current motion
          </p>
          <div className="mt-6 space-y-4">
            <div className="flex items-center justify-between rounded-2xl border border-white/10 bg-white/5 px-4 py-3">
              <span className="text-sm text-slate-300">Active vehicle requests</span>
              <span className="text-2xl font-semibold text-white">{stats.active_requests}</span>
            </div>
            <div className="flex items-center justify-between rounded-2xl border border-white/10 bg-white/5 px-4 py-3">
              <span className="text-sm text-slate-300">Quotes rescued</span>
              <span className="text-2xl font-semibold text-white">{stats.quotes_received}</span>
            </div>
            <div className="flex items-center justify-between rounded-2xl border border-[var(--brand-teal)]/25 bg-[var(--brand-teal)]/10 px-4 py-3">
              <span className="text-sm text-slate-100">Pending approvals</span>
              <span className="text-2xl font-semibold text-white">{stats.pending_approvals}</span>
            </div>
          </div>
        </div>
      </header>

      <div className="grid grid-cols-1 gap-6 md:grid-cols-4">
        <StatCard icon={<CarFront className="h-5 w-5 text-[var(--brand-teal)]" />} title="Active Requests" value={stats.active_requests.toString()} />
        <StatCard icon={<ShieldCheck className="h-5 w-5 text-emerald-300" />} title="Pending Approvals" value={stats.pending_approvals.toString()} alert={stats.pending_approvals > 0} />
        <StatCard icon={<FileText className="h-5 w-5 text-sky-300" />} title="Quotes Rescued" value={stats.quotes_received.toString()} />
        <StatCard icon={<CalendarClock className="h-5 w-5 text-amber-300" />} title="Last Activity" value={stats.last_activity} />
      </div>

      <div className="mt-8 grid grid-cols-1 gap-8 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          <div className="flex items-center justify-between gap-4">
            <div>
              <h2 className="text-2xl font-semibold">Vehicle Requests</h2>
              <p className="mt-1 text-sm text-slate-400">
                Start with a precise target and let the agent handle outreach, quote rescue, and follow-up.
              </p>
            </div>
            <Link
              href="/app/requests/new"
              className="inline-flex items-center gap-2 rounded-full border border-[var(--brand-teal)]/40 bg-[var(--brand-teal)]/12 px-4 py-2 text-sm font-medium text-white transition hover:bg-[var(--brand-teal)]/18"
            >
              Create request
              <ArrowUpRight className="h-4 w-4" />
            </Link>
          </div>

          {requests.length === 0 ? (
            <div className="rounded-[1.5rem] border border-white/10 bg-[rgba(15,23,42,0.75)] p-8 text-center backdrop-blur-sm">
              <p className="text-slate-300">No active requests found.</p>
              <p className="mt-2 text-sm text-slate-500">Create a new request to start the Deal Rescue flow.</p>
            </div>
          ) : (
            <div className="overflow-hidden rounded-[1.5rem] border border-white/10 bg-[rgba(15,23,42,0.76)] backdrop-blur-sm">
              {requests.map((request) => (
                <div
                  key={request.id}
                  className="border-b border-white/5 p-6 transition hover:bg-white/[0.03]"
                >
                  <Link href={`/app/requests/${request.id}`} prefetch={false} className="block">
                    <div className="mb-4 flex items-start justify-between gap-4">
                      <div>
                        <h3 className="text-xl font-bold text-white">
                          {request.year_range ?? "New"} {request.make} {request.model} {request.trim}
                        </h3>
                        <p className="text-sm text-slate-400">
                          Target OTD: ${request.target_otd.toLocaleString()} | {request.finance_mode}
                        </p>
                        <p className="mt-1 text-sm text-slate-500">
                          {formatRequestSearchArea(request) ?? "Search area not set"}
                        </p>
                        {request.status_note ? (
                          <p className="mt-2 max-w-2xl text-sm text-slate-300">{request.status_note}</p>
                        ) : null}
                      </div>
                      <span className="inline-flex shrink-0 items-center rounded-full border border-[var(--brand-teal)]/20 bg-[var(--brand-teal)]/10 px-2.5 py-0.5 text-xs font-medium capitalize text-[var(--brand-teal)]">
                        {formatRequestStatusLabel(request.status)}
                      </span>
                    </div>

                    <div className="flex space-x-6 text-sm">
                      <div className="flex flex-col">
                        <span className="text-slate-500">Dealers Contacted</span>
                        <span className="font-medium text-white">{request.dealers_contacted || 0}</span>
                      </div>
                      <div className="flex flex-col">
                        <span className="text-slate-500">Best Clean OTD</span>
                        <span className={`font-medium ${request.best_clean_otd ? "text-emerald-300" : "text-slate-400"}`}>
                          {request.best_clean_otd ? `$${request.best_clean_otd.toLocaleString()}` : "Pending"}
                        </span>
                      </div>
                    </div>
                  </Link>

                  {request.retry_sourcing_available ? (
                    <div className="mt-4 flex flex-col items-start gap-3 rounded-2xl border border-amber-300/15 bg-amber-300/10 px-4 py-3 text-sm text-amber-100 sm:flex-row sm:items-center sm:justify-between">
                      <p>Matching dealer contacts are available now. Retry sourcing to start quote outreach.</p>
                      <RequestBootstrapAction requestId={request.id} compact />
                    </div>
                  ) : null}
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="space-y-6">
          <h2 className="text-2xl font-semibold">Approval Center</h2>

          {approvals.length === 0 ? (
            <div className="rounded-[1.5rem] border border-white/10 bg-[rgba(15,23,42,0.72)] p-8 text-center text-sm text-slate-500 backdrop-blur-sm">
              All clear. No pending actions require your attention right now.
            </div>
          ) : (
            approvals.map((approval) => <ApprovalCard key={approval.id} approval={approval} />)
          )}
        </div>
      </div>
    </div>
  );
}

function OperatorDashboard({
  stats,
  requests,
  approvals,
  buyerSessionPresent,
}: {
  stats: DashboardStats;
  requests: VehicleRequestSummary[];
  approvals: ApprovalRecord[];
  buyerSessionPresent: boolean;
}) {
  return (
    <div className="space-y-8 animate-in fade-in slide-in-from-bottom-4 duration-1000">
      <header className="grid gap-6 rounded-[2rem] border border-white/10 bg-[linear-gradient(135deg,rgba(15,23,42,0.96),rgba(18,181,203,0.18))] p-8 shadow-[0_24px_80px_rgba(7,20,42,0.32)] lg:grid-cols-[1.35fr_0.85fr]">
        <div>
          <p className="mb-3 text-xs font-semibold uppercase tracking-[0.28em] text-[var(--brand-teal)]">
            Internal operations dashboard
          </p>
          <h1 className="mb-4 text-4xl font-bold tracking-tight text-white sm:text-5xl">
            Monitor request coverage, outreach, and approvals across the live queue.
          </h1>
          <p className="max-w-2xl text-lg leading-8 text-slate-300">
            Staff mode exposes all active vehicle requests, the current quote pipeline, and the
            approval backlog without buyer-only framing.
          </p>
          <div className="mt-6 flex flex-wrap gap-3 text-sm text-slate-200">
            <span className="rounded-full border border-white/10 bg-white/5 px-3 py-1.5">
              Multi-request oversight
            </span>
            <span className="rounded-full border border-white/10 bg-white/5 px-3 py-1.5">
              Dealer coverage recovery
            </span>
            <span className="rounded-full border border-white/10 bg-white/5 px-3 py-1.5">
              Approval queue visibility
            </span>
          </div>
          {buyerSessionPresent ? (
            <p className="mt-4 text-sm text-amber-100">
              Buyer cookies are present in this browser, but operator mode is now overriding buyer
              scoping for all `/app` API reads.
            </p>
          ) : null}
        </div>

        <div className="rounded-[1.5rem] border border-white/10 bg-[rgba(7,20,42,0.72)] p-6">
          <p className="text-sm font-semibold uppercase tracking-[0.22em] text-slate-400">
            Live status
          </p>
          <div className="mt-6 space-y-4">
            <div className="flex items-center justify-between rounded-2xl border border-white/10 bg-white/5 px-4 py-3">
              <span className="text-sm text-slate-300">Active requests</span>
              <span className="text-2xl font-semibold text-white">{stats.active_requests}</span>
            </div>
            <div className="flex items-center justify-between rounded-2xl border border-white/10 bg-white/5 px-4 py-3">
              <span className="text-sm text-slate-300">Quotes rescued</span>
              <span className="text-2xl font-semibold text-white">{stats.quotes_received}</span>
            </div>
            <div className="flex items-center justify-between rounded-2xl border border-[var(--brand-teal)]/25 bg-[var(--brand-teal)]/10 px-4 py-3">
              <span className="text-sm text-slate-100">Pending approvals</span>
              <span className="text-2xl font-semibold text-white">{stats.pending_approvals}</span>
            </div>
          </div>
        </div>
      </header>

      <div className="grid grid-cols-1 gap-6 md:grid-cols-4">
        <StatCard
          icon={<CarFront className="h-5 w-5 text-[var(--brand-teal)]" />}
          title="Active Requests"
          value={stats.active_requests.toString()}
        />
        <StatCard
          icon={<ShieldCheck className="h-5 w-5 text-emerald-300" />}
          title="Pending Approvals"
          value={stats.pending_approvals.toString()}
          alert={stats.pending_approvals > 0}
        />
        <StatCard
          icon={<FileText className="h-5 w-5 text-sky-300" />}
          title="Quotes Rescued"
          value={stats.quotes_received.toString()}
        />
        <StatCard
          icon={<CalendarClock className="h-5 w-5 text-amber-300" />}
          title="Last Activity"
          value={stats.last_activity}
        />
      </div>

      <div className="mt-8 grid grid-cols-1 gap-8 lg:grid-cols-3">
        <div className="space-y-6 lg:col-span-2">
          <div className="flex items-center justify-between gap-4">
            <div>
              <h2 className="text-2xl font-semibold">Live Requests</h2>
              <p className="mt-1 text-sm text-slate-400">
                Review coverage gaps, open request detail, and trigger sourcing recovery where
                needed.
              </p>
            </div>
            <Link
              href="/app/dealers"
              className="inline-flex items-center gap-2 rounded-full border border-[var(--brand-teal)]/40 bg-[var(--brand-teal)]/12 px-4 py-2 text-sm font-medium text-white transition hover:bg-[var(--brand-teal)]/18"
            >
              Open dealer registry
              <ArrowUpRight className="h-4 w-4" />
            </Link>
          </div>

          {requests.length === 0 ? (
            <div className="rounded-[1.5rem] border border-white/10 bg-[rgba(15,23,42,0.75)] p-8 text-center backdrop-blur-sm">
              <p className="text-slate-300">No active requests found.</p>
              <p className="mt-2 text-sm text-slate-500">
                Buyer intake has not created any active Deal Rescue requests yet.
              </p>
            </div>
          ) : (
            <div className="overflow-hidden rounded-[1.5rem] border border-white/10 bg-[rgba(15,23,42,0.76)] backdrop-blur-sm">
              {requests.map((request) => (
                <div
                  key={request.id}
                  className="border-b border-white/5 p-6 transition hover:bg-white/[0.03]"
                >
                  <Link href={`/app/requests/${request.id}`} className="block">
                    <div className="mb-4 flex items-start justify-between gap-4">
                      <div>
                        <h3 className="text-xl font-bold text-white">
                          {request.year_range ?? "New"} {request.make} {request.model} {request.trim}
                        </h3>
                        <p className="text-sm text-slate-400">
                          Target OTD: ${request.target_otd.toLocaleString()} | {request.finance_mode}
                        </p>
                        <p className="mt-1 text-sm text-slate-500">
                          {formatRequestSearchArea(request) ?? "Search area not set"}
                        </p>
                        {request.status_note ? (
                          <p className="mt-2 max-w-2xl text-sm text-slate-300">{request.status_note}</p>
                        ) : null}
                      </div>
                      <span className="inline-flex shrink-0 items-center rounded-full border border-[var(--brand-teal)]/20 bg-[var(--brand-teal)]/10 px-2.5 py-0.5 text-xs font-medium capitalize text-[var(--brand-teal)]">
                        {formatRequestStatusLabel(request.status)}
                      </span>
                    </div>

                    <div className="flex space-x-6 text-sm">
                      <div className="flex flex-col">
                        <span className="text-slate-500">Dealers Contacted</span>
                        <span className="font-medium text-white">{request.dealers_contacted || 0}</span>
                      </div>
                      <div className="flex flex-col">
                        <span className="text-slate-500">Best Clean OTD</span>
                        <span
                          className={`font-medium ${
                            request.best_clean_otd ? "text-emerald-300" : "text-slate-400"
                          }`}
                        >
                          {request.best_clean_otd
                            ? `$${request.best_clean_otd.toLocaleString()}`
                            : "Pending"}
                        </span>
                      </div>
                    </div>
                  </Link>

                  {request.retry_sourcing_available ? (
                    <div className="mt-4 flex flex-col items-start gap-3 rounded-2xl border border-amber-300/15 bg-amber-300/10 px-4 py-3 text-sm text-amber-100 sm:flex-row sm:items-center sm:justify-between">
                      <p>Matching dealer contacts are available now. Retry sourcing to restart outreach.</p>
                      <RequestBootstrapAction requestId={request.id} compact />
                    </div>
                  ) : null}
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="space-y-6">
          <h2 className="text-2xl font-semibold">Approval Queue</h2>

          {approvals.length === 0 ? (
            <div className="rounded-[1.5rem] border border-white/10 bg-[rgba(15,23,42,0.72)] p-8 text-center text-sm text-slate-500 backdrop-blur-sm">
              No pending approvals are blocking the current queue.
            </div>
          ) : (
            approvals.map((approval) => <ApprovalCard key={approval.id} approval={approval} />)
          )}
        </div>
      </div>
    </div>
  );
}

function StatCard({
  icon,
  title,
  value,
  alert = false,
}: {
  icon: ReactNode;
  title: string;
  value: string;
  alert?: boolean;
}) {
  return (
    <div
      className={`flex items-center gap-4 rounded-[1.25rem] border bg-[rgba(15,23,42,0.66)] p-5 backdrop-blur-md transition-all duration-300 hover:bg-[rgba(15,23,42,0.84)] ${
        alert
          ? "border-amber-300/35 shadow-[0_0_18px_rgba(253,230,138,0.12)]"
          : "border-white/10"
      }`}
    >
      <div className={`rounded-2xl p-3 ${alert ? "bg-amber-300/10" : "bg-white/5"}`}>
        {icon}
      </div>
      <div>
        <p className="text-sm font-medium text-slate-400">{title}</p>
        <p className="font-outfit text-2xl font-bold text-white">{value}</p>
      </div>
    </div>
  );
}
