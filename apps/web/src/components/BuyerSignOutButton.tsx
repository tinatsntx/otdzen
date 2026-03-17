"use client";

import { useRouter } from "next/navigation";
import { LogOut } from "lucide-react";

export default function BuyerSignOutButton() {
  const router = useRouter();

  async function handleSignOut() {
    await fetch("/api/buyer-session", { method: "DELETE" });
    router.push("/auth");
    router.refresh();
  }

  return (
    <button
      type="button"
      onClick={handleSignOut}
      className="inline-flex items-center gap-2 rounded-full border border-white/10 bg-white/5 px-4 py-2 text-sm font-medium text-slate-200 transition hover:border-white/20 hover:bg-white/10"
    >
      <LogOut className="h-4 w-4" />
      Sign out
    </button>
  );
}
