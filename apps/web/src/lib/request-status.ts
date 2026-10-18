import type { VehicleRequestSummary } from "@/lib/types";

const STATUS_LABELS: Record<string, string> = {
  sourcing_candidates: "Finding dealer contacts",
  needs_dealer_coverage: "Need dealer coverage",
  conversations_bootstrapped: "Dealer threads started",
  awaiting_dealer_quotes: "Waiting for dealer quotes",
  quote_parsed: "Quote parsed",
  quote_verified_or_low_confidence: "Quote reviewed",
  counter_recommended: "Counter ready",
  counter_sent: "Counter sent",
  awaiting_dealer_response: "Waiting on dealer reply",
  leaderboard_updated: "Leaderboard updated",
  buyer_approval_needed: "Buyer approval needed",
  close_ready: "Ready to close",
  completed: "Completed",
  abandoned: "Closed",
};

export function formatRequestStatusLabel(status: string): string {
  return STATUS_LABELS[status] ?? status.replace(/_/g, " ");
}

export function formatVehicleRequestLabel(request: VehicleRequestSummary): string {
  const trim = formatTrimLabel(request.model, request.trim);
  return [request.year_range ?? "New", request.make, request.model, trim].filter(Boolean).join(" ");
}

function formatTrimLabel(model: string, trim: string): string {
  const normalizedTrim = trim.trim();
  if (!normalizedTrim) {
    return "";
  }
  const normalizedModel = model.trim();
  if (normalizedModel && normalizedTrim.toLowerCase().startsWith(`${normalizedModel.toLowerCase()} `)) {
    return normalizedTrim.slice(normalizedModel.length).trim();
  }
  return normalizedTrim;
}

export function formatRequestSearchArea(
  request: Pick<VehicleRequestSummary, "purchase_state" | "search_city" | "radius_miles">,
): string | null {
  if (!request.purchase_state) {
    return null;
  }
  if (request.search_city) {
    return `Coverage: ${request.search_city} area in ${request.purchase_state}, with up to ${request.radius_miles} miles of city-centered expansion when supported`;
  }
  return `Coverage: ${request.purchase_state} statewide, with up to ${request.radius_miles} miles of expansion if needed`;
}
