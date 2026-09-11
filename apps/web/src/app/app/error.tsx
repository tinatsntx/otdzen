"use client";

import Link from "next/link";
import { useEffect } from "react";

export default function AppError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    console.error("App route error:", error);
  }, [error]);

  return (
    <div className="mx-auto max-w-xl py-20 text-center">
      <p className="text-xs font-semibold uppercase tracking-widest text-[var(--brand-teal)]">
        Load failed
      </p>
      <h1 className="mt-3 text-2xl font-semibold text-[var(--brand-navy)]">
        We could not load this right now
      </h1>
      <p className="mt-4 text-sm leading-6 text-[var(--brand-slate)]">
        The workspace hit an unexpected error. Nothing was changed — retry the
        page or come back in a moment.
      </p>
      <div className="mt-6 flex items-center justify-center gap-4">
        <button
          type="button"
          onClick={reset}
          className="rounded-lg bg-[var(--brand-navy)] px-5 py-3 text-sm font-semibold text-white"
        >
          Try again
        </button>
        <Link
          href="/app"
          className="text-sm font-semibold text-[var(--brand-navy)] underline"
        >
          Back to workspace
        </Link>
      </div>
    </div>
  );
}
