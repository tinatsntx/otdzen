"use client";

import { useMemo, useState, type ReactNode } from "react";
import { Activity, ClipboardCheck, RefreshCw, Route, ShieldCheck } from "lucide-react";
import LocalTimestamp from "@/components/LocalTimestamp";
import { getApiUrl } from "@/lib/api";
import type {
  AutomationChannelHealthRecord,
  AutomationHealthRecord,
  AutomationRecoveryActionRecord,
} from "@/lib/types";

type OperatorAutomationConsoleProps = {
  initialHealth: AutomationHealthRecord | null;
  initialRecoveryActions: AutomationRecoveryActionRecord[];
};

type ActionFormState = {
  idempotency_key: string;
  action_type: RecoveryActionType;
  channel: string;
  vehicle_request_id: string;
  conversation_id: string;
  dealer_id: string;
  message_id: string;
  operator_note: string;
};

type RecoveryActionType =
  | "refresh_route_strategy"
  | "prepare_email_retry_draft"
  | "prepare_webform_retry_plan"
  | "prepare_sms_followup_plan"
  | "prepare_voice_contact_plan"
  | "prepare_contact_discovery_plan"
  | "wait_for_dealer"
  | "operator_review"
  | "policy_blocked_no_action";

const recoveryActions: Array<{
  value: RecoveryActionType;
  label: string;
  behavior: string;
  mode: "executes" | "prepare" | "plan" | "record";
}> = [
  {
    value: "refresh_route_strategy",
    label: "refresh_route_strategy",
    behavior: "executes safely; no dealer contact",
    mode: "executes",
  },
  {
    value: "prepare_email_retry_draft",
    label: "prepare_email_retry_draft",
    behavior: "prepares/checks only; no production send",
    mode: "prepare",
  },
  {
    value: "prepare_webform_retry_plan",
    label: "prepare_webform_retry_plan",
    behavior: "plan only",
    mode: "plan",
  },
  {
    value: "prepare_sms_followup_plan",
    label: "prepare_sms_followup_plan",
    behavior: "plan only",
    mode: "plan",
  },
  {
    value: "prepare_voice_contact_plan",
    label: "prepare_voice_contact_plan",
    behavior: "plan only",
    mode: "plan",
  },
  {
    value: "prepare_contact_discovery_plan",
    label: "prepare_contact_discovery_plan",
    behavior: "plan only",
    mode: "plan",
  },
  {
    value: "wait_for_dealer",
    label: "wait_for_dealer",
    behavior: "record-only",
    mode: "record",
  },
  {
    value: "operator_review",
    label: "operator_review",
    behavior: "record-only",
    mode: "record",
  },
  {
    value: "policy_blocked_no_action",
    label: "policy_blocked_no_action",
    behavior: "record-only",
    mode: "record",
  },
];

const channels = ["", "email", "webform", "sms", "voice", "contact_discovery"];

const inputClassName =
  "w-full rounded-xl border border-[var(--border-soft)] bg-white px-4 py-3 text-[var(--brand-navy)] placeholder:text-[var(--slate-cool)] transition focus:border-[rgba(18,181,203,0.65)] focus:outline-none focus:ring-4 focus:ring-[rgba(18,181,203,0.12)]";
const tableHeaderClassName =
  "hidden gap-3 bg-[var(--surface-faint)] px-4 py-3 text-xs font-semibold uppercase tracking-[0.12em] text-[var(--brand-slate)] lg:grid";
const tableRowClassName =
  "grid grid-cols-1 gap-3 border-t border-[var(--border-soft)] px-4 py-4 text-sm text-[var(--brand-slate)] lg:py-3";
const healthGridClassName =
  "lg:grid-cols-[minmax(0,1.1fr)_minmax(0,0.9fr)_minmax(0,0.8fr)_minmax(0,0.8fr)_minmax(0,0.8fr)_minmax(0,1fr)]";
const recoveryGridClassName =
  "lg:grid-cols-[minmax(0,1fr)_minmax(0,0.7fr)_minmax(0,1fr)_minmax(0,0.8fr)_minmax(0,1.3fr)_minmax(0,0.9fr)]";
const mobileCellLabelClassName =
  "text-[0.68rem] font-semibold uppercase tracking-[0.12em] text-[var(--brand-slate)] lg:hidden";

export default function OperatorAutomationConsole({
  initialHealth,
  initialRecoveryActions,
}: OperatorAutomationConsoleProps) {
  const [globalHealth, setGlobalHealth] = useState(initialHealth);
  const [recoveryActionsList, setRecoveryActionsList] = useState(initialRecoveryActions);
  const [requestLookupId, setRequestLookupId] = useState("");
  const [requestHealth, setRequestHealth] = useState<AutomationHealthRecord | null>(null);
  const [requestLookupStatus, setRequestLookupStatus] = useState<string | null>(null);
  const [actionResult, setActionResult] = useState<AutomationRecoveryActionRecord | null>(null);
  const [actionStatus, setActionStatus] = useState<string | null>(null);
  const [busy, setBusy] = useState<"global" | "request" | "plan" | "action" | null>(null);
  const [form, setForm] = useState<ActionFormState>(() => ({
    idempotency_key: createIdempotencyKey(),
    action_type: "operator_review",
    channel: "",
    vehicle_request_id: "",
    conversation_id: "",
    dealer_id: "",
    message_id: "",
    operator_note: "",
  }));

  const selectedAction = useMemo(
    () => recoveryActions.find((action) => action.value === form.action_type) ?? recoveryActions[0],
    [form.action_type],
  );

  async function refreshGlobalHealth() {
    setBusy("global");
    try {
      const [health, actions] = await Promise.all([fetchJson<AutomationHealthRecord>("/api/admin/automation-health"), fetchRecoveryActions()]);
      setGlobalHealth(health);
      setRecoveryActionsList(actions);
      setActionStatus(null);
    } catch {
      setActionStatus("Automation health could not be refreshed.");
    } finally {
      setBusy(null);
    }
  }

  async function lookupRequestHealth() {
    const requestId = parsePositiveInteger(requestLookupId);
    if (requestId === null) {
      setRequestLookupStatus("Enter a valid vehicle request ID.");
      setRequestHealth(null);
      return;
    }

    setBusy("request");
    setRequestLookupStatus(null);
    try {
      const health = await fetchJson<AutomationHealthRecord>(`/api/vehicle-requests/${requestId}/automation-health`);
      setRequestHealth(health);
      if (!health) {
        setRequestLookupStatus("No request automation health was returned.");
      }
    } catch {
      setRequestHealth(null);
      setRequestLookupStatus("Request automation health could not be loaded.");
    } finally {
      setBusy(null);
    }
  }

  async function runRecoveryPlan() {
    await runRecovery("plan");
  }

  async function runRecoveryAction() {
    await runRecovery("action");
  }

  async function runRecovery(mode: "plan" | "action") {
    const payload = buildRecoveryPayload(form);
    if ("error" in payload) {
      setActionStatus(payload.error);
      return;
    }

    setBusy(mode);
    setActionStatus(null);
    try {
      const action = await fetchJson<AutomationRecoveryActionRecord>(
        mode === "plan" ? "/api/admin/automation-health/recovery-plan" : "/api/admin/automation-health/recovery-actions",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload.body),
        },
      );
      setActionResult(action);
      if (action) {
        setRecoveryActionsList(await fetchRecoveryActions());
        setForm((current) => ({ ...current, idempotency_key: createIdempotencyKey() }));
        setActionStatus(mode === "plan" ? "Dry-run complete. No outbound action performed." : "Recovery action recorded.");
      } else {
        setActionStatus("Recovery endpoint returned no action.");
      }
    } catch {
      setActionStatus("Recovery request failed.");
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="space-y-6">
      <section className="rounded-[1.15rem] border border-[var(--border-soft)] bg-white p-6 shadow-[0_1px_2px_rgba(15,23,42,0.05)] sm:rounded-[1.35rem]">
        <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
              Operator console
            </p>
            <h2 className="mt-2 text-2xl font-semibold text-[var(--brand-navy)]">Channel automation health</h2>
            <p className="mt-2 max-w-3xl text-sm leading-6 text-[var(--brand-slate)]">
              Inspect channel state and use recovery controls that stay policy-bound. No outbound action is performed by dry-run planning.
            </p>
          </div>
          <button
            type="button"
            disabled={busy === "global"}
            onClick={refreshGlobalHealth}
            className="inline-flex items-center justify-center gap-2 rounded-full border border-[var(--border-soft)] bg-white px-4 py-2 text-sm font-medium text-[var(--brand-navy)] transition hover:bg-[var(--surface-mist)] disabled:opacity-50"
          >
            <RefreshCw className="h-4 w-4" />
            Refresh
          </button>
        </div>

        <HealthOverview health={globalHealth} />
      </section>

      <section className="grid gap-6 xl:grid-cols-[0.95fr_1.25fr]">
        <div className="rounded-[1.15rem] border border-[var(--border-soft)] bg-white p-6 shadow-[0_1px_2px_rgba(15,23,42,0.05)] sm:rounded-[1.35rem]">
          <div className="mb-5 flex items-center gap-3">
            <div className="rounded-xl bg-[var(--brand-teal)]/10 p-3 text-[var(--brand-teal)]">
              <Activity className="h-5 w-5" />
            </div>
            <div>
              <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-slate)]">
                Request lookup
              </p>
              <h3 className="text-xl font-semibold text-[var(--brand-navy)]">Request-specific health</h3>
            </div>
          </div>
          <div className="flex flex-col gap-3 sm:flex-row">
            <input
              value={requestLookupId}
              inputMode="numeric"
              onChange={(event) => setRequestLookupId(event.target.value)}
              placeholder="Vehicle request ID"
              className={inputClassName}
            />
            <button
              type="button"
              disabled={busy === "request"}
              onClick={lookupRequestHealth}
              className="inline-flex items-center justify-center gap-2 rounded-xl border border-[var(--brand-navy)] bg-[var(--brand-navy)] px-4 py-3 text-sm font-semibold text-white transition hover:bg-[var(--ink-deep)] disabled:opacity-50"
            >
              <ClipboardCheck className="h-4 w-4" />
              Lookup
            </button>
          </div>
          {requestLookupStatus ? <InlineNote>{requestLookupStatus}</InlineNote> : null}
          <div className="mt-5">
            <HealthOverview health={requestHealth} compact emptyLabel="No request health loaded yet." />
          </div>
        </div>

        <div className="rounded-[1.15rem] border border-[var(--border-soft)] bg-white p-6 shadow-[0_1px_2px_rgba(15,23,42,0.05)] sm:rounded-[1.35rem]">
          <div className="mb-5 flex items-center gap-3">
            <div className="rounded-xl bg-[var(--surface-mist)] p-3 text-[var(--brand-navy)]">
              <Route className="h-5 w-5" />
            </div>
            <div>
              <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-slate)]">
                Recovery controls
              </p>
              <h3 className="text-xl font-semibold text-[var(--brand-navy)]">Dry-run or record a safe action</h3>
            </div>
          </div>

          <div className="grid gap-4 md:grid-cols-2">
            <Field label="Idempotency key" value={form.idempotency_key} onChange={(value) => setFormValue("idempotency_key", value)} />
            <SelectField
              label="Action type"
              value={form.action_type}
              onChange={(value) => setFormValue("action_type", value as RecoveryActionType)}
              options={recoveryActions.map((action) => ({ value: action.value, label: action.label }))}
            />
            <SelectField
              label="Channel"
              value={form.channel}
              onChange={(value) => setFormValue("channel", value)}
              options={channels.map((channel) => ({ value: channel, label: channel || "Auto" }))}
            />
            <Field label="Vehicle request ID" value={form.vehicle_request_id} inputMode="numeric" onChange={(value) => setFormValue("vehicle_request_id", value)} required={false} />
            <Field label="Conversation ID" value={form.conversation_id} inputMode="numeric" onChange={(value) => setFormValue("conversation_id", value)} required={false} />
            <Field label="Dealer ID" value={form.dealer_id} inputMode="numeric" onChange={(value) => setFormValue("dealer_id", value)} required={false} />
            <Field label="Message ID" value={form.message_id} inputMode="numeric" onChange={(value) => setFormValue("message_id", value)} required={false} />
            <Field label="Operator note" value={form.operator_note} onChange={(value) => setFormValue("operator_note", value)} required={false} />
          </div>

          <div className="mt-4 rounded-xl border border-[var(--border-soft)] bg-[var(--surface-faint)] p-4 text-sm leading-6 text-[var(--brand-slate)]">
            <div className="flex flex-wrap items-center gap-2">
              <ModeBadge mode={selectedAction.mode} />
              <span className="min-w-0 break-all font-medium text-[var(--brand-navy)]">{selectedAction.label}:</span>
              <span className="min-w-0 break-words">{selectedAction.behavior}</span>
            </div>
          </div>

          {actionStatus ? <InlineNote>{actionStatus}</InlineNote> : null}

          <div className="mt-5 flex flex-wrap gap-3">
            <button
              type="button"
              disabled={busy === "plan"}
              onClick={runRecoveryPlan}
              className="inline-flex items-center justify-center gap-2 rounded-xl border border-[var(--border-soft)] bg-white px-4 py-3 text-sm font-semibold text-[var(--brand-navy)] transition hover:bg-[var(--surface-mist)] disabled:opacity-50"
            >
              <ShieldCheck className="h-4 w-4 text-[var(--brand-teal)]" />
              Run dry-run
            </button>
            <button
              type="button"
              disabled={busy === "action"}
              onClick={runRecoveryAction}
              className="inline-flex items-center justify-center gap-2 rounded-xl border border-[var(--brand-navy)] bg-[var(--brand-navy)] px-4 py-3 text-sm font-semibold text-white transition hover:bg-[var(--ink-deep)] disabled:opacity-50"
            >
              <ClipboardCheck className="h-4 w-4" />
              Record / prepare action
            </button>
          </div>

          {actionResult ? (
            <div className="mt-5 rounded-xl border border-[var(--border-soft)] bg-white p-4 text-sm leading-6 text-[var(--brand-slate)]">
              <div className="flex flex-wrap items-center gap-2">
                <StatusBadge value={actionResult.status} />
                <span>Action #{actionResult.id}</span>
                <span className="min-w-0 break-all">{actionResult.action_type}</span>
              </div>
              <p className="mt-2 break-words">{actionResult.reason ?? "No reason recorded."}</p>
              {actionResult.result_json?.blocked_reason ? (
                <p className="mt-2 break-words text-rose-700">{String(actionResult.result_json.blocked_reason)}</p>
              ) : null}
            </div>
          ) : null}
        </div>
      </section>

      <section className="rounded-[1.15rem] border border-[var(--border-soft)] bg-white p-6 shadow-[0_1px_2px_rgba(15,23,42,0.05)] sm:rounded-[1.35rem]">
        <div className="mb-5 flex items-center gap-3">
          <div className="rounded-xl bg-[var(--brand-teal)]/10 p-3 text-[var(--brand-teal)]">
            <ClipboardCheck className="h-5 w-5" />
          </div>
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-slate)]">
              Recovery log
            </p>
            <h3 className="text-xl font-semibold text-[var(--brand-navy)]">Recent recovery actions</h3>
          </div>
        </div>
        <RecoveryActionList actions={recoveryActionsList} />
      </section>
    </div>
  );

  function setFormValue<K extends keyof ActionFormState>(key: K, value: ActionFormState[K]) {
    setForm((current) => ({ ...current, [key]: value }));
  }
}

function HealthOverview({
  health,
  compact = false,
  emptyLabel = "Automation health is not available.",
}: {
  health: AutomationHealthRecord | null;
  compact?: boolean;
  emptyLabel?: string;
}) {
  if (!health) {
    return (
      <div className="rounded-xl border border-dashed border-[var(--border-soft)] bg-[var(--surface-faint)] px-5 py-6 text-sm leading-6 text-[var(--brand-slate)]">
        {emptyLabel}
      </div>
    );
  }

  return (
    <div className={compact ? "space-y-4" : "mt-6 space-y-5"}>
      <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,10rem),1fr))] gap-3">
        <Metric label="Scope" value={health.scope} />
        <Metric label="Requests" value={health.request_count} />
        <Metric label="Stuck" value={health.total_stuck_count} tone={health.total_stuck_count > 0 ? "warning" : "neutral"} />
        <Metric label="Policy blocked" value={health.total_policy_blocked_count} tone={health.total_policy_blocked_count > 0 ? "warning" : "neutral"} />
      </div>
      <div className="overflow-hidden rounded-xl border border-[var(--border-soft)]">
        <div className={`${tableHeaderClassName} ${healthGridClassName}`}>
          <span className="min-w-0">Channel</span>
          <span className="min-w-0">Status</span>
          <span className="min-w-0">Pending</span>
          <span className="min-w-0">Blocked</span>
          <span className="min-w-0">Stuck</span>
          <span className="min-w-0">Next action</span>
        </div>
        {health.channels.length === 0 ? (
          <div className="px-4 py-5 text-sm text-[var(--brand-slate)]">No channel records are available.</div>
        ) : (
          health.channels.map((channel) => <HealthRow key={channel.channel} channel={channel} />)
        )}
      </div>
      <p className="text-xs text-[var(--brand-slate)]">
        Generated <LocalTimestamp value={health.generated_at} fallback="just now" />.
      </p>
    </div>
  );
}

function HealthRow({ channel }: { channel: AutomationChannelHealthRecord }) {
  return (
    <div className={`${tableRowClassName} ${healthGridClassName}`}>
      <ResponsiveCell label="Channel">
        <p className="break-words font-semibold text-[var(--brand-navy)]">{formatChannelLabel(channel.channel)}</p>
        <p className="break-words text-xs">{channel.provider ?? "provider unset"}</p>
      </ResponsiveCell>
      <ResponsiveCell label="Status">
        <StatusBadge value={channel.configuration_status} />
        <p className="mt-1 text-xs">{channel.configured === false ? "not configured" : channel.enabled === false ? "disabled" : "enabled"}</p>
      </ResponsiveCell>
      <ResponsiveCell label="Pending">{channel.pending_count}</ResponsiveCell>
      <ResponsiveCell label="Blocked">{channel.blocked_count + channel.policy_blocked_count}</ResponsiveCell>
      <ResponsiveCell label="Stuck">{channel.stuck_count}</ResponsiveCell>
      <ResponsiveCell label="Next action">
        <p className="break-words">{formatMachineLabel(channel.recommended_next_action)}</p>
        {channel.latest_error_reason ? <p className="mt-1 text-xs text-rose-700">{channel.latest_error_reason}</p> : null}
      </ResponsiveCell>
    </div>
  );
}

function RecoveryActionList({ actions }: { actions: AutomationRecoveryActionRecord[] }) {
  if (actions.length === 0) {
    return (
      <div className="rounded-xl border border-dashed border-[var(--border-soft)] bg-[var(--surface-faint)] px-5 py-8 text-sm leading-6 text-[var(--brand-slate)]">
        No recovery actions have been recorded yet.
      </div>
    );
  }

  return (
    <div className="overflow-hidden rounded-xl border border-[var(--border-soft)]">
      <div className={`${tableHeaderClassName} ${recoveryGridClassName}`}>
        <span className="min-w-0">Created</span>
        <span className="min-w-0">Request</span>
        <span className="min-w-0">Action</span>
        <span className="min-w-0">Status</span>
        <span className="min-w-0">Reason</span>
        <span className="min-w-0">Key</span>
      </div>
      {actions.map((action) => (
        <div key={action.id} className={`${tableRowClassName} ${recoveryGridClassName}`}>
          <ResponsiveCell label="Created">
            <LocalTimestamp value={action.created_at} fallback="Unknown" />
          </ResponsiveCell>
          <ResponsiveCell label="Request">{action.vehicle_request_id ?? "-"}</ResponsiveCell>
          <ResponsiveCell label="Action">
            <p className="break-all font-medium text-[var(--brand-navy)]">{action.action_type}</p>
            <p className="break-words text-xs">{action.channel ?? "auto"}</p>
          </ResponsiveCell>
          <ResponsiveCell label="Status">
            <StatusBadge value={action.status} />
          </ResponsiveCell>
          <ResponsiveCell label="Reason" className="break-words">
            {action.reason ?? "-"}
          </ResponsiveCell>
          <ResponsiveCell label="Key">
            <span className="break-all" title={action.idempotency_key}>{shortKey(action.idempotency_key)}</span>
          </ResponsiveCell>
        </div>
      ))}
    </div>
  );
}

function ResponsiveCell({
  label,
  children,
  className = "",
}: {
  label: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <div className={`min-w-0 space-y-1 ${className}`}>
      <p className={mobileCellLabelClassName}>{label}</p>
      <div className="min-w-0">{children}</div>
    </div>
  );
}

function Field({
  label,
  value,
  onChange,
  inputMode,
  required = true,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  inputMode?: "numeric" | "text";
  required?: boolean;
}) {
  return (
    <label className="block space-y-2 text-sm font-medium text-[var(--brand-navy)]">
      <span>{label}</span>
      <input
        required={required}
        value={value}
        inputMode={inputMode}
        onChange={(event) => onChange(event.target.value)}
        className={inputClassName}
      />
    </label>
  );
}

function SelectField({
  label,
  value,
  onChange,
  options,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  options: Array<{ value: string; label: string }>;
}) {
  return (
    <label className="block space-y-2 text-sm font-medium text-[var(--brand-navy)]">
      <span>{label}</span>
      <select value={value} onChange={(event) => onChange(event.target.value)} className={inputClassName}>
        {options.map((option) => (
          <option key={option.value || "auto"} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </label>
  );
}

function InlineNote({ children }: { children: ReactNode }) {
  return (
    <div className="mt-4 rounded-xl border border-[var(--border-soft)] bg-[var(--surface-faint)] px-4 py-3 text-sm leading-6 text-[var(--brand-slate)]">
      {children}
    </div>
  );
}

function Metric({ label, value, tone = "neutral" }: { label: string; value: string | number; tone?: "neutral" | "warning" }) {
  return (
    <div className={`min-w-0 rounded-xl border px-4 py-3 ${tone === "warning" ? "border-amber-200 bg-amber-50" : "border-[var(--border-soft)] bg-[var(--surface-faint)]"}`}>
      <p className="text-xs font-semibold uppercase tracking-[0.12em] text-[var(--brand-slate)]">{label}</p>
      <p className="mt-1 break-words text-lg font-semibold text-[var(--brand-navy)]">{value}</p>
    </div>
  );
}

function StatusBadge({ value }: { value: string }) {
  const normalized = value.toLowerCase();
  const tone =
    normalized.includes("blocked") || normalized.includes("failed")
      ? "border-rose-200 bg-rose-50 text-rose-700"
      : normalized.includes("executed") || normalized.includes("ready")
        ? "border-emerald-200 bg-emerald-50 text-emerald-700"
        : "border-[var(--border-soft)] bg-white text-[var(--brand-slate)]";
  return (
    <span className={`inline-flex max-w-full rounded-full border px-3 py-1 text-left text-xs font-semibold uppercase leading-5 tracking-[0.12em] break-words whitespace-normal ${tone}`}>
      {formatMachineLabel(value)}
    </span>
  );
}

function ModeBadge({ mode }: { mode: "executes" | "prepare" | "plan" | "record" }) {
  const label = {
    executes: "Route refreshed",
    prepare: "Prepare only",
    plan: "Plan only",
    record: "Record-only",
  }[mode];
  return <StatusBadge value={label} />;
}

async function fetchRecoveryActions() {
  return (await fetchJson<AutomationRecoveryActionRecord[]>("/api/admin/automation-health/recovery-actions")) ?? [];
}

async function fetchJson<T>(path: string, init?: RequestInit): Promise<T | null> {
  const response = await fetch(getApiUrl(path), {
    ...init,
    cache: "no-store",
  });
  if (!response.ok) {
    return null;
  }
  return (await response.json()) as T;
}

function buildRecoveryPayload(form: ActionFormState):
  | {
      body: Record<string, unknown>;
    }
  | { error: string } {
  const idempotencyKey = form.idempotency_key.trim();
  if (idempotencyKey.length < 8) {
    return { error: "Idempotency key must be at least 8 characters." };
  }

  const numericFields = {
    vehicle_request_id: parseOptionalPositiveInteger(form.vehicle_request_id, "Vehicle request ID"),
    conversation_id: parseOptionalPositiveInteger(form.conversation_id, "Conversation ID"),
    dealer_id: parseOptionalPositiveInteger(form.dealer_id, "Dealer ID"),
    message_id: parseOptionalPositiveInteger(form.message_id, "Message ID"),
  };
  const invalid = Object.values(numericFields).find((value) => typeof value === "string");
  if (typeof invalid === "string") {
    return { error: invalid };
  }

  return {
    body: {
      idempotency_key: idempotencyKey,
      action_type: form.action_type,
      channel: form.channel || null,
      vehicle_request_id: numericFields.vehicle_request_id,
      conversation_id: numericFields.conversation_id,
      dealer_id: numericFields.dealer_id,
      message_id: numericFields.message_id,
      reason: form.operator_note.trim() || null,
      metadata: {
        source: "operator_automation_console",
      },
    },
  };
}

function parseOptionalPositiveInteger(value: string, label: string): number | null | string {
  if (!value.trim()) {
    return null;
  }
  const parsed = Number.parseInt(value, 10);
  if (!Number.isFinite(parsed) || parsed <= 0 || String(parsed) !== value.trim()) {
    return `${label} must be a positive whole number.`;
  }
  return parsed;
}

function parsePositiveInteger(value: string): number | null {
  const parsed = Number.parseInt(value, 10);
  if (!Number.isFinite(parsed) || parsed <= 0 || String(parsed) !== value.trim()) {
    return null;
  }
  return parsed;
}

function createIdempotencyKey() {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return `operator-${crypto.randomUUID()}`;
  }
  return `operator-${Date.now()}-${Math.round(Math.random() * 100000)}`;
}

function formatChannelLabel(value: string) {
  const labels: Record<string, string> = {
    contact_discovery: "Contact discovery / live chat",
    sms: "SMS",
  };
  return labels[value] ?? formatMachineLabel(value);
}

function formatMachineLabel(value: string) {
  return value.replace(/_/g, " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

function shortKey(value: string) {
  if (value.length <= 16) {
    return value;
  }
  return `${value.slice(0, 10)}...${value.slice(-4)}`;
}
