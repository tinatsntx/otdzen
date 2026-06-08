"use client";

import { useMemo, useState } from "react";
import { ClipboardList, Clock, FileText, Loader2, RefreshCw, ShieldCheck, XCircle } from "lucide-react";
import LocalTimestamp from "@/components/LocalTimestamp";
import { getApiUrl } from "@/lib/api";
import type {
  AutopilotActivationListItemRecord,
  AutopilotActivationRecord,
  AutopilotDealerTargetSetRecord,
  AutopilotEvidencePackRecord,
  AutopilotExecutionReadinessRecord,
  AutopilotExecutionProviderApprovalEvidenceRecord,
  AutopilotExecutionProviderApprovalPacketListRecord,
  AutopilotExecutionProviderApprovalValidationRecord,
  AutopilotExecutionProviderRegistryRecord,
  AutopilotExecutionProviderResultRecord,
  AutopilotFinalOutreachReadinessRecord,
  AutopilotKickoffDraftPacketRecord,
  AutopilotLaunchEligibilityRuleRecord,
  AutopilotKickoffPlanRecord,
  AutopilotLiveExecutionGateRecord,
  AutopilotNoopExecutionReportRecord,
  AutopilotOutreachRunLifecycleRecord,
  AutopilotOutreachRunRecord,
  AutopilotOutreachRunStageRecord,
  AutopilotPreLiveReleaseCandidateSnapshotDriftRecord,
  AutopilotPreLiveReleaseCandidateSnapshotListRecord,
  AutopilotPreLiveReleaseCandidateSnapshotRecord,
  AutopilotPreLiveRunbookRecord,
  AutopilotPreflightReportRecord,
  AutopilotPreflightRunRecord,
  AutopilotTargetEnvelopeSetRecord,
} from "@/lib/types";

type OperatorAutopilotQueueProps = {
  initialActivations: AutopilotActivationListItemRecord[];
  initialLaunchEligibilityRules: AutopilotLaunchEligibilityRuleRecord[];
  initialExecutionProviders: AutopilotExecutionProviderRegistryRecord;
  initialProviderApprovalPackets: AutopilotExecutionProviderApprovalPacketListRecord;
};

type BusyState =
  | "refresh"
  | "detail"
  | "plan"
  | "draft"
  | "authorization"
  | "preflight"
  | "stage"
  | "evidence"
  | "cancelRun"
  | "expireRun"
  | "revalidateRun"
  | "executionReadiness"
  | "providerApprovalPackets"
  | "providerApprovalEvidence"
  | "providerApprovalValidation"
  | "providerRegistry"
  | "providerValidation"
  | "finalReadiness"
  | "liveExecutionGate"
  | "preLiveRunbook"
  | "preLiveSnapshot"
  | "preLiveSnapshotDrift"
  | "noopExecution"
  | "targetSet"
  | "targetReview"
  | "targetEnvelopes"
  | "targetEnvelopeReview"
  | null;

const statusOptions = [
  { value: "", label: "All statuses" },
  { value: "ready_for_operator_review", label: "Ready for review" },
  { value: "kickoff_plan_prepared", label: "Plan prepared" },
  { value: "blocked_missing_requirements", label: "Blocked" },
  { value: "requested", label: "Requested" },
  { value: "cancelled", label: "Cancelled" },
];

type ProviderApprovalEvidenceForm = {
  checklistKey: string;
  status: string;
  note: string;
  sourceRef: string;
};

export default function OperatorAutopilotQueue({
  initialActivations,
  initialLaunchEligibilityRules,
  initialExecutionProviders,
  initialProviderApprovalPackets,
}: OperatorAutopilotQueueProps) {
  const [activations, setActivations] = useState(initialActivations);
  const [selectedId, setSelectedId] = useState(initialActivations[0]?.id ?? null);
  const [selectedDetail, setSelectedDetail] = useState<AutopilotActivationRecord | null>(null);
  const [statusFilter, setStatusFilter] = useState("");
  const [busy, setBusy] = useState<BusyState>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [evidencePack, setEvidencePack] = useState<AutopilotEvidencePackRecord | null>(null);
  const [executionReadiness, setExecutionReadiness] = useState<AutopilotExecutionReadinessRecord | null>(null);
  const [executionProviders, setExecutionProviders] = useState(initialExecutionProviders);
  const [providerApprovalPackets, setProviderApprovalPackets] = useState(initialProviderApprovalPackets);
  const [providerApprovalValidation, setProviderApprovalValidation] =
    useState<AutopilotExecutionProviderApprovalValidationRecord | null>(null);
  const [providerValidationResult, setProviderValidationResult] = useState<AutopilotExecutionProviderResultRecord | null>(null);
  const [providerEvidenceForm, setProviderEvidenceForm] = useState<ProviderApprovalEvidenceForm>({
    checklistKey: "",
    status: "submitted",
    note: "",
    sourceRef: "",
  });
  const [finalOutreachReadiness, setFinalOutreachReadiness] = useState<AutopilotFinalOutreachReadinessRecord | null>(null);
  const [liveExecutionGate, setLiveExecutionGate] = useState<AutopilotLiveExecutionGateRecord | null>(null);
  const [preLiveRunbook, setPreLiveRunbook] = useState<AutopilotPreLiveRunbookRecord | null>(null);
  const [preLiveSnapshots, setPreLiveSnapshots] = useState<AutopilotPreLiveReleaseCandidateSnapshotRecord[]>([]);
  const [selectedPreLiveSnapshot, setSelectedPreLiveSnapshot] =
    useState<AutopilotPreLiveReleaseCandidateSnapshotRecord | null>(null);
  const [preLiveSnapshotDrift, setPreLiveSnapshotDrift] =
    useState<AutopilotPreLiveReleaseCandidateSnapshotDriftRecord | null>(null);
  const [noopExecutionReport, setNoopExecutionReport] = useState<AutopilotNoopExecutionReportRecord | null>(null);
  const [dealerTargetSet, setDealerTargetSet] = useState<AutopilotDealerTargetSetRecord | null>(null);
  const [targetEnvelopeSet, setTargetEnvelopeSet] = useState<AutopilotTargetEnvelopeSetRecord | null>(null);
  const [cancelReason, setCancelReason] = useState("Operator cancelled staged run before live outreach review.");

  const selectedListItem = useMemo(
    () => activations.find((activation) => activation.id === selectedId) ?? null,
    [activations, selectedId],
  );
  const detail = selectedDetail?.id === selectedId ? selectedDetail : null;
  const readinessSnapshot = asRecord(detail?.readiness_snapshot_json ?? selectedListItem ?? {});
  const kickoffPlan = asRecord(detail?.kickoff_plan_json ?? {});
  const draftPacket = asDraftPacket(kickoffPlan.kickoff_draft_packet);
  const authorization = asRecord(kickoffPlan.autopilot_authorization);
  const authorizationStatus = String(authorization.status ?? "authorization_not_requested");
  const latestPreflightReport = asPreflightReport(kickoffPlan.final_preflight_report);
  const latestOutreachRun = asOutreachRun(kickoffPlan.staged_outreach_run);
  const canRunFinalPreflight = draftPacket?.draft_status === "prepared" && authorizationStatus === "approved_no_outreach_started";
  const canStageOutreachRun =
    canRunFinalPreflight &&
    latestPreflightReport?.status === "passed" &&
    latestPreflightReport.forbidden_side_effects_confirmed === true;
  const canManageOutreachRun = latestOutreachRun?.status === "staged" || latestOutreachRun?.status === "blocked";
  const canRevalidateOutreachRun = latestOutreachRun?.status === "staged";
  const canBuildDealerTargetSet = latestOutreachRun?.status === "staged";
  const canPrepareTargetEnvelopes =
    latestOutreachRun?.status === "staged" && dealerTargetSet?.buyer_review_status === "approved";
  const canRequestTargetEnvelopeReview =
    latestOutreachRun?.status === "staged" &&
    Boolean(targetEnvelopeSet) &&
    Number(targetEnvelopeSet?.prepared_count ?? 0) > 0 &&
    targetEnvelopeSet?.buyer_review_status !== "pending_buyer" &&
    targetEnvelopeSet?.buyer_review_status !== "approved";
  const canRunNoopExecution =
    latestOutreachRun?.status === "staged" &&
    finalOutreachReadiness?.ready === true &&
    finalOutreachReadiness.status === "ready_for_future_execution_review";
  const canCheckLiveExecutionGate = latestOutreachRun?.status === "staged";

  function clearPreLiveReviewState() {
    setPreLiveRunbook(null);
    setPreLiveSnapshots([]);
    setSelectedPreLiveSnapshot(null);
    setPreLiveSnapshotDrift(null);
  }

  async function refreshQueue(nextStatus = statusFilter) {
    setBusy("refresh");
    setMessage(null);
    try {
      const query = nextStatus ? `?status=${encodeURIComponent(nextStatus)}` : "";
      const refreshed = (await fetchJson<AutopilotActivationListItemRecord[]>(`/api/admin/autopilot-activations${query}`)) ?? [];
      setActivations(refreshed);
      setSelectedId((current) => (current && refreshed.some((item) => item.id === current) ? current : refreshed[0]?.id ?? null));
      setSelectedDetail(null);
      setEvidencePack(null);
      setExecutionReadiness(null);
      setFinalOutreachReadiness(null);
      setLiveExecutionGate(null);
      clearPreLiveReviewState();
      setNoopExecutionReport(null);
      setDealerTargetSet(null);
      setTargetEnvelopeSet(null);
    } catch {
      setMessage("Autopilot queue could not be refreshed.");
    } finally {
      setBusy(null);
    }
  }

  async function loadDetail(activationId: number) {
    setSelectedId(activationId);
    setBusy("detail");
    setMessage(null);
    setEvidencePack(null);
    setExecutionReadiness(null);
    setFinalOutreachReadiness(null);
    setLiveExecutionGate(null);
    clearPreLiveReviewState();
    setNoopExecutionReport(null);
    setDealerTargetSet(null);
    setTargetEnvelopeSet(null);
    try {
      setSelectedDetail(await fetchJson<AutopilotActivationRecord>(`/api/admin/autopilot-activations/${activationId}`));
    } catch {
      setMessage("Activation detail could not be loaded.");
    } finally {
      setBusy(null);
    }
  }

  async function prepareKickoffPlan() {
    if (!selectedId) {
      return;
    }
    setBusy("plan");
    setMessage(null);
    try {
      const result = await fetchJson<AutopilotKickoffPlanRecord>(
        `/api/admin/autopilot-activations/${selectedId}/prepare-kickoff-plan`,
        { method: "POST" },
      );
      setSelectedDetail(result.activation);
      setExecutionReadiness(null);
      setFinalOutreachReadiness(null);
      setLiveExecutionGate(null);
      clearPreLiveReviewState();
      setNoopExecutionReport(null);
      setDealerTargetSet(null);
      setTargetEnvelopeSet(null);
      setActivations((items) =>
        items.map((item) =>
          item.id === result.activation.id
            ? { ...item, status: result.activation.status, kickoff_plan_prepared: true, reviewed_at: result.activation.reviewed_at }
            : item,
        ),
      );
      setMessage("Plan prepared. No outreach, messages, webforms, SMS, calls, chat, or contact discovery were started.");
    } catch {
      setMessage("Kickoff plan could not be prepared.");
    } finally {
      setBusy(null);
    }
  }

  async function prepareKickoffDraft() {
    if (!selectedId) {
      return;
    }
    setBusy("draft");
    setMessage(null);
    try {
      const activation = await fetchJson<AutopilotActivationRecord>(
        `/api/admin/autopilot-activations/${selectedId}/prepare-kickoff-draft`,
        { method: "POST" },
      );
      setSelectedDetail(activation);
      setExecutionReadiness(null);
      setFinalOutreachReadiness(null);
      setLiveExecutionGate(null);
      clearPreLiveReviewState();
      setNoopExecutionReport(null);
      setDealerTargetSet(null);
      setTargetEnvelopeSet(null);
      setMessage("Draft packet prepared for operator review only. No outbound action was performed.");
    } catch {
      setMessage("Kickoff draft packet could not be prepared.");
    } finally {
      setBusy(null);
    }
  }

  async function requestBuyerAuthorization() {
    if (!selectedId) {
      return;
    }
    setBusy("authorization");
    setMessage(null);
    try {
      const activation = await fetchJson<AutopilotActivationRecord>(
        `/api/admin/autopilot-activations/${selectedId}/request-buyer-authorization`,
        { method: "POST" },
      );
      setSelectedDetail(activation);
      setExecutionReadiness(null);
      setFinalOutreachReadiness(null);
      setLiveExecutionGate(null);
      clearPreLiveReviewState();
      setNoopExecutionReport(null);
      setDealerTargetSet(null);
      setTargetEnvelopeSet(null);
      setMessage("Buyer authorization requested. No outbound action was performed.");
    } catch {
      setMessage("Buyer authorization could not be requested.");
    } finally {
      setBusy(null);
    }
  }

  async function runFinalPreflight() {
    if (!selectedId) {
      return;
    }
    setBusy("preflight");
    setMessage(null);
    try {
      const result = await fetchJson<AutopilotPreflightRunRecord>(
        `/api/admin/autopilot-activations/${selectedId}/run-final-preflight`,
        { method: "POST" },
      );
      setSelectedDetail(result.activation);
      setExecutionReadiness(null);
      setFinalOutreachReadiness(null);
      setLiveExecutionGate(null);
      clearPreLiveReviewState();
      setNoopExecutionReport(null);
      setDealerTargetSet(null);
      setTargetEnvelopeSet(null);
      setMessage("Final preflight dry run complete. No outreach, messages, webforms, SMS, calls, chat, or contact discovery were started.");
    } catch {
      setMessage("Final preflight dry run could not be completed.");
    } finally {
      setBusy(null);
    }
  }

  async function stageOutreachRun() {
    if (!selectedId) {
      return;
    }
    setBusy("stage");
    setMessage(null);
    try {
      const result = await fetchJson<AutopilotOutreachRunStageRecord>(
        `/api/admin/autopilot-activations/${selectedId}/stage-outreach-run`,
        { method: "POST" },
      );
      setSelectedDetail(result.activation);
      setExecutionReadiness(null);
      setFinalOutreachReadiness(null);
      setLiveExecutionGate(null);
      clearPreLiveReviewState();
      setNoopExecutionReport(null);
      setDealerTargetSet(null);
      setTargetEnvelopeSet(null);
      setMessage("Outreach run staged for operator review only. No dealer contact, message, webform, SMS, call, chat, or contact discovery was performed.");
    } catch {
      setMessage("Outreach run could not be staged. Confirm buyer authorization and a passed final preflight first.");
    } finally {
      setBusy(null);
    }
  }

  async function loadEvidencePack() {
    if (!selectedId) {
      return;
    }
    setBusy("evidence");
    setMessage(null);
    try {
      const pack = await fetchJson<AutopilotEvidencePackRecord>(`/api/admin/autopilot-activations/${selectedId}/evidence-pack`);
      setEvidencePack(pack);
      setMessage("Evidence pack loaded for review only. No outbound action was performed.");
    } catch {
      setMessage("Evidence pack could not be loaded.");
    } finally {
      setBusy(null);
    }
  }

  async function loadExecutionReadiness() {
    if (!selectedId) {
      return;
    }
    setBusy("executionReadiness");
    setMessage(null);
    try {
      const path = latestOutreachRun
        ? `/api/admin/autopilot-outreach-runs/${latestOutreachRun.id}/execution-readiness`
        : `/api/admin/autopilot-activations/${selectedId}/execution-readiness`;
      const readiness = await fetchJson<AutopilotExecutionReadinessRecord>(path);
      setExecutionReadiness(readiness);
      setMessage("Execution readiness refreshed for review only. No outbound action was performed.");
    } catch {
      setMessage("Execution readiness could not be loaded.");
    } finally {
      setBusy(null);
    }
  }

  async function loadExecutionProviders() {
    setBusy("providerRegistry");
    setMessage(null);
    try {
      const registry = await fetchJson<AutopilotExecutionProviderRegistryRecord>("/api/admin/autopilot-execution-providers");
      setExecutionProviders(registry);
      setMessage("Execution provider registry refreshed. This is visibility only; no outbound action was performed.");
    } catch {
      setMessage("Execution provider registry could not be loaded.");
    } finally {
      setBusy(null);
    }
  }

  async function loadProviderApprovalPackets() {
    setBusy("providerApprovalPackets");
    setMessage(null);
    try {
      const packets = await fetchJson<AutopilotExecutionProviderApprovalPacketListRecord>(
        "/api/admin/autopilot-execution-providers/approval-packets",
      );
      setProviderApprovalPackets(packets);
      setProviderApprovalValidation(null);
      setMessage("Provider approval packets refreshed. They are read-only review artifacts; no provider was enabled.");
    } catch {
      setMessage("Execution provider approval packets could not be loaded.");
    } finally {
      setBusy(null);
    }
  }

  async function validateProviderApprovalPacket(providerName: string) {
    setBusy("providerApprovalValidation");
    setMessage(null);
    try {
      const validation = await fetchJson<AutopilotExecutionProviderApprovalValidationRecord>(
        `/api/admin/autopilot-execution-providers/approval-packets/${encodeURIComponent(providerName)}/validation`,
      );
      setProviderApprovalValidation(validation);
      const firstOpenItem = validation.required_evidence.find((item) => !item.passed) ?? validation.required_evidence[0];
      setProviderEvidenceForm((current) => ({
        ...current,
        checklistKey:
          current.checklistKey && validation.required_evidence.some((item) => item.key === current.checklistKey)
            ? current.checklistKey
            : (firstOpenItem?.key ?? ""),
      }));
      setMessage("Provider approval checklist validation loaded. This is read-only; no provider was enabled.");
    } catch {
      setMessage("Provider approval checklist validation could not be loaded.");
    } finally {
      setBusy(null);
    }
  }

  async function saveProviderApprovalEvidence() {
    if (!providerApprovalValidation || !providerEvidenceForm.checklistKey) {
      setMessage("Choose a provider checklist item before recording evidence.");
      return;
    }
    setBusy("providerApprovalEvidence");
    setMessage(null);
    try {
      await fetchJson<AutopilotExecutionProviderApprovalEvidenceRecord>(
        "/api/admin/autopilot-execution-providers/approval-evidence",
        {
          method: "POST",
          body: JSON.stringify({
            provider_name: providerApprovalValidation.provider_name,
            checklist_key: providerEvidenceForm.checklistKey,
            status: providerEvidenceForm.status,
            note: providerEvidenceForm.note.trim() || null,
            source_ref: providerEvidenceForm.sourceRef.trim() || null,
          }),
        },
      );
      const refreshed = await fetchJson<AutopilotExecutionProviderApprovalValidationRecord>(
        `/api/admin/autopilot-execution-providers/approval-packets/${encodeURIComponent(
          providerApprovalValidation.provider_name,
        )}/validation`,
      );
      setProviderApprovalValidation(refreshed);
      clearPreLiveReviewState();
      setProviderEvidenceForm((current) => ({ ...current, note: "", sourceRef: "" }));
      setMessage("Provider evidence recorded. The provider remains blocked and no outbound action was performed.");
    } catch {
      setMessage("Provider evidence could not be recorded.");
    } finally {
      setBusy(null);
    }
  }

  async function validateExecutionProvider(providerName: string) {
    setBusy("providerValidation");
    setMessage(null);
    const isNoop = providerName === "noop";
    try {
      const result = await fetchJson<AutopilotExecutionProviderResultRecord>(
        "/api/admin/autopilot-execution-providers/validate",
        {
          method: "POST",
          body: JSON.stringify(
            isNoop
              ? {
                  provider_name: "noop",
                  target_envelope_id: 0,
                  channel: "email_draft_review",
                  template_id: "operator.provider_console.validation",
                  template_version: "v1",
                  draft_fingerprint: "provider-console-sample",
                  policy_decision: { allowed: true, reason: "operator console validation sample" },
                  launch_eligibility_status: "eligible",
                  dealer_name: "Provider console sample",
                }
              : {
                  provider_name: providerName,
                  channel: "email_draft_review",
                  policy_decision: { allowed: true, reason: "operator console validation sample" },
                  launch_eligibility_status: "eligible",
                },
          ),
        },
      );
      setProviderValidationResult(result);
      setMessage(
        result.allowed
          ? "Provider validation returned simulated readiness only. No external provider was called."
          : "Provider validation blocked this provider. No external provider was called.",
      );
    } catch {
      setMessage("Execution provider validation could not be completed.");
    } finally {
      setBusy(null);
    }
  }

  async function loadFinalOutreachReadiness() {
    if (!latestOutreachRun) {
      setMessage("Stage an outreach run before refreshing final outreach readiness.");
      return;
    }
    setBusy("finalReadiness");
    setMessage(null);
    try {
      const readiness = await fetchJson<AutopilotFinalOutreachReadinessRecord>(
        `/api/admin/autopilot-outreach-runs/${latestOutreachRun.id}/final-outreach-readiness`,
      );
      setFinalOutreachReadiness(readiness);
      setLiveExecutionGate(null);
      clearPreLiveReviewState();
      setNoopExecutionReport(null);
      setMessage("Final outreach readiness refreshed. No dealer contact or outbound records were created.");
    } catch {
      setMessage("Final outreach readiness could not be loaded.");
    } finally {
      setBusy(null);
    }
  }

  async function loadPreLiveRunbook() {
    if (!selectedId && !latestOutreachRun) {
      setMessage("Select an activation or staged run before loading the pre-live runbook.");
      return;
    }
    setBusy("preLiveRunbook");
    setMessage(null);
    try {
      const query = latestOutreachRun
        ? `?outreach_run_id=${encodeURIComponent(String(latestOutreachRun.id))}`
        : selectedId
          ? `?activation_id=${encodeURIComponent(String(selectedId))}`
          : "";
      const runbook = await fetchJson<AutopilotPreLiveRunbookRecord>(`/api/admin/autopilot-pre-live-runbook${query}`);
      setPreLiveRunbook(runbook);
      setMessage("Pre-live runbook loaded for go/no-go review. This is read-only and did not create outbound records.");
    } catch {
      setMessage("Pre-live go/no-go runbook could not be loaded.");
    } finally {
      setBusy(null);
    }
  }

  async function createPreLiveSnapshot() {
    if (!selectedId && !latestOutreachRun) {
      setMessage("Select an activation or staged run before creating a release-candidate snapshot.");
      return;
    }
    setBusy("preLiveSnapshot");
    setMessage(null);
    try {
      const query = latestOutreachRun
        ? `?outreach_run_id=${encodeURIComponent(String(latestOutreachRun.id))}`
        : selectedId
          ? `?activation_id=${encodeURIComponent(String(selectedId))}`
          : "";
      const snapshot = await fetchJson<AutopilotPreLiveReleaseCandidateSnapshotRecord>(
        `/api/admin/autopilot-pre-live-release-candidate-snapshots${query}`,
        { method: "POST", body: JSON.stringify({}) },
      );
      const list = await fetchJson<AutopilotPreLiveReleaseCandidateSnapshotListRecord>(
        `/api/admin/autopilot-pre-live-release-candidate-snapshots${query}`,
      );
      setSelectedPreLiveSnapshot(snapshot);
      setPreLiveSnapshots(list.snapshots);
      setPreLiveSnapshotDrift(null);
      setMessage("Pre-live release candidate snapshot created. It is immutable and did not create outbound records.");
    } catch {
      setMessage("Pre-live release candidate snapshot could not be created.");
    } finally {
      setBusy(null);
    }
  }

  async function checkPreLiveSnapshotDrift() {
    if (!selectedId && !latestOutreachRun && !selectedPreLiveSnapshot) {
      setMessage("Select an activation, staged run, or release-candidate snapshot before checking drift.");
      return;
    }
    setBusy("preLiveSnapshotDrift");
    setMessage(null);
    try {
      const params = new URLSearchParams();
      if (selectedPreLiveSnapshot) {
        params.set("snapshot_id", String(selectedPreLiveSnapshot.id));
      } else if (latestOutreachRun) {
        params.set("outreach_run_id", String(latestOutreachRun.id));
      } else if (selectedId) {
        params.set("activation_id", String(selectedId));
      }
      const query = params.toString() ? `?${params.toString()}` : "";
      const drift = await fetchJson<AutopilotPreLiveReleaseCandidateSnapshotDriftRecord>(
        `/api/admin/autopilot-pre-live-release-candidate-snapshots/drift-check${query}`,
      );
      setPreLiveSnapshotDrift(drift);
      setMessage(
        drift.status === "unchanged"
          ? "Release-candidate snapshot still matches the current runbook state."
          : "Release-candidate snapshot drift check needs operator review. No outbound action was performed.",
      );
    } catch {
      setMessage("Pre-live release candidate snapshot drift check could not be loaded.");
    } finally {
      setBusy(null);
    }
  }

  async function loadNoopExecutionReport() {
    if (!latestOutreachRun) {
      setMessage("Stage an outreach run before loading a no-op rehearsal report.");
      return;
    }
    setBusy("noopExecution");
    setMessage(null);
    try {
      const report = await fetchJson<AutopilotNoopExecutionReportRecord>(
        `/api/admin/autopilot-outreach-runs/${latestOutreachRun.id}/noop-execution`,
      );
      setNoopExecutionReport(report);
      clearPreLiveReviewState();
      setMessage("No-op rehearsal report loaded. It did not contact dealers or create outbound records.");
    } catch {
      setMessage("No no-op rehearsal report is available for this staged run yet.");
    } finally {
      setBusy(null);
    }
  }

  async function runNoopExecution() {
    if (!latestOutreachRun) {
      return;
    }
    setBusy("noopExecution");
    setMessage(null);
    try {
      const report = await fetchJson<AutopilotNoopExecutionReportRecord>(
        `/api/admin/autopilot-outreach-runs/${latestOutreachRun.id}/noop-execution/run`,
        { method: "POST" },
      );
      setNoopExecutionReport(report);
      clearPreLiveReviewState();
      setMessage(
        report.status === "completed"
          ? "No-op execution rehearsal complete. No dealer contacted and no outbound records were created."
          : "No-op execution rehearsal recorded a blocker. No dealer contacted and no outbound records were created.",
      );
    } catch {
      setMessage("No-op execution rehearsal could not run. Confirm final outreach readiness is ready and buyer reviews are approved.");
    } finally {
      setBusy(null);
    }
  }

  async function runLiveExecutionGate() {
    if (!latestOutreachRun) {
      return;
    }
    setBusy("liveExecutionGate");
    setMessage(null);
    try {
      const gate = await fetchJson<AutopilotLiveExecutionGateRecord>(
        `/api/admin/autopilot-outreach-runs/${latestOutreachRun.id}/live-execution/run`,
        { method: "POST" },
      );
      setLiveExecutionGate(gate);
      setMessage(
        gate.ready
          ? "Live execution gate passed for review. No provider was called by this gate."
          : "Live execution gate blocked this run. No provider was called and no outbound records were created.",
      );
    } catch {
      setMessage("Live execution gate could not be checked.");
    } finally {
      setBusy(null);
    }
  }

  async function buildDealerTargetSet() {
    if (!latestOutreachRun) {
      return;
    }
    setBusy("targetSet");
    setMessage(null);
    try {
      const targetSet = await fetchJson<AutopilotDealerTargetSetRecord>(
        `/api/admin/autopilot-outreach-runs/${latestOutreachRun.id}/dealer-target-set/build`,
        { method: "POST" },
      );
      setDealerTargetSet(targetSet);
      setTargetEnvelopeSet(null);
      setFinalOutreachReadiness(null);
      setLiveExecutionGate(null);
      clearPreLiveReviewState();
      setNoopExecutionReport(null);
      setMessage(
        targetSet.status === "ready"
          ? "Dealer target set built from existing evidence only. No dealer contact or outbound records were created."
          : "Dealer target set needs review. Missing or blocked targets were recorded without starting outreach or discovery.",
      );
    } catch {
      setMessage("Dealer target set could not be built. Confirm execution readiness is passing for the staged run.");
    } finally {
      setBusy(null);
    }
  }

  async function requestTargetSetBuyerReview() {
    if (!dealerTargetSet) {
      return;
    }
    setBusy("targetReview");
    setMessage(null);
    try {
      const targetSet = await fetchJson<AutopilotDealerTargetSetRecord>(
        `/api/admin/autopilot-dealer-target-sets/${dealerTargetSet.id}/request-buyer-review`,
        { method: "POST" },
      );
      setDealerTargetSet(targetSet);
      setTargetEnvelopeSet(null);
      setFinalOutreachReadiness(null);
      setLiveExecutionGate(null);
      clearPreLiveReviewState();
      setNoopExecutionReport(null);
      setMessage("Buyer dealer target review requested. No dealer contact or outbound records were created.");
    } catch {
      setMessage("Buyer dealer target review could not be requested.");
    } finally {
      setBusy(null);
    }
  }

  async function prepareTargetEnvelopes() {
    if (!dealerTargetSet) {
      return;
    }
    setBusy("targetEnvelopes");
    setMessage(null);
    try {
      const envelopeSet = await fetchJson<AutopilotTargetEnvelopeSetRecord>(
        `/api/admin/autopilot-dealer-target-sets/${dealerTargetSet.id}/target-envelopes/prepare`,
        { method: "POST" },
      );
      setTargetEnvelopeSet(envelopeSet);
      setFinalOutreachReadiness(null);
      setLiveExecutionGate(null);
      clearPreLiveReviewState();
      setNoopExecutionReport(null);
      setMessage(
        envelopeSet.status === "prepared"
          ? "Target envelope previews prepared. Policy and launch checks ran; no dealer contact or outbound records were created."
          : "Target envelope previews need review. Nothing was sent, submitted, texted, called, or delivered.",
      );
    } catch {
      setMessage("Target envelope previews could not be prepared. Confirm buyer target-set review is approved and readiness still passes.");
    } finally {
      setBusy(null);
    }
  }

  async function requestTargetEnvelopeBuyerReview() {
    if (!targetEnvelopeSet) {
      return;
    }
    setBusy("targetEnvelopeReview");
    setMessage(null);
    try {
      const envelopeSet = await fetchJson<AutopilotTargetEnvelopeSetRecord>(
        `/api/admin/autopilot-target-envelope-sets/${targetEnvelopeSet.id}/request-buyer-review`,
        { method: "POST" },
      );
      setTargetEnvelopeSet(envelopeSet);
      setFinalOutreachReadiness(null);
      setLiveExecutionGate(null);
      clearPreLiveReviewState();
      setNoopExecutionReport(null);
      setMessage("Buyer message-preview review requested. No dealer contact or outbound records were created.");
    } catch {
      setMessage("Buyer message-preview review could not be requested. Confirm the staged run is still active and previews are prepared.");
    } finally {
      setBusy(null);
    }
  }

  async function updateOutreachRunLifecycle(action: "cancel" | "expire" | "revalidate") {
    if (!latestOutreachRun) {
      return;
    }
    const trimmedReason = cancelReason.trim();
    if (action === "cancel" && trimmedReason.length < 3) {
      setMessage("Add a short cancellation reason before cancelling the staged run.");
      return;
    }
    const busyState: BusyState = action === "cancel" ? "cancelRun" : action === "expire" ? "expireRun" : "revalidateRun";
    setBusy(busyState);
    setMessage(null);
    try {
      const result = await fetchJson<AutopilotOutreachRunLifecycleRecord>(
        `/api/admin/autopilot-outreach-runs/${latestOutreachRun.id}/${action}`,
        {
          method: "POST",
          body: action === "cancel" ? JSON.stringify({ cancel_reason: trimmedReason }) : undefined,
        },
      );
      if (result.activation) {
        setSelectedDetail(result.activation);
      }
      setExecutionReadiness(null);
      setFinalOutreachReadiness(null);
      setLiveExecutionGate(null);
      clearPreLiveReviewState();
      setNoopExecutionReport(null);
      setDealerTargetSet(null);
      setTargetEnvelopeSet(null);
      if (action === "revalidate") {
        const status = String(result.result.status ?? "review");
        setMessage(
          status === "passed"
            ? "Staged outreach run revalidated. Side-effect deltas remain zero; no live outreach was started."
            : "Revalidation blocked this staged run for operator review. No live outreach was started.",
        );
      } else if (action === "cancel") {
        setMessage("Staged outreach run cancelled. No dealer contact or outbound records were created.");
      } else {
        setMessage("Staged outreach run marked expired. No dealer contact or outbound records were created.");
      }
    } catch {
      setMessage(
        action === "revalidate"
          ? "Staged outreach run could not be revalidated."
          : action === "cancel"
            ? "Staged outreach run could not be cancelled."
            : "Staged outreach run could not be marked expired.",
      );
    } finally {
      setBusy(null);
    }
  }

  function onStatusChange(value: string) {
    setStatusFilter(value);
    void refreshQueue(value);
  }

  return (
    <section className="grid gap-5 xl:grid-cols-[minmax(0,0.95fr)_minmax(0,1.25fr)]">
      <div className="rounded-[1.15rem] border border-[var(--border-soft)] bg-white p-4 shadow-[0_1px_2px_rgba(15,23,42,0.05)] sm:p-5">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div className="min-w-0">
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">Queue</p>
            <h2 className="mt-1 text-lg font-semibold text-[var(--brand-navy)]">Activation requests</h2>
          </div>
          <div className="flex w-full min-w-0 flex-col gap-2 sm:w-auto sm:flex-row sm:flex-wrap sm:justify-end">
            <select
              value={statusFilter}
              onChange={(event) => onStatusChange(event.target.value)}
              className="min-w-0 rounded-xl border border-[var(--border-soft)] bg-white px-3 py-2 text-sm text-[var(--brand-navy)]"
            >
              {statusOptions.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
            <button
              type="button"
              onClick={() => refreshQueue()}
              className="inline-flex min-w-0 items-center justify-center gap-2 rounded-xl border border-[var(--border-soft)] px-3 py-2 text-sm font-semibold text-[var(--brand-navy)]"
            >
              {busy === "refresh" ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />}
              Refresh
            </button>
          </div>
        </div>

        <div className="mt-4 space-y-3">
          {activations.length > 0 ? (
            activations.map((activation) => (
              <button
                key={activation.id}
                type="button"
                onClick={() => loadDetail(activation.id)}
                className={`w-full rounded-xl border p-4 text-left transition ${
                  activation.id === selectedId
                    ? "border-[var(--brand-teal)] bg-[var(--brand-teal)]/5"
                    : "border-[var(--border-soft)] bg-[#f8fafc] hover:border-[var(--brand-teal)]/50"
                }`}
              >
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <p className="font-semibold text-[var(--brand-navy)]">
                      Request #{activation.vehicle_request_id} · {vehicleLabel(activation.vehicle_request_summary)}
                    </p>
                    <p className="mt-1 text-sm text-[var(--brand-slate)]">
                      Buyer #{activation.buyer_id} · {formatStatus(activation.status)}
                    </p>
                  </div>
                  <span className={statusBadgeClassName(activation.status)}>{formatStatus(activation.status)}</span>
                </div>
                <div className="mt-3 grid gap-2 text-xs text-[var(--brand-slate)] sm:grid-cols-4">
                  <span>Ready: {activation.ready ? "yes" : "review"}</span>
                  <span>Blockers: {activation.blocking_reason_count}</span>
                  <span>Warnings: {activation.warning_count}</span>
                  <span>Payment: {activation.payment_gate?.label ?? "Not started"}</span>
                </div>
                {activation.requested_at ? (
                  <p className="mt-3 text-xs text-[var(--brand-slate)]">
                    Requested <LocalTimestamp value={activation.requested_at} />
                  </p>
                ) : null}
              </button>
            ))
          ) : (
            <div className="rounded-xl border border-dashed border-[var(--border-soft)] bg-[#f8fafc] p-6 text-sm text-[var(--brand-slate)]">
              No Autopilot activation requests match this filter.
            </div>
          )}
        </div>
      </div>

      <div className="rounded-[1.15rem] border border-[var(--border-soft)] bg-white p-4 shadow-[0_1px_2px_rgba(15,23,42,0.05)] sm:p-5">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div className="min-w-0">
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">Plan-only review</p>
            <h2 className="mt-1 flex items-center gap-2 text-lg font-semibold text-[var(--brand-navy)]">
              <ClipboardList className="h-5 w-5 text-[var(--brand-teal)]" />
              Kickoff plan
            </h2>
            <p className="mt-2 max-w-2xl text-sm leading-6 text-[var(--brand-slate)]">
              Preparing a plan does not create conversations, outbound messages, webforms, SMS, calls, live chat, contact
              discovery, or dealer outreach.
            </p>
          </div>
          <div className="flex min-w-0 flex-col gap-2 sm:flex-row sm:flex-wrap sm:justify-end">
          <button
            type="button"
            onClick={prepareKickoffPlan}
            disabled={!selectedId || busy === "plan"}
            className="inline-flex items-center justify-center gap-2 rounded-xl border border-[var(--brand-navy)] bg-[var(--brand-navy)] px-4 py-3 text-sm font-semibold text-white transition hover:bg-[#17233a] disabled:cursor-not-allowed disabled:opacity-50"
          >
            {busy === "plan" ? <Loader2 className="h-4 w-4 animate-spin" /> : <ShieldCheck className="h-4 w-4" />}
            Prepare kickoff plan
          </button>
          <button
            type="button"
            onClick={prepareKickoffDraft}
            disabled={!selectedId || busy === "draft"}
            className="inline-flex items-center justify-center gap-2 rounded-xl border border-[var(--brand-teal)] bg-white px-4 py-3 text-sm font-semibold text-[var(--brand-navy)] transition hover:border-[var(--brand-navy)] disabled:cursor-not-allowed disabled:opacity-50"
          >
            {busy === "draft" ? <Loader2 className="h-4 w-4 animate-spin" /> : <ClipboardList className="h-4 w-4" />}
            Prepare kickoff draft
          </button>
          <button
            type="button"
            onClick={requestBuyerAuthorization}
            disabled={
              !selectedId ||
              busy === "authorization" ||
              draftPacket?.draft_status !== "prepared" ||
              ["pending_buyer_authorization", "approved_no_outreach_started"].includes(authorizationStatus)
            }
            className="inline-flex items-center justify-center gap-2 rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-sm font-semibold text-amber-900 transition hover:border-amber-500 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {busy === "authorization" ? <Loader2 className="h-4 w-4 animate-spin" /> : <ShieldCheck className="h-4 w-4" />}
            Request buyer authorization
          </button>
          <button
            type="button"
            onClick={runFinalPreflight}
            disabled={!selectedId || busy === "preflight" || !canRunFinalPreflight}
            className="inline-flex items-center justify-center gap-2 rounded-xl border border-emerald-300 bg-emerald-50 px-4 py-3 text-sm font-semibold text-emerald-900 transition hover:border-emerald-500 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {busy === "preflight" ? <Loader2 className="h-4 w-4 animate-spin" /> : <ShieldCheck className="h-4 w-4" />}
            Run final preflight
          </button>
          <button
            type="button"
            onClick={stageOutreachRun}
            disabled={!selectedId || busy === "stage" || !canStageOutreachRun}
            className="inline-flex items-center justify-center gap-2 rounded-xl border border-cyan-300 bg-cyan-50 px-4 py-3 text-sm font-semibold text-cyan-950 transition hover:border-cyan-500 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {busy === "stage" ? <Loader2 className="h-4 w-4 animate-spin" /> : <ClipboardList className="h-4 w-4" />}
            Stage outreach run
          </button>
          <button
            type="button"
            onClick={loadEvidencePack}
            disabled={!selectedId || busy === "evidence"}
            className="inline-flex items-center justify-center gap-2 rounded-xl border border-[var(--border-soft)] bg-white px-4 py-3 text-sm font-semibold text-[var(--brand-navy)] transition hover:border-[var(--brand-teal)] disabled:cursor-not-allowed disabled:opacity-50"
          >
            {busy === "evidence" ? <Loader2 className="h-4 w-4 animate-spin" /> : <FileText className="h-4 w-4" />}
            View evidence pack
          </button>
          <button
            type="button"
            onClick={loadExecutionReadiness}
            disabled={!selectedId || busy === "executionReadiness"}
            className="inline-flex items-center justify-center gap-2 rounded-xl border border-violet-300 bg-violet-50 px-4 py-3 text-sm font-semibold text-violet-950 transition hover:border-violet-500 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {busy === "executionReadiness" ? <Loader2 className="h-4 w-4 animate-spin" /> : <ShieldCheck className="h-4 w-4" />}
            Refresh readiness
          </button>
          <button
            type="button"
            onClick={loadFinalOutreachReadiness}
            disabled={!latestOutreachRun || busy === "finalReadiness"}
            className="inline-flex items-center justify-center gap-2 rounded-xl border border-indigo-300 bg-indigo-50 px-4 py-3 text-sm font-semibold text-indigo-950 transition hover:border-indigo-500 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {busy === "finalReadiness" ? <Loader2 className="h-4 w-4 animate-spin" /> : <ShieldCheck className="h-4 w-4" />}
            Refresh final readiness
          </button>
          <button
            type="button"
            onClick={loadPreLiveRunbook}
            disabled={(!selectedId && !latestOutreachRun) || busy === "preLiveRunbook"}
            className="inline-flex items-center justify-center gap-2 rounded-xl border border-rose-300 bg-rose-50 px-4 py-3 text-sm font-semibold text-rose-950 transition hover:border-rose-500 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {busy === "preLiveRunbook" ? <Loader2 className="h-4 w-4 animate-spin" /> : <ClipboardList className="h-4 w-4" />}
            Pre-live runbook
          </button>
          <button
            type="button"
            onClick={createPreLiveSnapshot}
            disabled={(!selectedId && !latestOutreachRun) || busy === "preLiveSnapshot"}
            className="inline-flex items-center justify-center gap-2 rounded-xl border border-sky-300 bg-sky-50 px-4 py-3 text-sm font-semibold text-sky-950 transition hover:border-sky-500 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {busy === "preLiveSnapshot" ? <Loader2 className="h-4 w-4 animate-spin" /> : <FileText className="h-4 w-4" />}
            Create RC snapshot
          </button>
          <button
            type="button"
            onClick={checkPreLiveSnapshotDrift}
            disabled={(!selectedId && !latestOutreachRun && !selectedPreLiveSnapshot) || busy === "preLiveSnapshotDrift"}
            className="inline-flex items-center justify-center gap-2 rounded-xl border border-amber-300 bg-amber-50 px-4 py-3 text-sm font-semibold text-amber-950 transition hover:border-amber-500 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {busy === "preLiveSnapshotDrift" ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />}
            Check RC drift
          </button>
          <button
            type="button"
            onClick={runNoopExecution}
            disabled={!canRunNoopExecution || busy === "noopExecution"}
            className="inline-flex items-center justify-center gap-2 rounded-xl border border-lime-300 bg-lime-50 px-4 py-3 text-sm font-semibold text-lime-950 transition hover:border-lime-500 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {busy === "noopExecution" ? <Loader2 className="h-4 w-4 animate-spin" /> : <ClipboardList className="h-4 w-4" />}
            Run no-op execution rehearsal
          </button>
          <button
            type="button"
            onClick={runLiveExecutionGate}
            disabled={!canCheckLiveExecutionGate || busy === "liveExecutionGate"}
            className="inline-flex items-center justify-center gap-2 rounded-xl border border-rose-300 bg-white px-4 py-3 text-sm font-semibold text-rose-950 transition hover:border-rose-500 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {busy === "liveExecutionGate" ? <Loader2 className="h-4 w-4 animate-spin" /> : <ShieldCheck className="h-4 w-4" />}
            Check live gate
          </button>
          <button
            type="button"
            onClick={loadNoopExecutionReport}
            disabled={!latestOutreachRun || busy === "noopExecution"}
            className="inline-flex items-center justify-center gap-2 rounded-xl border border-lime-300 bg-white px-4 py-3 text-sm font-semibold text-lime-950 transition hover:border-lime-500 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {busy === "noopExecution" ? <Loader2 className="h-4 w-4 animate-spin" /> : <FileText className="h-4 w-4" />}
            View no-op rehearsal
          </button>
          <button
            type="button"
            onClick={buildDealerTargetSet}
            disabled={!canBuildDealerTargetSet || busy === "targetSet"}
            className="inline-flex items-center justify-center gap-2 rounded-xl border border-sky-300 bg-sky-50 px-4 py-3 text-sm font-semibold text-sky-950 transition hover:border-sky-500 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {busy === "targetSet" ? <Loader2 className="h-4 w-4 animate-spin" /> : <ClipboardList className="h-4 w-4" />}
            Build dealer target set
          </button>
          <button
            type="button"
            onClick={requestTargetSetBuyerReview}
            disabled={
              !dealerTargetSet ||
              dealerTargetSet.buyer_review_status === "pending_buyer" ||
              dealerTargetSet.buyer_review_status === "approved" ||
              busy === "targetReview"
            }
            className="inline-flex items-center justify-center gap-2 rounded-xl border border-teal-300 bg-teal-50 px-4 py-3 text-sm font-semibold text-teal-950 transition hover:border-teal-500 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {busy === "targetReview" ? <Loader2 className="h-4 w-4 animate-spin" /> : <ShieldCheck className="h-4 w-4" />}
            Request buyer dealer review
          </button>
          <button
            type="button"
            onClick={prepareTargetEnvelopes}
            disabled={!canPrepareTargetEnvelopes || busy === "targetEnvelopes"}
            className="inline-flex items-center justify-center gap-2 rounded-xl border border-emerald-300 bg-emerald-50 px-4 py-3 text-sm font-semibold text-emerald-950 transition hover:border-emerald-500 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {busy === "targetEnvelopes" ? <Loader2 className="h-4 w-4 animate-spin" /> : <FileText className="h-4 w-4" />}
            Prepare target envelopes
          </button>
          <button
            type="button"
            onClick={requestTargetEnvelopeBuyerReview}
            disabled={!canRequestTargetEnvelopeReview || busy === "targetEnvelopeReview"}
            className="inline-flex items-center justify-center gap-2 rounded-xl border border-emerald-300 bg-white px-4 py-3 text-sm font-semibold text-emerald-950 transition hover:border-emerald-500 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {busy === "targetEnvelopeReview" ? <Loader2 className="h-4 w-4 animate-spin" /> : <ShieldCheck className="h-4 w-4" />}
            Request buyer message-preview review
          </button>
          </div>
        </div>

        {message ? (
          <div className="mt-4 rounded-xl border border-[var(--border-soft)] bg-[#f8fafc] px-4 py-3 text-sm text-[var(--brand-slate)]">
            {message}
          </div>
        ) : null}

        {selectedId ? (
          <div className="mt-5 space-y-4">
            <SummaryGrid detail={detail} fallback={selectedListItem} />
            <ExecutionProviderRegistryPanel
              registry={executionProviders}
              approvalPackets={providerApprovalPackets}
              approvalValidation={providerApprovalValidation}
              evidenceForm={providerEvidenceForm}
              validationResult={providerValidationResult}
              busy={busy}
              onRefresh={loadExecutionProviders}
              onRefreshPackets={loadProviderApprovalPackets}
              onValidateApprovalPacket={validateProviderApprovalPacket}
              onEvidenceFormChange={setProviderEvidenceForm}
              onSaveEvidence={saveProviderApprovalEvidence}
              onValidate={validateExecutionProvider}
            />
            <PreLiveRunbookPanel runbook={preLiveRunbook} />
            <PreLiveSnapshotPanel snapshots={preLiveSnapshots} selectedSnapshot={selectedPreLiveSnapshot} />
            <PreLiveSnapshotDriftPanel drift={preLiveSnapshotDrift} />
            <ExecutionReadinessPanel readiness={executionReadiness} />
            <FinalOutreachReadinessPanel readiness={finalOutreachReadiness} />
            <LiveExecutionGatePanel gate={liveExecutionGate} />
            <NoopExecutionReportPanel report={noopExecutionReport} finalReadiness={finalOutreachReadiness} />
            <DealerTargetSetPanel targetSet={dealerTargetSet} />
            <TargetEnvelopeSetPanel envelopeSet={targetEnvelopeSet} targetSet={dealerTargetSet} />
            <EvidencePackPanel pack={evidencePack} />
            <ReadinessSnapshot snapshot={readinessSnapshot} />
            <LaunchEligibilityRulesPanel rules={initialLaunchEligibilityRules} />
            <PlanPanel plan={kickoffPlan} />
            <DraftPacketPanel packet={draftPacket} />
            <AuthorizationPanel authorization={authorization} draftPacket={draftPacket} />
            <PreflightReportPanel report={latestPreflightReport} />
            <OutreachRunPanel
              run={latestOutreachRun}
              canStage={canStageOutreachRun}
              canManage={canManageOutreachRun}
              canRevalidate={canRevalidateOutreachRun}
              busy={busy}
              cancelReason={cancelReason}
              onCancelReasonChange={setCancelReason}
              onCancel={() => updateOutreachRunLifecycle("cancel")}
              onExpire={() => updateOutreachRunLifecycle("expire")}
              onRevalidate={() => updateOutreachRunLifecycle("revalidate")}
            />
          </div>
        ) : (
          <div className="mt-5 rounded-xl border border-dashed border-[var(--border-soft)] bg-[#f8fafc] p-6 text-sm text-[var(--brand-slate)]">
            Select an activation request to review readiness and prepare a plan.
          </div>
        )}
      </div>
    </section>
  );
}

function ExecutionProviderRegistryPanel({
  registry,
  approvalPackets,
  approvalValidation,
  evidenceForm,
  validationResult,
  busy,
  onRefresh,
  onRefreshPackets,
  onValidateApprovalPacket,
  onEvidenceFormChange,
  onSaveEvidence,
  onValidate,
}: {
  registry: AutopilotExecutionProviderRegistryRecord;
  approvalPackets: AutopilotExecutionProviderApprovalPacketListRecord;
  approvalValidation: AutopilotExecutionProviderApprovalValidationRecord | null;
  evidenceForm: ProviderApprovalEvidenceForm;
  validationResult: AutopilotExecutionProviderResultRecord | null;
  busy: BusyState;
  onRefresh: () => void;
  onRefreshPackets: () => void;
  onValidateApprovalPacket: (providerName: string) => void;
  onEvidenceFormChange: (form: ProviderApprovalEvidenceForm) => void;
  onSaveEvidence: () => void;
  onValidate: (providerName: string) => void;
}) {
  const blockedProbeProviders = ["sendgrid", "webform", "twilio_sms", "voice", "unknown_provider"];
  const registryStatus =
    registry.live_outbound_enabled || registry.external_provider_enabled || registry.creates_outbound_records
      ? "review_required"
      : "noop_only";
  const selectedEvidenceItem =
    approvalValidation?.required_evidence.find((item) => item.key === evidenceForm.checklistKey) ??
    approvalValidation?.required_evidence[0] ??
    null;
  const latestEvidence = selectedEvidenceItem?.evidence[0] ?? null;

  return (
    <div className="rounded-xl border border-slate-200 bg-slate-50 p-4">
      <div className="flex flex-col gap-3 lg:flex-row lg:items-start lg:justify-between">
        <div>
          <p className="font-semibold text-[var(--brand-navy)]">Execution provider registry</p>
          <div className="mt-1 space-y-1 text-sm leading-6 text-[var(--brand-slate)]">
            <p>Operator visibility only. This registry does not launch outreach.</p>
            <p>No provider validation sends email, submits webforms, texts, calls, starts chat, or creates outbound records.</p>
          </div>
          <p className="mt-2 text-xs text-[var(--brand-slate)]">Contract {registry.contract_version}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={onRefresh}
            disabled={busy === "providerRegistry"}
            className="inline-flex items-center justify-center gap-2 rounded-xl border border-[var(--border-soft)] bg-white px-4 py-3 text-sm font-semibold text-[var(--brand-navy)] transition hover:border-[var(--brand-teal)] disabled:cursor-not-allowed disabled:opacity-50"
          >
            {busy === "providerRegistry" ? <Loader2 className="h-4 w-4 animate-spin" /> : <RefreshCw className="h-4 w-4" />}
            Refresh registry
          </button>
          <button
            type="button"
            onClick={onRefreshPackets}
            disabled={busy === "providerApprovalPackets"}
            className="inline-flex items-center justify-center gap-2 rounded-xl border border-slate-300 bg-white px-4 py-3 text-sm font-semibold text-[var(--brand-navy)] transition hover:border-[var(--brand-teal)] disabled:cursor-not-allowed disabled:opacity-50"
          >
            {busy === "providerApprovalPackets" ? <Loader2 className="h-4 w-4 animate-spin" /> : <ClipboardList className="h-4 w-4" />}
            Refresh approval packets
          </button>
          <button
            type="button"
            onClick={() => onValidate("noop")}
            disabled={busy === "providerValidation"}
            className="inline-flex items-center justify-center gap-2 rounded-xl border border-slate-300 bg-white px-4 py-3 text-sm font-semibold text-[var(--brand-navy)] transition hover:border-[var(--brand-teal)] disabled:cursor-not-allowed disabled:opacity-50"
          >
            {busy === "providerValidation" ? <Loader2 className="h-4 w-4 animate-spin" /> : <ShieldCheck className="h-4 w-4" />}
            Validate noop
          </button>
        </div>
      </div>

      <div className="mt-4 grid gap-3 md:grid-cols-4">
        <Metric label="Registry status" value={formatStatus(registryStatus)} />
        <Metric label="Registered" value={registry.registered_provider_names.join(", ") || "None"} />
        <Metric label="Live providers" value={registry.live_outbound_enabled ? "Review required" : "None"} />
        <Metric label="Outbound records" value={registry.creates_outbound_records ? "Review required" : "None"} />
      </div>

      <div className="mt-4 rounded-lg border border-slate-200 bg-white p-3">
        <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
          <div>
            <p className="text-sm font-semibold text-[var(--brand-navy)]">Live provider approval packets</p>
            <p className="mt-1 text-sm leading-6 text-[var(--brand-slate)]">
              Read-only governance packets. They do not approve registration, enable live outbound, call providers, or create outbound records.
            </p>
          </div>
          <span className="inline-flex rounded-full border border-amber-200 bg-amber-50 px-3 py-1 text-xs font-semibold text-amber-800">
            {approvalPackets.blocked_provider_names.length} blocked
          </span>
        </div>
        <div className="mt-3 grid gap-3 lg:grid-cols-2">
          {approvalPackets.packets.map((packet) => {
            const missingEvidenceCount = packet.required_evidence.filter((item) => item.status !== "approved").length;
            const firstBlocker = packet.approval_blockers[0] ?? packet.reason;
            return (
              <div key={packet.provider_name} className="rounded-lg border border-slate-200 bg-[#f8fafc] p-3">
                <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
                  <div>
                    <p className="font-semibold text-[var(--brand-navy)]">{packet.provider_label}</p>
                    <p className="mt-1 text-xs text-[var(--brand-slate)]">
                      {formatStatus(packet.channel_family)} · {formatStatus(packet.adapter_kind)}
                    </p>
                  </div>
                  <span className={statusBadgeClassName(packet.approval_status)}>{formatStatus(packet.approval_status)}</span>
                </div>
                <div className="mt-3 grid gap-2 sm:grid-cols-3">
                  <Metric label="Read-only" value={packet.read_only ? "Yes" : "Review"} />
                  <Metric label="Live outbound" value={packet.live_outbound_enabled ? "Review" : "No"} />
                  <Metric label="Evidence" value={`${missingEvidenceCount} required`} />
                </div>
                <p className="mt-3 text-xs leading-5 text-[var(--brand-slate)]">{firstBlocker}</p>
                <button
                  type="button"
                  onClick={() => onValidateApprovalPacket(packet.provider_name)}
                  disabled={busy === "providerApprovalValidation"}
                  className="mt-3 inline-flex items-center justify-center gap-2 rounded-lg border border-amber-200 bg-white px-3 py-2 text-xs font-semibold text-amber-800 transition hover:border-amber-300 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {busy === "providerApprovalValidation" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <ClipboardList className="h-3.5 w-3.5" />}
                  Validate approval checklist
                </button>
                <div className="mt-3 space-y-2">
                  {packet.required_evidence.slice(0, 4).map((item) => (
                    <div key={item.key} className="rounded-md border border-slate-200 bg-white p-2">
                      <div className="flex items-start justify-between gap-2">
                        <p className="text-xs font-semibold text-[var(--brand-navy)]">{item.label}</p>
                        <span className={statusBadgeClassName(item.status)}>{formatStatus(item.status)}</span>
                      </div>
                      <p className="mt-1 text-xs leading-5 text-[var(--brand-slate)]">{item.summary}</p>
                    </div>
                  ))}
                  {packet.required_evidence.length > 4 ? (
                    <p className="text-xs text-[var(--brand-slate)]">+{packet.required_evidence.length - 4} more evidence requirements</p>
                  ) : null}
                </div>
              </div>
            );
          })}
          {approvalPackets.packets.length === 0 ? (
            <div className="rounded-lg border border-dashed border-[var(--border-soft)] bg-[#f8fafc] p-4 text-sm leading-6 text-[var(--brand-slate)]">
              No approval packets were returned. Treat all live providers as blocked until governance evidence is reviewed.
            </div>
          ) : null}
        </div>
      </div>

      {approvalValidation ? (
        <div className="mt-4 rounded-lg border border-amber-200 bg-amber-50 p-3">
          <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
            <div>
              <p className="text-sm font-semibold text-amber-900">
                Approval checklist validator: {approvalValidation.provider_label}
              </p>
              <p className="mt-1 text-sm leading-6 text-amber-900/80">{approvalValidation.recommendation}</p>
            </div>
            <span className={statusBadgeClassName(approvalValidation.approval_status)}>
              {formatStatus(approvalValidation.approval_status)}
            </span>
          </div>
          <div className="mt-3 grid gap-3 md:grid-cols-4">
            <Metric
              label="Evidence score"
              value={`${approvalValidation.evidence_score}/${approvalValidation.evidence_score_max}`}
            />
            <Metric label="Missing required" value={String(approvalValidation.missing_required_count)} />
            <Metric label="Ready for review" value={approvalValidation.ready_for_approval_review ? "Yes" : "No"} />
            <Metric label="Outbound side effects" value={approvalValidation.outbound_record_created ? "Review" : "None"} />
          </div>
          <div className="mt-3 rounded-lg border border-amber-200 bg-white p-3">
            <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
              <div>
                <p className="text-sm font-semibold text-[var(--brand-navy)]">Record checklist evidence</p>
                <p className="mt-1 text-xs leading-5 text-[var(--brand-slate)]">
                  Evidence can satisfy checklist scoring. It does not approve, enable, send, submit, text, call, or create outbound records.
                </p>
              </div>
              <span className="inline-flex rounded-full border border-amber-200 bg-amber-50 px-3 py-1 text-xs font-semibold text-amber-800">
                Provider remains blocked
              </span>
            </div>
            <div className="mt-3 grid gap-3 lg:grid-cols-4">
              <label className="text-xs font-semibold text-[var(--brand-navy)]">
                Checklist item
                <select
                  value={evidenceForm.checklistKey}
                  onChange={(event) => onEvidenceFormChange({ ...evidenceForm, checklistKey: event.target.value })}
                  className="mt-1 w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm font-normal text-[var(--brand-navy)]"
                >
                  {approvalValidation.required_evidence.map((item) => (
                    <option key={item.key} value={item.key}>
                      {item.label}
                    </option>
                  ))}
                </select>
              </label>
              <label className="text-xs font-semibold text-[var(--brand-navy)]">
                Status
                <select
                  value={evidenceForm.status}
                  onChange={(event) => onEvidenceFormChange({ ...evidenceForm, status: event.target.value })}
                  className="mt-1 w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm font-normal text-[var(--brand-navy)]"
                >
                  <option value="submitted">Submitted</option>
                  <option value="accepted">Accepted</option>
                  <option value="needs_revision">Needs revision</option>
                  <option value="rejected">Rejected</option>
                </select>
              </label>
              <label className="text-xs font-semibold text-[var(--brand-navy)] lg:col-span-2">
                Source reference
                <input
                  type="text"
                  value={evidenceForm.sourceRef}
                  onChange={(event) => onEvidenceFormChange({ ...evidenceForm, sourceRef: event.target.value })}
                  placeholder="PR, CI run, ticket, or review link"
                  className="mt-1 w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm font-normal text-[var(--brand-navy)]"
                />
              </label>
            </div>
            <label className="mt-3 block text-xs font-semibold text-[var(--brand-navy)]">
              Note
              <textarea
                value={evidenceForm.note}
                onChange={(event) => onEvidenceFormChange({ ...evidenceForm, note: event.target.value })}
                rows={3}
                placeholder="Brief review note; do not paste secrets or raw buyer documents"
                className="mt-1 w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm font-normal text-[var(--brand-navy)]"
              />
            </label>
            <div className="mt-3 flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
              <p className="text-xs leading-5 text-[var(--brand-slate)]">
                {latestEvidence
                  ? `Latest ${formatStatus(selectedEvidenceItem?.label ?? "item")}: ${formatStatus(latestEvidence.status)} by ${latestEvidence.reviewer}`
                  : "No evidence recorded for this checklist item yet."}
              </p>
              <button
                type="button"
                onClick={onSaveEvidence}
                disabled={busy === "providerApprovalEvidence" || !evidenceForm.checklistKey}
                className="inline-flex items-center justify-center gap-2 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs font-semibold text-amber-900 transition hover:border-amber-300 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {busy === "providerApprovalEvidence" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <FileText className="h-3.5 w-3.5" />}
                Save evidence
              </button>
            </div>
          </div>
          <div className="mt-3 grid gap-3 lg:grid-cols-2">
            <div className="rounded-lg border border-amber-200 bg-white p-3">
              <p className="text-sm font-semibold text-[var(--brand-navy)]">Required evidence</p>
              <div className="mt-2 space-y-2">
                {approvalValidation.required_evidence.slice(0, 8).map((item) => (
                  <div key={`${approvalValidation.provider_name}-${item.key}`} className="rounded-md border border-slate-200 bg-[#f8fafc] p-2">
                    <div className="flex items-start justify-between gap-2">
                      <p className="text-xs font-semibold text-[var(--brand-navy)]">{item.label}</p>
                      <span className={item.passed ? "text-xs font-semibold text-emerald-700" : "text-xs font-semibold text-amber-700"}>
                        {formatStatus(item.status)}
                      </span>
                    </div>
                    <p className="mt-1 text-xs leading-5 text-[var(--brand-slate)]">{item.summary}</p>
                    {item.evidence.length > 0 ? (
                      <p className="mt-1 text-xs leading-5 text-[var(--brand-slate)]">
                        Latest evidence: {formatStatus(item.evidence[0].status)} by {item.evidence[0].reviewer}
                      </p>
                    ) : null}
                  </div>
                ))}
                {approvalValidation.required_evidence.length > 8 ? (
                  <p className="text-xs text-[var(--brand-slate)]">
                    +{approvalValidation.required_evidence.length - 8} more required evidence checks
                  </p>
                ) : null}
              </div>
            </div>
            <ListBlock title="Blocking approval gaps" items={approvalValidation.blockers.slice(0, 8)} />
          </div>
        </div>
      ) : null}

      <div className="mt-4 overflow-x-auto rounded-lg border border-slate-200 bg-white">
        <table className="min-w-full divide-y divide-[var(--border-soft)] text-sm">
          <thead className="bg-[#f8fafc] text-left text-xs uppercase tracking-[0.12em] text-[var(--brand-slate)]">
            <tr>
              <th className="px-3 py-2">Provider</th>
              <th className="px-3 py-2">Capabilities</th>
              <th className="px-3 py-2">Required inputs</th>
              <th className="px-3 py-2">Forbidden side effects</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[var(--border-soft)]">
            {registry.providers.map((provider) => (
              <tr key={provider.name}>
                <td className="px-3 py-3">
                  <p className="font-semibold text-[var(--brand-navy)]">{provider.name}</p>
                  <p className="text-xs text-[var(--brand-slate)]">{formatStatus(provider.adapter_kind)}</p>
                  <p className="mt-1 text-xs text-[var(--brand-slate)]">
                    {provider.registered && provider.enabled ? "Registered" : "Not enabled"}
                  </p>
                </td>
                <td className="px-3 py-3 text-xs leading-5 text-[var(--brand-slate)]">
                  <p>Channels: {provider.supported_channels.map(formatStatus).join(", ") || "None"}</p>
                  <p>Live outbound: {provider.live_outbound_enabled ? "review required" : "no"}</p>
                  <p>External provider: {provider.external_provider_enabled ? "review required" : "no"}</p>
                  <p>Creates records: {provider.creates_outbound_records ? "review required" : "no"}</p>
                </td>
                <td className="px-3 py-3 text-xs leading-5 text-[var(--brand-slate)]">
                  {provider.required_inputs.map((input) => (
                    <p key={input}>{formatStatus(input)}</p>
                  ))}
                </td>
                <td className="px-3 py-3 text-xs leading-5 text-[var(--brand-slate)]">
                  <p>{provider.forbidden_side_effects.slice(0, 7).map(formatStatus).join(", ")}</p>
                  {provider.forbidden_side_effects.length > 7 ? (
                    <p className="mt-1">+{provider.forbidden_side_effects.length - 7} more blocked surfaces</p>
                  ) : null}
                </td>
              </tr>
            ))}
            {registry.providers.length === 0 ? (
              <tr>
                <td colSpan={4} className="px-3 py-5 text-center text-[var(--brand-slate)]">
                  No execution providers were returned. Treat the registry as blocked until configuration is reviewed.
                </td>
              </tr>
            ) : null}
          </tbody>
        </table>
      </div>

      <div className="mt-4 rounded-lg border border-slate-200 bg-white p-3">
        <p className="text-sm font-semibold text-[var(--brand-navy)]">Blocked-provider probes</p>
        <div className="mt-3 flex flex-wrap gap-2">
          {blockedProbeProviders.map((providerName) => (
            <button
              key={providerName}
              type="button"
              onClick={() => onValidate(providerName)}
              disabled={busy === "providerValidation"}
              className="inline-flex items-center justify-center rounded-lg border border-slate-200 bg-[#f8fafc] px-3 py-2 text-sm font-semibold text-[var(--brand-navy)] transition hover:border-[var(--brand-teal)] disabled:cursor-not-allowed disabled:opacity-50"
            >
              {formatStatus(providerName)}
            </button>
          ))}
        </div>
      </div>

      {validationResult ? (
        <div className="mt-4 rounded-lg border border-slate-200 bg-white p-3">
          <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
            <div>
              <p className="text-sm font-semibold text-[var(--brand-navy)]">
                Validation result: {formatStatus(validationResult.provider_name)}
              </p>
              <p className="mt-1 text-sm leading-6 text-[var(--brand-slate)]">{validationResult.reason}</p>
            </div>
            <span className={statusBadgeClassName(validationResult.status)}>
              {validationResult.allowed ? "Simulated ready" : formatStatus(validationResult.status)}
            </span>
          </div>
          <div className="mt-3 grid gap-3 md:grid-cols-4">
            <Metric label="Registered" value={validationResult.provider_registered ? "Yes" : "No"} />
            <Metric label="External called" value={validationResult.external_provider_called ? "Review" : "No"} />
            <Metric label="Outbound record" value={validationResult.outbound_record_created ? "Review" : "No"} />
            <Metric label="Live enabled" value={validationResult.live_outbound_enabled ? "Review" : "No"} />
          </div>
          {validationResult.required_inputs_missing.length > 0 ? (
            <div className="mt-3">
              <ListBlock title="Missing context" items={validationResult.required_inputs_missing.map(formatStatus)} />
            </div>
          ) : null}
        </div>
      ) : null}
    </div>
  );
}

function PreLiveRunbookPanel({ runbook }: { runbook: AutopilotPreLiveRunbookRecord | null }) {
  if (!runbook) {
    return (
      <div className="rounded-xl border border-dashed border-[var(--border-soft)] bg-[#f8fafc] p-4 text-sm leading-6 text-[var(--brand-slate)]">
        No pre-live go/no-go runbook is loaded yet. Load it after final readiness and the no-op rehearsal are available
        to review provider, evidence, launch, approval, and no-outbound gates in one place.
      </div>
    );
  }

  const statusClassName =
    runbook.ready_for_go_review && runbook.status === "go_review_ready"
      ? "border-emerald-200 bg-emerald-50 text-emerald-700"
      : "border-amber-200 bg-amber-50 text-amber-700";
  const blockingSections = runbook.sections.filter((section) => section.blocking).length;

  return (
    <div className="rounded-xl border border-rose-200 bg-rose-50 p-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <p className="font-semibold text-rose-950">Pre-live go/no-go runbook</p>
          <div className="mt-1 space-y-1 text-sm leading-6 text-rose-900">
            <p>Operator checklist only. Nothing is sent, submitted, called, signed, paid, or approved by this view.</p>
            <p>It reads durable readiness, provider, evidence, launch, buyer approval, and no-outbound records.</p>
          </div>
          <p className="mt-2 text-xs text-rose-900">
            Generated <LocalTimestamp value={runbook.generated_at} />
          </p>
        </div>
        <span className={`inline-flex shrink-0 rounded-full border px-3 py-1 text-xs font-semibold capitalize ${statusClassName}`}>
          {runbook.ready_for_go_review ? "Go-review ready" : formatStatus(runbook.status)}
        </span>
      </div>

      <div className="mt-4 grid gap-3 md:grid-cols-4">
        <Metric label="Read-only" value={runbook.read_only && runbook.non_executing ? "Yes" : "Review"} />
        <Metric label="Blocking sections" value={String(blockingSections)} />
        <Metric label="Live outbound" value={runbook.live_outbound_enabled ? "Review" : "Disabled"} />
        <Metric label="Outbound records" value={runbook.outbound_record_created ? "Review" : "None"} />
        <Metric label="Activation" value={runbook.activation_request_id ? `#${runbook.activation_request_id}` : "Not selected"} />
        <Metric label="Staged run" value={runbook.staged_run_id ? `#${runbook.staged_run_id}` : "Not staged"} />
        <Metric label="Provider call" value={runbook.external_provider_called ? "Review" : "None"} />
        <Metric
          label="Side effects"
          value={runbook.forbidden_side_effects_confirmed && !runbook.outreach_triggered ? "Zero changes" : "Review required"}
        />
      </div>

      <div className="mt-4 rounded-lg border border-white/70 bg-white p-3 text-sm leading-6 text-[var(--brand-slate)]">
        <p className="font-semibold text-[var(--brand-navy)]">Recommended next action</p>
        <p className="mt-1">{runbook.recommended_next_action}</p>
      </div>

      {runbook.blockers.length > 0 || runbook.warnings.length > 0 ? (
        <div className="mt-4 grid gap-3 md:grid-cols-2">
          <ListBlock title="Go/no-go blockers" items={runbook.blockers.length > 0 ? runbook.blockers : ["No blocking reasons recorded."]} />
          <ListBlock title="Warnings" items={runbook.warnings.length > 0 ? runbook.warnings : ["No warnings recorded."]} />
        </div>
      ) : null}

      <div className="mt-4 grid gap-3 xl:grid-cols-2">
        {runbook.sections.map((section) => (
          <div key={section.key} className="rounded-lg border border-white/70 bg-white p-3">
            <div className="flex items-start justify-between gap-3">
              <div>
                <p className="text-sm font-semibold text-[var(--brand-navy)]">{section.label}</p>
                <p className="mt-1 text-xs leading-5 text-[var(--brand-slate)]">{section.summary}</p>
              </div>
              <span className={statusBadgeClassName(section.status)}>
                {section.passed && section.status === "pass" ? "Pass" : formatStatus(section.status)}
              </span>
            </div>
            <div className="mt-3 space-y-2">
              {section.items.map((item) => (
                <div key={`${section.key}-${item.key}`} className="rounded-md border border-slate-200 bg-[#f8fafc] p-3">
                  <div className="flex items-start justify-between gap-3">
                    <p className="text-xs font-semibold text-[var(--brand-navy)]">{item.label}</p>
                    <span className={statusBadgeClassName(item.status)}>{formatStatus(item.status)}</span>
                  </div>
                  <p className="mt-2 text-xs leading-5 text-[var(--brand-slate)]">{item.summary}</p>
                  {item.blocking ? <p className="mt-2 text-xs font-semibold text-amber-700">Blocks go/no-go review.</p> : null}
                </div>
              ))}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

function PreLiveSnapshotPanel({
  snapshots,
  selectedSnapshot,
}: {
  snapshots: AutopilotPreLiveReleaseCandidateSnapshotRecord[];
  selectedSnapshot: AutopilotPreLiveReleaseCandidateSnapshotRecord | null;
}) {
  if (!selectedSnapshot && snapshots.length === 0) {
    return (
      <div className="rounded-xl border border-dashed border-[var(--border-soft)] bg-[#f8fafc] p-4 text-sm leading-6 text-[var(--brand-slate)]">
        No pre-live release candidate snapshot has been created in this session. Create one only after the runbook and
        no-op rehearsal reflect the state you want preserved for review.
      </div>
    );
  }

  const snapshot = selectedSnapshot ?? snapshots[0];
  const providerRegistry = asRecord(snapshot.provider_registry_json);
  const approvalEvidence = asRecord(snapshot.approval_evidence_summary_json);
  const ciEval = asRecord(snapshot.ci_eval_gate_summary_json);
  const statusClassName =
    snapshot.ready_for_go_review && snapshot.status === "go_review_ready"
      ? "border-emerald-200 bg-emerald-50 text-emerald-700"
      : "border-amber-200 bg-amber-50 text-amber-700";

  return (
    <div className="rounded-xl border border-sky-200 bg-sky-50 p-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <p className="font-semibold text-sky-950">Pre-live release candidate snapshot</p>
          <div className="mt-1 space-y-1 text-sm leading-6 text-sky-900">
            <p>Immutable operator evidence. It freezes the runbook verdict, provider state, evaluation gates, and no-outbound proof.</p>
            <p>No provider is approved, no dealer is contacted, and no outbound record is created by this snapshot.</p>
          </div>
          <p className="mt-2 text-xs text-sky-900">
            Created <LocalTimestamp value={snapshot.created_at} /> · {snapshot.snapshot_key}
          </p>
        </div>
        <span className={`inline-flex shrink-0 rounded-full border px-3 py-1 text-xs font-semibold capitalize ${statusClassName}`}>
          {snapshot.ready_for_go_review ? "RC captured" : formatStatus(snapshot.status)}
        </span>
      </div>

      <div className="mt-4 grid gap-3 md:grid-cols-4">
        <Metric label="Immutable" value={snapshot.immutable && snapshot.read_only ? "Yes" : "Review"} />
        <Metric label="Fingerprint" value={snapshot.fingerprint.slice(0, 12)} />
        <Metric label="Provider call" value={snapshot.external_provider_called ? "Review" : "None"} />
        <Metric label="Outbound records" value={snapshot.outbound_record_created ? "Review" : "None"} />
        <Metric label="Activation" value={snapshot.activation_request_id ? `#${snapshot.activation_request_id}` : "Not selected"} />
        <Metric label="Staged run" value={snapshot.staged_run_id ? `#${snapshot.staged_run_id}` : "Not staged"} />
        <Metric label="CI gates" value={String(ciEval.gate_count ?? "Recorded")} />
        <Metric label="Evidence records" value={String(approvalEvidence.record_count ?? 0)} />
      </div>

      <div className="mt-4 grid gap-3 md:grid-cols-2">
        <ListBlock
          title="Frozen safety proof"
          items={[
            snapshot.live_outbound_enabled ? "Live outbound requires review." : "Live outbound disabled.",
            snapshot.outreach_triggered ? "Outreach state requires review." : "No outreach triggered.",
            snapshot.forbidden_side_effects_confirmed ? "Forbidden side effects confirmed absent." : "Side-effect proof requires review.",
          ]}
        />
        <ListBlock
          title="Captured sources"
          items={[
            `Providers: ${Array.isArray(providerRegistry.registered_provider_names) ? providerRegistry.registered_provider_names.join(", ") : "recorded"}`,
            `Evidence accepted: ${String(approvalEvidence.accepted_count ?? 0)}`,
            `Runbook generated: ${snapshot.runbook_generated_at ? new Date(snapshot.runbook_generated_at).toLocaleString() : "not recorded"}`,
          ]}
        />
      </div>

      {snapshot.blockers.length > 0 || snapshot.warnings.length > 0 ? (
        <div className="mt-4 grid gap-3 md:grid-cols-2">
          <ListBlock title="Snapshot blockers" items={snapshot.blockers.length > 0 ? snapshot.blockers : ["No blockers captured."]} />
          <ListBlock title="Snapshot warnings" items={snapshot.warnings.length > 0 ? snapshot.warnings : ["No warnings captured."]} />
        </div>
      ) : null}

      {snapshots.length > 1 ? (
        <p className="mt-4 text-xs text-sky-900">
          {snapshots.length} snapshots are available for this selected context. The newest snapshot is shown.
        </p>
      ) : null}
    </div>
  );
}

function PreLiveSnapshotDriftPanel({ drift }: { drift: AutopilotPreLiveReleaseCandidateSnapshotDriftRecord | null }) {
  if (!drift) {
    return (
      <div className="rounded-xl border border-dashed border-[var(--border-soft)] bg-white p-4 text-sm leading-6 text-[var(--brand-slate)]">
        No release-candidate drift check has been run in this session. Check drift before relying on a saved snapshot for provider review.
      </div>
    );
  }

  const statusClassName =
    drift.status === "unchanged"
      ? "border-emerald-200 bg-emerald-50 text-emerald-700"
      : drift.status === "blocked"
        ? "border-rose-200 bg-rose-50 text-rose-700"
        : "border-amber-200 bg-amber-50 text-amber-700";
  const changedItems = drift.items.filter((item) => item.changed);

  return (
    <div className="rounded-xl border border-amber-200 bg-amber-50 p-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <p className="font-semibold text-amber-950">Release-candidate snapshot drift</p>
          <div className="mt-1 space-y-1 text-sm leading-6 text-amber-900">
            <p>{drift.recommended_next_action}</p>
            <p>This check is read-only. It does not approve providers, contact dealers, or create outbound records.</p>
          </div>
        </div>
        <span className={`inline-flex shrink-0 rounded-full border px-3 py-1 text-xs font-semibold capitalize ${statusClassName}`}>
          {formatStatus(drift.status)}
        </span>
      </div>

      <div className="mt-4 grid gap-3 md:grid-cols-4">
        <Metric label="State match" value={drift.state_fingerprint_match ? "Yes" : "Review"} />
        <Metric label="Snapshot" value={drift.snapshot_key ?? "Missing"} />
        <Metric label="Snapshot state" value={drift.snapshot_state_fingerprint?.slice(0, 12) ?? "Missing"} />
        <Metric label="Current state" value={drift.current_state_fingerprint?.slice(0, 12) ?? "Missing"} />
        <Metric label="Provider call" value={drift.external_provider_called ? "Review" : "None"} />
        <Metric label="Outbound records" value={drift.outbound_record_created ? "Review" : "None"} />
        <Metric label="Changed checks" value={String(changedItems.length)} />
        <Metric label="Current run" value={drift.staged_run_id ? `#${drift.staged_run_id}` : "Not staged"} />
      </div>

      <div className="mt-4 overflow-hidden rounded-lg border border-amber-200 bg-white">
        <div className="grid grid-cols-1 gap-2 border-b border-amber-100 px-3 py-2 text-xs font-semibold uppercase tracking-wide text-amber-900 md:grid-cols-[1.1fr_0.8fr_2fr] md:gap-3">
          <span>Check</span>
          <span>Status</span>
          <span>Summary</span>
        </div>
        {drift.items.map((item) => (
          <div key={item.key} className="grid grid-cols-1 gap-2 border-b border-amber-100 px-3 py-3 text-sm last:border-b-0 md:grid-cols-[1.1fr_0.8fr_2fr] md:gap-3">
            <span className="font-medium text-slate-950">{item.label}</span>
            <span className="capitalize text-slate-700">{formatStatus(item.status)}</span>
            <span className="text-slate-700">{item.summary}</span>
          </div>
        ))}
      </div>

      {changedItems.length > 0 ? (
        <div className="mt-4 grid gap-3 md:grid-cols-2">
          {changedItems.slice(0, 4).map((item) => (
            <div key={`${item.key}-detail`} className="rounded-lg border border-amber-200 bg-white p-3 text-sm leading-6">
              <p className="font-semibold text-slate-950">{item.label}</p>
              <p className="text-slate-700">{item.summary}</p>
              <p className="mt-2 text-xs text-slate-500">Snapshot: {summarizeDriftValue(item.snapshot_value)}</p>
              <p className="text-xs text-slate-500">Current: {summarizeDriftValue(item.current_value)}</p>
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
}

function summarizeDriftValue(value: unknown): string {
  if (value === null || value === undefined) {
    return "Not recorded";
  }
  if (typeof value === "string" || typeof value === "number" || typeof value === "boolean") {
    return String(value);
  }
  try {
    const text = JSON.stringify(value);
    return text.length > 140 ? `${text.slice(0, 137)}...` : text;
  } catch {
    return "Recorded";
  }
}

function ExecutionReadinessPanel({ readiness }: { readiness: AutopilotExecutionReadinessRecord | null }) {
  if (!readiness) {
    return (
      <div className="rounded-xl border border-dashed border-[var(--border-soft)] bg-[#f8fafc] p-4 text-sm leading-6 text-[var(--brand-slate)]">
        No execution readiness check is loaded yet. Refresh readiness after the draft, buyer authorization, final
        preflight, and staged review record are in place.
      </div>
    );
  }

  const statusClassName =
    readiness.ready || readiness.status === "ready_for_future_execution_review"
      ? "border-emerald-200 bg-emerald-50 text-emerald-700"
      : readiness.status === "blocked" || readiness.status === "expired" || readiness.status === "cancelled"
        ? "border-amber-200 bg-amber-50 text-amber-700"
        : "border-[var(--border-soft)] bg-[#f8fafc] text-[var(--brand-slate)]";

  return (
    <div className="rounded-xl border border-violet-200 bg-violet-50 p-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <p className="font-semibold text-violet-950">Execution readiness review</p>
          <p className="mt-1 text-sm leading-6 text-violet-900">
            Review gate only. No dealer contact, message, webform, SMS, call, live chat, or contact discovery is
            performed by this check.
          </p>
          <p className="mt-2 text-xs text-violet-900">
            Generated <LocalTimestamp value={readiness.generated_at} />
          </p>
        </div>
        <span className={`inline-flex shrink-0 rounded-full border px-3 py-1 text-xs font-semibold capitalize ${statusClassName}`}>
          {formatStatus(readiness.status)}
        </span>
      </div>

      <div className="mt-4 grid gap-3 md:grid-cols-4">
        <Metric label="Ready" value={readiness.ready ? "Yes" : "Not yet"} />
        <Metric label="Activation" value={`#${readiness.activation_request_id}`} />
        <Metric label="Staged run" value={readiness.staged_run_id ? `#${readiness.staged_run_id}` : "Not staged"} />
        <Metric label="Side effects" value={readiness.forbidden_side_effects_confirmed ? "Zero changes" : "Review required"} />
      </div>

      <div className="mt-4 rounded-lg border border-white/70 bg-white p-3 text-sm leading-6 text-[var(--brand-slate)]">
        <p className="font-semibold text-[var(--brand-navy)]">Recommended next action</p>
        <p className="mt-1">{readiness.recommended_next_action}</p>
      </div>

      {readiness.blocking_reasons.length > 0 || readiness.warnings.length > 0 ? (
        <div className="mt-4 grid gap-3 md:grid-cols-2">
          <ListBlock
            title="Blockers"
            items={readiness.blocking_reasons.length > 0 ? readiness.blocking_reasons : ["No blocking reasons recorded."]}
          />
          <ListBlock title="Warnings" items={readiness.warnings.length > 0 ? readiness.warnings : ["No warnings recorded."]} />
        </div>
      ) : null}

      <div className="mt-4 rounded-lg border border-white/70 bg-white p-3">
        <p className="text-sm font-semibold text-[var(--brand-navy)]">Readiness checklist</p>
        <div className="mt-3 grid gap-2 md:grid-cols-2">
          {readiness.checklist.map((item) => (
            <div key={item.key} className="rounded-lg border border-[var(--border-soft)] bg-[#f8fafc] p-3">
              <div className="flex items-start justify-between gap-3">
                <p className="text-sm font-semibold text-[var(--brand-navy)]">{item.label}</p>
                <span className={statusBadgeClassName(item.status)}>{formatStatus(item.status)}</span>
              </div>
              <p className="mt-2 text-xs leading-5 text-[var(--brand-slate)]">{item.summary}</p>
              {item.blocking ? <p className="mt-2 text-xs font-semibold text-amber-700">Required before review.</p> : null}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

function FinalOutreachReadinessPanel({ readiness }: { readiness: AutopilotFinalOutreachReadinessRecord | null }) {
  if (!readiness) {
    return (
      <div className="rounded-xl border border-dashed border-[var(--border-soft)] bg-[#f8fafc] p-4 text-sm leading-6 text-[var(--brand-slate)]">
        No final outreach readiness check is loaded yet. Refresh final readiness after the staged run, buyer
        authorization, dealer-target review, and message-preview review are in place.
      </div>
    );
  }

  const summary = readiness.summary ?? {};
  const statusClassName =
    readiness.ready || readiness.status === "ready_for_future_execution_review"
      ? "border-emerald-200 bg-emerald-50 text-emerald-700"
      : readiness.status === "blocked" || readiness.status === "expired" || readiness.status === "cancelled"
        ? "border-amber-200 bg-amber-50 text-amber-700"
        : "border-[var(--border-soft)] bg-[#f8fafc] text-[var(--brand-slate)]";

  return (
    <div className="rounded-xl border border-indigo-200 bg-indigo-50 p-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <p className="font-semibold text-indigo-950">Final outreach readiness</p>
          <div className="mt-1 space-y-1 text-sm leading-6 text-indigo-900">
            <p>Final readiness gate only — no outbound action performed.</p>
            <p>This does not contact dealers.</p>
            <p>
              This does not send email, submit webforms, send SMS, place calls, start live chat, start contact
              discovery, bootstrap conversations, or create messages.
            </p>
          </div>
          <p className="mt-2 text-xs text-indigo-900">
            Generated <LocalTimestamp value={readiness.generated_at} />
          </p>
        </div>
        <span className={`inline-flex shrink-0 rounded-full border px-3 py-1 text-xs font-semibold capitalize ${statusClassName}`}>
          {formatStatus(readiness.status)}
        </span>
      </div>

      <div className="mt-4 grid gap-3 md:grid-cols-3 xl:grid-cols-5">
        <Metric label="Final readiness" value={readiness.ready ? "Ready for future review" : formatStatus(readiness.status)} />
        <Metric label="Activation" value={formatStatus(summaryValue(summary, "activation_status"))} />
        <Metric label="Authorization" value={formatStatus(summaryValue(summary, "buyer_outreach_authorization_status"))} />
        <Metric label="Final preflight" value={formatStatus(summaryValue(summary, "final_preflight_status"))} />
        <Metric label="Launch eligibility" value={formatStatus(summaryValue(summary, "launch_eligibility_status"))} />
        <Metric label="Dealer target set" value={formatStatus(summaryValue(summary, "dealer_target_set_status"))} />
        <Metric label="Target-set review" value={formatStatus(summaryValue(summary, "buyer_target_set_review_status"))} />
        <Metric label="Envelope set" value={formatStatus(summaryValue(summary, "target_envelope_set_status"))} />
        <Metric label="Envelope review" value={formatStatus(summaryValue(summary, "buyer_target_envelope_review_status"))} />
        <Metric label="No-outbound proof" value={readiness.forbidden_side_effects_confirmed ? "Zero changes" : "Review required"} />
      </div>

      <div className="mt-4 rounded-lg border border-white/70 bg-white p-3 text-sm leading-6 text-[var(--brand-slate)]">
        <p className="font-semibold text-[var(--brand-navy)]">Recommended next action</p>
        <p className="mt-1">{readiness.recommended_next_action}</p>
      </div>

      {readiness.blocking_reasons.length > 0 || readiness.warnings.length > 0 ? (
        <div className="mt-4 grid gap-3 md:grid-cols-2">
          <ListBlock
            title="Blockers"
            items={readiness.blocking_reasons.length > 0 ? readiness.blocking_reasons : ["No blocking reasons recorded."]}
          />
          <ListBlock title="Warnings" items={readiness.warnings.length > 0 ? readiness.warnings : ["No warnings recorded."]} />
        </div>
      ) : null}

      <div className="mt-4 rounded-lg border border-white/70 bg-white p-3">
        <p className="text-sm font-semibold text-[var(--brand-navy)]">Final readiness checklist</p>
        <div className="mt-3 grid gap-2 md:grid-cols-2">
          {readiness.checklist.map((item) => (
            <div key={item.key} className="rounded-lg border border-[var(--border-soft)] bg-[#f8fafc] p-3">
              <div className="flex items-start justify-between gap-3">
                <p className="text-sm font-semibold text-[var(--brand-navy)]">{item.label}</p>
                <span className={statusBadgeClassName(item.status)}>{formatStatus(item.status)}</span>
              </div>
              <p className="mt-2 text-xs leading-5 text-[var(--brand-slate)]">{item.summary}</p>
              {item.blocking ? <p className="mt-2 text-xs font-semibold text-amber-700">Required before final review.</p> : null}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

function LiveExecutionGatePanel({ gate }: { gate: AutopilotLiveExecutionGateRecord | null }) {
  if (!gate) {
    return (
      <div className="rounded-xl border border-dashed border-[var(--border-soft)] bg-[#f8fafc] p-4 text-sm leading-6 text-[var(--brand-slate)]">
        No live execution gate check has been recorded yet. Check it after final readiness and buyer reviews; the gate
        blocks unpaid or unsafe runs and does not call providers.
      </div>
    );
  }

  const statusClassName = gate.ready
    ? "border-emerald-200 bg-emerald-50 text-emerald-700"
    : "border-amber-200 bg-amber-50 text-amber-700";

  return (
    <div className="rounded-xl border border-rose-200 bg-rose-50 p-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <p className="font-semibold text-rose-950">Live execution gate</p>
          <div className="mt-1 space-y-1 text-sm leading-6 text-rose-900">
            <p>Blocks live Autopilot until Stripe activation, buyer scope approvals, allowlists, provider flags, and final readiness all pass.</p>
            <p>No provider was called and no outbound record was created by this check.</p>
          </div>
        </div>
        <span className={`inline-flex shrink-0 rounded-full border px-3 py-1 text-xs font-semibold capitalize ${statusClassName}`}>
          {formatStatus(gate.status)}
        </span>
      </div>

      <div className="mt-4 grid gap-3 md:grid-cols-4">
        <Metric label="Payment" value={gate.payment_gate.label} />
        <Metric label="Channels" value={gate.requested_channels.length > 0 ? gate.requested_channels.map(formatStatus).join(", ") : "None"} />
        <Metric label="Kill switch" value={gate.global_kill_switch ? "On" : "Off"} />
        <Metric label="Provider call" value={gate.external_provider_called ? "Review" : "No"} />
      </div>

      <div className="mt-4 rounded-lg border border-white/70 bg-white p-3 text-sm leading-6 text-[var(--brand-slate)]">
        <p className="font-semibold text-[var(--brand-navy)]">Recommended next action</p>
        <p className="mt-1">{gate.recommended_next_action}</p>
      </div>

      <div className="mt-4 grid gap-3 md:grid-cols-2">
        <ListBlock
          title="Blockers"
          items={gate.blocking_reasons.length > 0 ? gate.blocking_reasons : ["No blocking reasons recorded."]}
        />
        <ListBlock title="Warnings" items={gate.warnings.length > 0 ? gate.warnings : ["No warnings recorded."]} />
      </div>
    </div>
  );
}

function NoopExecutionReportPanel({
  report,
  finalReadiness,
}: {
  report: AutopilotNoopExecutionReportRecord | null;
  finalReadiness: AutopilotFinalOutreachReadinessRecord | null;
}) {
  if (!report) {
    return (
      <div className="rounded-xl border border-dashed border-[var(--border-soft)] bg-[#f8fafc] p-4 text-sm leading-6 text-[var(--brand-slate)]">
        No no-op execution rehearsal has been recorded yet. Refresh final outreach readiness first; rehearsal is enabled
        only when the staged run is ready for future execution review. No dealer will be contacted.
        {finalReadiness?.ready !== true ? " Final readiness is not ready yet." : ""}
      </div>
    );
  }

  const sideEffects = asRecord(report.side_effect_counts_json);
  const sideEffectDelta = asRecord(sideEffects.delta);
  const deltaEntries = Object.entries(sideEffectDelta);
  const statusClassName =
    report.status === "completed"
      ? "border-emerald-200 bg-emerald-50 text-emerald-700"
      : report.status === "missing_context"
        ? "border-amber-200 bg-amber-50 text-amber-700"
        : "border-rose-200 bg-rose-50 text-rose-700";

  return (
    <div className="rounded-xl border border-lime-200 bg-lime-50 p-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <p className="font-semibold text-lime-950">No-op execution rehearsal</p>
          <div className="mt-1 space-y-1 text-sm leading-6 text-lime-900">
            <p>No-op rehearsal only — no dealer contacted.</p>
            <p>No email sent.</p>
            <p>No webform submitted.</p>
            <p>No SMS sent.</p>
            <p>No voice call placed.</p>
            <p>No live chat started.</p>
            <p>No contact discovery started.</p>
            <p>No live conversation or outbound message created.</p>
          </div>
          {report.created_at ? (
            <p className="mt-2 text-xs text-lime-900">
              Recorded <LocalTimestamp value={report.created_at} /> · adapter {report.adapter_name}
            </p>
          ) : null}
        </div>
        <span className={`inline-flex shrink-0 rounded-full border px-3 py-1 text-xs font-semibold capitalize ${statusClassName}`}>
          {formatStatus(report.status)}
        </span>
      </div>

      <div className="mt-4 grid gap-3 md:grid-cols-6">
        <Metric label="Targets" value={String(report.target_count)} />
        <Metric label="Ready" value={String(report.simulated_success_count)} />
        <Metric label="Blocked" value={String(report.simulated_blocked_count)} />
        <Metric label="Needs context" value={String(report.simulated_missing_context_count)} />
        <Metric label="Adapter" value={report.adapter_name} />
        <Metric label="No-outbound proof" value={report.forbidden_side_effects_confirmed ? "Zero changes" : "Review"} />
      </div>

      <div className="mt-4 overflow-x-auto rounded-lg border border-lime-200 bg-white">
        <table className="min-w-full divide-y divide-[var(--border-soft)] text-sm">
          <thead className="bg-[#f8fafc] text-left text-xs uppercase tracking-[0.12em] text-[var(--brand-slate)]">
            <tr>
              <th className="px-3 py-2">Dealer</th>
              <th className="px-3 py-2">Channel</th>
              <th className="px-3 py-2">Simulated result</th>
              <th className="px-3 py-2">Policy</th>
              <th className="px-3 py-2">Launch</th>
              <th className="px-3 py-2">Template</th>
              <th className="px-3 py-2">No-outbound proof</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[var(--border-soft)]">
            {report.items.map((item) => {
              const policy = asRecord(item.policy_decision_json);
              const provider = asRecord(item.simulated_provider_result_json);
              return (
                <tr key={item.id}>
                  <td className="px-3 py-3">
                    <p className="font-semibold text-[var(--brand-navy)]">{item.dealer_name}</p>
                    <p className="text-xs text-[var(--brand-slate)]">Envelope #{item.target_envelope_id}</p>
                  </td>
                  <td className="px-3 py-3 text-[var(--brand-slate)]">{formatStatus(item.channel)}</td>
                  <td className="px-3 py-3">
                    <span className={statusBadgeClassName(item.status)}>{formatStatus(item.status)}</span>
                    {item.blocking_reasons_json.length > 0 ? (
                      <p className="mt-2 max-w-[18rem] text-xs leading-5 text-amber-800">{item.blocking_reasons_json[0]}</p>
                    ) : null}
                  </td>
                  <td className="px-3 py-3 text-xs leading-5 text-[var(--brand-slate)]">
                    <p className={policy.allowed === true ? "font-semibold text-emerald-700" : "font-semibold text-amber-700"}>
                      {policy.allowed === true ? "Allowed" : "Blocked"}
                    </p>
                    <p>{String(policy.severity ?? "not checked")}</p>
                  </td>
                  <td className="px-3 py-3 text-[var(--brand-slate)]">{formatStatus(item.launch_eligibility_status ?? "unknown")}</td>
                  <td className="px-3 py-3 text-xs leading-5 text-[var(--brand-slate)]">
                    <p>{item.template_id || "Missing template"}</p>
                    <p>{item.template_version || "Missing version"}</p>
                    <p className="break-all">{item.draft_fingerprint || "Missing fingerprint"}</p>
                  </td>
                  <td className="px-3 py-3 text-xs leading-5 text-[var(--brand-slate)]">
                    <p>Provider called: {provider.external_provider_called === true ? "review" : "no"}</p>
                    <p>Outbound record: {provider.outbound_record_created === true ? "review" : "no"}</p>
                    <p>Would prepare: {formatStatus(String(provider.would_prepare_channel ?? "draft review"))}</p>
                  </td>
                </tr>
              );
            })}
            {report.items.length === 0 ? (
              <tr>
                <td colSpan={7} className="px-3 py-5 text-center text-[var(--brand-slate)]">
                  No target envelopes were available for no-op rehearsal.
                </td>
              </tr>
            ) : null}
          </tbody>
        </table>
      </div>

      <div className="mt-4 rounded-lg border border-emerald-200 bg-white p-3 text-sm text-emerald-800">
        Side-effect proof: {sideEffects.all_zero === true ? "all tracked outbound deltas are zero" : "operator review required"}.
        {deltaEntries.length > 0 ? (
          <div className="mt-2 grid gap-1 sm:grid-cols-2">
            {deltaEntries.map(([name, value]) => (
              <span key={name}>
                {formatStatus(name)}: {String(value)}
              </span>
            ))}
          </div>
        ) : null}
      </div>
    </div>
  );
}

function DealerTargetSetPanel({ targetSet }: { targetSet: AutopilotDealerTargetSetRecord | null }) {
  if (!targetSet) {
    return (
      <div className="rounded-xl border border-dashed border-[var(--border-soft)] bg-[#f8fafc] p-4 text-sm leading-6 text-[var(--brand-slate)]">
        No dealer target set is built yet. Build it after execution readiness passes. The snapshot uses existing dealer,
        contact, route, quote, and launch-policy evidence only; it does not start outreach or contact discovery.
      </div>
    );
  }

  const sideEffects = asRecord(targetSet.side_effect_counts_json);
  const sideEffectDelta = asRecord(sideEffects.delta);
  const deltaEntries = Object.entries(sideEffectDelta);
  const statusClassName =
    targetSet.status === "ready"
      ? "border-emerald-200 bg-emerald-50 text-emerald-700"
      : targetSet.status === "missing_context"
        ? "border-amber-200 bg-amber-50 text-amber-700"
        : "border-rose-200 bg-rose-50 text-rose-700";

  return (
    <div className="rounded-xl border border-sky-200 bg-sky-50 p-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <p className="font-semibold text-sky-950">Dealer target set snapshot</p>
          <p className="mt-1 text-sm leading-6 text-sky-900">
            Review-only target list. It stores which dealers are included, blocked, or missing context without creating
            conversations, messages, webforms, SMS, calls, live chat, delivery events, or contact-discovery attempts.
          </p>
          {targetSet.created_at ? (
            <p className="mt-2 text-xs text-sky-900">
              Built <LocalTimestamp value={targetSet.created_at} /> · {targetSet.strategy_version}
            </p>
          ) : null}
        </div>
        <span className={`inline-flex shrink-0 rounded-full border px-3 py-1 text-xs font-semibold capitalize ${statusClassName}`}>
          {formatStatus(targetSet.status)}
        </span>
      </div>

      <div className="mt-4 grid gap-3 md:grid-cols-5">
        <Metric label="Targets" value={String(targetSet.target_count)} />
        <Metric label="Included" value={String(targetSet.included_target_count)} />
        <Metric label="Blocked" value={String(targetSet.blocked_target_count)} />
        <Metric label="Needs context" value={String(targetSet.missing_context_target_count)} />
        <Metric label="Side effects" value={targetSet.forbidden_side_effects_confirmed ? "Zero changes" : "Review"} />
      </div>
      <div className="mt-3 grid gap-3 md:grid-cols-3">
        <Metric label="Buyer review" value={formatStatus(targetSet.buyer_review_status)} />
        <Metric label="Approval gate" value={targetSet.approval_gate_id ? `#${targetSet.approval_gate_id}` : "Not requested"} />
        <Metric label="Gate status" value={targetSet.approval_gate_status ? formatStatus(targetSet.approval_gate_status) : "None"} />
      </div>

      <div className="mt-4 rounded-lg border border-sky-200 bg-white p-3 text-sm leading-6 text-sky-950">
        Target set only - no outbound action performed. Requesting buyer review does not contact dealers, send email,
        submit webforms, send SMS, place calls, start live chat, start contact discovery, create conversations, or
        create outbound messages.
      </div>

      <div className="mt-4 overflow-x-auto rounded-lg border border-sky-200 bg-white">
        <table className="min-w-full divide-y divide-[var(--border-soft)] text-sm">
          <thead className="bg-[#f8fafc] text-left text-xs uppercase tracking-[0.12em] text-[var(--brand-slate)]">
            <tr>
              <th className="px-3 py-2">Order</th>
              <th className="px-3 py-2">Dealer</th>
              <th className="px-3 py-2">Channel</th>
              <th className="px-3 py-2">Target status</th>
              <th className="px-3 py-2">Launch</th>
              <th className="px-3 py-2">Evidence</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[var(--border-soft)]">
            {targetSet.targets.map((target) => {
              const contactEvidence = asRecord(target.contact_evidence_summary_json);
              return (
                <tr key={target.id}>
                  <td className="px-3 py-3 font-semibold text-[var(--brand-navy)]">#{target.recommended_order}</td>
                  <td className="px-3 py-3">
                    <p className="font-semibold text-[var(--brand-navy)]">{target.dealer_name}</p>
                    <p className="text-xs text-[var(--brand-slate)]">Dealer #{target.dealer_id ?? "n/a"}</p>
                  </td>
                  <td className="px-3 py-3 text-[var(--brand-slate)]">{formatStatus(target.channel)}</td>
                  <td className="px-3 py-3">
                    <span className={statusBadgeClassName(target.status)}>{formatStatus(target.status)}</span>
                  </td>
                  <td className="px-3 py-3 text-[var(--brand-slate)]">{formatStatus(target.launch_eligibility_status ?? "unknown")}</td>
                  <td className="px-3 py-3 text-xs leading-5 text-[var(--brand-slate)]">
                    <p>Email present: {contactEvidence.dealer_record_email_present === true || contactEvidence.active_email_contact_point_present === true ? "yes" : "no"}</p>
                    <p>Route evidence: {contactEvidence.route_strategy_present === true ? "yes" : "no"}</p>
                    <p>Raw contact values: {contactEvidence.raw_contact_value_included === true ? "review" : "not shown"}</p>
                  </td>
                </tr>
              );
            })}
            {targetSet.targets.length === 0 ? (
              <tr>
                <td colSpan={6} className="px-3 py-5 text-center text-[var(--brand-slate)]">
                  No eligible dealer targets were found in existing context. Contact discovery was not started.
                </td>
              </tr>
            ) : null}
          </tbody>
        </table>
      </div>

      {targetSet.targets.some((target) => target.blocking_reasons_json.length > 0 || target.warnings_json.length > 0) ? (
        <div className="mt-4 grid gap-3 md:grid-cols-2">
          <ListBlock
            title="Blocked reasons"
            items={
              targetSet.targets.flatMap((target) => target.blocking_reasons_json.map((reason) => `${target.dealer_name}: ${reason}`)).length > 0
                ? targetSet.targets.flatMap((target) => target.blocking_reasons_json.map((reason) => `${target.dealer_name}: ${reason}`))
                : ["No blocking reasons recorded."]
            }
          />
          <ListBlock
            title="Warnings"
            items={
              targetSet.targets.flatMap((target) => target.warnings_json.map((warning) => `${target.dealer_name}: ${warning}`)).length > 0
                ? targetSet.targets.flatMap((target) => target.warnings_json.map((warning) => `${target.dealer_name}: ${warning}`))
                : ["No warnings recorded."]
            }
          />
        </div>
      ) : null}

      <div className="mt-4 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">
        No-outbound proof:{" "}
        {sideEffects.all_zero === true ? "all tracked outbound deltas are zero" : "operator review required"}.
        {deltaEntries.length > 0 ? (
          <div className="mt-2 grid gap-1 sm:grid-cols-2">
            {deltaEntries.map(([name, value]) => (
              <span key={name}>
                {formatStatus(name)}: {String(value)}
              </span>
            ))}
          </div>
        ) : null}
      </div>
    </div>
  );
}

function TargetEnvelopeSetPanel({
  envelopeSet,
  targetSet,
}: {
  envelopeSet: AutopilotTargetEnvelopeSetRecord | null;
  targetSet: AutopilotDealerTargetSetRecord | null;
}) {
  if (!envelopeSet) {
    return (
      <div className="rounded-xl border border-dashed border-[var(--border-soft)] bg-[#f8fafc] p-4 text-sm leading-6 text-[var(--brand-slate)]">
        No target envelope previews are prepared yet. Prepare them only after the buyer approves the dealer target set.
        This creates review records only: no conversations, messages, emails, webforms, SMS, calls, chat, contact
        discovery, delivery events, or dealer outreach.
        {targetSet?.buyer_review_status !== "approved" ? " Buyer target-set approval is required first." : ""}
      </div>
    );
  }

  const sideEffects = asRecord(envelopeSet.side_effect_counts_json);
  const sideEffectDelta = asRecord(sideEffects.delta);
  const deltaEntries = Object.entries(sideEffectDelta);
  const statusClassName =
    envelopeSet.status === "prepared"
      ? "border-emerald-200 bg-emerald-50 text-emerald-700"
      : envelopeSet.status === "missing_context"
        ? "border-amber-200 bg-amber-50 text-amber-700"
        : "border-rose-200 bg-rose-50 text-rose-700";

  return (
    <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <p className="font-semibold text-emerald-950">Per-target outreach envelope previews</p>
          <p className="mt-1 text-sm leading-6 text-emerald-900">
            Pre-execution previews only. Each included target gets a policy-checked draft envelope with template
            metadata, launch eligibility, and no-outbound proof. Nothing is sent or delivered.
          </p>
          {envelopeSet.created_at ? (
            <p className="mt-2 text-xs text-emerald-900">
              Prepared <LocalTimestamp value={envelopeSet.created_at} /> · target set #{envelopeSet.target_set_id}
            </p>
          ) : null}
        </div>
        <span className={`inline-flex shrink-0 rounded-full border px-3 py-1 text-xs font-semibold capitalize ${statusClassName}`}>
          {formatStatus(envelopeSet.status)}
        </span>
      </div>

      <div className="mt-4 grid gap-3 md:grid-cols-6">
        <Metric label="Envelopes" value={String(envelopeSet.envelope_count)} />
        <Metric label="Prepared" value={String(envelopeSet.prepared_count)} />
        <Metric label="Blocked" value={String(envelopeSet.blocked_count)} />
        <Metric label="Needs context" value={String(envelopeSet.missing_context_count)} />
        <Metric label="Side effects" value={envelopeSet.forbidden_side_effects_confirmed ? "Zero changes" : "Review"} />
        <Metric label="Buyer review" value={formatStatus(envelopeSet.buyer_review_status)} />
      </div>

      <div className="mt-4 rounded-lg border border-emerald-200 bg-white p-3 text-sm leading-6 text-emerald-950">
        Envelope preview only - no dealer outreach performed. These rows do not bootstrap conversations, create Message
        records, send email, submit webforms, send SMS, place calls, start live chat, start contact discovery, or create
        delivery/channel records.
        <p className="mt-2">
          Review gate: {envelopeSet.approval_gate_id ? `#${envelopeSet.approval_gate_id}` : "not requested"} · status:{" "}
          {formatStatus(envelopeSet.approval_gate_status ?? envelopeSet.buyer_review_status)}
        </p>
      </div>

      <div className="mt-4 overflow-x-auto rounded-lg border border-emerald-200 bg-white">
        <table className="min-w-full divide-y divide-[var(--border-soft)] text-sm">
          <thead className="bg-[#f8fafc] text-left text-xs uppercase tracking-[0.12em] text-[var(--brand-slate)]">
            <tr>
              <th className="px-3 py-2">Dealer</th>
              <th className="px-3 py-2">Channel</th>
              <th className="px-3 py-2">Envelope</th>
              <th className="px-3 py-2">Policy</th>
              <th className="px-3 py-2">Launch</th>
              <th className="px-3 py-2">Template</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[var(--border-soft)]">
            {envelopeSet.envelopes.map((envelope) => {
              const policy = asRecord(envelope.policy_decision_json);
              return (
                <tr key={envelope.id}>
                  <td className="px-3 py-3">
                    <p className="font-semibold text-[var(--brand-navy)]">{envelope.dealer_name}</p>
                    <p className="text-xs text-[var(--brand-slate)]">Target #{envelope.target_id}</p>
                  </td>
                  <td className="px-3 py-3 text-[var(--brand-slate)]">{formatStatus(envelope.channel)}</td>
                  <td className="px-3 py-3">
                    <span className={statusBadgeClassName(envelope.status)}>{formatStatus(envelope.status)}</span>
                    <p className="mt-2 max-w-[22rem] text-xs leading-5 text-[var(--brand-slate)]">
                      {envelope.subject_preview || "No subject preview."}
                    </p>
                  </td>
                  <td className="px-3 py-3 text-xs leading-5 text-[var(--brand-slate)]">
                    <p className={policy.allowed === true ? "font-semibold text-emerald-700" : "font-semibold text-amber-700"}>
                      {policy.allowed === true ? "Allowed preview" : "Blocked preview"}
                    </p>
                    <p>{String(policy.severity ?? "not checked")}</p>
                    <p>{String(policy.reason ?? "No reason recorded.")}</p>
                  </td>
                  <td className="px-3 py-3 text-[var(--brand-slate)]">{formatStatus(envelope.launch_eligibility_status ?? "unknown")}</td>
                  <td className="px-3 py-3 text-xs leading-5 text-[var(--brand-slate)]">
                    <p>{envelope.template_id || "Missing template"}</p>
                    <p>{envelope.template_version || "Missing version"}</p>
                    <p className="break-all">{envelope.draft_fingerprint || "Missing fingerprint"}</p>
                  </td>
                </tr>
              );
            })}
            {envelopeSet.envelopes.length === 0 ? (
              <tr>
                <td colSpan={6} className="px-3 py-5 text-center text-[var(--brand-slate)]">
                  No included or review-required target envelopes were prepared.
                </td>
              </tr>
            ) : null}
          </tbody>
        </table>
      </div>

      {envelopeSet.envelopes.some((envelope) => envelope.blocking_reasons_json.length > 0 || envelope.warnings_json.length > 0) ? (
        <div className="mt-4 grid gap-3 md:grid-cols-2">
          <ListBlock
            title="Blocked reasons"
            items={
              envelopeSet.envelopes.flatMap((envelope) => envelope.blocking_reasons_json.map((reason) => `${envelope.dealer_name}: ${reason}`)).length > 0
                ? envelopeSet.envelopes.flatMap((envelope) => envelope.blocking_reasons_json.map((reason) => `${envelope.dealer_name}: ${reason}`))
                : ["No blocking reasons recorded."]
            }
          />
          <ListBlock
            title="Warnings"
            items={
              envelopeSet.envelopes.flatMap((envelope) => envelope.warnings_json.map((warning) => `${envelope.dealer_name}: ${warning}`)).length > 0
                ? envelopeSet.envelopes.flatMap((envelope) => envelope.warnings_json.map((warning) => `${envelope.dealer_name}: ${warning}`))
                : ["No warnings recorded."]
            }
          />
        </div>
      ) : null}

      <div className="mt-4 rounded-lg border border-emerald-200 bg-white p-3 text-sm text-emerald-800">
        No-outbound proof:{" "}
        {sideEffects.all_zero === true ? "all tracked outbound deltas are zero" : "operator review required"}.
        {deltaEntries.length > 0 ? (
          <div className="mt-2 grid gap-1 sm:grid-cols-2">
            {deltaEntries.map(([name, value]) => (
              <span key={name}>
                {formatStatus(name)}: {String(value)}
              </span>
            ))}
          </div>
        ) : null}
      </div>
    </div>
  );
}

function EvidencePackPanel({ pack }: { pack: AutopilotEvidencePackRecord | null }) {
  if (!pack) {
    return (
      <div className="rounded-xl border border-dashed border-[var(--border-soft)] bg-[#f8fafc] p-4 text-sm leading-6 text-[var(--brand-slate)]">
        No evidence pack is loaded yet. Evidence packs are read-only review summaries; nothing is accepted, sent, submitted,
        called, texted, or delivered by viewing one.
      </div>
    );
  }

  const privacy = asRecord(pack.privacy_redaction_summary);
  const sideEffects = asRecord(pack.no_outbound_side_effect_summary);
  const currentCounts = asRecord(sideEffects.current_counts);
  const latestRecorded = asRecord(sideEffects.latest_recorded);
  const auditEvents = Array.isArray(asRecord(pack.audit_event_summary).events) ? (asRecord(pack.audit_event_summary).events as unknown[]) : [];
  const productEvents = Array.isArray(asRecord(pack.product_event_summary).events) ? (asRecord(pack.product_event_summary).events as unknown[]) : [];
  const sections = [
    ["Vehicle request", pack.vehicle_request_summary],
    ["Buyer summary", pack.buyer_summary_safe],
    ["Activation", pack.activation_summary],
    ["Readiness", pack.readiness_summary],
    ["Kickoff plan", pack.kickoff_plan_summary],
    ["Kickoff draft", pack.kickoff_draft_summary],
    ["Authorization", pack.authorization_summary],
    ["Final preflight", pack.final_preflight_summary],
    ["Staged run", pack.staged_run_summary],
    ["Launch eligibility", pack.launch_eligibility_summary],
  ] as const;

  return (
    <div className="rounded-xl border border-cyan-200 bg-cyan-50 p-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <p className="font-semibold text-cyan-950">Compliance evidence pack</p>
          <p className="mt-1 text-sm leading-6 text-cyan-900">
            Evidence pack only — no outbound action performed. This summarizes readiness, authorization, preflight,
            staging, eligibility, and no-outbound proof. Sensitive content is redacted.
          </p>
          <p className="mt-2 text-xs text-cyan-900">
            Generated <LocalTimestamp value={pack.generated_at} /> · {pack.evidence_pack_id}
          </p>
        </div>
        <span className="rounded-full bg-white px-3 py-1 text-xs font-semibold text-cyan-950">Read-only</span>
      </div>

      <div className="mt-4 grid gap-3 md:grid-cols-3">
        <Metric label="Activation" value={`#${pack.activation_request_id}`} />
        <Metric label="Staged run" value={pack.staged_run_id ? `#${pack.staged_run_id}` : "Not staged"} />
        <Metric label="No-outbound proof" value={sideEffects.no_live_outreach_performed === true ? "Confirmed" : "Review"} />
      </div>

      <div className="mt-4 grid gap-2 md:grid-cols-2">
        {sections.map(([title, rawSection]) => (
          <EvidenceSection key={title} title={title} section={rawSection} />
        ))}
      </div>

      <div className="mt-4 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">
        <p className="font-semibold">No-outbound side-effect summary</p>
        <div className="mt-2 grid gap-1 sm:grid-cols-2">
          {Object.entries(currentCounts).map(([name, value]) => (
            <span key={name}>
              {formatStatus(name)}: {String(value)}
            </span>
          ))}
          {Object.keys(currentCounts).length === 0 ? <span>No tracked counts were returned.</span> : null}
        </div>
        {Object.keys(latestRecorded).length > 0 ? (
          <p className="mt-2 text-xs text-emerald-800">
            Latest recorded proof source: {String(sideEffects.latest_recorded_source ?? "unknown")}.
          </p>
        ) : null}
      </div>

      <div className="mt-4 rounded-lg border border-cyan-200 bg-white p-3 text-sm text-cyan-950">
        <p className="font-semibold">Privacy redaction</p>
        <p className="mt-1 leading-6">
          Redacted fields: {String(privacy.sensitive_fields_redacted ?? 0)} · Redacted strings:{" "}
          {String(privacy.sensitive_strings_redacted ?? 0)} · Truncated values: {String(privacy.long_values_truncated ?? 0)}.
          Raw payloads and full contact details are excluded.
        </p>
      </div>

      <div className="mt-4 grid gap-3 md:grid-cols-2">
        <EvidenceEventList title="Audit timeline" events={auditEvents} nameKey="event_type" />
        <EvidenceEventList title="Product events" events={productEvents} nameKey="event_name" />
      </div>
    </div>
  );
}

function EvidenceSection({ title, section }: { title: string; section: Record<string, unknown> }) {
  const status = String(section.status ?? "unknown");
  const reason = String(section.reason ?? "");
  return (
    <div className="rounded-lg border border-cyan-200 bg-white p-3 text-sm">
      <div className="flex items-start justify-between gap-3">
        <p className="font-semibold text-[var(--brand-navy)]">{title}</p>
        <span className={statusBadgeClassName(status)}>{formatStatus(status)}</span>
      </div>
      <div className="mt-2 grid gap-1 text-[var(--brand-slate)]">
        {reason ? <span>{formatStatus(reason)}</span> : null}
        {section.id ? <span>ID: #{String(section.id)}</span> : null}
        {section.template_id ? <span>Template: {String(section.template_id)}</span> : null}
        {section.template_version ? <span>Version: {String(section.template_version)}</span> : null}
        {section.draft_fingerprint_short ? <span>Fingerprint: {String(section.draft_fingerprint_short)}</span> : null}
        {section.policy_alignment_status ? <span>Policy check: {formatStatus(String(section.policy_alignment_status))}</span> : null}
        {section.status && status !== "missing" ? <span>Available for review</span> : null}
        {section.outreach_triggered === false ? <span>No outreach triggered</span> : null}
        {section.forbidden_side_effects_confirmed === true ? <span>Forbidden side effects confirmed clear</span> : null}
      </div>
    </div>
  );
}

function EvidenceEventList({ title, events, nameKey }: { title: string; events: unknown[]; nameKey: string }) {
  return (
    <div className="rounded-lg border border-cyan-200 bg-white p-3 text-sm">
      <p className="font-semibold text-[var(--brand-navy)]">{title}</p>
      <div className="mt-2 space-y-2">
        {events.slice(0, 6).map((rawEvent, index) => {
          const event = asRecord(rawEvent);
          const name = String(event[nameKey] ?? "event");
          return (
            <div key={`${name}-${String(event.id ?? index)}`} className="rounded-lg border border-[var(--border-soft)] bg-[#f8fafc] px-3 py-2">
              <p className="font-semibold text-[var(--brand-navy)]">{formatStatus(name)}</p>
              <p className="mt-1 text-xs text-[var(--brand-slate)]">
                {event.created_at ? <LocalTimestamp value={String(event.created_at)} /> : "No timestamp"} ·{" "}
                {String(event.entity_type ?? "entity")} #{String(event.entity_id ?? "n/a")}
              </p>
            </div>
          );
        })}
        {events.length === 0 ? <p className="text-[var(--brand-slate)]">No events returned for this evidence pack.</p> : null}
      </div>
    </div>
  );
}

function LaunchEligibilityRulesPanel({ rules }: { rules: AutopilotLaunchEligibilityRuleRecord[] }) {
  return (
    <div className="rounded-xl border border-[var(--border-soft)] bg-white p-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <p className="font-semibold text-[var(--brand-navy)]">Launch eligibility matrix</p>
          <p className="mt-1 text-sm leading-6 text-[var(--brand-slate)]">
            Operator-only readiness rules for state, channel, and disclosure checks. This is an eligibility check only;
            no outbound action is performed.
          </p>
        </div>
        <span className="rounded-full bg-cyan-50 px-3 py-1 text-xs font-semibold text-cyan-900">
          {rules.length} active {rules.length === 1 ? "rule" : "rules"}
        </span>
      </div>
      <div className="mt-3 grid gap-2 md:grid-cols-2">
        {rules.map((rule) => (
          <div key={rule.id} className="rounded-lg border border-[var(--border-soft)] bg-[#f8fafc] p-3 text-sm">
            <div className="flex items-start justify-between gap-3">
              <p className="font-semibold text-[var(--brand-navy)]">
                {rule.state_code} · {formatStatus(rule.channel)}
              </p>
              <span className={statusBadgeClassName(rule.status)}>{formatStatus(rule.status)}</span>
            </div>
            <p className="mt-1 text-[var(--brand-slate)]">{rule.reason || "No reason recorded."}</p>
            <p className="mt-2 text-xs text-[var(--brand-slate)]">
              Disclosure {rule.disclosure_version || "not set"} · Source {rule.source || "unknown"}
            </p>
          </div>
        ))}
        {rules.length === 0 ? (
          <div className="rounded-lg border border-dashed border-[var(--border-soft)] bg-[#f8fafc] p-3 text-sm text-[var(--brand-slate)]">
            No active launch eligibility rules were returned. Unknown eligibility does not pass as eligible.
          </div>
        ) : null}
      </div>
    </div>
  );
}

function LaunchEligibilityDecisionPanel({ decision }: { decision: Record<string, unknown> }) {
  if (Object.keys(decision).length === 0) {
    return null;
  }
  const status = String(decision.status ?? "unknown");
  const allowed = decision.allowed === true;
  return (
    <div className="mt-3 rounded-lg border border-cyan-200 bg-cyan-50 p-3">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <p className="text-sm font-semibold text-cyan-950">Launch eligibility check only</p>
          <p className="mt-1 text-sm leading-6 text-cyan-900">
            {String(decision.operator_message ?? decision.reason ?? "Operator review is required before any future live execution.")}
          </p>
        </div>
        <span className={statusBadgeClassName(status)}>{allowed ? "Eligible for staged review" : formatStatus(status)}</span>
      </div>
      <div className="mt-3 grid gap-2 md:grid-cols-4">
        <Metric label="State" value={String(decision.state_code ?? "unknown")} />
        <Metric label="Channel" value={formatStatus(String(decision.channel ?? "unknown"))} />
        <Metric label="Disclosure" value={String(decision.disclosure_version ?? "missing")} />
        <Metric label="Matched rule" value={decision.matched_rule_id ? `#${String(decision.matched_rule_id)}` : "None"} />
      </div>
    </div>
  );
}

function OutreachRunPanel({
  run,
  canStage,
  canManage,
  canRevalidate,
  busy,
  cancelReason,
  onCancelReasonChange,
  onCancel,
  onExpire,
  onRevalidate,
}: {
  run: AutopilotOutreachRunRecord | null;
  canStage: boolean;
  canManage: boolean;
  canRevalidate: boolean;
  busy: BusyState;
  cancelReason: string;
  onCancelReasonChange: (value: string) => void;
  onCancel: () => void;
  onExpire: () => void;
  onRevalidate: () => void;
}) {
  if (!run) {
    return (
      <div className="rounded-xl border border-dashed border-[var(--border-soft)] bg-[#f8fafc] p-4 text-sm leading-6 text-[var(--brand-slate)]">
        No outreach run has been staged yet. Staging locks the approved draft, preflight proof, channel recommendation,
        and side-effect counts for later review. It does not contact dealers or create outbound records.
        {!canStage ? " Buyer authorization and a passed final preflight are required first." : ""}
      </div>
    );
  }

  const sideEffects = asRecord(run.side_effect_counts_json);
  const sideEffectDelta = asRecord(sideEffects.delta);
  const dealerPlan = asRecord(run.dealer_channel_plan_json);
  const lastLifecycleAction = asRecord(dealerPlan.last_lifecycle_action);
  const lastRevalidation = asRecord(dealerPlan.last_revalidation);
  const revalidationChecks = asRecord(lastRevalidation.checks);
  const launchEligibility = asRecord(lastRevalidation.launch_eligibility ?? dealerPlan.launch_eligibility);
  const revalidationBlockedReasons = asStringArray(lastRevalidation.blocked_reasons);
  const lifecycleSideEffects = asRecord(lastRevalidation.side_effect_counts ?? lastLifecycleAction.side_effect_counts);
  const lifecycleDelta = asRecord(lifecycleSideEffects.delta);
  const deltaEntries = Object.entries(sideEffectDelta);
  const lifecycleDeltaEntries = Object.entries(lifecycleDelta);

  return (
    <div className="rounded-xl border border-[var(--border-soft)] bg-white p-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <p className="font-semibold text-[var(--brand-navy)]">Staged outreach run</p>
          <p className="mt-1 text-sm leading-6 text-[var(--brand-slate)]">
            Locked staging record only. No live outreach button is available, and this state does not send email, submit
            webforms, text, call, chat, or discover dealer contacts.
          </p>
          {run.staged_at ? (
            <p className="mt-2 text-xs text-[var(--brand-slate)]">
              Staged <LocalTimestamp value={run.staged_at} />
            </p>
          ) : null}
          {run.cancelled_at ? (
            <p className="mt-2 text-xs text-[var(--brand-slate)]">
              Cancelled <LocalTimestamp value={run.cancelled_at} />
            </p>
          ) : null}
        </div>
        <span className={statusBadgeClassName(run.status)}>{formatStatus(run.status)}</span>
      </div>

      <div className="mt-3 grid gap-3 md:grid-cols-3">
        <Metric label="Preflight report" value={`#${run.preflight_report_id}`} />
        <Metric label="Recommended channel" value={run.recommended_first_channel || "Not ready"} />
        <Metric label="Side effects" value={run.forbidden_side_effects_confirmed ? "Zero changes" : "Review required"} />
      </div>
      <div className="mt-3 grid gap-3 md:grid-cols-2">
        <Metric label="Live outreach" value={dealerPlan.execution_enabled === true ? "Review required" : "No"} />
        <Metric label="Expires" value={run.expires_at ? "See timestamp below" : "Not set"} />
      </div>
      <LaunchEligibilityDecisionPanel decision={launchEligibility} />
      {run.expires_at ? (
        <p className="mt-2 text-sm text-[var(--brand-slate)]">
          Expires <LocalTimestamp value={run.expires_at} />
        </p>
      ) : null}
      {run.cancel_reason ? (
        <div className="mt-3 rounded-lg border border-[var(--border-soft)] bg-[#f8fafc] p-3 text-sm text-[var(--brand-slate)]">
          <span className="font-semibold text-[var(--brand-navy)]">Cancel reason:</span> {run.cancel_reason}
        </div>
      ) : null}

      <div className="mt-4 rounded-lg border border-cyan-200 bg-cyan-50 p-3">
        <div className="flex flex-col gap-3 lg:flex-row lg:items-end">
          <label className="min-w-0 flex-1 text-sm font-semibold text-cyan-950">
            Cancel reason
            <textarea
              value={cancelReason}
              onChange={(event) => onCancelReasonChange(event.target.value)}
              disabled={!canManage || busy !== null}
              rows={2}
              className="mt-2 w-full rounded-lg border border-cyan-200 bg-white px-3 py-2 text-sm font-normal text-[var(--brand-navy)] outline-none focus:border-cyan-500 disabled:cursor-not-allowed disabled:opacity-60"
            />
          </label>
          <div className="grid gap-2 sm:grid-cols-3 lg:min-w-[28rem]">
            <button
              type="button"
              onClick={onCancel}
              disabled={!canManage || busy !== null || cancelReason.trim().length < 3}
              className="inline-flex items-center justify-center gap-2 rounded-xl border border-rose-300 bg-white px-3 py-2 text-sm font-semibold text-rose-800 transition hover:border-rose-500 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {busy === "cancelRun" ? <Loader2 className="h-4 w-4 animate-spin" /> : <XCircle className="h-4 w-4" />}
              Cancel staged run
            </button>
            <button
              type="button"
              onClick={onExpire}
              disabled={!canManage || busy !== null}
              className="inline-flex items-center justify-center gap-2 rounded-xl border border-amber-300 bg-white px-3 py-2 text-sm font-semibold text-amber-900 transition hover:border-amber-500 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {busy === "expireRun" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Clock className="h-4 w-4" />}
              Mark expired
            </button>
            <button
              type="button"
              onClick={onRevalidate}
              disabled={!canRevalidate || busy !== null}
              className="inline-flex items-center justify-center gap-2 rounded-xl border border-emerald-300 bg-white px-3 py-2 text-sm font-semibold text-emerald-900 transition hover:border-emerald-500 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {busy === "revalidateRun" ? <Loader2 className="h-4 w-4 animate-spin" /> : <ShieldCheck className="h-4 w-4" />}
              Revalidate staged run
            </button>
          </div>
        </div>
        <p className="mt-2 text-xs text-cyan-900">
          These lifecycle controls update the staged record only. No live outreach, dealer contact, or outbound/channel
          records are created.
        </p>
      </div>

      {Object.keys(lastLifecycleAction).length > 0 ? (
        <div className="mt-4 rounded-lg border border-[var(--border-soft)] bg-[#f8fafc] p-3">
          <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
            <div>
              <p className="text-sm font-semibold text-[var(--brand-navy)]">Latest lifecycle check</p>
              <p className="mt-1 text-sm text-[var(--brand-slate)]">
                {formatStatus(String(lastLifecycleAction.action ?? "lifecycle"))}:{" "}
                {formatStatus(String(lastLifecycleAction.result_status ?? run.status))}
              </p>
            </div>
            <span className={statusBadgeClassName(String(lastLifecycleAction.result_status ?? run.status))}>
              {formatStatus(String(lastLifecycleAction.result_status ?? run.status))}
            </span>
          </div>
          {Object.keys(lastRevalidation).length > 0 ? (
            <div className="mt-3 grid gap-3 md:grid-cols-2">
              <div className="rounded-lg border border-[var(--border-soft)] bg-white p-3">
                <p className="text-sm font-semibold text-[var(--brand-navy)]">Revalidation checks</p>
                <div className="mt-2 space-y-1 text-sm text-[var(--brand-slate)]">
                  {Object.entries(revalidationChecks).map(([name, value]) => (
                    <div key={name} className="flex items-center justify-between gap-3">
                      <span>{formatStatus(name)}</span>
                      <span className={value === true ? "font-semibold text-emerald-700" : "font-semibold text-amber-700"}>
                        {value === true ? "pass" : "review"}
                      </span>
                    </div>
                  ))}
                  {Object.keys(revalidationChecks).length === 0 ? <p>No revalidation checklist was stored.</p> : null}
                </div>
              </div>
              <ListBlock
                title="Blocked reasons"
                items={revalidationBlockedReasons.length > 0 ? revalidationBlockedReasons : ["No blocking reasons recorded."]}
              />
            </div>
          ) : null}
          <div className="mt-3 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">
            Lifecycle side-effect proof:{" "}
            {lifecycleSideEffects.all_zero === true ? "all tracked outbound deltas are zero" : "operator review required"}.
            {lifecycleDeltaEntries.length > 0 ? (
              <div className="mt-2 grid gap-1 sm:grid-cols-2">
                {lifecycleDeltaEntries.map(([name, value]) => (
                  <span key={name}>
                    {formatStatus(name)}: {String(value)}
                  </span>
                ))}
              </div>
            ) : null}
          </div>
        </div>
      ) : null}

      <div className="mt-4 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">
        Side-effect proof: {sideEffects.all_zero === true ? "all tracked outbound deltas are zero" : "operator review required"}.
        {deltaEntries.length > 0 ? (
          <div className="mt-2 grid gap-1 sm:grid-cols-2">
            {deltaEntries.map(([name, value]) => (
              <span key={name}>
                {formatStatus(name)}: {String(value)}
              </span>
            ))}
          </div>
        ) : null}
      </div>
    </div>
  );
}

function AuthorizationPanel({
  authorization,
  draftPacket,
}: {
  authorization: Record<string, unknown>;
  draftPacket: AutopilotKickoffDraftPacketRecord | null;
}) {
  const status = String(authorization.status ?? (draftPacket?.draft_status === "prepared" ? "authorization_not_requested" : "no_draft_yet"));
  return (
    <div className="rounded-xl border border-[var(--border-soft)] bg-white p-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <p className="font-semibold text-[var(--brand-navy)]">Buyer authorization</p>
          <p className="mt-1 text-sm leading-6 text-[var(--brand-slate)]">
            Authorization records buyer consent for later policy-checked outreach only. It does not send, submit, call, text,
            chat, bootstrap conversations, or start contact discovery.
          </p>
        </div>
        <span className={statusBadgeClassName(status)}>{formatStatus(status)}</span>
      </div>
      <div className="mt-3 grid gap-3 md:grid-cols-3">
        <Metric label="Approval gate" value={authorization.approval_gate_id ? `#${String(authorization.approval_gate_id)}` : "Not created"} />
        <Metric label="Gate status" value={String(authorization.approval_gate_status ?? "none")} />
        <Metric label="Outreach started" value={authorization.outreach_triggered === true ? "review required" : "No"} />
      </div>
    </div>
  );
}

function PreflightReportPanel({ report }: { report: AutopilotPreflightReportRecord | null }) {
  if (!report) {
    return (
      <div className="rounded-xl border border-dashed border-[var(--border-soft)] bg-[#f8fafc] p-4 text-sm text-[var(--brand-slate)]">
        No final preflight dry run has been recorded yet. Run it only after the kickoff draft is prepared and buyer
        authorization is approved.
      </div>
    );
  }

  const checks = asRecord(report.readiness_snapshot_json.checks);
  const sideEffects = asRecord(report.side_effect_counts_json);
  const sideEffectDelta = asRecord(sideEffects.delta);
  const policyDecision = asRecord(report.policy_decision_json);
  const launchEligibility = asRecord(report.readiness_snapshot_json.launch_eligibility);
  const blockedReasons = report.blocked_reasons_json;
  const warnings = report.warnings_json;
  const deltaEntries = Object.entries(sideEffectDelta);

  return (
    <div className="rounded-xl border border-[var(--border-soft)] bg-white p-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <p className="font-semibold text-[var(--brand-navy)]">Final preflight dry run</p>
          <p className="mt-1 text-sm leading-6 text-[var(--brand-slate)]">
            Simulation report only. This confirms readiness, authorization, policy, channel health, and side-effect counts
            before any later implementation can consider outreach.
          </p>
          {report.created_at ? (
            <p className="mt-2 text-xs text-[var(--brand-slate)]">
              Recorded <LocalTimestamp value={report.created_at} />
            </p>
          ) : null}
        </div>
        <span className={statusBadgeClassName(report.status)}>{formatStatus(report.status)}</span>
      </div>

      <div className="mt-3 grid gap-3 md:grid-cols-3">
        <Metric label="Recommended channel" value={report.recommended_first_channel || "Not ready"} />
        <Metric label="Policy" value={policyDecision.allowed === true ? "Allowed" : String(policyDecision.reason ?? "Blocked")} />
        <Metric label="Side effects" value={report.forbidden_side_effects_confirmed ? "Zero changes" : "Review required"} />
      </div>
      <LaunchEligibilityDecisionPanel decision={launchEligibility} />

      <div className="mt-4 rounded-lg border border-[var(--border-soft)] bg-[#f8fafc] p-3">
        <p className="text-sm font-semibold text-[var(--brand-navy)]">Checklist</p>
        <div className="mt-3 grid gap-2 md:grid-cols-2">
          {Object.entries(checks).map(([name, value]) => (
            <div key={name} className="flex items-center justify-between gap-3 rounded-lg border border-[var(--border-soft)] bg-white px-3 py-2 text-sm">
              <span className="text-[var(--brand-slate)]">{formatStatus(name)}</span>
              <span className={value === true ? "font-semibold text-emerald-700" : "font-semibold text-amber-700"}>
                {value === true ? "pass" : "review"}
              </span>
            </div>
          ))}
          {Object.keys(checks).length === 0 ? <p className="text-sm text-[var(--brand-slate)]">No checklist snapshot was stored.</p> : null}
        </div>
      </div>

      {blockedReasons.length > 0 || warnings.length > 0 ? (
        <div className="mt-4 grid gap-3 md:grid-cols-2">
          <ListBlock title="Blocked reasons" items={blockedReasons.length > 0 ? blockedReasons : ["No blocking reasons recorded."]} />
          <ListBlock title="Warnings" items={warnings.length > 0 ? warnings : ["No warnings recorded."]} />
        </div>
      ) : null}

      <div className="mt-4 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">
        Forbidden side effects confirmed: {report.forbidden_side_effects_confirmed ? "yes" : "review required"}.
        {deltaEntries.length > 0 ? (
          <div className="mt-2 grid gap-1 sm:grid-cols-2">
            {deltaEntries.map(([name, value]) => (
              <span key={name}>
                {formatStatus(name)}: {String(value)}
              </span>
            ))}
          </div>
        ) : null}
      </div>
    </div>
  );
}

function SummaryGrid({
  detail,
  fallback,
}: {
  detail: AutopilotActivationRecord | null;
  fallback: AutopilotActivationListItemRecord | null;
}) {
  const vehicle = asRecord(detail?.vehicle_request_summary ?? fallback?.vehicle_request_summary ?? {});
  const paymentGate = detail?.payment_gate ?? fallback?.payment_gate ?? null;
  return (
    <div className="grid gap-3 md:grid-cols-4">
      <Metric label="Vehicle" value={vehicleLabel(vehicle)} />
      <Metric label="Target OTD" value={formatMoney(asNumber(vehicle.target_otd))} />
      <Metric label="Walk-away OTD" value={formatMoney(asNumber(vehicle.walk_away_otd))} />
      <Metric label="Payment gate" value={paymentGate?.label ?? "Not started"} />
    </div>
  );
}

function ReadinessSnapshot({ snapshot }: { snapshot: Record<string, unknown> }) {
  const checklist = Array.isArray(snapshot.checklist) ? snapshot.checklist : [];
  const blockingReasons = Array.isArray(snapshot.blocking_reasons) ? snapshot.blocking_reasons : [];
  return (
    <div className="rounded-xl border border-[var(--border-soft)] bg-[#f8fafc] p-4">
      <p className="font-semibold text-[var(--brand-navy)]">Readiness snapshot</p>
      <div className="mt-3 grid gap-2 md:grid-cols-2">
        {checklist.map((rawItem, index) => {
          const item = asRecord(rawItem);
          return (
            <div key={`${String(item.key ?? "item")}-${index}`} className="rounded-lg border border-[var(--border-soft)] bg-white p-3">
              <p className="text-sm font-semibold text-[var(--brand-navy)]">{String(item.key ?? "checklist item")}</p>
              <p className="mt-1 text-xs text-[var(--brand-slate)]">Status: {String(item.status ?? "unknown")}</p>
            </div>
          );
        })}
      </div>
      {blockingReasons.length > 0 ? (
        <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800">
          {blockingReasons.map((reason, index) => (
            <p key={`${String(reason)}-${index}`}>{String(reason)}</p>
          ))}
        </div>
      ) : null}
    </div>
  );
}

function PlanPanel({ plan }: { plan: Record<string, unknown> }) {
  const forbiddenActions = Array.isArray(plan.forbidden_actions) ? plan.forbidden_actions : [];
  const policyReminders = Array.isArray(plan.policy_reminders) ? plan.policy_reminders : [];
  if (Object.keys(plan).length === 0) {
    return (
      <div className="rounded-xl border border-dashed border-[var(--border-soft)] bg-[#f8fafc] p-4 text-sm text-[var(--brand-slate)]">
        No kickoff plan has been prepared yet.
      </div>
    );
  }
  return (
    <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4">
      <p className="font-semibold text-emerald-800">Kickoff plan prepared</p>
      <div className="mt-3 grid gap-3 md:grid-cols-2">
        <Metric label="First channel" value={String(plan.recommended_first_channel ?? "operator review")} />
        <Metric label="Next internal action" value={String(plan.recommended_next_internal_action ?? "review")} />
      </div>
      <div className="mt-4 grid gap-3 md:grid-cols-2">
        <ListBlock title="Policy reminders" items={policyReminders.map(String)} />
        <ListBlock title="Forbidden side effects" items={forbiddenActions.map(String)} />
      </div>
    </div>
  );
}

function DraftPacketPanel({ packet }: { packet: AutopilotKickoffDraftPacketRecord | null }) {
  if (!packet) {
    return (
      <div className="rounded-xl border border-dashed border-[var(--border-soft)] bg-[#f8fafc] p-4 text-sm text-[var(--brand-slate)]">
        No kickoff draft packet has been prepared yet.
      </div>
    );
  }
  const policy = asRecord(packet.policy_decision_json);
  const fingerprint = packet.draft_fingerprint ?? "Missing or legacy";
  const policyFingerprint = packet.policy_checked_draft_fingerprint ?? String(policy.policy_checked_draft_fingerprint ?? "Not checked");
  return (
    <div className="rounded-xl border border-[var(--border-soft)] bg-white p-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <p className="font-semibold text-[var(--brand-navy)]">Kickoff draft packet</p>
          <p className="mt-1 text-sm leading-6 text-[var(--brand-slate)]">
            Draft only. No outbound action performed. No dealer has been contacted by this action.
          </p>
        </div>
        <span className={statusBadgeClassName(packet.draft_status)}>{formatStatus(packet.draft_status)}</span>
      </div>
      {packet.blocking_reasons.length > 0 ? (
        <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800">
          {packet.blocking_reasons.map((reason) => (
            <p key={reason}>{reason}</p>
          ))}
        </div>
      ) : null}
      <div className="mt-4 grid gap-3 md:grid-cols-3">
        <Metric label="Template ID" value={packet.template_id || "Missing or legacy"} />
        <Metric label="Template version" value={packet.template_version || "Missing"} />
        <Metric label="Draft fingerprint" value={fingerprint} />
      </div>
      <div className="mt-3 grid gap-3 md:grid-cols-3">
        <Metric label="Template risk" value={packet.template_risk_level || "Unknown"} />
        <Metric label="Policy required" value={packet.requires_policy_check ? "Yes" : "Review"} />
        <Metric label="Policy fingerprint" value={policyFingerprint} />
      </div>
      <div className="mt-4 space-y-3">
        <PreviewBlock title="Subject" value={packet.subject || "No subject prepared."} />
        <PreviewBlock title="Email body preview" value={packet.body_text || "No body prepared."} />
        <PreviewBlock title="Webform message preview" value={packet.webform_message_preview || "No webform preview prepared."} />
        <PreviewBlock
          title="Policy decision"
          value={`Allowed: ${String(policy.allowed ?? false)} · Severity: ${String(policy.severity ?? "not_checked")} · Reason: ${String(policy.reason ?? "none")}`}
        />
      </div>
      <div className="mt-4 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">
        Forbidden side effects confirmed: {packet.forbidden_side_effects_confirmed ? "yes" : "review required"}.
      </div>
    </div>
  );
}

function PreviewBlock({ title, value }: { title: string; value: string }) {
  return (
    <div className="rounded-xl border border-[var(--border-soft)] bg-[#f8fafc] p-3">
      <p className="text-sm font-semibold text-[var(--brand-navy)]">{title}</p>
      <pre className="mt-2 whitespace-pre-wrap break-words font-sans text-sm leading-6 text-[var(--brand-slate)]">{value}</pre>
    </div>
  );
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-xl border border-[var(--border-soft)] bg-white p-3">
      <p className="text-xs font-semibold uppercase tracking-[0.14em] text-[var(--brand-slate)]">{label}</p>
      <p className="mt-1 break-words text-sm font-semibold text-[var(--brand-navy)]">{value}</p>
    </div>
  );
}

function ListBlock({ title, items }: { title: string; items: string[] }) {
  return (
    <div className="rounded-xl border border-emerald-200 bg-white p-3">
      <p className="text-sm font-semibold text-[var(--brand-navy)]">{title}</p>
      <ul className="mt-2 space-y-1 text-sm leading-6 text-[var(--brand-slate)]">
        {items.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
    </div>
  );
}

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  headers.set("content-type", "application/json");
  const response = await fetch(getApiUrl(path), {
    ...init,
    headers,
  });
  if (!response.ok) {
    throw new Error(`Request failed: ${response.status}`);
  }
  return (await response.json()) as T;
}

function vehicleLabel(vehicle: Record<string, unknown>) {
  return [vehicle.year_range, vehicle.make, vehicle.model, vehicle.trim].filter(Boolean).map(String).join(" ") || "Vehicle";
}

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value) ? (value as Record<string, unknown>) : {};
}

function asDraftPacket(value: unknown): AutopilotKickoffDraftPacketRecord | null {
  const record = asRecord(value);
  if (!record.draft_status) {
    return null;
  }
  return {
    draft_status: String(record.draft_status),
    prepared_at: typeof record.prepared_at === "string" ? record.prepared_at : null,
    template_id: typeof record.template_id === "string" ? record.template_id : null,
    template_version: typeof record.template_version === "string" ? record.template_version : null,
    template_purpose: typeof record.template_purpose === "string" ? record.template_purpose : null,
    template_risk_level: typeof record.template_risk_level === "string" ? record.template_risk_level : null,
    requires_policy_check: record.requires_policy_check === true,
    allowed_channels: asStringArray(record.allowed_channels),
    template_inputs_summary: asRecord(record.template_inputs_summary),
    draft_fingerprint: typeof record.draft_fingerprint === "string" ? record.draft_fingerprint : null,
    policy_checked_at: typeof record.policy_checked_at === "string" ? record.policy_checked_at : null,
    policy_checked_template_id: typeof record.policy_checked_template_id === "string" ? record.policy_checked_template_id : null,
    policy_checked_template_version:
      typeof record.policy_checked_template_version === "string" ? record.policy_checked_template_version : null,
    policy_checked_draft_fingerprint:
      typeof record.policy_checked_draft_fingerprint === "string" ? record.policy_checked_draft_fingerprint : null,
    subject: typeof record.subject === "string" ? record.subject : "",
    body_text: typeof record.body_text === "string" ? record.body_text : "",
    webform_message_preview: typeof record.webform_message_preview === "string" ? record.webform_message_preview : "",
    dealer_set_summary: asRecord(record.dealer_set_summary),
    recommended_first_channel: typeof record.recommended_first_channel === "string" ? record.recommended_first_channel : "",
    policy_decision_json: asRecord(record.policy_decision_json),
    blocking_reasons: Array.isArray(record.blocking_reasons) ? record.blocking_reasons.map(String) : [],
    disclosure_text: typeof record.disclosure_text === "string" ? record.disclosure_text : "",
    forbidden_side_effects_confirmed: record.forbidden_side_effects_confirmed === true,
  };
}

function asPreflightReport(value: unknown): AutopilotPreflightReportRecord | null {
  const record = asRecord(value);
  if (!record.status) {
    return null;
  }
  const readinessSnapshot = asRecord(record.readiness_snapshot_json);
  const sideEffectCounts = asRecord(record.side_effect_counts_json ?? record.side_effect_counts);
  return {
    id: asNumber(record.id) ?? 0,
    buyer_id: asNumber(record.buyer_id) ?? 0,
    vehicle_request_id: asNumber(record.vehicle_request_id) ?? 0,
    activation_request_id: asNumber(record.activation_request_id) ?? 0,
    approval_gate_id: asNumber(record.approval_gate_id),
    status: String(record.status),
    readiness_snapshot_json: {
      ...readinessSnapshot,
      checks: asRecord(readinessSnapshot.checks ?? record.checks),
    },
    kickoff_draft_snapshot_json: asRecord(record.kickoff_draft_snapshot_json),
    authorization_snapshot_json: asRecord(record.authorization_snapshot_json),
    channel_health_snapshot_json: asRecord(record.channel_health_snapshot_json ?? record.channel_health_status),
    policy_decision_json: asRecord(record.policy_decision_json ?? record.policy_decision),
    recommended_first_channel:
      typeof record.recommended_first_channel === "string" && record.recommended_first_channel.trim()
        ? record.recommended_first_channel
        : null,
    blocked_reasons_json: asStringArray(record.blocked_reasons_json ?? record.blocked_reasons),
    warnings_json: asStringArray(record.warnings_json ?? record.warnings),
    forbidden_side_effects_confirmed: record.forbidden_side_effects_confirmed === true,
    side_effect_counts_json: sideEffectCounts,
    created_by_operator_id: asNumber(record.created_by_operator_id),
    created_at: typeof record.created_at === "string" ? record.created_at : null,
  };
}

function asOutreachRun(value: unknown): AutopilotOutreachRunRecord | null {
  const record = asRecord(value);
  if (!record.status) {
    return null;
  }
  const sideEffectCounts = asRecord(record.side_effect_counts_json ?? record.side_effect_counts);
  return {
    id: asNumber(record.id) ?? 0,
    buyer_id: asNumber(record.buyer_id) ?? 0,
    vehicle_request_id: asNumber(record.vehicle_request_id) ?? 0,
    activation_request_id: asNumber(record.activation_request_id) ?? 0,
    preflight_report_id: asNumber(record.preflight_report_id) ?? 0,
    approval_gate_id: asNumber(record.approval_gate_id),
    status: String(record.status),
    idempotency_key: typeof record.idempotency_key === "string" ? record.idempotency_key : "",
    recommended_first_channel:
      typeof record.recommended_first_channel === "string" && record.recommended_first_channel.trim()
        ? record.recommended_first_channel
        : null,
    kickoff_draft_snapshot_json: asRecord(record.kickoff_draft_snapshot_json),
    preflight_snapshot_json: asRecord(record.preflight_snapshot_json),
    authorization_snapshot_json: asRecord(record.authorization_snapshot_json),
    dealer_channel_plan_json: asRecord(record.dealer_channel_plan_json),
    policy_decision_json: asRecord(record.policy_decision_json),
    forbidden_side_effects_confirmed: record.forbidden_side_effects_confirmed === true,
    side_effect_counts_json: sideEffectCounts,
    staged_by_operator_id: asNumber(record.staged_by_operator_id),
    staged_at: typeof record.staged_at === "string" ? record.staged_at : null,
    expires_at: typeof record.expires_at === "string" ? record.expires_at : null,
    cancelled_at: typeof record.cancelled_at === "string" ? record.cancelled_at : null,
    cancel_reason: typeof record.cancel_reason === "string" ? record.cancel_reason : null,
    created_at: typeof record.created_at === "string" ? record.created_at : null,
    updated_at: typeof record.updated_at === "string" ? record.updated_at : null,
  };
}

function asStringArray(value: unknown): string[] {
  return Array.isArray(value) ? value.map(String) : [];
}

function asNumber(value: unknown): number | null {
  if (typeof value === "number" && Number.isFinite(value)) {
    return value;
  }
  return null;
}

function formatMoney(value: number | null) {
  if (value === null) {
    return "Not set";
  }
  return new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 }).format(value);
}

function summaryValue(summary: Record<string, unknown>, key: string) {
  const value = summary[key];
  if (value === null || value === undefined || value === "") {
    return "unknown";
  }
  return String(value);
}

function formatStatus(status: string) {
  return status.replaceAll("_", " ");
}

function statusBadgeClassName(status: string) {
  const base = "inline-flex shrink-0 rounded-full border px-3 py-1 text-xs font-semibold capitalize";
  if (
    status === "kickoff_plan_prepared" ||
    status === "passed" ||
    status === "approved_no_outreach_started" ||
    status === "approved" ||
    status === "staged" ||
    status === "prepared" ||
    status === "ready_for_future_execution_review" ||
    status === "pass" ||
    status === "go_review_ready" ||
    status === "noop_only" ||
    status === "blocked_by_default"
  ) {
    return `${base} border-emerald-200 bg-emerald-50 text-emerald-700`;
  }
  if (status === "warning") {
    return `${base} border-amber-200 bg-amber-50 text-amber-700`;
  }
  if (status === "ready_for_operator_review" || status === "requested") {
    return `${base} border-[var(--brand-teal)]/25 bg-[var(--brand-teal)]/10 text-[var(--brand-teal)]`;
  }
  if (
    status.includes("blocked") ||
    status === "authorization_required" ||
    status === "missing_context" ||
    status === "not_ready" ||
    status === "rejected" ||
    status === "expired" ||
    status === "cancelled"
  ) {
    return `${base} border-amber-200 bg-amber-50 text-amber-700`;
  }
  return `${base} border-[var(--border-soft)] bg-[#f8fafc] text-[var(--brand-slate)]`;
}
