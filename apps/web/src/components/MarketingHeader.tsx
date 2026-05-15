import Link from "next/link";
import BrandMark from "@/components/BrandMark";
import { MarketingMobileMenu } from "@/components/MarketingMobileMenu";
import { marketingLinks, type MarketingSection } from "@/components/marketing-links";
import { cn } from "@/lib/utils";
import { ButtonLink } from "@otdzen/ui";

export function MarketingHeader({
  activeSection = "home",
}: {
  activeSection?: MarketingSection;
}) {
  return (
    <header className="sticky top-0 z-40 border-b border-[var(--border-soft)] bg-[rgba(249,252,252,0.88)] backdrop-blur-xl">
      <div className="mx-auto flex max-w-[80rem] items-center justify-between px-4 py-4 sm:px-6 lg:px-8">
        <Link href="/" className="flex items-center gap-3">
          <BrandMark className="h-11 w-11" />
          <div>
            <p className="text-lg font-semibold tracking-tight text-[var(--brand-navy)]">
              OTD<span className="text-[var(--brand-teal)]">ZEN</span>
            </p>
            <p className="text-xs uppercase tracking-[0.18em] text-[var(--brand-slate)]">
              Buyer-side AI negotiation
            </p>
          </div>
        </Link>

        <div className="flex items-center gap-2 lg:hidden">
          <Link
            href="/auth?next=/app"
            className="inline-flex min-h-10 shrink-0 items-center justify-center whitespace-nowrap rounded-full border border-[var(--border-soft)] bg-white px-4 text-sm font-semibold text-[var(--brand-navy)] shadow-[0_8px_20px_rgba(15,23,42,0.05)] transition hover:bg-[var(--surface-muted)]"
          >
            Sign in
          </Link>
          <MarketingMobileMenu activeSection={activeSection} />
        </div>

        <nav className="hidden items-center gap-6 lg:flex">
          {marketingLinks.map((item) => {
            const isActive = activeSection === item.match;

            return (
              <Link
                key={item.href}
                href={item.href}
                className={cn(
                  "text-sm font-medium transition hover:text-[var(--brand-navy)]",
                  isActive ? "text-[var(--brand-navy)]" : "text-[var(--brand-slate)]",
                )}
              >
                {item.label}
              </Link>
            );
          })}
          <Link
            href="/auth?next=/app"
            className="text-sm font-medium text-[var(--brand-slate)] transition hover:text-[var(--brand-navy)]"
          >
            Sign in
          </Link>
          <ButtonLink href="/audit" size="sm">
            Upload my quote
          </ButtonLink>
        </nav>
      </div>
    </header>
  );
}
