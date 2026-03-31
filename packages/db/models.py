from sqlalchemy import Column, Integer, String, Boolean, ForeignKey, DateTime, Float, Enum, JSON, LargeBinary, Text
from datetime import datetime
from .database import Base
from packages.core.enums import (
    ActorType,
    ConversationChannel,
    ConversationState,
    FeeLineType,
    FinanceMode,
    GateStatus,
    GateType,
    MessageDirection,
    PolicyRuleSeverity,
    QuoteStatus,
    RequestStatus,
)

class Buyer(Base):
    __tablename__ = "buyers"
    id = Column(Integer, primary_key=True, index=True)
    account_status = Column(String, default="active")
    subscription_tier = Column(String, default="free")
    home_state = Column(String)
    email = Column(String, unique=True, index=True)
    phone = Column(String, nullable=True)
    legal_name = Column(String)
    password_hash = Column(String, nullable=True)
    active = Column(Boolean, default=True)
    approvals_json = Column(JSON, default=dict)
    created_at = Column(DateTime, default=datetime.utcnow)
    last_login_at = Column(DateTime, nullable=True)


class OperatorUser(Base):
    __tablename__ = "operator_users"
    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True, nullable=False)
    name = Column(String, nullable=False)
    role = Column(String, nullable=False, default="admin")
    password_hash = Column(String, nullable=False)
    active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    last_login_at = Column(DateTime, nullable=True)


class VehicleRequest(Base):
    __tablename__ = "vehicle_requests"
    id = Column(Integer, primary_key=True, index=True)
    buyer_id = Column(Integer, ForeignKey("buyers.id"))
    purchase_state = Column(String, nullable=True)
    search_city = Column(String, nullable=True)
    make = Column(String)
    model = Column(String)
    trim = Column(String)
    year_range = Column(String)
    drivetrain = Column(String)
    color_preferences = Column(JSON, default=list)
    option_constraints = Column(JSON, default=list)
    msrp_cap = Column(Float)
    target_otd = Column(Float)
    finance_mode = Column(Enum(FinanceMode))
    radius_miles = Column(Integer)
    status = Column(Enum(RequestStatus), default=RequestStatus.SOURCING)
    notes = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

class Dealer(Base):
    __tablename__ = "dealers"
    id = Column(Integer, primary_key=True, index=True)
    rooftop_name = Column(String)
    group_name = Column(String)
    state = Column(String)
    city = Column(String)
    franchise_brand = Column(String)
    primary_domain = Column(String)
    contact_name = Column(String, nullable=True)
    contact_email = Column(String, nullable=True)
    response_score = Column(Float, default=0.0)
    active = Column(Boolean, default=True)


class Artifact(Base):
    __tablename__ = "artifacts"
    id = Column(String, primary_key=True, index=True)
    vehicle_request_id = Column(Integer, ForeignKey("vehicle_requests.id"), nullable=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id"), nullable=True)
    filename = Column(String, nullable=False)
    content_type = Column(String, nullable=False)
    size_bytes = Column(Integer, nullable=False)
    sha256 = Column(String, nullable=False)
    extracted_text = Column(String, nullable=True)
    uploaded_by_email = Column(String, nullable=True)
    blob_bytes = Column(LargeBinary, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)

class InventoryUnit(Base):
    __tablename__ = "inventory_units"
    id = Column(Integer, primary_key=True, index=True)
    dealer_id = Column(Integer, ForeignKey("dealers.id"))
    year_range = Column(String, nullable=True)
    make = Column(String, nullable=True)
    model = Column(String, nullable=True)
    trim = Column(String, nullable=True)
    drivetrain = Column(String, nullable=True)
    vin = Column(String, unique=True, index=True)
    stock_number = Column(String)
    msrp = Column(Float)
    advertised_price = Column(Float)
    listing_url = Column(String)
    availability_status = Column(String)
    source = Column(String, nullable=True)
    source_metadata = Column(JSON, default=dict)
    first_seen_at = Column(DateTime, default=datetime.utcnow)
    last_seen_at = Column(DateTime, default=datetime.utcnow)

class Conversation(Base):
    __tablename__ = "conversations"
    id = Column(Integer, primary_key=True, index=True)
    buyer_id = Column(Integer, ForeignKey("buyers.id"))
    dealer_id = Column(Integer, ForeignKey("dealers.id"))
    vehicle_request_id = Column(Integer, ForeignKey("vehicle_requests.id"))
    channel = Column(Enum(ConversationChannel))
    state = Column(Enum(ConversationState))
    subject_line = Column(String, nullable=True)
    thread_token = Column(String, nullable=True)
    external_thread_key = Column(String, nullable=True)
    dealer_email = Column(String, nullable=True)
    last_message_at = Column(DateTime, nullable=True)
    disclosure_version = Column(String)
    policy_snapshot_id = Column(String)

class Message(Base):
    __tablename__ = "messages"
    id = Column(Integer, primary_key=True, index=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id"))
    provider = Column(String, default="unknown")
    provider_message_id = Column(String, nullable=True, index=True)
    internet_message_id = Column(String, nullable=True, index=True)
    direction = Column(Enum(MessageDirection))
    channel = Column(Enum(ConversationChannel))
    subject = Column(String)
    body_text = Column(String)
    body_html = Column(Text, nullable=True)
    from_address = Column(String, nullable=True)
    to_address = Column(String, nullable=True)
    external_message_id = Column(String, nullable=True)
    in_reply_to = Column(String, nullable=True)
    references_raw = Column(Text, nullable=True)
    thread_id = Column(String, nullable=True)
    raw_payload_path = Column(String, nullable=True)
    raw_payload = Column(JSON)
    delivery_status = Column(String, nullable=True, default="draft")
    parse_status = Column(String, nullable=True, default="pending")
    imap_uid = Column(String, nullable=True, index=True)
    sent_at = Column(DateTime, nullable=True)
    received_at = Column(DateTime, nullable=True)
    model_trace_id = Column(String, nullable=True)
    policy_decision_id = Column(String, nullable=True)
    policy_status = Column(String, nullable=True)

class Quote(Base):
    __tablename__ = "quotes"
    id = Column(Integer, primary_key=True, index=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id"))
    dealer_id = Column(Integer, ForeignKey("dealers.id"))
    inventory_unit_id = Column(Integer, ForeignKey("inventory_units.id"), nullable=True)
    source_message_id = Column(Integer, ForeignKey("messages.id"), nullable=True)
    source_artifact_id = Column(String, nullable=True)
    vehicle_price = Column(Float)
    dealer_discount = Column(Float)
    manufacturer_incentives = Column(Float)
    dealer_addons_total = Column(Float)
    doc_fee = Column(Float)
    tax = Column(Float)
    registration = Column(Float)
    other_fees_total = Column(Float)
    out_the_door_total = Column(Float)
    clean_out_the_door_total = Column(Float)
    comparable_score = Column(Float)
    parse_confidence = Column(Float)
    status = Column(Enum(QuoteStatus))

class FeeLine(Base):
    __tablename__ = "fee_lines"
    id = Column(Integer, primary_key=True, index=True)
    quote_id = Column(Integer, ForeignKey("quotes.id"))
    line_type = Column(Enum(FeeLineType))
    label = Column(String)
    amount = Column(Float)
    is_mandatory = Column(Boolean, default=True)
    is_suspicious = Column(Boolean, default=False)
    notes = Column(String, nullable=True)

class DealerEventTag(Base):
    __tablename__ = "dealer_event_tags"
    id = Column(Integer, primary_key=True, index=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id"))
    message_id = Column(Integer, ForeignKey("messages.id"), nullable=True)
    quote_id = Column(Integer, ForeignKey("quotes.id"), nullable=True)
    tag = Column(String)
    confidence = Column(Float)
    evidence_ref = Column(String)
    created_at = Column(DateTime, default=datetime.utcnow)

class ApprovalGate(Base):
    __tablename__ = "approval_gates"
    id = Column(Integer, primary_key=True, index=True)
    buyer_id = Column(Integer, ForeignKey("buyers.id"))
    conversation_id = Column(Integer, ForeignKey("conversations.id"), nullable=True)
    message_id = Column(Integer, ForeignKey("messages.id"), nullable=True)
    gate_type = Column(Enum(GateType))
    summary = Column(String)
    metadata_json = Column(JSON, default=dict)
    status = Column(Enum(GateStatus), default=GateStatus.PENDING)
    created_at = Column(DateTime, default=datetime.utcnow)
    resolved_at = Column(DateTime, nullable=True)

class PolicyRule(Base):
    __tablename__ = "policy_rules"
    id = Column(Integer, primary_key=True, index=True)
    state_code = Column(String)
    channel = Column(String)
    rule_type = Column(String)
    severity = Column(Enum(PolicyRuleSeverity))
    config_json = Column(JSON)
    active_from = Column(DateTime)
    active_to = Column(DateTime, nullable=True)

class AuditEvent(Base):
    __tablename__ = "audit_events"
    id = Column(Integer, primary_key=True, index=True)
    actor_type = Column(Enum(ActorType))
    actor_id = Column(String)
    event_type = Column(String)
    entity_type = Column(String)
    entity_id = Column(String)
    payload_json = Column(JSON)
    created_at = Column(DateTime, default=datetime.utcnow)


class BenchmarkSnapshot(Base):
    __tablename__ = "benchmark_snapshots"
    id = Column(Integer, primary_key=True, index=True)
    vehicle_request_id = Column(Integer, ForeignKey("vehicle_requests.id"), nullable=False)
    basis_quote_id = Column(Integer, ForeignKey("quotes.id"), nullable=True)
    sample_size = Column(Integer, default=0)
    best_clean_otd = Column(Float, nullable=False)
    median_clean_otd = Column(Float, nullable=False)
    target_low_otd = Column(Float, nullable=False)
    target_high_otd = Column(Float, nullable=False)
    strong_deal_threshold = Column(Float, nullable=False)
    walk_away_threshold = Column(Float, nullable=False)
    recommended_next_counter = Column(Float, nullable=False)
    summary_json = Column(JSON, default=dict)
    created_at = Column(DateTime, default=datetime.utcnow)


class EmailDeliveryEvent(Base):
    __tablename__ = "email_delivery_events"
    id = Column(Integer, primary_key=True, index=True)
    message_id = Column(Integer, ForeignKey("messages.id"), nullable=False, index=True)
    provider = Column(String, nullable=False)
    event_type = Column(String, nullable=False)
    provider_event_id = Column(String, nullable=True, index=True)
    occurred_at = Column(DateTime, nullable=False)
    payload_json = Column(JSON, default=dict)
    created_at = Column(DateTime, default=datetime.utcnow)


class MessageAttachment(Base):
    __tablename__ = "message_attachments"
    id = Column(Integer, primary_key=True, index=True)
    message_id = Column(Integer, ForeignKey("messages.id"), nullable=False, index=True)
    artifact_id = Column(String, ForeignKey("artifacts.id"), nullable=True)
    filename = Column(String, nullable=False)
    content_type = Column(String, nullable=False)
    size_bytes = Column(Integer, nullable=False)
    storage_path = Column(String, nullable=False)
    sha256 = Column(String, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
