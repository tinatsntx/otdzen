import type { Metadata } from "next";
import BrandMark from "@/components/BrandMark";
import BuyerAuthHiddenFields from "@/components/BuyerAuthHiddenFields";
import SmsConsentCheckbox from "@/components/SmsConsentCheckbox";
import { getPublicApiUrl } from "@/lib/api";
import { sanitizeBuyerNextPath } from "@/lib/buyer-auth";
import type { BuyerAuthErrorCode } from "@/lib/buyer-auth-guard";
import { noIndexRobots } from "@/lib/seo";
import { US_STATE_OPTIONS } from "@/lib/us-states";
import { ButtonLink, PrimaryButton, SegmentedControl, Surface } from "@otdzen/ui";

export const metadata: Metadata = {
  title: "Buyer Access | OTDZEN",
  description: "Continue into your private OTDZEN buyer workspace.",
  robots: noIndexRobots,
};

export const dynamic = "force-dynamic";

type AuthMode = "sign-in" | "create" | "reset";
type AuthNoticeCode = "reset";

export default async function AuthPage({
  searchParams,
}: {
  searchParams: Promise<{
    error?: BuyerAuthErrorCode;
    provider?: string;
    reason?: string;
    next?: string;
    mode?: AuthMode;
    notice?: AuthNoticeCode;
  }>;
}) {
  const params = await searchParams;
  const errorMessage = authErrorMessage(params.error, params.provider, params.reason);
  const nextPath = sanitizeBuyerNextPath(params.next ?? "/app");
  const mode = normalizeMode(params.mode);
  const googleStartUrl = getPublicApiUrl("/api/auth/google/start");
  const appleStartUrl = "/api/auth/apple/start";
  const intent = mode === "create" ? "register" : mode === "reset" ? "reset" : "login";

  return (
    <div className="flex min-h-screen items-center justify-center px-4 py-10 sm:px-6">
      <div className="w-full max-w-[30rem] space-y-6">
        <div className="flex flex-col items-center gap-4 text-center">
          <BrandMark
            className="h-20 w-auto max-w-full"
            priority
            title="OTDZEN - See the real price. Counter with confidence."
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
              ]}
            />

            {errorMessage ? (
              <div className="rounded-[1.4rem] border border-[rgba(220,38,38,0.16)] bg-[rgba(239,68,68,0.08)] px-4 py-3 text-sm text-[var(--red-deep)]">
                {errorMessage}
              </div>
            ) : null}
            {params.notice === "reset" ? (
              <div className="rounded-[1.4rem] border border-[rgba(18,181,203,0.22)] bg-[rgba(234,246,248,0.7)] px-4 py-3 text-sm text-[var(--brand-navy)]">
                If an account exists for that email, a reset link is on its way. It expires in 60 minutes.
              </div>
            ) : null}

            <div className="space-y-3">
              <h2 className="text-2xl font-semibold text-[var(--brand-navy)]">
                {mode === "create" ? "Create account" : mode === "reset" ? "Reset your password" : "Sign in"}
              </h2>
              <p className="text-sm leading-7 text-[var(--brand-slate)]">
                {mode === "reset"
                  ? "Enter the email on your buyer account and we will send a signed reset link."
                  : "Use Apple or Google, or your email and password."}
              </p>
            </div>

            {mode !== "reset" ? (
              <div className="space-y-3">
                <ButtonLink href={appleStartUrl} tone="primary" fullWidth>
                  Continue with Apple
                </ButtonLink>
                <ButtonLink href={googleStartUrl} tone="secondary" fullWidth>
                  Continue with Google
                </ButtonLink>
              </div>
            ) : null}

            <form action="/api/buyer-session" method="post" className="space-y-4">
              <BuyerAuthHiddenFields nextPath={nextPath} intent={intent} />

              {mode === "create" ? (
                <Field label="Full legal name">
                  <input
                    id="legal_name"
                    name="legal_name"
                    type="text"
                    required
                    autoComplete="name"
                    className={inputClassName}
                  />
                </Field>
              ) : null}

              <Field label="Email">
                <input
                  id="email"
                  name="email"
                  type="email"
                  required
                  autoComplete="email"
                  className={inputClassName}
                />
              </Field>

              {mode !== "reset" ? (
                <Field label="Password">
                  <input
                    id="password"
                    name="password"
                    type="password"
                    required
                    minLength={8}
                    autoComplete={mode === "create" ? "new-password" : "current-password"}
                    className={inputClassName}
                  />
                </Field>
              ) : null}

              {mode === "create" ? (
                <>
                  <Field label="Home state">
                    <select
                      id="home_state"
                      name="home_state"
                      required
                      autoComplete="address-level1"
                      className={inputClassName}
                      defaultValue=""
                    >
                      <option value="" disabled>
                        Select your state
                      </option>
                      {US_STATE_OPTIONS.map((state) => (
                        <option key={state.code} value={state.code}>
                          {state.name}
                        </option>
                      ))}
                    </select>
                  </Field>
                  <Field label="Phone (optional)">
                    <input
                      id="phone"
                      name="phone"
                      type="tel"
                      autoComplete="tel"
                      className={inputClassName}
                    />
                  </Field>
                  <SmsConsentCheckbox
                    id="sms_opt_in"
                    includeHiddenEvidenceFields
                    sourcePath="/auth?mode=create"
                  />
                </>
              ) : null}

              <PrimaryButton type="submit" fullWidth>
                {mode === "create"
                  ? "Create account"
                  : mode === "reset"
                    ? "Email me a reset link"
                    : "Sign in"}
              </PrimaryButton>
            </form>

            {mode === "sign-in" ? (
              <p className="text-center text-sm leading-7 text-[var(--brand-slate)]">
                <a
                  className="font-semibold text-[var(--brand-teal)] underline-offset-4 hover:underline"
                  href={authModeHref("reset", nextPath)}
                >
                  Forgot your password?
                </a>
              </p>
            ) : null}
            {mode === "reset" ? (
              <p className="text-center text-sm leading-7 text-[var(--brand-slate)]">
                <a
                  className="font-semibold text-[var(--brand-teal)] underline-offset-4 hover:underline"
                  href={authModeHref("sign-in", nextPath)}
                >
                  Back to sign in
                </a>
              </p>
            ) : null}

            <p className="text-center text-sm leading-7 text-[var(--brand-slate)]">
              OTDZEN owns your buyer workspace, requests, approvals, Stripe state, and audit trail.
            </p>
          </div>
        </Surface>
      </div>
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
  return mode === "create" ? "create" : mode === "reset" ? "reset" : "sign-in";
}

function authModeHref(mode: AuthMode, nextPath: string) {
  return `/auth?mode=${mode}&next=${encodeURIComponent(nextPath)}`;
}

function authErrorMessage(errorCode?: BuyerAuthErrorCode, provider?: string, reason?: string): string | null {
  if (errorCode === "invalid" && provider === "apple") {
    switch (reason) {
      case "invalid_state":
      case "missing_callback":
        return "Apple sign-in expired before OTDZEN could verify it. Start again from this page.";
      case "missing_email":
        return "Apple did not send an email address. In iPhone Settings, stop using Apple ID for OTDZEN, then try again and share your email.";
      case "private_relay":
        return "Apple returned a private relay email that cannot be linked to an existing OTDZEN account. Retry and choose to share your email.";
      case "unverified_email":
        return "Apple did not mark the email as verified, so OTDZEN could not link it to an existing buyer account.";
      case "identity_conflict":
        return "That Apple identity is already linked to another buyer account.";
      case "inactive_buyer":
        return "That Apple identity or email is linked to an inactive buyer account.";
      case "token_exchange":
        return "Apple rejected the sign-in response. Start again; if it repeats, OTDZEN now has the server-side reason logged.";
      case "config":
        return "OTDZEN's Apple sign-in configuration needs attention.";
      case "invalid_issuer":
      case "invalid_audience":
      case "expired_token":
      case "invalid_nonce":
        return "Apple sign-in failed a security check. Start again from this page.";
      case "provider_error":
        return "Apple cancelled or rejected the sign-in request.";
      default:
        return "Apple sign-in could not be completed.";
    }
  }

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
      return "That reset link is invalid or expired. Request a new one.";
    case "invalid":
      return "Those credentials were not accepted. Check the email and password, or use a provider button.";
    default:
      return null;
  }
}
