"""Additive pilot records. Historical activations are never auto-enrolled."""
from sqlalchemy import Column, DateTime, ForeignKey, Integer, JSON, String, UniqueConstraint, CheckConstraint
from packages.core.time import utc_now
from packages.db.database import Base


class PilotEngagement(Base):
    __tablename__ = "pilot_engagements"
    __table_args__ = (
        CheckConstraint("reserved_cost_cents >= 0 AND actual_cost_cents >= 0 AND owner_minutes >= 0", name="ck_pilot_usage_nonnegative"),
    )
    id = Column(Integer, primary_key=True)
    buyer_id = Column(Integer, ForeignKey("buyers.id"), nullable=False, index=True)
    vehicle_request_id = Column(Integer, ForeignKey("vehicle_requests.id"), nullable=False, unique=True)
    activation_request_id = Column(Integer, ForeignKey("autopilot_activation_requests.id"), nullable=False, unique=True)
    payment_id = Column(Integer, ForeignKey("autopilot_activation_payments.id"), unique=True)
    contract_version = Column(String, nullable=False)
    contract_snapshot = Column(JSON, nullable=False)
    scope_snapshot = Column(JSON, nullable=False)
    scope_sha256 = Column(String(64), nullable=False)
    status = Column(String, nullable=False, default="awaiting_payment", index=True)
    active_slot = Column(Integer, unique=True)
    authorized_dealer_ids = Column(JSON, nullable=False, default=list)
    counter_dealer_ids = Column(JSON, nullable=False, default=list)
    approval_gate_id = Column(Integer, ForeignKey("approval_gates.id"))
    accepted_at = Column(DateTime, nullable=False, default=utc_now)
    authorized_at = Column(DateTime)
    started_at = Column(DateTime)
    collection_due_at = Column(DateTime)
    delivery_due_at = Column(DateTime, index=True)
    first_outreach_at = Column(DateTime)
    cancelled_at = Column(DateTime)
    completed_at = Column(DateTime)
    completion_reason = Column(String)
    exception_code = Column(String)
    reserved_cost_cents = Column(Integer, nullable=False, default=0)
    actual_cost_cents = Column(Integer, nullable=False, default=0)
    owner_minutes = Column(Integer, nullable=False, default=0)


class PilotAction(Base):
    __tablename__ = "pilot_actions"
    __table_args__ = (
        UniqueConstraint("engagement_id", "dealer_id", "kind", name="uq_pilot_dealer_action"),
        CheckConstraint("attempts >= 0 AND attempts <= 3 AND reserved_cost_cents >= 0 AND actual_cost_cents >= 0", name="ck_pilot_action_limits"),
    )
    id = Column(Integer, primary_key=True)
    engagement_id = Column(Integer, ForeignKey("pilot_engagements.id"), nullable=False, index=True)
    dealer_id = Column(Integer, ForeignKey("dealers.id"), nullable=False)
    kind = Column(String, nullable=False)
    status = Column(String, nullable=False, default="reserved")
    idempotency_key = Column(String, nullable=False, unique=True)
    dispatch_id = Column(Integer, ForeignKey("autopilot_dispatches.id"))
    attempts = Column(Integer, nullable=False, default=0)
    reserved_cost_cents = Column(Integer, nullable=False, default=0)
    actual_cost_cents = Column(Integer, nullable=False, default=0)
    failure_code = Column(String)
    created_at = Column(DateTime, nullable=False, default=utc_now)
    attempted_at = Column(DateTime)


class PilotReport(Base):
    __tablename__ = "pilot_reports"
    id = Column(Integer, primary_key=True)
    engagement_id = Column(Integer, ForeignKey("pilot_engagements.id"), nullable=False, unique=True)
    buyer_id = Column(Integer, ForeignKey("buyers.id"), nullable=False, index=True)
    snapshot = Column(JSON, nullable=False)
    snapshot_sha256 = Column(String(64), nullable=False)
    artifact_id = Column(String, ForeignKey("artifacts.id"), nullable=False)
    created_at = Column(DateTime, nullable=False, default=utc_now)


class PilotRefund(Base):
    __tablename__ = "pilot_refunds"
    id = Column(Integer, primary_key=True)
    engagement_id = Column(Integer, ForeignKey("pilot_engagements.id"), nullable=False, index=True)
    payment_id = Column(Integer, ForeignKey("autopilot_activation_payments.id"), nullable=False)
    provider_payment_intent_id = Column(String, unique=True)
    reason = Column(String, nullable=False)
    status = Column(String, nullable=False, default="pending")
    amount_cents = Column(Integer, nullable=False)
    idempotency_key = Column(String, nullable=False, unique=True)
    provider_refund_id = Column(String, unique=True)
    attempts = Column(Integer, nullable=False, default=0)
    failure_code = Column(String)
    created_at = Column(DateTime, nullable=False, default=utc_now)


class PilotLaunchReview(Base):
    __tablename__ = "pilot_launch_reviews"
    id = Column(Integer, primary_key=True)
    kind = Column(String, nullable=False)
    contract_sha256 = Column(String(64), nullable=False)
    determination = Column(String, nullable=False)
    reviewer = Column(String, nullable=False)
    evidence_artifact_id = Column(String, ForeignKey("artifacts.id"), nullable=False)
    reviewed_at = Column(DateTime, nullable=False)
    revoked_at = Column(DateTime)


class PilotUsage(Base):
    __tablename__ = "pilot_usage"
    __table_args__ = (CheckConstraint("cost_cents >= 0 AND owner_minutes >= 0", name="ck_pilot_usage_record_nonnegative"),)
    id = Column(Integer, primary_key=True)
    engagement_id = Column(Integer, ForeignKey("pilot_engagements.id"), nullable=False, index=True)
    action_id = Column(Integer, ForeignKey("pilot_actions.id"), unique=True)
    idempotency_key = Column(String, nullable=False, unique=True)
    cost_cents = Column(Integer, nullable=False)
    owner_minutes = Column(Integer, nullable=False)
    source_reference = Column(String, nullable=False)
    created_at = Column(DateTime, nullable=False, default=utc_now)
