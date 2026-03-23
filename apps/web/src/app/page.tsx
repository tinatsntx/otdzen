import Link from "next/link";
import {
  ArrowRight,
  BadgeCheck,
  Bot,
  CircleDollarSign,
  LockKeyhole,
  MessagesSquare,
  Radar,
  ShieldCheck,
} from "lucide-react";

const workflowSteps = [
  {
    eyebrow: "01",
    title: "Target the exact vehicle",
    body: "Set the trim, MSRP ceiling, preferred city or local market, and target out-the-door number you actually care about.",
  },
  {
    eyebrow: "02",
    title: "Let the agent source and negotiate",
    body: "OTDZEN opens masked dealer threads, pushes on clean OTD comparisons, and normalizes quote structure as offers arrive.",
  },
  {
    eyebrow: "03",
    title: "Approve only the high-risk moments",
    body: "Deposits, credit pulls, title details, and final signatures stay gated so the agent cannot overstep your authority.",
  },
];

const operatingRules = [
  "Ranks dealers on clean out-the-door cost, not teaser sale price.",
  "Flags doc fees, forced add-ons, and suspicious quote structure.",
  "Masks direct buyer contact until you decide to move forward.",
  "Keeps a human approval wall around money, credit, and signature events.",
];

export default function LandingPage() {
  return (
    <div className="space-y-24 pb-12 pt-6 text-white">
      <section className="grid gap-8 lg:grid-cols-[1.15fr_0.85fr] lg:items-center">
        <div className="space-y-8">
          <div className="inline-flex items-center gap-2 rounded-full border border-[var(--brand-teal)]/25 bg-[var(--brand-teal)]/10 px-4 py-2 text-xs font-semibold uppercase tracking-[0.28em] text-[var(--brand-teal)]">
            Public launch surface
          </div>
          <div className="space-y-5">
            <h1 className="max-w-4xl font-outfit text-5xl font-semibold leading-[1.02] tracking-tight text-white sm:text-6xl lg:text-7xl">
              Put a disciplined AI buyer between you and the dealership.
            </h1>
            <p className="max-w-2xl text-lg leading-8 text-slate-300 sm:text-xl">
              OTDZEN is a buyer-side negotiation system for new vehicle purchases. It sources dealers,
              compares real out-the-door numbers, and keeps approval boundaries where they belong.
            </p>
          </div>

          <div className="flex flex-wrap gap-3">
            <Link
              href="/auth?next=/app/requests/new"
              className="inline-flex items-center gap-2 rounded-full border border-[var(--brand-teal)]/35 bg-[linear-gradient(135deg,rgba(18,181,203,0.3),rgba(18,181,203,0.16))] px-5 py-3 text-sm font-semibold text-white transition hover:bg-[linear-gradient(135deg,rgba(18,181,203,0.4),rgba(18,181,203,0.24))]"
            >
              Open Deal Rescue
              <ArrowRight className="h-4 w-4" />
            </Link>
            <Link
              href="/auth?next=/app"
              className="inline-flex items-center gap-2 rounded-full border border-white/10 bg-white/5 px-5 py-3 text-sm font-medium text-slate-200 transition hover:border-white/20 hover:bg-white/8"
            >
              Buyer Access
            </Link>
            <Link
              href="/#workflow"
              className="inline-flex items-center gap-2 rounded-full border border-white/10 bg-transparent px-5 py-3 text-sm font-medium text-slate-300 transition hover:border-white/20 hover:bg-white/5"
            >
              See The Workflow
            </Link>
          </div>

          <div className="flex flex-wrap gap-3 text-sm text-slate-200">
            <span className="rounded-full border border-white/10 bg-white/5 px-3 py-1.5">Clean OTD-first ranking</span>
            <span className="rounded-full border border-white/10 bg-white/5 px-3 py-1.5">Masked dealer threads</span>
            <span className="rounded-full border border-white/10 bg-white/5 px-3 py-1.5">Approval wall for money and signatures</span>
          </div>
        </div>

        <div className="relative">
          <div className="absolute inset-0 rounded-[2.5rem] bg-[radial-gradient(circle_at_top_right,rgba(18,181,203,0.3),transparent_45%)] blur-2xl" />
          <div className="relative overflow-hidden rounded-[2.5rem] border border-white/10 bg-[linear-gradient(160deg,rgba(10,18,34,0.98),rgba(15,23,42,0.86))] p-6 shadow-[0_32px_90px_rgba(7,20,42,0.45)]">
            <div className="grid gap-4 sm:grid-cols-2">
              <SignalCard
                icon={<Radar className="h-5 w-5 text-[var(--brand-teal)]" />}
                label="Dealer coverage"
                value="Local-market and rooftop filtering"
              />
              <SignalCard
                icon={<CircleDollarSign className="h-5 w-5 text-emerald-300" />}
                label="Decision metric"
                value="Clean OTD over gimmick pricing"
              />
              <SignalCard
                icon={<MessagesSquare className="h-5 w-5 text-sky-300" />}
                label="Negotiation surface"
                value="Masked email threads"
              />
              <SignalCard
                icon={<LockKeyhole className="h-5 w-5 text-amber-300" />}
                label="Human boundary"
                value="Approval gates on risky actions"
              />
            </div>

            <div className="mt-6 rounded-[2rem] border border-white/10 bg-black/20 p-5">
              <p className="text-xs font-semibold uppercase tracking-[0.22em] text-slate-400">
                Control surface
              </p>
              <div className="mt-4 space-y-4">
                <div className="rounded-2xl border border-[var(--brand-teal)]/15 bg-[var(--brand-teal)]/8 p-4">
                  <div className="flex items-center justify-between gap-4">
                    <div>
                      <p className="text-sm text-slate-400">Top-ranked dealer</p>
                      <p className="mt-1 text-xl font-semibold text-white">City Toyota</p>
                    </div>
                    <div className="text-right">
                      <p className="text-sm text-slate-400">Clean OTD</p>
                      <p className="mt-1 font-outfit text-2xl font-semibold text-emerald-300">$56,120</p>
                    </div>
                  </div>
                </div>
                <div className="grid gap-3 sm:grid-cols-2">
                  <div className="rounded-2xl border border-white/10 bg-white/5 p-4">
                    <p className="text-sm text-slate-400">Agent state</p>
                    <p className="mt-2 text-base font-medium text-white">Awaiting dealer quote revision</p>
                  </div>
                  <div className="rounded-2xl border border-amber-300/20 bg-amber-300/10 p-4">
                    <p className="text-sm text-amber-100">Approval queue</p>
                    <p className="mt-2 text-base font-medium text-white">Finance authorization pending</p>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      <section id="workflow" className="space-y-8">
        <div className="max-w-2xl">
          <p className="text-xs font-semibold uppercase tracking-[0.26em] text-[var(--brand-teal)]">
            How it works
          </p>
          <h2 className="mt-3 font-outfit text-4xl font-semibold tracking-tight text-white">
            A buyer workflow built around leverage, clarity, and restraint.
          </h2>
        </div>

        <div className="grid gap-5 lg:grid-cols-3">
          {workflowSteps.map((step) => (
            <div
              key={step.eyebrow}
              className="rounded-[2rem] border border-white/10 bg-[rgba(15,23,42,0.72)] p-6 shadow-[0_18px_60px_rgba(7,20,42,0.24)] backdrop-blur-sm"
            >
              <p className="text-xs font-semibold uppercase tracking-[0.24em] text-[var(--brand-teal)]">
                {step.eyebrow}
              </p>
              <h3 className="mt-3 text-2xl font-semibold text-white">{step.title}</h3>
              <p className="mt-4 leading-7 text-slate-300">{step.body}</p>
            </div>
          ))}
        </div>
      </section>

      <section id="boundary" className="grid gap-6 lg:grid-cols-[0.95fr_1.05fr]">
        <div className="rounded-[2rem] border border-white/10 bg-[rgba(15,23,42,0.78)] p-8">
          <p className="text-xs font-semibold uppercase tracking-[0.24em] text-[var(--brand-teal)]">
            Guardrails
          </p>
          <h2 className="mt-3 font-outfit text-4xl font-semibold tracking-tight text-white">
            The system should push hard on dealers, not on the buyer.
          </h2>
          <p className="mt-4 max-w-xl leading-7 text-slate-300">
            OTDZEN is designed around constrained authority. Negotiation and comparison can be automated.
            Payments, identity, credit, and signatures remain explicitly buyer-approved.
          </p>
        </div>

        <div className="grid gap-4">
          {operatingRules.map((rule) => (
            <div
              key={rule}
              className="flex items-start gap-3 rounded-[1.6rem] border border-white/10 bg-white/5 px-5 py-4"
            >
              <BadgeCheck className="mt-0.5 h-5 w-5 shrink-0 text-[var(--brand-teal)]" />
              <p className="text-slate-200">{rule}</p>
            </div>
          ))}
        </div>
      </section>

      <section
        id="control-surface"
        className="rounded-[2.4rem] border border-white/10 bg-[linear-gradient(145deg,rgba(15,23,42,0.98),rgba(18,181,203,0.16))] p-8 shadow-[0_32px_90px_rgba(7,20,42,0.45)] sm:p-10"
      >
        <div className="grid gap-8 lg:grid-cols-[0.9fr_1.1fr] lg:items-center">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.24em] text-[var(--brand-teal)]">
              Private buyer workspace
            </p>
            <h2 className="mt-3 font-outfit text-4xl font-semibold tracking-tight text-white">
              The live control surface now sits behind a private boundary.
            </h2>
            <p className="mt-4 max-w-xl leading-7 text-slate-300">
              The production app is no longer exposed as the public homepage. Staff/admin access now
              lives behind a gated path while the public site explains the product clearly.
            </p>
            <div className="mt-6 flex flex-wrap gap-3">
              <Link
                href="/auth?next=/app"
                className="inline-flex items-center gap-2 rounded-full border border-white/10 bg-white px-5 py-3 text-sm font-semibold text-slate-950 transition hover:bg-slate-100"
              >
                Buyer Access
                <ArrowRight className="h-4 w-4" />
              </Link>
              <Link
                href="/auth?next=/app/requests/new"
                className="inline-flex items-center gap-2 rounded-full border border-[var(--brand-teal)]/35 bg-[var(--brand-teal)]/15 px-5 py-3 text-sm font-semibold text-white transition hover:bg-[var(--brand-teal)]/20"
              >
                Start New Rescue
                <ArrowRight className="h-4 w-4" />
              </Link>
            </div>
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <FeatureCard
              icon={<Bot className="h-5 w-5 text-[var(--brand-teal)]" />}
              title="Agent-led sourcing"
              body="Vehicle requests, dealer threads, and messaging drafts live inside the private app."
            />
            <FeatureCard
              icon={<ShieldCheck className="h-5 w-5 text-emerald-300" />}
              title="Approval center"
              body="Sensitive actions remain buyer-controlled instead of being executed automatically."
            />
            <FeatureCard
              icon={<MessagesSquare className="h-5 w-5 text-sky-300" />}
              title="Conversation tracking"
              body="Staff views show inbound and outbound dealer traffic in one place."
            />
            <FeatureCard
              icon={<LockKeyhole className="h-5 w-5 text-amber-300" />}
              title="Temporary gate today"
              body="A passcode wall is in place now until full account-based auth ships."
            />
          </div>
        </div>
      </section>

      <section className="border-t border-white/10 pt-6 text-center">
        <p className="text-xs uppercase tracking-[0.24em] text-slate-500">Internal use only</p>
        <div className="mt-3">
          <Link
            href="/access"
            className="text-sm font-medium text-slate-400 transition hover:text-white"
          >
            Staff/Admin Login
          </Link>
        </div>
      </section>
    </div>
  );
}

function SignalCard({
  icon,
  label,
  value,
}: {
  icon: React.ReactNode;
  label: string;
  value: string;
}) {
  return (
    <div className="rounded-[1.4rem] border border-white/10 bg-white/5 p-4">
      <div className="flex items-center gap-2">
        <div className="rounded-xl bg-black/25 p-2">{icon}</div>
        <p className="text-sm text-slate-400">{label}</p>
      </div>
      <p className="mt-3 text-base font-medium text-white">{value}</p>
    </div>
  );
}

function FeatureCard({
  icon,
  title,
  body,
}: {
  icon: React.ReactNode;
  title: string;
  body: string;
}) {
  return (
    <div className="rounded-[1.6rem] border border-white/10 bg-white/5 p-5">
      <div className="flex items-center gap-3">
        <div className="rounded-2xl bg-black/25 p-2.5">{icon}</div>
        <h3 className="text-lg font-semibold text-white">{title}</h3>
      </div>
      <p className="mt-4 leading-7 text-slate-300">{body}</p>
    </div>
  );
}
