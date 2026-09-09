"""Short-lived, single-use native login grants. No provider tokens are persisted."""
from sqlalchemy import Column, ForeignKey, Integer, String
from packages.db.database import Base


class MobileLoginGrant(Base):
    __tablename__ = "mobile_login_grants"
    code_hash = Column(String(64), primary_key=True)
    code_challenge = Column(String(43), nullable=False)
    buyer_id = Column(Integer, ForeignKey("buyers.id"), nullable=False)
    session_version = Column(Integer, nullable=False)
    expires_at = Column(Integer, nullable=False, index=True)
