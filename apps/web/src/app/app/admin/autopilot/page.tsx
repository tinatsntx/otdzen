import { redirect } from "next/navigation";
import { cookies } from "next/headers";
import { ShieldCheck } from "lucide-react";
import OperatorAutopilotQueue from "@/components/OperatorAutopilotQueue";
import { OPERATOR_ACCESS_PATH, OPERATOR_SESSION_COOKIE, getOperatorSession } from "@/lib/operator-auth";
import { fetchApiJson } from "@/lib/server-api";
import type {
  AutopilotActivationListItemRecord,
  AutopilotExecutionProviderApprovalPacketListRecord,
  AutopilotExecutionProviderRegistryRecord,
  AutopilotLaunchEligibilityRuleRecord,
} from "@/lib/types";
import { SectionHeader, Surface } from "@otdzen/ui";

export const dynamic = "force-dynamic";

async function getInitialActivations() {
  try {
    return (await fetchApiJson<AutopilotActivationListItemRecord[]>("/api/admin/autopilot-activations")) ?? [];
  } catch (error) {
    console.error("Failed to fetch Autopilot activation queue:", error);
    return [];
  }
}

async function getLaunchEligibilityRules() {
  try {
    return (await fetchApiJson<AutopilotLaunchEligibilityRuleRecord[]>("/api/admin/autopilot-launch-eligibility")) ?? [];
  } catch (error) {
    console.error("Failed to fetch Autopilot launch eligibility rules:", error);
    return [];
  }
}

async function getExecutionProviders() {
  const fallback: AutopilotExecutionProviderRegistryRecord = {
    contract_version: "unknown",
    providers: [],
    registered_provider_names: [],
    live_outbound_enabled: false,
    external_provider_enabled: false,
    creates_outbound_records: false,
    validation_only: true,
  };
  try {
    return (await fetchApiJson<AutopilotExecutionProviderRegistryRecord>("/api/admin/autopilot-execution-providers")) ?? fallback;
  } catch (error) {
    console.error("Failed to fetch Autopilot execution providers:", error);
    return fallback;
  }
}

async function getExecutionProviderApprovalPackets() {
  const fallback: AutopilotExecutionProviderApprovalPacketListRecord = {
    packet_version: "unknown",
    manifest_version: "unknown",
    packets: [],
    approved_provider_names: [],
    blocked_provider_names: [],
    read_only: true,
    non_executing: true,
    live_outbound_enabled: false,
    external_provider_enabled: false,
    creates_outbound_records: false,
  };
  try {
    return (await fetchApiJson<AutopilotExecutionProviderApprovalPacketListRecord>(
      "/api/admin/autopilot-execution-providers/approval-packets",
    )) ?? fallback;
  } catch (error) {
    console.error("Failed to fetch Autopilot execution provider approval packets:", error);
    return fallback;
  }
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
