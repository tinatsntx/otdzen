"use client";

import { useRouter } from "next/navigation";
import { LogOut } from "lucide-react";
import { buttonClassName } from "@otdzen/ui";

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
      className={buttonClassName({ tone: "secondary", size: "sm" })}
    >
      <LogOut className="h-4 w-4" />
      Sign out
    </button>
  );
}
