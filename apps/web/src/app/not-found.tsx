import Link from "next/link";

export default function NotFound() {
  return (
    <div className="mx-auto max-w-xl px-4 py-24 text-center">
      <p className="text-xs font-semibold uppercase tracking-widest text-[var(--brand-teal)]">
        Not found
      </p>
      <h1 className="mt-3 text-3xl font-semibold text-[var(--brand-navy)]">
        This page does not exist
      </h1>
      <p className="mt-4 text-sm leading-6 text-[var(--brand-slate)]">
        The link may be outdated or you may not have access to this record.
      </p>
      <Link
        href="/app"
        className="mt-6 inline-block rounded-lg bg-[var(--brand-navy)] px-5 py-3 text-sm font-semibold text-white"
      >
        Go to your workspace
      </Link>
    </div>
  );
}
