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
  AUDIT_PAGE_VIEW: "audit_page_view",
  AUDIT_MOBILE_STICKY_CTA_VIEW: "audit_mobile_sticky_cta_view",
  AUDIT_UPLOAD_CTA_CLICK: "audit_upload_cta_click",
  AUDIT_TAKE_PHOTO_CLICK: "audit_take_photo_click",
  AUDIT_PASTE_CTA_CLICK: "audit_paste_cta_click",
  AUDIT_SAMPLE_TEARDOWN_CLICK: "audit_sample_teardown_click",
  AUDIT_FILE_SELECTED: "audit_file_selected",
  AUDIT_PASTE_STARTED: "audit_paste_started",
  AUDIT_FORM_STARTED: "audit_form_started",
  AUDIT_SUBMIT_CLICK: "audit_submit_click",
  AUDIT_SUBMIT_SUCCESS: "audit_submit_success",
  AUDIT_SUBMIT_ERROR: "audit_submit_error",
  AUDIT_RESULT_VIEW: "audit_result_view",
  AUDIT_COPY_REPLY_CLICK: "audit_copy_reply_click",
  AUDIT_SAVE_AUDIT_CLICK: "audit_save_audit_click",
  AUDIT_CREATE_WORKSPACE_CLICK: "audit_create_workspace_click",
  AUDIT_START_AUTOPILOT_CLICK: "audit_start_autopilot_click",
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
  "file_type_category",
  "file_size_bucket",
  "confidence_bucket",
  "parse_confidence_bucket",
  "missing_lines_count",
  "error_code",
  "gate_type",
  "decision",
  "device_category",
  "viewport_bucket",
  "utm_source",
  "utm_medium",
  "utm_campaign",
  "utm_content",
  "utm_term",
  "fbclid",
  "acquisition_source",
  "traffic_type",
] as const;

const attributedFunnelSources = ["direct", "google", "bing", "facebook", "instagram", "x", "referral"] as const;
type AttributedFunnelSource = (typeof attributedFunnelSources)[number];
export type FunnelAcquisitionSource = AttributedFunnelSource | "other" | "unattributed";

function isAttributedFunnelSource(value: string): value is AttributedFunnelSource {
  return attributedFunnelSources.some((source) => source === value);
}

// Only these literal categories enter server analytics. Raw UTM values,
// campaign fields, referrers and click identifiers never leave this helper.
export function getFunnelTrafficProperties(params: { get(name: string): string | null }) {
  const rawSource = params.get("utm_source")?.trim().toLowerCase();
  const source = rawSource === "twitter" ? "x" : rawSource;
  const traffic = params.get("traffic_type");
  return {
    acquisition_source: source ? (isAttributedFunnelSource(source) ? source : "other") : "unattributed",
    traffic_type: traffic === "internal" || traffic === "test" ? traffic : "public",
  };
}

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
