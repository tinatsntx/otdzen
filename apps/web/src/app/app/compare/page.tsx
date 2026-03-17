import { CheckCircle2, ShieldAlert } from "lucide-react";
import { fetchApiJson } from "@/lib/server-api";
import type { CompareBoardRow } from "@/lib/types";

export const dynamic = "force-dynamic";

async function getCompareBoard() {
  try {
    return (await fetchApiJson<CompareBoardRow[]>("/api/compare-board")) ?? [];
  } catch (error) {
    console.error("Failed to fetch compare board:", error);
    return [];
  }
}

export default async function CompareTablePage() {
  const rows = await getCompareBoard();

  return (
    <div className="space-y-8 animate-in fade-in duration-1000">
      <header>
        <div className="mb-2 flex items-center justify-between">
          <h1 className="font-outfit text-3xl font-bold tracking-tight text-white">Deal Rescue compare table</h1>
          <span className="flex items-center gap-2 rounded-full border border-green-500/20 bg-green-500/10 px-3 py-1 text-sm font-medium text-green-400">
            <span className="h-2 w-2 animate-pulse rounded-full bg-green-500"></span>
            Live quote set
          </span>
        </div>
        <p className="text-zinc-400">
          Dealer quotes are ranked on clean OTD after removing suspicious fee lines and optional add-ons.
        </p>
      </header>

      <div className="overflow-hidden rounded-xl border border-white/10 bg-zinc-900 shadow-2xl">
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left">
            <thead>
              <tr className="border-b border-white/10 bg-black/50 text-xs uppercase tracking-wider text-zinc-400">
                <th className="p-4 font-medium">Dealer / Request</th>
                <th className="p-4 text-right font-medium">Quoted OTD</th>
                <th className="bg-blue-900/10 p-4 text-right font-medium text-blue-300">Clean OTD</th>
                <th className="p-4 text-right font-medium">Fee flags</th>
                <th className="p-4 text-right font-medium">Vs target</th>
                <th className="p-4 text-center font-medium">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/5 text-sm">
              {rows.length === 0 ? (
                <tr>
                  <td colSpan={6} className="p-8 text-center text-zinc-500">
                    No normalized quotes yet. Upload artifacts or ingest inbound dealer email to populate the board.
                  </td>
                </tr>
              ) : (
                rows.map((row, index) => (
                  <tr
                    key={`${row.conversation_id}-${row.quote_id}`}
                    className={`transition hover:bg-white/[0.02] ${index === 0 ? "bg-blue-500/5" : ""}`}
                  >
                    <td className="p-4">
                      <div className="mb-1 flex items-center gap-2 font-bold text-white">
                        {row.dealer_name}
                        {index === 0 ? (
                          <span className="rounded bg-blue-500 px-2 py-0.5 text-xs font-bold uppercase tracking-wider text-white">
                            Best
                          </span>
                        ) : null}
                      </div>
                      <div className="text-xs text-zinc-500">{row.request_label}</div>
                    </td>
                    <td className="p-4 text-right text-zinc-300">{formatMoney(row.quoted_otd)}</td>
                    <td className="bg-blue-900/10 p-4 text-right font-outfit text-lg font-bold text-white">
                      {formatMoney(row.clean_otd)}
                    </td>
                    <td className={`p-4 text-right ${row.has_suspicious_fees ? "text-amber-400" : "text-emerald-300"}`}>
                      {row.suspicious_fees_total > 0 ? formatMoney(row.suspicious_fees_total) : "Clear"}
                    </td>
                    <td className={`p-4 text-right ${row.delta_to_target <= 0 ? "text-emerald-300" : "text-amber-300"}`}>
                      {row.delta_to_target <= 0 ? "" : "+"}
                      {formatMoney(Math.abs(row.delta_to_target))}
                    </td>
                    <td className="p-4">
                      <div className="flex flex-col items-center justify-center gap-1">
                        {row.has_suspicious_fees ? (
                          <span className="mb-1 rounded-md bg-amber-500/20 p-1 text-amber-400" title="Suspicious fees flagged">
                            <ShieldAlert className="h-4 w-4" />
                          </span>
                        ) : (
                          <span className="rounded-md bg-green-500/20 p-1.5 text-green-400" title="Verified quote">
                            <CheckCircle2 className="h-5 w-5" />
                          </span>
                        )}
                        <span className="text-[10px] font-bold uppercase tracking-widest text-zinc-500">
                          {(row.parse_confidence * 100).toFixed(0)}% conf
                        </span>
                        <span className="text-[10px] uppercase tracking-widest text-zinc-600">
                          {row.quote_status}
                        </span>
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

function formatMoney(value: number | null) {
  if (value === null) {
    return "--";
  }
  return `$${value.toLocaleString()}`;
}
