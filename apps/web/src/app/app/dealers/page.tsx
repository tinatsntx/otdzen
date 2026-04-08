import { Mail, Store } from "lucide-react";
import DealerDirectory from "@/components/DealerDirectory";
import { fetchApiJson } from "@/lib/server-api";
import type { DealerRecord } from "@/lib/types";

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
      <header className="rounded-[1.75rem] border border-white/10 bg-[rgba(15,23,42,0.74)] p-6 backdrop-blur-sm">
        <p className="text-xs font-semibold uppercase tracking-[0.26em] text-[var(--brand-teal)]">
          Admin
        </p>
        <h2 className="mt-2 flex items-center gap-3 text-3xl font-semibold text-white">
          <Store className="h-7 w-7 text-amber-300" />
          Dealer channel registry
        </h2>
        <p className="mt-3 max-w-3xl text-sm leading-7 text-slate-300">
          Maintain the live dealer roster that sourcing uses for real outreach. Website chat is
          attempted first, dealer SMS is the second lane when a phone is captured, and the stored
          email remains the fallback contact route.
        </p>
        <div className="mt-4 inline-flex items-center gap-2 rounded-full border border-white/10 bg-white/5 px-4 py-2 text-xs font-semibold uppercase tracking-[0.18em] text-slate-300">
          <Mail className="h-4 w-4 text-sky-300" />
          Website chat → SMS → email fallback
        </div>
      </header>

      <DealerDirectory initialDealers={dealers} />
    </div>
  );
}
