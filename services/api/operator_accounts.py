import hashlib
import json
import os
import secrets

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.time import utc_now
from packages.db.models import OperatorUser


DEFAULT_OPERATOR_NAME = "OTDZEN Operator"
DEFAULT_OPERATOR_ROLE = "admin"
DEFAULT_PASSWORD_HASH_ITERATIONS = 600000


def normalize_operator_email(value: str) -> str:
    return value.strip().lower()


def parse_operator_users_env() -> list[dict[str, str | bool]]:
    raw = os.getenv("OTDZEN_OPERATOR_USERS_JSON", "").strip()
    if not raw:
        return []

    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError:
        return []

    if not isinstance(parsed, list):
        return []

    users: list[dict[str, str | bool]] = []
    for item in parsed:
        if not isinstance(item, dict):
            continue

        email = normalize_operator_email(str(item.get("email", "")))
        password_hash = str(item.get("password_hash") or item.get("passwordHash") or "").strip()
        if not email or not password_hash:
            continue

        users.append(
            {
                "email": email,
                "name": str(item.get("name") or DEFAULT_OPERATOR_NAME).strip() or DEFAULT_OPERATOR_NAME,
                "role": str(item.get("role") or DEFAULT_OPERATOR_ROLE).strip() or DEFAULT_OPERATOR_ROLE,
                "password_hash": password_hash,
                "active": item.get("active", True) is not False,
            }
        )

    return users


def parse_stored_password_hash(stored_hash: str) -> tuple[str, int, str, str] | None:
    parts = stored_hash.split("$")
    if len(parts) != 4:
        return None

    algorithm, iterations_raw, salt, digest = parts
    try:
        iterations = int(iterations_raw)
    except ValueError:
        return None

    if not algorithm or iterations <= 0 or not salt or not digest:
        return None

    return algorithm, iterations, salt, digest


def verify_operator_password_hash(password: str, stored_hash: str) -> bool:
    parsed = parse_stored_password_hash(stored_hash)
    if not parsed:
        return False

    algorithm, iterations, salt, digest = parsed
    if algorithm != "pbkdf2_sha256":
        return False

    derived = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), iterations)
    return secrets.compare_digest(derived.hex(), digest)


def hash_operator_password(
    password: str,
    *,
    iterations: int = DEFAULT_PASSWORD_HASH_ITERATIONS,
    salt: str | None = None,
) -> str:
    normalized_password = password.strip()
    if not normalized_password:
        raise ValueError("Password is required")

    normalized_salt = salt or secrets.token_hex(16)
    derived = hashlib.pbkdf2_hmac(
        "sha256",
        normalized_password.encode("utf-8"),
        normalized_salt.encode("utf-8"),
        iterations,
    )
    return f"pbkdf2_sha256${iterations}${normalized_salt}${derived.hex()}"


async def sync_operator_users_from_env(db: AsyncSession, commit: bool = False) -> int:
    env_users = parse_operator_users_env()
    if not env_users:
        return 0

    emails = [str(user["email"]) for user in env_users]
    result = await db.execute(select(OperatorUser).where(OperatorUser.email.in_(emails)))
    existing = {user.email: user for user in result.scalars().all()}

    changes = 0
    for user_data in env_users:
        email = str(user_data["email"])
        candidate = existing.get(email)

        if candidate is None:
            db.add(
                OperatorUser(
                    email=email,
                    name=str(user_data["name"]),
                    role=str(user_data["role"]),
                    password_hash=str(user_data["password_hash"]),
                    active=bool(user_data["active"]),
                )
            )
            changes += 1
            continue

        # Env seeding is bootstrap-only. Once a user exists in the DB, in-app management
        # becomes the source of truth for password rotation and activation.
        continue

    if changes:
        if commit:
            await db.commit()
        else:
            await db.flush()

    return changes


async def authenticate_operator_user(
    db: AsyncSession,
    email: str,
    password: str,
) -> OperatorUser | None:
    normalized_email = normalize_operator_email(email)
    if not normalized_email or not password:
        return None

    result = await db.execute(select(OperatorUser).where(OperatorUser.email == normalized_email))
    operator = result.scalar_one_or_none()
    if operator is None or not operator.active:
        return None

    if not verify_operator_password_hash(password, operator.password_hash):
        return None

    operator.last_login_at = utc_now()
    operator.updated_at = utc_now()
    await db.flush()
    return operator


def serialize_operator_user(operator: OperatorUser) -> dict[str, str | bool | int | None]:
    return {
        "id": operator.id,
        "email": operator.email,
        "name": operator.name,
        "role": operator.role,
        "active": operator.active,
        "session_version": int(operator.session_version or 1),
        "created_at": operator.created_at.isoformat() if operator.created_at else None,
        "updated_at": operator.updated_at.isoformat() if operator.updated_at else None,
        "last_login_at": operator.last_login_at.isoformat() if operator.last_login_at else None,
    }
