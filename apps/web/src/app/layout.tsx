import type { Metadata } from "next";
import Link from "next/link";
import { Manrope, Outfit } from "next/font/google";
import "./globals.css";
import BrandMark from "@/components/BrandMark";

const manrope = Manrope({ subsets: ["latin"], variable: "--font-manrope" });
const outfit = Outfit({ subsets: ["latin"], variable: "--font-outfit" });

export const metadata: Metadata = {
  title: "OTDZEN | AI Negotiation For New Car Buyers",
  description: "Buyer-side AI negotiation for new vehicle purchases, with clean OTD comparison and approval guardrails.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className={`${manrope.variable} ${outfit.variable} font-sans min-h-screen flex flex-col`}>
        <div className="pointer-events-none absolute inset-x-0 top-0 h-[26rem] bg-[radial-gradient(circle_at_top,_rgba(18,181,203,0.28),_transparent_55%)]" />
        <nav className="sticky top-0 z-50 border-b border-white/10 bg-[rgba(7,20,42,0.82)] backdrop-blur-xl">
          <div className="mx-auto flex max-w-7xl flex-col gap-3 px-4 py-3 sm:px-6 lg:px-8 md:h-18 md:flex-row md:items-center md:justify-between md:py-0">
            <Link href="/" className="flex items-center gap-3">
              <BrandMark />
              <div>
                <p className="font-outfit text-xl font-semibold tracking-tight text-white">
                  OTD<span className="text-[var(--brand-teal)]">ZEN</span>
                </p>
                <p className="hidden text-[0.68rem] uppercase tracking-[0.22em] text-slate-400 sm:block">
                  Autonomous car buyer negotiation
                </p>
              </div>
            </Link>

            <div className="flex items-center gap-2 overflow-x-auto pb-1 no-scrollbar md:hidden">
              <Link
                href="/#workflow"
                className="shrink-0 rounded-full border border-white/10 px-4 py-2 text-sm font-medium text-white transition hover:border-[var(--brand-teal)]/45 hover:bg-white/5"
              >
                Workflow
              </Link>
              <Link
                href="/auth?next=/app"
                className="shrink-0 rounded-full border border-white/10 px-4 py-2 text-sm font-medium text-slate-300 transition hover:border-white/20 hover:text-white"
              >
                Buyer Access
              </Link>
              <Link
                href="/auth?next=/app/requests/new"
                className="shrink-0 rounded-full border border-[var(--brand-teal)]/35 bg-[var(--brand-teal)]/12 px-4 py-2 text-sm font-medium text-white transition hover:bg-[var(--brand-teal)]/18"
              >
                Open Deal Rescue
              </Link>
            </div>

            <div className="hidden items-center gap-2 md:flex">
              <Link
                href="/#workflow"
                className="rounded-full border border-white/10 px-4 py-2 text-sm font-medium text-white transition hover:border-[var(--brand-teal)]/45 hover:bg-white/5"
              >
                Workflow
              </Link>
              <Link
                href="/#boundary"
                className="rounded-full border border-white/10 px-4 py-2 text-sm font-medium text-slate-300 transition hover:border-white/20 hover:text-white"
              >
                Guardrails
              </Link>
              <Link
                href="/auth?next=/app"
                className="rounded-full border border-white/10 px-4 py-2 text-sm font-medium text-slate-300 transition hover:border-white/20 hover:text-white"
              >
                Buyer Access
              </Link>
              <Link
                href="/auth?next=/app/requests/new"
                className="rounded-full border border-[var(--brand-teal)]/35 bg-[var(--brand-teal)]/12 px-4 py-2 text-sm font-medium text-white transition hover:bg-[var(--brand-teal)]/18"
              >
                Open Deal Rescue
              </Link>
            </div>
          </div>
        </nav>

        <main className="relative z-10 mx-auto flex-1 w-full max-w-7xl px-3 py-4 sm:p-6 lg:p-8">
          {children}
        </main>
      </body>
    </html>
  );
}
