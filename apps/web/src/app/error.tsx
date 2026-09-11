"use client";

import { useEffect } from "react";

export default function GlobalError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    console.error("Unhandled route error:", error);
  }, [error]);

  return (
    <div className="mx-auto max-w-xl px-4 py-24 text-center">
      <p className="text-xs font-semibold uppercase tracking-widest text-[var(--brand-teal)]">
        Something went wrong
      </p>
      <h1 className="mt-3 text-3xl font-semibold text-[var(--brand-navy)]">
        This page could not be loaded
      </h1>
      <p className="mt-4 text-sm leading-6 text-[var(--brand-slate)]">
        The request failed unexpectedly. Your data is safe — try again, and if
        the problem keeps happening contact support.
      </p>
      <button
        type="button"
        onClick={reset}
        className="mt-6 inline-block rounded-lg bg-[var(--brand-navy)] px-5 py-3 text-sm font-semibold text-white"
      >
        Try again
      </button>
    </div>
  );
}
