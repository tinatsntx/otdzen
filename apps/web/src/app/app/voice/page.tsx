import { PhoneCall } from "lucide-react";
import VoiceCallConsole from "@/components/VoiceCallConsole";
import { fetchApiJson } from "@/lib/server-api";
import type { VoiceCallAttemptRecord } from "@/lib/types";
import { SectionHeader, Surface } from "@otdzen/ui";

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
      <Surface padding="lg">
        <SectionHeader
          eyebrow="Admin"
          title={
            <span className="flex items-center gap-3">
              <PhoneCall className="h-7 w-7 text-[var(--brand-teal)]" />
              Dealership voice acquisition
            </span>
          }
          description="Start and inspect AI voice calls that capture durable written quote contacts while keeping dealer communication policy-bound."
        />
      </Surface>

      <VoiceCallConsole initialCalls={calls} />
    </div>
  );
}
