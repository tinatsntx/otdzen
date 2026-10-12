export type FinanceMode = "cash" | "finance" | "lease" | "undecided";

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
  search_city?: string | null;
  registration_state?: string | null;
  make: string;
  model: string;
  trim: string;
  year_range: string | null;
  drivetrain: string | null;
  color_preferences: string[];
  option_constraints: string[];
  target_otd: number;
  msrp_cap: number;
  walk_away_otd?: number | null;
  finance_mode: FinanceMode;
  radius_miles: number;
  notes?: string | null;
  buyer_sms_phone?: string | null;
  sms_opt_in?: boolean;
  sms_opt_in_text_version?: string | null;
  sms_opt_in_timestamp?: string | null;
  sms_opt_in_source_path?: string | null;
  status: string;
  status_note?: string | null;
  dealers_contacted: number;
  best_otd: number | null;
  best_clean_otd: number | null;
  auto_sent_threads?: number;
  retry_sourcing_available?: boolean;
  internal_record?: boolean;
  created_at?: string | null;
  updated_at?: string | null;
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
  replayed_request_ids?: number[];
  bootstrapped_conversations?: number;
  sent_conversations?: number;
}

export interface VoiceCallAttemptRecord {
  id: number;
  conversation_id: number | null;
  dealer_id: number | null;
  vehicle_request_id: number | null;
  twilio_call_sid: string | null;
  parent_call_sid: string | null;
  target_phone: string;
  from_phone: string;
  direction: string;
  provider: string;
  status: string;
  call_result: string | null;
  answered_by: string | null;
  started_at: string | null;
  answered_at: string | null;
  ended_at: string | null;
  duration_seconds: number | null;
  attempt_number: number;
  purpose: string;
  transcript_text: string | null;
  transcript_preview: string | null;
  structured_result_json: Record<string, unknown>;
  summary: string | null;
  do_not_call_requested_at: string | null;
  do_not_call: boolean;
  followup_channel: string | null;
  followup_contact_name: string | null;
  followup_contact_email: string | null;
  followup_contact_phone: string | null;
  stock_number: string | null;
  vin: string | null;
  raw_event_json: Record<string, unknown>;
  created_at: string | null;
  updated_at: string | null;
}

export interface ConversationVoiceAttemptRecord {
  id: number;
  conversation_id: number | null;
  dealer_id: number | null;
  vehicle_request_id: number | null;
  status: string | null;
  call_result: string | null;
  answered_by: string | null;
  started_at: string | null;
  answered_at: string | null;
  ended_at: string | null;
  duration_seconds: number | null;
  attempt_number: number | null;
  purpose: string | null;
  summary: string | null;
  target_phone_masked: string | null;
  followup_channel: string | null;
  followup_contact_name: string | null;
  followup_contact_email: string | null;
  invalid_contact_reason: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface InventoryUnitRecord {
  id: number;
  dealer_id: number;
  year_range: string | null;
  make: string | null;
  model: string | null;
  trim: string | null;
  drivetrain: string | null;
  vin: string | null;
  stock_number: string | null;
  msrp: number | null;
  advertised_price: number | null;
  listing_url: string | null;
  availability_status: string | null;
  source: string | null;
  source_metadata: Record<string, unknown>;
  first_seen_at: string | null;
  last_seen_at: string | null;
}

export interface MarketGapSummaryRecord {
  market_comparable_set_id: number | null;
  comparable_count: number;
  dealer_count: number;
  median_advertised_price: number | null;
  target_price_gap: number | null;
  confidence_score: number;
  allowed_claim_level: string;
}

export interface InventoryCandidateRecord {
  inventory_snapshot_id: number;
  dealer: DealerRecord | null;
  vin: string | null;
  stock_number: string | null;
  year: number | null;
  make: string | null;
  model: string | null;
  trim: string | null;
  advertised_price: number | null;
  msrp: number | null;
  availability_status: string;
  freshness_hours: number;
  inventory_confidence_score: number;
  market_gap_summary: MarketGapSummaryRecord | null;
  source_badge: string;
  policy_status: string;
  can_use_for_outreach: boolean;
}

export interface OutreachHookResponse {
  conversation_id: number | null;
  message_id: number | null;
  outreach_hook_id: number;
  policy_status: string;
  subject: string;
  body_text: string;
  hook_type: string;
  claim_level: string;
  reasons: string[];
}

export interface RequestCoverageDealerRecord {
  dealer: DealerRecord;
  within_search_area: boolean;
  approximate_distance_miles: number | null;
  inventory_match_count: number;
  inventory_units: InventoryUnitRecord[];
  conversation_id: number | null;
  outreach_status: string;
  latest_sent_at: string | null;
  last_activity_at: string | null;
  quote_count: number;
  status_reason: string | null;
  contact_email_available: boolean;
  contact_discovery_attempt_count: number;
  contact_discovery_status: string | null;
  contact_discovery_attempt_id: number | null;
  contact_discovery_last_attempt_at: string | null;
  contact_discovery_failure_reason: string | null;
  contact_discovery_chat_opened: boolean;
  contact_discovery_sent_prompt_count: number;
  contact_discovery_dealer_reply_count: number;
  contact_discovery_available: boolean;
  voice_attempt_count: number;
  voice_last_attempt_at: string | null;
  voice_status: string | null;
  voice_result: string | null;
}

export interface RequestCoverageRecord {
  purchase_state: string | null;
  search_city?: string | null;
  radius_miles: number | null;
  search_expanded: boolean;
  total_matching_dealers: number;
  in_search_area_dealers: number;
  exact_inventory_dealers: number;
  dealers_contacted: number;
  eligible_email_dealers: number;
  dealers_missing_email: number;
  plan_tier: string | null;
  plan_max_dealer_outreach: number;
  remaining_outreach_slots: number;
  coverage_capped: boolean;
  contact_discovery_queued: number;
  contact_discovery_attempts_started: number;
  contact_discovery_successes: number;
  dealers: RequestCoverageDealerRecord[];
}

export interface MessageRecord {
  id: number;
  direction: "outbound" | "inbound";
  channel: string;
  provider: string | null;
  provider_message_id: string | null;
  internet_message_id: string | null;
  subject: string;
  body_text: string;
  body_html: string | null;
  from_address: string | null;
  to_address: string | null;
  delivery_status: string | null;
  parse_status: string | null;
  raw_payload_path: string | null;
  references_raw: string | null;
  sent_at: string | null;
  received_at: string | null;
  trace_id?: string | null;
  policy_decision_json?: {
    allowed?: boolean;
    requires_buyer_approval?: boolean;
    gate_type?: string | null;
    reason?: string | null;
    disclosure_required?: boolean;
    injected_disclosure?: string | null;
    blocked_terms?: string[];
    audit_payload?: Record<string, unknown>;
  };
  policy_status: string | null;
  requires_buyer_approval?: boolean;
  approval_gate_id?: number | null;
  invalid_contact_reason: string | null;
  attachments: MessageAttachmentRecord[];
  delivery_events: DeliveryEventRecord[];
  dealer_tags: DealerTagRecord[];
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
  subject_line?: string | null;
  dealer_email?: string | null;
  channel_strategy?: string | null;
  preferred_record_channel?: string | null;
  masked_number_binding_id?: number | null;
  route_strategy_id?: number | null;
  contact_target?: string | null;
  last_message_at?: string | null;
  dealer: DealerRecord | null;
  messages: MessageRecord[];
  quotes: QuoteRecord[];
  voice_attempts: ConversationVoiceAttemptRecord[];
  dealer_tags: DealerTagRecord[];
}

export interface DealerTagRecord {
  id: number;
  tag: string;
  board_square: string | null;
  email_applicability: string | null;
  category: string | null;
  confidence: number;
  auto_applied: boolean;
  evidence_ref: string | null;
  recommended_next_reply: string | null;
  internal_action: string | null;
  message_id: number | null;
  quote_id: number | null;
  created_at: string | null;
}

export interface DeliveryEventRecord {
  id: number;
  provider: string;
  event_type: string;
  provider_event_id: string | null;
  occurred_at: string | null;
  created_at: string | null;
  payload_json: Record<string, unknown>;
}

export interface MessageAttachmentRecord {
  id: number;
  artifact_id: string | null;
  filename: string;
  content_type: string;
  size_bytes: number;
  storage_path: string;
  sha256: string;
  created_at: string | null;
}

export interface QuoteFeeRecord {
  id: number;
  type: string;
  label: string;
  amount: number;
  is_mandatory: boolean;
  is_suspicious: boolean;
  notes?: string | null;
  flag_reason?: string | null;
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
  status?: string | null;
  artifact_type?: string | null;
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
  source_artifact_id: string | null;
  source_filename: string | null;
  source_content_type: string | null;
  suspicious_fee_lines: QuoteFeeRecord[];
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

export type ZenGuideContextType =
  | "dashboard"
  | "vehicle_request"
  | "upload"
  | "quote"
  | "conversation"
  | "approval_gate"
  | "leaderboard"
  | "close_readiness"
  | "support";

export interface SourceRecordRef {
  record_type: string;
  record_id: string;
  label: string;
  field?: string | null;
  metadata?: Record<string, unknown>;
}

export interface ZenGuidePolicyDecision {
  id?: number | null;
  decision: "allow" | "inject_disclosure" | "requires_buyer_approval" | "block";
  reasons: string[];
  required_approval_gate_type?: string | null;
  disclosure_required: boolean;
  disclosure_text?: string | null;
  safe_alternative?: string | null;
  approval_gate_id?: number | null;
  source_record_refs: SourceRecordRef[];
}

export interface ZenGuideRecommendation {
  id?: number | null;
  recommendation_type: string;
  title: string;
  summary: string;
  rationale?: string | null;
  severity?: "info" | "caution" | "important" | "blocked" | string;
  confidence: number;
  status: string;
  source_record_refs: SourceRecordRef[];
  created_at?: string | null;
}

export interface ZenGuideMessage {
  id?: number | null;
  role: "buyer" | "assistant" | "system" | "tool";
  content: string;
  structured_payload: Record<string, unknown>;
  source_record_refs?: SourceRecordRef[];
  model_trace_id?: string | null;
  policy_decision_id?: number | null;
  created_at?: string | null;
}

export interface ZenGuideInsightCard {
  id?: number | null;
  card_type: string;
  title: string;
  body: string;
  severity: "info" | "caution" | "important" | "blocked" | string;
  action_label?: string | null;
  action_payload?: Record<string, unknown> | null;
  status: string;
  source_record_refs: SourceRecordRef[];
  created_at?: string | null;
  updated_at?: string | null;
}

export interface ZenGuideQuoteFeeFlag {
  fee_line_id?: number | null;
  label: string;
  amount: number;
  reason: string;
  dealer_controlled: boolean;
  needs_clarification: boolean;
  source_record_refs: SourceRecordRef[];
}

export interface ZenGuideQuoteExplanation {
  quote_id: number;
  answer: string;
  sale_price?: number | null;
  dealer_discount: number;
  manufacturer_incentives: number;
  dealer_controlled_fees: number;
  government_fees: number;
  total_otd: number;
  clean_otd?: number | null;
  confidence: number;
  fee_flags: ZenGuideQuoteFeeFlag[];
  missing_fields: string[];
  comparable_summary: string;
  source_record_refs: SourceRecordRef[];
}

export interface ZenGuideFeeTranslationLine {
  fee_line_id?: number | null;
  label: string;
  amount: number;
  control_type: "dealer" | "government" | "manufacturer" | "ambiguous" | string;
  status: "optional" | "mandatory" | "unclear" | string;
  explanation: string;
  clarification_request?: string | null;
  source_record_refs: SourceRecordRef[];
}

export interface ZenGuideFeeTranslation {
  quote_id: number;
  answer: string;
  lines: ZenGuideFeeTranslationLine[];
  source_record_refs: SourceRecordRef[];
}

export interface ZenGuideOfferComparisonRow {
  quote_id: number;
  rank: number;
  dealer_name?: string | null;
  total_otd: number;
  clean_otd?: number | null;
  comparable: boolean;
  comparable_score: number;
  non_comparable_reasons: string[];
  fee_flag_count: number;
  source_record_refs: SourceRecordRef[];
}

export interface ZenGuideOfferComparison {
  context_type: ZenGuideContextType;
  context_id?: string | null;
  answer: string;
  best_clean_otd?: number | null;
  rows: ZenGuideOfferComparisonRow[];
  source_record_refs: SourceRecordRef[];
}

export interface ZenGuideApprovalExplanation {
  approval_gate_id: number;
  answer: string;
  why_required: string;
  what_happens_if_approved: string;
  what_happens_if_rejected: string;
  what_happens_if_waits: string;
  protected_topics: string[];
  source_record_refs: SourceRecordRef[];
  policy_decision?: ZenGuidePolicyDecision | null;
}

export interface ZenGuideCounterRecommendation {
  recommendation: string;
  rationale: string;
  proposed_counter_amount?: number | null;
  verified_evidence_refs: SourceRecordRef[];
  risks: string[];
  requires_buyer_approval: boolean;
  policy_decision?: ZenGuidePolicyDecision | null;
}

export interface ZenGuideDealerMessageDraft {
  id?: number | null;
  action_type: string;
  subject: string;
  body: string;
  status: string;
  safety_notes: string[];
  policy_decision: ZenGuidePolicyDecision;
  source_record_refs: SourceRecordRef[];
  created_at?: string | null;
}

export interface ZenGuideSession {
  session_id: number;
  context_type: ZenGuideContextType;
  context_id?: string | null;
  status: string;
  context_summary: string;
  context_snapshot: Record<string, unknown>;
  suggested_actions: string[];
  source_record_refs: SourceRecordRef[];
  insight_cards: ZenGuideInsightCard[];
  messages: ZenGuideMessage[];
  recommendations: ZenGuideRecommendation[];
  created_at?: string | null;
  updated_at?: string | null;
}

export interface ZenGuideMessageResponse {
  assistant_message: ZenGuideMessage;
  recommendations: ZenGuideRecommendation[];
  policy_decision?: ZenGuidePolicyDecision | null;
  suggested_actions: string[];
  referenced_app_records: SourceRecordRef[];
  insight_cards: ZenGuideInsightCard[];
  quote_explanation?: ZenGuideQuoteExplanation | null;
  fee_translation?: ZenGuideFeeTranslation | null;
  offer_comparison?: ZenGuideOfferComparison | null;
  approval_explanation?: ZenGuideApprovalExplanation | null;
  counter_recommendation?: ZenGuideCounterRecommendation | null;
  dealer_message_draft?: ZenGuideDealerMessageDraft | null;
}

export interface MessagingHealthRecord {
  provider: string;
  outbound_configured: boolean;
  sendgrid_parse_enabled: boolean;
  imap_ingest_enabled: boolean;
  reply_mode: string;
  imap_poll_seconds: number | null;
  last_inbound_received_at: string | null;
  last_delivery_event_at: string | null;
  last_imap_sync_at: string | null;
  pending_inbound_count: number;
  unsent_outbound_count: number;
}

export interface AutomationChannelHealthRecord {
  channel: string;
  configuration_status: string;
  configured: boolean | null;
  enabled: boolean | null;
  provider: string | null;
  last_attempt_at: string | null;
  last_success_at: string | null;
  last_failure_at: string | null;
  recent_success_count: number;
  recent_failure_count: number;
  pending_count: number;
  blocked_count: number;
  policy_blocked_count: number;
  stuck_count: number;
  latest_error_reason: string | null;
  recommended_next_action: string;
  stuck_reasons: string[];
}

export interface AutomationHealthRecord {
  scope: string;
  vehicle_request_id: number | null;
  buyer_id: number | null;
  generated_at: string;
  request_count: number;
  channel_count: number;
  total_stuck_count: number;
  total_policy_blocked_count: number;
  channels: AutomationChannelHealthRecord[];
}

export interface AutopilotReadinessChecklistItem {
  key: string;
  label: string;
  status: "complete" | "missing" | "warning" | string;
  required: boolean;
  message: string;
  value?: number | string | null;
}

export interface AutopilotReadinessRecord {
  vehicle_request_id: number;
  ready: boolean;
  status: "needs_input" | "ready" | "requested" | string;
  checklist: AutopilotReadinessChecklistItem[];
  blocking_reasons: string[];
  warnings: string[];
  recommended_next_action: string;
  activation_requested: boolean;
  activation: AutopilotActivationSummaryRecord | null;
}

export interface AutopilotOutreachPlanDealerRecord {
  dealer_id: number | null;
  dealer_name: string;
  recommended_order: number;
  channel: string;
  recipient: string;
  subject: string;
  body: string;
}

export interface AutopilotOutreachPlanRecord {
  vehicle_request_id: number;
  activation_request_id: number | null;
  outreach_run_id: number | null;
  target_set_id: number | null;
  envelope_set_id: number | null;
  plan_status: "not_ready" | "pending_approval" | "approved" | "rejected" | "drifted" | string;
  approval_gate_id: number | null;
  approval_gate_status: string | null;
  target_otd: number | null;
  walk_away_otd: number | null;
  dealer_count: number;
  dealers: AutopilotOutreachPlanDealerRecord[];
  dispatch_status: string | null;
  dispatch_count: number;
  queued_for_dispatch: boolean;
  network_delivery: boolean;
  external_provider_called: boolean;
  buyer_safe_explanation: string;
  created_at: string | null;
  decided_at: string | null;
}

export interface AutopilotPaymentGateRecord {
  activation_payment_id: number | null;
  provider: string;
  status: string;
  label: string;
  mode: string;
  amount_cents: number | null;
  amount_label: string | null;
  currency: string;
  beta_policy_version: string;
  required_for_live_outreach: boolean;
  eligible_for_live_outreach: boolean;
  pilot_contract_payment_review_required: boolean;
  payment_hold_reason: string | null;
  checkout_available: boolean;
  checkout_url: string | null;
  refund_or_credit_window_hours: number | null;
  refund_or_credit_window_ends_at: string | null;
  refund_credit_eligibility_status: string;
  refund_credit_basis: Record<string, unknown>;
  eligibility_checked_at: string | null;
  stripe_gate_enabled: boolean;
  stripe_runtime_configured: boolean;
  external_provider_called: boolean;
  updated_at: string | null;
  policy_summary: Record<string, unknown>;
}

export interface AutopilotActivationCheckoutRecord {
  payment_gate: AutopilotPaymentGateRecord;
  checkout_url: string | null;
  checkout_available: boolean;
  external_provider_called: boolean;
  blocked_reasons: string[];
}

export interface AutopilotIdentityGateRecord {
  buyer_identity_verification_id: number | null;
  provider: string;
  identity_status: string;
  label: string;
  stripe_verification_session_id: string | null;
  stripe_verification_flow_id: string | null;
  email_verified: boolean;
  phone_verified: boolean;
  sms_consent_status: string;
  sms_consent_decided: boolean;
  autopilot_terms_accepted: boolean;
  autopilot_activation_allowed: boolean;
  session_available: boolean;
  stripe_identity_enabled: boolean;
  stripe_runtime_configured: boolean;
  mode: string;
  last_error_code: string | null;
  verified_at: string | null;
  updated_at: string | null;
  blocked_reasons: string[];
}

export interface StripeIdentityStatusRecord {
  vehicle_request_id: number | null;
  identity_gate: AutopilotIdentityGateRecord;
}

export interface StripeIdentitySessionRecord {
  identity_gate: AutopilotIdentityGateRecord;
  verification_url: string | null;
  verification_available: boolean;
  external_provider_called: boolean;
  blocked_reasons: string[];
}

export interface BuyerSmsConsentRecord {
  consent_id: number;
  buyer_id: number;
  vehicle_request_id: number;
  channel: string;
  purpose: string;
  status: string;
  contact_method_id: number | null;
  consent_text_version: string | null;
  updated_at: string | null;
  identity_gate: AutopilotIdentityGateRecord;
}

export interface AutopilotActivationSummaryRecord {
  id: number;
  vehicle_request_id: number;
  buyer_id: number;
  status: string;
  requested_at: string | null;
  blocked_reason: string | null;
  kickoff_plan_prepared: boolean;
  payment_gate: AutopilotPaymentGateRecord;
  identity_gate: AutopilotIdentityGateRecord;
}

export interface AutopilotActivationRecord {
  id: number;
  buyer_id: number;
  vehicle_request_id: number;
  status: string;
  readiness_snapshot_json: Record<string, unknown>;
  requested_at: string | null;
  requested_by_buyer_id: number | null;
  reviewed_at: string | null;
  reviewed_by_operator_id: number | null;
  kickoff_plan_json: Record<string, unknown>;
  blocked_reason: string | null;
  created_at: string | null;
  updated_at: string | null;
  buyer_summary: Record<string, unknown>;
  vehicle_request_summary: Record<string, unknown>;
  payment_gate: AutopilotPaymentGateRecord;
  identity_gate: AutopilotIdentityGateRecord;
}

export interface AutopilotActivationStatusRecord {
  vehicle_request_id: number;
  activation: AutopilotActivationRecord | null;
}

export interface AutopilotAuthorizationRecord {
  vehicle_request_id: number;
  authorization_status: string;
  approval_gate_id: number | null;
  approval_gate_status: string | null;
  activation_request_id: number | null;
  draft_summary: Record<string, unknown>;
  scope_summary: Record<string, unknown>;
  created_at: string | null;
  decided_at: string | null;
  buyer_safe_explanation: string;
}

export interface AutopilotActivationListItemRecord {
  id: number;
  buyer_id: number;
  vehicle_request_id: number;
  status: string;
  requested_at: string | null;
  reviewed_at: string | null;
  blocked_reason: string | null;
  ready: boolean;
  blocking_reason_count: number;
  warning_count: number;
  kickoff_plan_prepared: boolean;
  buyer_summary: Record<string, unknown>;
  vehicle_request_summary: Record<string, unknown>;
  payment_gate: AutopilotPaymentGateRecord;
}

export interface AutopilotLiveExecutionGateRecord {
  outreach_run_id: number;
  activation_request_id: number;
  vehicle_request_id: number;
  status: string;
  ready: boolean;
  blocking_reasons: string[];
  warnings: string[];
  payment_gate: AutopilotPaymentGateRecord;
  final_readiness: Record<string, unknown>;
  requested_channels: string[];
  live_outreach_enabled: boolean;
  global_kill_switch: boolean;
  internal_canary_enabled: boolean;
  allowed_states: string[];
  allowed_channels: string[];
  channel_live_flags: Record<string, boolean>;
  external_provider_called: boolean;
  outbound_record_created: boolean;
  outreach_triggered: boolean;
  idempotency_key: string;
  recommended_next_action: string;
}

export interface AutopilotQuoteYieldGroupRecord {
  dimension: string;
  value: string;
  dealer_targets_attempted: number;
  first_response_count: number;
  itemized_quote_count: number;
  usable_quote_count: number;
  no_response_after_deadline_count: number;
  bounced_email_count: number;
  blocked_webform_count: number;
  chat_failed_or_unavailable_count: number;
  sms_opt_out_or_blocked_count: number;
  voice_blocked_no_consent_or_no_answer_count: number;
  refund_or_credit_eligible_count: number;
  first_response_rate: number;
  quote_yield_rate: number;
  usable_quote_yield_rate: number;
  average_first_response_hours: number | null;
  average_clean_otd_delta_vs_first_comparable: number | null;
}

export interface AutopilotQuoteYieldSummaryRecord {
  summary_version: string;
  since: string;
  until: string;
  refund_or_credit_window_hours: number;
  dealer_targets_attempted: number;
  first_response_count: number;
  itemized_quote_count: number;
  usable_quote_count: number;
  no_response_after_deadline_count: number;
  bounced_email_count: number;
  blocked_webform_count: number;
  chat_failed_or_unavailable_count: number;
  sms_opt_out_or_blocked_count: number;
  voice_blocked_no_consent_or_no_answer_count: number;
  refund_or_credit_eligible_count: number;
  first_response_rate: number;
  quote_yield_rate: number;
  usable_quote_yield_rate: number;
  average_first_response_hours: number | null;
  average_clean_otd_delta_vs_first_comparable: number | null;
  channel_attempts: Record<string, number>;
  quote_count_per_run: Record<string, number>;
  dealer_tactic_tags: Record<string, number>;
  refund_or_credit_eligible_payment_ids: number[];
  groups: Record<string, AutopilotQuoteYieldGroupRecord[]>;
  methodology: Record<string, unknown>;
}

export interface AutopilotKickoffPlanRecord {
  activation: AutopilotActivationRecord;
  plan: Record<string, unknown>;
}

export interface AutopilotKickoffDraftPacketRecord {
  draft_status: "prepared" | "blocked" | "missing_context" | string;
  prepared_at: string | null;
  template_id?: string | null;
  template_version?: string | null;
  template_purpose?: string | null;
  template_risk_level?: string | null;
  requires_policy_check?: boolean;
  allowed_channels?: string[];
  template_inputs_summary?: Record<string, unknown>;
  draft_fingerprint?: string | null;
  policy_checked_at?: string | null;
  policy_checked_template_id?: string | null;
  policy_checked_template_version?: string | null;
  policy_checked_draft_fingerprint?: string | null;
  subject: string;
  body_text: string;
  webform_message_preview: string;
  dealer_set_summary: Record<string, unknown>;
  recommended_first_channel: string;
  policy_decision_json: Record<string, unknown>;
  blocking_reasons: string[];
  disclosure_text: string;
  forbidden_side_effects_confirmed: boolean;
}

export interface AutopilotPreflightReportRecord {
  id: number;
  buyer_id: number;
  vehicle_request_id: number;
  activation_request_id: number;
  approval_gate_id: number | null;
  status: string;
  readiness_snapshot_json: Record<string, unknown>;
  kickoff_draft_snapshot_json: Record<string, unknown>;
  authorization_snapshot_json: Record<string, unknown>;
  channel_health_snapshot_json: Record<string, unknown>;
  policy_decision_json: Record<string, unknown>;
  recommended_first_channel: string | null;
  blocked_reasons_json: string[];
  warnings_json: string[];
  forbidden_side_effects_confirmed: boolean;
  side_effect_counts_json: Record<string, unknown>;
  created_by_operator_id: number | null;
  created_at: string | null;
}

export interface AutopilotPreflightRunRecord {
  activation: AutopilotActivationRecord;
  report: AutopilotPreflightReportRecord;
}

export interface AutopilotOutreachRunRecord {
  id: number;
  buyer_id: number;
  vehicle_request_id: number;
  activation_request_id: number;
  preflight_report_id: number;
  approval_gate_id: number | null;
  status: string;
  idempotency_key: string;
  recommended_first_channel: string | null;
  kickoff_draft_snapshot_json: Record<string, unknown>;
  preflight_snapshot_json: Record<string, unknown>;
  authorization_snapshot_json: Record<string, unknown>;
  dealer_channel_plan_json: Record<string, unknown>;
  policy_decision_json: Record<string, unknown>;
  forbidden_side_effects_confirmed: boolean;
  side_effect_counts_json: Record<string, unknown>;
  staged_by_operator_id: number | null;
  staged_at: string | null;
  expires_at: string | null;
  cancelled_at: string | null;
  cancel_reason: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface AutopilotOutreachRunStageRecord {
  activation: AutopilotActivationRecord;
  run: AutopilotOutreachRunRecord;
}

export interface AutopilotOutreachRunLifecycleRecord {
  activation: AutopilotActivationRecord | null;
  run: AutopilotOutreachRunRecord;
  result: Record<string, unknown>;
}

export interface AutopilotDealerTargetRecord {
  id: number;
  target_set_id: number;
  dealer_id: number | null;
  dealer_name: string;
  channel: string;
  recommended_order: number;
  status: string;
  route_priority: number | null;
  trust_score: number | null;
  launch_eligibility_status: string | null;
  contact_point_id: number | null;
  contact_evidence_summary_json: Record<string, unknown>;
  blocking_reasons_json: string[];
  warnings_json: string[];
  metadata_json: Record<string, unknown>;
  created_at: string | null;
}

export interface AutopilotDealerTargetSetRecord {
  id: number;
  buyer_id: number;
  vehicle_request_id: number;
  activation_request_id: number;
  outreach_run_id: number;
  status: string;
  idempotency_key: string;
  source: string;
  strategy_version: string;
  target_count: number;
  included_target_count: number;
  blocked_target_count: number;
  review_required_target_count: number;
  missing_context_target_count: number;
  side_effect_counts_json: Record<string, unknown>;
  forbidden_side_effects_confirmed: boolean;
  created_by_operator_id: number | null;
  buyer_review_status: string;
  approval_gate_id: number | null;
  approval_gate_status: string | null;
  approval_gate_summary: string | null;
  buyer_review_requested_at: string | null;
  buyer_review_decided_at: string | null;
  created_at: string | null;
  updated_at: string | null;
  targets: AutopilotDealerTargetRecord[];
}

export interface AutopilotDealerTargetSetReviewRecord {
  review_status: string;
  approval_gate_id: number | null;
  approval_gate_status: string | null;
  target_set_id: number | null;
  activation_request_id: number | null;
  outreach_run_id: number | null;
  vehicle_request_id: number;
  target_count: number;
  included_target_count: number;
  blocked_target_count: number;
  review_required_target_count: number;
  missing_context_target_count: number;
  recommended_channels: string[];
  forbidden_side_effects: string[];
  buyer_safe_explanation: string;
  targets: AutopilotDealerTargetRecord[];
  created_at: string | null;
  decided_at: string | null;
}

export interface AutopilotTargetEnvelopeRecord {
  id: number;
  envelope_set_id: number;
  target_id: number;
  dealer_id: number | null;
  dealer_name: string;
  channel: string;
  status: string;
  subject_preview: string | null;
  body_preview: string | null;
  webform_preview: string | null;
  template_id: string | null;
  template_version: string | null;
  draft_fingerprint: string | null;
  policy_decision_json: Record<string, unknown>;
  launch_eligibility_status: string | null;
  blocking_reasons_json: string[];
  warnings_json: string[];
  metadata_json: Record<string, unknown>;
  created_at: string | null;
}

export interface AutopilotTargetEnvelopeSetRecord {
  id: number;
  buyer_id: number;
  vehicle_request_id: number;
  activation_request_id: number;
  outreach_run_id: number;
  target_set_id: number;
  target_review_gate_id: number | null;
  status: string;
  idempotency_key: string;
  envelope_count: number;
  prepared_count: number;
  blocked_count: number;
  missing_context_count: number;
  side_effect_counts_json: Record<string, unknown>;
  forbidden_side_effects_confirmed: boolean;
  created_by_operator_id: number | null;
  buyer_review_status: string;
  approval_gate_id: number | null;
  approval_gate_status: string | null;
  approval_gate_summary: string | null;
  buyer_review_requested_at: string | null;
  buyer_review_decided_at: string | null;
  created_at: string | null;
  updated_at: string | null;
  envelopes: AutopilotTargetEnvelopeRecord[];
}

export interface AutopilotTargetEnvelopeReviewRecord {
  review_status: string;
  approval_gate_id: number | null;
  approval_gate_status: string | null;
  envelope_set_id: number | null;
  target_set_id: number | null;
  activation_request_id: number | null;
  outreach_run_id: number | null;
  vehicle_request_id: number;
  envelope_count: number;
  prepared_count: number;
  blocked_count: number;
  missing_context_count: number;
  forbidden_side_effects: string[];
  buyer_safe_explanation: string;
  envelopes: AutopilotTargetEnvelopeRecord[];
  created_at: string | null;
  decided_at: string | null;
}

export interface AutopilotExecutionReadinessChecklistItemRecord {
  key: string;
  label: string;
  status: "pass" | "warning" | "missing" | "blocked" | string;
  blocking: boolean;
  summary: string;
  source_entity_type?: string | null;
  source_entity_id?: number | string | null;
}

export interface AutopilotExecutionReadinessRecord {
  activation_request_id: number;
  vehicle_request_id: number;
  staged_run_id: number | null;
  status: string;
  ready: boolean;
  blocking_reasons: string[];
  warnings: string[];
  checklist: AutopilotExecutionReadinessChecklistItemRecord[];
  recommended_next_action: string;
  generated_at: string;
  outreach_triggered: boolean;
  forbidden_side_effects_confirmed: boolean;
}

export interface AutopilotFinalOutreachReadinessRecord {
  activation_request_id: number;
  vehicle_request_id: number;
  staged_run_id: number;
  status: string;
  ready: boolean;
  blocking_reasons: string[];
  warnings: string[];
  checklist: AutopilotExecutionReadinessChecklistItemRecord[];
  recommended_next_action: string;
  generated_at: string;
  outreach_triggered: boolean;
  forbidden_side_effects_confirmed: boolean;
  side_effect_counts: Record<string, unknown>;
  summary: Record<string, unknown>;
}

export interface AutopilotPreLiveRunbookItemRecord {
  key: string;
  label: string;
  status: string;
  blocking: boolean;
  summary: string;
  source_entity_type?: string | null;
  source_entity_id?: number | string | null;
  details: Record<string, unknown>;
}

export interface AutopilotPreLiveRunbookSectionRecord {
  key: string;
  label: string;
  status: string;
  passed: boolean;
  blocking: boolean;
  summary: string;
  items: AutopilotPreLiveRunbookItemRecord[];
}

export interface AutopilotPreLiveRunbookRecord {
  generated_at: string;
  status: string;
  ready_for_go_review: boolean;
  read_only: boolean;
  non_executing: boolean;
  activation_request_id: number | null;
  staged_run_id: number | null;
  vehicle_request_id: number | null;
  sections: AutopilotPreLiveRunbookSectionRecord[];
  blockers: string[];
  warnings: string[];
  recommended_next_action: string;
  live_outbound_enabled: boolean;
  external_provider_enabled: boolean;
  creates_outbound_records: boolean;
  external_provider_called: boolean;
  outbound_record_created: boolean;
  outreach_triggered: boolean;
  forbidden_side_effects_confirmed: boolean;
  summary: Record<string, unknown>;
}

export interface AutopilotPreLiveReleaseCandidateSnapshotRecord {
  id: number;
  snapshot_key: string;
  snapshot_version: string;
  status: string;
  ready_for_go_review: boolean;
  activation_request_id: number | null;
  outreach_run_id: number | null;
  staged_run_id: number | null;
  vehicle_request_id: number | null;
  runbook_generated_at: string | null;
  snapshot_payload_json: Record<string, unknown>;
  provider_registry_json: Record<string, unknown>;
  approval_evidence_summary_json: Record<string, unknown>;
  ci_eval_gate_summary_json: Record<string, unknown>;
  final_readiness_snapshot_json: Record<string, unknown>;
  noop_rehearsal_snapshot_json: Record<string, unknown>;
  no_outbound_proof_json: Record<string, unknown>;
  launch_eligibility_snapshot_json: Record<string, unknown>;
  blockers: string[];
  warnings: string[];
  fingerprint: string;
  read_only: boolean;
  immutable: boolean;
  live_outbound_enabled: boolean;
  external_provider_called: boolean;
  outbound_record_created: boolean;
  outreach_triggered: boolean;
  forbidden_side_effects_confirmed: boolean;
  created_by_operator_id: number | null;
  created_at: string;
}

export interface AutopilotPreLiveReleaseCandidateSnapshotListRecord {
  snapshots: AutopilotPreLiveReleaseCandidateSnapshotRecord[];
  read_only: boolean;
  non_executing: boolean;
  live_outbound_enabled: boolean;
  external_provider_called: boolean;
  outbound_record_created: boolean;
}

export interface AutopilotPreLiveReleaseCandidateSnapshotDriftItemRecord {
  key: string;
  label: string;
  status: string;
  severity: string;
  changed: boolean;
  summary: string;
  snapshot_value: unknown;
  current_value: unknown;
}

export interface AutopilotPreLiveReleaseCandidateSnapshotDriftRecord {
  drift_check_version: string;
  status: string;
  drift_detected: boolean;
  snapshot_id: number | null;
  snapshot_key: string | null;
  snapshot_fingerprint: string | null;
  current_fingerprint: string | null;
  snapshot_state_fingerprint: string | null;
  current_state_fingerprint: string | null;
  state_fingerprint_match: boolean;
  snapshot_created_at: string | null;
  snapshot_runbook_generated_at: string | null;
  current_runbook_generated_at: string | null;
  activation_request_id: number | null;
  outreach_run_id: number | null;
  staged_run_id: number | null;
  vehicle_request_id: number | null;
  items: AutopilotPreLiveReleaseCandidateSnapshotDriftItemRecord[];
  blockers: string[];
  warnings: string[];
  recommended_next_action: string;
  read_only: boolean;
  non_executing: boolean;
  live_outbound_enabled: boolean;
  external_provider_called: boolean;
  outbound_record_created: boolean;
  outreach_triggered: boolean;
  forbidden_side_effects_confirmed: boolean;
}

export interface AutopilotExecutionProviderCapabilitiesRecord {
  name: string;
  contract_version: string;
  adapter_kind: string;
  registered: boolean;
  enabled: boolean;
  supported_channels: string[];
  required_inputs: string[];
  forbidden_side_effects: string[];
  live_outbound_enabled: boolean;
  external_provider_enabled: boolean;
  creates_outbound_records: boolean;
  disclosure: string | null;
}

export interface AutopilotExecutionProviderRegistryRecord {
  contract_version: string;
  providers: AutopilotExecutionProviderCapabilitiesRecord[];
  registered_provider_names: string[];
  live_outbound_enabled: boolean;
  external_provider_enabled: boolean;
  creates_outbound_records: boolean;
  validation_only: boolean;
}

export interface AutopilotExecutionProviderApprovalChecklistItemRecord {
  key: string;
  label: string;
  status: string;
  required: boolean;
  summary: string;
}

export interface AutopilotExecutionProviderApprovalPacketRecord {
  packet_version: string;
  manifest_version: string;
  provider_name: string;
  provider_label: string;
  channel_family: string;
  adapter_kind: string;
  approval_status: string;
  registration_approved: boolean;
  reason: string;
  requested_channels: string[];
  required_evidence: AutopilotExecutionProviderApprovalChecklistItemRecord[];
  approval_blockers: string[];
  operator_review_notes: string[];
  next_review_step: string;
  read_only: boolean;
  non_executing: boolean;
  live_outbound_enabled: boolean;
  external_provider_enabled: boolean;
  creates_outbound_records: boolean;
  manifest_entry: Record<string, unknown>;
}

export interface AutopilotExecutionProviderApprovalPacketListRecord {
  packet_version: string;
  manifest_version: string;
  packets: AutopilotExecutionProviderApprovalPacketRecord[];
  approved_provider_names: string[];
  blocked_provider_names: string[];
  read_only: boolean;
  non_executing: boolean;
  live_outbound_enabled: boolean;
  external_provider_enabled: boolean;
  creates_outbound_records: boolean;
}

export interface AutopilotExecutionProviderApprovalEvidenceRecord {
  id: number;
  provider_name: string;
  checklist_key: string;
  status: string;
  note: string | null;
  source_ref: string | null;
  reviewer: string;
  reviewer_operator_id: number | null;
  created_at: string | null;
  updated_at: string | null;
  live_outbound_enabled: boolean;
  external_provider_called: boolean;
  outbound_record_created: boolean;
}

export interface AutopilotExecutionProviderApprovalEvidenceListRecord {
  provider_name: string | null;
  evidence: AutopilotExecutionProviderApprovalEvidenceRecord[];
  read_only: boolean;
  non_executing: boolean;
  live_outbound_enabled: boolean;
  external_provider_enabled: boolean;
  creates_outbound_records: boolean;
  external_provider_called: boolean;
  outbound_record_created: boolean;
}

export interface AutopilotExecutionProviderApprovalValidationItemRecord {
  key: string;
  label: string;
  status: string;
  required: boolean;
  passed: boolean;
  blocking: boolean;
  summary: string;
  source: string;
  evidence: AutopilotExecutionProviderApprovalEvidenceRecord[];
}

export interface AutopilotExecutionProviderApprovalValidationRecord {
  validation_version: string;
  manifest_version: string;
  packet_version: string;
  provider_name: string;
  provider_label: string;
  approval_status: string;
  approved_for_registration: boolean;
  ready_for_approval_review: boolean;
  evidence_score: number;
  evidence_score_max: number;
  evidence_score_percent: number;
  missing_required_count: number;
  required_evidence: AutopilotExecutionProviderApprovalValidationItemRecord[];
  evidence_records: AutopilotExecutionProviderApprovalEvidenceRecord[];
  blockers: string[];
  recommendation: string;
  read_only: boolean;
  non_executing: boolean;
  live_outbound_enabled: boolean;
  external_provider_enabled: boolean;
  creates_outbound_records: boolean;
  external_provider_called: boolean;
  outbound_record_created: boolean;
}

export interface AutopilotExecutionProviderApprovalValidationListRecord {
  validation_version: string;
  manifest_version: string;
  packet_version: string;
  validations: AutopilotExecutionProviderApprovalValidationRecord[];
  read_only: boolean;
  non_executing: boolean;
  live_outbound_enabled: boolean;
  external_provider_enabled: boolean;
  creates_outbound_records: boolean;
  external_provider_called: boolean;
  outbound_record_created: boolean;
}

export interface AutopilotExecutionProviderResultRecord {
  provider_name: string;
  provider_contract_version: string;
  adapter: string;
  status: string;
  allowed: boolean;
  reason: string;
  capabilities: AutopilotExecutionProviderCapabilitiesRecord;
  provider_registered: boolean;
  provider_enabled: boolean;
  live_outbound_enabled: boolean;
  external_provider_enabled: boolean;
  creates_outbound_records: boolean;
  supported_channels: string[];
  required_inputs: string[];
  required_inputs_missing: string[];
  forbidden_side_effects: string[];
  would_prepare_channel: string | null;
  would_reference_template_id: string | null;
  would_reference_fingerprint: string | null;
  external_provider_called: boolean;
  outbound_record_created: boolean;
  forbidden_side_effects_confirmed: boolean;
  audit_payload: Record<string, unknown>;
}

export interface AutopilotNoopExecutionItemRecord {
  id: number;
  report_id: number;
  target_envelope_id: number;
  dealer_id: number | null;
  dealer_name: string;
  channel: string;
  status: string;
  policy_decision_json: Record<string, unknown>;
  launch_eligibility_status: string | null;
  template_id: string | null;
  template_version: string | null;
  draft_fingerprint: string | null;
  simulated_provider_result_json: Record<string, unknown>;
  blocking_reasons_json: string[];
  warnings_json: string[];
  created_at: string | null;
}

export interface AutopilotNoopExecutionReportRecord {
  id: number;
  buyer_id: number;
  vehicle_request_id: number;
  activation_request_id: number;
  outreach_run_id: number;
  envelope_set_id: number;
  status: string;
  idempotency_key: string;
  adapter_name: string;
  final_readiness_snapshot_json: Record<string, unknown>;
  target_count: number;
  simulated_success_count: number;
  simulated_blocked_count: number;
  simulated_missing_context_count: number;
  side_effect_counts_json: Record<string, unknown>;
  forbidden_side_effects_confirmed: boolean;
  created_by_operator_id: number | null;
  created_at: string | null;
  updated_at: string | null;
  items: AutopilotNoopExecutionItemRecord[];
}

export interface AutopilotLaunchEligibilityRuleRecord {
  id: number;
  state_code: string;
  channel: string;
  status: string;
  disclosure_version: string | null;
  reason: string | null;
  source: string | null;
  active: boolean;
  effective_from: string | null;
  effective_to: string | null;
  metadata_json: Record<string, unknown>;
  created_at: string | null;
  updated_at: string | null;
}

export interface AutopilotLaunchEligibilityDecisionRecord {
  status: string;
  allowed: boolean;
  state_code: string | null;
  channel: string | null;
  disclosure_version: string | null;
  reason: string;
  matched_rule_id: number | null;
  matched_rule_count: number;
  operator_message: string;
  buyer_safe_message: string;
  source: string | null;
  evaluated_at: string;
}

export interface AutopilotEvidencePackRecord {
  evidence_pack_id: string;
  generated_at: string;
  activation_request_id: number;
  staged_run_id: number | null;
  vehicle_request_summary: Record<string, unknown>;
  buyer_summary_safe: Record<string, unknown>;
  activation_summary: Record<string, unknown>;
  readiness_summary: Record<string, unknown>;
  kickoff_plan_summary: Record<string, unknown>;
  kickoff_draft_summary: Record<string, unknown>;
  authorization_summary: Record<string, unknown>;
  final_preflight_summary: Record<string, unknown>;
  staged_run_summary: Record<string, unknown>;
  launch_eligibility_summary: Record<string, unknown>;
  no_outbound_side_effect_summary: Record<string, unknown>;
  audit_event_summary: Record<string, unknown>;
  product_event_summary: Record<string, unknown>;
  privacy_redaction_summary: Record<string, unknown>;
  markdown_summary: string | null;
}

export interface AutomationRecoveryActionRecord {
  id: number;
  idempotency_key: string;
  action_type: string;
  channel: string | null;
  status: string;
  vehicle_request_id: number | null;
  conversation_id: number | null;
  dealer_id: number | null;
  message_id: number | null;
  requested_by_operator: string | null;
  dry_run: boolean;
  reason: string | null;
  plan_json: Record<string, unknown>;
  result_json: Record<string, unknown>;
  policy_decision_json: Record<string, unknown>;
  audit_event_id: number | null;
  created_at: string | null;
  updated_at: string | null;
  executed_at: string | null;
}

export interface ProductEventDayCount {
  day: string;
  count: number;
}

export interface ProductEventSummaryRecord {
  since: string;
  until: string;
  total_count: number;
  excluded_internal_count: number;
  counts_by_event: Record<string, number>;
  counts_by_day: ProductEventDayCount[];
}

export type LaunchInterestStatus = "new" | "reviewed" | "invited" | "waitlisted" | "archived";
export type LaunchInviteApprovalStatus =
  | "not_reviewed"
  | "approved_for_future_send"
  | "needs_revision"
  | "blocked";

export interface LaunchInterestRecentSubmissionRecord {
  id: number;
  package_id: string;
  status: LaunchInterestStatus;
  masked_email: string;
  state: string | null;
  zip_prefix: string | null;
  location_label: string;
  vehicle_context_provided: boolean;
  vehicle_year: number | null;
  vehicle_make: string | null;
  vehicle_model: string | null;
  timing: string | null;
  source: string | null;
  duplicate_update_recorded: boolean;
  created_at: string | null;
  updated_at: string | null;
}

export interface LaunchInterestSummaryRecord {
  generated_at: string;
  total_count: number;
  by_package: Record<string, number>;
  by_state: Record<string, number>;
  by_timing: Record<string, number>;
  with_vehicle_count: number;
  idempotent_update_count: number;
  recent_submissions: LaunchInterestRecentSubmissionRecord[];
  no_payment_collected: boolean;
  no_subscription_started: boolean;
  no_checkout_session_created: boolean;
  no_outbound_email_campaign_started: boolean;
}

export interface LaunchInterestPrepPackRecord {
  invite_prep_summary: string;
  package_interest: string;
  buyer_context: string;
  vehicle_timing_signals: string[];
  readiness_reasons: string[];
  recommended_manual_next_step: string;
  no_send_safety_status: string;
  no_email_draft_generated: boolean;
  no_invite_sent: boolean;
  no_checkout_started: boolean;
  no_dealer_outreach_started: boolean;
}

export interface LaunchInterestInviteTemplateRecord {
  invite_subject: string;
  invite_preview: string;
  package_summary: string;
  what_happens_next: string;
  safety_boundary: string;
  template_inputs: string[];
  read_only: boolean;
  preview_only: boolean;
  non_editing: boolean;
  non_sending: boolean;
  non_executing: boolean;
  no_send_capability_exists: boolean;
  no_email_draft_created: boolean;
  no_email_provider_integration: boolean;
  no_email_generation_job_created: boolean;
  no_notification_record_created: boolean;
  no_queue_execution: boolean;
  no_invite_sent: boolean;
  no_checkout_started: boolean;
  no_payment_collected: boolean;
  no_subscription_started: boolean;
  no_dealer_outreach_started: boolean;
  no_stripe_runtime_used: boolean;
}

export interface LaunchInterestQueueItemRecord extends LaunchInterestRecentSubmissionRecord {
  launch_ready: boolean;
  launch_readiness_score: number;
  launch_readiness_reasons: string[];
  launch_prep_pack: LaunchInterestPrepPackRecord;
  launch_invite_template: LaunchInterestInviteTemplateRecord;
  internal_note: string | null;
  reviewed_at: string | null;
  invite_approval_status: LaunchInviteApprovalStatus;
  invite_approval_note: string | null;
  invite_approval_reviewed_at: string | null;
  invite_approval_reviewer: string | null;
  invite_approval_future_send_only: boolean;
  invite_approval_no_send_triggered: boolean;
  invite_approval_no_notification_created: boolean;
}

export interface LaunchInterestEvidenceSnapshotRecord {
  id: number;
  launch_interest_id: number;
  snapshot_key: string;
  snapshot_version: string;
  status: LaunchInterestStatus;
  launch_ready: boolean;
  launch_readiness_score: number;
  invite_approval_status: LaunchInviteApprovalStatus;
  source_updated_at: string | null;
  snapshot_payload_json: Record<string, unknown>;
  readiness_snapshot_json: Record<string, unknown>;
  prep_pack_snapshot_json: Record<string, unknown>;
  invite_template_snapshot_json: Record<string, unknown>;
  approval_snapshot_json: Record<string, unknown>;
  safety_boundaries_json: Record<string, unknown>;
  fingerprint: string;
  read_only: boolean;
  immutable: boolean;
  privacy_safe: boolean;
  no_email_draft_created: boolean;
  no_invite_sent: boolean;
  no_email_provider_called: boolean;
  no_notification_created: boolean;
  no_queue_execution: boolean;
  no_checkout_started: boolean;
  no_payment_collected: boolean;
  no_subscription_started: boolean;
  no_dealer_outreach_started: boolean;
  no_stripe_runtime_used: boolean;
  current_fingerprint: string | null;
  state_fingerprint_match: boolean;
  stale_readiness: boolean;
  created_by_operator_id: number | null;
  created_at: string;
}

export interface LaunchInterestEvidenceSnapshotListRecord {
  snapshots: LaunchInterestEvidenceSnapshotRecord[];
  read_only: boolean;
  immutable: boolean;
  privacy_safe: boolean;
  non_executing: boolean;
  no_outbound_actions: boolean;
  no_payment_collected: boolean;
  no_checkout_started: boolean;
  no_dealer_outreach_started: boolean;
}

export interface LaunchInterestReleaseCandidateBundleRecord {
  id: number;
  launch_interest_id: number;
  bundle_key: string;
  bundle_version: string;
  status: string;
  launch_ready: boolean;
  readiness_score: number;
  approval_status: LaunchInviteApprovalStatus;
  source_updated_at: string | null;
  evidence_snapshot_ids: number[];
  bundle_payload_json: Record<string, unknown>;
  readiness_snapshot_json: Record<string, unknown>;
  prep_pack_snapshot_json: Record<string, unknown>;
  invite_template_snapshot_json: Record<string, unknown>;
  approval_snapshot_json: Record<string, unknown>;
  evidence_snapshot_refs_json: Array<Record<string, unknown>>;
  release_gate_snapshot_json: Record<string, unknown>;
  blockers_json: string[];
  warnings_json: string[];
  safety_boundaries_json: Record<string, unknown>;
  fingerprint: string;
  read_only: boolean;
  immutable: boolean;
  privacy_safe: boolean;
  no_email_draft_created: boolean;
  no_invite_sent: boolean;
  no_email_provider_called: boolean;
  no_notification_created: boolean;
  no_queue_execution: boolean;
  no_checkout_started: boolean;
  no_payment_collected: boolean;
  no_subscription_started: boolean;
  no_dealer_outreach_started: boolean;
  no_stripe_runtime_used: boolean;
  current_fingerprint: string | null;
  state_fingerprint_match: boolean;
  stale_readiness: boolean;
  stale_snapshot: boolean;
  created_by_operator_id: number | null;
  created_at: string;
}

export interface LaunchInterestReleaseCandidateBundleListRecord {
  bundles: LaunchInterestReleaseCandidateBundleRecord[];
  read_only: boolean;
  immutable: boolean;
  privacy_safe: boolean;
  non_executing: boolean;
  no_outbound_actions: boolean;
  no_invite_sent: boolean;
  no_email_generation: boolean;
  no_notification_creation: boolean;
  no_payment_collected: boolean;
  no_checkout_started: boolean;
  no_dealer_outreach_started: boolean;
  no_stripe_runtime_used: boolean;
}

export interface LaunchInterestListRecord {
  generated_at: string;
  total_count: number;
  filters: Record<string, unknown>;
  submissions: LaunchInterestQueueItemRecord[];
  no_payment_collected: boolean;
  no_subscription_started: boolean;
  no_checkout_session_created: boolean;
  no_outbound_email_started: boolean;
  no_dealer_outreach_started: boolean;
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
  subscription_tier?: string | null;
  plan_label?: string | null;
  plan_limits?: {
    max_active_requests: number;
    max_dealer_outreach: number;
  };
  created_at?: string | null;
  last_login_at?: string | null;
  latest_request_at?: string | null;
  active_request_count?: number;
  account_status?: string | null;
  active?: boolean;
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

export interface RequestPricePlanResponse {
  vehicle_request_id: number;
  msrp_resolution: {
    base_msrp: number | null;
    factory_options_total?: number | null;
    destination_charge?: number | null;
    monroney_total_price: number | null;
    displayed_dealer_msrp: number | null;
    credit_program_msrp: number | null;
    source_type?: string;
    confidence: string;
  } | null;
  vehicle_identity_snapshot: {
    trim_label: string | null;
    drivetrain: string | null;
    fuel_type: string | null;
    confidence: string;
  } | null;
  target_price_snapshot: {
    pricing_mode: string;
    target_mode: string;
    target_selling_price: number | null;
    target_otd: number | null;
    target_otd_low: number | null;
    target_otd_high: number | null;
    verified_oem_incentives_total: number | null;
    conditional_incentives_total: number | null;
    dealer_doc_fee_assumed: number | null;
    title_fee: number | null;
    registration_fee: number | null;
    state_tax: number | null;
    local_tax: number | null;
    mandatory_non_tax_fees: number | null;
    buyer_accepted_addons: number | null;
    formula_version: string;
    confidence: string;
    missing_inputs_json: string[];
  } | null;
  state_pricing: {
    state_code: string;
    title_fee: number | null;
    registration_fee: number | null;
    state_tax: number | null;
    local_tax: number | null;
    mandatory_non_tax_fees: number | null;
    dealer_doc_fee_assumed: number | null;
    fees_low_total: number | null;
    fees_high_total: number | null;
    missing_inputs: string[];
    missing_location_precision: boolean;
    explanation: string[];
  } | null;
  explanation: string[];
}

export interface PublicQuoteAuditTotals {
  vehicle_price: number | null;
  dealer_discount: number;
  manufacturer_incentives: number;
  dealer_addons_total: number;
  doc_fee: number;
  tax: number;
  registration: number;
  other_fees_total: number;
  quoted_otd: number | null;
  clean_otd: number | null;
  suspicious_fees_total: number | null;
  mandatory_fees_total: number | null;
}

export interface PublicAuditLineItem {
  category: string;
  label: string;
  amount: number | null;
  is_mandatory: boolean;
  is_suspicious: boolean;
  evidence_ref: string | null;
}

export interface PublicAuditAmountSummary {
  amount: number | null;
  evidence_ref: string | null;
}

export interface PublicAuditMissingLine {
  field: string;
  detail: string;
}

export interface PublicAuditFlag {
  code: string;
  title: string;
  explanation: string;
  severity: string;
  amount: number | null;
  evidence_ref: string | null;
}

export interface PublicAuditConfidence {
  score: number;
  tier: string;
  reasons: string[];
}

export interface PublicAuditEvidence {
  id: string;
  field: string;
  snippet: string;
  source_type: string;
  source_filename: string | null;
}

export interface PublicAuditRecommendedReply {
  subject: string | null;
  body: string;
}

export interface PublicAuditClarification {
  question: string;
  fields_blocked: string[];
  why_it_matters: string;
}

export interface PublicAuditWorkspaceSeed {
  year_range: string | null;
  make: string | null;
  model: string | null;
  trim: string | null;
  notes: string | null;
}

export interface PublicQuoteAuditResponse {
  audit_session_id: string | null;
  source_type: string;
  source_kind: string;
  source_filename: string | null;
  vehicle_hint: string | null;
  dealer_name: string | null;
  quoted_otd: number | null;
  clean_otd: number | null;
  delta_from_clean: number | null;
  sale_price: number | null;
  incentives: PublicAuditLineItem[];
  fees: PublicAuditLineItem[];
  taxes: PublicAuditAmountSummary | null;
  registration: PublicAuditAmountSummary | null;
  add_ons: PublicAuditLineItem[];
  missing_lines: PublicAuditMissingLine[];
  suspicious_flags: PublicAuditFlag[];
  assumptions: string[];
  confidence: PublicAuditConfidence;
  evidence: PublicAuditEvidence[];
  recommended_reply: PublicAuditRecommendedReply;
  clarification: PublicAuditClarification | null;
  import_path: string | null;
  workspace_seed: PublicAuditWorkspaceSeed | null;
  extracted_text_preview: string | null;
  parse_confidence: number;
  confidence_label: string;
  comparable_score: number;
  verdict: string;
  summary: string;
  next_step_recommendation: string;
  copyable_reply_subject: string;
  copyable_reply_body: string;
  missing_items: string[];
  red_flags: string[];
  suspicious_fee_labels: string[];
  totals: PublicQuoteAuditTotals;
  parsed_quote: {
    comparable_score: number;
    parse_confidence: number;
    out_the_door_total: number;
    vehicle_price: number | null;
    dealer_discount: number;
    manufacturer_incentives: number;
    fees: Array<{
      type: string;
      label: string;
      amount: number;
      is_mandatory: boolean;
      is_suspicious: boolean;
    }>;
    is_ambiguous: boolean;
  };
}

export interface ClosingAuditDriftItem {
  id?: number | null;
  closing_audit_id?: number | null;
  drift_type?: string;
  label: string;
  severity: string;
  explanation: string;
  expected_amount?: number | null;
  detected_amount?: number | null;
  delta_amount?: number | null;
  expected_value: string | null;
  observed_value: string | null;
  delta_value: string | null;
  requires_approval?: boolean;
  approval_gate_id?: number | null;
  approval_gate_type?: string | null;
  approval_gate_status?: string | null;
  approval_gate_summary?: string | null;
  evidence_text?: string | null;
  acknowledged_at?: string | null;
  acknowledged_by_buyer_id?: number | null;
  created_at?: string | null;
}

export interface ClosingAuditRecord {
  id: string | number;
  request_id: number;
  conversation_id: number | null;
  quote_id: number | null;
  artifact_id: string | null;
  upload_artifact_id?: string | null;
  document_type?: string;
  status?: string;
  filename: string | null;
  uploaded_by_email: string | null;
  created_at: string | null;
  updated_at?: string | null;
  summary: string;
  recommended_action: string;
  material_drift: boolean;
  approval_gate_id: number | null;
  approval_gate_status?: string | null;
  latest_quote_clean_otd: number | null;
  expected_total_otd?: number | null;
  detected_total_due?: number | null;
  detected_cash_due?: number | null;
  detected_monthly_payment?: number | null;
  detected_apr?: number | null;
  detected_term_months?: number | null;
  detected_down_payment?: number | null;
  detected_trade_allowance?: number | null;
  detected_trade_payoff?: number | null;
  detected_doc_fee?: number | null;
  detected_tax?: number | null;
  detected_title_registration?: number | null;
  detected_add_ons_total?: number | null;
  detected_other_fees_total?: number | null;
  confidence_score?: number;
  needs_buyer_review?: boolean;
  acknowledged_at?: string | null;
  acknowledged_by_buyer_id?: number | null;
  acknowledgement_note?: string | null;
  acknowledgement_available?: boolean;
  acknowledged_drift_item_count?: number;
  acknowledgeable_drift_item_count?: number;
  clarification_message_id?: number | null;
  clarification_requested_at?: string | null;
  clarification_delivery_status?: string | null;
  clarification_policy_status?: string | null;
  clarification_policy_decision?: Record<string, unknown> | null;
  extracted_text_preview: string | null;
  detected_terms: Record<string, unknown>;
  drift_items: ClosingAuditDriftItem[];
}

export interface LaunchInterestResponse {
  id: number | null;
  package_id: string;
  status: string;
  duplicate: boolean;
  recorded: boolean;
  message: string;
  no_payment_collected: boolean;
  no_subscription_started: boolean;
  no_checkout_started: boolean;
  created_at: string | null;
  updated_at: string | null;
}
