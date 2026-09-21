from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Date,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)

from packages.core.time import utc_now

from .database import Base
from packages.core.enums import (
    ActorType,
    ClosingAuditStatus,
    ClosingDocumentType,
    ClosingDriftSeverity,
    ClosingDriftType,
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

AUTOPILOT_OUTREACH_RUN_EXECUTION_STATUSES = frozenset(
    {"executing", "sent", "partially_sent", "failed"}
)
AUTOPILOT_NEGOTIATION_STATUSES = frozenset(
    {
        "not_started",
        "active",
        "awaiting_buyer",
        "completed",
        "failed",
        "cancelled",
    }
)
AUTOPILOT_NEGOTIATION_TOUCH_STATUSES = frozenset(
    {
        "scheduled",
        "claimed",
        "drafted",
        "approval_required",
        "sent",
        "skipped",
        "blocked",
        "failed",
    }
)
AUTOPILOT_NEGOTIATION_TOUCH_KINDS = frozenset(
    {
        "follow_up",
        "tag_reply",
        "clarification",
        "counter",
        "hold_notice",
    }
)
AUTOPILOT_DISPATCH_STATUSES = frozenset(
    {"claimed", "sending", "sent", "blocked", "failed", "delivery_unknown"}
)
AUTOPILOT_DISPATCH_CAP_SCOPES = frozenset({"dealer", "request", "global"})

class Buyer(Base):
    __tablename__ = "buyers"
    id = Column(Integer, primary_key=True, index=True)
    account_status = Column(String, default="active")
    subscription_tier = Column(String, default="free")
    home_state = Column(String)
    email = Column(String, unique=True, index=True)
    phone = Column(String, nullable=True)
    sms_opt_in = Column(Boolean, default=False)
    sms_opt_in_text_version = Column(String, nullable=True)
    sms_opt_in_text = Column(Text, nullable=True)
    sms_opt_in_timestamp = Column(DateTime, nullable=True)
    sms_opt_in_source_path = Column(String, nullable=True)
    sms_opt_in_ip = Column(String, nullable=True)
    sms_opt_in_user_agent = Column(String, nullable=True)
    legal_name = Column(String)
    password_hash = Column(String, nullable=True)
    active = Column(Boolean, default=True)
    session_version = Column(Integer, nullable=False, default=1)
    approvals_json = Column(JSON, default=dict)
    created_at = Column(DateTime, default=utc_now)
    last_login_at = Column(DateTime, nullable=True)


class BuyerNotificationPreference(Base):
    __tablename__ = "buyer_notification_preferences"
    __table_args__ = (
        UniqueConstraint(
            "buyer_id",
            name="uq_buyer_notification_preferences_buyer_id",
        ),
        CheckConstraint(
            "unsubscribe_token_version > 0",
            name="ck_buyer_notification_preferences_token_version",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    buyer_id = Column(
        Integer,
        ForeignKey("buyers.id"),
        nullable=False,
        index=True,
    )
    email_enabled = Column(Boolean, nullable=False, default=True)
    new_quote_enabled = Column(Boolean, nullable=False, default=True)
    pending_approval_enabled = Column(Boolean, nullable=False, default=True)
    run_completion_enabled = Column(Boolean, nullable=False, default=True)
    dealer_reply_enabled = Column(Boolean, nullable=False, default=True)
    report_ready_enabled = Column(Boolean, nullable=False, default=True)
    email_suppressed_at = Column(DateTime, nullable=True)
    email_suppression_reason = Column(String, nullable=True)
    unsubscribe_token_version = Column(Integer, nullable=False, default=1)
    unsubscribed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now, nullable=False)
    updated_at = Column(
        DateTime,
        default=utc_now,
        onupdate=utc_now,
        nullable=False,
    )


class BuyerNotificationDelivery(Base):
    __tablename__ = "buyer_notification_deliveries"
    __table_args__ = (
        UniqueConstraint(
            "buyer_id",
            "notification_type",
            "source_entity_type",
            "source_entity_id",
            name="uq_buyer_notification_deliveries_source",
        ),
        CheckConstraint(
            "notification_type IN "
            "('new_quote', 'pending_approval', 'run_completion', "
            "'payment_receipt', 'refund_issued', 'pilot_cancelled', "
            "'dealer_reply_no_quote', 'report_ready')",
            name="ck_buyer_notification_deliveries_type",
        ),
        CheckConstraint(
            "status IN ('pending', 'sending', 'sent', 'skipped', 'failed')",
            name="ck_buyer_notification_deliveries_status",
        ),
        CheckConstraint(
            "attempt_count >= 0",
            name="ck_buyer_notification_deliveries_attempt_count",
        ),
        Index(
            "ix_buyer_notification_deliveries_due",
            "status",
            "next_attempt_at",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    buyer_id = Column(
        Integer,
        ForeignKey("buyers.id"),
        nullable=False,
        index=True,
    )
    notification_type = Column(String, nullable=False, index=True)
    source_entity_type = Column(String, nullable=False, index=True)
    source_entity_id = Column(String, nullable=False, index=True)
    status = Column(String, nullable=False, default="pending", index=True)
    attempt_count = Column(Integer, nullable=False, default=0)
    next_attempt_at = Column(DateTime, nullable=True, index=True)
    claimed_at = Column(DateTime, nullable=True)
    last_attempt_at = Column(DateTime, nullable=True)
    sent_at = Column(DateTime, nullable=True)
    skipped_at = Column(DateTime, nullable=True)
    provider = Column(String, nullable=True)
    provider_message_id_sha256 = Column(String(64), nullable=True)
    template_name = Column(String, nullable=True)
    template_version = Column(String, nullable=True)
    failure_code = Column(String, nullable=True)
    created_at = Column(DateTime, default=utc_now, nullable=False, index=True)
    updated_at = Column(
        DateTime,
        default=utc_now,
        onupdate=utc_now,
        nullable=False,
    )


class AuthIdentity(Base):
    __tablename__ = "auth_identities"
    __table_args__ = (
        UniqueConstraint("issuer", "subject", name="uq_auth_identities_issuer_subject"),
        UniqueConstraint("provider", "subject", name="uq_auth_identities_provider_subject"),
        UniqueConstraint("provider", "provider_subject", name="uq_auth_identities_provider_provider_subject"),
    )

    id = Column(Integer, primary_key=True, index=True)
    buyer_id = Column(Integer, ForeignKey("buyers.id"), nullable=False, index=True)
    provider = Column(String, nullable=False, default="oidc")
    issuer = Column(String, nullable=False, index=True)
    subject = Column(String, nullable=False, index=True)
    provider_subject = Column(String, nullable=False, index=True)
    email = Column(String, nullable=True, index=True)
    email_verified = Column(Boolean, nullable=False, default=False)
    name = Column(String, nullable=True)
    picture_url = Column(String, nullable=True)
    raw_profile_json = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)
    last_login_at = Column(DateTime, nullable=True)


class BuyerIdentityVerification(Base):
    __tablename__ = "buyer_identity_verifications"
    __table_args__ = (
        UniqueConstraint("buyer_id", "vehicle_request_id", name="uq_buyer_identity_verifications_buyer_request"),
        UniqueConstraint("stripe_verification_session_id", name="uq_buyer_identity_verifications_stripe_session"),
    )

    id = Column(Integer, primary_key=True, index=True)
    buyer_id = Column(Integer, ForeignKey("buyers.id"), nullable=False, index=True)
    vehicle_request_id = Column(Integer, ForeignKey("vehicle_requests.id"), nullable=False, index=True)
    provider = Column(String, nullable=False, default="stripe_identity")
    status = Column(String, nullable=False, default="not_started", index=True)
    stripe_verification_session_id = Column(String, nullable=True, index=True)
    stripe_verification_flow_id = Column(String, nullable=True, index=True)
    email_verified = Column(Boolean, nullable=False, default=False)
    phone_verified = Column(Boolean, nullable=False, default=False)
    verified_email_hash = Column(String, nullable=True)
    verified_phone_hash = Column(String, nullable=True)
    last_error_code = Column(String, nullable=True)
    last_provider_event_id = Column(String, nullable=True, index=True)
    provider_payload_summary_json = Column(JSON, default=dict)
    status_history_json = Column(JSON, default=list)
    metadata_json = Column(JSON, default=dict)
    verified_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now, index=True)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)


class BuyerContactMethod(Base):
    __tablename__ = "buyer_contact_methods"
    __table_args__ = (
        UniqueConstraint("buyer_id", "contact_type", "value_hash", name="uq_buyer_contact_methods_buyer_type_hash"),
    )

    id = Column(Integer, primary_key=True, index=True)
    buyer_id = Column(Integer, ForeignKey("buyers.id"), nullable=False, index=True)
    vehicle_request_id = Column(Integer, ForeignKey("vehicle_requests.id"), nullable=True, index=True)
    contact_type = Column(String, nullable=False, default="phone", index=True)
    value_hash = Column(String, nullable=False, index=True)
    value_last4 = Column(String, nullable=True)
    status = Column(String, nullable=False, default="active", index=True)
    verified = Column(Boolean, nullable=False, default=False)
    verified_source = Column(String, nullable=True)
    verified_at = Column(DateTime, nullable=True)
    metadata_json = Column(JSON, default=dict)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)


class BuyerCommunicationConsent(Base):
    __tablename__ = "buyer_communication_consents"
    __table_args__ = (
        UniqueConstraint(
            "buyer_id",
            "vehicle_request_id",
            "channel",
            "purpose",
            name="uq_buyer_communication_consents_buyer_request_channel_purpose",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    buyer_id = Column(Integer, ForeignKey("buyers.id"), nullable=False, index=True)
    vehicle_request_id = Column(Integer, ForeignKey("vehicle_requests.id"), nullable=True, index=True)
    contact_method_id = Column(Integer, ForeignKey("buyer_contact_methods.id"), nullable=True, index=True)
    channel = Column(String, nullable=False, default="sms", index=True)
    purpose = Column(String, nullable=False, default="autopilot_status", index=True)
    status = Column(String, nullable=False, default="not_set", index=True)
    consent_text_version = Column(String, nullable=True)
    consent_text = Column(Text, nullable=True)
    source = Column(String, nullable=True)
    source_path = Column(String, nullable=True)
    ip_address = Column(String, nullable=True)
    user_agent = Column(String, nullable=True)
    consented_at = Column(DateTime, nullable=True)
    declined_at = Column(DateTime, nullable=True)
    revoked_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)


class SmsMessage(Base):
    __tablename__ = "sms_messages"
    __table_args__ = (
        UniqueConstraint("provider_message_id", name="uq_sms_messages_provider_message_id"),
        Index("ix_sms_messages_buyer_request_direction", "buyer_id", "vehicle_request_id", "direction"),
    )

    id = Column(Integer, primary_key=True, index=True)
    buyer_id = Column(Integer, ForeignKey("buyers.id"), nullable=True, index=True)
    vehicle_request_id = Column(Integer, ForeignKey("vehicle_requests.id"), nullable=True, index=True)
    contact_method_id = Column(Integer, ForeignKey("buyer_contact_methods.id"), nullable=True, index=True)
    provider = Column(String, nullable=False, default="twilio", index=True)
    provider_message_id = Column(String, nullable=True, index=True)
    direction = Column(String, nullable=False, index=True)
    channel = Column(String, nullable=False, default="sms", index=True)
    from_hash = Column(String, nullable=True)
    from_last4 = Column(String, nullable=True)
    to_hash = Column(String, nullable=True)
    to_last4 = Column(String, nullable=True)
    body_template_key = Column(String, nullable=True)
    body_redacted = Column(Text, nullable=True)
    status = Column(String, nullable=False, default="received", index=True)
    failure_code = Column(String, nullable=True)
    raw_payload_summary_json = Column(JSON, default=dict)
    metadata_json = Column(JSON, default=dict)
    sent_at = Column(DateTime, nullable=True)
    received_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)


class OperatorUser(Base):
    __tablename__ = "operator_users"
    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True, nullable=False)
    name = Column(String, nullable=False)
    role = Column(String, nullable=False, default="admin")
    password_hash = Column(String, nullable=False)
    active = Column(Boolean, default=True)
    session_version = Column(Integer, nullable=False, default=1)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)
    last_login_at = Column(DateTime, nullable=True)


class VehicleRequest(Base):
    __tablename__ = "vehicle_requests"
    id = Column(Integer, primary_key=True, index=True)
    buyer_id = Column(Integer, ForeignKey("buyers.id"))
    purchase_state = Column(String, nullable=True)
    search_city = Column(String, nullable=True)
    registration_zip = Column(String, nullable=True)
    registration_county = Column(String, nullable=True)
    registration_state = Column(String, nullable=True)
    make = Column(String)
    model = Column(String)
    trim = Column(String)
    year_range = Column(String)
    drivetrain = Column(String)
    color_preferences = Column(JSON, default=list)
    option_constraints = Column(JSON, default=list)
    msrp_cap = Column(Float)
    target_otd = Column(Float)
    walk_away_otd = Column(Float, nullable=True)
    finance_mode = Column(Enum(FinanceMode))
    pricing_mode = Column(String, nullable=True)
    target_mode = Column(String, nullable=True)
    pricing_confidence = Column(String, nullable=True)
    radius_miles = Column(Integer)
    status = Column(Enum(RequestStatus), default=RequestStatus.SOURCING)
    notes = Column(String, nullable=True)
    buyer_sms_phone = Column(String, nullable=True)
    sms_opt_in = Column(Boolean, default=False)
    sms_opt_in_text_version = Column(String, nullable=True)
    sms_opt_in_text = Column(Text, nullable=True)
    sms_opt_in_timestamp = Column(DateTime, nullable=True)
    sms_opt_in_source_path = Column(String, nullable=True)
    sms_opt_in_ip = Column(String, nullable=True)
    sms_opt_in_user_agent = Column(String, nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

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
    do_not_call = Column(Boolean, default=False)
    suppress_voice = Column(Boolean, default=False)
    voice_suppression_reason = Column(String, nullable=True)
    voice_suppression_source = Column(String, nullable=True)
    voice_suppressed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)


class DealerContactPoint(Base):
    __tablename__ = "dealer_contact_points"
    id = Column(Integer, primary_key=True, index=True)
    dealer_id = Column(Integer, ForeignKey("dealers.id"), nullable=False, index=True)
    channel = Column(String, nullable=False)
    label = Column(String, nullable=True)
    contact_value = Column(String, nullable=True)
    endpoint_url = Column(String, nullable=True)
    contact_role = Column(String, nullable=True)
    route_priority = Column(Integer, default=100)
    score = Column(Float, default=0.0)
    discovery_source = Column(String, nullable=True)
    metadata_json = Column(JSON, default=dict)
    is_active = Column(Boolean, default=True)
    last_verified_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now)


class RouteStrategy(Base):
    __tablename__ = "route_strategies"
    id = Column(Integer, primary_key=True, index=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id"), nullable=True, index=True)
    dealer_id = Column(Integer, ForeignKey("dealers.id"), nullable=True, index=True)
    selected_contact_point_id = Column(Integer, ForeignKey("dealer_contact_points.id"), nullable=True)
    channel = Column(String, nullable=False)
    strategy_type = Column(String, nullable=False, default="best_available")
    score = Column(Float, default=0.0)
    rationale_json = Column(JSON, default=list)
    policy_status = Column(String, nullable=True, default="pending")
    created_at = Column(DateTime, default=utc_now)


class AutomationRecoveryAction(Base):
    __tablename__ = "automation_recovery_actions"
    __table_args__ = (UniqueConstraint("idempotency_key", name="uq_automation_recovery_actions_idempotency_key"),)

    id = Column(Integer, primary_key=True, index=True)
    idempotency_key = Column(String, nullable=False, index=True)
    action_type = Column(String, nullable=False, index=True)
    channel = Column(String, nullable=True, index=True)
    status = Column(String, nullable=False, default="planned", index=True)
    vehicle_request_id = Column(Integer, ForeignKey("vehicle_requests.id"), nullable=True, index=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id"), nullable=True, index=True)
    dealer_id = Column(Integer, ForeignKey("dealers.id"), nullable=True, index=True)
    message_id = Column(Integer, ForeignKey("messages.id"), nullable=True, index=True)
    requested_by_operator = Column(String, nullable=True, index=True)
    dry_run = Column(Boolean, default=True)
    reason = Column(String, nullable=True)
    plan_json = Column(JSON, default=dict)
    result_json = Column(JSON, default=dict)
    policy_decision_json = Column(JSON, default=dict)
    audit_event_id = Column(Integer, ForeignKey("audit_events.id"), nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)
    executed_at = Column(DateTime, nullable=True)


class AutopilotActivationRequest(Base):
    __tablename__ = "autopilot_activation_requests"
    __table_args__ = (
        UniqueConstraint("vehicle_request_id", name="uq_autopilot_activation_requests_vehicle_request_id"),
    )

    id = Column(Integer, primary_key=True, index=True)
    buyer_id = Column(Integer, ForeignKey("buyers.id"), nullable=False, index=True)
    vehicle_request_id = Column(Integer, ForeignKey("vehicle_requests.id"), nullable=False, index=True)
    status = Column(String, nullable=False, default="requested", index=True)
    readiness_snapshot_json = Column(JSON, default=dict)
    requested_at = Column(DateTime, default=utc_now, index=True)
    requested_by_buyer_id = Column(Integer, ForeignKey("buyers.id"), nullable=True, index=True)
    reviewed_at = Column(DateTime, nullable=True)
    reviewed_by_operator_id = Column(Integer, ForeignKey("operator_users.id"), nullable=True, index=True)
    kickoff_plan_json = Column(JSON, default=dict)
    blocked_reason = Column(String, nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)


class AutopilotActivationPayment(Base):
    __tablename__ = "autopilot_activation_payments"
    __table_args__ = (
        UniqueConstraint("activation_request_id", name="uq_autopilot_activation_payments_activation"),
        UniqueConstraint("idempotency_key", name="uq_autopilot_activation_payments_idempotency_key"),
        Index("ix_autopilot_payments_refund_credit_status", "refund_credit_eligibility_status"),
    )

    id = Column(Integer, primary_key=True, index=True)
    buyer_id = Column(Integer, ForeignKey("buyers.id"), nullable=False, index=True)
    vehicle_request_id = Column(Integer, ForeignKey("vehicle_requests.id"), nullable=False, index=True)
    activation_request_id = Column(Integer, ForeignKey("autopilot_activation_requests.id"), nullable=False, index=True)
    provider = Column(String, nullable=False, default="stripe", index=True)
    status = Column(String, nullable=False, default="not_started", index=True)
    mode = Column(String, nullable=False, default="disabled", index=True)
    amount_cents = Column(Integer, nullable=True)
    currency = Column(String, nullable=False, default="usd")
    beta_policy_version = Column(String, nullable=False, default="founding-autopilot-beta-v1")
    idempotency_key = Column(String, nullable=False, index=True)
    checkout_session_id = Column(String, nullable=True, index=True)
    payment_intent_id = Column(String, nullable=True, index=True)
    customer_id = Column(String, nullable=True, index=True)
    checkout_url = Column(Text, nullable=True)
    last_provider_event_id = Column(String, nullable=True, index=True)
    provider_payload_summary_json = Column(JSON, default=dict)
    status_history_json = Column(JSON, default=list)
    metadata_json = Column(JSON, default=dict)
    refund_or_credit_window_ends_at = Column(DateTime, nullable=True)
    refund_credit_eligibility_status = Column(String, nullable=True, default="not_evaluated")
    refund_credit_basis_json = Column(JSON, default=dict)
    eligibility_checked_at = Column(DateTime, nullable=True)
    checkout_created_at = Column(DateTime, nullable=True)
    authorized_at = Column(DateTime, nullable=True)
    paid_at = Column(DateTime, nullable=True)
    refunded_at = Column(DateTime, nullable=True)
    credit_issued_at = Column(DateTime, nullable=True)
    expired_at = Column(DateTime, nullable=True)
    failed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now, index=True)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)


class Purchase(Base):
    __tablename__ = "purchases"
    __table_args__ = (
        UniqueConstraint(
            "buyer_id",
            "idempotency_key",
            name="uq_purchases_buyer_idempotency_key",
        ),
        UniqueConstraint(
            "provider",
            "checkout_session_id",
            name="uq_purchases_provider_checkout_session",
        ),
        UniqueConstraint(
            "provider",
            "payment_intent_id",
            name="uq_purchases_provider_payment_intent",
        ),
        Index(
            "ix_purchases_buyer_package_status",
            "buyer_id",
            "package_id",
            "status",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    buyer_id = Column(Integer, ForeignKey("buyers.id"), nullable=False, index=True)
    vehicle_request_id = Column(
        Integer,
        ForeignKey("vehicle_requests.id"),
        nullable=True,
        index=True,
    )
    package_id = Column(String, nullable=False, index=True)
    package_catalog_version = Column(String, nullable=False)
    package_snapshot_json = Column(JSON, nullable=False, default=dict)
    scope_type = Column(String, nullable=False, default="vehicle_request", index=True)
    provider = Column(String, nullable=False, default="stripe", index=True)
    expected_provider_price_id = Column(String, nullable=True, index=True)
    expected_livemode = Column(Boolean, nullable=True)
    status = Column(String, nullable=False, default="pending", index=True)
    entitlement_status = Column(
        String,
        nullable=False,
        default="pending",
        index=True,
    )
    mode = Column(String, nullable=False, default="disabled", index=True)
    amount_cents = Column(Integer, nullable=False)
    currency = Column(String, nullable=False, default="usd")
    idempotency_key = Column(String, nullable=False)
    checkout_session_id = Column(String, nullable=True, index=True)
    payment_intent_id = Column(String, nullable=True, index=True)
    customer_id = Column(String, nullable=True, index=True)
    checkout_url = Column(Text, nullable=True)
    provider_payload_summary_json = Column(JSON, nullable=False, default=dict)
    metadata_json = Column(JSON, nullable=False, default=dict)
    checkout_created_at = Column(DateTime, nullable=True)
    paid_at = Column(DateTime, nullable=True)
    refunded_at = Column(DateTime, nullable=True)
    expired_at = Column(DateTime, nullable=True)
    failed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now, nullable=False, index=True)
    updated_at = Column(
        DateTime,
        default=utc_now,
        onupdate=utc_now,
        nullable=False,
    )


class PurchaseProviderEvent(Base):
    __tablename__ = "purchase_provider_events"
    __table_args__ = (
        UniqueConstraint(
            "provider",
            "event_id",
            name="uq_purchase_provider_events_provider_event",
        ),
        Index(
            "ix_purchase_provider_events_purchase_type",
            "purchase_id",
            "event_type",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    purchase_id = Column(
        Integer,
        ForeignKey("purchases.id"),
        nullable=True,
        index=True,
    )
    provider = Column(String, nullable=False, default="stripe", index=True)
    event_id = Column(String, nullable=False)
    event_type = Column(String, nullable=False, index=True)
    status = Column(String, nullable=False, default="received", index=True)
    payload_summary_json = Column(JSON, nullable=False, default=dict)
    processed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now, nullable=False, index=True)


class EntitlementUsage(Base):
    __tablename__ = "entitlement_usages"
    __table_args__ = (
        UniqueConstraint(
            "purchase_id",
            "idempotency_key",
            name="uq_entitlement_usages_purchase_idempotency",
        ),
        Index(
            "ix_entitlement_usages_purchase_capability",
            "purchase_id",
            "capability",
        ),
        Index(
            "ix_entitlement_usages_buyer_request",
            "buyer_id",
            "vehicle_request_id",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    purchase_id = Column(
        Integer,
        ForeignKey("purchases.id"),
        nullable=False,
        index=True,
    )
    buyer_id = Column(Integer, ForeignKey("buyers.id"), nullable=False, index=True)
    vehicle_request_id = Column(
        Integer,
        ForeignKey("vehicle_requests.id"),
        nullable=True,
        index=True,
    )
    capability = Column(String, nullable=False, index=True)
    units = Column(Integer, nullable=False, default=1)
    resource_type = Column(String, nullable=True, index=True)
    resource_id = Column(String, nullable=True, index=True)
    idempotency_key = Column(String, nullable=False)
    metadata_json = Column(JSON, nullable=False, default=dict)
    created_at = Column(DateTime, default=utc_now, nullable=False, index=True)


class AutopilotPreflightReport(Base):
    __tablename__ = "autopilot_preflight_reports"

    id = Column(Integer, primary_key=True, index=True)
    buyer_id = Column(Integer, ForeignKey("buyers.id"), nullable=False, index=True)
    vehicle_request_id = Column(Integer, ForeignKey("vehicle_requests.id"), nullable=False, index=True)
    activation_request_id = Column(Integer, ForeignKey("autopilot_activation_requests.id"), nullable=False, index=True)
    approval_gate_id = Column(Integer, ForeignKey("approval_gates.id"), nullable=True, index=True)
    status = Column(String, nullable=False, index=True)
    readiness_snapshot_json = Column(JSON, default=dict)
    kickoff_draft_snapshot_json = Column(JSON, default=dict)
    authorization_snapshot_json = Column(JSON, default=dict)
    channel_health_snapshot_json = Column(JSON, default=dict)
    policy_decision_json = Column(JSON, default=dict)
    recommended_first_channel = Column(String, nullable=True)
    blocked_reasons_json = Column(JSON, default=list)
    warnings_json = Column(JSON, default=list)
    forbidden_side_effects_confirmed = Column(Boolean, default=False)
    side_effect_counts_json = Column(JSON, default=dict)
    created_by_operator_id = Column(Integer, ForeignKey("operator_users.id"), nullable=True, index=True)
    created_at = Column(DateTime, default=utc_now, index=True)


class AutopilotOutreachRun(Base):
    __tablename__ = "autopilot_outreach_runs"
    __table_args__ = (
        CheckConstraint(
            "negotiation_status IN ('not_started', 'active', "
            "'awaiting_buyer', 'completed', 'failed', 'cancelled')",
            name="ck_autopilot_outreach_runs_negotiation_status",
        ),
        Index(
            "ix_autopilot_outreach_runs_negotiation_due",
            "negotiation_status",
            "next_action_at",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    buyer_id = Column(Integer, ForeignKey("buyers.id"), nullable=False, index=True)
    vehicle_request_id = Column(Integer, ForeignKey("vehicle_requests.id"), nullable=False, index=True)
    activation_request_id = Column(Integer, ForeignKey("autopilot_activation_requests.id"), nullable=False, index=True)
    preflight_report_id = Column(Integer, ForeignKey("autopilot_preflight_reports.id"), nullable=False, index=True)
    approval_gate_id = Column(Integer, ForeignKey("approval_gates.id"), nullable=True, index=True)
    status = Column(String, nullable=False, index=True)
    negotiation_status = Column(
        String,
        nullable=False,
        default="not_started",
        index=True,
    )
    negotiation_started_at = Column(DateTime, nullable=True, index=True)
    negotiation_completed_at = Column(DateTime, nullable=True, index=True)
    next_action_at = Column(DateTime, nullable=True, index=True)
    idempotency_key = Column(String, nullable=False, unique=True, index=True)
    recommended_first_channel = Column(String, nullable=True)
    kickoff_draft_snapshot_json = Column(JSON, default=dict)
    preflight_snapshot_json = Column(JSON, default=dict)
    authorization_snapshot_json = Column(JSON, default=dict)
    dealer_channel_plan_json = Column(JSON, default=dict)
    policy_decision_json = Column(JSON, default=dict)
    forbidden_side_effects_confirmed = Column(Boolean, default=False)
    side_effect_counts_json = Column(JSON, default=dict)
    staged_by_operator_id = Column(Integer, ForeignKey("operator_users.id"), nullable=True, index=True)
    staged_at = Column(DateTime, default=utc_now, index=True)
    expires_at = Column(DateTime, nullable=True, index=True)
    cancelled_at = Column(DateTime, nullable=True, index=True)
    cancel_reason = Column(String, nullable=True)
    created_at = Column(DateTime, default=utc_now, index=True)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)


class AutopilotDealerTargetSet(Base):
    __tablename__ = "autopilot_dealer_target_sets"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_autopilot_dealer_target_sets_idempotency_key"),
    )

    id = Column(Integer, primary_key=True, index=True)
    buyer_id = Column(Integer, ForeignKey("buyers.id"), nullable=False, index=True)
    vehicle_request_id = Column(Integer, ForeignKey("vehicle_requests.id"), nullable=False, index=True)
    activation_request_id = Column(Integer, ForeignKey("autopilot_activation_requests.id"), nullable=False, index=True)
    outreach_run_id = Column(Integer, ForeignKey("autopilot_outreach_runs.id"), nullable=False, index=True)
    status = Column(String, nullable=False, index=True)
    idempotency_key = Column(String, nullable=False, index=True)
    source = Column(String, nullable=False, default="staged_run_snapshot")
    strategy_version = Column(String, nullable=False)
    target_count = Column(Integer, default=0)
    included_target_count = Column(Integer, default=0)
    blocked_target_count = Column(Integer, default=0)
    review_required_target_count = Column(Integer, default=0)
    missing_context_target_count = Column(Integer, default=0)
    side_effect_counts_json = Column(JSON, default=dict)
    forbidden_side_effects_confirmed = Column(Boolean, default=False)
    created_by_operator_id = Column(Integer, ForeignKey("operator_users.id"), nullable=True, index=True)
    created_at = Column(DateTime, default=utc_now, index=True)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)


class AutopilotDealerTarget(Base):
    __tablename__ = "autopilot_dealer_targets"

    id = Column(Integer, primary_key=True, index=True)
    target_set_id = Column(Integer, ForeignKey("autopilot_dealer_target_sets.id"), nullable=False, index=True)
    dealer_id = Column(Integer, ForeignKey("dealers.id"), nullable=True, index=True)
    dealer_name = Column(String, nullable=False)
    channel = Column(String, nullable=False, index=True)
    recommended_order = Column(Integer, nullable=False)
    status = Column(String, nullable=False, index=True)
    route_priority = Column(Integer, nullable=True)
    trust_score = Column(Float, nullable=True)
    launch_eligibility_status = Column(String, nullable=True)
    contact_point_id = Column(Integer, ForeignKey("dealer_contact_points.id"), nullable=True, index=True)
    outbound_message_id = Column(Integer, ForeignKey("messages.id"), nullable=True, index=True)
    outreach_sent_at = Column(DateTime, nullable=True)
    first_response_message_id = Column(Integer, ForeignKey("messages.id"), nullable=True, index=True)
    first_response_at = Column(DateTime, nullable=True)
    first_quote_id = Column(Integer, ForeignKey("quotes.id"), nullable=True, index=True)
    first_quote_at = Column(DateTime, nullable=True)
    outcome_status = Column(String, nullable=True, default="not_started", index=True)
    request_state_snapshot = Column(String, nullable=True, index=True)
    dealer_state_snapshot = Column(String, nullable=True, index=True)
    make_snapshot = Column(String, nullable=True, index=True)
    dealer_group_snapshot = Column(String, nullable=True, index=True)
    route_strategy_type_snapshot = Column(String, nullable=True, index=True)
    route_channel_snapshot = Column(String, nullable=True, index=True)
    contact_evidence_summary_json = Column(JSON, default=dict)
    blocking_reasons_json = Column(JSON, default=list)
    warnings_json = Column(JSON, default=list)
    metadata_json = Column(JSON, default=dict)
    created_at = Column(DateTime, default=utc_now, index=True)


class AutopilotTargetEnvelopeSet(Base):
    __tablename__ = "autopilot_target_envelope_sets"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_autopilot_target_envelope_sets_idempotency_key"),
    )

    id = Column(Integer, primary_key=True, index=True)
    buyer_id = Column(Integer, ForeignKey("buyers.id"), nullable=False, index=True)
    vehicle_request_id = Column(Integer, ForeignKey("vehicle_requests.id"), nullable=False, index=True)
    activation_request_id = Column(Integer, ForeignKey("autopilot_activation_requests.id"), nullable=False, index=True)
    outreach_run_id = Column(Integer, ForeignKey("autopilot_outreach_runs.id"), nullable=False, index=True)
    target_set_id = Column(Integer, ForeignKey("autopilot_dealer_target_sets.id"), nullable=False, index=True)
    target_review_gate_id = Column(Integer, ForeignKey("approval_gates.id"), nullable=True, index=True)
    status = Column(String, nullable=False, index=True)
    idempotency_key = Column(String, nullable=False, index=True)
    envelope_count = Column(Integer, default=0)
    prepared_count = Column(Integer, default=0)
    blocked_count = Column(Integer, default=0)
    missing_context_count = Column(Integer, default=0)
    side_effect_counts_json = Column(JSON, default=dict)
    forbidden_side_effects_confirmed = Column(Boolean, default=False)
    created_by_operator_id = Column(Integer, ForeignKey("operator_users.id"), nullable=True, index=True)
    created_at = Column(DateTime, default=utc_now, index=True)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)


class AutopilotTargetEnvelope(Base):
    __tablename__ = "autopilot_target_envelopes"

    id = Column(Integer, primary_key=True, index=True)
    envelope_set_id = Column(Integer, ForeignKey("autopilot_target_envelope_sets.id"), nullable=False, index=True)
    target_id = Column(Integer, ForeignKey("autopilot_dealer_targets.id"), nullable=False, index=True)
    dealer_id = Column(Integer, ForeignKey("dealers.id"), nullable=True, index=True)
    dealer_name = Column(String, nullable=False)
    channel = Column(String, nullable=False, index=True)
    status = Column(String, nullable=False, index=True)
    subject_preview = Column(Text, nullable=True)
    body_preview = Column(Text, nullable=True)
    webform_preview = Column(Text, nullable=True)
    template_id = Column(String, nullable=True, index=True)
    template_version = Column(String, nullable=True, index=True)
    draft_fingerprint = Column(String, nullable=True, index=True)
    policy_decision_json = Column(JSON, default=dict)
    launch_eligibility_status = Column(String, nullable=True, index=True)
    blocking_reasons_json = Column(JSON, default=list)
    warnings_json = Column(JSON, default=list)
    metadata_json = Column(JSON, default=dict)
    created_at = Column(DateTime, default=utc_now, index=True)


class AutopilotApprovalDigest(Base):
    """Immutable buyer-approval evidence for one staged outreach plan."""

    __tablename__ = "autopilot_approval_digests"
    __table_args__ = (
        UniqueConstraint(
            "approval_gate_id",
            name="uq_autopilot_approval_digests_gate",
        ),
        CheckConstraint(
            "digest_algorithm = 'sha256' AND length(approval_digest) = 64",
            name="ck_autopilot_approval_digests_sha256",
        ),
        Index(
            "ix_autopilot_approval_digests_run_buyer",
            "outreach_run_id",
            "buyer_id",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    buyer_id = Column(Integer, ForeignKey("buyers.id"), nullable=False, index=True)
    vehicle_request_id = Column(
        Integer,
        ForeignKey("vehicle_requests.id"),
        nullable=False,
        index=True,
    )
    outreach_run_id = Column(
        Integer,
        ForeignKey("autopilot_outreach_runs.id"),
        nullable=False,
        index=True,
    )
    approval_gate_id = Column(
        Integer,
        ForeignKey("approval_gates.id"),
        nullable=False,
        index=True,
    )
    approval_digest = Column(String(64), nullable=False, index=True)
    digest_algorithm = Column(String, nullable=False, default="sha256")
    schema_version = Column(String, nullable=False)
    approved_at = Column(DateTime, nullable=False, index=True)
    created_at = Column(DateTime, default=utc_now, nullable=False, index=True)


class AutopilotNegotiationTouch(Base):
    """One durable scheduled or completed action in an approved negotiation."""

    __tablename__ = "autopilot_negotiation_touches"
    __table_args__ = (
        UniqueConstraint(
            "idempotency_key",
            name="uq_autopilot_negotiation_touches_idempotency_key",
        ),
        UniqueConstraint(
            "outreach_run_id",
            "target_envelope_id",
            "touch_sequence",
            name="uq_autopilot_negotiation_touches_run_envelope_sequence",
        ),
        CheckConstraint(
            "touch_kind IN ('follow_up', 'tag_reply', 'clarification', "
            "'counter', 'hold_notice')",
            name="ck_autopilot_negotiation_touches_kind",
        ),
        CheckConstraint(
            "status IN ('scheduled', 'claimed', 'drafted', "
            "'approval_required', 'sent', 'skipped', 'blocked', 'failed')",
            name="ck_autopilot_negotiation_touches_status",
        ),
        CheckConstraint(
            "touch_sequence > 0",
            name="ck_autopilot_negotiation_touches_sequence",
        ),
        CheckConstraint(
            "attempt_count >= 0",
            name="ck_autopilot_negotiation_touches_attempt_count",
        ),
        CheckConstraint(
            "claim_token_hash IS NULL OR length(claim_token_hash) = 64",
            name="ck_autopilot_negotiation_touches_claim_hash",
        ),
        CheckConstraint(
            "composed_payload_digest IS NULL OR "
            "length(composed_payload_digest) = 64",
            name="ck_autopilot_negotiation_touches_payload_digest",
        ),
        Index(
            "ix_autopilot_negotiation_touches_run_status_due",
            "outreach_run_id",
            "status",
            "due_at",
        ),
        Index(
            "ix_autopilot_negotiation_touches_conversation_status",
            "conversation_id",
            "status",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    buyer_id = Column(Integer, ForeignKey("buyers.id"), nullable=False, index=True)
    vehicle_request_id = Column(
        Integer,
        ForeignKey("vehicle_requests.id"),
        nullable=False,
        index=True,
    )
    outreach_run_id = Column(
        Integer,
        ForeignKey("autopilot_outreach_runs.id"),
        nullable=False,
        index=True,
    )
    target_envelope_id = Column(
        Integer,
        ForeignKey("autopilot_target_envelopes.id"),
        nullable=False,
        index=True,
    )
    target_id = Column(
        Integer,
        ForeignKey("autopilot_dealer_targets.id"),
        nullable=False,
        index=True,
    )
    dealer_id = Column(
        Integer,
        ForeignKey("dealers.id"),
        nullable=False,
        index=True,
    )
    conversation_id = Column(
        Integer,
        ForeignKey("conversations.id"),
        nullable=False,
        index=True,
    )
    approval_digest_id = Column(
        Integer,
        ForeignKey("autopilot_approval_digests.id"),
        nullable=False,
        index=True,
    )
    source_message_id = Column(
        Integer,
        ForeignKey("messages.id"),
        nullable=True,
        index=True,
    )
    source_quote_id = Column(
        Integer,
        ForeignKey("quotes.id"),
        nullable=True,
        index=True,
    )
    approval_gate_id = Column(
        Integer,
        ForeignKey("approval_gates.id"),
        nullable=True,
        index=True,
    )
    message_id = Column(
        Integer,
        ForeignKey("messages.id"),
        nullable=True,
        index=True,
    )
    touch_kind = Column(String, nullable=False, index=True)
    touch_sequence = Column(Integer, nullable=False)
    status = Column(String, nullable=False, default="scheduled", index=True)
    idempotency_key = Column(String, nullable=False, index=True)
    due_at = Column(DateTime, nullable=False, index=True)
    lease_expires_at = Column(DateTime, nullable=True, index=True)
    claim_token_hash = Column(String(64), nullable=True)
    composed_payload_digest = Column(String(64), nullable=True)
    policy_decision_json = Column(JSON, nullable=False, default=dict)
    decision_summary_json = Column(JSON, nullable=False, default=dict)
    terminal_reason_code = Column(String, nullable=True, index=True)
    last_error_code = Column(String, nullable=True, index=True)
    attempt_count = Column(Integer, nullable=False, default=0)
    scheduled_at = Column(DateTime, nullable=False, default=utc_now, index=True)
    claimed_at = Column(DateTime, nullable=True)
    drafted_at = Column(DateTime, nullable=True)
    sent_at = Column(DateTime, nullable=True, index=True)
    skipped_at = Column(DateTime, nullable=True)
    blocked_at = Column(DateTime, nullable=True)
    failed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now, nullable=False, index=True)
    updated_at = Column(
        DateTime,
        default=utc_now,
        onupdate=utc_now,
        nullable=False,
    )


class AutopilotDispatch(Base):
    """One durable, idempotent attempt to send an approved target envelope."""

    __tablename__ = "autopilot_dispatches"
    __table_args__ = (
        UniqueConstraint(
            "idempotency_key",
            name="uq_autopilot_dispatches_idempotency_key",
        ),
        UniqueConstraint(
            "outreach_run_id",
            "target_envelope_id",
            "touch_sequence",
            name="uq_autopilot_dispatches_run_envelope_sequence",
        ),
        UniqueConstraint(
            "negotiation_touch_id",
            name="uq_autopilot_dispatches_negotiation_touch",
        ),
        CheckConstraint(
            "status IN ('claimed', 'sending', 'sent', 'blocked', 'failed', "
            "'delivery_unknown')",
            name="ck_autopilot_dispatches_status",
        ),
        CheckConstraint(
            "attempt_count >= 0",
            name="ck_autopilot_dispatches_attempt_count",
        ),
        CheckConstraint(
            "touch_sequence >= 0",
            name="ck_autopilot_dispatches_touch_sequence",
        ),
        CheckConstraint(
            "touch_kind IN ('kickoff', 'follow_up', 'tag_reply', "
            "'clarification', 'counter', 'hold_notice')",
            name="ck_autopilot_dispatches_touch_kind",
        ),
        CheckConstraint(
            "("
            "payment_source_type = 'autopilot_activation_payment' "
            "AND activation_payment_id IS NOT NULL AND purchase_id IS NULL"
            ") OR ("
            "payment_source_type = 'purchase' "
            "AND purchase_id IS NOT NULL AND activation_payment_id IS NULL"
            ")",
            name="ck_autopilot_dispatches_payment_source",
        ),
        Index(
            "ix_autopilot_dispatches_run_status",
            "outreach_run_id",
            "status",
        ),
        Index(
            "ix_autopilot_dispatches_buyer_request",
            "buyer_id",
            "vehicle_request_id",
        ),
        Index(
            "ix_autopilot_dispatches_dealer_status",
            "dealer_id",
            "status",
        ),
        Index(
            "ix_autopilot_dispatches_approval_digest",
            "approval_digest_id",
            "target_envelope_id",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    buyer_id = Column(Integer, ForeignKey("buyers.id"), nullable=False, index=True)
    vehicle_request_id = Column(
        Integer,
        ForeignKey("vehicle_requests.id"),
        nullable=False,
        index=True,
    )
    outreach_run_id = Column(
        Integer,
        ForeignKey("autopilot_outreach_runs.id"),
        nullable=False,
        index=True,
    )
    target_envelope_id = Column(
        Integer,
        ForeignKey("autopilot_target_envelopes.id"),
        nullable=False,
        index=True,
    )
    negotiation_touch_id = Column(
        Integer,
        ForeignKey("autopilot_negotiation_touches.id"),
        nullable=True,
        index=True,
    )
    source_message_id = Column(
        Integer,
        ForeignKey("messages.id"),
        nullable=True,
        index=True,
    )
    source_quote_id = Column(
        Integer,
        ForeignKey("quotes.id"),
        nullable=True,
        index=True,
    )
    proposed_otd = Column(Float, nullable=True)
    touch_kind = Column(
        String,
        nullable=False,
        default="kickoff",
        index=True,
    )
    touch_sequence = Column(Integer, nullable=False, default=0)
    approval_digest_id = Column(
        Integer,
        ForeignKey("autopilot_approval_digests.id"),
        nullable=False,
        index=True,
    )
    approval_gate_id = Column(
        Integer,
        ForeignKey("approval_gates.id"),
        nullable=False,
        index=True,
    )
    dealer_id = Column(
        Integer,
        ForeignKey("dealers.id"),
        nullable=False,
        index=True,
    )
    conversation_id = Column(
        Integer,
        ForeignKey("conversations.id"),
        nullable=True,
        index=True,
    )
    message_id = Column(
        Integer,
        ForeignKey("messages.id"),
        nullable=True,
        index=True,
    )
    payment_source_type = Column(String, nullable=False, index=True)
    activation_payment_id = Column(
        Integer,
        ForeignKey("autopilot_activation_payments.id"),
        nullable=True,
        index=True,
    )
    purchase_id = Column(
        Integer,
        ForeignKey("purchases.id"),
        nullable=True,
        index=True,
    )
    channel = Column(String, nullable=False, index=True)
    status = Column(String, nullable=False, default="claimed", index=True)
    idempotency_key = Column(String, nullable=False, index=True)
    attempt_count = Column(Integer, nullable=False, default=0)
    claim_token_hash = Column(String(64), nullable=True)
    lease_expires_at = Column(DateTime, nullable=True, index=True)
    disclosure_version = Column(String, nullable=True, index=True)
    composed_payload_digest = Column(String(64), nullable=True)
    provider_name = Column(String, nullable=True, index=True)
    provider_message_id_hash = Column(String(64), nullable=True)
    redacted_provider_receipt_json = Column(JSON, nullable=False, default=dict)
    blocked_reason_code = Column(String, nullable=True, index=True)
    last_error_code = Column(String, nullable=True, index=True)
    claimed_at = Column(DateTime, nullable=False, default=utc_now, index=True)
    sending_at = Column(DateTime, nullable=True)
    sent_at = Column(DateTime, nullable=True, index=True)
    blocked_at = Column(DateTime, nullable=True)
    failed_at = Column(DateTime, nullable=True)
    delivery_unknown_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now, nullable=False, index=True)
    updated_at = Column(
        DateTime,
        default=utc_now,
        onupdate=utc_now,
        nullable=False,
    )


class DealerSuppression(Base):
    """Hashed dealer/contact suppression without raw destination data."""

    __tablename__ = "dealer_suppressions"
    __table_args__ = (
        UniqueConstraint(
            "suppression_key",
            name="uq_dealer_suppressions_suppression_key",
        ),
        CheckConstraint(
            "(scope = 'global' AND buyer_id IS NULL) "
            "OR (scope = 'buyer' AND buyer_id IS NOT NULL)",
            name="ck_dealer_suppressions_scope",
        ),
        CheckConstraint(
            "dealer_id IS NOT NULL OR contact_hash IS NOT NULL",
            name="ck_dealer_suppressions_target",
        ),
        CheckConstraint(
            "contact_hash IS NULL OR "
            "(hash_algorithm = 'sha256' AND length(contact_hash) = 64)",
            name="ck_dealer_suppressions_contact_hash",
        ),
        Index(
            "ix_dealer_suppressions_dealer_lookup",
            "dealer_id",
            "scope",
            "buyer_id",
            "channel",
            "active",
        ),
        Index(
            "ix_dealer_suppressions_contact_lookup",
            "contact_hash",
            "scope",
            "buyer_id",
            "channel",
            "active",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    suppression_key = Column(String(64), nullable=False, index=True)
    scope = Column(String, nullable=False, index=True)
    buyer_id = Column(Integer, ForeignKey("buyers.id"), nullable=True, index=True)
    dealer_id = Column(Integer, ForeignKey("dealers.id"), nullable=True, index=True)
    contact_hash = Column(String(64), nullable=True, index=True)
    hash_algorithm = Column(String, nullable=True, default="sha256")
    channel = Column(String, nullable=True, index=True)
    reason_code = Column(String, nullable=False, index=True)
    source = Column(String, nullable=False, index=True)
    redacted_evidence_json = Column(JSON, nullable=False, default=dict)
    active = Column(Boolean, nullable=False, default=True, index=True)
    starts_at = Column(DateTime, nullable=False, default=utc_now, index=True)
    expires_at = Column(DateTime, nullable=True, index=True)
    revoked_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, nullable=False, default=utc_now, index=True)


class AutopilotDispatchCapBucket(Base):
    """Stable daily row locked before reserving a dealer/request/global slot."""

    __tablename__ = "autopilot_dispatch_cap_buckets"
    __table_args__ = (
        UniqueConstraint(
            "bucket_date",
            "scope",
            "bucket_key",
            name="uq_autopilot_dispatch_cap_buckets_day_scope",
        ),
        CheckConstraint(
            "scope IN ('dealer', 'request', 'global')",
            name="ck_autopilot_dispatch_cap_buckets_scope",
        ),
        CheckConstraint(
            "("
            "scope = 'dealer' AND dealer_id IS NOT NULL "
            "AND vehicle_request_id IS NULL"
            ") OR ("
            "scope = 'request' AND vehicle_request_id IS NOT NULL "
            "AND dealer_id IS NULL"
            ") OR ("
            "scope = 'global' AND dealer_id IS NULL "
            "AND vehicle_request_id IS NULL AND bucket_key = 'global'"
            ")",
            name="ck_autopilot_dispatch_cap_buckets_target",
        ),
        CheckConstraint(
            "limit_value > 0",
            name="ck_autopilot_dispatch_cap_buckets_limit",
        ),
        Index(
            "ix_autopilot_dispatch_cap_buckets_lookup",
            "bucket_date",
            "scope",
            "bucket_key",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    bucket_date = Column(Date, nullable=False, index=True)
    scope = Column(String, nullable=False, index=True)
    bucket_key = Column(String, nullable=False)
    dealer_id = Column(Integer, ForeignKey("dealers.id"), nullable=True, index=True)
    vehicle_request_id = Column(
        Integer,
        ForeignKey("vehicle_requests.id"),
        nullable=True,
        index=True,
    )
    limit_value = Column(Integer, nullable=False)
    created_at = Column(DateTime, nullable=False, default=utc_now, index=True)


class AutopilotDispatchCapReservation(Base):
    """Append-only cap slot; failures remain counted to fail closed."""

    __tablename__ = "autopilot_dispatch_cap_reservations"
    __table_args__ = (
        UniqueConstraint(
            "dispatch_id",
            "scope",
            name="uq_autopilot_dispatch_cap_reservations_dispatch_scope",
        ),
        UniqueConstraint(
            "cap_bucket_id",
            "slot_number",
            name="uq_autopilot_dispatch_cap_reservations_bucket_slot",
        ),
        CheckConstraint(
            "scope IN ('dealer', 'request', 'global')",
            name="ck_autopilot_dispatch_cap_reservations_scope",
        ),
        CheckConstraint(
            "slot_number > 0",
            name="ck_autopilot_dispatch_cap_reservations_slot",
        ),
        Index(
            "ix_autopilot_dispatch_cap_reservations_bucket",
            "cap_bucket_id",
            "reserved_at",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    dispatch_id = Column(
        Integer,
        ForeignKey("autopilot_dispatches.id"),
        nullable=False,
        index=True,
    )
    cap_bucket_id = Column(
        Integer,
        ForeignKey("autopilot_dispatch_cap_buckets.id"),
        nullable=False,
        index=True,
    )
    scope = Column(String, nullable=False, index=True)
    slot_number = Column(Integer, nullable=False)
    reserved_at = Column(DateTime, nullable=False, default=utc_now, index=True)


class AutopilotNoopExecutionReport(Base):
    __tablename__ = "autopilot_noop_execution_reports"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_autopilot_noop_execution_reports_idempotency_key"),
    )

    id = Column(Integer, primary_key=True, index=True)
    buyer_id = Column(Integer, ForeignKey("buyers.id"), nullable=False, index=True)
    vehicle_request_id = Column(Integer, ForeignKey("vehicle_requests.id"), nullable=False, index=True)
    activation_request_id = Column(Integer, ForeignKey("autopilot_activation_requests.id"), nullable=False, index=True)
    outreach_run_id = Column(Integer, ForeignKey("autopilot_outreach_runs.id"), nullable=False, index=True)
    envelope_set_id = Column(Integer, ForeignKey("autopilot_target_envelope_sets.id"), nullable=False, index=True)
    status = Column(String, nullable=False, index=True)
    idempotency_key = Column(String, nullable=False, index=True)
    adapter_name = Column(String, nullable=False, default="noop", index=True)
    final_readiness_snapshot_json = Column(JSON, default=dict)
    target_count = Column(Integer, default=0)
    simulated_success_count = Column(Integer, default=0)
    simulated_blocked_count = Column(Integer, default=0)
    simulated_missing_context_count = Column(Integer, default=0)
    side_effect_counts_json = Column(JSON, default=dict)
    forbidden_side_effects_confirmed = Column(Boolean, default=False)
    created_by_operator_id = Column(Integer, ForeignKey("operator_users.id"), nullable=True, index=True)
    created_at = Column(DateTime, default=utc_now, index=True)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)


class AutopilotNoopExecutionItem(Base):
    __tablename__ = "autopilot_noop_execution_items"

    id = Column(Integer, primary_key=True, index=True)
    report_id = Column(Integer, ForeignKey("autopilot_noop_execution_reports.id"), nullable=False, index=True)
    target_envelope_id = Column(Integer, ForeignKey("autopilot_target_envelopes.id"), nullable=False, index=True)
    dealer_id = Column(Integer, ForeignKey("dealers.id"), nullable=True, index=True)
    dealer_name = Column(String, nullable=False)
    channel = Column(String, nullable=False, index=True)
    status = Column(String, nullable=False, index=True)
    policy_decision_json = Column(JSON, default=dict)
    launch_eligibility_status = Column(String, nullable=True, index=True)
    template_id = Column(String, nullable=True, index=True)
    template_version = Column(String, nullable=True, index=True)
    draft_fingerprint = Column(String, nullable=True, index=True)
    simulated_provider_result_json = Column(JSON, default=dict)
    blocking_reasons_json = Column(JSON, default=list)
    warnings_json = Column(JSON, default=list)
    created_at = Column(DateTime, default=utc_now, index=True)


class AutopilotPreLiveReleaseCandidateSnapshot(Base):
    __tablename__ = "autopilot_pre_live_release_candidate_snapshots"
    __table_args__ = (
        UniqueConstraint("fingerprint", name="uq_autopilot_pre_live_rc_snap_fingerprint"),
        Index("ix_autopilot_pre_live_rc_operator", "created_by_operator_id"),
    )

    id = Column(Integer, primary_key=True, index=True)
    snapshot_key = Column(String, nullable=False, unique=True, index=True)
    status = Column(String, nullable=False, index=True)
    ready_for_go_review = Column(Boolean, default=False, index=True)
    activation_request_id = Column(Integer, ForeignKey("autopilot_activation_requests.id"), nullable=True, index=True)
    outreach_run_id = Column(Integer, ForeignKey("autopilot_outreach_runs.id"), nullable=True, index=True)
    vehicle_request_id = Column(Integer, ForeignKey("vehicle_requests.id"), nullable=True, index=True)
    runbook_generated_at = Column(DateTime, nullable=True, index=True)
    snapshot_payload_json = Column(JSON, default=dict)
    provider_registry_json = Column(JSON, default=dict)
    approval_evidence_summary_json = Column(JSON, default=dict)
    ci_eval_gate_summary_json = Column(JSON, default=dict)
    final_readiness_snapshot_json = Column(JSON, default=dict)
    noop_rehearsal_snapshot_json = Column(JSON, default=dict)
    no_outbound_proof_json = Column(JSON, default=dict)
    launch_eligibility_snapshot_json = Column(JSON, default=dict)
    blockers_json = Column(JSON, default=list)
    warnings_json = Column(JSON, default=list)
    fingerprint = Column(String, nullable=False, unique=True, index=True)
    read_only = Column(Boolean, default=True)
    immutable = Column(Boolean, default=True)
    live_outbound_enabled = Column(Boolean, default=False)
    external_provider_called = Column(Boolean, default=False)
    outbound_record_created = Column(Boolean, default=False)
    outreach_triggered = Column(Boolean, default=False)
    forbidden_side_effects_confirmed = Column(Boolean, default=True)
    created_by_operator_id = Column(Integer, ForeignKey("operator_users.id"), nullable=True)
    created_at = Column(DateTime, default=utc_now, index=True)


class AutopilotExecutionProviderApprovalEvidence(Base):
    __tablename__ = "autopilot_execution_provider_approval_evidence"
    __table_args__ = (
        Index("ix_autopilot_provider_evidence_reviewer_id", "reviewer_operator_id"),
    )

    id = Column(Integer, primary_key=True, index=True)
    provider_name = Column(String, nullable=False, index=True)
    checklist_key = Column(String, nullable=False, index=True)
    status = Column(String, nullable=False, default="submitted", index=True)
    note = Column(Text, nullable=True)
    source_ref = Column(String, nullable=True)
    reviewer = Column(String, nullable=False, index=True)
    reviewer_operator_id = Column(Integer, ForeignKey("operator_users.id"), nullable=True)
    created_at = Column(DateTime, default=utc_now, index=True)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)


class AutopilotLaunchEligibilityRule(Base):
    __tablename__ = "autopilot_launch_eligibility_rules"

    id = Column(Integer, primary_key=True, index=True)
    state_code = Column(String, nullable=False, index=True)
    channel = Column(String, nullable=False, index=True)
    status = Column(String, nullable=False, default="unknown", index=True)
    disclosure_version = Column(String, nullable=True, index=True)
    reason = Column(Text, nullable=True)
    source = Column(String, nullable=True)
    active = Column(Boolean, default=True, index=True)
    effective_from = Column(DateTime, default=utc_now, index=True)
    effective_to = Column(DateTime, nullable=True, index=True)
    metadata_json = Column(JSON, default=dict)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)


class WebformRecipe(Base):
    __tablename__ = "webform_recipes"
    id = Column(Integer, primary_key=True, index=True)
    dealer_id = Column(Integer, ForeignKey("dealers.id"), nullable=True, index=True)
    dealer_domain = Column(String, nullable=True, index=True)
    form_url = Column(String, nullable=False)
    version_label = Column(String, nullable=False)
    recipe_json = Column(JSON, default=dict)
    active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=utc_now)


class WebformAttempt(Base):
    __tablename__ = "webform_attempts"
    id = Column(Integer, primary_key=True, index=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id"), nullable=False, index=True)
    dealer_id = Column(Integer, ForeignKey("dealers.id"), nullable=False, index=True)
    dealer_contact_point_id = Column(Integer, ForeignKey("dealer_contact_points.id"), nullable=True)
    webform_recipe_id = Column(Integer, ForeignKey("webform_recipes.id"), nullable=True)
    provider = Column(String, nullable=False, default="playwright")
    status = Column(String, nullable=False, default="prepared")
    request_payload_json = Column(JSON, default=dict)
    result_json = Column(JSON, default=dict)
    screenshot_artifact_id = Column(String, ForeignKey("artifacts.id"), nullable=True)
    dom_artifact_id = Column(String, ForeignKey("artifacts.id"), nullable=True)
    submitted_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now)


class MaskedNumberBinding(Base):
    __tablename__ = "masked_number_bindings"
    id = Column(Integer, primary_key=True, index=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id"), nullable=False, index=True)
    dealer_id = Column(Integer, ForeignKey("dealers.id"), nullable=True, index=True)
    buyer_id = Column(Integer, ForeignKey("buyers.id"), nullable=True, index=True)
    provider = Column(String, nullable=False, default="self_managed_twilio")
    phone_number = Column(String, nullable=False, index=True)
    external_number = Column(String, nullable=True)
    status = Column(String, nullable=False, default="active")
    metadata_json = Column(JSON, default=dict)
    allocated_at = Column(DateTime, default=utc_now)
    released_at = Column(DateTime, nullable=True)


class SmsBridgeState(Base):
    __tablename__ = "sms_bridge_states"
    id = Column(Integer, primary_key=True, index=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id"), nullable=False, index=True)
    masked_number_binding_id = Column(Integer, ForeignKey("masked_number_bindings.id"), nullable=True)
    state = Column(String, nullable=False, default="awaiting_dealer_sms")
    dealer_phone = Column(String, nullable=True)
    salesperson_email = Column(String, nullable=True)
    captured_vin = Column(String, nullable=True)
    captured_stock_number = Column(String, nullable=True)
    opt_out_at = Column(DateTime, nullable=True)
    handoff_completed_at = Column(DateTime, nullable=True)
    last_inbound_at = Column(DateTime, nullable=True)
    last_outbound_at = Column(DateTime, nullable=True)
    metadata_json = Column(JSON, default=dict)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)


class ContactEvidence(Base):
    __tablename__ = "contact_evidence"
    id = Column(Integer, primary_key=True, index=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id"), nullable=True, index=True)
    dealer_contact_point_id = Column(Integer, ForeignKey("dealer_contact_points.id"), nullable=True)
    contact_discovery_attempt_id = Column(Integer, ForeignKey("contact_discovery_attempts.id"), nullable=True)
    webform_attempt_id = Column(Integer, ForeignKey("webform_attempts.id"), nullable=True)
    artifact_id = Column(String, ForeignKey("artifacts.id"), nullable=True)
    evidence_type = Column(String, nullable=False)
    payload_json = Column(JSON, default=dict)
    created_at = Column(DateTime, default=utc_now)


class ContactDiscoveryAttempt(Base):
    __tablename__ = "contact_discovery_attempts"
    id = Column(Integer, primary_key=True, index=True)
    buyer_id = Column(Integer, ForeignKey("buyers.id"), nullable=False, index=True)
    vehicle_request_id = Column(Integer, ForeignKey("vehicle_requests.id"), nullable=False, index=True)
    dealer_id = Column(Integer, ForeignKey("dealers.id"), nullable=False, index=True)
    discovery_channel = Column(String, nullable=False, default="page_scan")
    status = Column(String, nullable=False, default="running")
    entry_url = Column(String, nullable=True)
    final_url = Column(String, nullable=True)
    chat_widget_origin = Column(String, nullable=True)
    contact_point_id = Column(Integer, ForeignKey("dealer_contact_points.id"), nullable=True)
    failure_reason = Column(String, nullable=True)
    started_at = Column(DateTime, default=utc_now)
    finished_at = Column(DateTime, nullable=True)
    artifact_bundle_id = Column(String, nullable=True)
    policy_decision_id = Column(String, nullable=True)
    bootstrap_status = Column(String, nullable=True)
    bootstrap_decision_reason = Column(String, nullable=True)
    trust_score = Column(Float, nullable=True)
    trust_reasons_json = Column(JSON, default=list)
    metrics_json = Column(JSON, default=dict)


class VoiceCallAttempt(Base):
    __tablename__ = "voice_call_attempts"
    id = Column(Integer, primary_key=True, index=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id"), nullable=True, index=True)
    dealer_id = Column(Integer, ForeignKey("dealers.id"), nullable=True, index=True)
    vehicle_request_id = Column(Integer, ForeignKey("vehicle_requests.id"), nullable=True, index=True)
    twilio_call_sid = Column(String, unique=True, nullable=True, index=True)
    parent_call_sid = Column(String, nullable=True, index=True)
    target_phone = Column(String, nullable=False)
    from_phone = Column(String, nullable=False)
    direction = Column(String, nullable=False, default="outbound")
    provider = Column(String, nullable=False, default="twilio_voice")
    status = Column(String, nullable=False, default="created", index=True)
    call_result = Column(String, nullable=True, index=True)
    answered_by = Column(String, nullable=True)
    started_at = Column(DateTime, nullable=True)
    answered_at = Column(DateTime, nullable=True)
    ended_at = Column(DateTime, nullable=True)
    duration_seconds = Column(Integer, nullable=True)
    attempt_number = Column(Integer, default=1)
    purpose = Column(String, nullable=False, default="contact_acquisition")
    transcript_text = Column(Text, nullable=True)
    structured_result_json = Column(JSON, default=dict)
    summary = Column(Text, nullable=True)
    do_not_call_requested_at = Column(DateTime, nullable=True)
    followup_channel = Column(String, nullable=True)
    followup_contact_name = Column(String, nullable=True)
    followup_contact_email = Column(String, nullable=True)
    followup_contact_phone = Column(String, nullable=True)
    stock_number = Column(String, nullable=True)
    vin = Column(String, nullable=True)
    raw_event_json = Column(JSON, default=dict)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)


class VoiceRelayNonce(Base):
    __tablename__ = "voice_relay_nonces"
    __table_args__ = (
        UniqueConstraint("token_hash", name="uq_voice_relay_nonces_token_hash"),
    )

    id = Column(Integer, primary_key=True, index=True)
    token_hash = Column(String(64), nullable=False, index=True)
    attempt_id = Column(Integer, ForeignKey("voice_call_attempts.id"), nullable=True, index=True)
    call_sid = Column(String, nullable=True, index=True)
    expires_at = Column(DateTime, nullable=False, index=True)
    consumed_at = Column(DateTime, nullable=True, index=True)
    created_at = Column(DateTime, default=utc_now, nullable=False)


class AuthenticatedWebhookReceipt(Base):
    __tablename__ = "authenticated_webhook_receipts"
    __table_args__ = (
        UniqueConstraint(
            "provider",
            "request_digest",
            name="uq_authenticated_webhook_receipts_provider_digest",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    provider = Column(String, nullable=False, index=True)
    request_digest = Column(String(64), nullable=False)
    provider_timestamp = Column(String, nullable=True)
    created_at = Column(DateTime, default=utc_now, nullable=False, index=True)


class WebchatTranscript(Base):
    __tablename__ = "webchat_transcripts"
    id = Column(Integer, primary_key=True, index=True)
    contact_discovery_attempt_id = Column(Integer, ForeignKey("contact_discovery_attempts.id"), nullable=False, index=True)
    conversation_role = Column(String, nullable=False)
    sequence_no = Column(Integer, nullable=False)
    message_text = Column(Text, nullable=False)
    message_timestamp = Column(DateTime, nullable=True)
    extracted_emails_json = Column(JSON, default=list)
    raw_html_excerpt = Column(Text, nullable=True)
    metadata_json = Column(JSON, default=dict)
    created_at = Column(DateTime, default=utc_now)


class Artifact(Base):
    __tablename__ = "artifacts"
    id = Column(String, primary_key=True, index=True)
    buyer_id = Column(Integer, ForeignKey("buyers.id"), nullable=True, index=True)
    vehicle_request_id = Column(Integer, ForeignKey("vehicle_requests.id"), nullable=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id"), nullable=True)
    filename = Column(String, nullable=False)
    content_type = Column(String, nullable=False)
    size_bytes = Column(Integer, nullable=False)
    sha256 = Column(String, nullable=False)
    extracted_text = Column(String, nullable=True)
    uploaded_by_email = Column(String, nullable=True)
    storage_key = Column(String, nullable=True)
    artifact_type = Column(String, nullable=True)
    status = Column(String, nullable=False, default="uploaded")
    blob_bytes = Column(LargeBinary, nullable=False)
    created_at = Column(DateTime, default=utc_now)


class ClosingAudit(Base):
    __tablename__ = "closing_audits"
    id = Column(Integer, primary_key=True, index=True)
    buyer_id = Column(Integer, ForeignKey("buyers.id"), nullable=False, index=True)
    vehicle_request_id = Column(Integer, ForeignKey("vehicle_requests.id"), nullable=False, index=True)
    quote_id = Column(Integer, ForeignKey("quotes.id"), nullable=True, index=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id"), nullable=True, index=True)
    upload_artifact_id = Column(String, ForeignKey("artifacts.id"), nullable=True, index=True)
    document_type = Column(Enum(ClosingDocumentType), nullable=False, default=ClosingDocumentType.OTHER)
    status = Column(Enum(ClosingAuditStatus), nullable=False, default=ClosingAuditStatus.UPLOADED, index=True)
    expected_total_otd = Column(Float, nullable=True)
    detected_total_due = Column(Float, nullable=True)
    detected_cash_due = Column(Float, nullable=True)
    detected_monthly_payment = Column(Float, nullable=True)
    detected_apr = Column(Float, nullable=True)
    detected_term_months = Column(Integer, nullable=True)
    detected_down_payment = Column(Float, nullable=True)
    detected_trade_allowance = Column(Float, nullable=True)
    detected_trade_payoff = Column(Float, nullable=True)
    detected_doc_fee = Column(Float, nullable=True)
    detected_tax = Column(Float, nullable=True)
    detected_title_registration = Column(Float, nullable=True)
    detected_add_ons_total = Column(Float, nullable=True)
    detected_other_fees_total = Column(Float, nullable=True)
    material_drift = Column(Boolean, nullable=False, default=False)
    drift_summary = Column(Text, nullable=True)
    confidence_score = Column(Float, nullable=False, default=0.0)
    needs_buyer_review = Column(Boolean, nullable=False, default=False)
    raw_parser_output = Column(JSON, default=dict)
    acknowledged_at = Column(DateTime, nullable=True)
    acknowledged_by_buyer_id = Column(Integer, ForeignKey("buyers.id"), nullable=True)
    acknowledgement_note = Column(Text, nullable=True)
    clarification_message_id = Column(Integer, ForeignKey("messages.id"), nullable=True)
    clarification_requested_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)


class ClosingDriftItem(Base):
    __tablename__ = "closing_drift_items"
    id = Column(Integer, primary_key=True, index=True)
    closing_audit_id = Column(Integer, ForeignKey("closing_audits.id"), nullable=False, index=True)
    drift_type = Column(Enum(ClosingDriftType), nullable=False, default=ClosingDriftType.OTHER)
    label = Column(String, nullable=False)
    explanation = Column(Text, nullable=True)
    expected_amount = Column(Float, nullable=True)
    detected_amount = Column(Float, nullable=True)
    delta_amount = Column(Float, nullable=True)
    expected_value = Column(String, nullable=True)
    observed_value = Column(String, nullable=True)
    delta_value = Column(String, nullable=True)
    severity = Column(Enum(ClosingDriftSeverity), nullable=False, default=ClosingDriftSeverity.INFO)
    requires_approval = Column(Boolean, nullable=False, default=False)
    approval_gate_id = Column(Integer, ForeignKey("approval_gates.id"), nullable=True, index=True)
    evidence_text = Column(Text, nullable=True)
    acknowledged_at = Column(DateTime, nullable=True)
    acknowledged_by_buyer_id = Column(Integer, ForeignKey("buyers.id"), nullable=True)
    created_at = Column(DateTime, default=utc_now)

class InventoryUnit(Base):
    __tablename__ = "inventory_units"
    id = Column(Integer, primary_key=True, index=True)
    dealer_id = Column(Integer, ForeignKey("dealers.id"))
    vehicle_request_id = Column(Integer, ForeignKey("vehicle_requests.id"), nullable=True, index=True)
    year_range = Column(String, nullable=True)
    make = Column(String, nullable=True)
    model = Column(String, nullable=True)
    trim = Column(String, nullable=True)
    drivetrain = Column(String, nullable=True)
    vin = Column(String, unique=True, index=True)
    stock_number = Column(String)
    msrp = Column(Float)
    base_msrp = Column(Float, nullable=True)
    factory_options_total = Column(Float, nullable=True)
    destination_charge = Column(Float, nullable=True)
    monroney_total_price = Column(Float, nullable=True)
    credit_program_msrp = Column(Float, nullable=True)
    displayed_dealer_msrp = Column(Float, nullable=True)
    msrp_source_rank = Column(Integer, nullable=True)
    msrp_source_type = Column(String, nullable=True)
    msrp_vin_specific = Column(Boolean, nullable=True)
    msrp_confidence = Column(String, nullable=True)
    msrp_last_verified_at = Column(DateTime, nullable=True)
    advertised_price = Column(Float)
    listing_url = Column(String)
    availability_status = Column(String)
    source = Column(String, nullable=True)
    source_metadata = Column(JSON, default=dict)
    raw_payload_json = Column(JSON, default=dict)
    first_seen_at = Column(DateTime, default=utc_now)
    last_seen_at = Column(DateTime, default=utc_now)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)


class InventorySource(Base):
    __tablename__ = "inventory_sources"
    id = Column(Integer, primary_key=True, index=True)
    source_type = Column(String, nullable=False, index=True)
    provider_name = Column(String, nullable=False)
    base_url = Column(String, nullable=True)
    domain = Column(String, nullable=True, index=True)
    terms_review_status = Column(String, nullable=False, default="unknown")
    robots_status = Column(String, nullable=False, default="unknown")
    rate_limit_policy_json = Column(JSON, default=dict)
    active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)


class DealerDomainPolicy(Base):
    __tablename__ = "dealer_domain_policies"
    id = Column(Integer, primary_key=True, index=True)
    dealer_id = Column(Integer, ForeignKey("dealers.id"), nullable=True, index=True)
    domain = Column(String, nullable=False, index=True)
    terms_review_status = Column(String, nullable=False, default="unknown")
    robots_status = Column(String, nullable=False, default="unknown")
    allowed_ingestion_methods = Column(JSON, default=list)
    max_requests_per_hour = Column(Integer, default=12)
    requires_manual_terms_review = Column(Boolean, default=True)
    notes = Column(Text, nullable=True)
    active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)


class InventorySnapshot(Base):
    __tablename__ = "inventory_snapshots"
    id = Column(Integer, primary_key=True, index=True)
    vehicle_request_id = Column(Integer, ForeignKey("vehicle_requests.id"), nullable=False, index=True)
    dealer_id = Column(Integer, ForeignKey("dealers.id"), nullable=True, index=True)
    inventory_unit_id = Column(Integer, ForeignKey("inventory_units.id"), nullable=True, index=True)
    source_id = Column(Integer, ForeignKey("inventory_sources.id"), nullable=False, index=True)
    source_url = Column(String, nullable=False)
    observed_at = Column(DateTime, nullable=False, default=utc_now)
    freshness_hours = Column(Float, default=0.0)
    year = Column(Integer, nullable=True)
    make = Column(String, nullable=True)
    model = Column(String, nullable=True)
    trim = Column(String, nullable=True)
    condition = Column(String, nullable=False, default="new")
    vin = Column(String, nullable=True, index=True)
    stock_number = Column(String, nullable=True)
    msrp = Column(Float, nullable=True)
    advertised_price = Column(Float, nullable=True)
    dealer_discount = Column(Float, nullable=True)
    incentives_total = Column(Float, nullable=True)
    doc_fee = Column(Float, nullable=True)
    availability_status = Column(String, nullable=False, default="unknown")
    exterior_color = Column(String, nullable=True)
    interior_color = Column(String, nullable=True)
    drivetrain = Column(String, nullable=True)
    engine = Column(String, nullable=True)
    transmission = Column(String, nullable=True)
    raw_payload_json = Column(JSON, default=dict)
    extraction_confidence = Column(Float, default=0.0)
    inventory_confidence_score = Column(Float, default=0.0)
    conflict_flags_json = Column(JSON, default=list)
    created_at = Column(DateTime, default=utc_now)


class MarketComparableSet(Base):
    __tablename__ = "market_comparable_sets"
    id = Column(Integer, primary_key=True, index=True)
    vehicle_request_id = Column(Integer, ForeignKey("vehicle_requests.id"), nullable=False, index=True)
    target_inventory_snapshot_id = Column(Integer, ForeignKey("inventory_snapshots.id"), nullable=False, index=True)
    source_id = Column(Integer, ForeignKey("inventory_sources.id"), nullable=False, index=True)
    computed_at = Column(DateTime, nullable=False, default=utc_now)
    radius_miles = Column(Integer, default=50)
    comparable_count = Column(Integer, default=0)
    dealer_count = Column(Integer, default=0)
    median_advertised_price = Column(Float, nullable=True)
    median_msrp = Column(Float, nullable=True)
    median_discount_from_msrp = Column(Float, nullable=True)
    target_price_gap = Column(Float, nullable=True)
    target_discount_gap = Column(Float, nullable=True)
    normalized_gap_basis = Column(String, nullable=False, default="advertised_price")
    confidence_score = Column(Float, default=0.0)
    exclusion_reasons_json = Column(JSON, default=list)
    raw_comparables_json = Column(JSON, default=list)
    created_at = Column(DateTime, default=utc_now)


class OutreachHook(Base):
    __tablename__ = "outreach_hooks"
    id = Column(Integer, primary_key=True, index=True)
    vehicle_request_id = Column(Integer, ForeignKey("vehicle_requests.id"), nullable=False, index=True)
    dealer_id = Column(Integer, ForeignKey("dealers.id"), nullable=False, index=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id"), nullable=True, index=True)
    inventory_snapshot_id = Column(Integer, ForeignKey("inventory_snapshots.id"), nullable=True, index=True)
    market_comparable_set_id = Column(Integer, ForeignKey("market_comparable_sets.id"), nullable=True, index=True)
    hook_type = Column(String, nullable=False, default="generic_itemized_otd")
    claim_level = Column(String, nullable=False, default="none")
    subject = Column(String, nullable=False)
    body_text = Column(Text, nullable=False)
    evidence_json = Column(JSON, default=dict)
    policy_decision_id = Column(String, nullable=True)
    status = Column(String, nullable=False, default="draft")
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)


class SourcingJob(Base):
    __tablename__ = "sourcing_jobs"
    id = Column(Integer, primary_key=True, index=True)
    vehicle_request_id = Column(Integer, ForeignKey("vehicle_requests.id"), nullable=False, index=True)
    status = Column(String, nullable=False, default="queued", index=True)
    source_plan_json = Column(JSON, default=dict)
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    error_message = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utc_now)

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
    channel_strategy = Column(String, nullable=True)
    preferred_record_channel = Column(String, nullable=True)
    masked_number_binding_id = Column(Integer, nullable=True)
    route_strategy_id = Column(Integer, nullable=True)
    last_message_at = Column(DateTime, nullable=True)
    disclosure_version = Column(String)
    policy_snapshot_id = Column(String)
    policy_snapshot_json = Column(JSON, default=dict)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

class Message(Base):
    __tablename__ = "messages"
    id = Column(Integer, primary_key=True, index=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id"))
    autopilot_outreach_run_id = Column(Integer, ForeignKey("autopilot_outreach_runs.id"), nullable=True, index=True)
    autopilot_dealer_target_id = Column(Integer, ForeignKey("autopilot_dealer_targets.id"), nullable=True, index=True)
    buyer_id = Column(Integer, ForeignKey("buyers.id"), nullable=True, index=True)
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
    external_from = Column(String, nullable=True)
    external_to = Column(String, nullable=True)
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
    trace_id = Column(String, nullable=True, index=True)
    model_trace_id = Column(String, nullable=True)
    policy_decision_id = Column(String, nullable=True)
    policy_decision_json = Column(JSON, default=dict)
    policy_status = Column(String, nullable=True)
    requires_buyer_approval = Column(Boolean, default=False)
    approval_gate_id = Column(Integer, nullable=True)
    intent = Column(String, nullable=True)
    parsed_entities_json = Column(JSON, default=dict)
    created_at = Column(DateTime, default=utc_now)

class Quote(Base):
    __tablename__ = "quotes"
    id = Column(Integer, primary_key=True, index=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id"))
    autopilot_outreach_run_id = Column(Integer, ForeignKey("autopilot_outreach_runs.id"), nullable=True, index=True)
    autopilot_dealer_target_id = Column(Integer, ForeignKey("autopilot_dealer_targets.id"), nullable=True, index=True)
    buyer_id = Column(Integer, ForeignKey("buyers.id"), nullable=True, index=True)
    vehicle_request_id = Column(Integer, ForeignKey("vehicle_requests.id"), nullable=True, index=True)
    dealer_id = Column(Integer, ForeignKey("dealers.id"))
    inventory_unit_id = Column(Integer, ForeignKey("inventory_units.id"), nullable=True)
    source_message_id = Column(Integer, ForeignKey("messages.id"), nullable=True)
    source_artifact_id = Column(String, nullable=True)
    source_type = Column(String, nullable=True)
    vehicle_price = Column(Float)
    dealer_discount = Column(Float)
    manufacturer_incentives = Column(Float)
    clean_selling_price = Column(Float, nullable=True)
    conditional_rebates_total = Column(Float, nullable=True)
    dealer_addons_total = Column(Float)
    doc_fee = Column(Float)
    tax = Column(Float)
    registration = Column(Float)
    other_fees_total = Column(Float)
    out_the_door_total = Column(Float)
    clean_out_the_door_total = Column(Float)
    source_ranked_msrp_resolution_id = Column(Integer, ForeignKey("msrp_resolutions.id"), nullable=True)
    vehicle_identity_snapshot_id = Column(Integer, ForeignKey("vehicle_identity_snapshots.id"), nullable=True)
    target_price_snapshot_id = Column(Integer, ForeignKey("target_price_snapshots.id"), nullable=True)
    comparability_status = Column(String, nullable=True)
    non_comparable_reason_codes_json = Column(JSON, default=list)
    comparable_score = Column(Float)
    parse_confidence = Column(Float)
    needs_clarification = Column(Boolean, default=False)
    clarification_reason = Column(Text, nullable=True)
    raw_parser_output = Column(JSON, default=dict)
    status = Column(Enum(QuoteStatus))
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

class FeeLine(Base):
    __tablename__ = "fee_lines"
    id = Column(Integer, primary_key=True, index=True)
    quote_id = Column(Integer, ForeignKey("quotes.id"))
    line_type = Column(Enum(FeeLineType))
    label = Column(String)
    amount = Column(Float)
    is_mandatory = Column(Boolean, default=True)
    is_suspicious = Column(Boolean, default=False)
    needs_clarification = Column(Boolean, default=False)
    raw_text = Column(Text, nullable=True)
    notes = Column(String, nullable=True)
    created_at = Column(DateTime, default=utc_now)

class DealerEventTag(Base):
    __tablename__ = "dealer_event_tags"
    id = Column(Integer, primary_key=True, index=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id"))
    message_id = Column(Integer, ForeignKey("messages.id"), nullable=True)
    quote_id = Column(Integer, ForeignKey("quotes.id"), nullable=True)
    tag = Column(String)
    confidence = Column(Float)
    evidence_ref = Column(String)
    created_at = Column(DateTime, default=utc_now)

class ApprovalGate(Base):
    __tablename__ = "approval_gates"
    id = Column(Integer, primary_key=True, index=True)
    buyer_id = Column(Integer, ForeignKey("buyers.id"))
    vehicle_request_id = Column(Integer, ForeignKey("vehicle_requests.id"), nullable=True, index=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id"), nullable=True)
    message_id = Column(Integer, ForeignKey("messages.id"), nullable=True)
    gate_type = Column(Enum(GateType))
    summary = Column(String)
    metadata_json = Column(JSON, default=dict)
    status = Column(Enum(GateStatus), default=GateStatus.PENDING)
    decision_reason = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utc_now)
    resolved_at = Column(DateTime, nullable=True)
    decided_at = Column(DateTime, nullable=True)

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
    buyer_id = Column(Integer, ForeignKey("buyers.id"), nullable=True, index=True)
    event_type = Column(String)
    entity_type = Column(String)
    entity_id = Column(String)
    payload_json = Column(JSON)
    created_at = Column(DateTime, default=utc_now)


class PolicyDecision(Base):
    __tablename__ = "policy_decisions"
    id = Column(Integer, primary_key=True, index=True)
    buyer_id = Column(Integer, ForeignKey("buyers.id"), nullable=False, index=True)
    action_type = Column(String, nullable=False, index=True)
    target_entity_type = Column(String, nullable=True, index=True)
    target_entity_id = Column(String, nullable=True, index=True)
    decision = Column(String, nullable=False, index=True)
    reasons = Column(JSON, default=list)
    required_approval_gate_type = Column(String, nullable=True)
    disclosure_required = Column(Boolean, default=False)
    disclosure_text = Column(Text, nullable=True)
    evaluated_payload = Column(JSON, default=dict)
    created_at = Column(DateTime, default=utc_now, index=True)


class ZenGuideSession(Base):
    __tablename__ = "zenguide_sessions"
    id = Column(Integer, primary_key=True, index=True)
    buyer_id = Column(Integer, ForeignKey("buyers.id"), nullable=False, index=True)
    context_type = Column(String, nullable=False, index=True)
    context_id = Column(String, nullable=True, index=True)
    status = Column(String, nullable=False, default="active", index=True)
    created_at = Column(DateTime, default=utc_now, index=True)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)


class ZenGuideMessage(Base):
    __tablename__ = "zenguide_messages"
    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(Integer, ForeignKey("zenguide_sessions.id"), nullable=False, index=True)
    buyer_id = Column(Integer, ForeignKey("buyers.id"), nullable=True, index=True)
    role = Column(String, nullable=False, index=True)
    content = Column(Text, nullable=False)
    structured_payload = Column(JSON, default=dict)
    source_record_refs = Column(JSON, default=list)
    model_trace_id = Column(String, nullable=True, index=True)
    policy_decision_id = Column(Integer, ForeignKey("policy_decisions.id"), nullable=True, index=True)
    created_at = Column(DateTime, default=utc_now, index=True)


class ZenGuideRecommendation(Base):
    __tablename__ = "zenguide_recommendations"
    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(Integer, ForeignKey("zenguide_sessions.id"), nullable=False, index=True)
    buyer_id = Column(Integer, ForeignKey("buyers.id"), nullable=False, index=True)
    context_type = Column(String, nullable=False, index=True)
    context_id = Column(String, nullable=True, index=True)
    recommendation_type = Column(String, nullable=False, index=True)
    title = Column(String, nullable=False)
    summary = Column(Text, nullable=False)
    rationale = Column(Text, nullable=True)
    severity = Column(String, nullable=False, default="info", index=True)
    confidence = Column(Float, default=0.0)
    status = Column(String, nullable=False, default="suggested", index=True)
    source_record_refs = Column(JSON, default=list)
    created_at = Column(DateTime, default=utc_now, index=True)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)


class ZenGuideActionDraft(Base):
    __tablename__ = "zenguide_action_drafts"
    id = Column(Integer, primary_key=True, index=True)
    buyer_id = Column(Integer, ForeignKey("buyers.id"), nullable=False, index=True)
    session_id = Column(Integer, ForeignKey("zenguide_sessions.id"), nullable=True, index=True)
    action_type = Column(String, nullable=False, index=True)
    target_entity_type = Column(String, nullable=True, index=True)
    target_entity_id = Column(String, nullable=True, index=True)
    draft_subject = Column(String, nullable=True)
    draft_body = Column(Text, nullable=False)
    structured_payload = Column(JSON, default=dict)
    policy_decision_id = Column(Integer, ForeignKey("policy_decisions.id"), nullable=True, index=True)
    status = Column(String, nullable=False, default="draft", index=True)
    created_at = Column(DateTime, default=utc_now, index=True)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)


class ZenGuideContextSnapshot(Base):
    __tablename__ = "zenguide_context_snapshots"
    id = Column(Integer, primary_key=True, index=True)
    buyer_id = Column(Integer, ForeignKey("buyers.id"), nullable=False, index=True)
    session_id = Column(Integer, ForeignKey("zenguide_sessions.id"), nullable=True, index=True)
    context_type = Column(String, nullable=False, index=True)
    context_id = Column(String, nullable=True, index=True)
    summary_json = Column(JSON, default=dict)
    source_record_refs = Column(JSON, default=list)
    created_at = Column(DateTime, default=utc_now, index=True)


class ZenGuideInsightCard(Base):
    __tablename__ = "zenguide_insight_cards"
    id = Column(Integer, primary_key=True, index=True)
    buyer_id = Column(Integer, ForeignKey("buyers.id"), nullable=False, index=True)
    context_type = Column(String, nullable=False, index=True)
    context_id = Column(String, nullable=True, index=True)
    card_type = Column(String, nullable=False, index=True)
    title = Column(String, nullable=False)
    body = Column(Text, nullable=False)
    severity = Column(String, nullable=False, default="info", index=True)
    action_label = Column(String, nullable=True)
    action_payload = Column(JSON, nullable=True)
    source_record_refs = Column(JSON, default=list)
    status = Column(String, nullable=False, default="active", index=True)
    created_at = Column(DateTime, default=utc_now, index=True)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)


class ProductEvent(Base):
    __tablename__ = "product_events"

    id = Column(Integer, primary_key=True, index=True)
    event_name = Column(String, nullable=False, index=True)
    actor_type = Column(String, nullable=True)
    buyer_id = Column(Integer, ForeignKey("buyers.id"), nullable=True, index=True)
    anonymous_id = Column(String, nullable=True, index=True)
    vehicle_request_id = Column(Integer, ForeignKey("vehicle_requests.id"), nullable=True, index=True)
    entity_type = Column(String, nullable=True, index=True)
    entity_id = Column(String, nullable=True, index=True)
    source = Column(String, nullable=True)
    route = Column(String, nullable=True)
    properties_json = Column(JSON, default=dict)
    created_at = Column(DateTime, default=utc_now, index=True)


class LaunchInterest(Base):
    __tablename__ = "launch_interests"
    __table_args__ = (
        UniqueConstraint("normalized_email", "package_id", name="uq_launch_interests_email_package"),
        Index("ix_launch_interests_email_package", "normalized_email", "package_id"),
    )

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, nullable=False)
    normalized_email = Column(String, nullable=False, index=True)
    package_id = Column(String, nullable=False, index=True)
    zip_or_state = Column(String, nullable=False)
    vehicle_year_make_model = Column(String, nullable=True)
    timing = Column(String, nullable=True)
    source = Column(String, nullable=True)
    status = Column(String, nullable=False, default="new", server_default="new", index=True)
    internal_note = Column(String, nullable=True)
    reviewed_at = Column(DateTime, nullable=True)
    invite_approval_status = Column(String, nullable=False, default="not_reviewed", server_default="not_reviewed", index=True)
    invite_approval_note = Column(String, nullable=True)
    invite_approval_reviewed_at = Column(DateTime, nullable=True)
    invite_approval_reviewed_by = Column(String, nullable=True)
    metadata_json = Column(JSON, default=dict)
    created_at = Column(DateTime, default=utc_now, index=True)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)


class LaunchInterestEvidenceSnapshot(Base):
    __tablename__ = "launch_interest_evidence_snapshots"
    __table_args__ = (
        UniqueConstraint("fingerprint", name="uq_launch_interest_evidence_snap_fingerprint"),
        Index("ix_launch_interest_evidence_snapshots_operator", "created_by_operator_id"),
    )

    id = Column(Integer, primary_key=True, index=True)
    launch_interest_id = Column(Integer, ForeignKey("launch_interests.id"), nullable=False, index=True)
    snapshot_key = Column(String, nullable=False, unique=True, index=True)
    snapshot_version = Column(String, nullable=False, default="founding-access-invite-evidence-snapshot-v1", server_default="founding-access-invite-evidence-snapshot-v1")
    status = Column(String, nullable=False, index=True)
    launch_ready = Column(Boolean, default=False, index=True)
    launch_readiness_score = Column(Integer, default=0)
    invite_approval_status = Column(String, nullable=False, default="not_reviewed", server_default="not_reviewed", index=True)
    source_updated_at = Column(DateTime, nullable=True, index=True)
    snapshot_payload_json = Column(JSON, default=dict)
    readiness_snapshot_json = Column(JSON, default=dict)
    prep_pack_snapshot_json = Column(JSON, default=dict)
    invite_template_snapshot_json = Column(JSON, default=dict)
    approval_snapshot_json = Column(JSON, default=dict)
    safety_boundaries_json = Column(JSON, default=dict)
    fingerprint = Column(String, nullable=False)
    read_only = Column(Boolean, default=True)
    immutable = Column(Boolean, default=True)
    privacy_safe = Column(Boolean, default=True)
    no_email_draft_created = Column(Boolean, default=True)
    no_invite_sent = Column(Boolean, default=True)
    no_email_provider_called = Column(Boolean, default=True)
    no_notification_created = Column(Boolean, default=True)
    no_queue_execution = Column(Boolean, default=True)
    no_checkout_started = Column(Boolean, default=True)
    no_payment_collected = Column(Boolean, default=True)
    no_subscription_started = Column(Boolean, default=True)
    no_dealer_outreach_started = Column(Boolean, default=True)
    no_stripe_runtime_used = Column(Boolean, default=True)
    created_by_operator_id = Column(Integer, ForeignKey("operator_users.id"), nullable=True)
    created_at = Column(DateTime, default=utc_now, index=True)


class LaunchInterestReleaseCandidateBundle(Base):
    __tablename__ = "launch_interest_release_candidate_bundles"
    __table_args__ = (
        UniqueConstraint("fingerprint", name="uq_launch_interest_release_bundle_fingerprint"),
        Index("ix_launch_interest_release_bundles_operator", "created_by_operator_id"),
    )

    id = Column(Integer, primary_key=True, index=True)
    launch_interest_id = Column(Integer, ForeignKey("launch_interests.id"), nullable=False, index=True)
    bundle_key = Column(String, nullable=False, unique=True, index=True)
    bundle_version = Column(String, nullable=False, default="founding-access-release-candidate-bundle-v1", server_default="founding-access-release-candidate-bundle-v1")
    status = Column(String, nullable=False, index=True)
    launch_ready = Column(Boolean, default=False, index=True)
    readiness_score = Column(Integer, default=0)
    approval_status = Column(String, nullable=False, default="not_reviewed", server_default="not_reviewed", index=True)
    source_updated_at = Column(DateTime, nullable=True, index=True)
    evidence_snapshot_ids = Column(JSON, default=list)
    bundle_payload_json = Column(JSON, default=dict)
    readiness_snapshot_json = Column(JSON, default=dict)
    prep_pack_snapshot_json = Column(JSON, default=dict)
    invite_template_snapshot_json = Column(JSON, default=dict)
    approval_snapshot_json = Column(JSON, default=dict)
    evidence_snapshot_refs_json = Column(JSON, default=list)
    release_gate_snapshot_json = Column(JSON, default=dict)
    blockers_json = Column(JSON, default=list)
    warnings_json = Column(JSON, default=list)
    safety_boundaries_json = Column(JSON, default=dict)
    fingerprint = Column(String, nullable=False)
    read_only = Column(Boolean, default=True)
    immutable = Column(Boolean, default=True)
    privacy_safe = Column(Boolean, default=True)
    no_email_draft_created = Column(Boolean, default=True)
    no_invite_sent = Column(Boolean, default=True)
    no_email_provider_called = Column(Boolean, default=True)
    no_notification_created = Column(Boolean, default=True)
    no_queue_execution = Column(Boolean, default=True)
    no_checkout_started = Column(Boolean, default=True)
    no_payment_collected = Column(Boolean, default=True)
    no_subscription_started = Column(Boolean, default=True)
    no_dealer_outreach_started = Column(Boolean, default=True)
    no_stripe_runtime_used = Column(Boolean, default=True)
    created_by_operator_id = Column(Integer, ForeignKey("operator_users.id"), nullable=True)
    created_at = Column(DateTime, default=utc_now, index=True)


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
    created_at = Column(DateTime, default=utc_now)


class EmailDeliveryEvent(Base):
    __tablename__ = "email_delivery_events"
    id = Column(Integer, primary_key=True, index=True)
    message_id = Column(Integer, ForeignKey("messages.id"), nullable=False, index=True)
    provider = Column(String, nullable=False)
    event_type = Column(String, nullable=False)
    provider_event_id = Column(String, nullable=True, index=True)
    occurred_at = Column(DateTime, nullable=False)
    payload_json = Column(JSON, default=dict)
    created_at = Column(DateTime, default=utc_now)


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
    created_at = Column(DateTime, default=utc_now)


class VehicleIdentitySnapshot(Base):
    __tablename__ = "vehicle_identity_snapshots"
    id = Column(Integer, primary_key=True, index=True)
    vehicle_request_id = Column(Integer, ForeignKey("vehicle_requests.id"), nullable=True)
    inventory_unit_id = Column(Integer, ForeignKey("inventory_units.id"), nullable=True)
    vin = Column(String, nullable=True, index=True)
    stock_number = Column(String, nullable=True)
    year = Column(Integer, nullable=True)
    make = Column(String, nullable=True)
    model = Column(String, nullable=True)
    trim_label = Column(String, nullable=True)
    body_class = Column(String, nullable=True)
    drivetrain = Column(String, nullable=True)
    fuel_type = Column(String, nullable=True)
    manufacturer_name = Column(String, nullable=True)
    vpic_decoded = Column(Boolean, default=False)
    vpic_payload_json = Column(JSON, default=dict)
    fueleconomy_vehicle_id = Column(String, nullable=True)
    confidence = Column(String, nullable=False, default="low")
    unresolved_fields_json = Column(JSON, default=list)
    created_at = Column(DateTime, default=utc_now)


class MsrpResolution(Base):
    __tablename__ = "msrp_resolutions"
    id = Column(Integer, primary_key=True, index=True)
    vehicle_identity_snapshot_id = Column(Integer, ForeignKey("vehicle_identity_snapshots.id"), nullable=True)
    base_msrp = Column(Float, nullable=True)
    factory_options_total = Column(Float, nullable=True)
    destination_charge = Column(Float, nullable=True)
    monroney_total_price = Column(Float, nullable=True)
    credit_program_msrp = Column(Float, nullable=True)
    displayed_dealer_msrp = Column(Float, nullable=True)
    source_rank = Column(Integer, nullable=False, default=4)
    source_type = Column(String, nullable=False, default="trim_estimate")
    vin_specific = Column(Boolean, default=False)
    confidence = Column(String, nullable=False, default="low")
    mismatches_json = Column(JSON, default=list)
    raw_source_refs_json = Column(JSON, default=list)
    created_at = Column(DateTime, default=utc_now)


class TargetPriceSnapshot(Base):
    __tablename__ = "target_price_snapshots"
    id = Column(Integer, primary_key=True, index=True)
    vehicle_request_id = Column(Integer, ForeignKey("vehicle_requests.id"), nullable=True)
    inventory_unit_id = Column(Integer, ForeignKey("inventory_units.id"), nullable=True)
    msrp_resolution_id = Column(Integer, ForeignKey("msrp_resolutions.id"), nullable=True)
    pricing_mode = Column(String, nullable=False, default="provisional")
    target_mode = Column(String, nullable=False, default="provisional")
    target_selling_price = Column(Float, nullable=True)
    target_otd = Column(Float, nullable=True)
    target_otd_low = Column(Float, nullable=True)
    target_otd_high = Column(Float, nullable=True)
    verified_oem_incentives_total = Column(Float, nullable=True)
    conditional_incentives_total = Column(Float, nullable=True)
    dealer_doc_fee_assumed = Column(Float, nullable=True)
    title_fee = Column(Float, nullable=True)
    registration_fee = Column(Float, nullable=True)
    state_tax = Column(Float, nullable=True)
    local_tax = Column(Float, nullable=True)
    mandatory_non_tax_fees = Column(Float, nullable=True)
    buyer_accepted_addons = Column(Float, nullable=True)
    formula_version = Column(String, nullable=False, default="pricing-v1")
    confidence = Column(String, nullable=False, default="low")
    missing_inputs_json = Column(JSON, default=list)
    source_refs_json = Column(JSON, default=list)
    created_at = Column(DateTime, default=utc_now)


class OfficialSourceRef(Base):
    __tablename__ = "official_source_refs"
    id = Column(Integer, primary_key=True, index=True)
    source_category = Column(String, nullable=False)
    authority_name = Column(String, nullable=False)
    source_url = Column(String, nullable=False)
    source_title = Column(String, nullable=False)
    jurisdiction = Column(String, nullable=True)
    effective_from = Column(String, nullable=True)
    effective_to = Column(String, nullable=True)
    last_verified_at = Column(DateTime, nullable=True)
    notes = Column(String, nullable=True)


class StateRuleVersion(Base):
    __tablename__ = "state_rule_versions"
    id = Column(Integer, primary_key=True, index=True)
    state_code = Column(String, nullable=False)
    rule_type = Column(String, nullable=False)
    version_label = Column(String, nullable=False)
    rules_json = Column(JSON, default=dict)
    source_ref_ids_json = Column(JSON, default=list)
    effective_from = Column(String, nullable=True)
    effective_to = Column(String, nullable=True)
    created_at = Column(DateTime, default=utc_now)


class IncentiveRuleVersion(Base):
    __tablename__ = "incentive_rule_versions"
    id = Column(Integer, primary_key=True, index=True)
    jurisdiction = Column(String, nullable=False)
    incentive_type = Column(String, nullable=False)
    program_name = Column(String, nullable=False)
    rules_json = Column(JSON, default=dict)
    source_ref_ids_json = Column(JSON, default=list)
    effective_from = Column(String, nullable=True)
    effective_to = Column(String, nullable=True)
    created_at = Column(DateTime, default=utc_now)


from packages.db.pilot_models import (  # noqa: E402,F401
    PilotAction, PilotEngagement, PilotLaunchReview, PilotRefund, PilotReport, PilotUsage,
)

from packages.db.mobile_models import MobileLoginGrant  # noqa: E402,F401
from packages.db.user_report_models import UserReport  # noqa: E402,F401
