"""Durable, buyer-owned pilot report evidence and delivery receipts."""

from sqlalchemy import Column, DateTime, ForeignKey, Index, Integer, LargeBinary, String, Text, UniqueConstraint

from packages.core.time import utc_now
from packages.db.database import Base


class UserReport(Base):
    __tablename__ = "user_reports"
    __table_args__ = (
        UniqueConstraint("buyer_id", "idempotency_key", name="uq_user_reports_buyer_key"),
        Index("ix_user_reports_buyer_created", "buyer_id", "created_at"),
    )

    id = Column(String(36), primary_key=True)
    buyer_id = Column(Integer, ForeignKey("buyers.id"), nullable=False)
    idempotency_key = Column(String(36), nullable=False)
    request_sha256 = Column(String(64), nullable=False)
    route = Column(String(2048), nullable=False)
    app_version = Column(String(100), nullable=False)
    platform = Column(String(16), nullable=False)
    note = Column(Text, nullable=False)
    screenshot_content_type = Column(String(32), nullable=False)
    screenshot_bytes = Column(LargeBinary, nullable=False)
    provider = Column(String(16), nullable=False)
    # sending/unknown are never automatically resent: delivery may have occurred.
    status = Column(String(16), nullable=False)
    issue_id = Column(String(100), nullable=True)
    attempt_count = Column(Integer, nullable=False, default=1)
    attempted_at = Column(DateTime, nullable=False, default=utc_now)
    created_at = Column(DateTime, nullable=False, default=utc_now)
