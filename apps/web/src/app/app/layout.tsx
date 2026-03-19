import { cookies } from "next/headers";
import Link from "next/link";
import {
  LayoutDashboard,
  Shield,
  PlusCircle,
  Scale,
  Store,
  ShieldAlert,
  ShieldCheck,
  Users,
} from "lucide-react";
import BuyerSignOutButton from "@/components/BuyerSignOutButton";
import SignOutButton from "@/components/SignOutButton";
import { BUYER_SESSION_COOKIE, getBuyerSession } from "@/lib/buyer-auth";
import { getOperatorSession, OPERATOR_SESSION_COOKIE } from "@/lib/operator-auth";

export default async function BuyerLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  const cookieStore = await cookies();
  const operatorSession = await getOperatorSession(cookieStore.get(OPERATOR_SESSION_COOKIE)?.value);
  const session = await getBuyerSession(cookieStore.get(BUYER_SESSION_COOKIE)?.value);

  if (operatorSession) {
    return (
      <div className="space-y-8">
        <section className="rounded-[1.6rem] border border-white/10 bg-[linear-gradient(135deg,rgba(15,23,42,0.94),rgba(18,181,203,0.16))] p-4 shadow-[0_24px_80px_rgba(7,20,42,0.32)] sm:rounded-[2rem] sm:p-6">
          <div className="flex flex-col gap-6 lg:flex-row lg:items-end lg:justify-between">
            <div>
              <p className="text-xs font-semibold uppercase tracking-[0.24em] text-[var(--brand-teal)]">
                Staff/admin control surface
              </p>
              <h1 className="mt-3 font-outfit text-3xl font-semibold tracking-tight text-white">
                Run operations, dealer coverage, and approvals from one workspace.
              </h1>
              <p className="mt-3 max-w-2xl text-sm leading-7 text-slate-300">
                This workspace is scoped to internal request operations, dealer discovery coverage,
                quote intake, messaging diagnostics, and operator account management.
              </p>
              <p className="mt-3 text-sm text-slate-400">
                Signed in as <span className="font-medium text-white">{operatorSession.name}</span>
                {" | "}
                <span className="text-slate-300">{operatorSession.email}</span>
                {" | "}
                <span className="uppercase tracking-[0.14em] text-slate-300">{operatorSession.role}</span>
              </p>
              {session ? (
                <p className="mt-2 text-xs uppercase tracking-[0.18em] text-amber-200">
                  Buyer session detected. Operator mode is taking precedence for this view.
                </p>
              ) : null}
            </div>
            <div className="flex flex-col items-start gap-3 sm:flex-row sm:items-center">
              <div className="inline-flex items-center gap-2 rounded-full border border-sky-300/20 bg-sky-300/10 px-4 py-2 text-xs font-semibold uppercase tracking-[0.22em] text-sky-100">
                <Shield className="h-4 w-4" />
                Staff-authenticated
              </div>
              <SignOutButton />
            </div>
          </div>

          <div className="mt-6 flex gap-3 overflow-x-auto pb-1 no-scrollbar sm:flex-wrap">
            <Link
              href="/app"
              className="inline-flex shrink-0 items-center gap-2 rounded-full border border-white/10 bg-white/5 px-4 py-2 text-sm font-medium text-white transition hover:border-white/20 hover:bg-white/10"
            >
              <LayoutDashboard className="h-4 w-4 text-[var(--brand-teal)]" />
              Operations
            </Link>
            <Link
              href="/app/dealers"
              className="inline-flex shrink-0 items-center gap-2 rounded-full border border-white/10 bg-white/5 px-4 py-2 text-sm font-medium text-white transition hover:border-white/20 hover:bg-white/10"
            >
              <Store className="h-4 w-4 text-amber-300" />
              Dealers
            </Link>
            <Link
              href="/app/compare"
              className="inline-flex shrink-0 items-center gap-2 rounded-full border border-white/10 bg-white/5 px-4 py-2 text-sm font-medium text-white transition hover:border-white/20 hover:bg-white/10"
            >
              <Scale className="h-4 w-4 text-sky-300" />
              Compare Table
            </Link>
            <Link
              href="/app/activity"
              className="inline-flex shrink-0 items-center gap-2 rounded-full border border-white/10 bg-white/5 px-4 py-2 text-sm font-medium text-white transition hover:border-white/20 hover:bg-white/10"
            >
              <ShieldAlert className="h-4 w-4 text-emerald-300" />
              Audit Trail
            </Link>
            {operatorSession.role === "admin" ? (
              <Link
                href="/app/operators"
                className="inline-flex shrink-0 items-center gap-2 rounded-full border border-white/10 bg-white/5 px-4 py-2 text-sm font-medium text-white transition hover:border-white/20 hover:bg-white/10"
              >
                <Users className="h-4 w-4 text-violet-300" />
                Operators
              </Link>
            ) : null}
          </div>
        </section>

        {children}
      </div>
    );
  }

  return (
    <div className="space-y-8">
      <section className="rounded-[1.6rem] border border-white/10 bg-[linear-gradient(135deg,rgba(15,23,42,0.94),rgba(18,181,203,0.12))] p-4 shadow-[0_24px_80px_rgba(7,20,42,0.32)] sm:rounded-[2rem] sm:p-6">
        <div className="flex flex-col gap-6 lg:flex-row lg:items-end lg:justify-between">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.24em] text-[var(--brand-teal)]">
              Buyer workspace
            </p>
            <h1 className="mt-3 font-outfit text-2xl font-semibold tracking-tight text-white sm:text-3xl">
              Run Deal Rescue without surrendering approvals or auditability.
            </h1>
            <p className="mt-3 max-w-2xl text-sm leading-7 text-slate-300">
              This workspace is scoped to your new-car request, clean OTD comparisons, dealer threads,
              and the specific actions OTDZEN will not take without your approval.
            </p>
            {session ? (
              <p className="mt-3 text-sm text-slate-400">
                Signed in as <span className="font-medium text-white">{session.legalName}</span>
                {" | "}
                <span className="text-slate-300">{session.email}</span>
              </p>
            ) : null}
          </div>
          <div className="flex flex-col items-start gap-3 sm:flex-row sm:items-center">
            <div className="inline-flex items-center gap-2 rounded-full border border-emerald-300/20 bg-emerald-300/10 px-4 py-2 text-xs font-semibold uppercase tracking-[0.22em] text-emerald-200">
              <ShieldCheck className="h-4 w-4" />
              Buyer-authenticated
            </div>
            <BuyerSignOutButton />
          </div>
        </div>

        <div className="mt-6 flex gap-3 overflow-x-auto pb-1 no-scrollbar sm:flex-wrap">
          <Link
            href="/app"
            className="inline-flex shrink-0 items-center gap-2 rounded-full border border-white/10 bg-white/5 px-4 py-2 text-sm font-medium text-white transition hover:border-white/20 hover:bg-white/10"
          >
            <LayoutDashboard className="h-4 w-4 text-[var(--brand-teal)]" />
            Dashboard
          </Link>
          <Link
            href="/app/requests/new"
            className="inline-flex shrink-0 items-center gap-2 rounded-full border border-white/10 bg-white/5 px-4 py-2 text-sm font-medium text-white transition hover:border-white/20 hover:bg-white/10"
          >
            <PlusCircle className="h-4 w-4 text-sky-300" />
            New Request
          </Link>
          <Link
            href="/app/compare"
            className="inline-flex shrink-0 items-center gap-2 rounded-full border border-white/10 bg-white/5 px-4 py-2 text-sm font-medium text-white transition hover:border-white/20 hover:bg-white/10"
          >
            <Scale className="h-4 w-4 text-amber-300" />
            Compare Table
          </Link>
          <Link
            href="/app/activity"
            className="inline-flex shrink-0 items-center gap-2 rounded-full border border-white/10 bg-white/5 px-4 py-2 text-sm font-medium text-white transition hover:border-white/20 hover:bg-white/10"
          >
            <ShieldAlert className="h-4 w-4 text-emerald-300" />
            Approval Activity
          </Link>
        </div>
      </section>

      {children}
    </div>
  );
}
