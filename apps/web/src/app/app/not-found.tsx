import Link from "next/link";

export default function AppNotFound() {
  return (
    <div className="mx-auto max-w-xl py-20 text-center">
      <p className="text-xs font-semibold uppercase tracking-widest text-[var(--brand-teal)]">
        Not found
      </p>
      <h1 className="mt-3 text-2xl font-semibold text-[var(--brand-navy)]">
        This record is not available
      </h1>
      <p className="mt-4 text-sm leading-6 text-[var(--brand-slate)]">
        It may have been removed, or the link may belong to a different account.
      </p>
      <Link
        href="/app"
        className="mt-6 inline-block rounded-lg bg-[var(--brand-navy)] px-5 py-3 text-sm font-semibold text-white"
      >
        Back to workspace
      </Link>
    </div>
  );
}
