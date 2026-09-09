"""Native sign-in handoff using the existing Google/Apple browser authentication.

Only a 90-second, single-use code crosses the custom URL scheme. The signed
buyer session is returned over HTTPS after PKCE verification, and is still
subject to the existing active-buyer and session-version checks.
"""
import base64
import hashlib
import secrets
import time
from typing import Literal
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.responses import RedirectResponse

from packages.db.database import get_db
from packages.db.mobile_models import MobileLoginGrant
from packages.db.models import Buyer
from services.api.buyer_accounts import serialize_buyer
from services.api.google_auth import (
    _read_signed_json_token, _signed_json_token, assert_auth_origin_allowed,
    cookie_secure, session_cookie_domain, set_buyer_session_cookie,
)

router = APIRouter(prefix="/api/auth/mobile", tags=["mobile-auth"])
MOBILE_COOKIE = "otdzen_mobile_login"
CALLBACK = "app.otdzen.ios://auth"


def pkce_challenge(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).decode().rstrip("=")


@router.get("/start")
async def mobile_start(
    request: Request,
    provider: Literal["google", "apple"],
    code_challenge: str = Query(pattern=r"^[A-Za-z0-9_-]{43}$"),
    state: str = Query(pattern=r"^[A-Za-z0-9_-]{32,128}$"),
) -> RedirectResponse:
    assert_auth_origin_allowed(request)
    marker = _signed_json_token({
        "purpose": "mobile_login", "provider": provider, "challenge": code_challenge,
        "state": state, "exp": int(time.time()) + 600,
    })
    response = RedirectResponse(f"/api/auth/{provider}/start", status_code=303)
    response.set_cookie(MOBILE_COOKIE, marker, max_age=600, httponly=True,
                        secure=cookie_secure(), samesite="none" if cookie_secure() else "lax", path="/api/auth",
                        domain=session_cookie_domain())
    response.headers["Cache-Control"] = "no-store"
    return response


async def native_login_response(request: Request, buyer: Buyer, db: AsyncSession, *, provider: str) -> RedirectResponse | None:
    marker = request.cookies.get(MOBILE_COOKIE)
    if not marker:
        return None
    payload = _read_signed_json_token(marker)
    if (not payload or payload.get("purpose") != "mobile_login"
            or payload.get("provider") != provider
            or not isinstance(payload.get("exp"), int) or payload["exp"] <= time.time()):
        raise HTTPException(401, "Native sign-in expired. Please start again.")
    code = secrets.token_urlsafe(32)
    now = int(time.time())
    await db.execute(delete(MobileLoginGrant).where(MobileLoginGrant.expires_at <= now))
    db.add(MobileLoginGrant(code_hash=hashlib.sha256(code.encode()).hexdigest(),
                            code_challenge=payload["challenge"], buyer_id=buyer.id,
                            session_version=int(buyer.session_version or 1), expires_at=now + 90))
    await db.commit()
    response = RedirectResponse(CALLBACK + "?" + urlencode({"code": code, "state": payload["state"]}), status_code=303)
    response.delete_cookie(MOBILE_COOKIE, path="/api/auth", domain=session_cookie_domain(),
                           secure=cookie_secure(), httponly=True, samesite="lax")
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


class MobileExchange(BaseModel):
    code: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")
    code_verifier: str = Field(pattern=r"^[A-Za-z0-9._~-]{43,128}$")


@router.post("/exchange")
async def mobile_exchange(payload: MobileExchange, request: Request, response: Response,
                          db: AsyncSession = Depends(get_db)):
    assert_auth_origin_allowed(request)
    # Atomic DELETE RETURNING prevents replay, including across worker processes.
    result = await db.execute(delete(MobileLoginGrant).where(
        MobileLoginGrant.code_hash == hashlib.sha256(payload.code.encode()).hexdigest(),
        MobileLoginGrant.code_challenge == pkce_challenge(payload.code_verifier),
        MobileLoginGrant.expires_at > int(time.time()),
    ).returning(MobileLoginGrant.buyer_id, MobileLoginGrant.session_version))
    grant = result.first()
    if grant is None:
        raise HTTPException(401, "Invalid or expired native sign-in code")
    buyer = await db.get(Buyer, grant.buyer_id)
    await db.commit()
    if buyer is None or not buyer.active or int(buyer.session_version or 1) != grant.session_version:
        raise HTTPException(401, "Buyer session is no longer active")
    set_buyer_session_cookie(response, buyer)
    response.headers["Cache-Control"] = "no-store"
    return serialize_buyer(buyer)
