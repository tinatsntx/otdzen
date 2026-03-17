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
  purchase_state: string | null;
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
  status_note?: string | null;
  dealers_contacted: number;
  best_otd: number | null;
  best_clean_otd: number | null;
  auto_sent_threads?: number;
}

export interface ApprovalRecord {
  id: number;
  gate_type: string;
  summary: string;
  status: string;
  conversation_id?: number | null;
  message_id?: number | null;
  metadata_json?: Record<string, unknown>;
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
  channel: string;
  subject: string;
  body_text: string;
  from_address: string | null;
  to_address: string | null;
  sent_at: string | null;
  received_at: string | null;
  policy_status: string | null;
}

export interface QuoteRecord {
  id: number;
  vehicle_price: number | null;
  dealer_discount: number;
  manufacturer_incentives: number;
  dealer_addons_total: number;
  doc_fee: number;
  tax: number;
  registration: number;
  other_fees_total: number;
  out_the_door_total: number;
  clean_out_the_door_total: number;
  parse_confidence: number;
  status: string;
  source_message_id: number | null;
  source_artifact_id: string | null;
  has_suspicious_fees: boolean;
  suspicious_fees_total: number;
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
  quote_id: number;
  request_id: number;
  request_label: string;
  dealer_name: string;
  dealer_email: string | null;
  quoted_otd: number;
  clean_otd: number;
  suspicious_fees_total: number;
  discount_total: number;
  delta_to_target: number;
  delta_to_best: number;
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

export interface BuyerProfile {
  id: number;
  email: string;
  legal_name: string;
  home_state: string | null;
  phone?: string | null;
  created_at?: string | null;
  last_login_at?: string | null;
}

export interface VehicleCatalogOptionsResponse {
  options: string[];
  source: string;
  allow_custom: boolean;
}

export interface VehiclePricingSourceRecord {
  title: string;
  url: string;
}

export interface VehiclePricingGuidanceResponse {
  resolved_trim: string | null;
  suggested_msrp_cap: number | null;
  suggested_target_otd: number | null;
  confidence: string;
  source: string;
  rationale: string[];
  sources: VehiclePricingSourceRecord[];
  researched_at: string | null;
}

export interface StrategyResponse {
  vehicle_request_id: number;
  benchmark_snapshot: {
    id: number;
    vehicle_request_id: number;
    sample_size: number;
    best_clean_otd: number;
    median_clean_otd: number;
    target_low_otd: number;
    target_high_otd: number;
    strong_deal_threshold: number;
    walk_away_threshold: number;
    recommended_next_counter: number;
    summary_json: Record<string, unknown>;
    created_at: string | null;
  };
  target_otd_low: number;
  target_otd_high: number;
  strong_deal_threshold: number;
  walk_away_threshold: number;
  recommended_next_counter: number;
  current_best_clean_otd: number | null;
  explanation: string[];
}
