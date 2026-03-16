import { CheckCircle2, ShieldAlert } from "lucide-react";

export default function CompareTablePage() {
  return (
    <div className="space-y-8 animate-in fade-in duration-1000">
      <header>
        <div className="mb-2 flex items-center justify-between">
          <h1 className="text-3xl font-outfit font-bold tracking-tight text-white">
            Operator Compare Board
          </h1>
          <span className="flex items-center gap-2 rounded-full border border-green-500/20 bg-green-500/10 px-3 py-1 text-sm font-medium text-green-400">
            <span className="h-2 w-2 animate-pulse rounded-full bg-green-500"></span>
            Agent Active
          </span>
        </div>
        <p className="text-zinc-400">
          Mocked leaderboard for clean OTD ranking, junk-fee visibility, and dealer status.
        </p>
      </header>

      <div className="overflow-hidden rounded-xl border border-white/10 bg-zinc-900 shadow-2xl">
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left">
            <thead>
              <tr className="border-b border-white/10 bg-black/50 text-xs uppercase tracking-wider text-zinc-400">
                <th className="p-4 font-medium">Dealer / VIN</th>
                <th className="p-4 text-right font-medium">Sale Price</th>
                <th className="p-4 text-right font-medium">Add-ons</th>
                <th className="p-4 text-right font-medium">Doc Fee</th>
                <th className="p-4 text-right font-medium">Tax/Reg</th>
                <th className="bg-blue-900/10 p-4 text-right font-medium text-blue-300">Clean OTD</th>
                <th className="p-4 text-center font-medium">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/5 text-sm">
              <tr className="group bg-blue-500/5 transition hover:bg-blue-500/10">
                <td className="p-4">
                  <div className="mb-1 flex items-center gap-2 font-bold text-white">
                    City Toyota
                    <span className="rounded bg-blue-500 px-2 py-0.5 text-xs font-bold uppercase tracking-wider text-white">
                      Top Pick
                    </span>
                  </div>
                  <div className="font-mono text-xs text-zinc-500">VIN: JTMBU5JR2...</div>
                </td>
                <td className="p-4 text-right text-zinc-300">$51,500</td>
                <td className="p-4 text-right text-zinc-300">$0</td>
                <td className="p-4 text-right text-zinc-300">$85</td>
                <td className="p-4 text-right text-zinc-300">$4,535</td>
                <td className="bg-blue-900/10 p-4 text-right font-outfit text-lg font-bold text-white transition group-hover:bg-blue-900/20">
                  $56,120
                </td>
                <td className="p-4">
                  <div className="flex justify-center">
                    <span className="rounded-md bg-green-500/20 p-1.5 text-green-400" title="Verified Quote">
                      <CheckCircle2 className="h-5 w-5" />
                    </span>
                  </div>
                </td>
              </tr>

              <tr className="transition hover:bg-white/[0.02]">
                <td className="p-4">
                  <div className="mb-1 font-bold text-white">Valley Auto Group</div>
                  <div className="font-mono text-xs text-zinc-500">Stock: 24TRD88</div>
                </td>
                <td className="p-4 text-right text-zinc-300">$52,900</td>
                <td
                  className="cursor-help border-b border-dashed border-amber-400/50 p-4 text-right text-amber-400"
                  title="Tint and nitrogen package ($899)"
                >
                  $899
                </td>
                <td className="p-4 text-right text-zinc-300">$499</td>
                <td className="p-4 text-right text-zinc-300">$4,610</td>
                <td className="p-4 text-right font-outfit text-lg font-bold text-zinc-300">$58,908</td>
                <td className="p-4">
                  <div className="flex flex-col items-center justify-center gap-1">
                    <span className="mb-1 rounded-md bg-amber-500/20 p-1 text-amber-400" title="Suspicious Add-ons">
                      <ShieldAlert className="h-4 w-4" />
                    </span>
                    <span className="text-[10px] font-bold uppercase tracking-widest text-zinc-500">
                      Countering
                    </span>
                  </div>
                </td>
              </tr>

              <tr className="opacity-50 transition hover:bg-white/[0.02]">
                <td className="p-4">
                  <div className="mb-1 font-bold text-white">Mountain View Toyota</div>
                  <div className="font-mono text-xs text-zinc-500">VIN: Missing</div>
                </td>
                <td className="p-4 text-right text-zinc-300">--</td>
                <td className="p-4 text-right text-zinc-300">--</td>
                <td className="p-4 text-right text-zinc-300">--</td>
                <td className="p-4 text-right text-zinc-300">--</td>
                <td className="p-4 text-right font-outfit text-lg font-bold text-zinc-300">--</td>
                <td className="p-4">
                  <div className="flex justify-center text-xs text-zinc-400">Awaiting Input</div>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
