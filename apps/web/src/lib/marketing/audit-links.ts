import type { FunnelAcquisitionSource } from "../growth-events";

type AuditLinkOptions = { medium: string; campaign: string };

// For off-site campaign use only. Internal navigation continues to link to /audit.
export function buildAuditLink(source: FunnelAcquisitionSource, { medium, campaign }: AuditLinkOptions): string {
  const url = new URL("/audit", "https://otdzen.app");
  if (source !== "unattributed") url.searchParams.set("utm_source", source);
  url.searchParams.set("utm_medium", medium);
  url.searchParams.set("utm_campaign", campaign);
  return url.href;
}

const campaign = "deal_check";
export const AUDIT_LINKS = {
  x: buildAuditLink("x", { medium: "social", campaign }),
  fb: buildAuditLink("facebook", { medium: "social", campaign }),
  ig: buildAuditLink("instagram", { medium: "social", campaign }),
  // There is no separate email bucket in the existing acquisition enum.
  email: buildAuditLink("referral", { medium: "email", campaign }),
} as const;
