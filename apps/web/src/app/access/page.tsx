import type { Metadata } from "next";
import BrandMark from "@/components/BrandMark";
import {
  sanitizeNextPath,
  usesPasswordOperatorLogin,
} from "@/lib/operator-auth";

export const metadata: Metadata = {
  title: "Staff/Admin Access | OTDZEN",
  description: "Private staff and admin access gate for the OTDZEN control surface.",
};

export const dynamic = "force-dynamic";

export default async function AccessPage({
  searchParams,
}: {
  searchParams: Promise<{ error?: string; next?: string }>;
}) {
  const params = await searchParams;
  const hasError = params.error === "1";
  const nextPath = sanitizeNextPath(params.next ?? "/app");
  const usesNamedAccounts = usesPasswordOperatorLogin();

  return (
    <div className="mx-auto flex min-h-[70vh] max-w-lg items-center justify-center">
      <div className="w-full rounded-[2rem] border border-white/10 bg-[rgba(15,23,42,0.84)] p-8 shadow-[0_24px_80px_rgba(7,20,42,0.32)] backdrop-blur-xl">
        <div className="mb-8 flex items-center gap-4">
          <BrandMark />
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.24em] text-[var(--brand-teal)]">
              Private staff/admin access
            </p>
            <h1 className="mt-1 text-2xl font-semibold text-white">Unlock the staff control surface</h1>
          </div>
        </div>

        <p className="mb-6 text-sm leading-7 text-slate-300">
          This is the internal staff/admin login, not the buyer workspace. Sign in here to reach the
          private app for request intake, quote review, conversations, and approvals.
        </p>

        <form action="/api/operator-session" method="post" className="space-y-5">
          <input type="hidden" name="next" value={nextPath} />
          {usesNamedAccounts ? (
            <>
              <div className="space-y-2">
                <label htmlFor="email" className="text-sm font-medium text-slate-300">
                  Staff email
                </label>
                <input
                  id="email"
                  name="email"
                  type="email"
                  required
                  autoFocus
                  autoComplete="username"
                  className="w-full rounded-2xl border border-white/10 bg-black/30 px-4 py-3 text-white transition focus:border-[var(--brand-teal)] focus:outline-none focus:ring-1 focus:ring-[var(--brand-teal)]"
                />
              </div>
              <div className="space-y-2">
                <label htmlFor="password" className="text-sm font-medium text-slate-300">
                  Password
                </label>
                <input
                  id="password"
                  name="password"
                  type="password"
                  required
                  autoComplete="current-password"
                  className="w-full rounded-2xl border border-white/10 bg-black/30 px-4 py-3 text-white transition focus:border-[var(--brand-teal)] focus:outline-none focus:ring-1 focus:ring-[var(--brand-teal)]"
                />
              </div>
            </>
          ) : (
            <div className="space-y-2">
              <label htmlFor="passcode" className="text-sm font-medium text-slate-300">
                Staff passcode
              </label>
              <input
                id="passcode"
                name="passcode"
                type="password"
                required
                autoFocus
                className="w-full rounded-2xl border border-white/10 bg-black/30 px-4 py-3 text-white transition focus:border-[var(--brand-teal)] focus:outline-none focus:ring-1 focus:ring-[var(--brand-teal)]"
              />
            </div>
          )}

          {hasError ? (
            <p className="rounded-2xl border border-rose-400/25 bg-rose-400/10 px-4 py-3 text-sm text-rose-200">
              {usesNamedAccounts ? "The staff credentials were not accepted." : "The staff passcode was not accepted."}
            </p>
          ) : null}

          <button
            type="submit"
            className="w-full rounded-[1.4rem] border border-[var(--brand-teal)]/30 bg-[linear-gradient(135deg,rgba(18,181,203,0.3),rgba(18,181,203,0.16))] py-3 text-sm font-semibold text-white transition hover:bg-[linear-gradient(135deg,rgba(18,181,203,0.38),rgba(18,181,203,0.2))]"
          >
            Continue
          </button>
        </form>
      </div>
    </div>
  );
}
