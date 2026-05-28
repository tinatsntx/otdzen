import { cookies } from "next/headers";
import Link from "next/link";
import { ArrowRight, ClipboardList, PlusCircle } from "lucide-react";
import ArchiveRequestAction from "@/components/ArchiveRequestAction";
import LocalTimestamp from "@/components/LocalTimestamp";
import RequestBootstrapAction from "@/components/RequestBootstrapAction";
import { isInternalRequestRecord } from "@/lib/internal-records";
import { getOperatorSession, OPERATOR_SESSION_COOKIE } from "@/lib/operator-auth";
import { formatRequestSearchArea, formatRequestStatusLabel } from "@/lib/request-status";
import { fetchApiJson } from "@/lib/server-api";
import type { VehicleRequestSummary } from "@/lib/types";
import { ButtonLink, SectionHeader, StatusChip, Surface } from "@otdzen/ui";

export const dynamic = "force-dynamic";

async function getRequests() {
  try {
    return (await fetchApiJson<VehicleRequestSummary[]>("/api/vehicle-requests")) ?? [];
  } catch (error) {
    console.error("Failed to fetch request list:", error);
    return [];
  }
}

export default async function RequestsPage() {
  const cookieStore = await cookies();
  const operatorSession = await getOperatorSession(cookieStore.get(OPERATOR_SESSION_COOKIE)?.value);
  const requests = await getRequests();
  const visibleRequests = [
    ...(operatorSession ? requests.filter((request) => !isInternalRequestRecord(request)) : requests),
  ].sort(compareRequestsBySubmittedAtDesc);
  const hiddenRequestCount = requests.length - visibleRequests.length;
  const dealerThreads = visibleRequests.reduce((total, request) => total + (request.dealers_contacted || 0), 0);
  const bestCleanCount = visibleRequests.filter((request) => request.best_clean_otd !== null).length;
  const mostRecentRequestId = visibleRequests[0]?.id ?? null;

  return (
    <div className="space-y-6">
      <Surface tone="default" padding="lg">
        <SectionHeader
          eyebrow={operatorSession ? "Live queue" : "Buyer workspace"}
          title={operatorSession ? "Live requests" : "Active requests"}
          description="Open a request to move from the queue view into request-specific coverage, quotes, dealer threads, files, and activity."
          actions={
            <ButtonLink href="/app/requests/new" size="sm">
              <PlusCircle className="h-4 w-4" />
              New request
            </ButtonLink>
          }
        />

        <div className="mt-8 grid gap-3 md:grid-cols-3">
          <RequestListMetric label="Visible requests" value={visibleRequests.length.toString()} />
          <RequestListMetric label="Dealer threads" value={dealerThreads.toString()} />
          <RequestListMetric label="Requests with quotes" value={bestCleanCount.toString()} />
        </div>

        {hiddenRequestCount > 0 ? (
          <div className="mt-6 rounded-[1.25rem] border border-[var(--border-soft)] bg-[var(--surface-muted)] px-4 py-4 text-sm leading-7 text-[var(--brand-slate)]">
            Hidden {hiddenRequestCount} internal QA request{hiddenRequestCount === 1 ? "" : "s"} from the live request list.
          </div>
        ) : null}
      </Surface>

      <Surface tone="default" padding="lg">
        <div className="flex items-center gap-3">
          <div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-[var(--surface-muted)] text-[var(--brand-teal)]">
            <ClipboardList className="h-5 w-5" />
          </div>
          <div>
            <h2 className="text-xl font-semibold text-[var(--brand-navy)]">Request list</h2>
            <p className="text-sm leading-7 text-[var(--brand-slate)]">
              Newest submitted requests appear first.
            </p>
          </div>
        </div>

        {visibleRequests.length === 0 ? (
          <div className="mt-8 rounded-[1.5rem] border border-dashed border-[var(--border-soft)] bg-[var(--surface-muted)] px-6 py-10 text-sm leading-7 text-[var(--brand-slate)]">
            <p className="text-base font-semibold text-[var(--brand-navy)]">Start your first vehicle request.</p>
            <p className="mt-2">Create a request to start dealer coverage and quote comparison.</p>
          </div>
        ) : (
          <div className="mt-8 grid gap-4">
            {visibleRequests.map((request) => (
              <RequestListCard
                key={request.id}
                request={request}
                operatorMode={Boolean(operatorSession)}
                isMostRecent={request.id === mostRecentRequestId}
              />
            ))}
          </div>
        )}
      </Surface>
    </div>
  );
}

function RequestListMetric({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-[1.35rem] border border-[var(--border-soft)] bg-[var(--surface-muted)] px-5 py-4">
      <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--brand-slate)]">{label}</p>
      <p className="mt-3 text-2xl font-semibold text-[var(--brand-navy)]">{value}</p>
    </div>
  );
}

function RequestListCard({
  request,
  operatorMode,
  isMostRecent,
}: {
  request: VehicleRequestSummary;
  operatorMode: boolean;
  isMostRecent: boolean;
}) {
  const requestHref = `/app/requests/${request.id}`;
  const requestLabel = formatVehicleRequestLabel(request);

  return (
    <article className="rounded-[1.5rem] border border-[var(--border-soft)] bg-[var(--surface-muted)] p-5 transition hover:border-[rgba(18,181,203,0.28)] hover:bg-[#f7fdfe]">
      <div className="flex flex-col gap-5 xl:flex-row xl:items-start xl:justify-between">
        <Link href={requestHref} className="group min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-3">
            <h3 className="text-xl font-semibold text-[var(--brand-navy)] transition group-hover:text-[var(--brand-teal)]">
              {requestLabel}
            </h3>
            {isMostRecent ? (
              <span className="inline-flex items-center rounded-full border border-[rgba(18,181,203,0.28)] bg-white px-3 py-1 text-xs font-semibold uppercase tracking-[0.14em] text-[var(--brand-teal)]">
                Most recent submission
              </span>
            ) : null}
            <StatusChip tone="info">{formatRequestStatusLabel(request.status)}</StatusChip>
          </div>
          <p className="mt-3 text-sm leading-7 text-[var(--brand-slate)]">
            Submitted <LocalTimestamp value={request.created_at ?? null} fallback="Unknown submission time" /> •{" "}
            {formatRequestSearchArea(request) ?? "Search area not set"} • Target OTD {formatMoney(request.target_otd)} • {request.finance_mode}
          </p>
          {request.status_note ? (
            <p className="mt-2 text-sm leading-7 text-[var(--brand-slate)]">{request.status_note}</p>
          ) : null}
          <span className="mt-4 inline-flex items-center gap-2 text-sm font-semibold text-[var(--brand-teal)]">
            Open request workspace
            <ArrowRight className="h-4 w-4 transition group-hover:translate-x-0.5" />
          </span>
        </Link>

        <div className="flex shrink-0 flex-wrap gap-3">
          <ButtonLink href={requestHref} tone="secondary" size="sm">
            Open request
          </ButtonLink>
          <ArchiveRequestAction requestId={request.id} compact />
          {!operatorMode ? (
            <ButtonLink href={`/app/compare?request_id=${request.id}`} size="sm">
              Compare
            </ButtonLink>
          ) : null}
          {request.retry_sourcing_available ? <RequestBootstrapAction requestId={request.id} compact /> : null}
        </div>
      </div>

      <div className="mt-6 grid gap-3 md:grid-cols-3">
        <RequestListMetric label="Dealers active" value={`${request.dealers_contacted || 0}`} />
        <RequestListMetric label="Best clean OTD" value={request.best_clean_otd ? formatMoney(request.best_clean_otd) : "Pending"} />
        <RequestListMetric label="Status" value={formatRequestStatusLabel(request.status)} />
      </div>
    </article>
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

function compareRequestsBySubmittedAtDesc(a: VehicleRequestSummary, b: VehicleRequestSummary) {
  const submittedDiff = submittedAtMs(b) - submittedAtMs(a);
  if (submittedDiff !== 0) {
    return submittedDiff;
  }
  return b.id - a.id;
}

function submittedAtMs(request: VehicleRequestSummary) {
  if (!request.created_at) {
    return 0;
  }
  const submittedAt = new Date(request.created_at).valueOf();
  return Number.isNaN(submittedAt) ? 0 : submittedAt;
}
