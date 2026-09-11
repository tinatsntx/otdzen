import { redirect } from "next/navigation";
import { cookies } from "next/headers";
import { Activity } from "lucide-react";
import OperatorAutomationConsole from "@/components/OperatorAutomationConsole";
import { OPERATOR_ACCESS_PATH, OPERATOR_SESSION_COOKIE, getOperatorSession } from "@/lib/operator-auth";
import { fetchApiJsonStrict } from "@/lib/server-api";
import type { AutomationHealthRecord, AutomationRecoveryActionRecord } from "@/lib/types";
import { SectionHeader, Surface } from "@otdzen/ui";

export const dynamic = "force-dynamic";

async function getInitialHealth() {
  return fetchApiJsonStrict<AutomationHealthRecord>("/api/admin/automation-health");
}

async function getRecentRecoveryActions() {
  return (await fetchApiJsonStrict<AutomationRecoveryActionRecord[]>("/api/admin/automation-health/recovery-actions")) ?? [];
}

export default async function OperatorAutomationPage() {
  const cookieStore = await cookies();
  const operatorSession = await getOperatorSession(cookieStore.get(OPERATOR_SESSION_COOKIE)?.value);

  if (!operatorSession) {
    redirect(`${OPERATOR_ACCESS_PATH}?next=/app/admin/automation`);
  }

  const [initialHealth, initialRecoveryActions] = await Promise.all([
    getInitialHealth(),
    getRecentRecoveryActions(),
  ]);

  return (
    <div className="space-y-6 animate-in fade-in slide-in-from-bottom-4 duration-1000">
      <Surface padding="lg">
        <SectionHeader
          eyebrow="Admin"
          title={
            <span className="flex min-w-0 flex-wrap items-center gap-3">
              <Activity className="h-7 w-7 shrink-0 text-[var(--brand-teal)]" />
              Operator automation console
            </span>
          }
          description="Inspect channel automation health and use idempotent, policy-bound recovery controls. Nothing here performs live outreach by itself."
        />
      </Surface>

      <OperatorAutomationConsole
        initialHealth={initialHealth}
        initialRecoveryActions={initialRecoveryActions}
      />
    </div>
  );
}
