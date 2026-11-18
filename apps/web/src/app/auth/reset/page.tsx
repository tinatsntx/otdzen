import type { Metadata } from "next";
import BrandMark from "@/components/BrandMark";
import BuyerAuthHiddenFields from "@/components/BuyerAuthHiddenFields";
import { sanitizeBuyerNextPath } from "@/lib/buyer-auth";
import { noIndexRobots } from "@/lib/seo";
import { PrimaryButton, Surface } from "@otdzen/ui";

export const metadata: Metadata = {
  title: "Reset Password | OTDZEN",
  description: "Choose a new password for your OTDZEN buyer account.",
  robots: noIndexRobots,
};

export const dynamic = "force-dynamic";

export default async function ResetPasswordPage({
  searchParams,
}: {
  searchParams: Promise<{ token?: string; next?: string }>;
}) {
  const params = await searchParams;
  const token = (params.token ?? "").trim();
  const nextPath = sanitizeBuyerNextPath(params.next ?? "/app");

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
              Choose a new password.
            </h1>
          </div>
        </div>

        <Surface tone="default" padding="lg">
          {token ? (
            <form action="/api/buyer-session" method="post" className="space-y-4">
              <BuyerAuthHiddenFields nextPath={nextPath} intent="reset-confirm" />
              <input type="hidden" name="token" value={token} />
              <label className="block space-y-2">
                <span className="text-sm font-medium text-[var(--brand-navy)]">New password</span>
                <input
                  id="password"
                  name="password"
                  type="password"
                  required
                  minLength={8}
                  autoComplete="new-password"
                  className={inputClassName}
                />
              </label>
              <PrimaryButton type="submit" fullWidth>
                Save password and sign in
              </PrimaryButton>
            </form>
          ) : (
            <div className="space-y-4">
              <p className="text-sm leading-7 text-[var(--brand-slate)]">
                This reset link is missing its token. Request a fresh link and we will email you a
                signed reset URL.
              </p>
              <a
                className="font-semibold text-[var(--brand-teal)] underline-offset-4 hover:underline"
                href="/auth?mode=reset"
              >
                Request a new reset link
              </a>
            </div>
          )}
        </Surface>
      </div>
    </div>
  );
}

const inputClassName =
  "w-full rounded-[1.15rem] border border-[var(--border-soft)] bg-[var(--surface-ice)] px-4 py-3 text-[var(--brand-navy)] transition focus:border-[rgba(18,181,203,0.4)] focus:outline-none focus:ring-2 focus:ring-[rgba(18,181,203,0.14)]";
