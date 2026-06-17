from __future__ import annotations

import os

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.time import utc_now
from packages.db.models import Buyer
from services.billing.membership import default_buyer_membership_tier, get_buyer_membership_plan, normalize_membership_tier
from services.api.operator_accounts import hash_operator_password, verify_operator_password_hash
from services.messaging.sms_consent import SMS_OPT_IN_TEXT, SMS_OPT_IN_TEXT_VERSION


def normalize_buyer_email(value: str) -> str:
    return value.strip().lower()


def normalize_buyer_name(value: str) -> str:
    return " ".join(value.strip().lower().split())


def normalize_buyer_phone(value: str | None) -> str | None:
    if not value:
        return None

    digits = "".join(char for char in value if char.isdigit())
    return digits or None


def _truthy_env(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _is_production() -> bool:
    env = (os.getenv("APP_ENV") or os.getenv("NODE_ENV") or os.getenv("ENVIRONMENT") or "").strip().lower()
    return env in {"prod", "production"} or bool(os.getenv("RENDER"))


def password_auth_allowed() -> bool:
    return _truthy_env("ALLOW_PASSWORD_AUTH", default=not _is_production())


def password_signup_allowed() -> bool:
    return _truthy_env("ALLOW_PASSWORD_SIGNUP", default=not _is_production())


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

    buyer.last_login_at = utc_now()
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
    sms_opt_in: bool = False,
    sms_opt_in_source_path: str | None = None,
    sms_opt_in_ip: str | None = None,
    sms_opt_in_user_agent: str | None = None,
    subscription_tier: str | None = None,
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
        sms_opt_in=bool(sms_opt_in),
        sms_opt_in_text_version=SMS_OPT_IN_TEXT_VERSION if sms_opt_in else None,
        sms_opt_in_text=SMS_OPT_IN_TEXT if sms_opt_in else None,
        sms_opt_in_timestamp=utc_now() if sms_opt_in else None,
        sms_opt_in_source_path=sms_opt_in_source_path if sms_opt_in else None,
        sms_opt_in_ip=sms_opt_in_ip if sms_opt_in else None,
        sms_opt_in_user_agent=sms_opt_in_user_agent if sms_opt_in else None,
        active=True,
        account_status="active",
        subscription_tier=normalize_membership_tier(
            subscription_tier,
            default=default_buyer_membership_tier(),
        ),
    )
    db.add(buyer)
    await db.flush()
    return buyer


async def reset_buyer_password(
    db: AsyncSession,
    *,
    email: str,
    legal_name: str,
    home_state: str,
    password: str,
    phone: str | None = None,
) -> Buyer | None:
    normalized_email = normalize_buyer_email(email)
    normalized_name = normalize_buyer_name(legal_name)
    normalized_state = home_state.strip().upper()
    normalized_phone = normalize_buyer_phone(phone)
    if not normalized_email or not normalized_name or len(normalized_state) != 2:
        return None

    result = await db.execute(select(Buyer).where(Buyer.email == normalized_email))
    buyer = result.scalar_one_or_none()
    if buyer is None or not buyer.active:
        return None

    if normalize_buyer_name(buyer.legal_name) != normalized_name:
        return None

    if (buyer.home_state or "").strip().upper() != normalized_state:
        return None

    stored_phone = normalize_buyer_phone(buyer.phone)
    if stored_phone and stored_phone != normalized_phone:
        return None

    buyer.password_hash = hash_operator_password(password)
    buyer.last_login_at = None
    await db.flush()
    return buyer


def serialize_buyer(buyer: Buyer) -> dict[str, str | int | None]:
    membership_plan = get_buyer_membership_plan(buyer)
    return {
        "id": buyer.id,
        "email": buyer.email,
        "legal_name": buyer.legal_name,
        "home_state": buyer.home_state,
        "phone": buyer.phone,
        "sms_opt_in": bool(buyer.sms_opt_in),
        "sms_opt_in_text_version": buyer.sms_opt_in_text_version,
        "sms_opt_in_timestamp": buyer.sms_opt_in_timestamp.isoformat() if buyer.sms_opt_in_timestamp else None,
        "subscription_tier": membership_plan.tier,
        "plan_label": membership_plan.label,
        "plan_limits": {
            "max_active_requests": membership_plan.max_active_requests,
            "max_dealer_outreach": membership_plan.max_dealer_outreach,
        },
        "created_at": buyer.created_at.isoformat() if buyer.created_at else None,
        "last_login_at": buyer.last_login_at.isoformat() if buyer.last_login_at else None,
    }
