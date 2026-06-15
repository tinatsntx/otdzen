import type { Metadata } from "next";
import Link from "next/link";
import {
  LockKeyhole,
  Mail,
  MessagesSquare,
  ShieldCheck,
  Stamp,
  Trash2,
  UserRoundCheck,
} from "lucide-react";
import { JsonLd } from "@/components/JsonLd";
import { MarketingFooter } from "@/components/MarketingFooter";
import { MarketingHeader } from "@/components/MarketingHeader";
import { trustCenterCopy } from "@/content/marketingCopy";
import { buildPageMetadata } from "@/lib/seo";
import { buildAboutPageJsonLd, buildBreadcrumbJsonLd } from "@/lib/structured-data";
import { ButtonLink, Surface } from "@otdzen/ui";

export const metadata: Metadata = buildPageMetadata({
  description:
    "Understand how OTDZEN protects buyer identity, keeps approvals explicit, and maintains an auditable dealer record.",
  path: "/trust",
  title: "OTDZEN Trust Center: Buyer Control, Privacy, and AI Boundaries | OTDZEN",
});

const trustCards = [
  {
    icon: LockKeyhole,
    title: "Protected contact info",
    body: "OTDZEN keeps buyer identity masked while the quote and negotiation loop is still being cleaned up. Dealers do not get unrestricted buyer contact data by default.",
  },
  {
    icon: MessagesSquare,
    title: "Written record first",
    body: "Dealer conversations are pushed toward structured written quotes so pricing can be audited instead of remembered.",
  },
  {
    icon: ShieldCheck,
    title: "Approval wall",
    body: "Deposits, credit, identity release, contract steps, and signature-risk moments stay explicitly buyer-controlled.",
  },
  {
    icon: Stamp,
    title: "Fee and paperwork review",
    body: "Quotes and closing paperwork are checked for suspicious add-ons, missing lines, and drift from the written deal whenever that evidence is available.",
  },
  {
    icon: UserRoundCheck,
    title: "Authorized agent disclosure",
    body: "OTDZEN identifies itself as an AI-assisted buying desk. It does not impersonate the buyer or cross approval boundaries.",
  },
];

const trustSections = [
  {
    title: "Privacy and data handling",
    body: [
      "Quote uploads, dealer messages, and approvals are stored so the buyer can review the commercial record later instead of trusting a disappearing chat transcript.",
      "Public quote audits are value-first. The buyer only needs a full account if the deal is worth moving into the protected workspace.",
      "The system keeps structured evidence because clean OTD comparison is only useful if the source lines are reviewable.",
    ],
  },
  {
    title: "AI boundaries and non-impersonation",
    body: [
      "OTDZEN is buyer-side software. It is allowed to source, compare, challenge, and document dealer offers.",
      "OTDZEN does not pretend to be the buyer and does not make silent high-risk decisions in the background.",
      "If the dealer asks for money, credit, identity release, title movement, or signature, the system is supposed to stop and ask the buyer explicitly.",
    ],
  },
  {
    title: "Approval and audit trail",
    body: [
      "Every consequential step should leave a traceable record tied to the request, conversation, quote, or approval event.",
      "The buyer workspace is designed to explain what changed, what is being asked for, and why it matters before the buyer acts.",
      "The product ranks real economics first: sale price, incentives, fees, taxes, registration, add-ons, clean OTD, confidence, and evidence.",
    ],
  },
  {
    title: "Deletion, support, and security basics",
    body: [
      "Archive and deletion controls exist so stale requests and artifacts do not sit in the workspace forever by accident.",
      "Support and trust questions can be routed to quotes@otdzen.com.",
      "Security posture is practical, not theatrical: challenge-protected signup when configured, masked communication paths where supported, and approval gates around the risky moments.",
    ],
  },
];

export default function TrustCenterPage() {
  return (
    <div className="pb-16">
      <JsonLd
        data={[
          buildBreadcrumbJsonLd([
            { name: "Home", path: "/" },
            { name: "Trust Center", path: "/trust" },
          ]),
          buildAboutPageJsonLd(),
        ]}
      />
      <MarketingHeader activeSection="home" />

      <main>
        <section className="mx-auto max-w-[80rem] px-4 pb-12 pt-12 sm:px-6 lg:px-8 lg:pb-18 lg:pt-16">
          <div className="max-w-4xl space-y-4">
            <p className="text-[0.72rem] font-semibold uppercase tracking-[0.22em] text-[var(--brand-teal)]">
              Trust center
            </p>
            <h1 className="text-4xl font-semibold tracking-tight text-[var(--brand-navy)] sm:text-5xl">
              Buyer-side controls should be obvious before you hand over your data or your signature.
            </h1>
            <p className="max-w-3xl text-base leading-8 text-[var(--brand-slate)] sm:text-lg">
              OTDZEN is designed around clean OTD comparison, protected contact boundaries, and
              explicit approval gates at the moments that actually matter.
            </p>
          </div>

          <div className="mt-10 grid gap-5 lg:grid-cols-2">
            {trustCards.map((card) => {
              const Icon = card.icon;
              return (
                <Surface key={card.title} tone="default" padding="lg">
                  <div className="flex items-start gap-4">
                    <div className="rounded-2xl bg-[rgba(18,181,203,0.12)] p-3 text-[var(--brand-teal)]">
                      <Icon className="h-5 w-5" />
                    </div>
                    <div>
                      <h2 className="text-xl font-semibold text-[var(--brand-navy)]">{card.title}</h2>
                      <p className="mt-3 text-sm leading-7 text-[var(--brand-slate)]">{card.body}</p>
                    </div>
                  </div>
                </Surface>
              );
            })}
          </div>
        </section>

        <section className="mx-auto max-w-[80rem] px-4 py-10 sm:px-6 lg:px-8 lg:py-16">
          <Surface tone="accent" padding="lg">
            <div className="grid gap-8 lg:grid-cols-[0.82fr_1.18fr] lg:items-start">
              <div>
                <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
                  Approval boundaries
                </p>
                <h2 className="mt-3 text-3xl font-semibold text-[var(--brand-navy)]">
                  {trustCenterCopy.boundaryHeading}
                </h2>
                <p className="mt-4 text-sm leading-7 text-[var(--brand-slate)] sm:text-base">
                  {trustCenterCopy.boundaryBody}
                </p>
                <div className="mt-6 flex flex-wrap gap-3">
                  <ButtonLink href={trustCenterCopy.primaryCta.href} size="sm">
                    {trustCenterCopy.primaryCta.label}
                  </ButtonLink>
                  <ButtonLink href={trustCenterCopy.secondaryCta.href} tone="secondary" size="sm">
                    {trustCenterCopy.secondaryCta.label}
                  </ButtonLink>
                  <ButtonLink href="/sample-teardown" tone="ghost" size="sm">
                    View sample teardown
                  </ButtonLink>
                </div>
              </div>

              <div className="overflow-hidden rounded-[1.35rem] border border-[var(--border-soft)] bg-white">
                <div className="grid bg-[var(--brand-navy)] text-sm font-semibold text-white sm:grid-cols-2">
                  <div className="border-b border-white/10 px-4 py-3 sm:border-b-0 sm:border-r">
                    {trustCenterCopy.canHelpHeading}
                  </div>
                  <div className="px-4 py-3">{trustCenterCopy.willNotHeading}</div>
                </div>
                <div className="grid sm:grid-cols-2">
                  <ul className="divide-y divide-[var(--border-soft)] border-b border-[var(--border-soft)] sm:border-b-0 sm:border-r">
                    {trustCenterCopy.canHelp.map((item) => (
                      <li key={item} className="px-4 py-3 text-sm leading-6 text-[var(--brand-slate)]">
                        {item}
                      </li>
                    ))}
                  </ul>
                  <ul className="divide-y divide-[var(--border-soft)]">
                    {trustCenterCopy.willNot.map((item) => (
                      <li key={item} className="px-4 py-3 text-sm leading-6 text-[var(--brand-slate)]">
                        {item}
                      </li>
                    ))}
                  </ul>
                </div>
              </div>
            </div>
          </Surface>
        </section>

        <section className="mx-auto max-w-[80rem] px-4 py-10 sm:px-6 lg:px-8 lg:py-16">
          <div className="grid gap-5 lg:grid-cols-2">
            {trustSections.map((section, index) => (
              <Surface key={section.title} tone={index % 2 === 0 ? "default" : "muted"} padding="lg">
                <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
                  {section.title}
                </p>
                <div className="mt-4 space-y-3 text-sm leading-7 text-[var(--brand-slate)]">
                  {section.body.map((paragraph) => (
                    <p key={paragraph}>{paragraph}</p>
                  ))}
                </div>
              </Surface>
            ))}
          </div>
        </section>

        <section className="mx-auto max-w-[80rem] px-4 py-8 sm:px-6 lg:px-8 lg:py-12">
          <div className="grid gap-5 lg:grid-cols-3">
            <Surface tone="default" padding="md">
              <div className="flex items-center gap-3">
                <ShieldCheck className="h-5 w-5 text-[var(--brand-teal)]" />
                <h2 className="text-lg font-semibold text-[var(--brand-navy)]">Approval gates</h2>
              </div>
              <p className="mt-3 text-sm leading-7 text-[var(--brand-slate)]">
                Deposits, credit, identity release, title steps, and signatures remain buyer-controlled.
              </p>
            </Surface>
            <Surface tone="default" padding="md">
              <div className="flex items-center gap-3">
                <Mail className="h-5 w-5 text-[var(--brand-teal)]" />
                <h2 className="text-lg font-semibold text-[var(--brand-navy)]">Support and legal path</h2>
              </div>
              <p className="mt-3 text-sm leading-7 text-[var(--brand-slate)]">
                Questions about quote cleanup, privacy, or negotiation boundaries can be sent to quotes@otdzen.com.
              </p>
              <div className="mt-4 flex flex-wrap gap-3 text-sm font-semibold text-[var(--brand-teal)]">
                <Link href="/privacy-policy" className="transition hover:text-[var(--brand-navy)]">
                  Privacy Policy
                </Link>
                <Link href="/terms-and-conditions" className="transition hover:text-[var(--brand-navy)]">
                  Terms and Conditions
                </Link>
              </div>
            </Surface>
            <Surface tone="default" padding="md">
              <div className="flex items-center gap-3">
                <Trash2 className="h-5 w-5 text-[var(--brand-teal)]" />
                <h2 className="text-lg font-semibold text-[var(--brand-navy)]">Request hygiene</h2>
              </div>
              <p className="mt-3 text-sm leading-7 text-[var(--brand-slate)]">
                Buyers can archive stale requests so the active workspace reflects only live deal work.
              </p>
            </Surface>
          </div>
        </section>
      </main>

      <MarketingFooter />
    </div>
  );
}
