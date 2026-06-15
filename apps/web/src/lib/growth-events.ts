export const growthEvents = {
  LANDING_CTA_CLICK: "landing_cta_click",
  TRUST_CENTER_CLICK: "trust_center_click",
  HOMEPAGE_SAMPLE_TEARDOWN_CLICK: "homepage_sample_teardown_click",
  HOMEPAGE_UPLOAD_QUOTE_CLICK: "homepage_upload_quote_click",
  SAMPLE_TEARDOWN_VIEW: "sample_teardown_view",
  SAMPLE_TEARDOWN_STEP_VIEW: "sample_teardown_step_view",
  SAMPLE_TEARDOWN_COMPLETE: "sample_teardown_complete",
  SAMPLE_TEARDOWN_UPLOAD_CLICK: "sample_teardown_upload_click",
  DEALER_FEE_CHECKER_VIEW: "dealer_fee_checker_view",
  DEALER_FEE_CHECKER_UPLOAD_CLICK: "dealer_fee_checker_upload_click",
  OTD_CALCULATOR_VIEW: "otd_calculator_view",
  OTD_CALCULATOR_CALCULATE: "otd_calculator_calculate",
  OTD_CALCULATOR_UPLOAD_CLICK: "otd_calculator_upload_click",
  TEARDOWN_CARD_CLICK: "teardown_card_click",
  POST_AUDIT_SAVE_WORKSPACE_CLICK: "post_audit_save_workspace_click",
  POST_AUDIT_UPLOAD_ANOTHER_CLICK: "post_audit_upload_another_click",
  POST_AUDIT_AUTOPILOT_CLICK: "post_audit_autopilot_click",
  REFERRAL_CTA_CLICK: "referral_cta_click",
  PRICING_PLAN_CLICK: "pricing_plan_click",
  QUOTE_AUDIT_VIEW: "quote_audit_view",
  QUOTE_UPLOAD_START: "quote_upload_start",
  QUOTE_UPLOAD_SUCCESS: "quote_upload_success",
  QUOTE_PARSE_COMPLETED: "quote_parse_completed",
  QUOTE_PARSE_FAILED: "quote_parse_failed",
  CLEAN_OTD_VIEWED: "clean_otd_viewed",
  WORKSPACE_CREATE_CLICK: "workspace_create_click",
  AUTH_CREATE_START: "auth_create_start",
  AUTH_CREATE_COMPLETED: "auth_create_completed",
  VEHICLE_REQUEST_CREATED: "vehicle_request_created",
  PACKAGE_INTEREST_START: "package_interest_start",
  PACKAGE_INTEREST_COMPLETED: "package_interest_completed",
  APPROVAL_GATE_VIEWED: "approval_gate_viewed",
  APPROVAL_GATE_DECISION: "approval_gate_decision",
} as const;

export const allowedGrowthEventProperties = [
  "cta_label",
  "location",
  "route",
  "source_section",
  "source_page",
  "visitor_state",
  "sample_vehicle",
  "plan_id",
  "package_key",
  "input_type",
  "file_type",
  "confidence_bucket",
  "missing_lines_count",
  "gate_type",
  "decision",
] as const;

export type GrowthEventName = (typeof growthEvents)[keyof typeof growthEvents];
export type GrowthEventPropertyKey = (typeof allowedGrowthEventProperties)[number];
export type GrowthEventPropertyValue = string | number | boolean | null | undefined;
export type GrowthEventProperties = Partial<Record<GrowthEventPropertyKey, GrowthEventPropertyValue>>;

export function trackGrowthEvent(
  eventName: GrowthEventName,
  properties: GrowthEventProperties = {},
) {
  void eventName;
  void pickAllowedGrowthEventProperties(properties);
}

export function pickAllowedGrowthEventProperties(properties: GrowthEventProperties) {
  const allowed = new Set<string>(allowedGrowthEventProperties);
  return Object.fromEntries(
    Object.entries(properties).filter(([key, value]) => allowed.has(key) && value !== undefined),
  ) as GrowthEventProperties;
}
