import Link from "next/link";
import type { ReactNode } from "react";
import { MarketingFooter } from "@/components/MarketingFooter";
import { MarketingHeader } from "@/components/MarketingHeader";
import { Surface } from "@otdzen/ui";
import type { LegalPageContent } from "@/lib/legal-pages";

function isSectionHeading(line: string): boolean {
  return /^\d+\.\s/.test(line);
}

function isSubheading(line: string): boolean {
  return /^[A-Z]\.\s/.test(line) || /^(Refund Policy|Public SMS opt-in flow)$/.test(line);
}

function renderInlineLinks(text: string) {
  const pieces = text.split(
    /(https:\/\/otdzen\.app\/privacy-policy|https:\/\/otdzen\.app\/terms-and-conditions|https:\/\/otdzen\.app|quotes@otdzen\.com|Privacy Policy|Terms and Conditions|Terms)/g,
  );
  return pieces.map((piece, index) => {
    if (piece === "https://otdzen.app/privacy-policy") {
      return (
        <Link key={`${piece}-${index}`} href="/privacy-policy" className="font-medium text-[var(--brand-teal)]">
          {piece}
        </Link>
      );
    }
    if (piece === "https://otdzen.app/terms-and-conditions") {
      return (
        <Link
          key={`${piece}-${index}`}
          href="/terms-and-conditions"
          className="font-medium text-[var(--brand-teal)]"
        >
          {piece}
        </Link>
      );
    }
    if (piece === "https://otdzen.app") {
      return (
        <a key={`${piece}-${index}`} href="https://otdzen.app" className="font-medium text-[var(--brand-teal)]">
          {piece}
        </a>
      );
    }
    if (piece === "quotes@otdzen.com") {
      return (
        <a key={`${piece}-${index}`} href="mailto:quotes@otdzen.com" className="font-medium text-[var(--brand-teal)]">
          {piece}
        </a>
      );
    }
    if (piece === "Privacy Policy") {
      return (
        <Link key={`${piece}-${index}`} href="/privacy-policy" className="font-medium text-[var(--brand-teal)]">
          {piece}
        </Link>
      );
    }
    if (piece === "Terms and Conditions") {
      return (
        <Link
          key={`${piece}-${index}`}
          href="/terms-and-conditions"
          className="font-medium text-[var(--brand-teal)]"
        >
          {piece}
        </Link>
      );
    }
    if (piece === "Terms") {
      return (
        <Link
          key={`${piece}-${index}`}
          href="/terms-and-conditions"
          className="font-medium text-[var(--brand-teal)]"
        >
          {piece}
        </Link>
      );
    }
    return piece;
  });
}

export function LegalDocument({ document }: { document: LegalPageContent }) {
  const bodyLines = document.markdown
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);

  const renderedBlocks: ReactNode[] = [];
  let bulletBuffer: string[] = [];

  function flushBullets() {
    if (bulletBuffer.length === 0) {
      return;
    }
    const bullets = bulletBuffer;
    bulletBuffer = [];
    renderedBlocks.push(
      <ul key={`bullets-${renderedBlocks.length}`} className="my-5 list-disc space-y-2 pl-6">
        {bullets.map((item, index) => (
          <li key={`${index}-${item}`}>{renderInlineLinks(item)}</li>
        ))}
      </ul>,
    );
  }

  for (const rawLine of bodyLines) {
    if (rawLine === document.title || rawLine === `Effective Date: ${document.effectiveDate}`) {
      continue;
    }

    if (rawLine.startsWith("- ")) {
      bulletBuffer.push(rawLine.slice(2));
      continue;
    }

    flushBullets();

    if (isSectionHeading(rawLine)) {
      renderedBlocks.push(
        <h2 key={`heading-${renderedBlocks.length}`} className="mt-10 text-2xl font-semibold text-[var(--brand-navy)]">
          {rawLine}
        </h2>,
      );
      continue;
    }

    if (isSubheading(rawLine)) {
      renderedBlocks.push(
        <h3 key={`subheading-${renderedBlocks.length}`} className="mt-7 text-lg font-semibold text-[var(--brand-navy)]">
          {rawLine}
        </h3>,
      );
      continue;
    }

    renderedBlocks.push(
      <p key={`paragraph-${renderedBlocks.length}`} className="text-base leading-8 text-[var(--brand-slate)]">
        {renderInlineLinks(rawLine)}
      </p>,
    );
  }

  flushBullets();

  return (
    <div className="min-h-screen pb-16">
      <MarketingHeader activeSection="home" />
      <main className="mx-auto max-w-[76rem] px-4 py-12 sm:px-6 lg:px-8 lg:py-16">
        <section className="rounded-[2.5rem] bg-[linear-gradient(135deg,rgba(18,181,203,0.14),rgba(255,255,255,0.92)_42%,rgba(15,23,42,0.08))] p-6 shadow-[0_24px_80px_rgba(15,23,42,0.08)] sm:p-10 lg:p-12">
          <p className="text-xs font-semibold uppercase tracking-[0.28em] text-[var(--brand-teal)]">Legal</p>
          <h1 className="mt-4 max-w-4xl text-4xl font-semibold tracking-[-0.04em] text-[var(--brand-navy)] sm:text-5xl">
            {document.title}
          </h1>
          <p className="mt-5 max-w-3xl text-lg leading-8 text-[var(--brand-slate)]">{document.description}</p>
          <p className="mt-6 text-sm font-semibold uppercase tracking-[0.18em] text-[var(--brand-slate)]">
            Effective Date: {document.effectiveDate}
          </p>
        </section>

        <Surface tone="default" padding="lg" className="mt-8">
          <article className="prose-otdzen max-w-none space-y-4">{renderedBlocks}</article>
        </Surface>
      </main>
      <MarketingFooter />
    </div>
  );
}
