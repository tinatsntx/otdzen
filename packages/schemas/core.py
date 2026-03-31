from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field

from packages.core.enums import FinanceMode, RequestStatus, QuoteStatus, FeeLineType


class BuyerRegisterRequest(BaseModel):
    email: str
    legal_name: str
    password: str = Field(min_length=8)
    home_state: str = Field(min_length=2, max_length=2)
    phone: str | None = None
    subscription_tier: str | None = None


class BuyerLoginRequest(BaseModel):
    email: str
    password: str = Field(min_length=8)


class BuyerPasswordResetRequest(BaseModel):
    email: str
    legal_name: str
    home_state: str = Field(min_length=2, max_length=2)
    password: str = Field(min_length=8)
    phone: str | None = None


class BuyerSessionOut(BaseModel):
    id: int
    email: str
    legal_name: str
    home_state: str | None = None
    phone: str | None = None
    subscription_tier: str | None = None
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


class VehicleRequestCreate(BaseModel):
    buyer_id: int | None = None
    purchase_state: str | None = Field(default=None, min_length=2, max_length=2)
    search_city: str | None = Field(default=None, max_length=80)
    year_range: str
    make: str
    model: str
    trim: str
    drivetrain: Optional[str] = None
    color_preferences: List[str] = Field(default_factory=list)
    option_constraints: List[str] = Field(default_factory=list)
    msrp_cap: float
    target_otd: float
    finance_mode: FinanceMode
    radius_miles: int
    notes: str | None = None

class VehicleRequestOut(VehicleRequestCreate):
    id: int
    status: RequestStatus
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
    advertised_price: float | None = None
    listing_url: str | None = None
    availability_status: str | None = None
    source: str | None = None
    source_metadata: Dict[str, Any] = Field(default_factory=dict)
    first_seen_at: datetime | None = None
    last_seen_at: datetime | None = None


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


class RequestCoverageOut(BaseModel):
    purchase_state: str | None = None
    search_city: str | None = None
    radius_miles: int | None = None
    search_expanded: bool = False
    total_matching_dealers: int = 0
    in_search_area_dealers: int = 0
    exact_inventory_dealers: int = 0
    dealers_contacted: int = 0
    dealers: list[RequestCoverageDealerOut] = Field(default_factory=list)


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
    vehicle_price: Optional[float] = None
    dealer_discount: float = 0
    manufacturer_incentives: float = 0
    fees: List[FeeLineOut]
    is_ambiguous: bool


class QuoteOut(BaseModel):
    id: int
    vehicle_price: float | None = None
    dealer_discount: float = 0
    manufacturer_incentives: float = 0
    dealer_addons_total: float = 0
    doc_fee: float = 0
    tax: float = 0
    registration: float = 0
    other_fees_total: float = 0
    out_the_door_total: float
    clean_out_the_door_total: float
    comparable_score: float
    parse_confidence: float
    status: QuoteStatus
    source_message_id: int | None = None
    source_artifact_id: str | None = None
    has_suspicious_fees: bool = False
    suspicious_fees_total: float = 0
    fees: list[FeeLineOut] = Field(default_factory=list)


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
    gate_required: Optional[str] = None
    reason: Optional[str] = None
    severity: str = "allow"
    matched_terms: list[str] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)
    injected_disclosure: str | None = None
    approval_gate_created: bool = False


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
  delivery_status: str | None = None
  parse_status: str | None = None
  raw_payload_path: str | None = None
  references_raw: str | None = None
  sent_at: datetime | None = None
  received_at: datetime | None = None
  policy_status: str | None = None
  attachments: list[MessageAttachmentOut] = Field(default_factory=list)
  delivery_events: list[EmailDeliveryEventOut] = Field(default_factory=list)
  dealer_tags: list[DealerEventTagOut] = Field(default_factory=list)


class ConversationOut(BaseModel):
  id: int
  state: str
  channel: str
  subject_line: str | None = None
  last_message_at: datetime | None = None
  dealer: Dict[str, Any] | None = None
  messages: list[MessageOut] = Field(default_factory=list)
  quotes: list[QuoteOut] = Field(default_factory=list)
  dealer_tags: list[DealerEventTagOut] = Field(default_factory=list)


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
