import type { Metadata } from "next";
import BrandMark from "@/components/BrandMark";
import { getPublicApiUrl } from "@/lib/api";
import { sanitizeBuyerNextPath } from "@/lib/buyer-auth";
import type { BuyerAuthErrorCode } from "@/lib/buyer-auth-guard";
import { noIndexRobots } from "@/lib/seo";
import { ButtonLink, SegmentedControl, Surface } from "@otdzen/ui";

export const metadata: Metadata = {
  title: "Buyer Access | OTDZEN",
  description: "Continue into your private OTDZEN buyer workspace.",
  robots: noIndexRobots,
};

export const dynamic = "force-dynamic";

type AuthMode = "sign-in" | "create";

export default async function AuthPage({
  searchParams,
}: {
  searchParams: Promise<{
    error?: BuyerAuthErrorCode;
    provider?: string;
    reason?: string;
    next?: string;
    mode?: AuthMode | "reset";
  }>;
}) {
  const params = await searchParams;
  const errorMessage = authErrorMessage(params.error, params.provider, params.reason);
  const nextPath = sanitizeBuyerNextPath(params.next ?? "/app");
  const mode = normalizeMode(params.mode);
  const googleStartUrl = getPublicApiUrl("/api/auth/google/start");
  const appleStartUrl = getPublicApiUrl("/api/auth/apple/start");

  return (
    <div className="flex min-h-screen items-center justify-center px-4 py-10 sm:px-6">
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
              ]}
            />

            {errorMessage ? (
              <div className="rounded-[1.4rem] border border-[rgba(220,38,38,0.16)] bg-[rgba(239,68,68,0.08)] px-4 py-3 text-sm text-[#991b1b]">
                {errorMessage}
              </div>
            ) : null}

            <div className="space-y-3">
              <h2 className="text-2xl font-semibold text-[var(--brand-navy)]">
                {mode === "create" ? "Create account" : "Sign in"}
              </h2>
              <p className="text-sm leading-7 text-[var(--brand-slate)]">
                Use Apple or Google to keep your buyer account passwordless and tied to a verified identity provider.
              </p>
            </div>

            <div className="space-y-3">
              <ButtonLink href={appleStartUrl} tone="primary" fullWidth>
                Continue with Apple
              </ButtonLink>
              <ButtonLink href={googleStartUrl} tone="secondary" fullWidth>
                Continue with Google
              </ButtonLink>
            </div>

            <p className="text-center text-sm leading-7 text-[var(--brand-slate)]">
              OTDZEN owns your buyer workspace, requests, approvals, Stripe state, and audit trail.
            </p>
          </div>
        </Surface>
      </div>
    </div>
  );
}

function normalizeMode(mode?: AuthMode | "reset"): AuthMode {
  return mode === "create" ? "create" : "sign-in";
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
      return "We could not verify those buyer recovery details.";
    case "invalid":
      return "The identity provider sign-in could not be completed.";
    default:
      return null;
  }
}
