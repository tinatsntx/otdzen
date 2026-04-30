import Link from "next/link";
import BrandMark from "@/components/BrandMark";
import { cn } from "@/lib/utils";
import { ButtonLink } from "@otdzen/ui";

const marketingLinks = [
  { href: "/#product", label: "Product", match: "home" },
  { href: "/#how-it-works", label: "How it works", match: "home" },
  { href: "/#pricing", label: "Pricing", match: "home" },
  { href: "/trust", label: "Trust Center", match: "home" },
  { href: "/articles", label: "Articles", match: "articles" },
] as const;

export function MarketingHeader({
  activeSection = "home",
}: {
  activeSection?: "home" | "articles";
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
            className="inline-flex min-h-10 items-center justify-center rounded-full border border-[var(--border-soft)] bg-white px-4 text-sm font-semibold text-[var(--brand-navy)] shadow-[0_8px_20px_rgba(15,23,42,0.05)] transition hover:bg-[var(--surface-muted)]"
          >
            Sign in
          </Link>
          <details className="relative">
            <summary className="inline-flex min-h-10 cursor-pointer list-none items-center justify-center rounded-full bg-[var(--brand-teal)] px-4 text-sm font-semibold text-white shadow-[0_12px_28px_rgba(18,181,203,0.16)] marker:hidden">
              Menu
            </summary>
            <div className="absolute right-0 top-12 z-50 w-64 rounded-[1.35rem] border border-[var(--border-soft)] bg-white p-2 shadow-[0_18px_45px_rgba(15,23,42,0.14)]">
              {marketingLinks.map((item) => (
                <Link
                  key={item.href}
                  href={item.href}
                  className={cn(
                    "block rounded-2xl px-4 py-3 text-sm font-medium transition hover:bg-[var(--surface-muted)] hover:text-[var(--brand-navy)]",
                    activeSection === item.match ? "text-[var(--brand-navy)]" : "text-[var(--brand-slate)]",
                  )}
                >
                  {item.label}
                </Link>
              ))}
              <div className="my-2 h-px bg-[var(--border-soft)]" />
              <Link
                href="/audit"
                className="block rounded-2xl px-4 py-3 text-sm font-semibold text-[var(--brand-navy)] transition hover:bg-[var(--surface-muted)]"
              >
                Upload my quote
              </Link>
              <Link
                href="/auth?mode=create&next=/app/requests/new"
                className="block rounded-2xl px-4 py-3 text-sm font-semibold text-[var(--brand-teal)] transition hover:bg-[var(--surface-muted)]"
              >
                Create account
              </Link>
            </div>
          </details>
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
