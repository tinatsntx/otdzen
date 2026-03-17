import { cookies } from "next/headers";
import Link from "next/link";
import {
  Fingerprint,
  LayoutDashboard,
  PlusCircle,
  Scale,
  ShieldCheck,
  Store,
  Users,
} from "lucide-react";
import SignOutButton from "@/components/SignOutButton";
import { getOperatorSession, OPERATOR_SESSION_COOKIE } from "@/lib/operator-auth";

export default async function OperatorLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  const cookieStore = await cookies();
  const session = await getOperatorSession(cookieStore.get(OPERATOR_SESSION_COOKIE)?.value);

  return (
    <div className="space-y-8">
      <section className="rounded-[2rem] border border-white/10 bg-[linear-gradient(135deg,rgba(15,23,42,0.94),rgba(18,181,203,0.12))] p-6 shadow-[0_24px_80px_rgba(7,20,42,0.32)]">
        <div className="flex flex-col gap-6 lg:flex-row lg:items-end lg:justify-between">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.24em] text-[var(--brand-teal)]">
              Private operator app
            </p>
            <h1 className="mt-3 font-outfit text-3xl font-semibold tracking-tight text-white">
              Control the negotiation surface without exposing the buyer.
            </h1>
            <p className="mt-3 max-w-2xl text-sm leading-7 text-slate-300">
              This is the private operations layer for request intake, dealer conversations, quote
              ranking, and approval review.
            </p>
            {session ? (
              <p className="mt-3 text-sm text-slate-400">
                Signed in as <span className="font-medium text-white">{session.name}</span>
                {" | "}
                <span className="text-slate-300">{session.email}</span>
              </p>
            ) : null}
          </div>
          <div className="flex items-center gap-3">
            <div className="inline-flex items-center gap-2 rounded-full border border-emerald-300/20 bg-emerald-300/10 px-4 py-2 text-xs font-semibold uppercase tracking-[0.22em] text-emerald-200">
              <ShieldCheck className="h-4 w-4" />
              Gated session
            </div>
            <SignOutButton />
          </div>
        </div>

        <div className="mt-6 flex flex-wrap gap-3">
          <Link
            href="/app"
            className="inline-flex items-center gap-2 rounded-full border border-white/10 bg-white/5 px-4 py-2 text-sm font-medium text-white transition hover:border-white/20 hover:bg-white/10"
          >
            <LayoutDashboard className="h-4 w-4 text-[var(--brand-teal)]" />
            Dashboard
          </Link>
          <Link
            href="/app/requests/new"
            className="inline-flex items-center gap-2 rounded-full border border-white/10 bg-white/5 px-4 py-2 text-sm font-medium text-white transition hover:border-white/20 hover:bg-white/10"
          >
            <PlusCircle className="h-4 w-4 text-sky-300" />
            New Request
          </Link>
          <Link
            href="/app/compare"
            className="inline-flex items-center gap-2 rounded-full border border-white/10 bg-white/5 px-4 py-2 text-sm font-medium text-white transition hover:border-white/20 hover:bg-white/10"
          >
            <Scale className="h-4 w-4 text-amber-300" />
            Compare Board
          </Link>
          <Link
            href="/app/activity"
            className="inline-flex items-center gap-2 rounded-full border border-white/10 bg-white/5 px-4 py-2 text-sm font-medium text-white transition hover:border-white/20 hover:bg-white/10"
          >
            <Fingerprint className="h-4 w-4 text-emerald-300" />
            Activity
          </Link>
          {session?.role === "admin" ? (
            <Link
              href="/app/dealers"
              className="inline-flex items-center gap-2 rounded-full border border-white/10 bg-white/5 px-4 py-2 text-sm font-medium text-white transition hover:border-white/20 hover:bg-white/10"
            >
              <Store className="h-4 w-4 text-amber-300" />
              Dealers
            </Link>
          ) : null}
          {session?.role === "admin" ? (
            <Link
              href="/app/operators"
              className="inline-flex items-center gap-2 rounded-full border border-white/10 bg-white/5 px-4 py-2 text-sm font-medium text-white transition hover:border-white/20 hover:bg-white/10"
            >
              <Users className="h-4 w-4 text-sky-300" />
              Operators
            </Link>
          ) : null}
        </div>
      </section>

      {children}
    </div>
  );
}
