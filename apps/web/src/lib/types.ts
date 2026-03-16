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
  rooftop_name: string;
  state: string;
  city: string;
  franchise_brand: string;
  primary_domain: string;
  response_score: number;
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
  out_the_door_total: number;
  parse_confidence: number;
}

export interface ConversationRecord {
  id: number;
  state: string;
  channel: string;
  dealer: DealerRecord | null;
  messages: MessageRecord[];
  quotes: QuoteRecord[];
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
