"use client";

import { useRouter } from "next/navigation";
import { LogOut } from "lucide-react";
import { buttonClassName } from "@otdzen/ui";

export default function SignOutButton() {
  const router = useRouter();

  const handleSignOut = async () => {
    try {
      await fetch("/api/operator-session", { method: "DELETE" });
    } finally {
      router.push("/");
      router.refresh();
    }
  };

  return (
    <button
      type="button"
      onClick={handleSignOut}
      className={buttonClassName({ tone: "secondary", size: "sm" })}
    >
      <LogOut className="h-4 w-4" />
      Sign Out
    </button>
  );
}
