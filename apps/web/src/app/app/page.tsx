import { cookies } from "next/headers";
import type { ReactNode } from "react";
import { Sparkles } from "lucide-react";
import ApprovalCard from "@/components/ApprovalCard";
import ArchiveRequestAction from "@/components/ArchiveRequestAction";
import LocalTimestamp from "@/components/LocalTimestamp";
import RequestBootstrapAction from "@/components/RequestBootstrapAction";
import { dashboardCopy } from "@/content/marketingCopy";
import { BUYER_SESSION_COOKIE, getBuyerSession } from "@/lib/buyer-auth";
import { isInternalBuyerRecord, isInternalRequestRecord } from "@/lib/internal-records";
import { getOperatorSession, OPERATOR_SESSION_COOKIE } from "@/lib/operator-auth";
import { formatRequestSearchArea, formatRequestStatusLabel } from "@/lib/request-status";
import { fetchApiJson } from "@/lib/server-api";
import type { ApprovalRecord, BuyerProfile, DashboardStats, StrategyResponse, VehicleRequestSummary } from "@/lib/types";
import { ButtonLink, MetricStrip, SectionHeader, StatusChip, Surface } from "@otdzen/ui";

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

async function getRequestStrategy(requestId: number | null) {
  if (!requestId) {
    return null;
  }
  try {
    return await fetchApiJson<StrategyResponse>(`/api/vehicle-requests/${requestId}/strategy`);
  } catch (error) {
    console.error("Failed to fetch request strategy:", error);
    return null;
  }
}

async function getRecentBuyers() {
  try {
    return (await fetchApiJson<BuyerProfile[]>("/api/buyers?limit=8")) ?? [];
  } catch (error) {
    console.error("Failed to fetch recent buyers:", error);
    return [];
  }
}

export default async function DashboardPage() {
  const cookieStore = await cookies();
  const operatorSessionPromise = getOperatorSession(cookieStore.get(OPERATOR_SESSION_COOKIE)?.value);
  const buyerSessionPromise = getBuyerSession(cookieStore.get(BUYER_SESSION_COOKIE)?.value);
  const statsPromise = getStats();
  const requestsPromise = getRequests();
  const approvalsPromise = getApprovals();
  const [operatorSession, buyerSession, statsResult, requests, approvals] = await Promise.all([
    operatorSessionPromise,
    buyerSessionPromise,
    statsPromise,
    requestsPromise,
    approvalsPromise,
  ]);
  const recentBuyers = operatorSession ? await getRecentBuyers() : [];
  const stats = statsResult ?? {
    active_requests: 0,
    pending_approvals: 0,
    quotes_received: 0,
    last_activity: "N/A",
  };
  const featuredRequestStrategy = !operatorSession && requests[0] ? await getRequestStrategy(requests[0].id) : null;
  const visibleRecentBuyers = recentBuyers.filter((buyer) => !isInternalBuyerRecord(buyer));
  const visibleOperatorRequests = requests.filter((request) => !isInternalRequestRecord(request));

  if (operatorSession) {
    return (
      <OperatorDashboard
        stats={stats}
        requests={visibleOperatorRequests}
        approvals={approvals}
        buyerSessionPresent={Boolean(buyerSession)}
        recentBuyers={visibleRecentBuyers}
        hiddenRecentBuyerCount={recentBuyers.length - visibleRecentBuyers.length}
        hiddenRequestCount={requests.length - visibleOperatorRequests.length}
      />
    );
  }

  return (
    <BuyerDashboard
      stats={stats}
      requests={requests}
      approvals={approvals}
      buyerName={buyerSession?.legalName ?? null}
      featuredStrategy={featuredRequestStrategy}
    />
  );
}

function BuyerDashboard({
  stats,
  requests,
  approvals,
  buyerName,
  featuredStrategy,
}: {
  stats: DashboardStats;
  requests: VehicleRequestSummary[];
  approvals: ApprovalRecord[];
  buyerName: string | null;
  featuredStrategy: StrategyResponse | null;
}) {
  const featuredRequest = requests[0] ?? null;

  return (
    <div className="space-y-6">
      <TodayPanel
        label="Deal activity"
        title={featuredRequest ? formatVehicleRequestLabel(featuredRequest) : "No active request yet"}
        description={
          featuredRequest
            ? `${formatRequestSearchArea(featuredRequest) ?? "Search area not set"} with ${featuredRequest.dealers_contacted || 0} dealer conversation${featuredRequest.dealers_contacted === 1 ? "" : "s"} active.`
            : dashboardCopy.emptyBody
        }
        summary={[
          {
            label: "Best clean OTD",
            value: featuredRequest?.best_clean_otd ? formatMoney(featuredRequest.best_clean_otd) : "Pending",
            action: featuredRequest ? "View compare" : "Start",
          },
          {
            label: "Approvals",
            value: stats.pending_approvals > 0 ? `${stats.pending_approvals} pending` : "None pending",
            action: "View",
          },
        ]}
      />

      <OverviewHeader
        title="Your overview"
        filters={["Active request", "Clean OTD", "Approvals"]}
        actions={
          <>
            <ButtonLink href={dashboardCopy.primaryAction.href} size="sm">
              {dashboardCopy.primaryAction.label}
            </ButtonLink>
            <ButtonLink href={featuredRequest ? `/app/requests/${featuredRequest.id}` : dashboardCopy.secondaryAction.href} tone="secondary" size="sm">
              {featuredRequest ? "Open request" : dashboardCopy.secondaryAction.label}
            </ButtonLink>
          </>
        }
      />

      <MetricStrip
        items={[
          {
            label: "Current request",
            value: featuredRequest ? `${featuredRequest.make} ${featuredRequest.model}` : "No request yet",
            detail: featuredRequest ? featuredRequest.trim : dashboardCopy.emptyHeading,
            emphasis: "accent",
          },
          {
            label: "Best clean OTD",
            value: featuredRequest?.best_clean_otd ? formatMoney(featuredRequest.best_clean_otd) : "Pending",
            detail: featuredRequest ? "Across the latest comparable offers." : "Waiting for inbound quotes.",
          },
          {
            label: "Dealers active",
            value: featuredRequest ? `${featuredRequest.dealers_contacted || 0}` : "0",
            detail: "Live dealer conversations attached to your request.",
          },
          {
            label: "Approvals pending",
            value: `${stats.pending_approvals}`,
            detail:
              stats.pending_approvals > 0
                ? "One obvious next step is waiting for you."
                : "Nothing high-risk is blocked right now.",
            emphasis: stats.pending_approvals > 0 ? "accent" : "default",
          },
        ]}
      />

      <div className="grid gap-6 2xl:grid-cols-[1.15fr_0.85fr]">
        <Surface tone="default" padding="lg">
          <SectionHeader
            eyebrow="Mission control"
            title={buyerName ? `${buyerName}, here is where the deal stands.` : "Here is where the deal stands."}
            description="OTDZEN keeps the active request, negotiation progress, and the next buyer decision in one place instead of spreading them across dealer emails."
          />
          {featuredRequest ? (
            <div className="mt-8 grid gap-4 2xl:grid-cols-[1.15fr_0.85fr]">
              <Surface tone="muted" padding="md" className="rounded-[1.5rem]">
                <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
                  Best offer summary
                </p>
                <h2 className="mt-3 text-2xl font-semibold text-[var(--brand-navy)]">
                  {formatVehicleRequestLabel(featuredRequest)}
                </h2>
                <p className="mt-2 text-sm leading-7 text-[var(--brand-slate)]">
                  {formatRequestSearchArea(featuredRequest) ?? "Search area not set"} • {featuredRequest.finance_mode}
                </p>
                <div className="mt-6 grid auto-rows-fr grid-cols-[repeat(auto-fit,minmax(15rem,1fr))] gap-3">
                  <MetricCard
                    label="Target OTD"
                    value={formatMoney(featuredRequest.target_otd)}
                    detail="The threshold your request is anchored around."
                  />
                  <MetricCard
                    label="Walk-away"
                    value={featuredStrategy ? formatMoney(featuredStrategy.walk_away_threshold) : formatMoney(featuredRequest.walk_away_otd)}
                    detail="The ceiling where the deal stops being worth it."
                  />
                  <MetricCard
                    label="Next counter"
                    value={featuredStrategy ? formatMoney(featuredStrategy.recommended_next_counter) : "Pending"}
                    detail="The next deterministic move, not a gut-feel number."
                  />
                  <MetricCard
                    label="Best clean offer"
                    value={featuredRequest.best_clean_otd ? formatMoney(featuredRequest.best_clean_otd) : "Pending"}
                    detail="Only comparable offers count."
                  />
                </div>
              </Surface>

              <Surface tone="accent" padding="md" className="rounded-[1.5rem]">
                <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
                  Next best action
                </p>
                <h3 className="mt-3 text-xl font-semibold text-[var(--brand-navy)]">
                  {approvals.length > 0 ? "Review the pending approval." : "Open the compare board."}
                </h3>
                <p className="mt-3 text-sm leading-7 text-[var(--brand-slate)]">
                  {approvals.length > 0
                    ? approvals[0].summary
                    : "The compare board is the fastest way to verify which quote is actually winning on clean OTD."}
                </p>
                <div className="mt-6 flex flex-wrap gap-3">
                  <ButtonLink
                    href={approvals.length > 0 ? "/app/activity" : `/app/compare?request_id=${featuredRequest.id}`}
                    size="sm"
                  >
                    {approvals.length > 0 ? "Review approvals" : "Open compare"}
                  </ButtonLink>
                  <ButtonLink href={`/app/requests/${featuredRequest.id}`} tone="secondary" size="sm">
                    View request
                  </ButtonLink>
                </div>
              </Surface>
            </div>
          ) : (
            <div className="mt-8 rounded-[1.5rem] border border-dashed border-[var(--border-soft)] bg-white px-6 py-10">
              <p className="text-lg font-semibold text-[var(--brand-navy)]">{dashboardCopy.emptyHeading}</p>
              <p className="mt-3 max-w-2xl text-sm leading-7 text-[var(--brand-slate)]">
                {dashboardCopy.emptyBody}
              </p>
              <div className="mt-6 flex flex-wrap gap-3">
                <ButtonLink href={dashboardCopy.primaryAction.href} size="sm">
                  {dashboardCopy.primaryAction.label}
                </ButtonLink>
                <ButtonLink href={dashboardCopy.secondaryAction.href} tone="secondary" size="sm">
                  {dashboardCopy.secondaryAction.label}
                </ButtonLink>
              </div>
            </div>
          )}
        </Surface>

        <Surface id="approval-center" tone="default" padding="lg">
          <SectionHeader
            eyebrow="Approval center"
            title="Buyer approvals"
            description="Quiet, explicit approval requests instead of alarming dashboard noise."
          />
          <div className="mt-6 space-y-4">
            {approvals.length === 0 ? (
              <div className="rounded-[1.4rem] border border-[var(--border-soft)] bg-[var(--surface-muted)] px-5 py-6 text-sm leading-7 text-[var(--brand-slate)]">
                No pending actions require your attention right now.
              </div>
            ) : (
              approvals.map((approval) => <ApprovalCard key={approval.id} approval={approval} />)
            )}
          </div>
        </Surface>
      </div>

      <div className="grid gap-6 2xl:grid-cols-[1.2fr_0.8fr]">
        <Surface id="active-requests" tone="default" padding="lg">
          <SectionHeader
            eyebrow="Requests"
            title="Active requests"
            description="Every request keeps the vehicle, status, and best clean OTD easy to scan."
            actions={
              <>
                <ButtonLink href="/app/requests" tone="secondary" size="sm">
                  View all
                </ButtonLink>
                <ButtonLink href="/app/requests/new" tone="secondary" size="sm">
                  Create request
                </ButtonLink>
              </>
            }
          />
          <div className="mt-8 space-y-4">
            {requests.length === 0 ? (
              <div className="rounded-[1.4rem] border border-dashed border-[var(--border-soft)] bg-[var(--surface-muted)] px-5 py-6 text-sm leading-7 text-[var(--brand-slate)]">
                {dashboardCopy.emptyBody}
              </div>
            ) : (
              requests.map((request) => <RequestCard key={request.id} request={request} operatorMode={false} />)
            )}
          </div>
        </Surface>

        <Surface tone="muted" padding="lg">
          <SectionHeader
            eyebrow="Progress"
            title="Request timeline"
            description={
              featuredRequest
                ? "Live milestones for the current request, including quote normalization and approval state."
                : "Start a request to populate sourcing, quote, and approval milestones."
            }
          />
          <div className="mt-8 space-y-4">
            <TimelineItem
              title="Request created"
              body={featuredRequest ? formatVehicleRequestLabel(featuredRequest) : "Start a request to open the workflow."}
            />
            <TimelineItem
              title="Quotes normalized"
              body={
                featuredRequest?.best_clean_otd
                  ? `Comparable pricing is now on the board for this request, with the best clean OTD at ${formatMoney(featuredRequest.best_clean_otd)}.`
                  : "No normalized quotes have arrived for this request yet."
              }
            />
            <TimelineItem
              title="Approval state"
              body={
                stats.pending_approvals > 0
                  ? `${stats.pending_approvals} approval${stats.pending_approvals === 1 ? "" : "s"} waiting for review.`
                  : "No approval bottlenecks are open."
              }
            />
          </div>
        </Surface>
      </div>
    </div>
  );
}

function OperatorDashboard({
  stats,
  requests,
  approvals,
  buyerSessionPresent,
  recentBuyers,
  hiddenRecentBuyerCount,
  hiddenRequestCount,
}: {
  stats: DashboardStats;
  requests: VehicleRequestSummary[];
  approvals: ApprovalRecord[];
  buyerSessionPresent: boolean;
  recentBuyers: BuyerProfile[];
  hiddenRecentBuyerCount: number;
  hiddenRequestCount: number;
}) {
  const featuredRequest = requests[0] ?? null;
  const latestActivityValue =
    !stats.last_activity || stats.last_activity === "No activity yet" || stats.last_activity === "N/A" ? (
      stats.last_activity
    ) : (
      <LocalTimestamp value={stats.last_activity} fallback="No activity yet" />
    );

  return (
    <div className="space-y-6">
      <TodayPanel
        label="Operations activity"
        title={`${stats.active_requests} live request${stats.active_requests === 1 ? "" : "s"}`}
        description="Monitor coverage, quote intake, and approval bottlenecks without switching views."
        summary={[
          {
            label: "Quotes rescued",
            value: `${stats.quotes_received}`,
            action: "Review",
          },
          {
            label: "Approvals",
            value: stats.pending_approvals > 0 ? `${stats.pending_approvals} pending` : "None pending",
            action: "View",
          },
        ]}
      />

      <OverviewHeader
        title="Your overview"
        filters={["Last 7 days", "Live queue", "Previous period"]}
        actions={
          <>
            <ButtonLink href="/app/dealers" tone="secondary" size="sm">
              Add
            </ButtonLink>
            <ButtonLink href="/app/operators" tone="secondary" size="sm">
              Edit
            </ButtonLink>
          </>
        }
      />

      <MetricStrip
        items={[
          {
            label: "Live queue",
            value: `${stats.active_requests}`,
            detail: "Requests currently visible to operations.",
            emphasis: "accent",
          },
          {
            label: "Quotes rescued",
            value: `${stats.quotes_received}`,
            detail: "Inbound quotes normalized into comparable math.",
          },
          {
            label: "Approvals pending",
            value: `${stats.pending_approvals}`,
            detail: "High-risk actions currently awaiting human review.",
            emphasis: stats.pending_approvals > 0 ? "accent" : "default",
          },
          {
            label: "Latest activity",
            value: latestActivityValue,
            detail: buyerSessionPresent ? "Buyer cookies are present in this browser." : "Operator mode is fully active.",
            key: "latest-activity",
          },
        ]}
      />

      <div className="grid gap-6 2xl:grid-cols-[1.15fr_0.85fr]">
        <Surface tone="default" padding="lg">
          <SectionHeader
            eyebrow="Overview"
            title="Current operations focus"
            description="Staff mode emphasizes coverage, request health, and approval bottlenecks without using the consumer-facing marketing language."
          />
          <div className="mt-8 grid gap-4 2xl:grid-cols-[1.15fr_0.85fr]">
            <Surface tone="muted" padding="md" className="rounded-[1.5rem]">
              <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
                Queue summary
              </p>
              <h2 className="mt-3 text-2xl font-semibold text-[var(--brand-navy)]">
                {featuredRequest ? formatVehicleRequestLabel(featuredRequest) : "No active request in queue"}
              </h2>
              <p className="mt-2 text-sm leading-7 text-[var(--brand-slate)]">
                {featuredRequest
                  ? featuredRequest.status_note ?? formatRequestSearchArea(featuredRequest) ?? "Request detail available."
                  : "Buyer intake has not created an active request yet."}
              </p>
            </Surface>

            <Surface tone="accent" padding="md" className="rounded-[1.5rem]">
              <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
                Next best action
              </p>
              <h3 className="mt-3 text-xl font-semibold text-[var(--brand-navy)]">
                {stats.pending_approvals > 0 ? "Clear approvals or diagnose blockers." : "Review live coverage."}
              </h3>
              <p className="mt-3 text-sm leading-7 text-[var(--brand-slate)]">
                {stats.pending_approvals > 0
                  ? "The approval queue is the fastest way to unblock progression."
                  : "If the queue is clear, dealer coverage and quote quality become the next operational bottleneck."}
              </p>
              <div className="mt-6 flex flex-wrap gap-3">
                <ButtonLink href="/app/activity" size="sm">
                  Open audit
                </ButtonLink>
                <ButtonLink href="/app/dealers" tone="secondary" size="sm">
                  Review dealers
                </ButtonLink>
              </div>
            </Surface>
          </div>
        </Surface>

        <Surface id="approval-queue" tone="default" padding="lg">
          <SectionHeader
            eyebrow="Approval queue"
            title="Approvals requiring attention"
            description="The queue stays visible without turning the entire shell into an alert surface."
          />
          <div className="mt-6 space-y-4">
            {approvals.length === 0 ? (
              <div className="rounded-[1.4rem] border border-[var(--border-soft)] bg-[var(--surface-muted)] px-5 py-6 text-sm leading-7 text-[var(--brand-slate)]">
                No pending approvals are blocking the queue.
              </div>
            ) : (
              approvals.map((approval) => <ApprovalCard key={approval.id} approval={approval} />)
            )}
          </div>
        </Surface>
      </div>

      <div className="grid gap-6 2xl:grid-cols-[1.15fr_0.85fr]">
        <Surface id="live-requests" tone="default" padding="lg">
          <SectionHeader
            eyebrow="Requests"
            title="Live requests"
            description="Coverage gaps, status, and the current best clean OTD stay readable at a glance."
            actions={
              <>
                <ButtonLink href="/app/requests" tone="secondary" size="sm">
                  View queue
                </ButtonLink>
                <ButtonLink href="/app/dealers" tone="secondary" size="sm">
                  Dealer registry
                </ButtonLink>
              </>
            }
          />
          <div className="mt-8 space-y-4">
            {hiddenRequestCount > 0 ? (
              <div className="rounded-[1.25rem] border border-[var(--border-soft)] bg-[var(--surface-muted)] px-4 py-4 text-sm leading-7 text-[var(--brand-slate)]">
                Hidden {hiddenRequestCount} internal QA request{hiddenRequestCount === 1 ? "" : "s"} from the live queue.
              </div>
            ) : null}
            {requests.length === 0 ? (
              <div className="rounded-[1.4rem] border border-dashed border-[var(--border-soft)] bg-[var(--surface-muted)] px-5 py-6 text-sm leading-7 text-[var(--brand-slate)]">
                No active requests found.
              </div>
            ) : (
              requests.map((request) => <RequestCard key={request.id} request={request} operatorMode />)
            )}
          </div>
        </Surface>

        <Surface tone="default" padding="lg">
          <SectionHeader
            eyebrow="Clients"
            title="Newest subscribers"
            description="New buyer accounts land here as soon as registration completes."
          />
          {hiddenRecentBuyerCount > 0 ? (
            <div className="mt-6 rounded-[1.25rem] border border-[var(--border-soft)] bg-[var(--surface-muted)] px-4 py-4 text-sm leading-7 text-[var(--brand-slate)]">
              Hidden {hiddenRecentBuyerCount} internal or demo account{hiddenRecentBuyerCount === 1 ? "" : "s"} from the subscriber list.
            </div>
          ) : null}
          <div className="mt-8 space-y-4">
            {recentBuyers.length === 0 ? (
              <div className="rounded-[1.4rem] border border-dashed border-[var(--border-soft)] bg-[var(--surface-muted)] px-5 py-6 text-sm leading-7 text-[var(--brand-slate)]">
                No subscriber accounts are visible yet.
              </div>
            ) : (
              recentBuyers.map((buyer) => (
                <article key={buyer.id} className="rounded-[1.35rem] border border-[var(--border-soft)] bg-[var(--surface-muted)] px-5 py-5">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div>
                      <h3 className="text-lg font-semibold text-[var(--brand-navy)]">{buyer.legal_name}</h3>
                      <p className="mt-1 text-sm text-[var(--brand-slate)]">{buyer.email}</p>
                    </div>
                    <div className="flex flex-wrap gap-2">
                      <StatusChip tone="info">{buyer.plan_label ?? buyer.subscription_tier ?? "buyer"}</StatusChip>
                      <StatusChip tone={buyer.active === false ? "warning" : "success"}>
                        {buyer.active === false ? "inactive" : "active"}
                      </StatusChip>
                    </div>
                  </div>

                  <div className="mt-4 grid gap-3 text-sm text-[var(--brand-slate)] sm:grid-cols-2">
                    <p>Joined: <LocalTimestamp value={buyer.created_at ?? null} fallback="Unknown time" /></p>
                    <p>Last login: <LocalTimestamp value={buyer.last_login_at ?? null} fallback="Never" /></p>
                    <p>Home state: {buyer.home_state ?? "Unknown"}</p>
                    <p>Active requests: {buyer.active_request_count ?? 0}</p>
                  </div>

                  {buyer.latest_request_at ? (
                    <p className="mt-3 text-sm text-[var(--brand-slate)]">
                      Latest request opened <LocalTimestamp value={buyer.latest_request_at} fallback="Unknown time" />
                    </p>
                  ) : null}
                </article>
              ))
            )}
          </div>
        </Surface>
      </div>
    </div>
  );
}

function TodayPanel({
  label,
  title,
  description,
  summary,
}: {
  label: string;
  title: string;
  description: string;
  summary: { label: string; value: string; action: string }[];
}) {
  return (
    <section className="dashboard-today rounded-none border-b border-[var(--border-soft)] bg-white pb-12 pt-4">
      <div className="grid gap-8 xl:grid-cols-[minmax(0,1fr)_31rem]">
        <div>
          <p className="text-sm font-medium text-[var(--brand-slate)]">{label}</p>
          <div className="dashboard-today__chart mt-8 h-56 overflow-hidden rounded-xl bg-white">
            <svg className="h-full w-full" role="img" aria-label={`${label} trend`}>
              <defs>
                <linearGradient id="otdzenTrendFill" x1="0" x2="0" y1="0" y2="1">
                  <stop offset="0%" stopColor="#12b5cb" stopOpacity="0.12" />
                  <stop offset="100%" stopColor="#12b5cb" stopOpacity="0" />
                </linearGradient>
              </defs>
              <polyline
                fill="none"
                points="0,142 90,138 170,130 245,126 320,111 390,106 470,94 555,78 640,75 720,62 810,58 900,44"
                stroke="#c7d1df"
                strokeDasharray="6 8"
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth="4"
                vectorEffect="non-scaling-stroke"
              />
              <path
                d="M0 156 L90 154 L170 148 L245 144 L320 131 L390 126 L470 110 L555 98 L640 92 L720 78 L810 70 L900 54 L900 224 L0 224 Z"
                fill="url(#otdzenTrendFill)"
              />
              <polyline
                fill="none"
                points="0,156 90,154 170,148 245,144 320,131 390,126 470,110 555,98 640,92 720,78 810,70 900,54"
                stroke="#12b5cb"
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth="4"
                vectorEffect="non-scaling-stroke"
              />
            </svg>
          </div>
          <div className="mt-6">
            <h2 className="text-2xl font-semibold tracking-tight text-[var(--brand-navy)]">{title}</h2>
            <p className="mt-2 max-w-3xl text-sm leading-6 text-[var(--brand-slate)]">{description}</p>
          </div>
        </div>

        <div className="dashboard-today__summary divide-y divide-[var(--border-soft)]">
          {summary.map((item) => (
            <div key={item.label} className="flex items-start justify-between gap-6 py-7 first:pt-0">
              <div>
                <p className="text-sm font-semibold text-[var(--brand-navy)]">{item.label}</p>
                <p className="mt-3 text-2xl font-medium text-[var(--brand-navy)]">{item.value}</p>
              </div>
              <span className="text-sm font-semibold text-[var(--brand-teal)]">{item.action}</span>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

function OverviewHeader({
  title,
  filters,
  actions,
}: {
  title: string;
  filters: string[];
  actions: ReactNode;
}) {
  return (
    <section className="dashboard-overview-header border-b border-[var(--border-soft)] pb-4">
      <div className="flex flex-col gap-4 md:flex-row md:items-end md:justify-between">
        <div>
          <h2 className="text-2xl font-semibold tracking-tight text-[var(--brand-navy)] sm:text-3xl">{title}</h2>
          <div className="mt-4 flex flex-wrap gap-2">
            {filters.map((filter) => (
              <span
                key={filter}
                className="rounded-full border border-[#d9e0ea] bg-white px-3 py-1.5 text-xs font-semibold text-[var(--brand-slate)]"
              >
                {filter}
              </span>
            ))}
          </div>
        </div>
        <div className="flex flex-wrap gap-2">{actions}</div>
      </div>
    </section>
  );
}

function RequestCard({
  request,
  operatorMode,
}: {
  request: VehicleRequestSummary;
  operatorMode: boolean;
}) {
  const requestLabel = formatVehicleRequestLabel(request);

  return (
    <Surface tone="muted" padding="md" className="rounded-[1.5rem]">
      <div className="flex flex-col gap-4 xl:flex-row xl:items-start xl:justify-between">
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-3">
            <h3 className="text-xl font-semibold text-[var(--brand-navy)]">
              {requestLabel}
            </h3>
            <StatusChip tone="info">{formatRequestStatusLabel(request.status)}</StatusChip>
          </div>
          <p className="text-sm leading-7 text-[var(--brand-slate)]">
            {formatRequestSearchArea(request) ?? "Search area not set"} • Target OTD {formatMoney(request.target_otd)} • {request.finance_mode}
          </p>
          {request.status_note ? (
            <p className="text-sm leading-7 text-[var(--brand-slate)]">{request.status_note}</p>
          ) : null}
        </div>
        <div className="flex flex-wrap gap-3">
          <ButtonLink href={`/app/requests/${request.id}`} tone="secondary" size="sm">
            Open request
          </ButtonLink>
          <ArchiveRequestAction requestId={request.id} compact />
          {!operatorMode ? (
            <ButtonLink href={`/app/compare?request_id=${request.id}`} size="sm">
              Compare
            </ButtonLink>
          ) : null}
        </div>
      </div>

      <div className="mt-6 grid auto-rows-fr grid-cols-[repeat(auto-fit,minmax(14rem,1fr))] gap-3">
        <MetricCard
          label="Dealers active"
          value={`${request.dealers_contacted || 0}`}
          detail="Conversations started for this request."
        />
        <MetricCard
          label="Best clean OTD"
          value={request.best_clean_otd ? formatMoney(request.best_clean_otd) : "Pending"}
          detail="Only comparable offers are surfaced."
        />
        <MetricCard
          label="Status"
          value={formatRequestStatusLabel(request.status)}
          detail="Current request state."
        />
      </div>

      {request.retry_sourcing_available ? (
        <div className="mt-6 rounded-[1.25rem] border border-[rgba(217,119,6,0.18)] bg-[rgba(245,158,11,0.12)] px-4 py-4 text-sm leading-7 text-[#92400e]">
          <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
            <p>Stored dealer routes are available now. Restart sourcing to continue outreach.</p>
            <RequestBootstrapAction requestId={request.id} compact />
          </div>
        </div>
      ) : null}
    </Surface>
  );
}

function MetricCard({
  label,
  value,
  detail,
}: {
  label: string;
  value: string;
  detail: string;
}) {
  return (
    <div className="flex h-full min-w-0 flex-col rounded-[1.25rem] border border-[var(--border-soft)] bg-white px-4 py-4">
      <p className="text-[0.72rem] font-semibold uppercase tracking-[0.16em] text-[var(--brand-slate)]">
        {label}
      </p>
      <p className="mt-3 break-words text-xl font-semibold leading-tight text-[var(--brand-navy)]">{value}</p>
      <p className="mt-2 text-sm leading-6 text-[var(--brand-slate)]">{detail}</p>
    </div>
  );
}

function TimelineItem({ title, body }: { title: string; body: string }) {
  return (
    <div className="flex gap-4">
      <div className="flex flex-col items-center">
        <div className="mt-1 flex h-9 w-9 items-center justify-center rounded-full bg-white text-[var(--brand-teal)] shadow-[0_10px_18px_rgba(15,23,42,0.06)]">
          <Sparkles className="h-4 w-4" />
        </div>
        <div className="mt-3 h-full w-px bg-[var(--border-soft)]" />
      </div>
      <div className="pb-6">
        <p className="text-sm font-semibold uppercase tracking-[0.16em] text-[var(--brand-slate)]">
          {title}
        </p>
        <p className="mt-2 text-sm leading-7 text-[var(--brand-slate)]">{body}</p>
      </div>
    </div>
  );
}

function formatMoney(value: number | null | undefined) {
  if (value === null || value === undefined) {
    return "--";
  }
  return `$${value.toLocaleString()}`;
}

function formatVehicleRequestLabel(request: VehicleRequestSummary) {
  const trim = formatTrimLabel(request.model, request.trim);
  return [request.year_range ?? "New", request.make, request.model, trim].filter(Boolean).join(" ");
}

function formatTrimLabel(model: string, trim: string) {
  const normalizedTrim = trim.trim();
  if (!normalizedTrim) {
    return "";
  }
  const normalizedModel = model.trim();
  if (normalizedModel && normalizedTrim.toLowerCase().startsWith(`${normalizedModel.toLowerCase()} `)) {
    return normalizedTrim.slice(normalizedModel.length).trim();
  }
  return normalizedTrim;
}
