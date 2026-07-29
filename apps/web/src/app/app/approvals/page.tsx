import ApprovalCard from "@/components/ApprovalCard";
import { fetchApiJson } from "@/lib/server-api";
import type { ApprovalRecord } from "@/lib/types";
import { SectionHeader, Surface } from "@otdzen/ui";

export const dynamic = "force-dynamic";

async function getApprovals() {
  return fetchApiJson<ApprovalRecord[]>("/api/approvals?include_resolved=true");
}

export default async function ApprovalsPage() {
  const approvalsResult = await getApprovals();
  const approvalsLoadFailed = approvalsResult === null;
  const approvals = approvalsResult ?? [];
  const pendingApprovals = approvals.filter((approval) => approval.status === "pending");
  const resolvedApprovals = approvals.filter((approval) => approval.status !== "pending");

  return (
    <div className="space-y-6 animate-in fade-in slide-in-from-bottom-4 duration-1000">
      <Surface padding="lg">
        <SectionHeader
          eyebrow="Approval center"
          title="Your approvals"
          description="Review decisions that need you now, then keep a clear record of earlier decisions."
        />
      </Surface>

      {approvalsLoadFailed ? (
        <p
          role="alert"
          className="rounded-[1.4rem] border border-rose-200 bg-rose-50 px-5 py-4 text-sm leading-7 text-rose-800"
        >
          Your approvals could not be loaded. Please refresh the page and try again.
        </p>
      ) : null}

      {!approvalsLoadFailed ? (
        <>
          <Surface padding="lg">
            <SectionHeader
              eyebrow="Needs your decision"
              title="Pending approvals"
              description="Nothing moves forward until you choose."
            />
            <div className="mt-6 space-y-4">
              {pendingApprovals.length > 0 ? (
                pendingApprovals.map((approval) => <ApprovalCard key={approval.id} approval={approval} />)
              ) : (
                <p className="rounded-[1.4rem] border border-[var(--border-soft)] bg-[var(--surface-muted)] px-5 py-6 text-sm leading-7 text-[var(--brand-slate)]">
                  No approvals need your attention right now.
                </p>
              )}
            </div>
          </Surface>

          <Surface padding="lg">
            <SectionHeader
              eyebrow="Decision history"
              title="Resolved approvals"
              description="These decisions are recorded for reference and cannot be changed here."
            />
            <div className="mt-6 space-y-4">
              {resolvedApprovals.length > 0 ? (
                resolvedApprovals.map((approval) => <ApprovalCard key={approval.id} approval={approval} />)
              ) : (
                <p className="rounded-[1.4rem] border border-[var(--border-soft)] bg-[var(--surface-muted)] px-5 py-6 text-sm leading-7 text-[var(--brand-slate)]">
                  Your resolved approvals will appear here.
                </p>
              )}
            </div>
          </Surface>
        </>
      ) : null}
    </div>
  );
}
