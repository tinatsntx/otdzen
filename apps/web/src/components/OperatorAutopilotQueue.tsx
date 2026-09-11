"use client";

import { useMemo, useState } from "react";
import { ClipboardList, Loader2, RefreshCw, ShieldCheck, XCircle } from "lucide-react";
import LocalTimestamp from "@/components/LocalTimestamp";
import { getApiUrl } from "@/lib/api";
import type {
  AutopilotActivationListItemRecord,
  AutopilotActivationRecord,
  AutopilotExecutionProviderApprovalPacketListRecord,
  AutopilotExecutionProviderRegistryRecord,
  AutopilotLaunchEligibilityRuleRecord,
  AutopilotOutreachRunLifecycleRecord,
  AutopilotOutreachRunRecord,
} from "@/lib/types";

type OperatorAutopilotQueueProps = {
  initialActivations: AutopilotActivationListItemRecord[];
  initialLaunchEligibilityRules: AutopilotLaunchEligibilityRuleRecord[];
  initialExecutionProviders: AutopilotExecutionProviderRegistryRecord;
  initialProviderApprovalPackets: AutopilotExecutionProviderApprovalPacketListRecord;
};

type BusyState = "refresh" | "detail" | "cancel" | "override" | null;

const statusOptions = [
  { value: "", label: "All statuses" },
  { value: "requested", label: "Requested" },
  { value: "ready_for_operator_review", label: "Ready for monitoring" },
  { value: "sent", label: "Sent" },
  { value: "partially_sent", label: "Partially sent" },
  { value: "failed", label: "Failed" },
  { value: "blocked_missing_requirements", label: "Blocked" },
  { value: "cancelled", label: "Cancelled" },
];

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
  const [cancelReason, setCancelReason] = useState(
    "Operator cancelled outreach after reviewing the current run state.",
  );

  const selectedListItem = useMemo(
    () => activations.find((activation) => activation.id === selectedId) ?? null,
    [activations, selectedId],
  );
  const detail = selectedDetail?.id === selectedId ? selectedDetail : null;
  const latestRun = asOutreachRun(asRecord(detail?.kickoff_plan_json).staged_outreach_run);
  const canCancel =
    latestRun !== null &&
    !["cancelled", "expired", "sent", "failed"].includes(latestRun.status);
  const canOverride =
    latestRun !== null &&
    ["staged", "blocked", "partially_sent"].includes(latestRun.status);

  async function refreshQueue(nextStatus = statusFilter) {
    setBusy("refresh");
    setMessage(null);
    try {
      const query = nextStatus ? `?status=${encodeURIComponent(nextStatus)}` : "";
      const refreshed =
        (await fetchJson<AutopilotActivationListItemRecord[]>(
          `/api/admin/autopilot-activations${query}`,
        )) ?? [];
      setActivations(refreshed);
      setSelectedId((current) =>
        current && refreshed.some((item) => item.id === current)
          ? current
          : (refreshed[0]?.id ?? null),
      );
      setSelectedDetail(null);
      setMessage("Monitoring view refreshed.");
    } catch {
      setMessage("Autopilot monitoring could not be refreshed.");
    } finally {
      setBusy(null);
    }
  }

  async function loadDetail(activationId: number) {
    setSelectedId(activationId);
    setBusy("detail");
    setMessage(null);
    try {
      setSelectedDetail(
        await fetchJson<AutopilotActivationRecord>(
          `/api/admin/autopilot-activations/${activationId}`,
        ),
      );
    } catch {
      setMessage("Activation detail could not be loaded.");
    } finally {
      setBusy(null);
    }
  }

  async function cancelRun() {
    if (!latestRun || !canCancel || cancelReason.trim().length < 3) {
      return;
    }
    setBusy("cancel");
    setMessage(null);
    try {
      await fetchJson<AutopilotOutreachRunLifecycleRecord>(
        `/api/admin/autopilot-outreach-runs/${latestRun.id}/cancel`,
        {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({ cancel_reason: cancelReason.trim() }),
        },
      );
      setMessage("Outreach run cancelled.");
      if (selectedId) {
        await loadDetail(selectedId);
      }
    } catch {
      setMessage("Outreach run could not be cancelled.");
    } finally {
      setBusy(null);
    }
  }

  async function runOverrideCheck() {
    if (!latestRun || !canOverride) {
      return;
    }
    setBusy("override");
    setMessage(null);
    try {
      await fetchJson<AutopilotOutreachRunLifecycleRecord>(
        `/api/admin/autopilot-outreach-runs/${latestRun.id}/revalidate`,
        { method: "POST" },
      );
      setMessage(
        "Override review completed. Safety checks were re-run; no approval, payment, suppression or cap was bypassed.",
      );
      if (selectedId) {
        await loadDetail(selectedId);
      }
    } catch {
      setMessage("Override review could not be completed.");
    } finally {
      setBusy(null);
    }
  }

  function onStatusChange(value: string) {
    setStatusFilter(value);
    void refreshQueue(value);
  }

  return (
    <section className="grid gap-5 xl:grid-cols-[minmax(0,0.9fr)_minmax(0,1.3fr)]">
      <div className="rounded-[1.15rem] border border-[var(--border-soft)] bg-white p-4 shadow-[0_1px_2px_rgba(15,23,42,0.05)] sm:p-5">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
              Monitor
            </p>
            <h2 className="mt-1 text-lg font-semibold text-[var(--brand-navy)]">
              Autopilot requests
            </h2>
          </div>
          <div className="flex flex-col gap-2 sm:flex-row">
            <select
              value={statusFilter}
              onChange={(event) => onStatusChange(event.target.value)}
              className="rounded-xl border border-[var(--border-soft)] bg-white px-3 py-2 text-sm text-[var(--brand-navy)]"
            >
              {statusOptions.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
            <button
              type="button"
              data-autopilot-operator-action="monitor"
              onClick={() => refreshQueue()}
              disabled={busy !== null}
              className="inline-flex items-center justify-center gap-2 rounded-xl border border-[var(--border-soft)] px-3 py-2 text-sm font-semibold text-[var(--brand-navy)] disabled:opacity-50"
            >
              {busy === "refresh" ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <RefreshCw className="h-4 w-4" />
              )}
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
                    : "border-[var(--border-soft)] bg-[var(--surface-faint)] hover:border-[var(--brand-teal)]/50"
                }`}
              >
                <div className="flex items-start justify-between gap-3">
                  <div>
                    <p className="font-semibold text-[var(--brand-navy)]">
                      Request #{activation.vehicle_request_id} ·{" "}
                      {vehicleLabel(activation.vehicle_request_summary)}
                    </p>
                    <p className="mt-1 text-sm text-[var(--brand-slate)]">
                      Buyer #{activation.buyer_id}
                    </p>
                  </div>
                  <span className={statusBadgeClassName(activation.status)}>
                    {formatStatus(activation.status)}
                  </span>
                </div>
                <div className="mt-3 grid gap-2 text-xs text-[var(--brand-slate)] sm:grid-cols-3">
                  <span>Readiness: {activation.ready ? "ready" : "review"}</span>
                  <span>Blockers: {activation.blocking_reason_count}</span>
                  <span>Payment: {activation.payment_gate?.label ?? "Not started"}</span>
                </div>
              </button>
            ))
          ) : (
            <div className="rounded-xl border border-dashed border-[var(--border-soft)] bg-[var(--surface-faint)] p-6 text-sm text-[var(--brand-slate)]">
              No Autopilot requests match this filter.
            </div>
          )}
        </div>
      </div>

      <div className="rounded-[1.15rem] border border-[var(--border-soft)] bg-white p-4 shadow-[0_1px_2px_rgba(15,23,42,0.05)] sm:p-5">
        <div className="flex items-start gap-3">
          <div className="rounded-xl bg-[var(--brand-teal)]/10 p-3 text-[var(--brand-teal)]">
            <ClipboardList className="h-5 w-5" />
          </div>
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
              Monitor · Cancel · Override
            </p>
            <h2 className="mt-1 text-lg font-semibold text-[var(--brand-navy)]">
              Outreach run controls
            </h2>
            <p className="mt-2 max-w-2xl text-sm leading-6 text-[var(--brand-slate)]">
              Buyer payment, plan preparation and approval are automatic. Operators monitor state,
              cancel a run, or ask the system to re-run safety checks. These controls cannot mint buyer
              approval or bypass payment, policy, suppression or send caps.
            </p>
          </div>
        </div>

        {message ? (
          <div
            role="status"
            className="mt-4 rounded-xl border border-[var(--border-soft)] bg-[var(--surface-faint)] px-4 py-3 text-sm text-[var(--brand-slate)]"
          >
            {message}
          </div>
        ) : null}

        {selectedId ? (
          <div className="mt-5 space-y-4">
            {busy === "detail" ? (
              <div className="flex items-center gap-2 rounded-xl border border-[var(--border-soft)] bg-[var(--surface-faint)] p-4 text-sm text-[var(--brand-slate)]">
                <Loader2 className="h-4 w-4 animate-spin" />
                Loading current state
              </div>
            ) : null}

            <ActivationSummary detail={detail} fallback={selectedListItem} />
            <RunSummary run={latestRun} />

            {latestRun ? (
              <div className="rounded-xl border border-cyan-200 bg-cyan-50 p-4">
                <p className="font-semibold text-cyan-950">Recovery controls</p>
                <p className="mt-1 text-sm leading-6 text-cyan-900">
                  Cancellation stops future processing. Override review only re-runs the current safety checks.
                </p>
                <label className="mt-4 block text-sm font-semibold text-cyan-950">
                  Cancellation reason
                  <textarea
                    value={cancelReason}
                    onChange={(event) => setCancelReason(event.target.value)}
                    disabled={!canCancel || busy !== null}
                    rows={2}
                    className="mt-2 w-full rounded-lg border border-cyan-200 bg-white px-3 py-2 font-normal text-[var(--brand-navy)] disabled:opacity-60"
                  />
                </label>
                <div className="mt-3 grid gap-2 sm:grid-cols-2">
                  <button
                    type="button"
                    data-autopilot-operator-action="cancel"
                    onClick={cancelRun}
                    disabled={!canCancel || busy !== null || cancelReason.trim().length < 3}
                    className="inline-flex items-center justify-center gap-2 rounded-xl border border-rose-300 bg-white px-3 py-2 text-sm font-semibold text-rose-800 disabled:opacity-50"
                  >
                    {busy === "cancel" ? (
                      <Loader2 className="h-4 w-4 animate-spin" />
                    ) : (
                      <XCircle className="h-4 w-4" />
                    )}
                    Cancel run
                  </button>
                  <button
                    type="button"
                    data-autopilot-operator-action="override"
                    onClick={runOverrideCheck}
                    disabled={!canOverride || busy !== null}
                    className="inline-flex items-center justify-center gap-2 rounded-xl border border-amber-300 bg-white px-3 py-2 text-sm font-semibold text-amber-900 disabled:opacity-50"
                  >
                    {busy === "override" ? (
                      <Loader2 className="h-4 w-4 animate-spin" />
                    ) : (
                      <ShieldCheck className="h-4 w-4" />
                    )}
                    Override: re-run safety checks
                  </button>
                </div>
              </div>
            ) : null}

            <SafetyConfigurationSummary
              rules={initialLaunchEligibilityRules}
              registry={initialExecutionProviders}
              packets={initialProviderApprovalPackets}
            />
          </div>
        ) : (
          <div className="mt-5 rounded-xl border border-dashed border-[var(--border-soft)] bg-[var(--surface-faint)] p-6 text-sm text-[var(--brand-slate)]">
            Select an Autopilot request to monitor.
          </div>
        )}
      </div>
    </section>
  );
}

function ActivationSummary({
  detail,
  fallback,
}: {
  detail: AutopilotActivationRecord | null;
  fallback: AutopilotActivationListItemRecord | null;
}) {
  const status = detail?.status ?? fallback?.status ?? "unknown";
  const payment = detail?.payment_gate ?? fallback?.payment_gate;

  return (
    <div className="rounded-xl border border-[var(--border-soft)] bg-[var(--surface-faint)] p-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <p className="font-semibold text-[var(--brand-navy)]">Activation state</p>
          <p className="mt-1 text-sm text-[var(--brand-slate)]">
            Request #{detail?.vehicle_request_id ?? fallback?.vehicle_request_id ?? "—"} · Buyer #
            {detail?.buyer_id ?? fallback?.buyer_id ?? "—"}
          </p>
        </div>
        <span className={statusBadgeClassName(status)}>{formatStatus(status)}</span>
      </div>
      <div className="mt-3 grid gap-3 sm:grid-cols-3">
        <Metric label="Payment" value={payment?.label ?? "Not started"} />
        <Metric
          label="Plan prepared"
          value={(detail ? Object.keys(detail.kickoff_plan_json).length > 0 : fallback?.kickoff_plan_prepared) ? "Yes" : "Not yet"}
        />
        <Metric
          label="Requested"
          value={detail?.requested_at || fallback?.requested_at ? "Recorded" : "Not yet"}
        />
      </div>
      {detail?.requested_at || fallback?.requested_at ? (
        <p className="mt-3 text-xs text-[var(--brand-slate)]">
          Requested <LocalTimestamp value={detail?.requested_at ?? fallback?.requested_at ?? null} />
        </p>
      ) : null}
    </div>
  );
}

function RunSummary({ run }: { run: AutopilotOutreachRunRecord | null }) {
  if (!run) {
    return (
      <div className="rounded-xl border border-dashed border-[var(--border-soft)] bg-[var(--surface-faint)] p-4 text-sm leading-6 text-[var(--brand-slate)]">
        No outreach run is attached yet. The buyer flow prepares it automatically after payment.
      </div>
    );
  }

  const sideEffects = asRecord(run.side_effect_counts_json);
  return (
    <div className="rounded-xl border border-[var(--border-soft)] bg-white p-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <p className="font-semibold text-[var(--brand-navy)]">Outreach run #{run.id}</p>
          <p className="mt-1 text-sm text-[var(--brand-slate)]">
            Current channel: {formatStatus(run.recommended_first_channel ?? "not selected")}
          </p>
        </div>
        <span className={statusBadgeClassName(run.status)}>{formatStatus(run.status)}</span>
      </div>
      <div className="mt-3 grid gap-3 sm:grid-cols-3">
        <Metric
          label="Buyer approval"
          value={run.approval_gate_id ? "Recorded" : "Not recorded"}
        />
        <Metric
          label="Safety snapshot"
          value={run.forbidden_side_effects_confirmed ? "Recorded" : "Review"}
        />
        <Metric
          label="Tracked changes"
          value={String(Object.keys(asRecord(sideEffects.delta)).length)}
        />
      </div>
      {run.cancel_reason ? (
        <p className="mt-3 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800">
          <span className="font-semibold">Cancellation reason:</span> {run.cancel_reason}
        </p>
      ) : null}
    </div>
  );
}

function SafetyConfigurationSummary({
  rules,
  registry,
  packets,
}: {
  rules: AutopilotLaunchEligibilityRuleRecord[];
  registry: AutopilotExecutionProviderRegistryRecord;
  packets: AutopilotExecutionProviderApprovalPacketListRecord;
}) {
  const activeRules = rules.filter((rule) => rule.active);
  return (
    <div className="rounded-xl border border-[var(--border-soft)] bg-[var(--surface-faint)] p-4">
      <p className="font-semibold text-[var(--brand-navy)]">Safety configuration</p>
      <p className="mt-1 text-sm leading-6 text-[var(--brand-slate)]">
        Read-only deployment state. Provider approval remains separate from buyer approval.
      </p>
      <div className="mt-3 grid gap-3 sm:grid-cols-3">
        <Metric label="Active state/channel rules" value={String(activeRules.length)} />
        <Metric
          label="Registered providers"
          value={String(registry.registered_provider_names.length)}
        />
        <Metric
          label="Provider manifest"
          value={
            registry.live_outbound_enabled || packets.live_outbound_enabled
              ? "Review required"
              : "Noop only"
          }
        />
      </div>
    </div>
  );
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg border border-[var(--border-soft)] bg-white p-3">
      <p className="text-xs font-semibold uppercase tracking-[0.12em] text-[var(--brand-slate)]">
        {label}
      </p>
      <p className="mt-1 font-semibold text-[var(--brand-navy)]">{value}</p>
    </div>
  );
}

function asOutreachRun(value: unknown): AutopilotOutreachRunRecord | null {
  const record = asRecord(value);
  const id = asNumber(record.id);
  if (id === null || typeof record.status !== "string") {
    return null;
  }
  return {
    id,
    buyer_id: asNumber(record.buyer_id) ?? 0,
    vehicle_request_id: asNumber(record.vehicle_request_id) ?? 0,
    activation_request_id: asNumber(record.activation_request_id) ?? 0,
    preflight_report_id: asNumber(record.preflight_report_id) ?? 0,
    approval_gate_id: asNumber(record.approval_gate_id),
    status: record.status,
    idempotency_key: typeof record.idempotency_key === "string" ? record.idempotency_key : "",
    recommended_first_channel:
      typeof record.recommended_first_channel === "string"
        ? record.recommended_first_channel
        : null,
    kickoff_draft_snapshot_json: asRecord(record.kickoff_draft_snapshot_json),
    preflight_snapshot_json: asRecord(record.preflight_snapshot_json),
    authorization_snapshot_json: asRecord(record.authorization_snapshot_json),
    dealer_channel_plan_json: asRecord(record.dealer_channel_plan_json),
    policy_decision_json: asRecord(record.policy_decision_json),
    forbidden_side_effects_confirmed: record.forbidden_side_effects_confirmed === true,
    side_effect_counts_json: asRecord(record.side_effect_counts_json),
    staged_by_operator_id: asNumber(record.staged_by_operator_id),
    staged_at: asNullableString(record.staged_at),
    expires_at: asNullableString(record.expires_at),
    cancelled_at: asNullableString(record.cancelled_at),
    cancel_reason: asNullableString(record.cancel_reason),
    created_at: asNullableString(record.created_at),
    updated_at: asNullableString(record.updated_at),
  };
}

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}

function asNumber(value: unknown) {
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}

function asNullableString(value: unknown) {
  return typeof value === "string" ? value : null;
}

function vehicleLabel(summary: Record<string, unknown>) {
  const parts = [summary.year_range ?? summary.year, summary.make, summary.model, summary.trim]
    .filter((value) => value !== null && value !== undefined && String(value).trim())
    .map(String);
  return parts.join(" ") || "Vehicle request";
}

function formatStatus(value: string) {
  return value.replaceAll("_", " ");
}

function statusBadgeClassName(status: string) {
  const base = "inline-flex shrink-0 rounded-full border px-3 py-1 text-xs font-semibold capitalize";
  if (["sent", "approved", "paid", "ready"].includes(status)) {
    return `${base} border-emerald-200 bg-emerald-50 text-emerald-700`;
  }
  if (
    status.includes("blocked") ||
    ["cancelled", "expired", "failed", "rejected"].includes(status)
  ) {
    return `${base} border-amber-200 bg-amber-50 text-amber-700`;
  }
  return `${base} border-sky-200 bg-sky-50 text-sky-700`;
}

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(getApiUrl(path), {
    credentials: "same-origin",
    ...init,
  });
  if (!response.ok) {
    const payload = (await response.json().catch(() => null)) as { detail?: string } | null;
    throw new Error(payload?.detail ?? `Request failed with status ${response.status}`);
  }
  return (await response.json()) as T;
}
