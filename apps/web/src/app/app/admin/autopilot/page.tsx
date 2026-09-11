import { redirect } from "next/navigation";
import { cookies } from "next/headers";
import { ShieldCheck } from "lucide-react";
import OperatorAutopilotQueue from "@/components/OperatorAutopilotQueue";
import { OPERATOR_ACCESS_PATH, OPERATOR_SESSION_COOKIE, getOperatorSession } from "@/lib/operator-auth";
import { fetchApiJsonStrict } from "@/lib/server-api";
import type {
  AutopilotActivationListItemRecord,
  AutopilotExecutionProviderApprovalPacketListRecord,
  AutopilotExecutionProviderRegistryRecord,
  AutopilotLaunchEligibilityRuleRecord,
} from "@/lib/types";
import { SectionHeader, Surface } from "@otdzen/ui";

export const dynamic = "force-dynamic";

async function getInitialActivations() {
  return (await fetchApiJsonStrict<AutopilotActivationListItemRecord[]>("/api/admin/autopilot-activations")) ?? [];
}

async function getLaunchEligibilityRules() {
  return (await fetchApiJsonStrict<AutopilotLaunchEligibilityRuleRecord[]>("/api/admin/autopilot-launch-eligibility")) ?? [];
}

async function getExecutionProviders() {
  return fetchApiJsonStrict<AutopilotExecutionProviderRegistryRecord>("/api/admin/autopilot-execution-providers");
}

async function getExecutionProviderApprovalPackets() {
  return fetchApiJsonStrict<AutopilotExecutionProviderApprovalPacketListRecord>(
    "/api/admin/autopilot-execution-providers/approval-packets",
  );
}

export default async function OperatorAutopilotPage() {
  const cookieStore = await cookies();
  const operatorSession = await getOperatorSession(cookieStore.get(OPERATOR_SESSION_COOKIE)?.value);

  if (!operatorSession) {
    redirect(`${OPERATOR_ACCESS_PATH}?next=/app/admin/autopilot`);
  }

  const [initialActivations, launchEligibilityRules, executionProviders, providerApprovalPackets] = await Promise.all([
    getInitialActivations(),
    getLaunchEligibilityRules(),
    getExecutionProviders(),
    getExecutionProviderApprovalPackets(),
  ]);

  return (
    <div className="space-y-6 animate-in fade-in slide-in-from-bottom-4 duration-1000">
      <Surface padding="lg">
        <SectionHeader
          eyebrow="Admin"
          title={
            <span className="flex items-center gap-3">
              <ShieldCheck className="h-7 w-7 text-[var(--brand-teal)]" />
              Autopilot activation queue
            </span>
          }
          description="Monitor Autopilot runs, cancel unsafe work, or re-run safety checks. Buyer payment and outreach-plan approval require no operator step."
        />
      </Surface>

      <OperatorAutopilotQueue
        initialActivations={initialActivations}
        initialLaunchEligibilityRules={launchEligibilityRules}
        initialExecutionProviders={executionProviders}
        initialProviderApprovalPackets={providerApprovalPackets}
      />
    </div>
  );
}
