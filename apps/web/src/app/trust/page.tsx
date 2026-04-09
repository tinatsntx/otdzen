import type { Metadata } from "next";
import { LockKeyhole, MessagesSquare, ShieldCheck, Stamp, UserRoundCheck } from "lucide-react";
import { MarketingFooter } from "@/components/MarketingFooter";
import { MarketingHeader } from "@/components/MarketingHeader";
import { SectionHeader, Surface } from "@otdzen/ui";

export const metadata: Metadata = {
  title: "Trust Center | OTDZEN",
  description:
    "Understand how OTDZEN protects buyer identity, keeps approvals explicit, and maintains an auditable dealer record.",
};

const trustCards = [
  {
    icon: LockKeyhole,
    title: "Protected contact info",
    body: "OTDZEN keeps buyer identity masked while the early quote and negotiation loop is still being cleaned up.",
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
    body: "Quotes and closing paperwork are checked for suspicious add-ons, missing lines, and drift from the written deal.",
  },
  {
    icon: UserRoundCheck,
    title: "Authorized agent disclosure",
    body: "OTDZEN identifies itself as an AI-assisted buying desk. It does not impersonate the buyer or cross approval boundaries.",
  },
];

export default function TrustCenterPage() {
  return (
    <div className="pb-16">
      <MarketingHeader activeSection="home" />

      <main>
        <section className="mx-auto max-w-[80rem] px-4 pb-12 pt-12 sm:px-6 lg:px-8 lg:pb-18 lg:pt-16">
          <SectionHeader
            eyebrow="Trust center"
            title="Buyer-side controls should be obvious before you hand over your data or your signature."
            description="OTDZEN is designed around clean OTD comparison, protected contact boundaries, and explicit approval gates at the moments that actually matter."
          />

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
          <div className="grid gap-5 lg:grid-cols-[1.05fr_0.95fr]">
            <Surface tone="default" padding="lg">
              <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
                Scope boundary
              </p>
              <div className="mt-4 space-y-3 text-sm leading-7 text-[var(--brand-slate)]">
                <p>OTDZEN can source, challenge, compare, and document dealer offers.</p>
                <p>OTDZEN does not approve money movement, credit pulls, identity release, or signatures on the buyer&apos;s behalf.</p>
                <p>When closing paperwork drifts from the written deal, the buyer workspace is supposed to stop the flow and ask for an approval review.</p>
              </div>
            </Surface>

            <Surface tone="muted" padding="lg">
              <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
                Commercial posture
              </p>
              <div className="mt-4 space-y-3 text-sm leading-7 text-[var(--brand-slate)]">
                <p>Quotes are ranked on clean OTD, not teaser selling price.</p>
                <p>Dealer-controlled add-ons and surprise paperwork terms are treated as trust issues, not harmless noise.</p>
                <p>Every important step should leave a traceable record that the buyer can review later.</p>
              </div>
            </Surface>
          </div>
        </section>
      </main>

      <MarketingFooter />
    </div>
  );
}
