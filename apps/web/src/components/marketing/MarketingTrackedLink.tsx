"use client";

import type { ReactNode } from "react";
import Link from "next/link";
import { buttonClassName, cn } from "@otdzen/ui";
import {
  type GrowthEventName,
  type GrowthEventProperties,
  trackGrowthEvent,
} from "@/lib/growth-events";

type MarketingTrackedLinkProps = {
  href: string;
  children: ReactNode;
  eventName: GrowthEventName;
  eventProperties?: GrowthEventProperties;
  className?: string;
  tone?: "primary" | "secondary" | "ghost";
  size?: "sm" | "md" | "lg";
  fullWidth?: boolean;
  ariaLabel?: string;
};

export function MarketingTrackedLink({
  href,
  children,
  eventName,
  eventProperties,
  className,
  tone = "primary",
  size = "md",
  fullWidth = false,
  ariaLabel,
}: MarketingTrackedLinkProps) {
  return (
    <Link
      href={href}
      aria-label={ariaLabel}
      className={cn(buttonClassName({ tone, size, fullWidth }), className)}
      onClick={() => trackGrowthEvent(eventName, eventProperties)}
    >
      {children}
    </Link>
  );
}
