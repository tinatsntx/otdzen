import type { Metadata } from "next";
import Script from "next/script";
import BrandMark from "@/components/BrandMark";
import BuyerAuthHiddenFields from "@/components/BuyerAuthHiddenFields";
import SmsConsentCheckbox from "@/components/SmsConsentCheckbox";
import { getPublicApiUrl } from "@/lib/api";
import { sanitizeBuyerNextPath } from "@/lib/buyer-auth";
import { getBuyerTurnstileSiteKey, type BuyerAuthErrorCode } from "@/lib/buyer-auth-guard";
import { noIndexRobots } from "@/lib/seo";
import { ButtonLink, PrimaryButton, SecondaryButton, SegmentedControl, Surface } from "@otdzen/ui";

export const metadata: Metadata = {
  title: "Buyer Access | OTDZEN",
  description: "Continue into your private OTDZEN buyer workspace.",
  robots: noIndexRobots,
};

export const dynamic = "force-dynamic";

type AuthMode = "sign-in" | "create" | "reset";

export default async function AuthPage({
  searchParams,
}: {
  searchParams: Promise<{
    error?: BuyerAuthErrorCode;
    notice?: "reset";
    next?: string;
    mode?: AuthMode;
  }>;
}) {
  const params = await searchParams;
  const errorMessage = authErrorMessage(params.error);
  const noticeMessage = authNoticeMessage(params.notice);
  const nextPath = sanitizeBuyerNextPath(params.next ?? "/app");
  const mode = normalizeMode(params.mode);
  const turnstileSiteKey = getBuyerTurnstileSiteKey();
  const createAccountSmsSourcePath = authModeHref("create", nextPath);
  const googleStartUrl = getPublicApiUrl("/api/auth/google/start");

  return (
    <div className="flex min-h-screen items-center justify-center px-4 py-10 sm:px-6">
      {turnstileSiteKey ? (
        <Script src="https://challenges.cloudflare.com/turnstile/v0/api.js" strategy="afterInteractive" />
      ) : null}

      <div className="w-full max-w-[30rem] space-y-6">
        <div className="flex flex-col items-center gap-4 text-center">
          <BrandMark
            className="h-20 w-auto max-w-full"
            priority
            title="OTDZEN - Let AI haggle. You drive."
            variant="horizontal"
          />
          <div className="space-y-2">
            <p className="text-xs font-semibold uppercase tracking-[0.22em] text-[var(--brand-teal)]">
              Buyer Access
            </p>
            <h1 className="text-4xl font-semibold tracking-tight text-[var(--brand-navy)]">
              Continue to your private buyer workspace.
            </h1>
            <p className="text-sm leading-7 text-[var(--brand-slate)] sm:text-base">
              Clean OTD comparison, protected dealer communication, and approvals that stay with you.
            </p>
          </div>
        </div>

        <Surface tone="default" padding="lg">
          <div className="space-y-6">
            <SegmentedControl
              className="w-full justify-center"
              options={[
                { label: "Sign in", href: authModeHref("sign-in", nextPath), active: mode === "sign-in" },
                { label: "Create account", href: authModeHref("create", nextPath), active: mode === "create" },
                { label: "Reset", href: authModeHref("reset", nextPath), active: mode === "reset" },
              ]}
            />

            {errorMessage ? (
              <div className="rounded-[1.4rem] border border-[rgba(220,38,38,0.16)] bg-[rgba(239,68,68,0.08)] px-4 py-3 text-sm text-[#991b1b]">
                {errorMessage}
              </div>
            ) : null}

            {noticeMessage ? (
              <div className="rounded-[1.4rem] border border-[rgba(34,197,94,0.18)] bg-[rgba(34,197,94,0.1)] px-4 py-3 text-sm text-[#166534]">
                {noticeMessage}
              </div>
            ) : null}

            {mode === "sign-in" ? (
              <form action="/api/buyer-session" method="post" className="space-y-4">
                <BuyerAuthHiddenFields nextPath={nextPath} intent="login" />
                <div>
                  <h2 className="text-2xl font-semibold text-[var(--brand-navy)]">Sign in</h2>
                  <p className="mt-2 text-sm leading-7 text-[var(--brand-slate)]">
                    Return to your requests, compare board, and approval queue.
                  </p>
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
                <PrimaryButton type="submit" fullWidth>
                  Sign in
                </PrimaryButton>
                <AuthDivider />
                <GoogleAuthButton href={googleStartUrl} />
              </form>
            ) : null}

            {mode === "create" ? (
              <form action="/api/buyer-session" method="post" className="space-y-4">
                <BuyerAuthHiddenFields nextPath={nextPath} intent="register" />
                <div>
                  <h2 className="text-2xl font-semibold text-[var(--brand-navy)]">Create account</h2>
                  <p className="mt-2 text-sm leading-7 text-[var(--brand-slate)]">
                    Open a buyer profile for quote uploads, clean OTD comparison, and approval-gated negotiation.
                  </p>
                </div>
                <Field label="Full name">
                  <input name="legal_name" required autoFocus autoComplete="name" className={inputClassName} />
                </Field>
                <Field label="Email">
                  <input name="email" type="email" required autoComplete="email" className={inputClassName} />
                </Field>
                <div className="grid gap-4 sm:grid-cols-2">
                  <Field label="Home state">
                    <input name="home_state" required maxLength={2} autoComplete="address-level1" className={inputClassName} />
                    <p className="text-xs leading-6 text-[var(--brand-slate)]">
                      Use your two-letter state so taxes, fees, and policy boundaries stay grounded.
                    </p>
                  </Field>
                  <div className="space-y-3">
                    <Field label="Mobile phone (optional)">
                      <input name="phone" type="tel" autoComplete="tel" className={inputClassName} />
                      <p className="text-xs leading-6 text-[var(--brand-slate)]">
                        Phone is optional unless you later choose SMS updates or masked-contact setup.
                      </p>
                    </Field>
                    <SmsConsentCheckbox
                      id="create-account-sms-opt-in"
                      includeHiddenEvidenceFields
                      sourcePath={createAccountSmsSourcePath}
                    />
                  </div>
                </div>
                <Field label="Password">
                  <input name="password" type="password" required minLength={8} autoComplete="new-password" className={inputClassName} />
                </Field>
                {turnstileSiteKey ? (
                  <div className="space-y-2">
                    <span className="text-sm font-medium text-[var(--brand-navy)]">Human verification</span>
                    <div className="cf-turnstile" data-sitekey={turnstileSiteKey} data-theme="light" />
                    <p className="text-xs leading-6 text-[var(--brand-slate)]">
                      Account creation is challenge-protected to block fake buyer profiles.
                    </p>
                  </div>
                ) : (
                  <p className="text-xs leading-6 text-[var(--brand-slate)]">
                    Buyer signup is throttled and bot-filtered. Add Cloudflare Turnstile env vars to enable an interactive challenge.
                  </p>
                )}
                <SecondaryButton type="submit" fullWidth>
                  Create account
                </SecondaryButton>
                <AuthDivider />
                <GoogleAuthButton href={googleStartUrl} />
              </form>
            ) : null}

            {mode === "reset" ? (
              <form action="/api/buyer-session" method="post" className="space-y-4">
                <BuyerAuthHiddenFields nextPath={nextPath} intent="reset" />
                <div>
                  <h2 className="text-2xl font-semibold text-[var(--brand-navy)]">Recover password</h2>
                  <p className="mt-2 text-sm leading-7 text-[var(--brand-slate)]">
                    Verify the buyer details already on file, then set a new password.
                  </p>
                </div>
                <Field label="Email">
                  <input name="email" type="email" required autoFocus autoComplete="email" className={inputClassName} />
                </Field>
                <Field label="Full name on account">
                  <input name="legal_name" required autoComplete="name" className={inputClassName} />
                </Field>
                <div className="grid gap-4 sm:grid-cols-2">
                  <Field label="Home state">
                    <input name="home_state" required maxLength={2} autoComplete="address-level1" className={inputClassName} />
                    <p className="text-xs leading-6 text-[var(--brand-slate)]">
                      Use the two-letter state on the buyer profile.
                    </p>
                  </Field>
                  <Field label="Phone on file (if added)">
                    <input name="phone" autoComplete="tel" className={inputClassName} />
                  </Field>
                </div>
                <Field label="New password">
                  <input name="password" type="password" required minLength={8} autoComplete="new-password" className={inputClassName} />
                </Field>
                <PrimaryButton type="submit" fullWidth>
                  Reset password
                </PrimaryButton>
              </form>
            ) : null}

            <p className="text-center text-sm leading-7 text-[var(--brand-slate)]">
              Your workspace keeps dealer communication structured, masked, and approval-gated.
            </p>
          </div>
        </Surface>
      </div>
    </div>
  );
}

function GoogleAuthButton({ href }: { href: string }) {
  return (
    <ButtonLink href={href} tone="secondary" fullWidth>
      Continue with Google
    </ButtonLink>
  );
}

function AuthDivider() {
  return (
    <div className="flex items-center gap-3" aria-hidden="true">
      <span className="h-px flex-1 bg-[var(--border-soft)]" />
      <span className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-slate)]">or</span>
      <span className="h-px flex-1 bg-[var(--border-soft)]" />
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
      <span className="text-sm font-medium text-[var(--brand-navy)]">{label}</span>
      {children}
    </label>
  );
}

const inputClassName =
  "w-full rounded-[1.15rem] border border-[var(--border-soft)] bg-[var(--surface-ice)] px-4 py-3 text-[var(--brand-navy)] transition focus:border-[rgba(18,181,203,0.4)] focus:outline-none focus:ring-2 focus:ring-[rgba(18,181,203,0.14)]";

function normalizeMode(mode?: AuthMode): AuthMode {
  if (mode === "create" || mode === "reset") {
    return mode;
  }
  return "sign-in";
}

function authModeHref(mode: AuthMode, nextPath: string) {
  return `/auth?mode=${mode}&next=${encodeURIComponent(nextPath)}`;
}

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
      return "The buyer credentials were not accepted or the account already exists.";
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
