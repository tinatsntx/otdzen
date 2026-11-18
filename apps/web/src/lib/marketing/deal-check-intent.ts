import { getFunnelTrafficProperties } from "../growth-events";

export type DealCheckIntentSection =
  | "home_hero"
  | "home_pricing_card"
  | "home_deal_check_details"
  | "audit_deal_check_details";

// This runs in click capture before the checkout button's handler. It never
// waits for analytics, and any failure must leave the checkout action alone.
export function sendDealCheckIntent(sourceSection: DealCheckIntentSection): void {
  try {
    const body = JSON.stringify({
      source_section: sourceSection,
      ...getFunnelTrafficProperties(new URLSearchParams(window.location.search)),
    });
    const intentPath = "/api/public/deal-check-intent";
    try {
      if (typeof navigator.sendBeacon === "function" &&
          navigator.sendBeacon(intentPath, new Blob([body], { type: "application/json" }))) {
        return;
      }
    } catch {
      // Unavailable or refused beacon: fall through to the keepalive transport.
    }
    void fetch(intentPath, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body,
      credentials: "omit",
      referrerPolicy: "no-referrer",
      keepalive: true,
    }).catch(() => {});
  } catch {
    // A synchronous analytics error must never block the click.
  }
}
