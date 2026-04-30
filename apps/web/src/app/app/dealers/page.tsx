import { Mail, Store } from "lucide-react";
import DealerDirectory from "@/components/DealerDirectory";
import { fetchApiJson } from "@/lib/server-api";
import type { DealerRecord } from "@/lib/types";
import { SectionHeader, StatusChip, Surface } from "@otdzen/ui";

export const dynamic = "force-dynamic";

async function getDealers() {
  try {
    return (await fetchApiJson<DealerRecord[]>("/api/dealers")) ?? [];
  } catch (error) {
    console.error("Failed to fetch dealers:", error);
    return [];
  }
}

export default async function DealersPage() {
  const dealers = await getDealers();

  return (
    <div className="space-y-6 animate-in fade-in slide-in-from-bottom-4 duration-1000">
      <Surface padding="lg">
        <div className="flex flex-col gap-5 lg:flex-row lg:items-start lg:justify-between">
          <SectionHeader
            eyebrow="Admin"
            title={
              <span className="flex items-center gap-3">
                <Store className="h-7 w-7 text-[var(--brand-teal)]" />
                Dealer channel registry
              </span>
            }
            description="Maintain the live dealer roster that sourcing uses for real outreach. Website chat is attempted first, dealer SMS is the second lane when a phone is captured, and the stored email remains the fallback contact route."
          />
          <StatusChip tone="info">
            <span className="inline-flex items-center gap-2">
              <Mail className="h-4 w-4" />
              Website chat to SMS to email
            </span>
          </StatusChip>
        </div>
      </Surface>

      <DealerDirectory initialDealers={dealers} />
    </div>
  );
}
