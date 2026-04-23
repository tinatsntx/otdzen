import { PhoneCall } from "lucide-react";
import VoiceCallConsole from "@/components/VoiceCallConsole";
import { fetchApiJson } from "@/lib/server-api";
import type { VoiceCallAttemptRecord } from "@/lib/types";

export const dynamic = "force-dynamic";

async function getVoiceCalls() {
  try {
    return (await fetchApiJson<VoiceCallAttemptRecord[]>("/api/admin/voice/calls")) ?? [];
  } catch (error) {
    console.error("Failed to fetch voice calls:", error);
    return [];
  }
}

export default async function VoicePage() {
  const calls = await getVoiceCalls();

  return (
    <div className="space-y-6 animate-in fade-in slide-in-from-bottom-4 duration-1000">
      <header className="rounded-[1.25rem] border border-white/10 bg-[rgba(15,23,42,0.74)] p-6 backdrop-blur-sm">
        <p className="text-xs font-semibold uppercase tracking-[0.22em] text-[var(--brand-teal)]">
          Admin
        </p>
        <h2 className="mt-2 flex items-center gap-3 text-3xl font-semibold text-white">
          <PhoneCall className="h-7 w-7 text-emerald-300" />
          Dealership voice acquisition
        </h2>
        <p className="mt-3 max-w-3xl text-sm leading-7 text-slate-300">
          Start and inspect AI voice calls that capture durable written quote contacts while keeping dealer communication policy-bound.
        </p>
      </header>

      <VoiceCallConsole initialCalls={calls} />
    </div>
  );
}
