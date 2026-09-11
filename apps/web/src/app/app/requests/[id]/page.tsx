import Link from "next/link";
import { notFound } from "next/navigation";
import { Fragment, type ReactNode } from "react";
import { ArrowLeft, BadgeDollarSign, CarFront, ChevronDown, FileStack, Fingerprint, MessagesSquare, PhoneCall, Scale, ShieldCheck } from "lucide-react";
import ArchiveRequestAction from "@/components/ArchiveRequestAction";
import AutopilotReadinessPanel from "@/components/AutopilotReadinessPanel";
import PilotProgressPanel from "@/components/PilotProgressPanel";
import ArtifactUploadPanel from "@/components/ArtifactUploadPanel";
import ClosingAuditPanel from "@/components/ClosingAuditPanel";
import ContactDiscoveryAction from "@/components/ContactDiscoveryAction";
import InventoryHookActions from "@/components/InventoryHookActions";
import LocalTimestamp from "@/components/LocalTimestamp";
import MessageReprocessAction from "@/components/MessageReprocessAction";
import RequestBootstrapAction from "@/components/RequestBootstrapAction";
import RequestRecoveryPanel from "@/components/RequestRecoveryPanel";
import ZenGuideContextButton from "@/components/ZenGuideContextButton";
import { buildAuditKeyFacts, formatAuditEventLabel, isLowSignalAuditEvent, summarizeAuditEvent } from "@/lib/audit-events";
import { isInternalDealerRecord } from "@/lib/internal-records";
import { formatRequestSearchArea, formatRequestStatusLabel } from "@/lib/request-status";
import { ApiRequestError, fetchApiJson, fetchApiJsonStrict } from "@/lib/server-api";
import type {
  AuditEventRecord,
  ArtifactRecord,
  AutopilotOutreachPlanRecord,
  AutopilotReadinessRecord,
  AutomationHealthRecord,
  ClosingAuditRecord,
  CompareBoardRow,
  ConversationRecord,
  ConversationVoiceAttemptRecord,
  InventoryCandidateRecord,
  RequestCoverageDealerRecord,
  RequestCoverageRecord,
  RequestPricePlanResponse,
  QuoteFeeRecord,
  StrategyResponse,
  VehicleRequestSummary,
} from "@/lib/types";

export const dynamic = "force-dynamic";

async function getRequestDetail(id: string) {
  // Strict: a request that cannot be loaded should surface as an error state,
  // never as a page full of empty sections. A genuine 404 renders not-found.
  try {
    return await fetchApiJsonStrict<VehicleRequestSummary>(`/api/vehicle-requests/${id}`);
  } catch (error) {
    if (error instanceof ApiRequestError && error.status === 404) {
      notFound();
    }
    throw error;
  }
}

/**
 * Secondary panels degrade gracefully, but failures are surfaced to the
 * section-level banner instead of disappearing silently.
 */
type SectionResult<T> = { value: T; failed: boolean };

async function loadSection<T>(name: string, value: Promise<T | null>, fallback: T): Promise<SectionResult<T>> {
  const result = await value;
  return { value: result ?? fallback, failed: result === null };
}

const SECTION_LABELS: Record<string, string> = {
  conversations: "dealer conversations",
  artifacts: "uploaded documents",
  compareTable: "quote leaderboard",
  strategy: "negotiation strategy",
  pricePlan: "price plan",
  coverage: "dealer coverage",
  inventoryCandidates: "inventory matches",
  activity: "request activity",
  automationHealth: "channel health",
  closingAudits: "closing audits",
  autopilotReadiness: "autopilot readiness",
  autopilotOutreachPlan: "autopilot outreach plan",
};

export default async function RequestDetailPage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  const sections = await Promise.all([
    loadSection("conversations", fetchApiJson<ConversationRecord[]>(`/api/vehicle-requests/${id}/conversations`), []),
    loadSection("artifacts", fetchApiJson<ArtifactRecord[]>(`/api/vehicle-requests/${id}/artifacts`), []),
    loadSection("compareTable", fetchApiJson<CompareBoardRow[]>(`/api/vehicle-requests/${id}/compare-table`), []),
    loadSection("strategy", fetchApiJson<StrategyResponse>(`/api/vehicle-requests/${id}/strategy`), null),
    loadSection("pricePlan", fetchApiJson<RequestPricePlanResponse>(`/api/vehicle-requests/${id}/price-plan`), null),
    loadSection("coverage", fetchApiJson<RequestCoverageRecord>(`/api/vehicle-requests/${id}/coverage`), null),
    loadSection("inventoryCandidates", fetchApiJson<InventoryCandidateRecord[]>(`/api/vehicle-requests/${id}/inventory-candidates`), []),
    loadSection("activity", fetchApiJson<AuditEventRecord[]>(`/api/vehicle-requests/${id}/activity`), []),
    loadSection("automationHealth", fetchApiJson<AutomationHealthRecord>(`/api/vehicle-requests/${id}/automation-health`), null),
    loadSection("closingAudits", fetchApiJson<ClosingAuditRecord[]>(`/api/vehicle-requests/${id}/closing-audits`), []),
    loadSection("autopilotReadiness", fetchApiJson<AutopilotReadinessRecord>(`/api/vehicle-requests/${id}/autopilot-readiness`), null),
    loadSection("autopilotOutreachPlan", fetchApiJson<AutopilotOutreachPlanRecord>(`/api/vehicle-requests/${id}/autopilot-outreach-plan`), null),
  ]);
  const request = await getRequestDetail(id);

  const [
    conversationsResult,
    artifactsResult,
    compareTableResult,
    strategyResult,
    pricePlanResult,
    coverageResult,
    inventoryCandidatesResult,
    activityResult,
    automationHealthResult,
    closingAuditsResult,
    autopilotReadinessResult,
    autopilotOutreachPlanResult,
  ] = sections;
  const conversations = conversationsResult.value;
  const artifacts = artifactsResult.value;
  const compareTable = compareTableResult.value;
  const strategy = strategyResult.value;
  const pricePlan = pricePlanResult.value;
  const coverage = coverageResult.value;
  const inventoryCandidates = inventoryCandidatesResult.value;
  const activity = activityResult.value;
  const automationHealth = automationHealthResult.value;
  const closingAudits = closingAuditsResult.value;
  const autopilotReadiness = autopilotReadinessResult.value;
  const autopilotOutreachPlan = autopilotOutreachPlanResult.value;
  const sectionKeys = Object.keys(SECTION_LABELS) as Array<keyof typeof SECTION_LABELS>;
  const failedSections = sections
    .map((result, index) => ({ result, key: sectionKeys[index] }))
    .filter((entry) => entry.result.failed)
    .map((entry) => SECTION_LABELS[entry.key]);

  const showRecoveryPanel =
    conversations.length === 0 &&
    ["needs_dealer_coverage", "sourcing_candidates"].includes(request.status) &&
    (!coverage ||
      (coverage.total_matching_dealers === 0 &&
        coverage.contact_discovery_queued === 0 &&
        coverage.contact_discovery_attempts_started === 0));
  const requestLabel = formatVehicleRequestLabel(request);
  const resolvedMsrp = resolveDisplayedMsrp(pricePlan, coverage, request);
  const resolvedMsrpNote = describeDisplayedMsrp(pricePlan, coverage, request, resolvedMsrp);
  const requestIdentity = pricePlan?.vehicle_identity_snapshot;
  const targetSnapshot = pricePlan?.target_price_snapshot;
  const visibleActivity = activity.filter((event) => !isLowSignalAuditEvent(event.event_type));
  const hiddenActivityCount = activity.length - visibleActivity.length;
  const visibleConversations = conversations.filter((conversation) => !isInternalConversationRecord(conversation));
  const hiddenConversationCount = conversations.length - visibleConversations.length;
  const hiddenConversationIds = new Set(
    conversations
      .filter((conversation) => isInternalConversationRecord(conversation))
      .map((conversation) => conversation.id),
  );
  const visibleArtifacts = artifacts.filter(
    (artifact) => artifact.conversation_id === null || !hiddenConversationIds.has(artifact.conversation_id),
  );
  const hiddenArtifactCount = artifacts.length - visibleArtifacts.length;
  const visibleCoverageDealers = (coverage?.dealers ?? []).filter((entry) => !isInternalDealerRecord(entry.dealer));
  const hiddenCoverageDealerCount = coverage ? coverage.dealers.length - visibleCoverageDealers.length : 0;
  const visibleInventoryCandidates = inventoryCandidates.filter((candidate) => !candidate.dealer || !isInternalDealerRecord(candidate.dealer));
  const highConfidenceInventoryCandidates = visibleInventoryCandidates.filter((candidate) => candidate.inventory_confidence_score >= 0.8).length;
  const outreachReadyInventoryCandidates = visibleInventoryCandidates.filter((candidate) => candidate.can_use_for_outreach).length;
  const duplicateConversationNames = duplicateConversationNameSet(visibleConversations);
  const visibleCoverageDirectEmailReady = visibleCoverageDealers.filter((entry) => entry.contact_email_available).length;
  const visibleCoveragePreferredMarket = visibleCoverageDealers.filter((entry) => entry.within_search_area).length;
  const visibleCoverageExactInventory = visibleCoverageDealers.filter(
    (entry) => entry.inventory_match_count > 0 || entry.inventory_units.length > 0,
  ).length;
  const visibleCoverageThreadsStarted = visibleCoverageDealers.filter((entry) => entry.conversation_id !== null).length;
  const visibleCoverageQueued = visibleCoverageDealers.filter(
    (entry) => entry.outreach_status === "contact_discovery_queued" || entry.contact_discovery_status === "queued",
  ).length;
  const visibleCoverageAttemptTotal = visibleCoverageDealers.reduce(
    (total, entry) => total + entry.contact_discovery_attempt_count,
    0,
  );
  const visibleCoveragePhoneDealerTotal = visibleCoverageDealers.filter((entry) => entry.voice_attempt_count > 0).length;
  const visibleCoveragePhoneAttemptTotal = visibleCoverageDealers.reduce(
    (total, entry) => total + entry.voice_attempt_count,
    0,
  );
  const visibleCoverageSuccesses = visibleCoverageDealers.filter((entry) =>
    ["bootstrapped", "completed", "engaged", "discovered_only"].includes(entry.contact_discovery_status ?? ""),
  ).length;
  const compareBoardHref = `/app/compare?request_id=${request.id}`;
  const hasLiveQuotes = compareTable.length > 0;
  const sourcingActive =
    !hasLiveQuotes &&
    (visibleCoverageThreadsStarted > 0 ||
      visibleCoverageQueued > 0 ||
      visibleCoverageAttemptTotal > 0 ||
      visibleCoveragePhoneAttemptTotal > 0 ||
      visibleCoverageDealers.length > 0);
  const shouldShowRestartSourcing = request.retry_sourcing_available || showRecoveryPanel || (!hasLiveQuotes && !sourcingActive);

  return (
    <div className="mx-auto max-w-7xl space-y-6 animate-in fade-in slide-in-from-bottom-4 duration-1000 sm:space-y-8">
      <Link
        href="/app/requests"
        className="inline-flex items-center text-sm font-medium text-[var(--brand-slate)] transition hover:text-[var(--brand-navy)]"
      >
        <ArrowLeft className="mr-2 h-4 w-4" />
        Back to active requests
      </Link>

      {failedSections.length > 0 ? (
        <div
          role="alert"
          className="rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-950"
        >
          Some sections could not be loaded right now: {failedSections.join(", ")}.
          Refresh this page to try again.
        </div>
      ) : null}

      <header className="flex flex-col justify-between gap-4 md:flex-row md:items-end">
        <div>
          <p className="mb-2 text-xs font-semibold uppercase tracking-[0.26em] text-[var(--brand-teal)]">
            Deal Rescue request
          </p>
          <h1 className="mb-2 flex items-center gap-3 text-2xl font-bold tracking-tight text-[var(--brand-navy)] sm:text-3xl">
            <CarFront className="h-7 w-7 text-[var(--brand-teal)] sm:h-8 sm:w-8" />
            {requestLabel}
          </h1>
          <p className="text-base text-[var(--brand-slate)] sm:text-lg">
            Target OTD: <span className="text-[var(--brand-navy)]">${request.target_otd.toLocaleString()}</span> | Mode:{" "}
            <span className="capitalize text-[var(--brand-navy)]">{request.finance_mode}</span>
          </p>
          <p className="mt-2 text-sm text-[var(--brand-slate)]">
            {formatRequestSearchArea(request) ?? "Search area not set"}
          </p>
          {request.status_note ? (
            <p className="mt-2 max-w-3xl text-sm text-[var(--brand-slate)]">{request.status_note}</p>
          ) : null}
        </div>
        <div className="flex flex-wrap items-center gap-3 md:justify-end">
          <ArchiveRequestAction requestId={request.id} />
          <div className="self-start rounded-full border border-[var(--brand-teal)]/20 bg-[var(--brand-teal)]/10 px-4 py-2 text-sm font-medium capitalize text-[var(--brand-teal)] md:self-auto">
            Status: {formatRequestStatusLabel(request.status)}
          </div>
        </div>
      </header>

      <section id="request-overview" className="rounded-[1.15rem] border border-[rgba(18,181,203,0.2)] bg-[var(--surface-ice-soft)] p-4 shadow-[0_1px_2px_rgba(15,23,42,0.05)] sm:rounded-[1.35rem] sm:p-6">
        <p className="text-xs font-semibold uppercase tracking-[0.24em] text-[var(--brand-teal)]">
          Next move
        </p>
        {hasLiveQuotes ? (
          <>
            <h2 className="mt-2 text-xl font-semibold text-[var(--brand-navy)] sm:text-2xl">Open the compare board.</h2>
            <p className="mt-3 max-w-3xl text-sm leading-7 text-[var(--brand-slate)]">
              {compareTable.length} quote{compareTable.length === 1 ? "" : "s"} are already normalized into clean OTD.
              Compare is now the fastest way to see who is actually winning and whether the current best quote crosses your threshold.
            </p>
            <div className="mt-4 flex flex-wrap gap-3">
              <Link
                href={compareBoardHref}
                className="inline-flex items-center gap-2 rounded-full bg-[var(--brand-teal)] px-4 py-2 text-sm font-semibold text-white transition hover:bg-[var(--teal-bright)]"
              >
                Open compare board
                <ChevronDown className="-rotate-90 h-4 w-4" />
              </Link>
              <Link
                href="#dealer-coverage"
                className="inline-flex items-center gap-2 rounded-full border border-[var(--border-soft)] bg-[var(--surface-faint)] px-4 py-2 text-sm font-medium text-[var(--brand-navy)] transition hover:border-[var(--brand-teal)]/35 hover:text-[var(--brand-navy)]"
              >
                View dealer coverage
              </Link>
            </div>
          </>
        ) : sourcingActive ? (
          <>
            <h2 className="mt-2 text-xl font-semibold text-[var(--brand-navy)] sm:text-2xl">Watch live dealer coverage first.</h2>
            <p className="mt-3 max-w-3xl text-sm leading-7 text-[var(--brand-slate)]">
              {visibleCoverageThreadsStarted} dealer thread{visibleCoverageThreadsStarted === 1 ? "" : "s"} and{" "}
              {visibleCoverageAttemptTotal} website check{visibleCoverageAttemptTotal === 1 ? "" : "s"} are already in motion.
              {visibleCoveragePhoneAttemptTotal > 0 ? ` ${visibleCoveragePhoneAttemptTotal} phone escalation${visibleCoveragePhoneAttemptTotal === 1 ? "" : "s"} ${visibleCoveragePhoneAttemptTotal === 1 ? "has" : "have"} also been logged.` : ""}
              Use coverage to see who has a real path, who still needs website contact discovery, and where fallback outreach is being used.
            </p>
            <div className="mt-4 flex flex-wrap gap-3">
              <Link
                href="#dealer-coverage"
                className="inline-flex items-center gap-2 rounded-full bg-[var(--brand-teal)] px-4 py-2 text-sm font-semibold text-white transition hover:bg-[var(--teal-bright)]"
              >
                View dealer coverage
                <ChevronDown className="h-4 w-4" />
              </Link>
              <Link
                href="#compare-board"
                className="inline-flex items-center gap-2 rounded-full border border-[var(--border-soft)] bg-[var(--surface-faint)] px-4 py-2 text-sm font-medium text-[var(--brand-navy)] transition hover:border-[var(--brand-teal)]/35 hover:text-[var(--brand-navy)]"
              >
                Jump to compare status
              </Link>
            </div>
          </>
        ) : (
          <>
            <h2 className="mt-2 text-xl font-semibold text-[var(--brand-navy)] sm:text-2xl">Restart sourcing before waiting any longer.</h2>
            <p className="mt-3 max-w-3xl text-sm leading-7 text-[var(--brand-slate)]">
              No usable quote is attached yet and no live sourcing momentum is visible. Run another sourcing pass now, then use dealer coverage below to see whether the request needs a search-area adjustment or another website-first contact attempt.
            </p>
            <div className="mt-4 flex flex-wrap gap-3">
              <Link
                href="#dealer-coverage"
                className="inline-flex items-center gap-2 rounded-full border border-[var(--border-soft)] bg-[var(--surface-faint)] px-4 py-2 text-sm font-medium text-[var(--brand-navy)] transition hover:border-[var(--brand-teal)]/35 hover:text-[var(--brand-navy)]"
              >
                View dealer coverage
              </Link>
            </div>
          </>
        )}
        {shouldShowRestartSourcing ? <RequestBootstrapAction requestId={request.id} compact /> : null}
      </section>

      <section id="buyer-spec" className="rounded-[1.15rem] border border-[var(--border-soft)] bg-white p-4 shadow-[0_1px_2px_rgba(15,23,42,0.05)] sm:rounded-[1.35rem] sm:p-6">
        <div className="mb-5 flex items-center gap-3">
          <div className="rounded-2xl bg-[var(--surface-mist)] p-3 text-[var(--brand-slate)]">
            <CarFront className="h-5 w-5" />
          </div>
          <div>
            <h2 className="text-xl font-semibold text-[var(--brand-navy)] sm:text-2xl">Buyer spec</h2>
            <p className="text-sm text-[var(--brand-slate)]">
              The exact request OTDZEN is carrying into dealer outreach.
            </p>
          </div>
        </div>

        <div className="grid gap-3 md:grid-cols-4">
          <Metric label="Requested vehicle" value={requestLabel} />
          <Metric label="Buyer MSRP cap" value={formatMoney(request.msrp_cap)} />
          <Metric label="Resolved MSRP" value={formatMoney(resolvedMsrp)} />
          <Metric label="Drivetrain" value={request.drivetrain || requestIdentity?.drivetrain || "Any"} />
        </div>
        {resolvedMsrpNote ? (
          <p className="mt-3 text-sm text-[var(--brand-slate)]">{resolvedMsrpNote}</p>
        ) : null}

        <div className="mt-4 grid gap-4 lg:grid-cols-[1.1fr_0.9fr]">
          <div className="rounded-[1.3rem] border border-[var(--border-soft)] bg-[var(--surface-faint)] p-4">
            <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--slate-mid)]">Requested preferences</p>
            <div className="mt-3 space-y-3 text-sm text-[var(--brand-slate)]">
              <PreferenceRow label="Colors" value={formatRequestList(request.color_preferences)} />
              <PreferenceRow label="Option constraints" value={formatRequestList(request.option_constraints)} />
              <PreferenceRow label="Notes" value={request.notes?.trim() || "None provided"} />
            </div>
          </div>
          <div className="rounded-[1.3rem] border border-[var(--border-soft)] bg-[var(--surface-faint)] p-4">
            <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--slate-mid)]">Pricing context</p>
            <div className="mt-3 space-y-3 text-sm text-[var(--brand-slate)]">
              <PreferenceRow label="Search area" value={formatRequestSearchArea(request) ?? "Search area not set"} />
              <PreferenceRow label="Vehicle identity" value={requestIdentity?.trim_label || request.trim || "Not resolved"} />
              <PreferenceRow
                label="Target range"
                value={
                  targetSnapshot?.target_otd_low !== null &&
                  targetSnapshot?.target_otd_low !== undefined &&
                  targetSnapshot?.target_otd_high !== null &&
                  targetSnapshot?.target_otd_high !== undefined
                    ? `${formatMoney(targetSnapshot.target_otd_low)} to ${formatMoney(targetSnapshot.target_otd_high)}`
                    : "Not resolved"
                }
              />
            </div>
          </div>
        </div>
      </section>

      {showRecoveryPanel ? (
        <RequestRecoveryPanel
          requestId={request.id}
          purchaseState={request.purchase_state}
          searchCity={request.search_city}
          radiusMiles={request.radius_miles}
        />
      ) : null}

      <AutopilotReadinessPanel
        requestId={request.id}
        initialReadiness={autopilotReadiness}
        initialOutreachPlan={autopilotOutreachPlan}
        initialWalkAwayOtd={request.walk_away_otd}
        initialTargetOtd={request.target_otd}
      />

      <PilotProgressPanel requestId={request.id} />

      {strategy ? (
        <section id="strategy" className="rounded-[1.15rem] border border-[var(--border-soft)] bg-white p-4 shadow-[0_1px_2px_rgba(15,23,42,0.05)] sm:rounded-[1.35rem] sm:p-6">
          <div className="mb-5 flex items-center gap-3">
            <div className="rounded-2xl bg-[var(--brand-teal)]/10 p-3 text-[var(--brand-teal)]">
              <ShieldCheck className="h-5 w-5" />
            </div>
            <div>
              <h2 className="text-xl font-semibold text-[var(--brand-navy)] sm:text-2xl">Deterministic strategy</h2>
              <p className="text-sm text-[var(--brand-slate)]">
                Benchmark snapshot #{strategy.benchmark_snapshot.id} from {strategy.benchmark_snapshot.sample_size} live quote(s)
              </p>
            </div>
          </div>

          <div className="grid gap-4 md:grid-cols-4">
            <MetricCard label="Target range" value={`${formatMoney(strategy.target_otd_low)} - ${formatMoney(strategy.target_otd_high)}`} />
            <MetricCard label="Strong deal" value={formatMoney(strategy.strong_deal_threshold)} />
            <MetricCard label="Walk-away" value={formatMoney(strategy.walk_away_threshold)} />
            <MetricCard label="Next counter" value={formatMoney(strategy.recommended_next_counter)} />
          </div>

          <div className="mt-5 grid gap-4 lg:grid-cols-[1.1fr_0.9fr]">
            <div className="rounded-[1.4rem] border border-[var(--border-soft)] bg-[var(--surface-faint)] p-4">
              <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--slate-mid)]">Strategy notes</p>
              <div className="mt-3 space-y-2 text-sm leading-7 text-[var(--brand-slate)]">
                {strategy.explanation.map((line) => (
                  <p key={line}>{line}</p>
                ))}
              </div>
            </div>
            <div className="rounded-[1.4rem] border border-[var(--border-soft)] bg-[var(--surface-faint)] p-4">
              <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--slate-mid)]">Current floor</p>
              <p className="mt-3 text-3xl font-semibold text-[var(--brand-navy)]">
                {strategy.current_best_clean_otd ? formatMoney(strategy.current_best_clean_otd) : "Pending"}
              </p>
              <p className="mt-2 text-sm text-[var(--brand-slate)]">
                Best clean OTD across the rescued quote set.
              </p>
            </div>
          </div>

          <StrategyDetailsDisclosure strategy={strategy} compareTable={compareTable} request={request} pricePlan={pricePlan} />
        </section>
      ) : null}

      <div id="closing-audit">
        <ClosingAuditPanel requestId={request.id} conversations={visibleConversations} audits={closingAudits} />
      </div>

      <div className="grid grid-cols-1 gap-8 xl:grid-cols-[1.65fr_0.95fr]">
        <div className="space-y-8">
          <section
            id="sourcing-tab"
            className="rounded-[1.15rem] border border-[var(--border-soft)] bg-white p-4 shadow-[0_1px_2px_rgba(15,23,42,0.05)] sm:rounded-[1.35rem] sm:p-6"
          >
            <div className="mb-5 flex items-center gap-3">
              <div className="rounded-2xl bg-[var(--surface-mist)] p-3 text-[var(--brand-slate)]">
                <BadgeDollarSign className="h-5 w-5" />
              </div>
              <div>
                <h2 className="text-xl font-semibold text-[var(--brand-navy)] sm:text-2xl">Sourcing</h2>
                <p className="text-sm text-[var(--brand-slate)]">
                  Stock-level inventory candidates and first-contact hook status.
                </p>
              </div>
            </div>

            <div className="grid gap-3 md:grid-cols-3">
              <Metric label="Candidates" value={visibleInventoryCandidates.length.toString()} />
              <Metric label="High confidence" value={highConfidenceInventoryCandidates.toString()} />
              <Metric label="Outreach ready" value={outreachReadyInventoryCandidates.toString()} />
            </div>

            {visibleInventoryCandidates.length === 0 ? (
              <div className="mt-4 rounded-2xl border border-[var(--border-soft)] bg-[var(--surface-faint)] px-4 py-6 text-sm text-[var(--slate-mid)]">
                No stock-level candidates are stored yet. Restart sourcing to run the licensed-provider inventory pass.
              </div>
            ) : (
              <div className="mt-4 grid gap-3">
                {visibleInventoryCandidates.map((candidate) => (
                  <article key={candidate.inventory_snapshot_id} className="rounded-2xl border border-[var(--border-soft)] bg-[var(--surface-faint)] p-4">
                    <div className="flex flex-col gap-3 md:flex-row md:items-start md:justify-between">
                      <div>
                        <p className="text-sm font-semibold text-[var(--brand-navy)]">
                          {candidate.dealer?.rooftop_name ?? "Dealer pending"}
                        </p>
                        <p className="mt-1 text-xs text-[var(--brand-slate)]">
                          {candidate.dealer ? `${candidate.dealer.city}, ${candidate.dealer.state}` : "Dealer record not linked"}
                        </p>
                        <p className="mt-2 text-base font-semibold text-[var(--brand-navy)]">
                          {formatInventoryCandidateTitle(candidate)}
                        </p>
                        <p className="mt-1 text-xs text-[var(--brand-slate)]">
                          {candidate.vin ? `VIN ${candidate.vin}` : "VIN not shown"}
                          {candidate.stock_number ? ` | Stock ${candidate.stock_number}` : ""}
                        </p>
                      </div>
                      <div className="flex flex-wrap gap-2 md:justify-end">
                        <span className={confidenceBadgeClassName(candidate.inventory_confidence_score)}>
                          {confidenceLabel(candidate.inventory_confidence_score)}
                        </span>
                        <span className={freshnessBadgeClassName(candidate.freshness_hours)}>
                          {freshnessLabel(candidate.freshness_hours)}
                        </span>
                        <span className="rounded-full border border-[var(--border-soft)] bg-white px-2.5 py-1 text-xs font-medium text-[var(--brand-slate)]">
                          {candidate.source_badge}
                        </span>
                      </div>
                    </div>

                    <div className="mt-3 grid gap-3 md:grid-cols-4">
                      <Metric label="Advertised" value={formatMoney(candidate.advertised_price)} />
                      <Metric label="MSRP" value={formatMoney(candidate.msrp)} />
                      <Metric label="Availability" value={formatMachineLabel(candidate.availability_status)} />
                      <Metric label="Policy" value={formatMachineLabel(candidate.policy_status)} />
                    </div>

                    <div className="mt-3 flex flex-wrap gap-2 text-xs">
                      {candidate.market_gap_summary ? (
                        <span className={marketGapBadgeClassName(candidate.market_gap_summary.allowed_claim_level)}>
                          Market gap {candidate.market_gap_summary.allowed_claim_level === "market_gap" ? "allowed" : "blocked"} | {candidate.market_gap_summary.comparable_count} comps / {candidate.market_gap_summary.dealer_count} dealers
                        </span>
                      ) : (
                        <span className="rounded-full border border-[var(--border-soft)] bg-white px-2.5 py-1 font-medium text-[var(--brand-slate)]">
                          Market gap not computed
                        </span>
                      )}
                      {candidate.market_gap_summary?.target_price_gap !== null && candidate.market_gap_summary?.target_price_gap !== undefined ? (
                        <span className="rounded-full border border-[var(--border-soft)] bg-white px-2.5 py-1 font-medium text-[var(--brand-slate)]">
                          Target gap {formatMoney(candidate.market_gap_summary.target_price_gap)}
                        </span>
                      ) : null}
                    </div>

                    <InventoryHookActions
                      requestId={request.id}
                      dealerId={candidate.dealer?.id ?? null}
                      candidate={candidate}
                    />
                  </article>
                ))}
              </div>
            )}
          </section>

          <section
            id="compare-board"
            className="rounded-[1.15rem] border border-[var(--border-soft)] bg-white p-4 shadow-[0_1px_2px_rgba(15,23,42,0.05)] sm:rounded-[1.35rem] sm:p-6"
          >
            <div className="mb-5 flex items-center gap-3">
              <div className="rounded-2xl bg-[var(--surface-mist)] p-3 text-[var(--brand-slate)]">
                <Scale className="h-5 w-5" />
              </div>
              <div>
                <h2 className="text-xl font-semibold text-[var(--brand-navy)] sm:text-2xl">Compare table</h2>
                <p className="text-sm text-[var(--brand-slate)]">
                  Quotes are ranked on clean OTD after stripping suspicious add-ons.
                </p>
              </div>
            </div>

            {compareTable.length === 0 ? (
              <div className="rounded-2xl border border-[var(--border-soft)] bg-[var(--surface-faint)] px-4 py-6 text-sm text-[var(--slate-mid)]">
                {request.status_note ?? "No quotes yet. Upload a dealer quote or wait for an inbound dealer response to populate the compare table."}
              </div>
            ) : (
              <div className="overflow-hidden rounded-[1.3rem] border border-[var(--border-soft)]">
                <div className="overflow-x-auto">
                  <table className="w-full border-collapse text-left">
                    <thead>
                      <tr className="border-b border-[var(--border-soft)] bg-[var(--surface-faint)] text-xs uppercase tracking-[0.18em] text-[var(--brand-slate)]">
                        <th className="px-4 py-3 font-medium">Dealer</th>
                        <th className="px-4 py-3 text-right font-medium">Quoted OTD</th>
                        <th className="px-4 py-3 text-right font-medium">Clean OTD</th>
                        <th className="px-4 py-3 text-right font-medium">Fee flags</th>
                        <th className="px-4 py-3 text-right font-medium">Vs target</th>
                        <th className="px-4 py-3 text-right font-medium">Source</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[var(--border-soft)] text-sm">
                      {compareTable.map((row, index) => (
                        <Fragment key={row.quote_id}>
                          <tr className={index === 0 ? "bg-[var(--surface-faint)]" : ""}>
                            <td className="px-4 py-4">
                              <p className="font-medium text-[var(--brand-navy)]">{row.dealer_name}</p>
                              <p className="mt-1 text-xs text-[var(--slate-mid)]">
                                {row.has_suspicious_fees ? `${row.suspicious_fee_lines.length} fee flag${row.suspicious_fee_lines.length === 1 ? "" : "s"}` : "Clean fee profile"}
                              </p>
                              {row.parse_confidence < 0.65 || row.quote_status === "needs_clarification" ? (
                                <p className="mt-1 text-xs font-medium text-amber-700">Low-confidence parse. Confirm before relying on this OTD.</p>
                              ) : (
                                <p className="mt-1 text-xs text-[var(--slate-mid)]">{confidenceLabel(row.parse_confidence)}</p>
                              )}
                            </td>
                            <td className="px-4 py-4 text-right text-[var(--brand-slate)]">{formatMoney(row.quoted_otd)}</td>
                            <td className="px-4 py-4 text-right font-semibold text-[var(--brand-navy)]">{formatMoney(row.clean_otd)}</td>
                            <td className={`px-4 py-4 text-right ${row.has_suspicious_fees ? "text-amber-700" : "text-emerald-700"}`}>
                              {row.suspicious_fees_total > 0 ? formatMoney(row.suspicious_fees_total) : "Clear"}
                            </td>
                            <td className={`px-4 py-4 text-right ${row.delta_to_target <= 0 ? "text-emerald-700" : "text-amber-700"}`}>
                              {row.delta_to_target <= 0 ? "" : "+"}
                              {formatMoney(Math.abs(row.delta_to_target))}
                            </td>
                            <td className="px-4 py-4 text-right">
                              {row.source_artifact_id ? (
                                <Link
                                  href={artifactContentHref(row.source_artifact_id)}
                                  target="_blank"
                                  rel="noreferrer"
                                  className="inline-flex items-center justify-end rounded-full border border-[var(--border-soft)] bg-white px-3 py-1 text-xs font-medium text-[var(--brand-navy)] transition hover:border-[var(--brand-teal)]/35 hover:text-[var(--brand-teal)]"
                                >
                                  {formatSourceLinkLabel(row.source_content_type)}
                                </Link>
                              ) : (
                                <span className="text-xs text-[var(--slate-mid)]">No file</span>
                              )}
                            </td>
                          </tr>
                          {row.suspicious_fee_lines.length > 0 ? (
                            <tr>
                              <td colSpan={6} className="bg-amber-50/70 px-4 py-3">
                                <FlaggedFeeList fees={row.suspicious_fee_lines} compact />
                              </td>
                            </tr>
                          ) : null}
                        </Fragment>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </section>

          <section id="dealer-threads" className="space-y-6">
            <h2 className="flex items-center gap-2 text-xl font-semibold sm:text-2xl">
              <MessagesSquare className="h-6 w-6 text-[var(--brand-slate)]" />
              Dealer threads
            </h2>

            {hiddenConversationCount > 0 ? (
              <div className="rounded-2xl border border-[var(--border-soft)] bg-[var(--surface-faint)] px-4 py-3 text-sm text-[var(--brand-slate)]">
                Hidden {hiddenConversationCount} internal QA thread{hiddenConversationCount === 1 ? "" : "s"} from the live request view.
              </div>
            ) : null}

            {visibleConversations.length === 0 ? (
              <div className="rounded-[1.15rem] border border-[var(--border-soft)] bg-white p-8 text-center shadow-[0_1px_2px_rgba(15,23,42,0.04)] sm:rounded-[1.35rem]">
                <p className="text-[var(--brand-slate)]">No dealer threads yet.</p>
                <p className="mt-2 text-sm text-[var(--slate-mid)]">
                  {request.status_note ?? "Create matching dealers or upload quote artifacts to populate the rescue flow."}
                </p>
              </div>
            ) : (
              visibleConversations.map((conversation) => {
                const latestQuote = conversation.quotes[0] ?? null;
                const flaggedFees = latestQuote?.fees.filter((fee) => fee.is_suspicious || (fee.type === "addon" && !fee.is_mandatory)) ?? [];
                const target = resolveConversationTarget(conversation);
                const voiceAttempts = conversation.voice_attempts ?? [];
                const latestVoiceAttempt = voiceAttempts[0] ?? null;
                const duplicateName = duplicateConversationNames.has(conversation.dealer?.rooftop_name || "");
                return (
                  <div
                    key={conversation.id}
                    className="overflow-hidden rounded-[1.15rem] border border-[var(--border-soft)] bg-white shadow-[0_1px_2px_rgba(15,23,42,0.04)] sm:rounded-[1.35rem]"
                  >
                    <div className="flex flex-col gap-3 border-b border-[var(--border-soft)] bg-[var(--surface-faint)] p-4 sm:flex-row sm:items-center sm:justify-between">
                      <div className="flex flex-col">
                        <h4 className="text-lg font-semibold text-[var(--brand-navy)]">
                          {formatConversationHeading(conversation, duplicateName)}
                        </h4>
                        <span className="break-words text-sm text-[var(--slate-mid)]">
                          {conversation.dealer?.city}, {conversation.dealer?.state}
                          {conversation.dealer?.primary_domain ? ` • ${conversation.dealer.primary_domain}` : ""}
                        </span>
                        {duplicateName && target ? (
                          <span className="mt-2 text-xs font-medium uppercase tracking-[0.14em] text-[var(--brand-slate)]">
                            Alternate route for the same rooftop
                          </span>
                        ) : null}
                        <div className="mt-2 flex flex-wrap gap-2">
                          <span className={threadMetaBadgeClassName("channel")}>
                            {formatConversationChannelLabel(conversation.channel)}
                          </span>
                          {conversation.channel_strategy ? (
                            <span className={threadMetaBadgeClassName("strategy")}>
                              {formatConversationStrategyLabel(conversation.channel_strategy)}
                            </span>
                          ) : null}
                          {target ? (
                            <span className={threadMetaBadgeClassName("target")}>
                              {formatConversationTargetLabel(conversation.channel, target)}
                            </span>
                          ) : null}
                          {voiceAttempts.length > 0 ? (
                            <span className={threadMetaBadgeClassName("target")}>
                              {voiceAttempts.length} phone attempt{voiceAttempts.length === 1 ? "" : "s"}
                              {latestVoiceAttempt ? ` | ${formatVoiceAttemptResult(latestVoiceAttempt)}` : ""}
                            </span>
                          ) : null}
                        </div>
                      </div>
                      <div className="text-left sm:text-right">
                        {latestQuote ? (
                          <>
                            <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--slate-mid)]">Latest clean OTD</p>
                            <p className="text-xl font-semibold text-[var(--brand-navy)]">
                              {formatMoney(latestQuote.clean_out_the_door_total)}
                            </p>
                          </>
                        ) : (
                          <span className="text-sm italic text-[var(--brand-slate)]">Awaiting quote</span>
                        )}
                        <div className="mt-3">
                          <ZenGuideContextButton
                            contextType="conversation"
                            contextId={conversation.id}
                            selectedAction="Summarize this dealer thread"
                            label="Ask ZenGuide"
                          />
                        </div>
                      </div>
                    </div>

                    <div className="space-y-6 p-4 sm:p-6">
                      {conversation.dealer_tags.length > 0 ? (
                        <div className="rounded-[1.2rem] border border-[var(--border-soft)] bg-[var(--surface-faint)] p-4">
                          <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--slate-mid)]">Conversation tags</p>
                          <div className="mt-3 flex flex-wrap gap-2">
                            {conversation.dealer_tags.map((tag) => (
                              <span key={tag.id} className={dealerTagBadgeClassName(tag.category, tag.auto_applied)}>
                                {formatDealerTagLabel(tag.board_square, tag.tag)} ({Math.round(tag.confidence * 100)}%)
                              </span>
                            ))}
                          </div>
                        </div>
                      ) : null}

                      {voiceAttempts.length > 0 ? <VoiceAttemptPanel attempts={voiceAttempts} /> : null}

                      {latestQuote ? (
                        <>
                          <div className="grid gap-3 rounded-[1.2rem] border border-[var(--border-soft)] bg-[var(--surface-faint)] p-4 md:grid-cols-4">
                            <Metric label="Vehicle" value={formatMoney(latestQuote.vehicle_price)} />
                            <Metric label="Quoted OTD" value={formatMoney(latestQuote.out_the_door_total)} />
                            <Metric label="Clean OTD" value={formatMoney(latestQuote.clean_out_the_door_total)} />
                            <Metric label="Suspicious fees" value={formatMoney(latestQuote.suspicious_fees_total)} />
                          </div>
                          {flaggedFees.length > 0 ? (
                            <div className="rounded-[1.2rem] border border-amber-200 bg-amber-50/80 p-4">
                              <p className="text-xs font-semibold uppercase tracking-[0.16em] text-amber-800">Flagged fee details</p>
                              <div className="mt-3">
                                <FlaggedFeeList fees={flaggedFees} />
                              </div>
                            </div>
                          ) : null}
                        </>
                      ) : null}

                      {conversation.messages.map((message) => (
                        <div
                          key={message.id}
                          className={`flex flex-col ${
                            message.direction === "outbound" ? "items-end" : "items-start"
                          }`}
                        >
                          <p className="mb-1 px-1 text-xs text-[var(--slate-mid)]">
                            {message.direction === "outbound"
                              ? "OTDZEN Agent"
                              : `${conversation.dealer?.rooftop_name ?? "Dealer"} Sales`}
                          </p>
                          <div
                            className={`max-w-full rounded-2xl p-4 sm:max-w-[88%] ${
                              message.direction === "outbound"
                                ? "rounded-tr-sm border border-[var(--brand-teal)]/25 bg-[var(--surface-splash)] text-[var(--brand-navy)]"
                                : "rounded-tl-sm border border-[var(--border-soft)] bg-[var(--surface-mist)] text-[var(--brand-slate)]"
                            }`}
                          >
                            <p className="mb-2 border-b border-[var(--border-soft)] pb-2 text-sm font-medium">
                              {message.subject}
                            </p>
                            <p className="whitespace-pre-wrap text-sm">{message.body_text}</p>
                            <div className="mt-3 flex flex-wrap items-center gap-2 text-[11px] uppercase tracking-[0.12em] text-[var(--brand-slate)]">
                              <span>
                                {message.direction === "outbound" ? (
                                  <LocalTimestamp value={message.sent_at} fallback="Unknown time" />
                                ) : (
                                  <LocalTimestamp value={message.received_at} fallback="Unknown time" />
                                )}
                              </span>
                              {message.delivery_status ? (
                                <span className={statusBadgeClassName(message.delivery_status, "delivery")}>
                                  {formatDeliveryStatusLabel(message.delivery_status)}
                                </span>
                              ) : null}
                              {message.parse_status && message.parse_status !== "not_applicable" ? (
                                <span className={statusBadgeClassName(message.parse_status, "parse")}>
                                  {formatParseStatusLabel(message.parse_status)}
                                </span>
                              ) : null}
                              {message.policy_decision_json ? (
                                <span className={policyDecisionBadgeClassName(message.policy_decision_json)}>
                                  {formatPolicyDecisionLabel(message)}
                                </span>
                              ) : null}
                            </div>

                            {message.delivery_status === "invalid_contact" ? (
                              <div className="mt-3 rounded-2xl border border-rose-200 bg-rose-50 px-3 py-2 text-xs leading-5 text-rose-800">
                                Invalid contact capture. This message is retained for audit only and is not a usable dealer email.
                                {message.invalid_contact_reason ? ` Reason: ${formatMachineLabel(message.invalid_contact_reason)}.` : ""}
                              </div>
                            ) : null}

                            {message.delivery_status === "blocked" || message.requires_buyer_approval ? (
                              <div className="mt-3 rounded-2xl border border-amber-200 bg-amber-50 px-3 py-2 text-xs leading-5 text-amber-800">
                                Policy held this outbound draft before delivery
                                {message.approval_gate_id ? ` and opened approval gate #${message.approval_gate_id}` : ""}.
                                This is not sent email.
                              </div>
                            ) : message.direction === "outbound" && ["draft", "queued"].includes(message.delivery_status ?? "") ? (
                              <div className="mt-3 rounded-2xl border border-[var(--border-soft)] bg-white px-3 py-2 text-xs leading-5 text-[var(--brand-slate)]">
                                Draft pending send: retained for review and audit; this message has not been delivered to the dealer.
                              </div>
                            ) : null}

                            {message.dealer_tags.length > 0 ? (
                              <div className="mt-3 flex flex-wrap gap-2">
                                {message.dealer_tags.map((tag) => (
                                  <span key={tag.id} className={dealerTagBadgeClassName(tag.category, tag.auto_applied)}>
                                    {formatDealerTagLabel(tag.board_square, tag.tag)}
                                  </span>
                                ))}
                              </div>
                            ) : null}

                            {message.attachments.length > 0 ? (
                              <div className="mt-3 space-y-2">
                                {message.attachments.map((attachment) => {
                                  const artifactId = attachment.artifact_id ?? attachment.storage_path;

                                  return (
                                    <div
                                      key={attachment.id}
                                      className="rounded-2xl border border-[var(--border-soft)] bg-[var(--surface-faint)] px-3 py-2 text-xs text-[var(--brand-slate)]"
                                    >
                                      <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
                                        <div>
                                          <p className="font-medium text-[var(--brand-navy)]">{attachment.filename}</p>
                                          <p className="mt-1 text-[var(--brand-slate)]">
                                            {attachment.content_type} | {formatKilobytes(attachment.size_bytes)}
                                          </p>
                                        </div>
                                        {artifactId ? (
                                          <Link
                                            href={artifactContentHref(artifactId)}
                                            target="_blank"
                                            rel="noreferrer"
                                            className="inline-flex w-fit items-center rounded-full border border-[var(--border-soft)] bg-white px-3 py-1 text-[11px] font-medium text-[var(--brand-navy)] transition hover:border-[var(--brand-teal)]/35 hover:text-[var(--brand-teal)]"
                                          >
                                            {formatSourceLinkLabel(attachment.content_type)}
                                          </Link>
                                        ) : null}
                                      </div>
                                    </div>
                                  );
                                })}
                              </div>
                            ) : null}

                            {message.delivery_events.length > 0 ? (
                              <div className="mt-3 space-y-2 rounded-2xl border border-[var(--border-soft)] bg-[var(--surface-faint)] p-3">
                                <p className="text-[11px] font-semibold uppercase tracking-[0.14em] text-[var(--brand-slate)]">
                                  Delivery timeline
                                </p>
                                {message.delivery_events.map((event) => (
                                  <div key={event.id} className="flex items-center justify-between gap-3 text-xs text-[var(--brand-slate)]">
                                    <span>{formatDeliveryStatusLabel(event.event_type)}</span>
                                    <span className="text-[var(--slate-mid)]">
                                      <LocalTimestamp value={event.occurred_at ?? event.created_at} fallback="Unknown time" />
                                    </span>
                                  </div>
                                ))}
                              </div>
                            ) : null}

                            {message.direction === "inbound" &&
                            ["needs_clarification", "skipped"].includes(message.parse_status ?? "") ? (
                              <MessageReprocessAction messageId={message.id} />
                            ) : null}
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                );
              })
            )}
          </section>

          <ArtifactSection
            requestId={request.id}
            conversations={visibleConversations}
            artifacts={visibleArtifacts}
            hiddenArtifactCount={hiddenArtifactCount}
          />
        </div>

        <div className="space-y-6">
          {automationHealth ? (
            <section
              id="channel-automation"
              className="rounded-[1.15rem] border border-[var(--border-soft)] bg-white p-4 shadow-[0_1px_2px_rgba(15,23,42,0.05)] sm:rounded-[1.35rem] sm:p-5"
            >
              <div className="mb-4 flex items-center gap-3">
                <div className="rounded-2xl bg-sky-300/10 p-3 text-sky-300">
                  <ShieldCheck className="h-5 w-5" />
                </div>
                <div>
                  <h3 className="text-lg font-semibold text-[var(--brand-navy)]">Channel Automation</h3>
                  <p className="text-sm text-[var(--brand-slate)]">
                    Buyer-safe status for email, website, SMS, voice, and contact discovery.
                  </p>
                </div>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <Metric label="Channels" value={automationHealth.channel_count.toString()} />
                <Metric label="Needs attention" value={automationHealth.total_stuck_count.toString()} />
                <Metric label="Policy holds" value={automationHealth.total_policy_blocked_count.toString()} />
                <Metric label="Checked" value={<LocalTimestamp value={automationHealth.generated_at} fallback="Just now" />} />
              </div>

              <div className="mt-4 space-y-3">
                {automationHealth.channels.map((channel) => (
                  <article key={channel.channel} className="rounded-2xl border border-[var(--border-soft)] bg-[var(--surface-faint)] p-3">
                    <div className="flex items-start justify-between gap-3">
                      <div>
                        <p className="text-sm font-semibold text-[var(--brand-navy)]">
                          {formatAutomationChannelLabel(channel.channel)}
                        </p>
                        <p className="mt-1 text-xs text-[var(--brand-slate)]">
                          {channel.recommended_next_action}
                        </p>
                      </div>
                      <span className={automationStatusBadgeClassName(channel)}>
                        {automationStatusLabel(channel)}
                      </span>
                    </div>

                    <div className="mt-3 grid grid-cols-3 gap-2 text-xs">
                      <MiniMetric label="Pending" value={channel.pending_count.toString()} />
                      <MiniMetric label="Blocked" value={channel.blocked_count.toString()} />
                      <MiniMetric label="Stuck" value={channel.stuck_count.toString()} />
                    </div>

                    <div className="mt-3 space-y-1 text-xs text-[var(--brand-slate)]">
                      <p>
                        Last attempt:{" "}
                        <span className="text-[var(--brand-navy)]">
                          <LocalTimestamp value={channel.last_attempt_at} fallback="None yet" />
                        </span>
                      </p>
                      {channel.latest_error_reason ? (
                        <p className="text-amber-700">Latest note: {channel.latest_error_reason}</p>
                      ) : null}
                      {channel.stuck_reasons.length > 0 ? (
                        <ul className="space-y-1">
                          {channel.stuck_reasons.map((reason) => (
                            <li key={reason}>- {reason}</li>
                          ))}
                        </ul>
                      ) : null}
                    </div>
                  </article>
                ))}
              </div>
            </section>
          ) : null}

            <section id="dealer-coverage" className="rounded-[1.15rem] border border-[var(--border-soft)] bg-white p-4 shadow-[0_1px_2px_rgba(15,23,42,0.05)] sm:rounded-[1.35rem] sm:p-5">
            <div className="mb-4 flex items-center gap-3">
              <div className="rounded-2xl bg-[var(--brand-teal)]/10 p-3 text-[var(--brand-teal)]">
                <MessagesSquare className="h-5 w-5" />
              </div>
              <div>
                <h3 className="text-lg font-semibold text-[var(--brand-navy)]">Dealer coverage</h3>
                <p className="text-sm text-[var(--brand-slate)]">
                  Exact units, preferred local-market coverage, and live outreach status.
                </p>
              </div>
            </div>

            {coverage ? (
              <>
                <div className="grid grid-cols-2 gap-3">
                  <Metric label="Matching dealers" value={visibleCoverageDealers.length.toString()} />
                  <Metric label="Direct email ready" value={visibleCoverageDirectEmailReady.toString()} />
                  <Metric label="Missing direct email" value={(visibleCoverageDealers.length - visibleCoverageDirectEmailReady).toString()} />
                  <Metric label="In preferred market" value={visibleCoveragePreferredMarket.toString()} />
                  <Metric label="Exact inventory" value={visibleCoverageExactInventory.toString()} />
                  <Metric label="Threads started" value={visibleCoverageThreadsStarted.toString()} />
                  <Metric label="Website checks queued" value={visibleCoverageQueued.toString()} />
                  <Metric label="Website checks started" value={visibleCoverageAttemptTotal.toString()} />
                  <Metric label="Website checks succeeded" value={visibleCoverageSuccesses.toString()} />
                  <Metric label="Dealers called" value={visibleCoveragePhoneDealerTotal.toString()} />
                  <Metric label="Phone attempts" value={visibleCoveragePhoneAttemptTotal.toString()} />
                  <Metric label="Remaining plan slots" value={coverage.remaining_outreach_slots.toString()} />
                </div>

                {hiddenCoverageDealerCount > 0 ? (
                  <p className="mt-4 rounded-2xl border border-[var(--border-soft)] bg-[var(--surface-faint)] px-4 py-3 text-sm text-[var(--brand-slate)]">
                    Hidden {hiddenCoverageDealerCount} internal QA dealer route{hiddenCoverageDealerCount === 1 ? "" : "s"} from live coverage.
                  </p>
                ) : null}

                {coverage.search_expanded ? (
                  <p className="mt-4 rounded-2xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
                    No matching dealers were found inside the current preferred coverage, so sourcing expanded to the wider dealer set.
                  </p>
                ) : null}

                {coverage.coverage_capped ? (
                  <p className="mt-4 rounded-2xl border border-sky-300/20 bg-sky-300/10 px-4 py-3 text-sm text-sky-800">
                    {coverage.plan_tier ? `${coverage.plan_tier} plan` : "Current plan"} caps automatic outreach at {coverage.plan_max_dealer_outreach} dealer thread(s). Coverage below now distinguishes between stores that were eligible, stores missing a direct email, and stores where website contact discovery has or has not run.
                  </p>
                ) : null}

                <div className="mt-4 space-y-3">
                  {visibleCoverageDealers.length === 0 ? (
                    <div className="rounded-2xl border border-[var(--border-soft)] bg-[var(--surface-faint)] px-4 py-4 text-sm text-[var(--slate-mid)]">
                      No eligible dealer coverage is available for this request yet.
                    </div>
                  ) : (
                    visibleCoverageDealers.map((entry) => (
                      <article key={entry.dealer.id} className="rounded-2xl border border-[var(--border-soft)] bg-[var(--surface-faint)] p-4">
                        <div className="flex items-start justify-between gap-3">
                          <div>
                            <p className="text-sm font-semibold text-[var(--brand-navy)]">{entry.dealer.rooftop_name}</p>
                            <p className="mt-1 text-xs text-[var(--brand-slate)]">
                              {entry.dealer.city}, {entry.dealer.state}
                              {entry.within_search_area ? " | Preferred coverage" : " | Expanded coverage"}
                              {formatDealerDistance(entry.approximate_distance_miles)}
                            </p>
                            <p className="mt-1 text-xs text-[var(--slate-mid)]">
                              {entry.contact_email_available
                                ? `Stored fallback email ${entry.dealer.contact_email || "on file"}`
                                : "No fallback email on file yet"}
                            </p>
                          </div>
                          <span className={coverageStatusClassName(entry.outreach_status)}>
                            {formatCoverageStatusLabel(entry.outreach_status)}
                          </span>
                        </div>

                        {entry.inventory_units.length > 0 ? (
                          <div className="mt-3 space-y-2">
                            {entry.inventory_units.map((unit) => (
                              <div key={unit.id} className="rounded-2xl border border-[var(--border-soft)] bg-[var(--surface-faint)] p-3">
                                <p className="text-sm font-medium text-[var(--brand-navy)]">
                                  {unit.year_range} {unit.make} {unit.model} {unit.trim}
                                </p>
                                <p className="mt-1 text-xs text-[var(--brand-slate)]">
                                  {unit.vin ? `VIN ${unit.vin}` : "VIN not shown"}
                                  {unit.stock_number ? ` | Stock ${unit.stock_number}` : ""}
                                  {unit.drivetrain ? ` | ${unit.drivetrain}` : ""}
                                </p>
                                <p className="mt-2 text-xs text-[var(--brand-slate)]">
                                  Asking {formatMoney(unit.advertised_price)} | MSRP {formatMoney(unit.msrp)}
                                </p>
                                {unit.listing_url ? (
                                  <Link
                                    href={unit.listing_url}
                                    target="_blank"
                                    rel="noreferrer"
                                    className="mt-2 inline-flex text-xs text-[var(--brand-teal)] hover:underline"
                                  >
                                    Open listing
                                  </Link>
                                ) : null}
                              </div>
                            ))}
                          </div>
                        ) : null}

                        {entry.status_reason ? (
                          <p className="mt-3 text-xs leading-6 text-[var(--brand-slate)]">{entry.status_reason}</p>
                        ) : null}

                        {(entry.contact_discovery_status ||
                          entry.contact_discovery_attempt_count > 0 ||
                          entry.outreach_status.startsWith("contact_discovery_")) ? (
                          <div className="mt-3 rounded-2xl border border-[var(--border-soft)] bg-[var(--surface-faint)] px-3 py-3 text-xs leading-6 text-[var(--brand-slate)]">
                            <p className="font-semibold uppercase tracking-[0.14em] text-[var(--brand-slate)]">Website contact discovery</p>
                            <div className="mt-2 flex flex-wrap gap-2">
                              <span className={threadMetaBadgeClassName("strategy")}>
                                {formatContactDiscoveryStatusLabel(
                                  entry.contact_discovery_status ??
                                    (entry.outreach_status === "contact_discovery_queued" ? "queued" : null),
                                )}
                              </span>
                              {entry.contact_discovery_attempt_count > 0 ? (
                                <span className={threadMetaBadgeClassName("target")}>
                                  {entry.contact_discovery_attempt_count} attempt{entry.contact_discovery_attempt_count === 1 ? "" : "s"}
                                </span>
                              ) : null}
                            </div>
                            {entry.contact_discovery_last_attempt_at ? (
                              <p className="mt-1 text-[var(--slate-mid)]">
                                Last attempt <LocalTimestamp value={entry.contact_discovery_last_attempt_at} fallback="Unknown time" />
                              </p>
                            ) : null}
                            {describeContactDiscoveryProgress(entry) ? (
                              <p className="mt-2 text-[var(--brand-slate)]">{describeContactDiscoveryProgress(entry)}</p>
                            ) : null}
                          </div>
                        ) : null}

                        <div className="mt-3 flex flex-wrap gap-3 text-xs text-[var(--slate-mid)]">
                          {entry.latest_sent_at ? <span>Last sent <LocalTimestamp value={entry.latest_sent_at} fallback="Unknown time" /></span> : null}
                          {entry.last_activity_at ? <span>Last activity <LocalTimestamp value={entry.last_activity_at} fallback="Unknown time" /></span> : null}
                          {entry.quote_count > 0 ? <span>{entry.quote_count} quote(s)</span> : null}
                          {entry.voice_attempt_count > 0 ? (
                            <span>
                              {entry.voice_attempt_count} phone attempt{entry.voice_attempt_count === 1 ? "" : "s"}
                              {entry.voice_status ? ` | ${formatMachineLabel(entry.voice_result || entry.voice_status)}` : ""}
                            </span>
                          ) : entry.quote_count === 0 ? (
                            <span>No phone escalation yet</span>
                          ) : null}
                        </div>

                        {entry.contact_discovery_available && entry.quote_count === 0 ? (
                          <ContactDiscoveryAction dealerId={entry.dealer.id} requestId={request.id} compact />
                        ) : null}
                      </article>
                    ))
                  )}
                </div>
              </>
            ) : (
              <div className="rounded-2xl border border-[var(--border-soft)] bg-[var(--surface-faint)] px-4 py-4 text-sm text-[var(--slate-mid)]">
                Dealer coverage is unavailable right now.
              </div>
            )}
          </section>

            <section id="request-activity" className="rounded-[1.15rem] border border-[var(--border-soft)] bg-white p-4 shadow-[0_1px_2px_rgba(15,23,42,0.05)] sm:rounded-[1.35rem] sm:p-5">
            <div className="mb-4 flex items-center gap-3">
              <div className="rounded-2xl bg-emerald-300/10 p-3 text-emerald-700">
                <Fingerprint className="h-5 w-5" />
              </div>
              <div>
                <h3 className="text-lg font-semibold text-[var(--brand-navy)]">Request activity</h3>
                <p className="text-sm text-[var(--brand-slate)]">
                  The live sourcing and outreach timeline for this request.
                </p>
              </div>
            </div>

            {hiddenActivityCount > 0 ? (
              <div className="mb-4 rounded-2xl border border-[var(--border-soft)] bg-[var(--surface-faint)] px-4 py-3 text-sm text-[var(--brand-slate)]">
                Hidden {hiddenActivityCount} low-signal system event{hiddenActivityCount === 1 ? "" : "s"} so the request timeline stays readable.
              </div>
            ) : null}

            {visibleActivity.length === 0 ? (
              <div className="rounded-2xl border border-[var(--border-soft)] bg-[var(--surface-faint)] px-4 py-4 text-sm text-[var(--slate-mid)]">
                No request activity has been recorded yet.
              </div>
            ) : (
              <div className="space-y-3">
                {visibleActivity.slice(0, 10).map((event) => {
                  const summary = summarizeAuditEvent(event);
                  const keyFacts = buildAuditKeyFacts(event);

                  return (
                  <article key={event.id} className="rounded-2xl border border-[var(--border-soft)] bg-[var(--surface-faint)] p-4">
                    <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                      <div>
                        <p className="text-sm font-semibold text-[var(--brand-navy)]">{formatAuditEventLabel(event.event_type)}</p>
                        <p className="mt-1 text-xs text-[var(--brand-slate)]">
                          {event.actor_label} | {event.entity_type} #{event.entity_id}
                        </p>
                      </div>
                      <p className="text-xs text-[var(--slate-mid)]">
                        <LocalTimestamp value={event.created_at} fallback="Unknown time" />
                      </p>
                    </div>
                    {summary ? <p className="mt-3 text-sm leading-7 text-[var(--brand-slate)]">{summary}</p> : null}
                    {keyFacts.length > 0 ? (
                      <div className="mt-3 flex flex-wrap gap-2">
                        {keyFacts.map((fact) => (
                          <span
                            key={fact}
                            className="rounded-full border border-[var(--border-soft)] bg-[var(--surface-faint)] px-3 py-1 text-[11px] font-medium uppercase tracking-[0.12em] text-[var(--brand-slate)]"
                          >
                            {fact}
                          </span>
                        ))}
                      </div>
                    ) : null}
                    {Object.entries(event.payload_json ?? {})
                      .filter(([, value]) => typeof value === "string" || typeof value === "number")
                      .slice(0, 6).length > 0 ? (
                      <dl className="mt-3 grid gap-2 rounded-2xl border border-[var(--border-soft)] bg-[var(--surface-faint)] p-3 sm:grid-cols-2">
                        {Object.entries(event.payload_json ?? {})
                          .filter(([, value]) => typeof value === "string" || typeof value === "number")
                          .slice(0, 6)
                          .map(([key, value]) => (
                            <div key={key} className="min-w-0">
                              <dt className="text-[0.68rem] font-semibold uppercase tracking-[0.14em] text-[var(--brand-slate)]">
                                {key.replaceAll("_", " ")}
                              </dt>
                              <dd className="mt-0.5 truncate text-[11px] leading-6 text-[var(--brand-navy)]">
                                {String(value)}
                              </dd>
                            </div>
                          ))}
                      </dl>
                    ) : null}
                  </article>
                )})}
              </div>
            )}
          </section>

        </div>
      </div>
    </div>
  );
}

function ArtifactSection({
  requestId,
  conversations,
  artifacts,
  hiddenArtifactCount,
}: {
  requestId: number;
  conversations: ConversationRecord[];
  artifacts: ArtifactRecord[];
  hiddenArtifactCount: number;
}) {
  return (
    <section id="quote-files" className="rounded-[1.15rem] border border-[var(--border-soft)] bg-white p-4 shadow-[0_1px_2px_rgba(15,23,42,0.05)] sm:rounded-[1.35rem] sm:p-5">
      <div className="mb-4 flex items-center gap-3">
        <div className="rounded-2xl bg-[var(--brand-teal)]/10 p-3 text-[var(--brand-teal)]">
          <FileStack className="h-5 w-5" />
        </div>
        <div>
          <h3 className="text-lg font-semibold text-[var(--brand-navy)]">Quote files</h3>
          <p className="text-sm text-[var(--brand-slate)]">
            Upload dealer PDFs, email exports, or text quotes directly alongside the dealer thread they belong to.
          </p>
        </div>
      </div>

      <ArtifactUploadPanel requestId={requestId} conversations={conversations} />

      <div className="mt-5 space-y-3">
        {hiddenArtifactCount > 0 ? (
          <div className="rounded-2xl border border-[var(--border-soft)] bg-[var(--surface-faint)] px-4 py-3 text-sm text-[var(--brand-slate)]">
            Hidden {hiddenArtifactCount} internal QA artifact{hiddenArtifactCount === 1 ? "" : "s"} from the live request view.
          </div>
        ) : null}
        {artifacts.length === 0 ? (
          <div className="rounded-2xl border border-[var(--border-soft)] bg-[var(--surface-faint)] px-4 py-4 text-sm text-[var(--slate-mid)]">
            No uploaded artifacts yet.
          </div>
        ) : (
          artifacts.map((artifact) => (
            <div
              key={artifact.id}
              className="rounded-2xl border border-[var(--border-soft)] bg-[var(--surface-faint)] px-4 py-4"
            >
              <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
                <div>
                  <p className="text-sm font-medium text-[var(--brand-navy)]">{artifact.filename}</p>
                  <p className="mt-1 text-xs text-[var(--brand-slate)]">
                    {(artifact.size_bytes / 1024).toFixed(1)} KB | {artifact.content_type}
                  </p>
                </div>
                <div className="flex flex-wrap gap-2 sm:justify-end">
                  <span className="rounded-full border border-[var(--border-soft)] bg-[var(--surface-faint)] px-3 py-1 text-[11px] font-medium uppercase tracking-[0.16em] text-[var(--brand-slate)]">
                    {artifact.quote_ids.length > 0 ? `Quote ${artifact.quote_ids[0]}` : "Stored"}
                  </span>
                  <span className={artifactStatusBadgeClassName(artifact.status)}>
                    {formatArtifactStatusLabel(artifact.status)}
                  </span>
                  <Link
                    href={artifactContentHref(artifact.id)}
                    target="_blank"
                    rel="noreferrer"
                    className="inline-flex items-center rounded-full border border-[var(--border-soft)] bg-white px-3 py-1 text-[11px] font-medium uppercase tracking-[0.12em] text-[var(--brand-navy)] transition hover:border-[var(--brand-teal)]/35 hover:text-[var(--brand-teal)]"
                  >
                    {formatSourceLinkLabel(artifact.content_type)}
                  </Link>
                </div>
              </div>
              {artifact.extracted_text ? (
                <p className="mt-3 line-clamp-5 whitespace-pre-wrap text-xs leading-6 text-[var(--brand-slate)]">
                  {artifact.extracted_text}
                </p>
              ) : artifact.status === "failed" ? (
                <p className="mt-3 text-xs leading-6 text-rose-700">
                  Parser failed to extract a reliable normalized quote from this artifact. The file is retained for review.
                </p>
              ) : (
                <p className="mt-3 text-xs text-[var(--slate-mid)]">
                  No extractable text was found in this artifact.
                </p>
              )}
            </div>
          ))
        )}
      </div>
    </section>
  );
}

function VoiceAttemptPanel({ attempts }: { attempts: ConversationVoiceAttemptRecord[] }) {
  const visibleAttempts = attempts.slice(0, 4);

  return (
    <div className="rounded-[1.2rem] border border-sky-300/20 bg-sky-300/10 p-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div className="flex items-start gap-3">
          <div className="rounded-2xl bg-white/80 p-2 text-sky-700">
            <PhoneCall className="h-4 w-4" />
          </div>
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.16em] text-sky-100">Phone escalation</p>
            <p className="mt-1 text-sm text-[var(--brand-slate)]">
              {attempts.length} call attempt{attempts.length === 1 ? "" : "s"} logged for this dealer thread.
            </p>
          </div>
        </div>
        <span className={threadMetaBadgeClassName("strategy")}>
          Latest {formatVoiceAttemptResult(attempts[0])}
        </span>
      </div>

      <div className="mt-4 space-y-2">
        {visibleAttempts.map((attempt) => (
          <div key={attempt.id} className="rounded-2xl border border-[var(--border-soft)] bg-white px-3 py-3 text-xs leading-6 text-[var(--brand-slate)]">
            <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
              <div>
                <p className="font-semibold text-[var(--brand-navy)]">
                  Attempt {attempt.attempt_number ?? "-"} · {formatVoiceAttemptResult(attempt)}
                </p>
                <p className="text-[var(--slate-mid)]">
                  {attempt.target_phone_masked ? `Called ${attempt.target_phone_masked}` : "Phone target masked"}
                  {attempt.duration_seconds ? ` · ${attempt.duration_seconds}s` : ""}
                </p>
              </div>
              <p className="text-[var(--slate-mid)]">
                <LocalTimestamp
                  value={attempt.ended_at ?? attempt.started_at ?? attempt.created_at}
                  fallback="Unknown time"
                />
              </p>
            </div>
            {attempt.summary ? (
              <p className="mt-2 text-[var(--brand-slate)]">{attempt.summary}</p>
            ) : attempt.invalid_contact_reason ? (
              <p className="mt-2 text-rose-800">Rejected: {formatMachineLabel(attempt.invalid_contact_reason)}</p>
            ) : null}
            {attempt.followup_contact_email ? (
              <p className="mt-2 text-emerald-700">Captured follow-up email: {attempt.followup_contact_email}</p>
            ) : null}
          </div>
        ))}
      </div>

      {attempts.length > visibleAttempts.length ? (
        <p className="mt-3 text-xs text-[var(--slate-mid)]">
          Showing latest {visibleAttempts.length} of {attempts.length} call attempts.
        </p>
      ) : null}
    </div>
  );
}

function PreferenceRow({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <p className="text-xs font-semibold uppercase tracking-[0.14em] text-[var(--slate-mid)]">{label}</p>
      <p className="mt-1 leading-7 text-[var(--brand-slate)]">{value}</p>
    </div>
  );
}

function MetricCard({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="rounded-[1.3rem] border border-[var(--border-soft)] bg-[var(--surface-faint)] p-4">
      <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--slate-mid)]">{label}</p>
      <p className="mt-2 text-base font-semibold text-[var(--brand-navy)] sm:text-lg">{value}</p>
    </div>
  );
}

function Metric({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="rounded-2xl border border-[var(--border-soft)] bg-[var(--surface-faint)] px-4 py-3">
      <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--slate-mid)]">{label}</p>
      <p className="mt-2 text-sm font-semibold text-[var(--brand-navy)] sm:text-base">{value}</p>
    </div>
  );
}

function MiniMetric({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="rounded-xl border border-[var(--border-soft)] bg-white px-3 py-2">
      <p className="font-semibold uppercase tracking-[0.12em] text-[var(--slate-mid)]">{label}</p>
      <p className="mt-1 font-semibold text-[var(--brand-navy)]">{value}</p>
    </div>
  );
}

function formatAutomationChannelLabel(value: string) {
  const labels: Record<string, string> = {
    email: "Email",
    webform: "Website form",
    sms: "SMS bridge",
    voice: "Voice attempt",
    contact_discovery: "Contact discovery",
  };
  return labels[value] ?? value.replace(/_/g, " ");
}

function automationStatusLabel(channel: AutomationHealthRecord["channels"][number]) {
  if (channel.stuck_count > 0) {
    return "Needs review";
  }
  if (channel.policy_blocked_count > 0) {
    return "Policy hold";
  }
  if (channel.pending_count > 0) {
    return "In progress";
  }
  if (channel.configuration_status === "disabled" || channel.configuration_status === "missing_configuration") {
    return "Unavailable";
  }
  return "Ready";
}

function automationStatusBadgeClassName(channel: AutomationHealthRecord["channels"][number]) {
  const base = "inline-flex shrink-0 rounded-full border px-2.5 py-1 text-[11px] font-medium uppercase tracking-[0.12em]";
  if (channel.stuck_count > 0 || channel.recent_failure_count >= 3) {
    return `${base} border-rose-200 bg-rose-50 text-rose-800`;
  }
  if (channel.policy_blocked_count > 0 || channel.blocked_count > 0) {
    return `${base} border-amber-200 bg-amber-50 text-amber-800`;
  }
  if (channel.pending_count > 0) {
    return `${base} border-sky-300/20 bg-sky-300/10 text-sky-800`;
  }
  if (channel.configuration_status === "disabled" || channel.configuration_status === "missing_configuration") {
    return `${base} border-[var(--border-soft)] bg-white text-[var(--brand-slate)]`;
  }
  return `${base} border-[var(--brand-teal)]/20 bg-[var(--brand-teal)]/10 text-[var(--brand-teal)]`;
}

function FlaggedFeeList({ fees, compact = false }: { fees: QuoteFeeRecord[]; compact?: boolean }) {
  return (
    <div className={compact ? "grid gap-2 md:grid-cols-2" : "space-y-2"}>
      {fees.map((fee) => (
        <div key={fee.id} className="rounded-2xl border border-amber-200 bg-white px-3 py-2 text-sm text-[var(--brand-slate)]">
          <div className="flex flex-col gap-1 sm:flex-row sm:items-start sm:justify-between">
            <p className="font-semibold text-[var(--brand-navy)]">{fee.label}</p>
            <p className="font-semibold text-amber-800">{formatMoney(fee.amount)}</p>
          </div>
          <p className="mt-1 text-xs leading-5 text-amber-800">
            {fee.flag_reason ?? formatFeeFlagReason(fee)}
          </p>
        </div>
      ))}
    </div>
  );
}

function StrategyDetailsDisclosure({
  strategy,
  compareTable,
  request,
  pricePlan,
}: {
  strategy: StrategyResponse;
  compareTable: CompareBoardRow[];
  request: VehicleRequestSummary;
  pricePlan: RequestPricePlanResponse | null;
}) {
  const sampleSize = strategy.benchmark_snapshot.sample_size;
  const summary = strategy.benchmark_snapshot.summary_json ?? {};
  const targetSnapshot = pricePlan?.target_price_snapshot ?? null;
  const statePricing = pricePlan?.state_pricing ?? null;
  const spreadCents = summaryNumber(summary, "spread_cents");
  const suspiciousQuoteCount = summaryNumber(summary, "suspicious_quote_count") ?? 0;
  const medianMinusBestCents = summaryNumber(summary, "median_minus_best_cents");
  const bestQuoteId = summaryNumber(summary, "best_quote_id");
  const basisQuote = bestQuoteId !== null ? compareTable.find((row) => row.quote_id === bestQuoteId) ?? null : null;
  const mode = resolveStrategyMode(summary, sampleSize);
  const rangeWidthCents = Math.max(toCents(strategy.target_otd_high) - toCents(strategy.target_otd_low), 0);
  const walkAwayFromTargetCents = toCents(request.target_otd) + 100000;
  const walkAwayFromBestCents =
    strategy.current_best_clean_otd !== null ? toCents(strategy.current_best_clean_otd) + 75000 : null;
  const walkAwayFromMedianCents =
    sampleSize > 0
      ? toCents(strategy.benchmark_snapshot.median_clean_otd) +
        clampCents(Math.max((spreadCents ?? 0) / 2, 50000), 50000, 150000)
      : null;
  const counterStepCents =
    sampleSize > 0
      ? clampCents(Math.max((spreadCents ?? 0) / 4, 15000), 15000, 75000)
      : 25000;

  const strategyModeLabel =
    mode === "quotes" ? "Live quote benchmark" : mode === "target_only" ? "Target-only fallback" : "Deterministic benchmark";
  const basisLabel =
    basisQuote
      ? `${basisQuote.dealer_name} at ${formatMoney(basisQuote.clean_otd)} clean OTD`
      : mode === "target_only"
        ? `Buyer target OTD ${formatMoney(request.target_otd)}`
        : "Waiting for a basis quote";
  const spreadLabel =
    spreadCents !== null && sampleSize > 0 ? formatMoney(centsToMoney(spreadCents)) : "No quote spread yet";
  const snapshotTimestamp = (
    <LocalTimestamp value={strategy.benchmark_snapshot.created_at} fallback="Unknown time" />
  );
  const feeLowTotal = resolveFeeStackTotal(targetSnapshot, statePricing, "low");
  const feeHighTotal = resolveFeeStackTotal(targetSnapshot, statePricing, "high");
  const addonsTotal = targetSnapshot?.buyer_accepted_addons ?? 0;
  const msrpBasis = resolveMsrpBasis(pricePlan);
  const msrpBasisLabel = resolveMsrpBasisLabel(pricePlan);
  const quoteAnchorSellingPrice =
    targetSnapshot?.target_selling_price !== null && targetSnapshot?.target_selling_price !== undefined
      ? targetSnapshot.target_selling_price + (targetSnapshot.conditional_incentives_total ?? 0)
      : null;
  const explicitDiscountAssumption =
    targetSnapshot &&
    targetSnapshot.target_mode !== "buyer_defined" &&
    targetSnapshot.target_mode !== "quote_evidence_driven" &&
    msrpBasis !== null &&
    targetSnapshot.target_selling_price !== null &&
    targetSnapshot.target_selling_price !== undefined
      ? Math.max(msrpBasis - (targetSnapshot.verified_oem_incentives_total ?? 0) - targetSnapshot.target_selling_price, 0)
      : null;
  const pricingModeLabel = targetSnapshot?.pricing_mode ? formatMachineLabel(targetSnapshot.pricing_mode) : "Not resolved";
  const targetModeLabel = targetSnapshot?.target_mode ? formatMachineLabel(targetSnapshot.target_mode) : "Not resolved";
  const pricingConfidenceLabel = targetSnapshot?.confidence ? formatMachineLabel(targetSnapshot.confidence) : "Not resolved";
  const targetOtdLines = buildTargetOtdCalculationLines({
    request,
    targetSnapshot,
    feeLowTotal,
    feeHighTotal,
    addonsTotal,
    msrpBasis,
    msrpBasisLabel,
    quoteAnchorSellingPrice,
    explicitDiscountAssumption,
  });
  const feeComponentLines = buildFeeComponentLines({
    targetSnapshot,
    statePricing,
    feeLowTotal,
    feeHighTotal,
    addonsTotal,
  });
  const pricingModelLines = buildPricingModelLines({
    pricePlan,
    targetSnapshot,
    statePricing,
  });

  const rangeLines =
    mode === "quotes"
      ? [
          `Buyer target OTD anchor: ${formatMoney(request.target_otd)}.`,
          `Current best clean quote anchor: ${formatMoney(strategy.current_best_clean_otd)}.`,
          `Target high is the lower of those two anchors, which yields ${formatMoney(strategy.target_otd_high)}.`,
          `Range width is one-third of the clean OTD spread, clamped between $250 and $1,500. Here that width is ${formatMoney(centsToMoney(rangeWidthCents))}.`,
          `Target low is therefore ${formatMoney(strategy.target_otd_low)}.`,
        ]
      : [
          "No live clean quotes are in the benchmark yet, so the strategy is using target-only math.",
          `Target high stays at the buyer target OTD of ${formatMoney(request.target_otd)}.`,
          `Target low is fixed at buyer target minus $500, which yields ${formatMoney(strategy.target_otd_low)}.`,
        ];
  const thresholdLines =
    mode === "quotes"
      ? [
          `Strong deal sits above target high by half the range width, clamped between $150 and $500, which yields ${formatMoney(strategy.strong_deal_threshold)}.`,
          `Walk-away uses the highest of three guardrails: buyer target + $1,000 (${formatMoney(centsToMoney(walkAwayFromTargetCents))}), best clean quote + $750 (${formatMoney(centsToMoney(walkAwayFromBestCents))}), and median clean quote + half-spread clamp (${formatMoney(centsToMoney(walkAwayFromMedianCents))}).`,
          `The highest guardrail becomes the walk-away ceiling at ${formatMoney(strategy.walk_away_threshold)}.`,
        ]
      : [
          `Strong deal is fixed at target high + $250, which yields ${formatMoney(strategy.strong_deal_threshold)}.`,
          `Walk-away is fixed at target high + $1,500, which yields ${formatMoney(strategy.walk_away_threshold)}.`,
          "These values will tighten automatically once live quotes arrive and the spread can be measured.",
        ];
  const counterLines =
    mode === "quotes"
      ? [
          `Counter step is one-quarter of spread, clamped between $150 and $750. Here that step is ${formatMoney(centsToMoney(counterStepCents))}.`,
          `The next counter starts from the best clean quote and subtracts that step, then stays bounded inside the target range.`,
          `That produces the current next counter of ${formatMoney(strategy.recommended_next_counter)}.`,
        ]
      : [
          `Next counter is fixed at target high - $250, which yields ${formatMoney(strategy.recommended_next_counter)}.`,
          "Once live quotes arrive, the next counter will shift from a fixed offset to spread-based math tied to the current market floor.",
        ];

  return (
    <details className="group mt-5 overflow-hidden rounded-[1.4rem] border border-[var(--border-soft)] bg-[var(--surface-faint)]">
      <summary className="flex cursor-pointer list-none items-center justify-between gap-4 px-4 py-4 marker:hidden">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--slate-mid)]">Strategy details</p>
          <p className="mt-2 text-sm text-[var(--brand-slate)]">
            Open the benchmark basis, threshold math, and counter reasoning behind this deterministic strategy.
          </p>
        </div>
        <span className="inline-flex items-center gap-2 rounded-full border border-[var(--border-soft)] bg-[var(--surface-faint)] px-3 py-1.5 text-xs font-medium text-[var(--brand-navy)]">
          Show details
          <ChevronDown className="h-4 w-4 transition group-open:rotate-180" />
        </span>
      </summary>

      <div className="border-t border-[var(--border-soft)] px-4 py-4">
        <div className="grid gap-3 md:grid-cols-4">
          <MetricCard label="Mode" value={strategyModeLabel} />
          <MetricCard label="Basis" value={basisLabel} />
          <MetricCard label="Observed spread" value={spreadLabel} />
          <MetricCard label="Snapshot" value={snapshotTimestamp} />
        </div>

        {targetSnapshot ? (
          <>
            <div className="mt-4 grid gap-3 md:grid-cols-4">
              <MetricCard label="Pricing mode" value={pricingModeLabel} />
              <MetricCard label="Target mode" value={targetModeLabel} />
              <MetricCard label="Pricing confidence" value={pricingConfidenceLabel} />
              <MetricCard label="Formula version" value={targetSnapshot.formula_version || "Not resolved"} />
            </div>

            <div className="mt-4 grid gap-4 lg:grid-cols-3">
              <StrategyDetailCard title="Target OTD build" lines={targetOtdLines} />
              <StrategyDetailCard title="Fee stack components" lines={feeComponentLines} />
              <StrategyDetailCard title="Pricing model notes" lines={pricingModelLines} />
            </div>
          </>
        ) : null}

        <div className="mt-4 grid gap-4 lg:grid-cols-3">
          <StrategyDetailCard title="Range construction" lines={rangeLines} />
          <StrategyDetailCard title="Threshold guardrails" lines={thresholdLines} />
          <StrategyDetailCard title="Counter logic" lines={counterLines} />
        </div>

        <div className="mt-4 grid gap-4 md:grid-cols-3">
          <StrategyFact
            label="Live quotes in benchmark"
            value={sampleSize.toLocaleString()}
            note={sampleSize === 0 ? "No dealer quote is shaping this range yet." : "Quotes with clean OTD values are driving the benchmark."}
          />
          <StrategyFact
            label="Suspicious quotes flagged"
            value={suspiciousQuoteCount.toLocaleString()}
            note={
              sampleSize === 0
                ? "No quote noise exists yet because no quotes are in the sample."
                : `${suspiciousQuoteCount.toLocaleString()} of ${sampleSize.toLocaleString()} benchmark quote(s) carried suspicious fees.`
            }
          />
          <StrategyFact
            label="Median gap to best"
            value={
              medianMinusBestCents !== null && sampleSize > 0
                ? formatMoney(centsToMoney(medianMinusBestCents))
                : "Not available yet"
            }
            note={
              sampleSize > 0
                ? "This shows how far the median clean quote sits above the current market floor."
                : "Median-vs-best only appears after live quotes are in the sample."
            }
          />
        </div>
      </div>
    </details>
  );
}

function StrategyDetailCard({ title, lines }: { title: string; lines: string[] }) {
  return (
    <div className="rounded-[1.3rem] border border-[var(--border-soft)] bg-[var(--surface-faint)] p-4">
      <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--slate-mid)]">{title}</p>
      <div className="mt-3 space-y-2 text-sm leading-7 text-[var(--brand-slate)]">
        {lines.map((line) => (
          <p key={line}>{line}</p>
        ))}
      </div>
    </div>
  );
}

function StrategyFact({ label, value, note }: { label: string; value: string; note: string }) {
  return (
    <div className="rounded-[1.3rem] border border-[var(--border-soft)] bg-[var(--surface-faint)] p-4">
      <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--slate-mid)]">{label}</p>
      <p className="mt-2 text-lg font-semibold text-[var(--brand-navy)]">{value}</p>
      <p className="mt-2 text-sm leading-6 text-[var(--brand-slate)]">{note}</p>
    </div>
  );
}

function buildTargetOtdCalculationLines({
  request,
  targetSnapshot,
  feeLowTotal,
  feeHighTotal,
  addonsTotal,
  msrpBasis,
  msrpBasisLabel,
  quoteAnchorSellingPrice,
  explicitDiscountAssumption,
}: {
  request: VehicleRequestSummary;
  targetSnapshot: RequestPricePlanResponse["target_price_snapshot"];
  feeLowTotal: number | null;
  feeHighTotal: number | null;
  addonsTotal: number;
  msrpBasis: number | null;
  msrpBasisLabel: string;
  quoteAnchorSellingPrice: number | null;
  explicitDiscountAssumption: number | null;
}) {
  if (!targetSnapshot) {
    return ["Target OTD math is not available yet."];
  }

  const lines: string[] = [];
  const targetSellingPrice = targetSnapshot.target_selling_price;
  const targetMode = targetSnapshot.target_mode;

  if (targetMode === "buyer_defined") {
    lines.push(`Buyer target OTD input: ${formatMoney(request.target_otd)}.`);
    if (targetSellingPrice !== null && targetSellingPrice !== undefined && feeHighTotal !== null) {
      lines.push(
        `Backed-out selling target: ${formatMoney(request.target_otd)} - ${formatMoney(feeHighTotal)} - ${formatMoney(addonsTotal)} = ${formatMoney(targetSellingPrice)}.`,
      );
    } else {
      lines.push("The target selling price cannot be backed out until the conservative fee stack is resolved.");
    }
  } else if (targetMode === "quote_evidence_driven") {
    if (quoteAnchorSellingPrice !== null) {
      lines.push(`Comparable quote selling anchor: ${formatMoney(quoteAnchorSellingPrice)}.`);
    }
    lines.push(`Conditional incentives removed from that anchor: ${formatMoney(targetSnapshot.conditional_incentives_total ?? 0)}.`);
    if (targetSellingPrice !== null && targetSellingPrice !== undefined) {
      lines.push(`Resulting target selling price: ${formatMoney(targetSellingPrice)}.`);
    }
  } else {
    if (msrpBasis !== null) {
      lines.push(`${msrpBasisLabel}: ${formatMoney(msrpBasis)}.`);
    }
    lines.push(`Verified OEM incentives removed: ${formatMoney(targetSnapshot.verified_oem_incentives_total ?? 0)}.`);
    if (explicitDiscountAssumption !== null && explicitDiscountAssumption > 0) {
      lines.push(`Explicit discount assumption removed: ${formatMoney(explicitDiscountAssumption)}.`);
    }
    if (targetSellingPrice !== null && targetSellingPrice !== undefined) {
      lines.push(`Resulting target selling price: ${formatMoney(targetSellingPrice)}.`);
    }
  }

  if (targetSellingPrice !== null && targetSellingPrice !== undefined && feeLowTotal !== null && targetSnapshot.target_otd_low !== null) {
    lines.push(
      `Low-case OTD: ${formatMoney(targetSellingPrice)} + ${formatMoney(feeLowTotal)} + ${formatMoney(addonsTotal)} = ${formatMoney(targetSnapshot.target_otd_low)}.`,
    );
  }
  if (
    targetSellingPrice !== null &&
    targetSellingPrice !== undefined &&
    feeHighTotal !== null &&
    targetSnapshot.target_otd_high !== null &&
    (targetSnapshot.target_otd_low !== targetSnapshot.target_otd_high || feeLowTotal !== feeHighTotal)
  ) {
    lines.push(
      `High-case OTD: ${formatMoney(targetSellingPrice)} + ${formatMoney(feeHighTotal)} + ${formatMoney(addonsTotal)} = ${formatMoney(targetSnapshot.target_otd_high)}.`,
    );
  }
  if (targetSnapshot.target_otd !== null) {
    lines.push(`Single-point target OTD currently in force: ${formatMoney(targetSnapshot.target_otd)}.`);
  } else if (targetSnapshot.target_otd_low !== null && targetSnapshot.target_otd_high !== null) {
    lines.push(`Current target OTD band: ${formatMoney(targetSnapshot.target_otd_low)} to ${formatMoney(targetSnapshot.target_otd_high)}.`);
  }

  return lines;
}

function buildFeeComponentLines({
  targetSnapshot,
  statePricing,
  feeLowTotal,
  feeHighTotal,
  addonsTotal,
}: {
  targetSnapshot: RequestPricePlanResponse["target_price_snapshot"];
  statePricing: RequestPricePlanResponse["state_pricing"];
  feeLowTotal: number | null;
  feeHighTotal: number | null;
  addonsTotal: number;
}) {
  if (!targetSnapshot && !statePricing) {
    return ["Fee stack details are not available yet."];
  }

  const lines: string[] = [];
  if (feeLowTotal !== null) {
    lines.push(`Low fee stack total: ${formatMoney(feeLowTotal)}.`);
  }
  if (feeHighTotal !== null && feeHighTotal !== feeLowTotal) {
    lines.push(`High fee stack total: ${formatMoney(feeHighTotal)}.`);
  }

  const components: Array<[string, number | null | undefined]> = [
    ["Doc fee assumption", targetSnapshot?.dealer_doc_fee_assumed ?? statePricing?.dealer_doc_fee_assumed],
    ["Title fee", targetSnapshot?.title_fee ?? statePricing?.title_fee],
    ["Registration fee", targetSnapshot?.registration_fee ?? statePricing?.registration_fee],
    ["State tax", targetSnapshot?.state_tax ?? statePricing?.state_tax],
    ["Local tax", targetSnapshot?.local_tax ?? statePricing?.local_tax],
    ["Mandatory non-tax fees", targetSnapshot?.mandatory_non_tax_fees ?? statePricing?.mandatory_non_tax_fees],
  ];

  for (const [label, value] of components) {
    if (value !== null && value !== undefined) {
      lines.push(`${label}: ${formatMoney(value)}.`);
    }
  }

  lines.push(`Buyer-accepted add-ons: ${formatMoney(addonsTotal)}.`);

  if (statePricing?.missing_location_precision) {
    lines.push("Location precision is still missing, so the fee stack remains a low/high range instead of a single exact total.");
  }
  if (targetSnapshot?.missing_inputs_json && targetSnapshot.missing_inputs_json.length > 0) {
    lines.push(`Still missing pricing inputs: ${targetSnapshot.missing_inputs_json.join(", ")}.`);
  }

  return lines;
}

function buildPricingModelLines({
  pricePlan,
  targetSnapshot,
  statePricing,
}: {
  pricePlan: RequestPricePlanResponse | null;
  targetSnapshot: RequestPricePlanResponse["target_price_snapshot"];
  statePricing: RequestPricePlanResponse["state_pricing"];
}) {
  const lines = dedupeLines([
    ...(pricePlan?.explanation ?? []),
    ...(statePricing?.explanation ?? []),
  ]);

  if (targetSnapshot?.missing_inputs_json?.length) {
    lines.push(`Missing inputs still in play: ${targetSnapshot.missing_inputs_json.join(", ")}.`);
  }

  return lines.length > 0 ? lines : ["No additional pricing-model notes are available yet."];
}

function resolveMsrpBasis(pricePlan: RequestPricePlanResponse | null) {
  return (
    pricePlan?.msrp_resolution?.monroney_total_price ??
    pricePlan?.msrp_resolution?.displayed_dealer_msrp ??
    pricePlan?.msrp_resolution?.credit_program_msrp ??
    pricePlan?.msrp_resolution?.base_msrp ??
    null
  );
}

function resolveMsrpBasisLabel(pricePlan: RequestPricePlanResponse | null) {
  if (pricePlan?.msrp_resolution?.monroney_total_price !== null && pricePlan?.msrp_resolution?.monroney_total_price !== undefined) {
    return "Monroney sticker total";
  }
  if (pricePlan?.msrp_resolution?.displayed_dealer_msrp !== null && pricePlan?.msrp_resolution?.displayed_dealer_msrp !== undefined) {
    return "Displayed dealer MSRP";
  }
  if (pricePlan?.msrp_resolution?.credit_program_msrp !== null && pricePlan?.msrp_resolution?.credit_program_msrp !== undefined) {
    return "Credit-program MSRP";
  }
  if (pricePlan?.msrp_resolution?.base_msrp !== null && pricePlan?.msrp_resolution?.base_msrp !== undefined) {
    return "Base MSRP";
  }
  return "MSRP basis";
}

function resolveFeeStackTotal(
  targetSnapshot: RequestPricePlanResponse["target_price_snapshot"],
  statePricing: RequestPricePlanResponse["state_pricing"],
  bound: "low" | "high",
) {
  const stateTotal = bound === "low" ? statePricing?.fees_low_total : statePricing?.fees_high_total;
  if (stateTotal !== null && stateTotal !== undefined) {
    return stateTotal;
  }

  if (!targetSnapshot) {
    return null;
  }

  const parts = [
    targetSnapshot.dealer_doc_fee_assumed,
    targetSnapshot.title_fee,
    targetSnapshot.registration_fee,
    targetSnapshot.state_tax,
    targetSnapshot.local_tax,
    targetSnapshot.mandatory_non_tax_fees,
  ];
  const knownParts = parts.filter((value): value is number => value !== null && value !== undefined);
  return knownParts.length > 0 ? knownParts.reduce((sum, value) => sum + value, 0) : null;
}

function dedupeLines(lines: string[]) {
  return lines.filter((line, index) => lines.indexOf(line) === index);
}

function formatMachineLabel(value: string) {
  return value
    .replace(/_/g, " ")
    .split(" ")
    .filter(Boolean)
    .map((segment) => segment.charAt(0).toUpperCase() + segment.slice(1))
    .join(" ");
}

function formatVoiceAttemptResult(attempt: ConversationVoiceAttemptRecord | undefined) {
  if (!attempt) {
    return "Unknown";
  }
  return formatMachineLabel(attempt.call_result || attempt.status || "unknown");
}

function formatMoney(value: number | null | undefined) {
  if (value === null || value === undefined) {
    return "--";
  }
  return `$${value.toLocaleString()}`;
}

function formatFeeFlagReason(fee: QuoteFeeRecord) {
  const label = fee.label.toLowerCase();
  if (label.includes("protection")) {
    return "Protection products are dealer add-ons, not government taxes, title, or registration fees.";
  }
  if (["nitrogen", "etch", "paint", "tint", "coating"].some((token) => label.includes(token))) {
    return "This looks like a dealer-installed appearance/protection product that can usually be removed or discounted.";
  }
  if (fee.type === "addon" && !fee.is_mandatory) {
    return "Marked optional or removable, so it is excluded from clean OTD.";
  }
  return "Flagged as a dealer add-on or non-government fee that needs dealer confirmation.";
}

function resolveDisplayedMsrp(
  pricePlan: RequestPricePlanResponse | null,
  coverage: RequestCoverageRecord | null,
  request: VehicleRequestSummary,
) {
  const resolvedFromPlan =
    pricePlan?.msrp_resolution?.monroney_total_price ??
    pricePlan?.msrp_resolution?.displayed_dealer_msrp ??
    pricePlan?.msrp_resolution?.credit_program_msrp ??
    pricePlan?.msrp_resolution?.base_msrp;

  if (resolvedFromPlan !== null && resolvedFromPlan !== undefined) {
    return resolvedFromPlan;
  }

  const observedInventoryMsrp = coverage?.dealers
    .flatMap((dealer) => dealer.inventory_units)
    .find((unit) => unit.msrp !== null && unit.msrp !== undefined)?.msrp;

  if (observedInventoryMsrp !== null && observedInventoryMsrp !== undefined) {
    return observedInventoryMsrp;
  }

  return request.msrp_cap ?? null;
}

function describeDisplayedMsrp(
  pricePlan: RequestPricePlanResponse | null,
  coverage: RequestCoverageRecord | null,
  request: VehicleRequestSummary,
  resolvedMsrp: number | null,
) {
  const resolvedFromPlan =
    pricePlan?.msrp_resolution?.monroney_total_price ??
    pricePlan?.msrp_resolution?.displayed_dealer_msrp ??
    pricePlan?.msrp_resolution?.credit_program_msrp ??
    pricePlan?.msrp_resolution?.base_msrp;

  if (resolvedFromPlan !== null && resolvedFromPlan !== undefined) {
    return null;
  }

  const hasObservedInventoryMsrp = coverage?.dealers.some((dealer) =>
    dealer.inventory_units.some((unit) => unit.msrp !== null && unit.msrp !== undefined),
  );
  if (hasObservedInventoryMsrp) {
    return "Showing the latest MSRP observed from dealer inventory because no verified sticker has been resolved yet.";
  }

  if (resolvedMsrp !== null && resolvedMsrp !== undefined && request.msrp_cap !== null && request.msrp_cap !== undefined) {
    return "No verified sticker has been resolved for this request yet. Showing the buyer MSRP cap until live inventory or a dealer quote provides a firm MSRP basis.";
  }

  return "No verified sticker has been resolved for this request yet.";
}

function formatRequestList(values: string[] | null | undefined) {
  if (!values || values.length === 0) {
    return "None specified";
  }
  return values.join(", ");
}

function formatVehicleRequestLabel(request: VehicleRequestSummary) {
  const trim = formatTrimLabel(request.model, request.trim);
  return [request.year_range ?? "New", request.make, request.model, trim].filter(Boolean).join(" ");
}

function formatInventoryCandidateTitle(candidate: InventoryCandidateRecord) {
  return [candidate.year ?? "New", candidate.make, candidate.model, candidate.trim].filter(Boolean).join(" ");
}

function confidenceLabel(score: number) {
  if (score >= 0.8) {
    return "High confidence";
  }
  if (score >= 0.6) {
    return "Medium confidence";
  }
  return "Low confidence";
}

function confidenceBadgeClassName(score: number) {
  const base = "rounded-full border px-2.5 py-1 text-xs font-medium";
  if (score >= 0.8) {
    return `${base} border-emerald-200 bg-emerald-50 text-emerald-700`;
  }
  if (score >= 0.6) {
    return `${base} border-amber-200 bg-amber-50 text-amber-700`;
  }
  return `${base} border-rose-200 bg-rose-50 text-rose-700`;
}

function freshnessLabel(hours: number) {
  if (hours <= 1) {
    return "Fresh now";
  }
  if (hours <= 48) {
    return `${Math.round(hours)}h fresh`;
  }
  if (hours <= 168) {
    return "Confirm price";
  }
  return "Stale";
}

function freshnessBadgeClassName(hours: number) {
  const base = "rounded-full border px-2.5 py-1 text-xs font-medium";
  if (hours <= 48) {
    return `${base} border-[var(--brand-teal)]/25 bg-[var(--brand-teal)]/10 text-[var(--brand-teal)]`;
  }
  if (hours <= 168) {
    return `${base} border-amber-200 bg-amber-50 text-amber-700`;
  }
  return `${base} border-rose-200 bg-rose-50 text-rose-700`;
}

function marketGapBadgeClassName(claimLevel: string) {
  const base = "rounded-full border px-2.5 py-1 font-medium";
  if (claimLevel === "market_gap") {
    return `${base} border-[var(--brand-teal)]/25 bg-[var(--brand-teal)]/10 text-[var(--brand-teal)]`;
  }
  return `${base} border-[var(--border-soft)] bg-white text-[var(--brand-slate)]`;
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

function resolveConversationTarget(conversation: ConversationRecord) {
  return conversation.contact_target ?? conversation.dealer_email ?? null;
}

function formatConversationHeading(conversation: ConversationRecord, duplicateRooftop: boolean) {
  const rooftopName = conversation.dealer?.rooftop_name || "Unknown Dealer";
  const target = resolveConversationTarget(conversation);

  if (duplicateRooftop && target) {
    return `${rooftopName} · ${target}`;
  }

  return rooftopName;
}

function duplicateConversationNameSet(conversations: ConversationRecord[]) {
  const counts = new Map<string, number>();
  for (const conversation of conversations) {
    const rooftopName = (conversation.dealer?.rooftop_name || "").trim();
    if (!rooftopName) {
      continue;
    }
    counts.set(rooftopName, (counts.get(rooftopName) ?? 0) + 1);
  }

  return new Set(Array.from(counts.entries()).filter(([, count]) => count > 1).map(([name]) => name));
}

function isInternalConversationRecord(conversation: ConversationRecord) {
  const dealer = conversation.dealer;
  if (!dealer) {
    return false;
  }
  return isInternalDealerRecord(dealer);
}

function formatConversationChannelLabel(value: string) {
  const labels: Record<string, string> = {
    email: "Email thread",
    sms: "SMS thread",
    webform: "Website form",
  };
  return labels[value] ?? value.replace(/_/g, " ");
}

function formatConversationStrategyLabel(value: string) {
  const labels: Record<string, string> = {
    sms_bridge: "Website-first → SMS fallback",
    email: "Stored email route",
    sms: "Dealer SMS route",
    webform: "Website form route",
    best_available: "Best available route",
  };
  return labels[value] ?? value.replace(/_/g, " ");
}

function formatConversationTargetLabel(channel: string, target: string) {
  return `${channel === "sms" ? "Dealer phone" : "Target"}: ${target}`;
}

function threadMetaBadgeClassName(kind: "channel" | "strategy" | "target") {
  const base = "inline-flex rounded-full border px-3 py-1 text-[11px] font-medium uppercase tracking-[0.12em]";
  const palette: Record<string, string> = {
    channel: "border-[var(--brand-teal)]/20 bg-[var(--brand-teal)]/10 text-[var(--brand-teal)]",
    strategy: "border-sky-300/20 bg-sky-300/10 text-sky-800",
    target: "border-[var(--border-soft)] bg-[var(--surface-faint)] text-[var(--brand-slate)]",
  };
  return `${base} ${palette[kind]}`;
}

function formatCoverageStatusLabel(value: string) {
  const labels: Record<string, string> = {
    inventory_verified: "Inventory verified",
    not_contacted: "Ready to source",
    queued_for_send: "Queued for automatic send",
    auto_retry: "Retrying automatic send",
    awaiting_reply: "Sent",
    dealer_replied: "Dealer replied",
    quote_received: "Quote received",
    thread_started: "Thread started",
    contact_discovery_queued: "Website-first queued",
    contact_discovery_needed: "Website check needed",
    contact_discovery_running: "Website check running",
    contact_discovery_engaged: "Rep reached in chat",
    contact_discovery_completed: "Website check complete",
    contact_discovery_fallback_ready: "Fallback email ready",
    contact_discovery_blocked: "Website check blocked",
  };
  return labels[value] ?? value.replace(/_/g, " ");
}

function coverageStatusClassName(value: string) {
  const base = "inline-flex rounded-full border px-3 py-1 text-[11px] font-medium uppercase tracking-[0.16em]";
  const palette: Record<string, string> = {
    inventory_verified: "border-sky-300/20 bg-sky-300/10 text-sky-800",
    not_contacted: "border-[var(--border-soft)] bg-[var(--surface-faint)] text-[var(--brand-slate)]",
    queued_for_send: "border-amber-200 bg-amber-50 text-amber-800",
    auto_retry: "border-rose-200 bg-rose-50 text-rose-800",
    awaiting_reply: "border-[var(--brand-teal)]/25 bg-[var(--brand-teal)]/10 text-[var(--brand-teal)]",
    dealer_replied: "border-emerald-200 bg-emerald-50 text-emerald-800",
    quote_received: "border-emerald-200 bg-emerald-50 text-emerald-800",
    thread_started: "border-[var(--border-soft)] bg-[var(--surface-faint)] text-[var(--brand-slate)]",
    contact_discovery_queued: "border-slate-300/15 bg-[var(--surface-faint)] text-[var(--brand-slate)]",
    contact_discovery_needed: "border-slate-300/15 bg-[var(--surface-faint)] text-[var(--brand-slate)]",
    contact_discovery_running: "border-sky-300/20 bg-sky-300/10 text-sky-800",
    contact_discovery_engaged: "border-[var(--brand-teal)]/25 bg-[var(--brand-teal)]/10 text-[var(--brand-teal)]",
    contact_discovery_completed: "border-[var(--brand-teal)]/25 bg-[var(--brand-teal)]/10 text-[var(--brand-teal)]",
    contact_discovery_fallback_ready: "border-amber-200 bg-amber-50 text-amber-800",
    contact_discovery_blocked: "border-rose-200 bg-rose-50 text-rose-800",
  };
  return `${base} ${palette[value] ?? palette.thread_started}`;
}

function formatContactDiscoveryStatusLabel(value: string | null) {
  if (!value) {
    return "Not started";
  }
  const labels: Record<string, string> = {
    queued: "Queued",
    running: "Running",
    bootstrapped: "Bootstrapped outreach",
    completed: "Completed",
    engaged: "Rep reached in chat",
    discovered_only: "Found contact but held",
    failed: "Blocked or failed",
  };
  return labels[value] ?? value.replace(/_/g, " ");
}

function describeContactDiscoveryProgress(entry: RequestCoverageDealerRecord) {
  if (entry.contact_discovery_chat_opened && entry.contact_discovery_sent_prompt_count > 0) {
    if (entry.contact_discovery_dealer_reply_count > 0) {
      return `OTDZEN opened the website chat, sent ${entry.contact_discovery_sent_prompt_count} prompt(s), and captured ${entry.contact_discovery_dealer_reply_count} dealer repl${entry.contact_discovery_dealer_reply_count === 1 ? "y" : "ies"}.`;
    }
    return `OTDZEN opened the website chat and sent ${entry.contact_discovery_sent_prompt_count} prompt(s), but no dealer reply was captured before the attempt ended.`;
  }
  return entry.contact_discovery_failure_reason;
}

function formatDealerDistance(value: number | null) {
  if (value === null || value === undefined || value <= 0) {
    return "";
  }
  return ` | ~${Math.round(value)} mi`;
}

function formatKilobytes(value: number) {
  return `${(value / 1024).toFixed(1)} KB`;
}

function artifactContentHref(artifactId: string) {
  return `/api/artifacts/${encodeURIComponent(artifactId)}/content`;
}

function formatSourceLinkLabel(contentType: string | null | undefined) {
  return contentType?.toLowerCase().includes("pdf") ? "Open PDF" : "Open source";
}

function formatArtifactStatusLabel(status: string | null | undefined) {
  if (!status) {
    return "Stored";
  }
  const labels: Record<string, string> = {
    uploaded: "Uploaded",
    parsed: "Parsed",
    failed: "Parser failed",
  };
  return labels[status] ?? formatMachineLabel(status);
}

function artifactStatusBadgeClassName(status: string | null | undefined) {
  const base = "rounded-full border px-3 py-1 text-[11px] font-medium uppercase tracking-[0.16em]";
  if (status === "parsed") {
    return `${base} border-emerald-200 bg-emerald-50 text-emerald-700`;
  }
  if (status === "failed") {
    return `${base} border-rose-200 bg-rose-50 text-rose-700`;
  }
  return `${base} border-[var(--border-soft)] bg-[var(--surface-faint)] text-[var(--brand-slate)]`;
}

function summaryNumber(summary: Record<string, unknown>, key: string) {
  const value = summary[key];
  if (typeof value === "number" && Number.isFinite(value)) {
    return value;
  }
  if (typeof value === "string") {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : null;
  }
  return null;
}

function resolveStrategyMode(summary: Record<string, unknown>, sampleSize: number) {
  const mode = summary["mode"];
  if (mode === "quotes" || mode === "target_only") {
    return mode;
  }
  return sampleSize > 0 ? "quotes" : "target_only";
}

function toCents(value: number) {
  return Math.round(value * 100);
}

function centsToMoney(value: number | null) {
  if (value === null || value === undefined) {
    return null;
  }
  return value / 100;
}

function clampCents(value: number, lower: number, upper: number) {
  return Math.min(Math.max(Math.round(value), lower), upper);
}

function formatDeliveryStatusLabel(value: string) {
  const labels: Record<string, string> = {
    draft: "request for quote not sent yet",
    queued: "request for quote sent",
    processed: "request for quote sent",
    delivered: "request delivered",
    send_failed: "automatic send retrying",
    approval_required: "approval required",
    blocked: "send blocked",
    invalid_contact: "invalid contact, not usable",
  };
  return labels[value] ?? value.replace(/_/g, " ");
}

function formatParseStatusLabel(value: string) {
  return value.replace(/_/g, " ");
}

function formatPolicyDecisionLabel(message: { policy_decision_json?: { allowed?: boolean; requires_buyer_approval?: boolean } }) {
  const decision = message.policy_decision_json;
  if (!decision) {
    return "Policy pending";
  }
  if (decision.requires_buyer_approval) {
    return "Requires approval";
  }
  return decision.allowed === false ? "Policy blocked" : "Policy checked";
}

function policyDecisionBadgeClassName(decision: { allowed?: boolean; requires_buyer_approval?: boolean }) {
  const base = "inline-flex rounded-full border px-2.5 py-1";
  if (decision.requires_buyer_approval) {
    return `${base} border-amber-200 bg-amber-50 text-amber-800`;
  }
  if (decision.allowed === false) {
    return `${base} border-rose-200 bg-rose-50 text-rose-800`;
  }
  return `${base} border-[var(--brand-teal)]/20 bg-[var(--brand-teal)]/10 text-[var(--brand-teal)]`;
}

function formatDealerTagLabel(boardSquare: string | null, tag: string) {
  return boardSquare ?? tag.replace(/_/g, " ");
}

function dealerTagBadgeClassName(category: string | null, autoApplied: boolean) {
  const base = "inline-flex rounded-full border px-3 py-1 text-[11px] font-medium uppercase tracking-[0.14em]";
  const palette: Record<string, string> = {
    add_on_pressure: "border-rose-200 bg-rose-50 text-rose-800",
    quote_quality: "border-amber-200 bg-amber-50 text-amber-800",
    channel_push: "border-sky-300/20 bg-sky-300/10 text-sky-800",
    anchoring: "border-[var(--brand-teal)]/20 bg-[var(--brand-teal)]/10 text-[var(--brand-teal)]",
    identity: "border-fuchsia-300/20 bg-fuchsia-300/10 text-fuchsia-800",
    routing: "border-indigo-300/20 bg-indigo-300/10 text-indigo-800",
    qualification: "border-emerald-200 bg-emerald-50 text-emerald-800",
    friction: "border-[var(--border-soft)] bg-[var(--surface-faint)] text-[var(--brand-slate)]",
  };
  const emphasis = autoApplied ? "" : " opacity-70";
  return `${base} ${palette[category ?? ""] ?? palette.friction}${emphasis}`;
}

function statusBadgeClassName(value: string, kind: "delivery" | "parse") {
  const base = "inline-flex rounded-full border px-2.5 py-1";
  if (kind === "parse") {
    const parsePalette: Record<string, string> = {
      parsed: "border-emerald-200 bg-emerald-50 text-emerald-800",
      queued: "border-sky-300/20 bg-sky-300/10 text-sky-800",
      needs_clarification: "border-amber-200 bg-amber-50 text-amber-800",
      skipped: "border-[var(--border-soft)] bg-[var(--surface-faint)] text-[var(--brand-slate)]",
    };
    return `${base} ${parsePalette[value] ?? parsePalette.skipped}`;
  }

  const deliveryPalette: Record<string, string> = {
    draft: "border-amber-200 bg-amber-50 text-amber-800",
    queued: "border-sky-300/20 bg-sky-300/10 text-sky-800",
    processed: "border-sky-300/20 bg-sky-300/10 text-sky-800",
    delivered: "border-emerald-200 bg-emerald-50 text-emerald-800",
    send_failed: "border-rose-200 bg-rose-50 text-rose-800",
    approval_required: "border-amber-200 bg-amber-50 text-amber-800",
    blocked: "border-rose-200 bg-rose-50 text-rose-800",
    invalid_contact: "border-rose-200 bg-rose-50 text-rose-800",
    opened: "border-[var(--brand-teal)]/20 bg-[var(--brand-teal)]/10 text-[var(--brand-teal)]",
    clicked: "border-[var(--brand-teal)]/20 bg-[var(--brand-teal)]/10 text-[var(--brand-teal)]",
    deferred: "border-amber-200 bg-amber-50 text-amber-800",
    bounced: "border-rose-200 bg-rose-50 text-rose-800",
    dropped: "border-rose-200 bg-rose-50 text-rose-800",
    spam_reported: "border-rose-200 bg-rose-50 text-rose-800",
    received: "border-[var(--border-soft)] bg-[var(--surface-faint)] text-[var(--brand-slate)]",
  };
  return `${base} ${deliveryPalette[value] ?? deliveryPalette.received}`;
}
