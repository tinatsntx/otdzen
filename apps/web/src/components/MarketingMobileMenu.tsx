"use client";

import { useRef } from "react";
import Link from "next/link";
import { marketingLinks, type MarketingSection } from "@/components/marketing-links";
import { cn } from "@/lib/utils";

export function MarketingMobileMenu({
  activeSection,
}: {
  activeSection: MarketingSection;
}) {
  const menuRef = useRef<HTMLDetailsElement>(null);
  const closeMenu = () => {
    if (menuRef.current) {
      menuRef.current.open = false;
    }
  };

  return (
    <details ref={menuRef} className="relative">
      <summary className="inline-flex min-h-10 cursor-pointer list-none items-center justify-center rounded-full bg-[var(--brand-teal)] px-4 text-sm font-semibold text-white shadow-[0_12px_28px_rgba(18,181,203,0.16)] marker:hidden">
        Menu
      </summary>
      <div className="absolute right-0 top-12 z-50 w-64 rounded-[1.35rem] border border-[var(--border-soft)] bg-white p-2 shadow-[0_18px_45px_rgba(15,23,42,0.14)]">
        {marketingLinks.map((item) => (
          <Link
            key={item.href}
            href={item.href}
            onClick={closeMenu}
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
          onClick={closeMenu}
          className="block rounded-2xl px-4 py-3 text-sm font-semibold text-[var(--brand-navy)] transition hover:bg-[var(--surface-muted)]"
        >
          Upload my quote
        </Link>
        <Link
          href="/auth?mode=create&next=/app/requests/new"
          onClick={closeMenu}
          className="block rounded-2xl px-4 py-3 text-sm font-semibold text-[var(--brand-teal)] transition hover:bg-[var(--surface-muted)]"
        >
          Create account
        </Link>
      </div>
    </details>
  );
}
