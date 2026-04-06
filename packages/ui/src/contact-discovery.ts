export type ContactDiscoveryStatus =
  | "running"
  | "found_email"
  | "chat_engaged"
  | "captcha_blocked"
  | "requires_login"
  | "no_widget"
  | "widget_load_timeout"
  | "no_agent_available"
  | "redirected_to_form"
  | "anti_bot_suspected"
  | "email_not_provided"
  | "phone_required"
  | "policy_blocked"
  | "error";

export interface ContactDiscoveryRunRequest {
  buyer_id?: number;
  vehicle_request_id: number;
  entry_url?: string | null;
  force_refresh?: boolean;
  auto_send_email?: boolean;
}

export interface WebchatTranscriptRecord {
  id: number;
  contact_discovery_attempt_id: number;
  conversation_role: string;
  sequence_no: number;
  message_text: string;
  message_timestamp?: string | null;
  extracted_emails_json: string[];
  raw_html_excerpt?: string | null;
  metadata_json: Record<string, unknown>;
  created_at?: string | null;
}

export interface ContactDiscoveryAttemptRecord {
  id: number;
  buyer_id: number;
  vehicle_request_id: number;
  dealer_id: number;
  discovery_channel: string;
  status: ContactDiscoveryStatus;
  entry_url?: string | null;
  final_url?: string | null;
  chat_widget_origin?: string | null;
  contact_point_id?: number | null;
  failure_reason?: string | null;
  started_at?: string | null;
  finished_at?: string | null;
  artifact_bundle_id?: string | null;
  policy_decision_id?: string | null;
  bootstrap_status?: string | null;
  bootstrap_decision_reason?: string | null;
  trust_score?: number | null;
  trust_reasons_json: string[];
  metrics_json: Record<string, unknown>;
}
