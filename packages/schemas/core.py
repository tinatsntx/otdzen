from datetime import datetime
from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

from packages.core.enums import FinanceMode, RequestStatus, QuoteStatus, FeeLineType


class BuyerRegisterRequest(BaseModel):
    email: str
    legal_name: str
    password: str = Field(min_length=8)
    home_state: str = Field(min_length=2, max_length=2)
    phone: str | None = None
    sms_opt_in: bool = False
    sms_opt_in_text_version: str | None = None
    sms_opt_in_source_path: str | None = None
    subscription_tier: str | None = None


class BuyerLoginRequest(BaseModel):
    email: str
    password: str = Field(min_length=8)


class BuyerPasswordResetRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)


class BuyerPasswordResetConfirmRequest(BaseModel):
    token: str = Field(min_length=20, max_length=2048)
    password: str = Field(min_length=8, max_length=512)


class LaunchInterestCreate(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    package_id: str = Field(min_length=1, max_length=80)
    zip_or_state: str = Field(min_length=2, max_length=32)
    vehicle_year_make_model: str | None = Field(default=None, max_length=160)
    timing: str | None = Field(default=None, max_length=80)
    source: str | None = Field(default="homepage", max_length=80)
    website: str | None = Field(default=None, max_length=200)


class LaunchInterestOut(BaseModel):
    id: int | None = None
    package_id: str
    status: str
    duplicate: bool = False
    recorded: bool = True
    message: str
    no_payment_collected: bool = True
    no_subscription_started: bool = True
    no_checkout_started: bool = True
    created_at: datetime | None = None
    updated_at: datetime | None = None


LaunchInterestStatus = Literal["new", "reviewed", "invited", "waitlisted", "archived"]
LaunchInviteApprovalStatus = Literal["not_reviewed", "approved_for_future_send", "needs_revision", "blocked"]


class LaunchInterestUpdateRequest(BaseModel):
    status: LaunchInterestStatus | None = None
    internal_note: str | None = Field(default=None, max_length=2000)
    invite_approval_status: LaunchInviteApprovalStatus | None = None
    invite_approval_note: str | None = Field(default=None, max_length=1000)


class OidcAuthorizeRequest(BaseModel):
    redirect_uri: str = Field(min_length=1)
    code_challenge: str = Field(min_length=43, max_length=128)
    state: str = Field(min_length=16, max_length=512)
    nonce: str | None = Field(default=None, min_length=16, max_length=512)
    scope: str | None = Field(default=None, max_length=256)


class OidcAuthorizationCodeRequest(BaseModel):
    code: str = Field(min_length=1)
    redirect_uri: str = Field(min_length=1)
    code_verifier: str = Field(min_length=43, max_length=128)
    nonce: str | None = Field(default=None, min_length=16, max_length=512)


class BuyerSessionOut(BaseModel):
    id: int
    email: str
    legal_name: str
    home_state: str | None = None
    phone: str | None = None
    subscription_tier: str | None = None
    sms_opt_in: bool = False
    sms_opt_in_text_version: str | None = None
    sms_opt_in_timestamp: datetime | None = None
    created_at: datetime | None = None
    last_login_at: datetime | None = None


class VehicleCatalogOptionsOut(BaseModel):
    options: List[str] = Field(default_factory=list)
    source: str
    allow_custom: bool = False


class VehiclePricingSourceOut(BaseModel):
    title: str
    url: str


class VehiclePricingGuidanceOut(BaseModel):
    resolved_trim: str | None = None
    suggested_msrp_cap: float | None = None
    suggested_target_otd: float | None = None
    confidence: str = "low"
    source: str
    rationale: List[str] = Field(default_factory=list)
    sources: List[VehiclePricingSourceOut] = Field(default_factory=list)
    researched_at: datetime | None = None


class OfficialSourceRefOut(BaseModel):
    source_category: str
    authority_name: str
    source_url: str
    source_title: str
    jurisdiction: str | None = None
    effective_from: str | None = None
    effective_to: str | None = None
    last_verified_at: datetime | None = None
    notes: str | None = None


class VehicleIdentitySnapshotOut(BaseModel):
    id: int | None = None
    vehicle_request_id: int | None = None
    inventory_unit_id: int | None = None
    vin: str | None = None
    stock_number: str | None = None
    year: int | None = None
    make: str | None = None
    model: str | None = None
    trim_label: str | None = None
    body_class: str | None = None
    drivetrain: str | None = None
    fuel_type: str | None = None
    manufacturer_name: str | None = None
    vpic_decoded: bool = False
    vpic_payload_json: Dict[str, Any] = Field(default_factory=dict)
    fueleconomy_vehicle_id: str | None = None
    confidence: str = "low"
    unresolved_fields_json: List[str] = Field(default_factory=list)
    created_at: datetime | None = None


class MsrpResolutionOut(BaseModel):
    id: int | None = None
    vehicle_identity_snapshot_id: int | None = None
    base_msrp: float | None = None
    factory_options_total: float | None = None
    destination_charge: float | None = None
    monroney_total_price: float | None = None
    credit_program_msrp: float | None = None
    displayed_dealer_msrp: float | None = None
    source_rank: int = 4
    source_type: str = "trim_estimate"
    vin_specific: bool = False
    confidence: str = "low"
    mismatches_json: List[str] = Field(default_factory=list)
    raw_source_refs_json: List[Dict[str, Any] | str] = Field(default_factory=list)
    created_at: datetime | None = None


class IncentiveEvaluationDto(BaseModel):
    incentive_id: str
    incentive_type: str
    label: str
    amount: float | None = None
    eligible: bool | None = None
    eligibility_reason: str | None = None
    source_type: str
    verified: bool = False
    effective_from: str | None = None
    effective_to: str | None = None


class StatePricingBreakdownDto(BaseModel):
    state_code: str
    title_fee: float | None = None
    registration_fee: float | None = None
    state_tax: float | None = None
    local_tax: float | None = None
    mandatory_non_tax_fees: float | None = None
    dealer_doc_fee_assumed: float | None = None
    fees_low_total: float | None = None
    fees_high_total: float | None = None
    missing_inputs: List[str] = Field(default_factory=list)
    missing_location_precision: bool = False
    explanation: List[str] = Field(default_factory=list)
    source_refs: List[OfficialSourceRefOut] = Field(default_factory=list)


class TargetPriceSnapshotOut(BaseModel):
    id: int | None = None
    vehicle_request_id: int | None = None
    inventory_unit_id: int | None = None
    msrp_resolution_id: int | None = None
    pricing_mode: str = "provisional"
    target_mode: str = "provisional"
    target_selling_price: float | None = None
    target_otd: float | None = None
    target_otd_low: float | None = None
    target_otd_high: float | None = None
    verified_oem_incentives_total: float | None = None
    conditional_incentives_total: float | None = None
    dealer_doc_fee_assumed: float | None = None
    title_fee: float | None = None
    registration_fee: float | None = None
    state_tax: float | None = None
    local_tax: float | None = None
    mandatory_non_tax_fees: float | None = None
    buyer_accepted_addons: float | None = None
    formula_version: str = "pricing-v1"
    confidence: str = "low"
    missing_inputs_json: List[str] = Field(default_factory=list)
    source_refs_json: List[Dict[str, Any]] = Field(default_factory=list)
    created_at: datetime | None = None


class ResolveVehicleRequest(BaseModel):
    vehicle_request_id: int | None = None
    inventory_unit_id: int | None = None
    vin: str | None = None
    stock_number: str | None = None
    year: int | None = None
    make: str | None = None
    model: str | None = None
    trim_label: str | None = None
    drivetrain: str | None = None
    listing_url: str | None = None


class ResolveVehicleResponse(BaseModel):
    identity_snapshot: VehicleIdentitySnapshotOut
    source_refs: List[OfficialSourceRefOut] = Field(default_factory=list)


class ResolveMsrpRequest(BaseModel):
    vehicle_request_id: int | None = None
    inventory_unit_id: int | None = None
    vehicle_identity_snapshot_id: int | None = None
    vin: str | None = None
    year: int | None = None
    make: str | None = None
    model: str | None = None
    trim_label: str | None = None
    base_msrp: float | None = None
    factory_options_total: float | None = None
    destination_charge: float | None = None
    monroney_total_price: float | None = None
    credit_program_msrp: float | None = None
    displayed_dealer_msrp: float | None = None
    dealer_addons_total: float | None = None
    source_type_hint: str | None = None


class ResolveMsrpResponse(BaseModel):
    msrp_resolution: MsrpResolutionOut
    source_refs: List[OfficialSourceRefOut] = Field(default_factory=list)


class ComputeTargetPriceRequest(BaseModel):
    vehicle_request_id: int | None = None
    inventory_unit_id: int | None = None
    quote_id: int | None = None
    msrp_resolution_id: int | None = None
    vehicle_identity_snapshot_id: int | None = None
    registration_state: str | None = None
    registration_county: str | None = None
    registration_zip: str | None = None
    target_otd: float | None = None
    walk_away_otd: float | None = None
    pricing_mode: str | None = None
    target_mode: str | None = None
    planned_discount: float | None = None
    verified_oem_incentives_total: float = 0
    conditional_incentives_total: float = 0
    dealer_doc_fee: float | None = None
    buyer_accepted_addons: float = 0
    mandatory_non_tax_fees: float | None = None
    local_tax_rate: float | None = None
    is_initial_registration: bool | None = None
    vehicle_weight_lbs: int | None = None
    is_zero_emission: bool | None = None


class ComputeTargetPriceResponse(BaseModel):
    target_price_snapshot: TargetPriceSnapshotOut
    state_pricing: StatePricingBreakdownDto
    incentives: List[IncentiveEvaluationDto] = Field(default_factory=list)
    source_refs: List[OfficialSourceRefOut] = Field(default_factory=list)
    explanation: List[str] = Field(default_factory=list)


class PricePlanOut(BaseModel):
    vehicle_request_id: int
    vehicle_identity_snapshot: VehicleIdentitySnapshotOut | None = None
    msrp_resolution: MsrpResolutionOut | None = None
    target_price_snapshot: TargetPriceSnapshotOut | None = None
    state_pricing: StatePricingBreakdownDto | None = None
    incentives: List[IncentiveEvaluationDto] = Field(default_factory=list)
    source_refs: List[OfficialSourceRefOut] = Field(default_factory=list)
    latest_quote_id: int | None = None
    explanation: List[str] = Field(default_factory=list)


class VehicleRequestCreate(BaseModel):
    buyer_id: int | None = None
    public_audit_session_id: str | None = None
    purchase_state: str | None = Field(default=None, min_length=2, max_length=2)
    search_city: str | None = Field(default=None, max_length=80)
    registration_zip: str | None = Field(default=None, max_length=10)
    registration_county: str | None = Field(default=None, max_length=80)
    registration_state: str | None = Field(default=None, min_length=2, max_length=2)
    year_range: str
    make: str
    model: str
    trim: str | None = None
    drivetrain: Optional[str] = None
    color_preferences: List[str] = Field(default_factory=list)
    option_constraints: List[str] = Field(default_factory=list)
    msrp_cap: float | None = None
    target_otd: float | None = None
    walk_away_otd: float | None = None
    finance_mode: FinanceMode | None = None
    pricing_mode: str | None = None
    target_mode: str | None = None
    pricing_confidence: str | None = None
    radius_miles: int | None = Field(default=None, ge=1, le=1000)
    buyer_sms_phone: str | None = None
    sms_opt_in: bool = False
    sms_opt_in_text_version: str | None = None
    sms_opt_in_source_path: str | None = None
    notes: str | None = None

    @model_validator(mode="after")
    def validate_walk_away(self) -> "VehicleRequestCreate":
        if (
            self.walk_away_otd is not None
            and self.target_otd is not None
            and self.walk_away_otd < self.target_otd
        ):
            raise ValueError("Walk-away OTD must be greater than or equal to Target OTD.")
        return self


class VehicleRequestPatch(BaseModel):
    purchase_state: str | None = Field(default=None, min_length=2, max_length=2)
    search_city: str | None = Field(default=None, max_length=80)
    registration_zip: str | None = Field(default=None, max_length=10)
    registration_county: str | None = Field(default=None, max_length=80)
    registration_state: str | None = Field(default=None, min_length=2, max_length=2)
    year_range: str | None = None
    make: str | None = None
    model: str | None = None
    trim: str | None = None
    drivetrain: str | None = None
    color_preferences: List[str] | None = None
    option_constraints: List[str] | None = None
    msrp_cap: float | None = None
    target_otd: float | None = None
    walk_away_otd: float | None = None
    finance_mode: FinanceMode | None = None
    radius_miles: int | None = Field(default=None, ge=1, le=1000)
    notes: str | None = None

    @model_validator(mode="after")
    def validate_walk_away(self) -> "VehicleRequestPatch":
        if self.walk_away_otd is not None and self.target_otd is not None and self.walk_away_otd < self.target_otd:
            raise ValueError("Walk-away OTD must be greater than or equal to Target OTD.")
        return self

class VehicleRequestOut(VehicleRequestCreate):
    id: int
    status: RequestStatus
    sms_opt_in_timestamp: datetime | None = None
    sms_opt_in_ip: str | None = None
    sms_opt_in_user_agent: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    model_config = ConfigDict(from_attributes=True)


class VehicleRequestSummaryOut(VehicleRequestOut):
    dealers_contacted: int = 0
    best_otd: float | None = None
    best_clean_otd: float | None = None


class InventoryUnitOut(BaseModel):
    id: int
    dealer_id: int
    year_range: str | None = None
    make: str | None = None
    model: str | None = None
    trim: str | None = None
    drivetrain: str | None = None
    vin: str | None = None
    stock_number: str | None = None
    msrp: float | None = None
    base_msrp: float | None = None
    factory_options_total: float | None = None
    destination_charge: float | None = None
    monroney_total_price: float | None = None
    credit_program_msrp: float | None = None
    displayed_dealer_msrp: float | None = None
    msrp_source_rank: int | None = None
    msrp_source_type: str | None = None
    msrp_vin_specific: bool | None = None
    msrp_confidence: str | None = None
    msrp_last_verified_at: datetime | None = None
    advertised_price: float | None = None
    listing_url: str | None = None
    availability_status: str | None = None
    source: str | None = None
    source_metadata: Dict[str, Any] = Field(default_factory=dict)
    first_seen_at: datetime | None = None
    last_seen_at: datetime | None = None


class SourcingJobCreate(BaseModel):
    radius_miles: int = Field(default=50, ge=1, le=1000)
    sources: List[str] = Field(default_factory=lambda: ["licensed_api"])
    max_candidates: int = Field(default=25, ge=1, le=100)
    new_only: bool = True


class SourcingJobOut(BaseModel):
    sourcing_job_id: int
    status: str
    created_snapshots: int = 0


class InventorySourceOut(BaseModel):
    id: int
    source_type: str
    provider_name: str
    base_url: str | None = None
    domain: str | None = None
    terms_review_status: str = "unknown"
    robots_status: str = "unknown"


class InventorySnapshotOut(BaseModel):
    id: int
    vehicle_request_id: int
    dealer_id: int | None = None
    inventory_unit_id: int | None = None
    source_id: int
    source_url: str
    observed_at: datetime | None = None
    freshness_hours: float = 0
    year: int | None = None
    make: str | None = None
    model: str | None = None
    trim: str | None = None
    condition: str = "new"
    vin: str | None = None
    stock_number: str | None = None
    msrp: float | None = None
    advertised_price: float | None = None
    dealer_discount: float | None = None
    incentives_total: float | None = None
    doc_fee: float | None = None
    availability_status: str = "unknown"
    exterior_color: str | None = None
    interior_color: str | None = None
    drivetrain: str | None = None
    engine: str | None = None
    transmission: str | None = None
    extraction_confidence: float = 0
    inventory_confidence_score: float = 0
    conflict_flags_json: List[str] = Field(default_factory=list)
    created_at: datetime | None = None


class MarketGapSummaryOut(BaseModel):
    market_comparable_set_id: int | None = None
    comparable_count: int = 0
    dealer_count: int = 0
    median_advertised_price: float | None = None
    target_price_gap: float | None = None
    confidence_score: float = 0
    allowed_claim_level: str = "none"


class InventoryCandidateOut(BaseModel):
    inventory_snapshot_id: int
    dealer: Dict[str, Any] | None = None
    vin: str | None = None
    stock_number: str | None = None
    year: int | None = None
    make: str | None = None
    model: str | None = None
    trim: str | None = None
    advertised_price: float | None = None
    msrp: float | None = None
    availability_status: str = "unknown"
    freshness_hours: float = 0
    inventory_confidence_score: float = 0
    market_gap_summary: MarketGapSummaryOut | None = None
    source_badge: str
    policy_status: str = "pending"
    can_use_for_outreach: bool = False


class MarketComparableCreate(BaseModel):
    radius_miles: int | None = Field(default=None, ge=1, le=1000)
    comparables: List[Dict[str, Any]] = Field(default_factory=list)


class MarketComparableSetOut(BaseModel):
    market_comparable_set_id: int
    comparable_count: int
    dealer_count: int
    median_advertised_price: float | None = None
    median_msrp: float | None = None
    median_discount_from_msrp: float | None = None
    target_price_gap: float | None = None
    target_discount_gap: float | None = None
    confidence_score: float
    allowed_claim_level: str


class BootstrapInventoryHookRequest(BaseModel):
    vehicle_request_id: int
    dealer_id: int
    inventory_snapshot_id: int
    market_comparable_set_id: int | None = None
    preferred_hook_type: str = "stock_specific"
    create_conversation: bool = True


class OutreachHookOut(BaseModel):
    conversation_id: int | None = None
    message_id: int | None = None
    outreach_hook_id: int
    policy_status: str
    subject: str
    body_text: str
    hook_type: str
    claim_level: str
    reasons: List[str] = Field(default_factory=list)


class RequestCoverageDealerOut(BaseModel):
    dealer: Dict[str, Any]
    within_search_area: bool
    approximate_distance_miles: float | None = None
    inventory_match_count: int = 0
    inventory_units: list[InventoryUnitOut] = Field(default_factory=list)
    conversation_id: int | None = None
    outreach_status: str
    latest_sent_at: datetime | None = None
    last_activity_at: datetime | None = None
    quote_count: int = 0
    status_reason: str | None = None
    contact_email_available: bool = False
    contact_discovery_attempt_count: int = 0
    contact_discovery_status: str | None = None
    contact_discovery_attempt_id: int | None = None
    contact_discovery_last_attempt_at: datetime | None = None
    contact_discovery_failure_reason: str | None = None
    contact_discovery_chat_opened: bool = False
    contact_discovery_sent_prompt_count: int = 0
    contact_discovery_dealer_reply_count: int = 0
    contact_discovery_available: bool = False
    voice_attempt_count: int = 0
    voice_last_attempt_at: datetime | None = None
    voice_status: str | None = None
    voice_result: str | None = None


class RequestCoverageOut(BaseModel):
    purchase_state: str | None = None
    search_city: str | None = None
    radius_miles: int | None = None
    search_expanded: bool = False
    total_matching_dealers: int = 0
    in_search_area_dealers: int = 0
    exact_inventory_dealers: int = 0
    dealers_contacted: int = 0
    eligible_email_dealers: int = 0
    dealers_missing_email: int = 0
    plan_tier: str | None = None
    plan_max_dealer_outreach: int = 0
    remaining_outreach_slots: int = 0
    coverage_capped: bool = False
    contact_discovery_queued: int = 0
    contact_discovery_attempts_started: int = 0
    contact_discovery_successes: int = 0
    dealers: list[RequestCoverageDealerOut] = Field(default_factory=list)


class AutopilotReadinessChecklistItemOut(BaseModel):
    key: str
    label: str
    status: str
    required: bool = True
    message: str
    value: float | str | None = None


class AutopilotActivationPaymentGateOut(BaseModel):
    activation_payment_id: int | None = None
    provider: str = "stripe"
    status: str = "not_started"
    label: str = "Not started"
    mode: str = "disabled"
    amount_cents: int | None = None
    amount_label: str | None = None
    currency: str = "usd"
    beta_policy_version: str = "founding-autopilot-beta-v1"
    required_for_live_outreach: bool = True
    eligible_for_live_outreach: bool = False
    pilot_contract_payment_review_required: bool = False
    payment_hold_reason: str | None = None
    checkout_expiration_requires_review: bool = False
    internal_comp_activation: bool = False
    revenue_eligible: bool = True
    payment_collected: bool = False
    checkout_available: bool = False
    checkout_url: str | None = None
    refund_or_credit_window_hours: int | None = None
    refund_or_credit_window_ends_at: str | None = None
    refund_credit_eligibility_status: str = "not_evaluated"
    refund_credit_basis: Dict[str, Any] = Field(default_factory=dict)
    eligibility_checked_at: str | None = None
    stripe_gate_enabled: bool = False
    stripe_runtime_configured: bool = False
    external_provider_called: bool = False
    updated_at: str | None = None
    policy_summary: Dict[str, Any] = Field(default_factory=dict)


class AutopilotActivationCheckoutRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AutopilotCompActivationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason_code: Literal["provider_canary"] = "provider_canary"


class AutopilotInternalCanaryPlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    recipient: str = Field(min_length=6, max_length=254)


class AutopilotActivationCheckoutOut(BaseModel):
    payment_gate: AutopilotActivationPaymentGateOut
    checkout_url: str | None = None
    checkout_available: bool = False
    external_provider_called: bool = False
    blocked_reasons: list[str] = Field(default_factory=list)


class AutopilotStripeWebhookOut(BaseModel):
    processed: bool
    reason: str
    payment_gate: AutopilotActivationPaymentGateOut | None = None


class CheckoutSessionCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    package_id: str = Field(min_length=1, max_length=80)
    idempotency_key: str = Field(min_length=8, max_length=200)
    vehicle_request_id: int | None = Field(default=None, gt=0)


class PurchaseOut(BaseModel):
    id: int
    buyer_id: int
    vehicle_request_id: int | None = None
    package_id: str
    package_catalog_version: str
    package_snapshot: Dict[str, Any] = Field(default_factory=dict)
    scope_type: str
    provider: str
    status: str
    entitlement_status: str
    mode: str
    amount_cents: int
    currency: str
    checkout_url: str | None = None
    checkout_created_at: datetime | None = None
    paid_at: datetime | None = None
    expired_at: datetime | None = None
    failed_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class PurchaseCheckoutStatusOut(BaseModel):
    id: int
    package_id: str
    status: str
    entitlement_status: str


class CheckoutSessionOut(BaseModel):
    purchase: PurchaseOut
    checkout_url: str | None = None
    checkout_available: bool = False
    external_provider_called: bool = False
    reused: bool = False


class PurchaseStripeWebhookOut(BaseModel):
    processed: bool
    reason: str
    purchase: PurchaseOut | None = None


class AutopilotIdentityGateOut(BaseModel):
    buyer_identity_verification_id: int | None = None
    provider: str = "stripe_identity"
    identity_status: str = "not_started"
    label: str = "Not started"
    stripe_verification_session_id: str | None = None
    stripe_verification_flow_id: str | None = None
    email_verified: bool = False
    phone_verified: bool = False
    sms_consent_status: str = "not_set"
    sms_consent_decided: bool = False
    autopilot_terms_accepted: bool = False
    autopilot_activation_allowed: bool = False
    identity_release_allowed: bool = False
    session_available: bool = False
    stripe_identity_enabled: bool = False
    stripe_runtime_configured: bool = False
    mode: str = "disabled"
    last_error_code: str | None = None
    verified_at: str | None = None
    updated_at: str | None = None
    blocked_reasons: list[str] = Field(default_factory=list)
    high_risk_blocked_reasons: list[str] = Field(default_factory=list)


class StripeIdentityVerificationSessionRequest(BaseModel):
    vehicle_request_id: int
    return_url: str | None = Field(default=None, max_length=1000)


class StripeIdentityVerificationSessionOut(BaseModel):
    identity_gate: AutopilotIdentityGateOut
    verification_url: str | None = None
    verification_available: bool = False
    external_provider_called: bool = False
    blocked_reasons: list[str] = Field(default_factory=list)


class StripeIdentityStatusOut(BaseModel):
    vehicle_request_id: int | None = None
    identity_gate: AutopilotIdentityGateOut


class StripeIdentityWebhookOut(BaseModel):
    processed: bool
    reason: str
    identity_gate: AutopilotIdentityGateOut | None = None


class BuyerPhoneContactMethodRequest(BaseModel):
    vehicle_request_id: int | None = None
    phone: str = Field(min_length=7, max_length=32)


class BuyerPhoneContactMethodOut(BaseModel):
    contact_method_id: int
    buyer_id: int
    vehicle_request_id: int | None = None
    contact_type: str
    status: str
    value_last4: str | None = None
    verified: bool = False
    verified_source: str | None = None
    updated_at: str | None = None


class BuyerSmsConsentRequest(BaseModel):
    vehicle_request_id: int
    status: Literal["opted_in", "declined", "revoked"]
    phone: str | None = Field(default=None, max_length=32)
    source_path: str | None = Field(default=None, max_length=500)


class BuyerSmsConsentOut(BaseModel):
    consent_id: int
    buyer_id: int
    vehicle_request_id: int
    channel: str = "sms"
    purpose: str = "autopilot_status"
    status: str
    contact_method_id: int | None = None
    consent_text_version: str | None = None
    updated_at: str | None = None
    identity_gate: AutopilotIdentityGateOut


class BuyerSmsWebhookOut(BaseModel):
    status: str
    message_id: int | None = None


class AutopilotActivationSummaryOut(BaseModel):
    id: int
    vehicle_request_id: int
    buyer_id: int
    status: str
    requested_at: datetime | None = None
    blocked_reason: str | None = None
    kickoff_plan_prepared: bool = False
    payment_gate: AutopilotActivationPaymentGateOut = Field(default_factory=AutopilotActivationPaymentGateOut)
    identity_gate: AutopilotIdentityGateOut = Field(default_factory=AutopilotIdentityGateOut)


class AutopilotReadinessOut(BaseModel):
    vehicle_request_id: int
    ready: bool
    status: str
    checklist: list[AutopilotReadinessChecklistItemOut] = Field(default_factory=list)
    blocking_reasons: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    recommended_next_action: str
    activation_requested: bool = False
    activation: AutopilotActivationSummaryOut | None = None


class AutopilotActivationRequestOut(BaseModel):
    id: int
    buyer_id: int
    vehicle_request_id: int
    status: str
    readiness_snapshot_json: Dict[str, Any] = Field(default_factory=dict)
    requested_at: datetime | None = None
    requested_by_buyer_id: int | None = None
    reviewed_at: datetime | None = None
    reviewed_by_operator_id: int | None = None
    kickoff_plan_json: Dict[str, Any] = Field(default_factory=dict)
    blocked_reason: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    buyer_summary: Dict[str, Any] = Field(default_factory=dict)
    vehicle_request_summary: Dict[str, Any] = Field(default_factory=dict)
    payment_gate: AutopilotActivationPaymentGateOut = Field(default_factory=AutopilotActivationPaymentGateOut)
    identity_gate: AutopilotIdentityGateOut = Field(default_factory=AutopilotIdentityGateOut)


class AutopilotActivationStatusOut(BaseModel):
    vehicle_request_id: int
    activation: AutopilotActivationRequestOut | None = None


class AutopilotAuthorizationOut(BaseModel):
    vehicle_request_id: int
    authorization_status: str
    approval_gate_id: int | None = None
    approval_gate_status: str | None = None
    activation_request_id: int | None = None
    draft_summary: Dict[str, Any] = Field(default_factory=dict)
    scope_summary: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime | None = None
    decided_at: datetime | None = None
    buyer_safe_explanation: str


class AutopilotOutreachPlanDealerOut(BaseModel):
    dealer_id: int
    dealer_name: str
    recommended_order: int
    channel: str
    recipient: str
    subject: str
    body: str


class AutopilotOutreachPlanOut(BaseModel):
    vehicle_request_id: int
    activation_request_id: int | None = None
    outreach_run_id: int | None = None
    target_set_id: int | None = None
    envelope_set_id: int | None = None
    plan_status: str
    approval_gate_id: int | None = None
    approval_gate_status: str | None = None
    target_otd: float | None = None
    walk_away_otd: float | None = None
    dealer_count: int = 0
    dealers: list[AutopilotOutreachPlanDealerOut] = Field(
        default_factory=list
    )
    dispatch_status: str | None = None
    dispatch_count: int = 0
    queued_for_dispatch: bool = False
    network_delivery: bool = False
    external_provider_called: bool = False
    buyer_safe_explanation: str
    created_at: datetime | None = None
    decided_at: datetime | None = None


class AutopilotPreflightReportOut(BaseModel):
    id: int
    buyer_id: int
    vehicle_request_id: int
    activation_request_id: int
    approval_gate_id: int | None = None
    status: str
    readiness_snapshot_json: Dict[str, Any] = Field(default_factory=dict)
    kickoff_draft_snapshot_json: Dict[str, Any] = Field(default_factory=dict)
    authorization_snapshot_json: Dict[str, Any] = Field(default_factory=dict)
    channel_health_snapshot_json: Dict[str, Any] = Field(default_factory=dict)
    policy_decision_json: Dict[str, Any] = Field(default_factory=dict)
    recommended_first_channel: str | None = None
    blocked_reasons_json: list[str] = Field(default_factory=list)
    warnings_json: list[str] = Field(default_factory=list)
    forbidden_side_effects_confirmed: bool = False
    side_effect_counts_json: Dict[str, Any] = Field(default_factory=dict)
    created_by_operator_id: int | None = None
    created_at: datetime | None = None


class AutopilotExecutionReadinessChecklistItemOut(BaseModel):
    key: str
    label: str
    status: str
    blocking: bool
    summary: str
    source_entity_type: str | None = None
    source_entity_id: int | str | None = None


class AutopilotExecutionReadinessOut(BaseModel):
    activation_request_id: int
    vehicle_request_id: int
    staged_run_id: int | None = None
    status: str
    ready: bool
    blocking_reasons: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    checklist: list[AutopilotExecutionReadinessChecklistItemOut] = Field(default_factory=list)
    recommended_next_action: str
    generated_at: str
    outreach_triggered: bool = False
    forbidden_side_effects_confirmed: bool = False


class AutopilotFinalOutreachReadinessOut(BaseModel):
    activation_request_id: int
    vehicle_request_id: int
    staged_run_id: int
    status: str
    ready: bool
    blocking_reasons: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    checklist: list[AutopilotExecutionReadinessChecklistItemOut] = Field(default_factory=list)
    recommended_next_action: str
    generated_at: str
    outreach_triggered: bool = False
    forbidden_side_effects_confirmed: bool = False
    side_effect_counts: Dict[str, Any] = Field(default_factory=dict)
    summary: Dict[str, Any] = Field(default_factory=dict)


class AutopilotActivationListItemOut(BaseModel):
    id: int
    buyer_id: int
    vehicle_request_id: int
    status: str
    requested_at: datetime | None = None
    reviewed_at: datetime | None = None
    blocked_reason: str | None = None
    ready: bool = False
    blocking_reason_count: int = 0
    warning_count: int = 0
    kickoff_plan_prepared: bool = False
    buyer_summary: Dict[str, Any] = Field(default_factory=dict)
    vehicle_request_summary: Dict[str, Any] = Field(default_factory=dict)
    payment_gate: AutopilotActivationPaymentGateOut = Field(default_factory=AutopilotActivationPaymentGateOut)


class AutopilotLiveExecutionGateOut(BaseModel):
    outreach_run_id: int
    activation_request_id: int
    vehicle_request_id: int
    status: str
    ready: bool
    blocking_reasons: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    payment_gate: AutopilotActivationPaymentGateOut
    identity_gate: AutopilotIdentityGateOut
    final_readiness: Dict[str, Any] = Field(default_factory=dict)
    requested_channels: list[str] = Field(default_factory=list)
    live_outreach_enabled: bool = False
    global_kill_switch: bool = True
    internal_canary_enabled: bool = False
    allowed_states: list[str] = Field(default_factory=list)
    allowed_channels: list[str] = Field(default_factory=list)
    channel_live_flags: Dict[str, bool] = Field(default_factory=dict)
    external_provider_called: bool = False
    outbound_record_created: bool = False
    outreach_triggered: bool = False
    idempotency_key: str
    recommended_next_action: str


class AutopilotQuoteYieldGroupOut(BaseModel):
    dimension: str
    value: str
    dealer_targets_attempted: int = 0
    first_response_count: int = 0
    itemized_quote_count: int = 0
    usable_quote_count: int = 0
    no_response_after_deadline_count: int = 0
    bounced_email_count: int = 0
    blocked_webform_count: int = 0
    chat_failed_or_unavailable_count: int = 0
    sms_opt_out_or_blocked_count: int = 0
    voice_blocked_no_consent_or_no_answer_count: int = 0
    refund_or_credit_eligible_count: int = 0
    first_response_rate: float = 0.0
    quote_yield_rate: float = 0.0
    usable_quote_yield_rate: float = 0.0
    average_first_response_hours: float | None = None
    average_clean_otd_delta_vs_first_comparable: float | None = None


class AutopilotQuoteYieldSummaryOut(BaseModel):
    summary_version: str
    since: datetime
    until: datetime
    refund_or_credit_window_hours: int
    dealer_targets_attempted: int = 0
    first_response_count: int = 0
    itemized_quote_count: int = 0
    usable_quote_count: int = 0
    no_response_after_deadline_count: int = 0
    bounced_email_count: int = 0
    blocked_webform_count: int = 0
    chat_failed_or_unavailable_count: int = 0
    sms_opt_out_or_blocked_count: int = 0
    voice_blocked_no_consent_or_no_answer_count: int = 0
    refund_or_credit_eligible_count: int = 0
    first_response_rate: float = 0.0
    quote_yield_rate: float = 0.0
    usable_quote_yield_rate: float = 0.0
    average_first_response_hours: float | None = None
    average_clean_otd_delta_vs_first_comparable: float | None = None
    channel_attempts: Dict[str, int] = Field(default_factory=dict)
    quote_count_per_run: Dict[str, int] = Field(default_factory=dict)
    dealer_tactic_tags: Dict[str, int] = Field(default_factory=dict)
    refund_or_credit_eligible_payment_ids: list[int] = Field(default_factory=list)
    groups: Dict[str, list[AutopilotQuoteYieldGroupOut]] = Field(default_factory=dict)
    methodology: Dict[str, Any] = Field(default_factory=dict)


class AutopilotKickoffPlanOut(BaseModel):
    activation: AutopilotActivationRequestOut
    plan: Dict[str, Any] = Field(default_factory=dict)


class AutopilotPreflightRunOut(BaseModel):
    activation: AutopilotActivationRequestOut
    report: AutopilotPreflightReportOut


class AutopilotOutreachRunOut(BaseModel):
    id: int
    buyer_id: int
    vehicle_request_id: int
    activation_request_id: int
    preflight_report_id: int
    approval_gate_id: int | None = None
    status: str
    idempotency_key: str
    recommended_first_channel: str | None = None
    kickoff_draft_snapshot_json: Dict[str, Any] = Field(default_factory=dict)
    preflight_snapshot_json: Dict[str, Any] = Field(default_factory=dict)
    authorization_snapshot_json: Dict[str, Any] = Field(default_factory=dict)
    dealer_channel_plan_json: Dict[str, Any] = Field(default_factory=dict)
    policy_decision_json: Dict[str, Any] = Field(default_factory=dict)
    forbidden_side_effects_confirmed: bool = False
    side_effect_counts_json: Dict[str, Any] = Field(default_factory=dict)
    staged_by_operator_id: int | None = None
    staged_at: datetime | None = None
    expires_at: datetime | None = None
    cancelled_at: datetime | None = None
    cancel_reason: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None


class AutopilotOutreachRunStageOut(BaseModel):
    activation: AutopilotActivationRequestOut
    run: AutopilotOutreachRunOut


class AutopilotOutreachRunCancelRequest(BaseModel):
    cancel_reason: str = Field(min_length=3, max_length=500)


class AutopilotOutreachRunLifecycleOut(BaseModel):
    activation: AutopilotActivationRequestOut | None = None
    run: AutopilotOutreachRunOut
    result: Dict[str, Any] = Field(default_factory=dict)


class AutopilotDealerTargetOut(BaseModel):
    id: int
    target_set_id: int
    dealer_id: int | None = None
    dealer_name: str
    channel: str
    recommended_order: int
    status: str
    route_priority: int | None = None
    trust_score: float | None = None
    launch_eligibility_status: str | None = None
    contact_point_id: int | None = None
    contact_evidence_summary_json: Dict[str, Any] = Field(default_factory=dict)
    blocking_reasons_json: list[str] = Field(default_factory=list)
    warnings_json: list[str] = Field(default_factory=list)
    metadata_json: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime | None = None


class AutopilotDealerTargetSetOut(BaseModel):
    id: int
    buyer_id: int
    vehicle_request_id: int
    activation_request_id: int
    outreach_run_id: int
    status: str
    idempotency_key: str
    source: str
    strategy_version: str
    target_count: int = 0
    included_target_count: int = 0
    blocked_target_count: int = 0
    review_required_target_count: int = 0
    missing_context_target_count: int = 0
    side_effect_counts_json: Dict[str, Any] = Field(default_factory=dict)
    forbidden_side_effects_confirmed: bool = False
    created_by_operator_id: int | None = None
    buyer_review_status: str = "not_requested"
    approval_gate_id: int | None = None
    approval_gate_status: str | None = None
    approval_gate_summary: str | None = None
    buyer_review_requested_at: datetime | None = None
    buyer_review_decided_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    targets: list[AutopilotDealerTargetOut] = Field(default_factory=list)


class AutopilotDealerTargetSetReviewOut(BaseModel):
    review_status: str
    approval_gate_id: int | None = None
    approval_gate_status: str | None = None
    target_set_id: int | None = None
    activation_request_id: int | None = None
    outreach_run_id: int | None = None
    vehicle_request_id: int
    target_count: int = 0
    included_target_count: int = 0
    blocked_target_count: int = 0
    review_required_target_count: int = 0
    missing_context_target_count: int = 0
    recommended_channels: list[str] = Field(default_factory=list)
    forbidden_side_effects: list[str] = Field(default_factory=list)
    buyer_safe_explanation: str
    targets: list[AutopilotDealerTargetOut] = Field(default_factory=list)
    created_at: datetime | None = None
    decided_at: datetime | None = None


class AutopilotTargetEnvelopeOut(BaseModel):
    id: int
    envelope_set_id: int
    target_id: int
    dealer_id: int | None = None
    dealer_name: str
    channel: str
    status: str
    subject_preview: str | None = None
    body_preview: str | None = None
    webform_preview: str | None = None
    template_id: str | None = None
    template_version: str | None = None
    draft_fingerprint: str | None = None
    policy_decision_json: Dict[str, Any] = Field(default_factory=dict)
    launch_eligibility_status: str | None = None
    blocking_reasons_json: list[str] = Field(default_factory=list)
    warnings_json: list[str] = Field(default_factory=list)
    metadata_json: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime | None = None


class AutopilotTargetEnvelopeSetOut(BaseModel):
    id: int
    buyer_id: int
    vehicle_request_id: int
    activation_request_id: int
    outreach_run_id: int
    target_set_id: int
    target_review_gate_id: int | None = None
    status: str
    idempotency_key: str
    envelope_count: int = 0
    prepared_count: int = 0
    blocked_count: int = 0
    missing_context_count: int = 0
    side_effect_counts_json: Dict[str, Any] = Field(default_factory=dict)
    forbidden_side_effects_confirmed: bool = False
    created_by_operator_id: int | None = None
    buyer_review_status: str = "not_requested"
    approval_gate_id: int | None = None
    approval_gate_status: str | None = None
    approval_gate_summary: str | None = None
    buyer_review_requested_at: datetime | None = None
    buyer_review_decided_at: datetime | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    envelopes: list[AutopilotTargetEnvelopeOut] = Field(default_factory=list)


class AutopilotTargetEnvelopeReviewOut(BaseModel):
    review_status: str
    approval_gate_id: int | None = None
    approval_gate_status: str | None = None
    envelope_set_id: int | None = None
    target_set_id: int | None = None
    activation_request_id: int | None = None
    outreach_run_id: int | None = None
    vehicle_request_id: int
    envelope_count: int = 0
    prepared_count: int = 0
    blocked_count: int = 0
    missing_context_count: int = 0
    forbidden_side_effects: list[str] = Field(default_factory=list)
    buyer_safe_explanation: str
    envelopes: list[AutopilotTargetEnvelopeOut] = Field(default_factory=list)
    created_at: datetime | None = None
    decided_at: datetime | None = None


class AutopilotExecutionProviderCapabilitiesOut(BaseModel):
    name: str
    contract_version: str
    adapter_kind: str
    registered: bool = False
    enabled: bool = False
    supported_channels: list[str] = Field(default_factory=list)
    required_inputs: list[str] = Field(default_factory=list)
    forbidden_side_effects: list[str] = Field(default_factory=list)
    live_outbound_enabled: bool = False
    external_provider_enabled: bool = False
    creates_outbound_records: bool = False
    disclosure: str | None = None


class AutopilotExecutionProviderResultOut(BaseModel):
    provider_name: str
    provider_contract_version: str
    adapter: str
    status: str
    allowed: bool = False
    reason: str
    capabilities: AutopilotExecutionProviderCapabilitiesOut
    provider_registered: bool = False
    provider_enabled: bool = False
    live_outbound_enabled: bool = False
    external_provider_enabled: bool = False
    creates_outbound_records: bool = False
    supported_channels: list[str] = Field(default_factory=list)
    required_inputs: list[str] = Field(default_factory=list)
    required_inputs_missing: list[str] = Field(default_factory=list)
    forbidden_side_effects: list[str] = Field(default_factory=list)
    would_prepare_channel: str | None = None
    would_reference_template_id: str | None = None
    would_reference_fingerprint: str | None = None
    external_provider_called: bool = False
    outbound_record_created: bool = False
    forbidden_side_effects_confirmed: bool = True
    audit_payload: Dict[str, Any] = Field(default_factory=dict)


class AutopilotExecutionProviderRegistryOut(BaseModel):
    contract_version: str
    providers: list[AutopilotExecutionProviderCapabilitiesOut] = Field(default_factory=list)
    registered_provider_names: list[str] = Field(default_factory=list)
    live_outbound_enabled: bool = False
    external_provider_enabled: bool = False
    creates_outbound_records: bool = False
    validation_only: bool = True


class AutopilotExecutionProviderApprovalChecklistItemOut(BaseModel):
    key: str
    label: str
    status: str
    required: bool = True
    summary: str


class AutopilotExecutionProviderApprovalPacketOut(BaseModel):
    packet_version: str
    manifest_version: str
    provider_name: str
    provider_label: str
    channel_family: str
    adapter_kind: str
    approval_status: str
    registration_approved: bool = False
    reason: str
    requested_channels: list[str] = Field(default_factory=list)
    required_evidence: list[AutopilotExecutionProviderApprovalChecklistItemOut] = Field(default_factory=list)
    approval_blockers: list[str] = Field(default_factory=list)
    operator_review_notes: list[str] = Field(default_factory=list)
    next_review_step: str
    read_only: bool = True
    non_executing: bool = True
    live_outbound_enabled: bool = False
    external_provider_enabled: bool = False
    creates_outbound_records: bool = False
    manifest_entry: Dict[str, Any] = Field(default_factory=dict)


class AutopilotExecutionProviderApprovalPacketListOut(BaseModel):
    packet_version: str
    manifest_version: str
    packets: list[AutopilotExecutionProviderApprovalPacketOut] = Field(default_factory=list)
    approved_provider_names: list[str] = Field(default_factory=list)
    blocked_provider_names: list[str] = Field(default_factory=list)
    read_only: bool = True
    non_executing: bool = True
    live_outbound_enabled: bool = False
    external_provider_enabled: bool = False
    creates_outbound_records: bool = False


class AutopilotExecutionProviderApprovalEvidenceCreateRequest(BaseModel):
    provider_name: str = Field(min_length=1, max_length=64)
    checklist_key: str = Field(min_length=1, max_length=128)
    status: str = Field(default="submitted", min_length=1, max_length=32)
    note: str | None = Field(default=None, max_length=2000)
    source_ref: str | None = Field(default=None, max_length=512)


class AutopilotExecutionProviderApprovalEvidenceOut(BaseModel):
    id: int
    provider_name: str
    checklist_key: str
    status: str
    note: str | None = None
    source_ref: str | None = None
    reviewer: str
    reviewer_operator_id: int | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    live_outbound_enabled: bool = False
    external_provider_called: bool = False
    outbound_record_created: bool = False


class AutopilotExecutionProviderApprovalEvidenceListOut(BaseModel):
    provider_name: str | None = None
    evidence: list[AutopilotExecutionProviderApprovalEvidenceOut] = Field(default_factory=list)
    read_only: bool = False
    non_executing: bool = True
    live_outbound_enabled: bool = False
    external_provider_enabled: bool = False
    creates_outbound_records: bool = False
    external_provider_called: bool = False
    outbound_record_created: bool = False


class AutopilotExecutionProviderApprovalValidationItemOut(BaseModel):
    key: str
    label: str
    status: str
    required: bool = True
    passed: bool = False
    blocking: bool = True
    summary: str
    source: str
    evidence: list[AutopilotExecutionProviderApprovalEvidenceOut] = Field(default_factory=list)


class AutopilotExecutionProviderApprovalValidationOut(BaseModel):
    validation_version: str
    manifest_version: str
    packet_version: str
    provider_name: str
    provider_label: str
    approval_status: str
    approved_for_registration: bool = False
    ready_for_approval_review: bool = False
    evidence_score: int
    evidence_score_max: int
    evidence_score_percent: float
    missing_required_count: int
    required_evidence: list[AutopilotExecutionProviderApprovalValidationItemOut] = Field(default_factory=list)
    evidence_records: list[AutopilotExecutionProviderApprovalEvidenceOut] = Field(default_factory=list)
    blockers: list[str] = Field(default_factory=list)
    recommendation: str
    read_only: bool = True
    non_executing: bool = True
    live_outbound_enabled: bool = False
    external_provider_enabled: bool = False
    creates_outbound_records: bool = False
    external_provider_called: bool = False
    outbound_record_created: bool = False


class AutopilotExecutionProviderApprovalValidationListOut(BaseModel):
    validation_version: str
    manifest_version: str
    packet_version: str
    validations: list[AutopilotExecutionProviderApprovalValidationOut] = Field(default_factory=list)
    read_only: bool = True
    non_executing: bool = True
    live_outbound_enabled: bool = False
    external_provider_enabled: bool = False
    creates_outbound_records: bool = False
    external_provider_called: bool = False
    outbound_record_created: bool = False


class AutopilotExecutionProviderValidateRequest(BaseModel):
    provider_name: str = Field(default="noop", min_length=1, max_length=64)
    target_envelope_id: int | None = None
    channel: str | None = Field(default=None, max_length=64)
    template_id: str | None = Field(default=None, max_length=128)
    template_version: str | None = Field(default=None, max_length=64)
    draft_fingerprint: str | None = Field(default=None, max_length=128)
    policy_decision: Dict[str, Any] = Field(default_factory=dict)
    launch_eligibility_status: str | None = Field(default=None, max_length=64)
    dealer_id: int | None = None
    dealer_name: str | None = Field(default=None, max_length=255)
    metadata: Dict[str, Any] = Field(default_factory=dict)


class AutopilotPreLiveRunbookItemOut(BaseModel):
    key: str
    label: str
    status: str
    blocking: bool = False
    summary: str
    source_entity_type: str | None = None
    source_entity_id: int | str | None = None
    details: Dict[str, Any] = Field(default_factory=dict)


class AutopilotPreLiveRunbookSectionOut(BaseModel):
    key: str
    label: str
    status: str
    passed: bool = False
    blocking: bool = True
    summary: str
    items: list[AutopilotPreLiveRunbookItemOut] = Field(default_factory=list)


class AutopilotPreLiveRunbookOut(BaseModel):
    generated_at: datetime
    status: str
    ready_for_go_review: bool = False
    read_only: bool = True
    non_executing: bool = True
    activation_request_id: int | None = None
    staged_run_id: int | None = None
    vehicle_request_id: int | None = None
    sections: list[AutopilotPreLiveRunbookSectionOut] = Field(default_factory=list)
    blockers: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    recommended_next_action: str
    live_outbound_enabled: bool = False
    external_provider_enabled: bool = False
    creates_outbound_records: bool = False
    external_provider_called: bool = False
    outbound_record_created: bool = False
    outreach_triggered: bool = False
    forbidden_side_effects_confirmed: bool = True
    summary: Dict[str, Any] = Field(default_factory=dict)


class AutopilotPreLiveReleaseCandidateSnapshotOut(BaseModel):
    id: int
    snapshot_key: str
    snapshot_version: str
    status: str
    ready_for_go_review: bool = False
    activation_request_id: int | None = None
    outreach_run_id: int | None = None
    staged_run_id: int | None = None
    vehicle_request_id: int | None = None
    runbook_generated_at: datetime | None = None
    snapshot_payload_json: Dict[str, Any] = Field(default_factory=dict)
    provider_registry_json: Dict[str, Any] = Field(default_factory=dict)
    approval_evidence_summary_json: Dict[str, Any] = Field(default_factory=dict)
    ci_eval_gate_summary_json: Dict[str, Any] = Field(default_factory=dict)
    final_readiness_snapshot_json: Dict[str, Any] = Field(default_factory=dict)
    noop_rehearsal_snapshot_json: Dict[str, Any] = Field(default_factory=dict)
    no_outbound_proof_json: Dict[str, Any] = Field(default_factory=dict)
    launch_eligibility_snapshot_json: Dict[str, Any] = Field(default_factory=dict)
    blockers: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    fingerprint: str
    read_only: bool = True
    immutable: bool = True
    live_outbound_enabled: bool = False
    external_provider_called: bool = False
    outbound_record_created: bool = False
    outreach_triggered: bool = False
    forbidden_side_effects_confirmed: bool = True
    created_by_operator_id: int | None = None
    created_at: datetime


class AutopilotPreLiveReleaseCandidateSnapshotListOut(BaseModel):
    snapshots: list[AutopilotPreLiveReleaseCandidateSnapshotOut] = Field(default_factory=list)
    read_only: bool = True
    non_executing: bool = True
    live_outbound_enabled: bool = False
    external_provider_called: bool = False
    outbound_record_created: bool = False


class AutopilotPreLiveReleaseCandidateSnapshotDriftItemOut(BaseModel):
    key: str
    label: str
    status: str
    severity: str = "info"
    changed: bool = False
    summary: str
    snapshot_value: Any | None = None
    current_value: Any | None = None


class AutopilotPreLiveReleaseCandidateSnapshotDriftOut(BaseModel):
    drift_check_version: str
    status: str
    drift_detected: bool
    snapshot_id: int | None = None
    snapshot_key: str | None = None
    snapshot_fingerprint: str | None = None
    current_fingerprint: str | None = None
    snapshot_state_fingerprint: str | None = None
    current_state_fingerprint: str | None = None
    state_fingerprint_match: bool = False
    snapshot_created_at: datetime | None = None
    snapshot_runbook_generated_at: datetime | None = None
    current_runbook_generated_at: datetime | None = None
    activation_request_id: int | None = None
    outreach_run_id: int | None = None
    staged_run_id: int | None = None
    vehicle_request_id: int | None = None
    items: list[AutopilotPreLiveReleaseCandidateSnapshotDriftItemOut] = Field(default_factory=list)
    blockers: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    recommended_next_action: str
    read_only: bool = True
    non_executing: bool = True
    live_outbound_enabled: bool = False
    external_provider_called: bool = False
    outbound_record_created: bool = False
    outreach_triggered: bool = False
    forbidden_side_effects_confirmed: bool = True


class AutopilotNoopExecutionItemOut(BaseModel):
    id: int
    report_id: int
    target_envelope_id: int
    dealer_id: int | None = None
    dealer_name: str
    channel: str
    status: str
    policy_decision_json: Dict[str, Any] = Field(default_factory=dict)
    launch_eligibility_status: str | None = None
    template_id: str | None = None
    template_version: str | None = None
    draft_fingerprint: str | None = None
    simulated_provider_result_json: Dict[str, Any] = Field(default_factory=dict)
    blocking_reasons_json: list[str] = Field(default_factory=list)
    warnings_json: list[str] = Field(default_factory=list)
    created_at: datetime | None = None


class AutopilotNoopExecutionReportOut(BaseModel):
    id: int
    buyer_id: int
    vehicle_request_id: int
    activation_request_id: int
    outreach_run_id: int
    envelope_set_id: int
    status: str
    idempotency_key: str
    adapter_name: str
    final_readiness_snapshot_json: Dict[str, Any] = Field(default_factory=dict)
    target_count: int = 0
    simulated_success_count: int = 0
    simulated_blocked_count: int = 0
    simulated_missing_context_count: int = 0
    side_effect_counts_json: Dict[str, Any] = Field(default_factory=dict)
    forbidden_side_effects_confirmed: bool = False
    created_by_operator_id: int | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    items: list[AutopilotNoopExecutionItemOut] = Field(default_factory=list)


class AutopilotLaunchEligibilityRuleOut(BaseModel):
    id: int
    state_code: str
    channel: str
    status: str
    disclosure_version: str | None = None
    reason: str | None = None
    source: str | None = None
    active: bool = True
    effective_from: datetime | None = None
    effective_to: datetime | None = None
    metadata_json: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime | None = None
    updated_at: datetime | None = None


class AutopilotLaunchEligibilityEvaluateRequest(BaseModel):
    state_code: str | None = Field(default=None, max_length=32)
    channel: str | None = Field(default=None, max_length=64)
    disclosure_version: str | None = Field(default=None, max_length=128)
    vehicle_request_id: int | None = None
    outreach_run_id: int | None = None


class AutopilotLaunchEligibilityDecisionOut(BaseModel):
    status: str
    allowed: bool
    state_code: str | None = None
    channel: str | None = None
    disclosure_version: str | None = None
    reason: str
    matched_rule_id: int | None = None
    matched_rule_count: int = 0
    operator_message: str
    buyer_safe_message: str
    source: str | None = None
    evaluated_at: datetime


class AutopilotEvidencePackOut(BaseModel):
    evidence_pack_id: str
    generated_at: datetime
    activation_request_id: int
    staged_run_id: int | None = None
    vehicle_request_summary: Dict[str, Any] = Field(default_factory=dict)
    buyer_summary_safe: Dict[str, Any] = Field(default_factory=dict)
    activation_summary: Dict[str, Any] = Field(default_factory=dict)
    readiness_summary: Dict[str, Any] = Field(default_factory=dict)
    kickoff_plan_summary: Dict[str, Any] = Field(default_factory=dict)
    kickoff_draft_summary: Dict[str, Any] = Field(default_factory=dict)
    authorization_summary: Dict[str, Any] = Field(default_factory=dict)
    final_preflight_summary: Dict[str, Any] = Field(default_factory=dict)
    staged_run_summary: Dict[str, Any] = Field(default_factory=dict)
    launch_eligibility_summary: Dict[str, Any] = Field(default_factory=dict)
    dispatch_execution_summary: Dict[str, Any] = Field(default_factory=dict)
    delivery_event_summary: Dict[str, Any] = Field(default_factory=dict)
    inbound_round_trip_summary: Dict[str, Any] = Field(default_factory=dict)
    no_outbound_side_effect_summary: Dict[str, Any] = Field(default_factory=dict)
    audit_event_summary: Dict[str, Any] = Field(default_factory=dict)
    product_event_summary: Dict[str, Any] = Field(default_factory=dict)
    privacy_redaction_summary: Dict[str, Any] = Field(default_factory=dict)
    markdown_summary: str | None = None


class FeeLineOut(BaseModel):
    type: FeeLineType
    label: str
    amount: float
    is_mandatory: bool
    is_suspicious: bool

class QuoteParseResult(BaseModel):
    comparable_score: float
    parse_confidence: float
    out_the_door_total: float
    msrp: Optional[float] = None
    vehicle_price: Optional[float] = None
    dealer_discount: float = 0
    manufacturer_incentives: float = 0
    fees: List[FeeLineOut]
    is_ambiguous: bool
    vin: Optional[str] = None
    valid_until: Optional[str] = None
    conditions: List[str] = []


class PublicAuditLineOut(BaseModel):
    category: str
    label: str
    amount: float | None = None
    is_mandatory: bool = True
    is_suspicious: bool = False
    evidence_ref: str | None = None


class PublicAuditAmountSummaryOut(BaseModel):
    amount: float | None = None
    evidence_ref: str | None = None


class PublicAuditMissingLineOut(BaseModel):
    field: str
    detail: str


class PublicAuditFlagOut(BaseModel):
    code: str
    title: str
    explanation: str
    severity: str = "warning"
    amount: float | None = None
    evidence_ref: str | None = None


class PublicAuditConfidenceOut(BaseModel):
    score: float
    tier: str
    reasons: List[str] = Field(default_factory=list)


class PublicAuditEvidenceOut(BaseModel):
    id: str
    field: str
    snippet: str
    source_type: str
    source_filename: str | None = None


class PublicAuditRecommendedReplyOut(BaseModel):
    subject: str | None = None
    body: str


class PublicAuditClarificationOut(BaseModel):
    question: str
    fields_blocked: List[str] = Field(default_factory=list)
    why_it_matters: str


class PublicAuditWorkspaceSeedOut(BaseModel):
    year_range: str | None = None
    make: str | None = None
    model: str | None = None
    trim: str | None = None
    notes: str | None = None


class PublicQuoteAuditTotalsOut(BaseModel):
    vehicle_price: float | None = None
    dealer_discount: float = 0
    manufacturer_incentives: float = 0
    dealer_addons_total: float = 0
    doc_fee: float = 0
    tax: float = 0
    registration: float = 0
    other_fees_total: float = 0
    quoted_otd: float | None = None
    clean_otd: float | None = None
    suspicious_fees_total: float | None = None
    mandatory_fees_total: float | None = None


class PublicQuoteAuditOut(BaseModel):
    audit_session_id: str | None = None
    source_type: str
    source_kind: str
    source_filename: str | None = None
    vehicle_hint: str | None = None
    dealer_name: str | None = None
    quoted_otd: float | None = None
    clean_otd: float | None = None
    delta_from_clean: float | None = None
    sale_price: float | None = None
    incentives: List[PublicAuditLineOut] = Field(default_factory=list)
    fees: List[PublicAuditLineOut] = Field(default_factory=list)
    taxes: PublicAuditAmountSummaryOut | None = None
    registration: PublicAuditAmountSummaryOut | None = None
    add_ons: List[PublicAuditLineOut] = Field(default_factory=list)
    missing_lines: List[PublicAuditMissingLineOut] = Field(default_factory=list)
    suspicious_flags: List[PublicAuditFlagOut] = Field(default_factory=list)
    assumptions: List[str] = Field(default_factory=list)
    confidence: PublicAuditConfidenceOut
    evidence: List[PublicAuditEvidenceOut] = Field(default_factory=list)
    recommended_reply: PublicAuditRecommendedReplyOut
    clarification: PublicAuditClarificationOut | None = None
    import_path: str | None = None
    workspace_seed: PublicAuditWorkspaceSeedOut | None = None
    extracted_text_preview: str | None = None
    parse_confidence: float
    confidence_label: str
    comparable_score: float
    verdict: str
    summary: str
    next_step_recommendation: str
    copyable_reply_subject: str
    copyable_reply_body: str
    missing_items: List[str] = Field(default_factory=list)
    red_flags: List[str] = Field(default_factory=list)
    suspicious_fee_labels: List[str] = Field(default_factory=list)
    totals: PublicQuoteAuditTotalsOut
    parsed_quote: QuoteParseResult


class QuoteOut(BaseModel):
    id: int
    vehicle_price: float | None = None
    dealer_discount: float = 0
    manufacturer_incentives: float = 0
    clean_selling_price: float | None = None
    conditional_rebates_total: float | None = None
    dealer_addons_total: float = 0
    doc_fee: float = 0
    tax: float = 0
    registration: float = 0
    other_fees_total: float = 0
    out_the_door_total: float
    clean_out_the_door_total: float
    source_ranked_msrp_resolution_id: int | None = None
    vehicle_identity_snapshot_id: int | None = None
    target_price_snapshot_id: int | None = None
    comparability_status: str | None = None
    non_comparable_reason_codes_json: list[str] = Field(default_factory=list)
    comparable_score: float
    parse_confidence: float
    status: QuoteStatus
    source_message_id: int | None = None
    source_artifact_id: str | None = None
    has_suspicious_fees: bool = False
    suspicious_fees_total: float = 0
    fees: list[FeeLineOut] = Field(default_factory=list)


class NormalizedFeeLineOut(BaseModel):
    id: int | None = None
    label: str
    amount: float
    fee_type: str
    is_mandatory: bool = True
    is_suspicious: bool = False
    needs_clarification: bool = False
    raw_text: str | None = None
    flag_reason: str | None = None


class NormalizedQuoteOut(BaseModel):
    id: int
    buyer_id: int | None = None
    vehicle_request_id: int | None = None
    dealer_id: int | None = None
    upload_artifact_id: str | None = None
    source_type: str = "parser_stub"
    status: str
    msrp: float | None = None
    sale_price: float | None = None
    dealer_discount: float = 0
    incentives: float = 0
    dealer_add_ons: float = 0
    doc_fee: float = 0
    tax: float = 0
    title_registration: float = 0
    other_fees: float = 0
    total_otd: float
    clean_otd: float | None = None
    confidence_score: float = 0
    needs_clarification: bool = False
    clarification_reason: str | None = None
    raw_parser_output: Dict[str, Any] = Field(default_factory=dict)
    fee_lines: list[NormalizedFeeLineOut] = Field(default_factory=list)
    created_at: datetime | None = None
    updated_at: datetime | None = None


class QuoteParseArtifactRequest(BaseModel):
    upload_artifact_id: str
    dealer_id: int | None = None
    conversation_id: int | None = None


class LeaderboardRowOut(BaseModel):
    rank: int
    best_current_offer: bool
    quote_id: int
    conversation_id: int | None = None
    dealer_name: str
    dealer_email: str | None = None
    msrp: float | None = None
    sale_price: float | None = None
    incentives: float = 0
    dealer_add_ons: float = 0
    dealer_controlled_fees: float = 0
    tax_title_registration: float = 0
    total_otd: float
    comparable_total_otd: float
    confidence_score: float
    suspicious_fee_count: int
    status: str
    created_at: datetime | None = None


class ConversationBootstrapRequest(BaseModel):
    vehicle_request_id: int
    dealer_id: int | None = None
    dealer_name: str | None = None
    state: str | None = Field(default=None, min_length=2, max_length=2)
    city: str | None = None
    franchise: str | None = None
    group_name: str | None = None
    domain: str | None = None
    email: str | None = None
    subject: str | None = None
    body: str | None = None


class ApprovalDecisionRequest(BaseModel):
    reason: str | None = None


class PolicyRuleOut(BaseModel):
    code: str
    title: str
    severity: str
    gate_type: str | None = None
    description: str


class DealerEventTagOut(BaseModel):
    id: int
    tag: str
    board_square: str | None = None
    email_applicability: str | None = None
    category: str | None = None
    confidence: float
    auto_applied: bool = False
    evidence_ref: str | None = None
    recommended_next_reply: str | None = None
    internal_action: str | None = None
    message_id: int | None = None
    quote_id: int | None = None
    created_at: datetime | None = None


class CompareTableRow(BaseModel):
    conversation_id: int
    quote_id: int
    request_id: int
    request_label: str
    dealer_name: str
    dealer_email: str | None = None
    quoted_otd: float
    clean_otd: float
    suspicious_fees_total: float
    discount_total: float
    delta_to_target: float
    delta_to_best: float
    parse_confidence: float
    quote_status: str
    conversation_state: str
    has_suspicious_fees: bool
    source_artifact_id: str | None = None
    source_filename: str | None = None
    source_content_type: str | None = None


class BenchmarkSnapshotOut(BaseModel):
    id: int
    vehicle_request_id: int
    sample_size: int
    best_clean_otd: float
    median_clean_otd: float
    target_low_otd: float
    target_high_otd: float
    strong_deal_threshold: float
    walk_away_threshold: float
    recommended_next_counter: float
    summary_json: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime | None = None


class StrategyOut(BaseModel):
    vehicle_request_id: int
    benchmark_snapshot: BenchmarkSnapshotOut
    target_otd_low: float
    target_otd_high: float
    strong_deal_threshold: float
    walk_away_threshold: float
    recommended_next_counter: float
    current_best_clean_otd: float | None = None
    explanation: List[str] = Field(default_factory=list)


class PolicyEvalRequest(BaseModel):
    actor: str
    action_type: str
    target_id: str
    payload: Dict[str, Any]

class PolicyEvalResponse(BaseModel):
    allowed: bool
    requires_buyer_approval: bool = False
    gate_required: Optional[str] = None
    gate_type: Optional[str] = None
    reason: Optional[str] = None
    severity: str = "allow"
    matched_terms: list[str] = Field(default_factory=list)
    blocked_terms: list[str] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)
    disclosure_required: bool = False
    injected_disclosure: str | None = None
    approval_gate_created: bool = False
    audit_payload: Dict[str, Any] = Field(default_factory=dict)

    @model_validator(mode="after")
    def sync_gate_and_disclosure_fields(self) -> "PolicyEvalResponse":
        if self.gate_type and not self.gate_required:
            self.gate_required = self.gate_type
        if self.gate_required and not self.gate_type:
            self.gate_type = self.gate_required
        if self.injected_disclosure:
            self.disclosure_required = True
        return self


ZenGuideContextType = Literal[
    "dashboard",
    "vehicle_request",
    "upload",
    "quote",
    "conversation",
    "approval_gate",
    "leaderboard",
    "close_readiness",
    "support",
]
ZenGuideRecommendationType = Literal[
    "onboarding_help",
    "request_completeness",
    "upload_help",
    "explain_quote",
    "translate_fee",
    "clarify_fee",
    "draft_dealer_message",
    "draft_counter",
    "ask_dealer_clarification",
    "approval_required",
    "compare_offers",
    "close_checklist",
    "next_step",
    "policy_block",
    "support_help",
]
ZenGuideDraftActionType = Literal[
    "dealer_message",
    "counter_message",
    "clarification_request",
    "approval_explanation",
    "close_checklist",
]
ZenGuideInsightSeverity = Literal["info", "caution", "important", "blocked"]
ZenGuidePolicyDecision = Literal["allow", "inject_disclosure", "requires_buyer_approval", "block"]


class SourceRecordRef(BaseModel):
    record_type: str
    record_id: str
    label: str
    field: str | None = None
    metadata: Dict[str, Any] = Field(default_factory=dict)


class ZenGuideSessionCreateRequest(BaseModel):
    context_type: ZenGuideContextType
    context_id: str | None = Field(default=None, max_length=120)


class ZenGuidePolicyDecisionDTO(BaseModel):
    id: int | None = None
    decision: ZenGuidePolicyDecision
    reasons: List[str] = Field(default_factory=list)
    required_approval_gate_type: str | None = None
    disclosure_required: bool = False
    disclosure_text: str | None = None
    safe_alternative: str | None = None
    approval_gate_id: int | None = None
    source_record_refs: List[SourceRecordRef] = Field(default_factory=list)


class ZenGuideRecommendationDTO(BaseModel):
    id: int | None = None
    recommendation_type: ZenGuideRecommendationType
    title: str
    summary: str
    rationale: str | None = None
    severity: ZenGuideInsightSeverity = "info"
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    status: str = "suggested"
    source_record_refs: List[SourceRecordRef] = Field(default_factory=list)
    created_at: datetime | None = None


class ZenGuideInsightCardDTO(BaseModel):
    id: int | None = None
    card_type: str
    title: str
    body: str
    severity: ZenGuideInsightSeverity = "info"
    action_label: str | None = None
    action_payload: Dict[str, Any] | None = None
    status: str = "active"
    source_record_refs: List[SourceRecordRef] = Field(default_factory=list)
    created_at: datetime | None = None
    updated_at: datetime | None = None


class ZenGuideMessageDTO(BaseModel):
    id: int | None = None
    role: Literal["buyer", "assistant", "system", "tool"]
    content: str
    structured_payload: Dict[str, Any] = Field(default_factory=dict)
    source_record_refs: List[SourceRecordRef] = Field(default_factory=list)
    model_trace_id: str | None = None
    policy_decision_id: int | None = None
    created_at: datetime | None = None


class QuoteFeeFlagDTO(BaseModel):
    fee_line_id: int | None = None
    label: str
    amount: float
    reason: str
    dealer_controlled: bool = True
    needs_clarification: bool = False
    source_record_refs: List[SourceRecordRef] = Field(default_factory=list)


class QuoteExplanationDTO(BaseModel):
    quote_id: int
    answer: str
    sale_price: float | None = None
    dealer_discount: float = 0
    manufacturer_incentives: float = 0
    dealer_controlled_fees: float = 0
    government_fees: float = 0
    total_otd: float = 0
    clean_otd: float | None = None
    confidence: float = 0
    fee_flags: List[QuoteFeeFlagDTO] = Field(default_factory=list)
    missing_fields: List[str] = Field(default_factory=list)
    comparable_summary: str
    source_record_refs: List[SourceRecordRef] = Field(default_factory=list)


class FeeTranslationLineDTO(BaseModel):
    fee_line_id: int | None = None
    label: str
    amount: float = 0
    control_type: Literal["dealer", "government", "manufacturer", "ambiguous"] = "ambiguous"
    status: Literal["optional", "mandatory", "unclear"] = "unclear"
    explanation: str
    clarification_request: str | None = None
    source_record_refs: List[SourceRecordRef] = Field(default_factory=list)


class FeeTranslationDTO(BaseModel):
    quote_id: int
    answer: str
    lines: List[FeeTranslationLineDTO] = Field(default_factory=list)
    source_record_refs: List[SourceRecordRef] = Field(default_factory=list)


class OfferComparisonRowDTO(BaseModel):
    quote_id: int
    rank: int
    dealer_name: str | None = None
    total_otd: float = 0
    clean_otd: float | None = None
    comparable: bool = False
    comparable_score: float = 0
    non_comparable_reasons: List[str] = Field(default_factory=list)
    fee_flag_count: int = 0
    source_record_refs: List[SourceRecordRef] = Field(default_factory=list)


class OfferComparisonDTO(BaseModel):
    context_type: ZenGuideContextType = "leaderboard"
    context_id: str | None = None
    answer: str
    best_clean_otd: float | None = None
    rows: List[OfferComparisonRowDTO] = Field(default_factory=list)
    source_record_refs: List[SourceRecordRef] = Field(default_factory=list)


class ApprovalExplanationDTO(BaseModel):
    approval_gate_id: int
    answer: str
    why_required: str
    what_happens_if_approved: str
    what_happens_if_rejected: str
    what_happens_if_waits: str
    protected_topics: List[str] = Field(default_factory=list)
    source_record_refs: List[SourceRecordRef] = Field(default_factory=list)
    policy_decision: ZenGuidePolicyDecisionDTO | None = None


class CounterRecommendationDTO(BaseModel):
    recommendation: str
    rationale: str
    proposed_counter_amount: float | None = None
    verified_evidence_refs: List[SourceRecordRef] = Field(default_factory=list)
    risks: List[str] = Field(default_factory=list)
    requires_buyer_approval: bool = False
    policy_decision: ZenGuidePolicyDecisionDTO | None = None


class DealerMessageDraftDTO(BaseModel):
    id: int | None = None
    action_type: ZenGuideDraftActionType = "dealer_message"
    subject: str
    body: str
    status: str = "draft"
    safety_notes: List[str] = Field(default_factory=list)
    policy_decision: ZenGuidePolicyDecisionDTO
    source_record_refs: List[SourceRecordRef] = Field(default_factory=list)
    created_at: datetime | None = None


class ZenGuideSessionOut(BaseModel):
    session_id: int
    context_type: ZenGuideContextType
    context_id: str | None = None
    status: str
    context_summary: str
    context_snapshot: Dict[str, Any] = Field(default_factory=dict)
    suggested_actions: List[str] = Field(default_factory=list)
    source_record_refs: List[SourceRecordRef] = Field(default_factory=list)
    insight_cards: List[ZenGuideInsightCardDTO] = Field(default_factory=list)
    messages: List[ZenGuideMessageDTO] = Field(default_factory=list)
    recommendations: List[ZenGuideRecommendationDTO] = Field(default_factory=list)
    created_at: datetime | None = None
    updated_at: datetime | None = None


class ZenGuideContextOut(BaseModel):
    context_type: ZenGuideContextType
    context_id: str | None = None
    context_summary: str
    context_snapshot: Dict[str, Any] = Field(default_factory=dict)
    suggested_actions: List[str] = Field(default_factory=list)
    source_record_refs: List[SourceRecordRef] = Field(default_factory=list)
    insight_cards: List[ZenGuideInsightCardDTO] = Field(default_factory=list)


class ZenGuideMessageCreateRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    selected_action: str | None = Field(default=None, max_length=160)
    client_context: Dict[str, Any] = Field(default_factory=dict)


class ZenGuideMessageResponse(BaseModel):
    assistant_message: ZenGuideMessageDTO
    recommendations: List[ZenGuideRecommendationDTO] = Field(default_factory=list)
    policy_decision: ZenGuidePolicyDecisionDTO | None = None
    suggested_actions: List[str] = Field(default_factory=list)
    referenced_app_records: List[SourceRecordRef] = Field(default_factory=list)
    insight_cards: List[ZenGuideInsightCardDTO] = Field(default_factory=list)
    quote_explanation: QuoteExplanationDTO | None = None
    fee_translation: FeeTranslationDTO | None = None
    offer_comparison: OfferComparisonDTO | None = None
    approval_explanation: ApprovalExplanationDTO | None = None
    counter_recommendation: CounterRecommendationDTO | None = None
    dealer_message_draft: DealerMessageDraftDTO | None = None


class ZenGuideContextRequest(BaseModel):
    context_type: ZenGuideContextType
    context_id: str | None = Field(default=None, max_length=120)


class ZenGuideExplainQuoteRequest(BaseModel):
    quote_id: int | None = None
    session_id: int | None = None
    context_type: ZenGuideContextType | None = None
    context_id: str | None = Field(default=None, max_length=120)


class ZenGuideTranslateFeesRequest(BaseModel):
    quote_id: int | None = None
    session_id: int | None = None
    context_type: ZenGuideContextType | None = None
    context_id: str | None = Field(default=None, max_length=120)


class ZenGuideCompareOffersRequest(BaseModel):
    session_id: int | None = None
    context_type: ZenGuideContextType | None = "leaderboard"
    context_id: str | None = Field(default=None, max_length=120)
    vehicle_request_id: int | None = None


class ZenGuideDealerMessageDraftRequest(BaseModel):
    session_id: int | None = None
    context_type: ZenGuideContextType
    context_id: str | None = Field(default=None, max_length=120)
    quote_id: int | None = None
    conversation_id: int | None = None
    buyer_intent: str = Field(default="Request itemized clarification", max_length=500)
    verified_facts: Dict[str, Any] = Field(default_factory=dict)
    proposed_body: str | None = Field(default=None, max_length=4000)


class ZenGuideCounterRecommendationRequest(BaseModel):
    session_id: int | None = None
    quote_id: int | None = None
    context_type: ZenGuideContextType | None = None
    context_id: str | None = Field(default=None, max_length=120)


class ZenGuideApprovalExplanationRequest(BaseModel):
    session_id: int | None = None
    approval_gate_id: int | None = None
    context_type: ZenGuideContextType | None = None
    context_id: str | None = Field(default=None, max_length=120)


class ZenGuidePolicyCheckRequest(BaseModel):
    action_type: str = Field(min_length=1, max_length=120)
    target_entity_type: str | None = Field(default=None, max_length=80)
    target_entity_id: str | None = Field(default=None, max_length=120)
    channel: str = Field(default="email", max_length=40)
    proposed_subject: str | None = Field(default=None, max_length=300)
    proposed_body: str | None = Field(default=None, max_length=4000)
    create_approval_gate: bool = True


class ZenGuideRecommendationStatusOut(BaseModel):
    recommendation: ZenGuideRecommendationDTO
    audit_event: str


class AutomationChannelHealthOut(BaseModel):
    channel: str
    configuration_status: str
    configured: bool | None = None
    enabled: bool | None = None
    provider: str | None = None
    last_attempt_at: datetime | None = None
    last_success_at: datetime | None = None
    last_failure_at: datetime | None = None
    recent_success_count: int = 0
    recent_failure_count: int = 0
    pending_count: int = 0
    blocked_count: int = 0
    policy_blocked_count: int = 0
    stuck_count: int = 0
    latest_error_reason: str | None = None
    recommended_next_action: str
    stuck_reasons: list[str] = Field(default_factory=list)


class AutomationHealthOut(BaseModel):
    scope: str
    vehicle_request_id: int | None = None
    buyer_id: int | None = None
    generated_at: datetime
    request_count: int
    channel_count: int
    total_stuck_count: int
    total_policy_blocked_count: int
    channels: list[AutomationChannelHealthOut] = Field(default_factory=list)


class AutomationRecoveryPlanRequest(BaseModel):
    idempotency_key: str = Field(min_length=8, max_length=128)
    action_type: str | None = None
    channel: str | None = None
    vehicle_request_id: int | None = None
    conversation_id: int | None = None
    dealer_id: int | None = None
    message_id: int | None = None
    reason: str | None = Field(default=None, max_length=500)
    dry_run: bool = True
    metadata: Dict[str, Any] = Field(default_factory=dict)


class AutomationRecoveryExecuteRequest(BaseModel):
    idempotency_key: str = Field(min_length=8, max_length=128)
    action_type: str
    channel: str | None = None
    vehicle_request_id: int | None = None
    conversation_id: int | None = None
    dealer_id: int | None = None
    message_id: int | None = None
    reason: str | None = Field(default=None, max_length=500)
    metadata: Dict[str, Any] = Field(default_factory=dict)


class AutomationRecoveryActionOut(BaseModel):
    id: int
    idempotency_key: str
    action_type: str
    channel: str | None = None
    status: str
    vehicle_request_id: int | None = None
    conversation_id: int | None = None
    dealer_id: int | None = None
    message_id: int | None = None
    requested_by_operator: str | None = None
    dry_run: bool = True
    reason: str | None = None
    plan_json: Dict[str, Any] = Field(default_factory=dict)
    result_json: Dict[str, Any] = Field(default_factory=dict)
    policy_decision_json: Dict[str, Any] = Field(default_factory=dict)
    audit_event_id: int | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    executed_at: datetime | None = None


class EmailDeliveryEventOut(BaseModel):
    id: int
    provider: str
    event_type: str
    provider_event_id: str | None = None
    occurred_at: datetime | None = None
    created_at: datetime | None = None
    payload_json: Dict[str, Any] = Field(default_factory=dict)


class MessageAttachmentOut(BaseModel):
    id: int
    artifact_id: str | None = None
    filename: str
    content_type: str
    size_bytes: int
    storage_path: str
    sha256: str
    created_at: datetime | None = None


class MessageOut(BaseModel):
  id: int
  direction: str
  channel: str
  provider: str | None = None
  provider_message_id: str | None = None
  internet_message_id: str | None = None
  subject: str | None = None
  body_text: str | None = None
  body_html: str | None = None
  from_address: str | None = None
  to_address: str | None = None
  external_from: str | None = None
  external_to: str | None = None
  delivery_status: str | None = None
  parse_status: str | None = None
  raw_payload_path: str | None = None
  references_raw: str | None = None
  sent_at: datetime | None = None
  received_at: datetime | None = None
  policy_status: str | None = None
  intent: str | None = None
  parsed_entities_json: Dict[str, Any] = Field(default_factory=dict)
  attachments: list[MessageAttachmentOut] = Field(default_factory=list)
  delivery_events: list[EmailDeliveryEventOut] = Field(default_factory=list)
  dealer_tags: list[DealerEventTagOut] = Field(default_factory=list)


class ConversationOut(BaseModel):
  id: int
  state: str
  channel: str
  subject_line: str | None = None
  last_message_at: datetime | None = None
  dealer_email: str | None = None
  channel_strategy: str | None = None
  preferred_record_channel: str | None = None
  masked_number_binding_id: int | None = None
  route_strategy_id: int | None = None
  dealer: Dict[str, Any] | None = None
  messages: list[MessageOut] = Field(default_factory=list)
  quotes: list[QuoteOut] = Field(default_factory=list)
  dealer_tags: list[DealerEventTagOut] = Field(default_factory=list)


class DealerContactPointOut(BaseModel):
    id: int
    dealer_id: int
    channel: str
    label: str | None = None
    contact_value: str | None = None
    endpoint_url: str | None = None
    contact_role: str | None = None
    route_priority: int | None = None
    score: float | None = None
    discovery_source: str | None = None
    metadata_json: Dict[str, Any] = Field(default_factory=dict)
    is_active: bool = True
    last_verified_at: datetime | None = None
    created_at: datetime | None = None


class ContactDiscoveryRunRequest(BaseModel):
    buyer_id: int | None = None
    vehicle_request_id: int
    entry_url: str | None = None
    force_refresh: bool = False
    auto_send_email: bool = True


class WebchatTranscriptOut(BaseModel):
    id: int
    contact_discovery_attempt_id: int
    conversation_role: str
    sequence_no: int
    message_text: str
    message_timestamp: datetime | None = None
    extracted_emails_json: List[str] = Field(default_factory=list)
    raw_html_excerpt: str | None = None
    metadata_json: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime | None = None


class ContactDiscoveryAttemptOut(BaseModel):
    id: int
    buyer_id: int
    vehicle_request_id: int
    dealer_id: int
    discovery_channel: str
    status: str
    entry_url: str | None = None
    final_url: str | None = None
    chat_widget_origin: str | None = None
    contact_point_id: int | None = None
    failure_reason: str | None = None
    started_at: datetime | None = None
    finished_at: datetime | None = None
    artifact_bundle_id: str | None = None
    policy_decision_id: str | None = None
    bootstrap_status: str | None = None
    bootstrap_decision_reason: str | None = None
    trust_score: float | None = None
    trust_reasons_json: List[str] = Field(default_factory=list)
    metrics_json: Dict[str, Any] = Field(default_factory=dict)


class RouteStrategyOut(BaseModel):
    id: int
    conversation_id: int | None = None
    dealer_id: int | None = None
    selected_contact_point_id: int | None = None
    channel: str
    strategy_type: str
    score: float | None = None
    rationale_json: List[str] = Field(default_factory=list)
    policy_status: str | None = None
    created_at: datetime | None = None


class WebformRecipeCreate(BaseModel):
    dealer_id: int | None = None
    dealer_domain: str | None = None
    form_url: str
    version_label: str
    recipe_json: Dict[str, Any] = Field(default_factory=dict)
    active: bool = True


class WebformRecipeOut(WebformRecipeCreate):
    id: int
    created_at: datetime | None = None


class WebformAttemptOut(BaseModel):
    id: int
    conversation_id: int
    dealer_id: int
    dealer_contact_point_id: int | None = None
    webform_recipe_id: int | None = None
    provider: str
    status: str
    request_payload_json: Dict[str, Any] = Field(default_factory=dict)
    result_json: Dict[str, Any] = Field(default_factory=dict)
    screenshot_artifact_id: str | None = None
    dom_artifact_id: str | None = None
    submitted_at: datetime | None = None
    created_at: datetime | None = None


class MaskedNumberBindingOut(BaseModel):
    id: int
    conversation_id: int
    dealer_id: int | None = None
    buyer_id: int | None = None
    provider: str
    phone_number: str
    external_number: str | None = None
    status: str
    metadata_json: Dict[str, Any] = Field(default_factory=dict)
    allocated_at: datetime | None = None
    released_at: datetime | None = None


class SmsBridgeStateOut(BaseModel):
    id: int
    conversation_id: int
    masked_number_binding_id: int | None = None
    state: str
    dealer_phone: str | None = None
    salesperson_email: str | None = None
    captured_vin: str | None = None
    captured_stock_number: str | None = None
    opt_out_at: datetime | None = None
    handoff_completed_at: datetime | None = None
    last_inbound_at: datetime | None = None
    last_outbound_at: datetime | None = None
    metadata_json: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime | None = None
    updated_at: datetime | None = None


class ContactEvidenceOut(BaseModel):
    id: int
    conversation_id: int | None = None
    dealer_contact_point_id: int | None = None
    webform_attempt_id: int | None = None
    artifact_id: str | None = None
    evidence_type: str
    payload_json: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime | None = None


class RouteStrategySelectRequest(BaseModel):
    preferred_channel: str | None = None
    force_contact_point_id: int | None = None


class MaskedNumberAllocateRequest(BaseModel):
    dealer_phone: str | None = None


class WebformPrepareRequest(BaseModel):
    contact_point_id: int | None = None
    recipe_id: int | None = None
    fields_json: Dict[str, Any] = Field(default_factory=dict)


class WebformSubmitRequest(BaseModel):
    contact_point_id: int | None = None
    recipe_id: int | None = None
    fields_json: Dict[str, Any] = Field(default_factory=dict)


class ArtifactOut(BaseModel):
    id: str
    vehicle_request_id: int | None = None
    conversation_id: int | None = None
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    extracted_text: str | None = None
    uploaded_by_email: str | None = None
    created_at: datetime | None = None
    quote_ids: list[int] = Field(default_factory=list)


class ApprovalGateOut(BaseModel):
    id: int
    gate_type: str
    summary: str
    status: str
    conversation_id: int | None = None
    message_id: int | None = None
    created_at: datetime | None = None
    resolved_at: datetime | None = None
    metadata_json: Dict[str, Any] = Field(default_factory=dict)


class AuditEventOut(BaseModel):
    id: int
    actor_type: str
    actor_id: str | None = None
    actor_label: str
    event_type: str
    entity_type: str
    entity_id: str
    payload_json: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime | None = None


class ProductEventDayCount(BaseModel):
    day: str
    count: int


class ProductEventSummaryOut(BaseModel):
    since: datetime
    until: datetime
    total_count: int
    excluded_internal_count: int = 0
    counts_by_event: Dict[str, int] = Field(default_factory=dict)
    counts_by_day: List[ProductEventDayCount] = Field(default_factory=list)


class LaunchInterestRecentSubmissionOut(BaseModel):
    id: int
    package_id: str
    status: LaunchInterestStatus = "new"
    masked_email: str
    state: str | None = None
    zip_prefix: str | None = None
    location_label: str
    vehicle_context_provided: bool
    vehicle_year: int | None = None
    vehicle_make: str | None = None
    vehicle_model: str | None = None
    timing: str | None = None
    source: str | None = None
    duplicate_update_recorded: bool = False
    created_at: datetime | None = None
    updated_at: datetime | None = None


class LaunchInterestPrepPackOut(BaseModel):
    invite_prep_summary: str
    package_interest: str
    buyer_context: str
    vehicle_timing_signals: List[str] = Field(default_factory=list)
    readiness_reasons: List[str] = Field(default_factory=list)
    recommended_manual_next_step: str
    no_send_safety_status: str
    no_email_draft_generated: bool = True
    no_invite_sent: bool = True
    no_checkout_started: bool = True
    no_dealer_outreach_started: bool = True


class LaunchInterestInviteTemplateOut(BaseModel):
    invite_subject: str
    invite_preview: str
    package_summary: str
    what_happens_next: str
    safety_boundary: str
    template_inputs: List[str] = Field(default_factory=list)
    read_only: bool = True
    preview_only: bool = True
    non_editing: bool = True
    non_sending: bool = True
    non_executing: bool = True
    no_send_capability_exists: bool = True
    no_email_draft_created: bool = True
    no_email_provider_integration: bool = True
    no_email_generation_job_created: bool = True
    no_notification_record_created: bool = True
    no_queue_execution: bool = True
    no_invite_sent: bool = True
    no_checkout_started: bool = True
    no_payment_collected: bool = True
    no_subscription_started: bool = True
    no_dealer_outreach_started: bool = True
    no_stripe_runtime_used: bool = True


class LaunchInterestQueueItemOut(LaunchInterestRecentSubmissionOut):
    launch_ready: bool = False
    launch_readiness_score: int = 0
    launch_readiness_reasons: List[str] = Field(default_factory=list)
    launch_prep_pack: LaunchInterestPrepPackOut
    launch_invite_template: LaunchInterestInviteTemplateOut
    internal_note: str | None = None
    reviewed_at: datetime | None = None
    invite_approval_status: LaunchInviteApprovalStatus = "not_reviewed"
    invite_approval_note: str | None = None
    invite_approval_reviewed_at: datetime | None = None
    invite_approval_reviewer: str | None = None
    invite_approval_future_send_only: bool = True
    invite_approval_no_send_triggered: bool = True
    invite_approval_no_notification_created: bool = True


class LaunchInterestEvidenceSnapshotOut(BaseModel):
    id: int
    launch_interest_id: int
    snapshot_key: str
    snapshot_version: str
    status: LaunchInterestStatus = "new"
    launch_ready: bool = False
    launch_readiness_score: int = 0
    invite_approval_status: LaunchInviteApprovalStatus = "not_reviewed"
    source_updated_at: datetime | None = None
    snapshot_payload_json: Dict[str, Any] = Field(default_factory=dict)
    readiness_snapshot_json: Dict[str, Any] = Field(default_factory=dict)
    prep_pack_snapshot_json: Dict[str, Any] = Field(default_factory=dict)
    invite_template_snapshot_json: Dict[str, Any] = Field(default_factory=dict)
    approval_snapshot_json: Dict[str, Any] = Field(default_factory=dict)
    safety_boundaries_json: Dict[str, Any] = Field(default_factory=dict)
    fingerprint: str
    read_only: bool = True
    immutable: bool = True
    privacy_safe: bool = True
    no_email_draft_created: bool = True
    no_invite_sent: bool = True
    no_email_provider_called: bool = True
    no_notification_created: bool = True
    no_queue_execution: bool = True
    no_checkout_started: bool = True
    no_payment_collected: bool = True
    no_subscription_started: bool = True
    no_dealer_outreach_started: bool = True
    no_stripe_runtime_used: bool = True
    current_fingerprint: str | None = None
    state_fingerprint_match: bool = True
    stale_readiness: bool = False
    created_by_operator_id: int | None = None
    created_at: datetime


class LaunchInterestEvidenceSnapshotListOut(BaseModel):
    snapshots: List[LaunchInterestEvidenceSnapshotOut] = Field(default_factory=list)
    read_only: bool = True
    immutable: bool = True
    privacy_safe: bool = True
    non_executing: bool = True
    no_outbound_actions: bool = True
    no_payment_collected: bool = True
    no_checkout_started: bool = True
    no_dealer_outreach_started: bool = True


class LaunchInterestReleaseCandidateBundleOut(BaseModel):
    id: int
    launch_interest_id: int
    bundle_key: str
    bundle_version: str
    status: str
    launch_ready: bool = False
    readiness_score: int = 0
    approval_status: LaunchInviteApprovalStatus = "not_reviewed"
    source_updated_at: datetime | None = None
    evidence_snapshot_ids: List[int] = Field(default_factory=list)
    bundle_payload_json: Dict[str, Any] = Field(default_factory=dict)
    readiness_snapshot_json: Dict[str, Any] = Field(default_factory=dict)
    prep_pack_snapshot_json: Dict[str, Any] = Field(default_factory=dict)
    invite_template_snapshot_json: Dict[str, Any] = Field(default_factory=dict)
    approval_snapshot_json: Dict[str, Any] = Field(default_factory=dict)
    evidence_snapshot_refs_json: List[Dict[str, Any]] = Field(default_factory=list)
    release_gate_snapshot_json: Dict[str, Any] = Field(default_factory=dict)
    blockers_json: List[str] = Field(default_factory=list)
    warnings_json: List[str] = Field(default_factory=list)
    safety_boundaries_json: Dict[str, Any] = Field(default_factory=dict)
    fingerprint: str
    read_only: bool = True
    immutable: bool = True
    privacy_safe: bool = True
    no_email_draft_created: bool = True
    no_invite_sent: bool = True
    no_email_provider_called: bool = True
    no_notification_created: bool = True
    no_queue_execution: bool = True
    no_checkout_started: bool = True
    no_payment_collected: bool = True
    no_subscription_started: bool = True
    no_dealer_outreach_started: bool = True
    no_stripe_runtime_used: bool = True
    current_fingerprint: str | None = None
    state_fingerprint_match: bool = True
    stale_readiness: bool = False
    stale_snapshot: bool = False
    created_by_operator_id: int | None = None
    created_at: datetime


class LaunchInterestReleaseCandidateBundleListOut(BaseModel):
    bundles: List[LaunchInterestReleaseCandidateBundleOut] = Field(default_factory=list)
    read_only: bool = True
    immutable: bool = True
    privacy_safe: bool = True
    non_executing: bool = True
    no_outbound_actions: bool = True
    no_invite_sent: bool = True
    no_email_generation: bool = True
    no_notification_creation: bool = True
    no_payment_collected: bool = True
    no_checkout_started: bool = True
    no_dealer_outreach_started: bool = True
    no_stripe_runtime_used: bool = True


class LaunchInterestListOut(BaseModel):
    generated_at: datetime
    total_count: int
    filters: Dict[str, Any] = Field(default_factory=dict)
    submissions: List[LaunchInterestQueueItemOut] = Field(default_factory=list)
    no_payment_collected: bool = True
    no_subscription_started: bool = True
    no_checkout_session_created: bool = True
    no_outbound_email_started: bool = True
    no_dealer_outreach_started: bool = True


class LaunchInterestSummaryOut(BaseModel):
    generated_at: datetime
    total_count: int
    by_package: Dict[str, int] = Field(default_factory=dict)
    by_state: Dict[str, int] = Field(default_factory=dict)
    by_timing: Dict[str, int] = Field(default_factory=dict)
    with_vehicle_count: int = 0
    idempotent_update_count: int = 0
    recent_submissions: List[LaunchInterestRecentSubmissionOut] = Field(default_factory=list)
    no_payment_collected: bool = True
    no_subscription_started: bool = True
    no_checkout_session_created: bool = True
    no_outbound_email_campaign_started: bool = True


class ClosingDriftItemOut(BaseModel):
    id: int | None = None
    closing_audit_id: int | None = None
    drift_type: str = "other"
    label: str
    severity: str = "info"
    explanation: str
    expected_amount: float | None = None
    detected_amount: float | None = None
    delta_amount: float | None = None
    expected_value: str | None = None
    observed_value: str | None = None
    delta_value: str | None = None
    requires_approval: bool = False
    approval_gate_id: int | None = None
    approval_gate_type: str | None = None
    approval_gate_status: str | None = None
    approval_gate_summary: str | None = None
    evidence_text: str | None = None
    acknowledged_at: datetime | None = None
    acknowledged_by_buyer_id: int | None = None
    created_at: datetime | None = None


class ClosingAuditAcknowledgeRequest(BaseModel):
    note: str | None = Field(default=None, max_length=1000)


class ClosingAuditClarificationRequest(BaseModel):
    note: str | None = Field(default=None, max_length=1000)


class ClosingAuditOut(BaseModel):
    id: int | str
    request_id: int
    conversation_id: int | None = None
    quote_id: int | None = None
    artifact_id: str | None = None
    upload_artifact_id: str | None = None
    document_type: str = "other"
    status: str = "parsed"
    filename: str | None = None
    uploaded_by_email: str | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    summary: str
    recommended_action: str
    material_drift: bool = False
    approval_gate_id: int | None = None
    approval_gate_status: str | None = None
    latest_quote_clean_otd: float | None = None
    expected_total_otd: float | None = None
    detected_total_due: float | None = None
    detected_cash_due: float | None = None
    detected_monthly_payment: float | None = None
    detected_apr: float | None = None
    detected_term_months: int | None = None
    detected_down_payment: float | None = None
    detected_trade_allowance: float | None = None
    detected_trade_payoff: float | None = None
    detected_doc_fee: float | None = None
    detected_tax: float | None = None
    detected_title_registration: float | None = None
    detected_add_ons_total: float | None = None
    detected_other_fees_total: float | None = None
    confidence_score: float = 0.0
    needs_buyer_review: bool = False
    acknowledged_at: datetime | None = None
    acknowledged_by_buyer_id: int | None = None
    acknowledgement_note: str | None = None
    acknowledgement_available: bool = False
    acknowledged_drift_item_count: int = 0
    acknowledgeable_drift_item_count: int = 0
    clarification_message_id: int | None = None
    clarification_requested_at: datetime | None = None
    clarification_delivery_status: str | None = None
    clarification_policy_status: str | None = None
    clarification_policy_decision: Dict[str, Any] | None = None
    extracted_text_preview: str | None = None
    detected_terms: Dict[str, Any] = Field(default_factory=dict)
    drift_items: List[ClosingDriftItemOut] = Field(default_factory=list)
    source_artifact: ArtifactOut | None = None
