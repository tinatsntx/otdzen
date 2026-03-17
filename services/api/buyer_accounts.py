from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.db.models import Buyer
from services.api.operator_accounts import hash_operator_password, verify_operator_password_hash


def normalize_buyer_email(value: str) -> str:
    return value.strip().lower()


async def authenticate_buyer(
    db: AsyncSession,
    email: str,
    password: str,
) -> Buyer | None:
    normalized_email = normalize_buyer_email(email)
    if not normalized_email or not password:
        return None

    result = await db.execute(select(Buyer).where(Buyer.email == normalized_email))
    buyer = result.scalar_one_or_none()
    if buyer is None or not buyer.active or not buyer.password_hash:
        return None

    if not verify_operator_password_hash(password, buyer.password_hash):
        return None

    buyer.last_login_at = datetime.utcnow()
    await db.flush()
    return buyer


async def create_buyer_account(
    db: AsyncSession,
    *,
    email: str,
    legal_name: str,
    password: str,
    home_state: str,
    phone: str | None = None,
) -> Buyer:
    normalized_email = normalize_buyer_email(email)
    result = await db.execute(select(Buyer).where(Buyer.email == normalized_email))
    existing = result.scalar_one_or_none()
    if existing is not None:
        raise ValueError("Buyer already exists")

    buyer = Buyer(
        email=normalized_email,
        legal_name=legal_name.strip(),
        password_hash=hash_operator_password(password),
        home_state=home_state.strip().upper(),
        phone=phone.strip() if phone else None,
        active=True,
        account_status="active",
    )
    db.add(buyer)
    await db.flush()
    return buyer


def serialize_buyer(buyer: Buyer) -> dict[str, str | int | None]:
    return {
        "id": buyer.id,
        "email": buyer.email,
        "legal_name": buyer.legal_name,
        "home_state": buyer.home_state,
        "phone": buyer.phone,
        "created_at": buyer.created_at.isoformat() if buyer.created_at else None,
        "last_login_at": buyer.last_login_at.isoformat() if buyer.last_login_at else None,
    }
