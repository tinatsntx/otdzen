import type { Metadata } from "next";
import Script from "next/script";
import BrandMark from "@/components/BrandMark";
import BuyerAuthHiddenFields from "@/components/BuyerAuthHiddenFields";
import { getBuyerTurnstileSiteKey, type BuyerAuthErrorCode } from "@/lib/buyer-auth-guard";
import { sanitizeBuyerNextPath } from "@/lib/buyer-auth";

export const metadata: Metadata = {
  title: "Buyer Access | OTDZEN",
  description: "Sign in to the OTDZEN Deal Rescue workspace.",
};

export const dynamic = "force-dynamic";

export default async function AuthPage({
  searchParams,
}: {
  searchParams: Promise<{ error?: BuyerAuthErrorCode; notice?: "reset"; next?: string }>;
}) {
  const params = await searchParams;
  const errorMessage = authErrorMessage(params.error);
  const noticeMessage = authNoticeMessage(params.notice);
  const nextPath = sanitizeBuyerNextPath(params.next ?? "/app");
  const turnstileSiteKey = getBuyerTurnstileSiteKey();

  return (
    <div className="mx-auto grid min-h-[72vh] max-w-6xl items-center gap-8 lg:grid-cols-[1.05fr_0.95fr]">
      {turnstileSiteKey ? (
        <Script src="https://challenges.cloudflare.com/turnstile/v0/api.js" strategy="afterInteractive" />
      ) : null}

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

        {errorMessage ? (
          <p className="mb-5 rounded-2xl border border-rose-400/25 bg-rose-400/10 px-4 py-3 text-sm text-rose-200">
            {errorMessage}
          </p>
        ) : null}

        {noticeMessage ? (
          <p className="mb-5 rounded-2xl border border-emerald-300/25 bg-emerald-300/10 px-4 py-3 text-sm text-emerald-100">
            {noticeMessage}
          </p>
        ) : null}

        <div className="grid gap-6 lg:grid-cols-2">
          <form action="/api/buyer-session" method="post" className="space-y-4">
            <BuyerAuthHiddenFields nextPath={nextPath} intent="login" />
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
            <a
              href="#recover-password"
              className="inline-flex text-sm font-medium text-[var(--brand-teal)] transition hover:text-white"
            >
              Forgot password?
            </a>
          </form>

          <form action="/api/buyer-session" method="post" className="space-y-4 rounded-[1.5rem] border border-white/10 bg-white/5 p-5">
            <BuyerAuthHiddenFields nextPath={nextPath} intent="register" />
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
            {turnstileSiteKey ? (
              <div className="space-y-2">
                <span className="text-sm font-medium text-slate-300">Human verification</span>
                <div
                  className="cf-turnstile"
                  data-sitekey={turnstileSiteKey}
                  data-theme="dark"
                />
                <p className="text-xs text-slate-500">
                  Account creation is challenge-protected to block fake buyer profiles.
                </p>
              </div>
            ) : (
              <p className="text-xs text-slate-500">
                Buyer signup is throttled and bot-filtered. Add Cloudflare Turnstile env vars to enable an interactive challenge.
              </p>
            )}
            <button
              type="submit"
              className="w-full rounded-[1.3rem] border border-white/10 bg-white px-4 py-3 text-sm font-semibold text-slate-950 transition hover:bg-slate-100"
            >
              Create buyer account
            </button>
          </form>

          <form
            id="recover-password"
            action="/api/buyer-session"
            method="post"
            className="space-y-4 rounded-[1.5rem] border border-[var(--brand-teal)]/20 bg-[var(--brand-teal)]/8 p-5 lg:col-span-2"
          >
            <BuyerAuthHiddenFields nextPath={nextPath} intent="reset" />
            <div>
              <h3 className="text-lg font-semibold text-white">Recover password</h3>
              <p className="mt-1 text-sm text-slate-300">
                Verify the buyer details already on file, then set a new password.
              </p>
            </div>
            <div className="grid gap-4 lg:grid-cols-2">
              <Field label="Email">
                <input name="email" type="email" required className={inputClassName} />
              </Field>
              <Field label="Full name on account">
                <input name="legal_name" required className={inputClassName} />
              </Field>
              <Field label="Home state">
                <input name="home_state" required maxLength={2} className={inputClassName} />
              </Field>
              <Field label="Phone on file (if you added one)">
                <input name="phone" className={inputClassName} />
              </Field>
            </div>
            <Field label="New password">
              <input name="password" type="password" required minLength={8} className={inputClassName} />
            </Field>
            <button
              type="submit"
              className="w-full rounded-[1.3rem] border border-[var(--brand-teal)]/35 bg-[var(--brand-teal)]/18 px-4 py-3 text-sm font-semibold text-white transition hover:bg-[var(--brand-teal)]/24"
            >
              Reset password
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

function authErrorMessage(errorCode?: BuyerAuthErrorCode): string | null {
  switch (errorCode) {
    case "rate":
      return "Too many auth attempts from this connection. Wait a few minutes and try again.";
    case "challenge":
      return "Complete the human verification challenge before creating an account.";
    case "bot":
      return "The submission looked automated and was rejected.";
    case "origin":
      return "The auth request came from an untrusted origin.";
    case "recovery":
      return "We could not verify those buyer recovery details.";
    case "invalid":
      return "The credentials were not accepted or the account already exists.";
    default:
      return null;
  }
}

function authNoticeMessage(notice?: "reset"): string | null {
  switch (notice) {
    case "reset":
      return "Password updated. Sign in with your new password.";
    default:
      return null;
  }
}
