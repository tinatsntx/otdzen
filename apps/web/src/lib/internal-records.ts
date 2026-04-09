import type { BuyerProfile, DealerRecord, VehicleRequestSummary } from "@/lib/types";

type DealerLike = Pick<DealerRecord, "rooftop_name" | "group_name" | "primary_domain" | "contact_email">;
type BuyerLike = Pick<BuyerProfile, "email" | "legal_name">;
type RequestLike = Pick<VehicleRequestSummary, "make" | "model" | "trim" | "internal_record">;

export function isInternalDealerRecord(record: DealerLike): boolean {
  const haystack = [record.rooftop_name, record.group_name, record.primary_domain, record.contact_email ?? ""]
    .join(" ")
    .toLowerCase();

  return (
    haystack.includes("otdzen") ||
    haystack.includes("synthetic") ||
    haystack.includes("codex verification") ||
    haystack.includes(".invalid") ||
    containsTestMarker(haystack)
  );
}

export function isInternalBuyerRecord(record: BuyerLike): boolean {
  const email = (record.email ?? "").trim().toLowerCase();
  const legalName = (record.legal_name ?? "").trim().toLowerCase();

  return (
    email.endsWith("@mock.com") ||
    email.includes("codex-check") ||
    email.includes("demo") ||
    legalName.includes("demo buyer") ||
    legalName.includes("codex verification") ||
    legalName.includes("synthetic")
  );
}

export function isInternalRequestRecord(record: RequestLike): boolean {
  if (record.internal_record) {
    return true;
  }
  const haystack = [record.make, record.model, record.trim].join(" ").toLowerCase();
  return haystack.includes("codex verification") || haystack.includes("synthetic");
}

function containsTestMarker(value: string) {
  const padded = ` ${value} `;
  return padded.includes(" test ") || padded.includes(" demo ") || padded.includes(" mock ");
}
