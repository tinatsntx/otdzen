import Link from "next/link";
import type { ReactNode } from "react";
import CompareBoard from "@/components/CompareBoard";
import { isInternalRequestRecord } from "@/lib/internal-records";
import { fetchApiJson } from "@/lib/server-api";
import type { CompareBoardRow, VehicleRequestSummary } from "@/lib/types";
import { SectionHeader, Surface } from "@otdzen/ui";

export const dynamic = "force-dynamic";

async function getRequests() {
  try {
    return (await fetchApiJson<VehicleRequestSummary[]>("/api/vehicle-requests")) ?? [];
  } catch (error) {
    console.error("Failed to fetch requests for compare board:", error);
    return [];
  }
}

async function getCompareBoard() {
  try {
    return (await fetchApiJson<CompareBoardRow[]>("/api/compare-board")) ?? [];
  } catch (error) {
    console.error("Failed to fetch compare board:", error);
    return [];
  }
}

async function getRequestCompareBoard(requestId: number) {
  try {
    return (await fetchApiJson<CompareBoardRow[]>(`/api/vehicle-requests/${requestId}/compare-table`)) ?? [];
  } catch (error) {
    console.error(`Failed to fetch compare board for request ${requestId}:`, error);
    return [];
  }
}

export default async function CompareTablePage({
  searchParams,
}: {
  searchParams: Promise<{ request_id?: string; scope?: string }>;
}) {
  const params = await searchParams;
  const showAllRequests = params.scope === "queue";
  const requestedId = Number(params.request_id);
  const requestsPromise = getRequests();
  const prefetchedRowsPromise: Promise<CompareBoardRow[] | null> =
    showAllRequests
      ? getCompareBoard()
      : Number.isInteger(requestedId) && requestedId > 0
        ? getRequestCompareBoard(requestedId)
        : Promise.resolve(null);
  const requests = await requestsPromise;
  const visibleRequests = requests.filter((request) => !isInternalRequestRecord(request));
  const hiddenRequestCount = requests.length - visibleRequests.length;
  const selectedRequest =
    !showAllRequests && visibleRequests.length > 0
      ? visibleRequests.find((request) => request.id === requestedId) ?? visibleRequests[0]
      : null;
  const prefetchedRows = await prefetchedRowsPromise;
  const rows =
    showAllRequests || selectedRequest === null
      ? prefetchedRows ?? await getCompareBoard()
      : requestedId === selectedRequest.id && prefetchedRows
        ? prefetchedRows
        : await getRequestCompareBoard(selectedRequest.id);

  return (
    <div className="space-y-6">
      <Surface tone="default" padding="lg">
        <SectionHeader
          eyebrow="Compare"
          title={showAllRequests ? "All live request quotes" : selectedRequest ? requestTitle(selectedRequest) : "No request selected"}
          description={
            showAllRequests
              ? "Queue-wide compare remains available, but request-scoped compare is the default so unrelated quotes never crowd the flagship board."
              : selectedRequest
                ? "This board is pinned to the selected request so clean OTD ranking stays trustworthy and easy to scan."
                : "Create a request or upload a quote to populate the compare board."
          }
        />

        {hiddenRequestCount > 0 ? (
          <div className="mt-6 rounded-[1.25rem] border border-[var(--border-soft)] bg-[var(--surface-muted)] px-4 py-4 text-sm leading-7 text-[var(--brand-slate)]">
            Hidden {hiddenRequestCount} internal QA request{hiddenRequestCount === 1 ? "" : "s"} from the compare picker.
          </div>
        ) : null}

        {visibleRequests.length > 0 ? (
          <div className="mt-6 flex flex-wrap gap-2">
            <CompareScopeLink href="/app/compare" active={!showAllRequests && selectedRequest?.id === visibleRequests[0]?.id}>
              Latest request
            </CompareScopeLink>
            {visibleRequests.map((request) => (
              <CompareScopeLink
                key={request.id}
                href={`/app/compare?request_id=${request.id}`}
                active={!showAllRequests && selectedRequest?.id === request.id}
              >
                {requestTitle(request)}
              </CompareScopeLink>
            ))}
            <CompareScopeLink href="/app/compare?scope=queue" active={showAllRequests}>
              All live requests
            </CompareScopeLink>
          </div>
        ) : null}
      </Surface>

      <CompareBoard rows={rows} />
    </div>
  );
}

function CompareScopeLink({
  href,
  active,
  children,
}: {
  href: string;
  active: boolean;
  children: ReactNode;
}) {
  return (
    <Link
      href={href}
      className={`inline-flex rounded-full border px-4 py-2 text-sm font-medium transition ${
        active
          ? "border-[var(--brand-teal)]/25 bg-[var(--brand-teal)]/10 text-[var(--brand-teal)]"
          : "border-[var(--border-soft)] bg-white text-[var(--brand-slate)] hover:border-[var(--brand-teal)]/20 hover:text-[var(--brand-navy)]"
      }`}
    >
      {children}
    </Link>
  );
}

function requestTitle(request: VehicleRequestSummary) {
  const trim = request.trim.trim();
  const model = request.model.trim();
  const normalizedTrim =
    trim && model && trim.toLowerCase().startsWith(`${model.toLowerCase()} `)
      ? trim.slice(model.length).trim()
      : trim;
  return [request.year_range ?? "New", request.make, request.model, normalizedTrim].filter(Boolean).join(" ");
}
