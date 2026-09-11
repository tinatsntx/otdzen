import type { Metadata } from "next";
import BrandMark from "@/components/BrandMark";
import { sanitizeNextPath, usesPasswordOperatorLogin } from "@/lib/operator-auth";
import { noIndexRobots } from "@/lib/seo";
import { PrimaryButton, Surface } from "@otdzen/ui";

export const metadata: Metadata = {
  title: "Staff/Admin Access | OTDZEN",
  description: "Private staff and admin access gate for the OTDZEN operations workspace.",
  robots: noIndexRobots,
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
    <div className="flex min-h-screen items-center justify-center px-4 py-10">
      <div className="w-full max-w-md space-y-5">
        <div className="flex items-center gap-3">
          <BrandMark className="h-12 w-12" priority title="OTDZEN staff access" />
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-slate)]">
              Internal route
            </p>
            <h1 className="text-2xl font-semibold tracking-tight text-[var(--brand-navy)]">
              Staff and admin access
            </h1>
          </div>
        </div>

        <Surface tone="default" padding="lg">
          <p className="text-sm leading-7 text-[var(--brand-slate)]">
            This route is for internal request operations and diagnostics. It is intentionally kept
            separate from the buyer-facing sign-in flow.
          </p>

          <form action="/api/operator-session" method="post" className="mt-6 space-y-4">
            <input type="hidden" name="next" value={nextPath} />
            {usesNamedAccounts ? (
              <>
                <Field label="Staff email">
                  <input
                    id="email"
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
                    id="password"
                    name="password"
                    type="password"
                    required
                    autoComplete="current-password"
                    className={inputClassName}
                  />
                </Field>
              </>
            ) : (
              <Field label="Staff passcode">
                <input
                  id="passcode"
                  name="passcode"
                  type="password"
                  required
                  autoFocus
                  autoComplete="current-password"
                  className={inputClassName}
                />
              </Field>
            )}

            {hasError ? (
              <div className="rounded-[1.25rem] border border-[rgba(220,38,38,0.16)] bg-[rgba(239,68,68,0.08)] px-4 py-3 text-sm text-[var(--red-deep)]">
                {usesNamedAccounts ? "The staff credentials were not accepted." : "The staff passcode was not accepted."}
              </div>
            ) : null}

            <PrimaryButton type="submit" fullWidth>
              Continue
            </PrimaryButton>
          </form>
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
