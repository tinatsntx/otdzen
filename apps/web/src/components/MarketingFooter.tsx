import Link from "next/link";
import BrandMark from "@/components/BrandMark";

export function MarketingFooter() {
  return (
    <footer className="border-t border-[var(--border-soft)] bg-white/70">
      <div className="mx-auto flex max-w-[80rem] flex-col gap-6 px-4 py-8 text-sm text-[var(--brand-slate)] sm:px-6 lg:flex-row lg:items-center lg:justify-between lg:px-8">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
          <BrandMark
            className="h-12 w-auto"
            title="OTDZEN - See the real price. Counter with confidence."
            variant="horizontal"
          />
          <p>Upload your dealer quotes, catch added fees, and compare them on the clean out-the-door number. Then get counter suggestions you send yourself.</p>
        </div>
        <div className="flex flex-wrap gap-4">
          <Link href="/#product" className="transition hover:text-[var(--brand-navy)]">
            Product
          </Link>
          <Link href="/#pricing" className="transition hover:text-[var(--brand-navy)]">
            Pricing
          </Link>
          <Link href="/trust" className="transition hover:text-[var(--brand-navy)]">
            Trust Center
          </Link>
          <Link href="/privacy-policy" className="transition hover:text-[var(--brand-navy)]">
            Privacy
          </Link>
          <Link href="/terms-and-conditions" className="transition hover:text-[var(--brand-navy)]">
            Terms
          </Link>
          <Link href="/audit" className="transition hover:text-[var(--brand-navy)]">
            Free quote audit
          </Link>
          <Link href="/sample-teardown" className="transition hover:text-[var(--brand-navy)]">
            Sample teardown
          </Link>
          <Link href="/dealer-fee-checker" className="transition hover:text-[var(--brand-navy)]">
            Dealer fee checker
          </Link>
          <Link href="/out-the-door-price-calculator" className="transition hover:text-[var(--brand-navy)]">
            OTD calculator
          </Link>
          <Link href="/articles" className="transition hover:text-[var(--brand-navy)]">
            Articles
          </Link>
          <Link href="/auth?next=/app" className="transition hover:text-[var(--brand-navy)]">
            Buyer Access
          </Link>
          <a href="mailto:quotes@otdzen.com" className="transition hover:text-[var(--brand-navy)]">
            Contact
          </a>
        </div>
      </div>
    </footer>
  );
}
