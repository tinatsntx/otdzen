"use client";

import { useMemo, useState } from "react";
import { Archive, FileText, Filter, Gauge, ListChecks, RefreshCw, Save, ShieldCheck } from "lucide-react";
import LocalTimestamp from "@/components/LocalTimestamp";
import { getApiUrl } from "@/lib/api";
import type {
  LaunchInterestListRecord,
  LaunchInterestEvidenceSnapshotListRecord,
  LaunchInterestEvidenceSnapshotRecord,
  LaunchInterestReleaseCandidateBundleListRecord,
  LaunchInterestReleaseCandidateBundleRecord,
  LaunchInterestQueueItemRecord,
  LaunchInviteApprovalStatus,
  LaunchInterestStatus,
} from "@/lib/types";

type OperatorLaunchInterestQueueProps = {
  initialQueue: LaunchInterestListRecord | null;
};

type FilterState = {
  status: LaunchInterestStatus | "all";
  packageId: string;
  state: string;
  timing: string;
};

type DraftState = {
  status: LaunchInterestStatus;
  internal_note: string;
  invite_approval_status: LaunchInviteApprovalStatus;
  invite_approval_note: string;
};

const statusOptions: Array<{ value: LaunchInterestStatus | "all"; label: string }> = [
  { value: "all", label: "All" },
  { value: "new", label: "New" },
  { value: "reviewed", label: "Reviewed" },
  { value: "invited", label: "Invited" },
  { value: "waitlisted", label: "Waitlisted" },
  { value: "archived", label: "Archived" },
];

const editableStatusOptions = statusOptions.filter(
  (option): option is { value: LaunchInterestStatus; label: string } => option.value !== "all",
);

const inviteApprovalOptions: Array<{ value: LaunchInviteApprovalStatus; label: string }> = [
  { value: "not_reviewed", label: "Not reviewed" },
  { value: "approved_for_future_send", label: "Approve preview" },
  { value: "needs_revision", label: "Needs revision" },
  { value: "blocked", label: "Blocked" },
];

export default function OperatorLaunchInterestQueue({
  initialQueue,
}: OperatorLaunchInterestQueueProps) {
  const [queue, setQueue] = useState(initialQueue);
  const [filters, setFilters] = useState<FilterState>({
    status: "all",
    packageId: "",
    state: "",
    timing: "",
  });
  const [drafts, setDrafts] = useState<Record<number, DraftState>>({});
  const [snapshotsByInterest, setSnapshotsByInterest] = useState<
    Record<number, LaunchInterestEvidenceSnapshotRecord[]>
  >({});
  const [snapshotLoadedByInterest, setSnapshotLoadedByInterest] = useState<Record<number, boolean>>({});
  const [snapshotBusyByInterest, setSnapshotBusyByInterest] = useState<Record<number, boolean>>({});
  const [bundlesByInterest, setBundlesByInterest] = useState<
    Record<number, LaunchInterestReleaseCandidateBundleRecord[]>
  >({});
  const [bundleLoadedByInterest, setBundleLoadedByInterest] = useState<Record<number, boolean>>({});
  const [bundleBusyByInterest, setBundleBusyByInterest] = useState<Record<number, boolean>>({});
  const [busy, setBusy] = useState(false);
  const [savingId, setSavingId] = useState<number | null>(null);
  const [notice, setNotice] = useState<string | null>(
    initialQueue ? null : "Founding access queue could not be loaded.",
  );

  const submissions = useMemo(() => queue?.submissions ?? [], [queue]);
  const hasRows = submissions.length > 0;
  const packageLabels = useMemo(
    () => Array.from(new Set(submissions.map((item) => formatPackage(item.package_id)))).sort(),
    [submissions],
  );

  async function loadQueue(nextFilters: FilterState = filters) {
    setBusy(true);
    setNotice(null);

    const params = new URLSearchParams();
    if (nextFilters.status !== "all") {
      params.set("status", nextFilters.status);
    }
    if (nextFilters.packageId.trim()) {
      params.set("package_id", nextFilters.packageId.trim());
    }
    if (nextFilters.state.trim()) {
      params.set("state", nextFilters.state.trim());
    }
    if (nextFilters.timing.trim()) {
      params.set("timing", nextFilters.timing.trim());
    }
    params.set("limit", "50");

    try {
      const response = await fetch(getApiUrl(`/api/admin/launch-interest?${params.toString()}`), {
        cache: "no-store",
        credentials: "same-origin",
      });

      if (!response.ok) {
        throw new Error(`Launch interest queue returned ${response.status}`);
      }

      const nextQueue = (await response.json()) as LaunchInterestListRecord;
      setQueue(nextQueue);
      setDrafts((current) => pruneDrafts(current, nextQueue.submissions));
      setSnapshotsByInterest((current) => pruneSnapshotLists(current, nextQueue.submissions));
      setSnapshotLoadedByInterest((current) => pruneBooleanState(current, nextQueue.submissions));
      setSnapshotBusyByInterest((current) => pruneBooleanState(current, nextQueue.submissions));
      setBundlesByInterest((current) => pruneBundleLists(current, nextQueue.submissions));
      setBundleLoadedByInterest((current) => pruneBooleanState(current, nextQueue.submissions));
      setBundleBusyByInterest((current) => pruneBooleanState(current, nextQueue.submissions));
    } catch {
      setNotice("Launch interest queue could not be refreshed.");
    } finally {
      setBusy(false);
    }
  }

  function updateFilters(patch: Partial<FilterState>) {
    setFilters((current) => ({ ...current, ...patch }));
  }

  function getDraft(item: LaunchInterestQueueItemRecord): DraftState {
    return drafts[item.id] ?? {
      status: item.status,
      internal_note: item.internal_note ?? "",
      invite_approval_status: item.invite_approval_status,
      invite_approval_note: item.invite_approval_note ?? "",
    };
  }

  function updateDraft(item: LaunchInterestQueueItemRecord, patch: Partial<DraftState>) {
    setDrafts((current) => ({
      ...current,
      [item.id]: {
        ...getDraft(item),
        ...patch,
      },
    }));
  }

  async function saveItem(item: LaunchInterestQueueItemRecord) {
    const draft = getDraft(item);
    setSavingId(item.id);
    setNotice(null);

    try {
      const response = await fetch(getApiUrl(`/api/admin/launch-interest/${item.id}`), {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        credentials: "same-origin",
        body: JSON.stringify({
          status: draft.status,
          internal_note: draft.internal_note.trim() ? draft.internal_note : null,
          invite_approval_status: draft.invite_approval_status,
          invite_approval_note: draft.invite_approval_note.trim() ? draft.invite_approval_note : null,
        }),
      });

      if (!response.ok) {
        throw new Error(`Launch interest update returned ${response.status}`);
      }

      const updated = (await response.json()) as LaunchInterestQueueItemRecord;
      setQueue((current) =>
        current
          ? {
              ...current,
              submissions: current.submissions.map((submission) =>
                submission.id === updated.id ? updated : submission,
              ),
            }
          : current,
      );
      setDrafts((current) => ({
        ...current,
        [updated.id]: {
          status: updated.status,
          internal_note: updated.internal_note ?? "",
          invite_approval_status: updated.invite_approval_status,
          invite_approval_note: updated.invite_approval_note ?? "",
        },
      }));
      setNotice("Launch interest review status saved. Invite approval remains future-send only.");
    } catch {
      setNotice("Launch interest review status could not be saved.");
    } finally {
      setSavingId(null);
    }
  }

  async function loadEvidenceSnapshots(item: LaunchInterestQueueItemRecord) {
    setSnapshotBusy(item.id, true);
    setNotice(null);

    try {
      const response = await fetch(
        getApiUrl(`/api/admin/launch-interest-evidence-snapshots?launch_interest_id=${item.id}`),
        {
          cache: "no-store",
          credentials: "same-origin",
        },
      );

      if (!response.ok) {
        throw new Error(`Launch interest evidence snapshots returned ${response.status}`);
      }

      const payload = (await response.json()) as LaunchInterestEvidenceSnapshotListRecord;
      setSnapshotsByInterest((current) => ({ ...current, [item.id]: payload.snapshots }));
      setSnapshotLoadedByInterest((current) => ({ ...current, [item.id]: true }));
    } catch {
      setNotice("Evidence snapshots could not be loaded.");
    } finally {
      setSnapshotBusy(item.id, false);
    }
  }

  async function createEvidenceSnapshot(item: LaunchInterestQueueItemRecord) {
    setSnapshotBusy(item.id, true);
    setNotice(null);

    try {
      const response = await fetch(getApiUrl(`/api/admin/launch-interest/${item.id}/evidence-snapshots`), {
        method: "POST",
        credentials: "same-origin",
      });

      if (!response.ok) {
        throw new Error(`Launch interest evidence snapshot returned ${response.status}`);
      }

      const snapshot = (await response.json()) as LaunchInterestEvidenceSnapshotRecord;
      setSnapshotsByInterest((current) => ({
        ...current,
        [item.id]: upsertSnapshot(current[item.id] ?? [], snapshot),
      }));
      setSnapshotLoadedByInterest((current) => ({ ...current, [item.id]: true }));
      setNotice("Immutable no-send evidence snapshot saved.");
    } catch {
      setNotice("Evidence snapshot could not be saved.");
    } finally {
      setSnapshotBusy(item.id, false);
    }
  }

  async function loadReleaseCandidateBundles(item: LaunchInterestQueueItemRecord) {
    setBundleBusy(item.id, true);
    setNotice(null);

    try {
      const response = await fetch(
        getApiUrl(`/api/admin/launch-interest-release-candidate-bundles?launch_interest_id=${item.id}`),
        {
          cache: "no-store",
          credentials: "same-origin",
        },
      );

      if (!response.ok) {
        throw new Error(`Launch interest release candidate bundles returned ${response.status}`);
      }

      const payload = (await response.json()) as LaunchInterestReleaseCandidateBundleListRecord;
      setBundlesByInterest((current) => ({ ...current, [item.id]: payload.bundles }));
      setBundleLoadedByInterest((current) => ({ ...current, [item.id]: true }));
    } catch {
      setNotice("Release candidate bundles could not be loaded.");
    } finally {
      setBundleBusy(item.id, false);
    }
  }

  async function createReleaseCandidateBundle(item: LaunchInterestQueueItemRecord) {
    setBundleBusy(item.id, true);
    setNotice(null);

    try {
      const response = await fetch(getApiUrl(`/api/admin/launch-interest/${item.id}/release-candidate-bundles`), {
        method: "POST",
        credentials: "same-origin",
      });

      if (!response.ok) {
        throw new Error(`Launch interest release candidate bundle returned ${response.status}`);
      }

      const bundle = (await response.json()) as LaunchInterestReleaseCandidateBundleRecord;
      setBundlesByInterest((current) => ({
        ...current,
        [item.id]: upsertBundle(current[item.id] ?? [], bundle),
      }));
      setBundleLoadedByInterest((current) => ({ ...current, [item.id]: true }));
      setNotice("Release candidate bundle saved as an immutable review artifact.");
    } catch {
      setNotice("Release candidate bundle could not be saved.");
    } finally {
      setBundleBusy(item.id, false);
    }
  }

  function setSnapshotBusy(interestId: number, isBusy: boolean) {
    setSnapshotBusyByInterest((current) => ({ ...current, [interestId]: isBusy }));
  }

  function setBundleBusy(interestId: number, isBusy: boolean) {
    setBundleBusyByInterest((current) => ({ ...current, [interestId]: isBusy }));
  }

  return (
    <section className="space-y-5 rounded-[1.15rem] border border-[var(--border-soft)] bg-white p-6 shadow-[0_1px_2px_rgba(15,23,42,0.05)] sm:rounded-[1.35rem]">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
            Launch interest
          </p>
          <h2 className="mt-2 text-2xl font-semibold text-[var(--brand-navy)]">
            Founding access queue
          </h2>
          <p className="mt-2 max-w-3xl text-sm leading-6 text-[var(--brand-slate)]">
            Review status, Launch Readiness Score, and Readiness Reasons for founding access submissions. Readiness is informational only; this Priority Queue has No automation, No notifications, No email generation, No queue execution, no payment collection, no checkout, and no dealer outreach.
          </p>
        </div>
        <button
          type="button"
          onClick={() => loadQueue()}
          disabled={busy}
          className="inline-flex items-center justify-center gap-2 rounded-full border border-[var(--border-soft)] bg-white px-4 py-2 text-sm font-medium text-[var(--brand-navy)] transition hover:bg-[var(--surface-mist)] disabled:opacity-50"
        >
          <RefreshCw className="h-4 w-4" />
          Refresh
        </button>
      </div>

      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-5">
        <SafetyChip label="No payment collection" enabled={queue?.no_payment_collected ?? true} />
        <SafetyChip label="No subscription started" enabled={queue?.no_subscription_started ?? true} />
        <SafetyChip label="No checkout session" enabled={queue?.no_checkout_session_created ?? true} />
        <SafetyChip label="No outbound email" enabled={queue?.no_outbound_email_started ?? true} />
        <SafetyChip label="No dealer outreach" enabled={queue?.no_dealer_outreach_started ?? true} />
      </div>

      <div className="rounded-xl border border-[var(--border-soft)] bg-[var(--surface-faint)] p-4">
        <div className="mb-3 flex items-center gap-2 text-sm font-semibold text-[var(--brand-navy)]">
          <Filter className="h-4 w-4 text-[var(--brand-teal)]" />
          Filters
        </div>
        <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-[0.9fr_1fr_0.8fr_1fr_auto]">
          <label className="text-sm font-medium text-[var(--brand-navy)]">
            Review status
            <select
              value={filters.status}
              onChange={(event) => updateFilters({ status: event.target.value as FilterState["status"] })}
              className="mt-2 w-full rounded-lg border border-[var(--border-soft)] bg-white px-3 py-2 text-sm text-[var(--brand-navy)] outline-none focus:border-[var(--brand-teal)]"
            >
              {statusOptions.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </label>
          <TextFilter
            label="Package"
            value={filters.packageId}
            placeholder="autopilot_buy"
            onChange={(value) => updateFilters({ packageId: value })}
          />
          <TextFilter
            label="State"
            value={filters.state}
            placeholder="TX"
            onChange={(value) => updateFilters({ state: value })}
          />
          <TextFilter
            label="Timing"
            value={filters.timing}
            placeholder="This month"
            onChange={(value) => updateFilters({ timing: value })}
          />
          <button
            type="button"
            onClick={() => loadQueue()}
            disabled={busy}
            className="mt-6 inline-flex h-10 items-center justify-center gap-2 rounded-lg border border-[var(--brand-navy)] bg-[var(--brand-navy)] px-4 text-sm font-semibold text-white transition hover:bg-[var(--ink-deep)] disabled:opacity-50 xl:mt-7"
          >
            Apply
          </button>
        </div>
        {packageLabels.length > 0 ? (
          <p className="mt-3 text-xs leading-5 text-[var(--brand-slate)]">
            Visible packages: {packageLabels.join(", ")}
          </p>
        ) : null}
      </div>

      {notice ? <InlineNote>{notice}</InlineNote> : null}

      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[var(--border-soft)] bg-white px-5 py-4">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.12em] text-[var(--brand-slate)]">
            Priority Queue
          </p>
          <p className="mt-1 text-2xl font-semibold tabular-nums text-[var(--brand-navy)]">
            {formatNumber(queue?.total_count ?? 0)}
          </p>
        </div>
        <div className="text-right text-sm leading-6 text-[var(--brand-slate)]">
          <p>Generated</p>
          <p className="font-semibold text-[var(--brand-navy)]">
            <LocalTimestamp value={queue?.generated_at ?? null} fallback="Not loaded" />
          </p>
        </div>
      </div>

      {!hasRows ? (
        <div className="rounded-xl border border-dashed border-[var(--border-soft)] bg-[var(--surface-faint)] px-5 py-8 text-sm leading-6 text-[var(--brand-slate)]">
          No founding access submissions match the current filters.
        </div>
      ) : (
        <div className="space-y-4">
          {submissions.map((submission) => (
            <QueueItem
              key={submission.id}
              item={submission}
              draft={getDraft(submission)}
              saving={savingId === submission.id}
              snapshots={snapshotsByInterest[submission.id] ?? []}
              snapshotsLoaded={snapshotLoadedByInterest[submission.id] ?? false}
              snapshotsBusy={snapshotBusyByInterest[submission.id] ?? false}
              bundles={bundlesByInterest[submission.id] ?? []}
              bundlesLoaded={bundleLoadedByInterest[submission.id] ?? false}
              bundlesBusy={bundleBusyByInterest[submission.id] ?? false}
              onDraftChange={(patch) => updateDraft(submission, patch)}
              onSave={() => saveItem(submission)}
              onLoadSnapshots={() => loadEvidenceSnapshots(submission)}
              onCreateSnapshot={() => createEvidenceSnapshot(submission)}
              onLoadBundles={() => loadReleaseCandidateBundles(submission)}
              onCreateBundle={() => createReleaseCandidateBundle(submission)}
            />
          ))}
        </div>
      )}
    </section>
  );
}

function QueueItem({
  item,
  draft,
  saving,
  snapshots,
  snapshotsLoaded,
  snapshotsBusy,
  bundles,
  bundlesLoaded,
  bundlesBusy,
  onDraftChange,
  onSave,
  onLoadSnapshots,
  onCreateSnapshot,
  onLoadBundles,
  onCreateBundle,
}: {
  item: LaunchInterestQueueItemRecord;
  draft: DraftState;
  saving: boolean;
  snapshots: LaunchInterestEvidenceSnapshotRecord[];
  snapshotsLoaded: boolean;
  snapshotsBusy: boolean;
  bundles: LaunchInterestReleaseCandidateBundleRecord[];
  bundlesLoaded: boolean;
  bundlesBusy: boolean;
  onDraftChange: (patch: Partial<DraftState>) => void;
  onSave: () => void;
  onLoadSnapshots: () => void;
  onCreateSnapshot: () => void;
  onLoadBundles: () => void;
  onCreateBundle: () => void;
}) {
  return (
    <article className="rounded-xl border border-[var(--border-soft)] bg-white p-5">
      <div className="grid gap-4 xl:grid-cols-[1.2fr_1fr_1.1fr]">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <span className={statusBadgeClassName(item.status)}>{formatStatus(item.status)}</span>
            <span className={readinessBadgeClassName(item.launch_ready)}>
              {item.launch_ready ? "Launch Ready" : "Not Launch Ready"}
            </span>
            {item.duplicate_update_recorded ? (
              <span className="rounded-full border border-[var(--border-soft)] bg-[var(--surface-faint)] px-3 py-1 text-xs font-semibold uppercase tracking-[0.12em] text-[var(--brand-slate)]">
                Idempotent update
              </span>
            ) : null}
          </div>
          <h3 className="mt-3 text-lg font-semibold text-[var(--brand-navy)]">
            {formatPackage(item.package_id)}
          </h3>
          <dl className="mt-3 grid gap-2 text-sm leading-6 text-[var(--brand-slate)] sm:grid-cols-2">
            <Metric label="Contact" value={item.masked_email} />
            <Metric label="Location" value={item.location_label} />
            <Metric label="Vehicle" value={formatVehicle(item)} />
            <Metric label="Timing" value={item.timing || "Not specified"} />
          </dl>
          <ReadinessPanel item={item} />
        </div>

        <div className="space-y-3">
          <label className="block text-sm font-medium text-[var(--brand-navy)]">
            Review status
            <select
              value={draft.status}
              onChange={(event) => onDraftChange({ status: event.target.value as LaunchInterestStatus })}
              className="mt-2 w-full rounded-lg border border-[var(--border-soft)] bg-white px-3 py-2 text-sm text-[var(--brand-navy)] outline-none focus:border-[var(--brand-teal)]"
            >
              {editableStatusOptions.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </label>
          <div className="rounded-lg bg-[var(--surface-faint)] px-3 py-2 text-xs leading-5 text-[var(--brand-slate)]">
            Reviewed: <LocalTimestamp value={item.reviewed_at} fallback="Not recorded" />
          </div>
          <div className="rounded-lg bg-[var(--surface-faint)] px-3 py-2 text-xs leading-5 text-[var(--brand-slate)]">
            Updated: <LocalTimestamp value={item.updated_at || item.created_at} fallback="Unknown" />
          </div>
          <label className="block text-sm font-medium text-[var(--brand-navy)]">
            Invite approval gate
            <select
              value={draft.invite_approval_status}
              onChange={(event) =>
                onDraftChange({ invite_approval_status: event.target.value as LaunchInviteApprovalStatus })
              }
              className="mt-2 w-full rounded-lg border border-[var(--border-soft)] bg-white px-3 py-2 text-sm text-[var(--brand-navy)] outline-none focus:border-[var(--brand-teal)]"
            >
              {inviteApprovalOptions.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </label>
          <div className="rounded-lg bg-[var(--surface-faint)] px-3 py-2 text-xs leading-5 text-[var(--brand-slate)]">
            <div className="font-semibold text-[var(--brand-navy)]">Future-send approval only</div>
            <div>
              Approval reviewed:{" "}
              <LocalTimestamp value={item.invite_approval_reviewed_at} fallback="Not recorded" />
            </div>
            <div>Reviewer: {item.invite_approval_reviewer || "Not recorded"}</div>
          </div>
        </div>

        <div className="space-y-3">
          <label className="block text-sm font-medium text-[var(--brand-navy)]">
            Internal notes
            <textarea
              value={draft.internal_note}
              maxLength={2000}
              onChange={(event) => onDraftChange({ internal_note: event.target.value })}
              className="mt-2 min-h-28 w-full resize-y rounded-lg border border-[var(--border-soft)] bg-white px-3 py-2 text-sm leading-6 text-[var(--brand-navy)] outline-none focus:border-[var(--brand-teal)]"
              placeholder="Operator note for manual review"
            />
          </label>
          <label className="block text-sm font-medium text-[var(--brand-navy)]">
            Invite approval note
            <textarea
              value={draft.invite_approval_note}
              maxLength={1000}
              onChange={(event) => onDraftChange({ invite_approval_note: event.target.value })}
              className="mt-2 min-h-20 w-full resize-y rounded-lg border border-[var(--border-soft)] bg-white px-3 py-2 text-sm leading-6 text-[var(--brand-navy)] outline-none focus:border-[var(--brand-teal)]"
              placeholder="Reason for approval, revision, or block"
            />
          </label>
          <div className="flex items-center justify-between gap-3">
            <span className="text-xs leading-5 text-[var(--brand-slate)]">
              Notes {formatNumber(draft.internal_note.length)} / 2,000; approval{" "}
              {formatNumber(draft.invite_approval_note.length)} / 1,000
            </span>
            <button
              type="button"
              onClick={onSave}
              disabled={saving}
              className="inline-flex items-center justify-center gap-2 rounded-lg border border-[var(--brand-navy)] bg-[var(--brand-navy)] px-4 py-2 text-sm font-semibold text-white transition hover:bg-[var(--ink-deep)] disabled:opacity-50"
            >
              <Save className="h-4 w-4" />
              Save
            </button>
          </div>
        </div>
      </div>
      <InviteApprovalGatePanel item={item} />
      <EvidenceSnapshotPanel
        snapshots={snapshots}
        loaded={snapshotsLoaded}
        busy={snapshotsBusy}
        onLoad={onLoadSnapshots}
        onCreate={onCreateSnapshot}
      />
      <ReleaseCandidateBundlePanel
        bundles={bundles}
        loaded={bundlesLoaded}
        busy={bundlesBusy}
        onLoad={onLoadBundles}
        onCreate={onCreateBundle}
      />
      <PrepPackPanel item={item} />
      <InviteTemplatePanel item={item} />
    </article>
  );
}

function EvidenceSnapshotPanel({
  snapshots,
  loaded,
  busy,
  onLoad,
  onCreate,
}: {
  snapshots: LaunchInterestEvidenceSnapshotRecord[];
  loaded: boolean;
  busy: boolean;
  onLoad: () => void;
  onCreate: () => void;
}) {
  return (
    <div className="mt-4 rounded-lg border border-[var(--border-soft)] bg-white p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.12em] text-[var(--brand-slate)]">
            <Archive className="h-3.5 w-3.5 text-[var(--brand-teal)]" />
            Founding Access Invite Evidence Snapshot
          </div>
          <p className="mt-2 max-w-4xl text-sm leading-6 text-[var(--brand-slate)]">
            Immutable no-send evidence snapshot.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={onLoad}
            disabled={busy}
            className="inline-flex items-center justify-center gap-2 rounded-lg border border-[var(--border-soft)] bg-white px-3 py-2 text-sm font-semibold text-[var(--brand-navy)] transition hover:bg-[var(--surface-mist)] disabled:opacity-50"
          >
            <RefreshCw className="h-4 w-4" />
            View snapshots
          </button>
          <button
            type="button"
            onClick={onCreate}
            disabled={busy}
            className="inline-flex items-center justify-center gap-2 rounded-lg border border-[var(--brand-navy)] bg-[var(--brand-navy)] px-3 py-2 text-sm font-semibold text-white transition hover:bg-[var(--ink-deep)] disabled:opacity-50"
          >
            <Archive className="h-4 w-4" />
            Create snapshot
          </button>
        </div>
      </div>

      <div className="mt-4 flex flex-wrap gap-2">
        <SafetyStatusPill label="Read only" enabled />
        <SafetyStatusPill label="Immutable" enabled />
        <SafetyStatusPill label="Privacy safe" enabled />
        <SafetyStatusPill label="No outbound actions" enabled />
        <SafetyStatusPill label="No checkout/payment" enabled />
        <SafetyStatusPill label="No dealer outreach" enabled />
      </div>

      {loaded && snapshots.length === 0 ? (
        <p className="mt-4 rounded-lg border border-dashed border-[var(--border-soft)] bg-[var(--surface-faint)] px-3 py-2 text-sm leading-6 text-[var(--brand-slate)]">
          No evidence snapshots saved for this submission.
        </p>
      ) : null}

      {snapshots.length > 0 ? (
        <div className="mt-4 space-y-3">
          {snapshots.map((snapshot) => (
            <div
              key={snapshot.id}
              className="rounded-lg border border-[var(--border-soft)] bg-[var(--surface-faint)] px-3 py-3"
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <p className="text-sm font-semibold text-[var(--brand-navy)]">
                    Snapshot {formatNumber(snapshot.id)}
                  </p>
                  <p className="mt-1 break-all text-xs leading-5 text-[var(--brand-slate)]">
                    {snapshot.snapshot_key}
                  </p>
                </div>
                <span className={readinessBadgeClassName(!snapshot.stale_readiness)}>
                  {snapshot.stale_readiness ? "Stale state" : "Current state"}
                </span>
              </div>
              <div className="mt-3 grid gap-3 lg:grid-cols-4">
                <PrepMetric label="Created" value={formatTimestampText(snapshot.created_at)} />
                <PrepMetric label="Status" value={formatStatus(snapshot.status)} />
                <PrepMetric
                  label="Approval"
                  value={formatInviteApprovalStatus(snapshot.invite_approval_status)}
                />
                <PrepMetric label="Fingerprint" value={formatFingerprint(snapshot.fingerprint)} />
              </div>
              <div className="mt-3 flex flex-wrap gap-2">
                <SafetyStatusPill label={`Readiness ${formatNumber(snapshot.launch_readiness_score)}/100`} enabled={snapshot.launch_ready} />
                <SafetyStatusPill label="Immutable" enabled={snapshot.immutable} />
                <SafetyStatusPill label="Privacy safe" enabled={snapshot.privacy_safe} />
                <SafetyStatusPill label="No invite sent" enabled={snapshot.no_invite_sent} />
                <SafetyStatusPill label="No email draft" enabled={snapshot.no_email_draft_created} />
                <SafetyStatusPill label="No provider call" enabled={snapshot.no_email_provider_called} />
                <SafetyStatusPill label="No notification" enabled={snapshot.no_notification_created} />
                <SafetyStatusPill label="No queue execution" enabled={snapshot.no_queue_execution} />
                <SafetyStatusPill label="No checkout/payment" enabled={snapshot.no_checkout_started && snapshot.no_payment_collected} />
                <SafetyStatusPill label="No dealer outreach" enabled={snapshot.no_dealer_outreach_started} />
                <SafetyStatusPill label="No Stripe runtime" enabled={snapshot.no_stripe_runtime_used} />
              </div>
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
}

function ReleaseCandidateBundlePanel({
  bundles,
  loaded,
  busy,
  onLoad,
  onCreate,
}: {
  bundles: LaunchInterestReleaseCandidateBundleRecord[];
  loaded: boolean;
  busy: boolean;
  onLoad: () => void;
  onCreate: () => void;
}) {
  return (
    <div className="mt-4 rounded-lg border border-[var(--border-soft)] bg-white p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.12em] text-[var(--brand-slate)]">
            <FileText className="h-3.5 w-3.5 text-[var(--brand-teal)]" />
            Release candidate bundle
          </div>
          <p className="mt-2 max-w-4xl text-sm leading-6 text-[var(--brand-slate)]">
            Immutable review artifact for launch readiness evidence.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={onLoad}
            disabled={busy}
            className="inline-flex items-center justify-center gap-2 rounded-lg border border-[var(--border-soft)] bg-white px-3 py-2 text-sm font-semibold text-[var(--brand-navy)] transition hover:bg-[var(--surface-mist)] disabled:opacity-50"
          >
            <RefreshCw className="h-4 w-4" />
            View bundles
          </button>
          <button
            type="button"
            onClick={onCreate}
            disabled={busy}
            className="inline-flex items-center justify-center gap-2 rounded-lg border border-[var(--brand-navy)] bg-[var(--brand-navy)] px-3 py-2 text-sm font-semibold text-white transition hover:bg-[var(--ink-deep)] disabled:opacity-50"
          >
            <FileText className="h-4 w-4" />
            Create bundle
          </button>
        </div>
      </div>

      <div className="mt-4 flex flex-wrap gap-2">
        <SafetyStatusPill label="Ready for Launch Review" enabled />
        <SafetyStatusPill label="No Send Capability" enabled />
        <SafetyStatusPill label="No Payment Capability" enabled />
        <SafetyStatusPill label="No Dealer Outreach Capability" enabled />
        <SafetyStatusPill label="Immutable" enabled />
        <SafetyStatusPill label="Privacy safe" enabled />
      </div>

      {loaded && bundles.length === 0 ? (
        <p className="mt-4 rounded-lg border border-dashed border-[var(--border-soft)] bg-[var(--surface-faint)] px-3 py-2 text-sm leading-6 text-[var(--brand-slate)]">
          No release candidate bundles saved for this submission.
        </p>
      ) : null}

      {bundles.length > 0 ? (
        <div className="mt-4 space-y-3">
          {bundles.map((bundle) => (
            <div
              key={bundle.id}
              className="rounded-lg border border-[var(--border-soft)] bg-[var(--surface-faint)] px-3 py-3"
            >
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <p className="text-sm font-semibold text-[var(--brand-navy)]">
                    Bundle {formatNumber(bundle.id)}
                  </p>
                  <p className="mt-1 break-all text-xs leading-5 text-[var(--brand-slate)]">
                    {bundle.bundle_key}
                  </p>
                </div>
                <span className={readinessBadgeClassName(!bundle.stale_readiness && !bundle.stale_snapshot)}>
                  {bundle.stale_readiness || bundle.stale_snapshot ? "Stale bundle" : "Current bundle"}
                </span>
              </div>
              <div className="mt-3 grid gap-3 lg:grid-cols-4">
                <PrepMetric label="Created" value={formatTimestampText(bundle.created_at)} />
                <PrepMetric label="Bundle status" value={formatReleaseCandidateStatus(bundle.status)} />
                <PrepMetric label="Approval" value={formatInviteApprovalStatus(bundle.approval_status)} />
                <PrepMetric label="Fingerprint" value={formatFingerprint(bundle.fingerprint)} />
              </div>
              <div className="mt-3 grid gap-3 lg:grid-cols-3">
                <PrepMetric label="Readiness score" value={`${formatNumber(bundle.readiness_score)}/100`} />
                <PrepMetric label="Evidence snapshots" value={formatNumber(bundle.evidence_snapshot_ids.length)} />
                <PrepMetric label="Source updated" value={bundle.source_updated_at ? formatTimestampText(bundle.source_updated_at) : "Unknown"} />
              </div>
              {bundle.blockers_json.length > 0 ? (
                <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50 px-3 py-2">
                  <p className="text-xs font-semibold uppercase tracking-[0.12em] text-amber-900">Bundle blockers</p>
                  <ul className="mt-2 space-y-1 text-sm leading-6 text-amber-950">
                    {bundle.blockers_json.map((blocker) => (
                      <li key={blocker}>{blocker}</li>
                    ))}
                  </ul>
                </div>
              ) : null}
              {bundle.warnings_json.length > 0 ? (
                <div className="mt-3 rounded-lg border border-[var(--border-soft)] bg-white px-3 py-2">
                  <p className="text-xs font-semibold uppercase tracking-[0.12em] text-[var(--brand-slate)]">Bundle warnings</p>
                  <ul className="mt-2 space-y-1 text-sm leading-6 text-[var(--brand-slate)]">
                    {bundle.warnings_json.map((warning) => (
                      <li key={warning}>{warning}</li>
                    ))}
                  </ul>
                </div>
              ) : null}
              <div className="mt-3 flex flex-wrap gap-2">
                <SafetyStatusPill label="Immutable" enabled={bundle.immutable} />
                <SafetyStatusPill label="Privacy safe" enabled={bundle.privacy_safe} />
                <SafetyStatusPill label="No invite sent" enabled={bundle.no_invite_sent} />
                <SafetyStatusPill label="No email generation" enabled={bundle.no_email_draft_created && bundle.no_email_provider_called} />
                <SafetyStatusPill label="No notification" enabled={bundle.no_notification_created} />
                <SafetyStatusPill label="No queue execution" enabled={bundle.no_queue_execution} />
                <SafetyStatusPill label="No checkout/payment" enabled={bundle.no_checkout_started && bundle.no_payment_collected} />
                <SafetyStatusPill label="No dealer outreach" enabled={bundle.no_dealer_outreach_started} />
                <SafetyStatusPill label="No Stripe runtime" enabled={bundle.no_stripe_runtime_used} />
              </div>
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
}

function InviteApprovalGatePanel({ item }: { item: LaunchInterestQueueItemRecord }) {
  return (
    <div className="mt-4 rounded-lg border border-[var(--border-soft)] bg-[var(--surface-faint)] p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.12em] text-[var(--brand-slate)]">
            <ShieldCheck className="h-3.5 w-3.5 text-[var(--brand-teal)]" />
            Founding Access Invite Approval Gate
          </div>
          <p className="mt-2 max-w-4xl text-sm leading-6 text-[var(--brand-slate)]">
            Future-send approval only. Approval state is operator-only and audited; no email sends or notifications are triggered.
          </p>
        </div>
        <span className={inviteApprovalBadgeClassName(item.invite_approval_status)}>
          {formatInviteApprovalStatus(item.invite_approval_status)}
        </span>
      </div>

      <div className="mt-4 grid gap-3 lg:grid-cols-3">
        <PrepMetric label="Approval Status" value={formatInviteApprovalStatus(item.invite_approval_status)} />
        <PrepMetric
          label="Approval Reviewed"
          value={item.invite_approval_reviewed_at ? formatTimestampText(item.invite_approval_reviewed_at) : "Not recorded"}
        />
        <PrepMetric label="Reviewer" value={item.invite_approval_reviewer || "Not recorded"} />
      </div>

      {item.invite_approval_note ? (
        <div className="mt-4 rounded-lg border border-[var(--border-soft)] bg-white px-3 py-2">
          <p className="text-xs font-semibold uppercase tracking-[0.12em] text-[var(--brand-slate)]">
            Approval Note
          </p>
          <p className="mt-1 text-sm leading-6 text-[var(--brand-navy)]">{item.invite_approval_note}</p>
        </div>
      ) : null}

      <div className="mt-4 flex flex-wrap gap-2">
        <SafetyStatusPill label="Future-send approval only" enabled={item.invite_approval_future_send_only} />
        <SafetyStatusPill label="No send triggered" enabled={item.invite_approval_no_send_triggered} />
        <SafetyStatusPill label="No notification created" enabled={item.invite_approval_no_notification_created} />
      </div>
    </div>
  );
}

function InviteTemplatePanel({ item }: { item: LaunchInterestQueueItemRecord }) {
  const template = item.launch_invite_template;

  return (
    <div className="mt-4 rounded-lg border border-[var(--border-soft)] bg-white p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.12em] text-[var(--brand-slate)]">
            <FileText className="h-3.5 w-3.5 text-[var(--brand-teal)]" />
            Founding Access Invite Template
          </div>
          <p className="mt-2 max-w-4xl text-sm leading-6 text-[var(--brand-slate)]">
            Design-gated preview only. Not an email draft. No sending capability exists.
          </p>
        </div>
        <span className="rounded-full border border-cyan-200 bg-cyan-50 px-3 py-1 text-xs font-semibold uppercase tracking-[0.12em] text-cyan-900">
          Preview only
        </span>
      </div>

      <div className="mt-4 grid gap-3 lg:grid-cols-2">
        <PrepMetric label="Invite Subject" value={template.invite_subject} />
        <PrepMetric label="Package Summary" value={template.package_summary} />
        <PrepMetric label="What Happens Next" value={template.what_happens_next} />
        <PrepMetric label="Safety Boundary" value={template.safety_boundary} />
      </div>

      <div className="mt-4 rounded-lg border border-[var(--border-soft)] bg-[var(--surface-faint)] px-3 py-2">
        <p className="text-xs font-semibold uppercase tracking-[0.12em] text-[var(--brand-slate)]">
          Invite Preview
        </p>
        <p className="mt-1 text-sm leading-6 text-[var(--brand-navy)]">{template.invite_preview}</p>
      </div>

      <div className="mt-4">
        <PrepList label="Template inputs" items={template.template_inputs} />
      </div>

      <div className="mt-4 flex flex-wrap gap-2">
        <SafetyStatusPill label="Read only" enabled={template.read_only} />
        <SafetyStatusPill label="Preview only" enabled={template.preview_only} />
        <SafetyStatusPill label="Non editing" enabled={template.non_editing} />
        <SafetyStatusPill label="Non sending" enabled={template.non_sending} />
        <SafetyStatusPill label="Non executing" enabled={template.non_executing} />
        <SafetyStatusPill label="No email draft created" enabled={template.no_email_draft_created} />
        <SafetyStatusPill label="No email provider integration" enabled={template.no_email_provider_integration} />
        <SafetyStatusPill label="No email generation job" enabled={template.no_email_generation_job_created} />
        <SafetyStatusPill label="No notification record" enabled={template.no_notification_record_created} />
        <SafetyStatusPill label="No queue execution" enabled={template.no_queue_execution} />
        <SafetyStatusPill label="No invite sent" enabled={template.no_invite_sent} />
        <SafetyStatusPill label="No checkout started" enabled={template.no_checkout_started} />
        <SafetyStatusPill label="No payment collected" enabled={template.no_payment_collected} />
        <SafetyStatusPill label="No subscription started" enabled={template.no_subscription_started} />
        <SafetyStatusPill label="No dealer outreach started" enabled={template.no_dealer_outreach_started} />
        <SafetyStatusPill label="No Stripe runtime used" enabled={template.no_stripe_runtime_used} />
      </div>
    </div>
  );
}

function PrepPackPanel({ item }: { item: LaunchInterestQueueItemRecord }) {
  const prepPack = item.launch_prep_pack;

  return (
    <div className="mt-4 rounded-lg border border-[var(--border-soft)] bg-[var(--surface-faint)] p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.12em] text-[var(--brand-slate)]">
            <FileText className="h-3.5 w-3.5 text-[var(--brand-teal)]" />
            Invite Prep Summary
          </div>
          <p className="mt-2 max-w-4xl text-sm leading-6 text-[var(--brand-navy)]">
            {prepPack.invite_prep_summary}
          </p>
        </div>
        <span className="rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1 text-xs font-semibold uppercase tracking-[0.12em] text-emerald-800">
          Read only
        </span>
      </div>

      <div className="mt-4 grid gap-3 lg:grid-cols-2">
        <PrepMetric label="Package Interest" value={prepPack.package_interest} />
        <PrepMetric label="Buyer Context" value={prepPack.buyer_context} />
        <PrepMetric label="Recommended Manual Next Step" value={prepPack.recommended_manual_next_step} />
        <PrepMetric label="No Send Safety Status" value={prepPack.no_send_safety_status} />
      </div>

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <PrepList label="Vehicle/timing signals" items={prepPack.vehicle_timing_signals} />
        <PrepList label="Readiness reasons" items={prepPack.readiness_reasons} />
      </div>

      <div className="mt-4 flex flex-wrap gap-2">
        <SafetyStatusPill label="No email draft generated" enabled={prepPack.no_email_draft_generated} />
        <SafetyStatusPill label="No invite sent" enabled={prepPack.no_invite_sent} />
        <SafetyStatusPill label="No checkout started" enabled={prepPack.no_checkout_started} />
        <SafetyStatusPill label="No dealer outreach started" enabled={prepPack.no_dealer_outreach_started} />
      </div>
    </div>
  );
}

function ReadinessPanel({ item }: { item: LaunchInterestQueueItemRecord }) {
  const score = clampReadinessScore(item.launch_readiness_score);

  return (
    <div className="mt-4 rounded-lg border border-[var(--border-soft)] bg-[var(--surface-faint)] p-3">
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.12em] text-[var(--brand-slate)]">
          <Gauge className="h-3.5 w-3.5 text-[var(--brand-teal)]" />
          Launch Readiness Score
        </div>
        <span className="text-sm font-semibold tabular-nums text-[var(--brand-navy)]">
          {formatNumber(score)} / 100
        </span>
      </div>
      <div className="mt-3 h-2 overflow-hidden rounded-full bg-white">
        <div
          className={`h-full rounded-full ${item.launch_ready ? "bg-emerald-600" : "bg-[var(--brand-teal)]"}`}
          style={{ width: `${score}%` }}
        />
      </div>
      <div className="mt-3 flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.12em] text-[var(--brand-slate)]">
        <ListChecks className="h-3.5 w-3.5 text-[var(--brand-teal)]" />
        Readiness Reasons
      </div>
      <ul className="mt-2 flex flex-wrap gap-2">
        {item.launch_readiness_reasons.map((reason) => (
          <li
            key={reason}
            className="rounded-full border border-[var(--border-soft)] bg-white px-2.5 py-1 text-xs font-medium text-[var(--brand-navy)]"
          >
            {reason}
          </li>
        ))}
      </ul>
    </div>
  );
}

function PrepMetric({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg border border-[var(--border-soft)] bg-white px-3 py-2">
      <p className="text-xs font-semibold uppercase tracking-[0.12em] text-[var(--brand-slate)]">
        {label}
      </p>
      <p className="mt-1 text-sm leading-6 text-[var(--brand-navy)]">{value}</p>
    </div>
  );
}

function PrepList({ label, items }: { label: string; items: string[] }) {
  return (
    <div>
      <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.12em] text-[var(--brand-slate)]">
        <ListChecks className="h-3.5 w-3.5 text-[var(--brand-teal)]" />
        {label}
      </div>
      <ul className="mt-2 flex flex-wrap gap-2">
        {items.map((item) => (
          <li
            key={item}
            className="rounded-full border border-[var(--border-soft)] bg-white px-2.5 py-1 text-xs font-medium text-[var(--brand-navy)]"
          >
            {item}
          </li>
        ))}
      </ul>
    </div>
  );
}

function SafetyStatusPill({ label, enabled }: { label: string; enabled: boolean }) {
  return (
    <span
      className={`rounded-full border px-3 py-1 text-xs font-semibold uppercase tracking-[0.12em] ${
        enabled
          ? "border-emerald-200 bg-emerald-50 text-emerald-800"
          : "border-rose-200 bg-rose-50 text-rose-800"
      }`}
    >
      {label}
    </span>
  );
}

function TextFilter({
  label,
  value,
  placeholder,
  onChange,
}: {
  label: string;
  value: string;
  placeholder: string;
  onChange: (value: string) => void;
}) {
  return (
    <label className="text-sm font-medium text-[var(--brand-navy)]">
      {label}
      <input
        value={value}
        placeholder={placeholder}
        onChange={(event) => onChange(event.target.value)}
        className="mt-2 w-full rounded-lg border border-[var(--border-soft)] bg-white px-3 py-2 text-sm text-[var(--brand-navy)] outline-none focus:border-[var(--brand-teal)]"
      />
    </label>
  );
}

function SafetyChip({ label, enabled }: { label: string; enabled: boolean }) {
  return (
    <div className="flex items-center gap-2 rounded-xl border border-[var(--border-soft)] bg-[var(--surface-faint)] px-4 py-3 text-sm font-semibold text-[var(--brand-navy)]">
      <ShieldCheck className={`h-4 w-4 ${enabled ? "text-emerald-700" : "text-rose-700"}`} />
      {label}
    </div>
  );
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.12em] text-[var(--brand-slate)]">
        <FileText className="h-3.5 w-3.5" />
        {label}
      </dt>
      <dd className="mt-1 font-medium text-[var(--brand-navy)]">{value}</dd>
    </div>
  );
}

function InlineNote({ children }: { children: React.ReactNode }) {
  return (
    <div className="rounded-xl border border-[var(--border-soft)] bg-[var(--surface-faint)] px-4 py-3 text-sm leading-6 text-[var(--brand-slate)]">
      {children}
    </div>
  );
}

function pruneDrafts(
  current: Record<number, DraftState>,
  submissions: LaunchInterestQueueItemRecord[],
): Record<number, DraftState> {
  const ids = new Set(submissions.map((submission) => submission.id));
  return Object.fromEntries(Object.entries(current).filter(([id]) => ids.has(Number(id))));
}

function pruneSnapshotLists(
  current: Record<number, LaunchInterestEvidenceSnapshotRecord[]>,
  submissions: LaunchInterestQueueItemRecord[],
): Record<number, LaunchInterestEvidenceSnapshotRecord[]> {
  const ids = new Set(submissions.map((submission) => submission.id));
  return Object.fromEntries(Object.entries(current).filter(([id]) => ids.has(Number(id))));
}

function pruneBundleLists(
  current: Record<number, LaunchInterestReleaseCandidateBundleRecord[]>,
  submissions: LaunchInterestQueueItemRecord[],
): Record<number, LaunchInterestReleaseCandidateBundleRecord[]> {
  const ids = new Set(submissions.map((submission) => submission.id));
  return Object.fromEntries(Object.entries(current).filter(([id]) => ids.has(Number(id))));
}

function pruneBooleanState(
  current: Record<number, boolean>,
  submissions: LaunchInterestQueueItemRecord[],
): Record<number, boolean> {
  const ids = new Set(submissions.map((submission) => submission.id));
  return Object.fromEntries(Object.entries(current).filter(([id]) => ids.has(Number(id))));
}

function upsertSnapshot(
  snapshots: LaunchInterestEvidenceSnapshotRecord[],
  snapshot: LaunchInterestEvidenceSnapshotRecord,
): LaunchInterestEvidenceSnapshotRecord[] {
  const withoutExisting = snapshots.filter((item) => item.id !== snapshot.id);
  return [snapshot, ...withoutExisting].sort((left, right) => right.id - left.id);
}

function upsertBundle(
  bundles: LaunchInterestReleaseCandidateBundleRecord[],
  bundle: LaunchInterestReleaseCandidateBundleRecord,
): LaunchInterestReleaseCandidateBundleRecord[] {
  const withoutExisting = bundles.filter((item) => item.id !== bundle.id);
  return [bundle, ...withoutExisting].sort((left, right) => right.id - left.id);
}

function formatPackage(value: string) {
  return value
    .split("_")
    .filter(Boolean)
    .map((part) => part[0]?.toUpperCase() + part.slice(1))
    .join(" ");
}

function formatVehicle(submission: LaunchInterestQueueItemRecord) {
  if (!submission.vehicle_context_provided) {
    return "Not provided";
  }
  return [submission.vehicle_year, submission.vehicle_make, submission.vehicle_model]
    .filter(Boolean)
    .join(" ");
}

function formatStatus(value: LaunchInterestStatus) {
  return value
    .split("_")
    .filter(Boolean)
    .map((part) => part[0]?.toUpperCase() + part.slice(1))
    .join(" ");
}

function formatInviteApprovalStatus(value: LaunchInviteApprovalStatus) {
  switch (value) {
    case "approved_for_future_send":
      return "Approve preview";
    case "needs_revision":
      return "Needs revision";
    case "blocked":
      return "Blocked";
    default:
      return "Not reviewed";
  }
}

function formatReleaseCandidateStatus(value: string) {
  return value
    .split("_")
    .filter(Boolean)
    .map((part) => part[0]?.toUpperCase() + part.slice(1))
    .join(" ");
}

function formatTimestampText(value: string) {
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) {
    return "Recorded";
  }
  return parsed.toLocaleString();
}

function formatFingerprint(value: string) {
  return value.length > 16 ? `${value.slice(0, 16)}...` : value;
}

function statusBadgeClassName(value: LaunchInterestStatus) {
  const base = "rounded-full border px-3 py-1 text-xs font-semibold uppercase tracking-[0.12em]";
  switch (value) {
    case "invited":
      return `${base} border-emerald-200 bg-emerald-50 text-emerald-800`;
    case "waitlisted":
      return `${base} border-amber-200 bg-amber-50 text-amber-900`;
    case "archived":
      return `${base} border-slate-200 bg-slate-50 text-slate-700`;
    case "reviewed":
      return `${base} border-cyan-200 bg-cyan-50 text-cyan-900`;
    default:
      return `${base} border-[var(--border-soft)] bg-[var(--surface-faint)] text-[var(--brand-slate)]`;
  }
}

function inviteApprovalBadgeClassName(value: LaunchInviteApprovalStatus) {
  const base = "rounded-full border px-3 py-1 text-xs font-semibold uppercase tracking-[0.12em]";
  switch (value) {
    case "approved_for_future_send":
      return `${base} border-emerald-200 bg-emerald-50 text-emerald-800`;
    case "needs_revision":
      return `${base} border-amber-200 bg-amber-50 text-amber-900`;
    case "blocked":
      return `${base} border-rose-200 bg-rose-50 text-rose-800`;
    default:
      return `${base} border-[var(--border-soft)] bg-[var(--surface-faint)] text-[var(--brand-slate)]`;
  }
}

function readinessBadgeClassName(ready: boolean) {
  const base = "rounded-full border px-3 py-1 text-xs font-semibold uppercase tracking-[0.12em]";
  return ready
    ? `${base} border-emerald-200 bg-emerald-50 text-emerald-800`
    : `${base} border-[var(--border-soft)] bg-[var(--surface-faint)] text-[var(--brand-slate)]`;
}

function clampReadinessScore(value: number) {
  return Math.min(Math.max(value, 0), 100);
}

function formatNumber(value: number) {
  return new Intl.NumberFormat(undefined, { maximumFractionDigits: 0 }).format(value);
}
