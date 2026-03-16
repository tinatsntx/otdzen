import { ShieldCheck } from "lucide-react";
import OperatorDirectory from "@/components/OperatorDirectory";
import { fetchApiJson } from "@/lib/server-api";
import type { OperatorUserRecord } from "@/lib/types";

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
      <header className="rounded-[1.75rem] border border-white/10 bg-[rgba(15,23,42,0.74)] p-6 backdrop-blur-sm">
        <p className="text-xs font-semibold uppercase tracking-[0.26em] text-[var(--brand-teal)]">
          Admin
        </p>
        <h2 className="mt-2 flex items-center gap-3 text-3xl font-semibold text-white">
          <ShieldCheck className="h-7 w-7 text-sky-300" />
          Operator access control
        </h2>
        <p className="mt-3 max-w-3xl text-sm leading-7 text-slate-300">
          Create operators, disable compromised accounts, and rotate passwords without editing
          Render environment variables.
        </p>
      </header>

      <OperatorDirectory initialOperators={operators} />
    </div>
  );
}
