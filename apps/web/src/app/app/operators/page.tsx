import { ShieldCheck } from "lucide-react";
import OperatorDirectory from "@/components/OperatorDirectory";
import { fetchApiJson } from "@/lib/server-api";
import type { OperatorUserRecord } from "@/lib/types";
import { SectionHeader, Surface } from "@otdzen/ui";

export const dynamic = "force-dynamic";

async function getOperators() {
  try {
    return (await fetchApiJson<OperatorUserRecord[]>("/api/operator-users")) ?? [];
  } catch (error) {
    console.error("Failed to fetch operator users:", error);
    return [];
  }
}

export default async function OperatorsPage() {
  const operators = await getOperators();

  return (
    <div className="space-y-6 animate-in fade-in slide-in-from-bottom-4 duration-1000">
      <Surface padding="lg">
        <SectionHeader
          eyebrow="Admin"
          title={
            <span className="flex items-center gap-3">
              <ShieldCheck className="h-7 w-7 text-[var(--brand-teal)]" />
              Operator access control
            </span>
          }
          description="Create operators, disable compromised accounts, and rotate passwords without editing Render environment variables."
        />
      </Surface>

      <OperatorDirectory initialOperators={operators} />
    </div>
  );
}
