"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Download, Loader2, Trash2 } from "lucide-react";
import { getApiUrl } from "@/lib/api";

export default function AccountPrivacyPanel() {
  const router = useRouter();
  const [confirming, setConfirming] = useState(false);
  const [confirmationText, setConfirmationText] = useState("");
  const [password, setPassword] = useState("");
  const [status, setStatus] = useState<"idle" | "working">("idle");
  const [error, setError] = useState<string | null>(null);

  const handleDelete = async () => {
    setStatus("working");
    setError(null);
    try {
      const response = await fetch(getApiUrl("/api/account"), {
        method: "DELETE",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ confirm: confirmationText.trim(), password }),
      });
      if (!response.ok) {
        const payload = (await response.json().catch(() => null)) as { detail?: string } | null;
        setStatus("idle");
        setError(payload?.detail ?? "Failed to delete account.");
        return;
      }
      router.push("/");
      router.refresh();
    } catch (caughtError) {
      console.error(caughtError);
      setStatus("idle");
      setError("Failed to delete account.");
    }
  };

  const handleExport = () => {
    window.open(getApiUrl("/api/account/export"), "_blank", "noopener");
  };

  const buttonClassName =
    "inline-flex items-center gap-2 rounded-full border border-[var(--border-soft)] bg-white px-4 py-2 text-sm font-medium text-[var(--brand-navy)] transition hover:bg-[var(--surface-mist)] disabled:opacity-60";

  return (
    <div className="mt-6 space-y-4">
      {error ? <p className="text-xs text-rose-700">{error}</p> : null}
      <div className="flex flex-wrap gap-2">
        <button type="button" onClick={handleExport} className={buttonClassName}>
          <Download className="h-4 w-4" />
          Export my data
        </button>
        {!confirming ? (
          <button type="button" onClick={() => setConfirming(true)} className={buttonClassName}>
            <Trash2 className="h-4 w-4" />
            Delete account
          </button>
        ) : null}
      </div>
      {confirming ? (
        <div className="rounded-[1rem] border border-rose-200 bg-rose-50 px-4 py-4">
          <p className="text-sm leading-6 text-rose-900">
            This permanently deletes your requests, conversations, quotes, purchases, and account.
            Type <span className="font-semibold">DELETE</span> and enter your account password to confirm.
            If you signed up with Apple or Google, leave the password field empty.
          </p>
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <input
              value={confirmationText}
              onChange={(event) => setConfirmationText(event.target.value)}
              placeholder="DELETE"
              className="rounded-full border border-[var(--border-soft)] bg-white px-3 py-1.5 text-sm uppercase"
            />
            <input
              type="password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              placeholder="Account password"
              autoComplete="current-password"
              className="rounded-full border border-[var(--border-soft)] bg-white px-3 py-1.5 text-sm"
            />
            <button
              type="button"
              onClick={handleDelete}
              disabled={status !== "idle" || confirmationText.trim().toUpperCase() !== "DELETE"}
              className="inline-flex items-center gap-2 rounded-full bg-rose-700 px-4 py-2 text-sm font-medium text-white transition hover:bg-rose-800 disabled:opacity-50"
            >
              {status === "working" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Trash2 className="h-4 w-4" />}
              Permanently delete
            </button>
            <button type="button" onClick={() => setConfirming(false)} className={buttonClassName}>
              Cancel
            </button>
          </div>
        </div>
      ) : null}
    </div>
  );
}
