import type { AuditEventRecord } from "@/lib/types";

const LOW_SIGNAL_EVENT_TYPES = new Set([
  "messaging.imap_poll",
  "messaging.outbound_retry",
  "policy.checked",
]);

export function isLowSignalAuditEvent(eventType: string): boolean {
  return LOW_SIGNAL_EVENT_TYPES.has((eventType || "").trim().toLowerCase());
}

export function formatAuditEventLabel(value: string): string {
  return value.replace(/\./g, " | ").replace(/_/g, " ");
}

export function summarizeAuditEvent(event: Pick<AuditEventRecord, "event_type" | "payload_json">): string | null {
  const payload = event.payload_json ?? {};

  switch (event.event_type) {
    case "message.sent": {
      const provider = formatToken(firstString(payload.provider));
      const target = firstString(payload.to_address, payload.contact_target);
      const channel = formatToken(firstString(payload.channel));
      if (target && provider) {
        return `Sent ${channel || "outreach"} through ${provider} to ${target}.`;
      }
      if (target) {
        return `Sent outreach to ${target}.`;
      }
      break;
    }
    case "dealer_sourcing.dealer_bootstrapped": {
      const dealerName = firstString(payload.dealer_name) ?? "dealer";
      const channel = formatToken(firstString(payload.channel)) || "outreach";
      const target = firstString(payload.contact_target);
      return target
        ? `Started ${channel} outreach for ${dealerName} using ${target}.`
        : `Started ${channel} outreach for ${dealerName}.`;
    }
    case "dealer_sourcing.contact_discovery_queued": {
      const queuedCount = numberFromPayload(payload.queued_count);
      return queuedCount !== null
        ? `Queued website-first discovery for ${queuedCount} dealer${queuedCount === 1 ? "" : "s"}.`
        : "Queued website-first discovery for additional dealers.";
    }
    case "contact_discovery.started": {
      const dealerName = firstString(payload.dealer_name) ?? "dealer";
      const entryUrl = firstString(payload.entry_url);
      return entryUrl ? `Started website discovery for ${dealerName} at ${entryUrl}.` : `Started website discovery for ${dealerName}.`;
    }
    case "contact_discovery.completed": {
      const status = formatToken(firstString(payload.status, payload.bootstrap_status));
      const dealerName = firstString(payload.dealer_name) ?? "dealer";
      return status ? `Completed website discovery for ${dealerName} with status ${status}.` : `Completed website discovery for ${dealerName}.`;
    }
    case "approval_gate.created": {
      const gateType = formatToken(firstString(payload.gate_type));
      return gateType ? `Approval gate opened for ${gateType}.` : "Approval gate opened.";
    }
    case "benchmark_snapshot.generated": {
      const sampleSize = numberFromPayload(payload.sample_size);
      return sampleSize !== null
        ? `Updated deterministic strategy from ${sampleSize} live quote${sampleSize === 1 ? "" : "s"}.`
        : "Updated the deterministic pricing strategy.";
    }
    case "dealer.created": {
      const rooftop = firstString(payload.rooftop_name) ?? "dealer";
      const contactEmail = firstString(payload.contact_email);
      return contactEmail ? `Added ${rooftop} with fallback email ${contactEmail}.` : `Added ${rooftop} to the dealer registry.`;
    }
    case "dealer.status_updated": {
      const active = booleanFromPayload(payload.active);
      return active === null ? "Dealer registry status changed." : `Dealer registry status changed to ${active ? "active" : "paused"}.`;
    }
    default:
      break;
  }

  if (typeof payload.message === "string" && payload.message.trim()) {
    return payload.message.trim();
  }
  if (typeof payload.reason === "string" && payload.reason.trim()) {
    return payload.reason.trim();
  }
  if (typeof payload.failure_reason === "string" && payload.failure_reason.trim()) {
    return payload.failure_reason.trim();
  }

  const sentCount = numberFromPayload(payload.sent_count);
  if (sentCount !== null) {
    return `Processed ${sentCount} outbound message${sentCount === 1 ? "" : "s"}.`;
  }

  return null;
}

export function buildAuditKeyFacts(event: Pick<AuditEventRecord, "payload_json">): string[] {
  const payload = event.payload_json ?? {};
  const facts: string[] = [];

  pushFact(facts, "Dealer", firstString(payload.dealer_name));
  pushFact(facts, "Target", firstString(payload.to_address, payload.contact_target));
  pushFact(facts, "Channel", formatToken(firstString(payload.channel)));
  pushFact(facts, "Provider", formatToken(firstString(payload.provider)));
  pushFact(facts, "Queued", formatCount(numberFromPayload(payload.queued_count)));
  pushFact(facts, "Sent", formatCount(numberFromPayload(payload.sent_count)));
  pushFact(facts, "Sample", formatCount(numberFromPayload(payload.sample_size), "live quote"));
  pushFact(facts, "Status", formatToken(firstString(payload.status, payload.bootstrap_status)));

  return facts;
}

function pushFact(target: string[], label: string, value: string | null) {
  if (!value) {
    return;
  }
  target.push(`${label}: ${value}`);
}

function firstString(...values: unknown[]): string | null {
  for (const value of values) {
    if (typeof value === "string" && value.trim()) {
      return value.trim();
    }
  }
  return null;
}

function numberFromPayload(value: unknown): number | null {
  if (typeof value === "number" && Number.isFinite(value)) {
    return value;
  }
  if (typeof value === "string" && value.trim()) {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : null;
  }
  return null;
}

function booleanFromPayload(value: unknown): boolean | null {
  if (typeof value === "boolean") {
    return value;
  }
  if (typeof value === "string") {
    const normalized = value.trim().toLowerCase();
    if (normalized === "true") {
      return true;
    }
    if (normalized === "false") {
      return false;
    }
  }
  return null;
}

function formatCount(value: number | null, unit = "dealer"): string | null {
  if (value === null) {
    return null;
  }
  const whole = Math.round(value);
  return `${whole} ${unit}${whole === 1 ? "" : "s"}`;
}

function formatToken(value: string | null): string | null {
  if (!value) {
    return null;
  }
  return value.replace(/_/g, " ");
}
