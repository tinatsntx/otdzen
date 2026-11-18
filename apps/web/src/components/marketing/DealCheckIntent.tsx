"use client";

import type { MouseEvent, ReactNode } from "react";
import { sendDealCheckIntent, type DealCheckIntentSection } from "@/lib/marketing/deal-check-intent";

export function DealCheckIntent({
  sourceSection,
  children,
}: {
  sourceSection: DealCheckIntentSection;
  children: ReactNode;
}) {
  function captureIntent(event: MouseEvent<HTMLDivElement>) {
    if (!(event.target instanceof Element)) return;
    const button = event.target.closest("button");
    if (!button || button.disabled || !event.currentTarget.contains(button)) return;
    sendDealCheckIntent(sourceSection);
  }

  return (
    <div data-deal-check-intent={sourceSection} onClickCapture={captureIntent}>
      {children}
    </div>
  );
}
