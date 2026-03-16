import { ShieldAlert, CheckCircle2 } from "lucide-react";

export default function CompareTablePage() {
  return (
    <div className="space-y-8 animate-in fade-in duration-1000">
      
      <header>
        <div className="flex items-center justify-between mb-2">
          <h1 className="text-3xl font-outfit font-bold tracking-tight text-white">Compare Offers</h1>
          <span className="bg-green-500/10 text-green-400 border border-green-500/20 px-3 py-1 rounded-full text-sm font-medium flex items-center gap-2">
            <span className="w-2 h-2 rounded-full bg-green-500 animate-pulse"></span>
            Agent Active
          </span>
        </div>
        <p className="text-zinc-400">2024 Toyota 4Runner TRD Pro • 12 Dealers Contacted</p>
      </header>

      {/* Leaderboard Table Container */}
      <div className="bg-zinc-900 border border-white/10 rounded-xl overflow-hidden shadow-2xl">
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="bg-black/50 border-b border-white/10 text-xs uppercase tracking-wider text-zinc-400">
                <th className="p-4 font-medium">Dealer / VIN</th>
                <th className="p-4 font-medium text-right">Sale Price</th>
                <th className="p-4 font-medium text-right">Add-ons</th>
                <th className="p-4 font-medium text-right">Doc Fee</th>
                <th className="p-4 font-medium text-right">Tax/Reg</th>
                <th className="p-4 font-medium text-right bg-blue-900/10 text-blue-300">Clean OTD</th>
                <th className="p-4 font-medium text-center">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/5 text-sm">
              
              {/* Row 1 - Winning Offer */}
              <tr className="bg-blue-500/5 hover:bg-blue-500/10 transition group">
                <td className="p-4">
                  <div className="font-bold text-white mb-1 flex items-center gap-2">
                    City Toyota 
                    <span className="text-xs bg-blue-500 text-white px-2 py-0.5 rounded uppercase font-bold tracking-wider">Top Pick</span>
                  </div>
                  <div className="text-xs text-zinc-500 font-mono">VIN: JTMBU5JR2...</div>
                </td>
                <td className="p-4 text-right text-zinc-300">$51,500</td>
                <td className="p-4 text-right text-zinc-300">$0</td>
                <td className="p-4 text-right text-zinc-300">$85</td>
                <td className="p-4 text-right text-zinc-300">$4,535</td>
                <td className="p-4 text-right font-bold text-lg text-white font-outfit bg-blue-900/10 group-hover:bg-blue-900/20 transition">$56,120</td>
                <td className="p-4">
                  <div className="flex justify-center">
                    <span className="bg-green-500/20 text-green-400 p-1.5 rounded-md" title="Verified Quote">
                      <CheckCircle2 className="w-5 h-5" />
                    </span>
                  </div>
                </td>
              </tr>

              {/* Row 2 */}
              <tr className="hover:bg-white/[0.02] transition">
                <td className="p-4">
                  <div className="font-bold text-white mb-1">Valley Auto Group</div>
                  <div className="text-xs text-zinc-500 font-mono">Stock: 24TRD88</div>
                </td>
                <td className="p-4 text-right text-zinc-300">$52,900</td>
                <td className="p-4 text-right text-amber-400 border-b border-dashed border-amber-400/50 cursor-help" title="Tint & Nitrogen ($899)">$899</td>
                <td className="p-4 text-right text-zinc-300">$499</td>
                <td className="p-4 text-right text-zinc-300">$4,610</td>
                <td className="p-4 text-right font-bold text-lg text-zinc-300 font-outfit">$58,908</td>
                <td className="p-4">
                  <div className="flex justify-center flex-col items-center gap-1">
                    <span className="bg-amber-500/20 text-amber-400 p-1 rounded-md mb-1" title="Suspicious Add-ons">
                      <ShieldAlert className="w-4 h-4" />
                    </span>
                    <span className="text-[10px] text-zinc-500 uppercase tracking-widest font-bold">Countering</span>
                  </div>
                </td>
              </tr>

               {/* Row 3 */}
               <tr className="hover:bg-white/[0.02] transition opacity-50">
                <td className="p-4">
                  <div className="font-bold text-white mb-1">Mountain View Toyota</div>
                  <div className="text-xs text-zinc-500 font-mono">VIN: Missing</div>
                </td>
                <td className="p-4 text-right text-zinc-300">--</td>
                <td className="p-4 text-right text-zinc-300">--</td>
                <td className="p-4 text-right text-zinc-300">--</td>
                <td className="p-4 text-right text-zinc-300">--</td>
                <td className="p-4 text-right font-bold text-lg text-zinc-300 font-outfit">--</td>
                <td className="p-4">
                  <div className="flex justify-center text-xs text-zinc-400">
                    Awaiting Input
                  </div>
                </td>
              </tr>

            </tbody>
          </table>
        </div>
      </div>

    </div>
  );
}
