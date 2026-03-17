import type { Metadata } from "next";
import BrandMark from "@/components/BrandMark";
import { sanitizeBuyerNextPath } from "@/lib/buyer-auth";

export const metadata: Metadata = {
  title: "Buyer Access | OTDZEN",
  description: "Sign in to the OTDZEN Deal Rescue workspace.",
};

export const dynamic = "force-dynamic";

export default async function AuthPage({
  searchParams,
}: {
  searchParams: Promise<{ error?: string; next?: string }>;
}) {
  const params = await searchParams;
  const hasError = params.error === "1";
  const nextPath = sanitizeBuyerNextPath(params.next ?? "/app");

  return (
    <div className="mx-auto grid min-h-[72vh] max-w-6xl items-center gap-8 lg:grid-cols-[1.05fr_0.95fr]">
      <section className="space-y-6">
        <div className="inline-flex items-center gap-2 rounded-full border border-[var(--brand-teal)]/25 bg-[var(--brand-teal)]/10 px-4 py-2 text-xs font-semibold uppercase tracking-[0.24em] text-[var(--brand-teal)]">
          Deal Rescue buyer access
        </div>
        <div className="space-y-4">
          <h1 className="font-outfit text-5xl font-semibold tracking-tight text-white sm:text-6xl">
            Let the agent pressure dealers while you keep the approvals.
          </h1>
          <p className="max-w-2xl text-lg leading-8 text-slate-300">
            OTDZEN v2 is a buyer-side AI agent for new-car purchases. Sign in to create a request,
            upload quotes, compare clean OTD numbers, and control the gated actions that matter.
          </p>
        </div>
        <div className="grid gap-4 sm:grid-cols-3">
          <Signal title="Deterministic math" body="Clean OTD and strategy thresholds are computed in a fixed pricing engine." />
          <Signal title="Threaded email" body="Dealer replies stay attached to the right conversation and request." />
          <Signal title="Policy wall" body="Deposits, credit, contract, trade, and identity release stay approval-gated." />
        </div>
      </section>

      <section className="rounded-[2rem] border border-white/10 bg-[rgba(15,23,42,0.86)] p-8 shadow-[0_24px_80px_rgba(7,20,42,0.32)] backdrop-blur-xl">
        <div className="mb-8 flex items-center gap-4">
          <BrandMark />
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.24em] text-[var(--brand-teal)]">
              Buyer workspace
            </p>
            <h2 className="mt-1 text-2xl font-semibold text-white">Access Deal Rescue</h2>
          </div>
        </div>

        {hasError ? (
          <p className="mb-5 rounded-2xl border border-rose-400/25 bg-rose-400/10 px-4 py-3 text-sm text-rose-200">
            The credentials were not accepted or the account already exists.
          </p>
        ) : null}

        <div className="grid gap-6 lg:grid-cols-2">
          <form action="/api/buyer-session" method="post" className="space-y-4">
            <input type="hidden" name="next" value={nextPath} />
            <input type="hidden" name="intent" value="login" />
            <div>
              <h3 className="text-lg font-semibold text-white">Sign in</h3>
              <p className="mt-1 text-sm text-slate-400">Continue into your request dashboard.</p>
            </div>
            <Field label="Email">
              <input
                name="email"
                type="email"
                required
                autoFocus
                autoComplete="username"
                className={inputClassName}
              />
            </Field>
            <Field label="Password">
              <input
                name="password"
                type="password"
                required
                autoComplete="current-password"
                className={inputClassName}
              />
            </Field>
            <button
              type="submit"
              className="w-full rounded-[1.3rem] border border-[var(--brand-teal)]/35 bg-[var(--brand-teal)]/15 px-4 py-3 text-sm font-semibold text-white transition hover:bg-[var(--brand-teal)]/20"
            >
              Sign in
            </button>
          </form>

          <form action="/api/buyer-session" method="post" className="space-y-4 rounded-[1.5rem] border border-white/10 bg-white/5 p-5">
            <input type="hidden" name="next" value={nextPath} />
            <input type="hidden" name="intent" value="register" />
            <div>
              <h3 className="text-lg font-semibold text-white">Create account</h3>
              <p className="mt-1 text-sm text-slate-400">Open a buyer profile for the new-car workflow.</p>
            </div>
            <Field label="Full name">
              <input name="legal_name" required className={inputClassName} />
            </Field>
            <Field label="Email">
              <input name="email" type="email" required className={inputClassName} />
            </Field>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Home state">
                <input name="home_state" required maxLength={2} className={inputClassName} />
              </Field>
              <Field label="Phone (optional)">
                <input name="phone" className={inputClassName} />
              </Field>
            </div>
            <Field label="Password">
              <input name="password" type="password" required minLength={8} className={inputClassName} />
            </Field>
            <button
              type="submit"
              className="w-full rounded-[1.3rem] border border-white/10 bg-white px-4 py-3 text-sm font-semibold text-slate-950 transition hover:bg-slate-100"
            >
              Create buyer account
            </button>
          </form>
        </div>
      </section>
    </div>
  );
}

function Field({
  label,
  children,
}: {
  label: string;
  children: React.ReactNode;
}) {
  return (
    <label className="block space-y-2">
      <span className="text-sm font-medium text-slate-300">{label}</span>
      {children}
    </label>
  );
}

function Signal({ title, body }: { title: string; body: string }) {
  return (
    <div className="rounded-[1.5rem] border border-white/10 bg-white/5 p-5">
      <p className="text-sm font-semibold text-white">{title}</p>
      <p className="mt-2 text-sm leading-7 text-slate-400">{body}</p>
    </div>
  );
}

const inputClassName =
  "w-full rounded-2xl border border-white/10 bg-black/30 px-4 py-3 text-white transition focus:border-[var(--brand-teal)] focus:outline-none focus:ring-1 focus:ring-[var(--brand-teal)]";
