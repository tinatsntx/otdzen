export type FinanceMode = "cash" | "finance" | "lease";

export interface DashboardStats {
  active_requests: number;
  pending_approvals: number;
  quotes_received: number;
  last_activity: string;
}

export interface VehicleRequestSummary {
  id: number;
  buyer_id: number;
  make: string;
  model: string;
  trim: string;
  year_range: string | null;
  drivetrain: string | null;
  target_otd: number;
  msrp_cap: number;
  finance_mode: FinanceMode;
  radius_miles: number;
  status: string;
  dealers_contacted: number;
  best_otd: number | null;
}

export interface ApprovalRecord {
  id: number;
  gate_type: string;
  summary: string;
  status: string;
}

export interface DealerRecord {
  id: number;
  group_name: string;
  rooftop_name: string;
  state: string;
  city: string;
  franchise_brand: string;
  primary_domain: string;
  contact_name: string | null;
  contact_email: string | null;
  response_score: number;
  active: boolean;
}

export interface MessageRecord {
  id: number;
  direction: "outbound" | "inbound";
  subject: string;
  body_text: string;
  sent_at: string | null;
}

export interface QuoteRecord {
  id: number;
  vehicle_price: number | null;
  dealer_addons_total: number;
  doc_fee: number;
  tax: number;
  registration: number;
  other_fees_total: number;
  out_the_door_total: number;
  parse_confidence: number;
  status: string;
  source_message_id: number | null;
  source_artifact_id: string | null;
  has_suspicious_fees: boolean;
  fees: QuoteFeeRecord[];
}

export interface ConversationRecord {
  id: number;
  state: string;
  channel: string;
  dealer: DealerRecord | null;
  messages: MessageRecord[];
  quotes: QuoteRecord[];
}

export interface QuoteFeeRecord {
  id: number;
  type: string;
  label: string;
  amount: number;
  is_mandatory: boolean;
  is_suspicious: boolean;
}

export interface ArtifactRecord {
  id: string;
  vehicle_request_id: number | null;
  conversation_id: number | null;
  filename: string;
  content_type: string;
  size_bytes: number;
  sha256: string;
  extracted_text: string | null;
  uploaded_by_email: string | null;
  created_at: string | null;
  quote_ids: number[];
}

export interface CompareBoardRow {
  conversation_id: number;
  request_id: number;
  request_label: string;
  dealer_name: string;
  vehicle_price: number | null;
  dealer_addons_total: number;
  doc_fee: number;
  tax_and_registration: number;
  clean_otd: number;
  parse_confidence: number;
  quote_status: string;
  conversation_state: string;
  has_suspicious_fees: boolean;
}

export interface AuditEventRecord {
  id: number;
  actor_type: string;
  actor_id: string | null;
  actor_label: string;
  event_type: string;
  entity_type: string;
  entity_id: string;
  payload_json: Record<string, unknown>;
  created_at: string | null;
}

export interface OperatorUserRecord {
  id: number;
  email: string;
  name: string;
  role: string;
  active: boolean;
  created_at: string | null;
  updated_at: string | null;
  last_login_at: string | null;
}
