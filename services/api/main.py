from datetime import datetime
from typing import Any

from fastapi import FastAPI, Depends, HTTPException, Request, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

from packages.schemas.core import VehicleRequestCreate, QuoteParseResult, PolicyEvalRequest
from packages.db.models import (
    RequestStatus,
    FinanceMode,
    FeeLineType,
    GateStatus,
    ConversationChannel,
    ConversationState,
    MessageDirection,
)
from services.policy.middleware import policy_service
from services.messaging.adapter import email_adapter
from services.api.security import (
    ApiAccessMiddleware,
    RateLimitMiddleware,
    SecurityHeadersMiddleware,
    get_allowed_hosts,
    get_allowed_origins,
)
from services.api.audit import record_audit_event, record_request_audit_event, serialize_audit_event
from services.api.operator_accounts import (
    authenticate_operator_user,
    hash_operator_password,
    normalize_operator_email,
    serialize_operator_user,
    sync_operator_users_from_env,
)
from services.ingest.artifacts import artifact_size_limit_bytes, prepare_artifact
from services.ingest.parser import parse_quote_text
from services.ingest.persistence import persist_quote_parse

app = FastAPI(title="OTDZEN API", docs_url=None, redoc_url=None, openapi_url=None)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_allowed_origins(),
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "X-OTDZEN-Internal-Key", "X-OTDZEN-Webhook-Secret"],
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=get_allowed_hosts())
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(RateLimitMiddleware)
app.add_middleware(ApiAccessMiddleware)

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from packages.db.database import get_db
from packages.db.models import (
    ApprovalGate,
    Artifact,
    AuditEvent,
    Buyer,
    Conversation,
    Dealer,
    FeeLine,
    Message,
    OperatorUser,
    Quote,
    VehicleRequest,
)

# ... existing code ...

@app.get("/health")
async def health_check():
    return {"status": "ok"}


def require_admin_operator(request: Request) -> tuple[str, str, str]:
    role = request.headers.get("x-otdzen-operator-role", "").strip().lower()
    email = request.headers.get("x-otdzen-operator-email", "").strip().lower()
    name = request.headers.get("x-otdzen-operator-name", "").strip() or email or "operator"

    if role != "admin" or not email:
        raise HTTPException(status_code=403, detail="Admin operator access required")

    return email, name, role

class CreateDealerRequest(BaseModel):
    rooftop_name: str
    group_name: str
    state: str
    city: str
    franchise_brand: str
    primary_domain: str
    contact_name: str | None = None
    contact_email: str
    response_score: float = 0.5


class UpdateDealerStatusRequest(BaseModel):
    active: bool


class ParseRequest(BaseModel):
    raw_text: str


def serialize_model(instance: Any, *, exclude: set[str] | None = None) -> dict[str, Any]:
    excluded = exclude or set()
    serialized: dict[str, Any] = {}
    for key, value in instance.__dict__.items():
        if key.startswith("_") or key in excluded:
            continue
        serialized[key] = value.value if hasattr(value, "value") else value
    return serialized


def serialize_dealer(dealer: Dealer) -> dict[str, Any]:
    return serialize_model(dealer)


def serialize_message(message: Message) -> dict[str, Any]:
    return serialize_model(message)


async def serialize_quote(db: AsyncSession, quote: Quote) -> dict[str, Any]:
    fee_result = await db.execute(select(FeeLine).where(FeeLine.quote_id == quote.id).order_by(FeeLine.id.asc()))
    fee_lines = [serialize_model(fee) for fee in fee_result.scalars().all()]
    serialized_quote = serialize_model(quote)
    serialized_quote["fees"] = fee_lines
    serialized_quote["has_suspicious_fees"] = any(bool(fee["is_suspicious"]) for fee in fee_lines)
    return serialized_quote


async def request_dealers_contacted(db: AsyncSession, request_id: int) -> int:
    count_result = await db.execute(
        select(func.count(Conversation.id)).where(Conversation.vehicle_request_id == request_id)
    )
    return int(count_result.scalar_one() or 0)


async def request_best_otd(db: AsyncSession, request_id: int) -> float | None:
    conversation_result = await db.execute(
        select(Conversation.id).where(Conversation.vehicle_request_id == request_id)
    )
    conversation_ids = conversation_result.scalars().all()
    if not conversation_ids:
        return None

    best_result = await db.execute(
        select(func.min(Quote.out_the_door_total)).where(Quote.conversation_id.in_(conversation_ids))
    )
    best_value = best_result.scalar_one_or_none()
    return float(best_value) if best_value is not None else None


async def serialize_vehicle_request_summary(
    db: AsyncSession,
    vehicle_request: VehicleRequest,
) -> dict[str, Any]:
    serialized_request = serialize_model(vehicle_request)
    serialized_request["dealers_contacted"] = await request_dealers_contacted(db, vehicle_request.id)
    serialized_request["best_otd"] = await request_best_otd(db, vehicle_request.id)
    return serialized_request


async def serialize_artifact(db: AsyncSession, artifact: Artifact) -> dict[str, Any]:
    serialized_artifact = serialize_model(artifact, exclude={"blob_bytes"})
    quote_result = await db.execute(
        select(Quote.id).where(Quote.source_artifact_id == artifact.id).order_by(Quote.id.desc())
    )
    serialized_artifact["quote_ids"] = quote_result.scalars().all()
    return serialized_artifact


async def parse_and_persist_quote(
    db: AsyncSession,
    *,
    conversation: Conversation,
    raw_text: str,
    source_message_id: int | None = None,
    source_artifact_id: str | None = None,
) -> Quote | None:
    normalized_text = raw_text.strip()
    if len(normalized_text) < 20:
        return None

    parsed = await parse_quote_text(normalized_text)
    return await persist_quote_parse(
        db,
        conversation=conversation,
        parsed=parsed,
        source_message_id=source_message_id,
        source_artifact_id=source_artifact_id,
    )

# ============================
# Dashboard
# ============================
@app.get("/api/dashboard/stats")
async def get_dashboard_stats(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(func.count(VehicleRequest.id)))
    active_requests = result.scalar_one()

    approvals_result = await db.execute(
        select(func.count(ApprovalGate.id)).where(ApprovalGate.status == GateStatus.PENDING)
    )
    pending_approvals = approvals_result.scalar_one()

    quote_count_result = await db.execute(select(func.count(Quote.id)))
    quotes_received = quote_count_result.scalar_one()

    latest_audit_result = await db.execute(
        select(AuditEvent).order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc()).limit(1)
    )
    latest_audit = latest_audit_result.scalar_one_or_none()
    last_activity = latest_audit.created_at.isoformat() if latest_audit and latest_audit.created_at else "No activity yet"

    return {
        "active_requests": active_requests,
        "pending_approvals": pending_approvals,
        "quotes_received": quotes_received,
        "last_activity": last_activity,
    }

# ============================
# Vehicle Requests
# ============================
@app.get("/api/vehicle-requests")
async def list_vehicle_requests(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(VehicleRequest))
    requests = result.scalars().all()
    return [await serialize_vehicle_request_summary(db, vehicle_request) for vehicle_request in requests]

@app.post("/api/vehicle-requests")
async def create_vehicle_request(
    req: VehicleRequestCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    buyer = await db.get(Buyer, req.buyer_id)
    if not buyer:
        buyer = Buyer(id=req.buyer_id, email=f"buyer{req.buyer_id}@mock.com", legal_name="MVP Demo Buyer")
        db.add(buyer)
        await db.commit()
        
    db_req = VehicleRequest(**req.model_dump())
    db_req.status = RequestStatus.SOURCING  # Make sure status starts at SOURCING
    db.add(db_req)
    await db.commit()
    await db.refresh(db_req)

    from services.orchestrator.sourcing import source_dealers_for_request
    bootstrapped_count = await source_dealers_for_request(db_req, db)
    await record_request_audit_event(
        db,
        request,
        event_type="vehicle_request.created",
        entity_type="vehicle_request",
        entity_id=str(db_req.id),
        payload={
            "buyer_id": db_req.buyer_id,
            "make": db_req.make,
            "model": db_req.model,
            "trim": db_req.trim,
            "target_otd": db_req.target_otd,
        },
    )
    await db.commit()
    serialized_request = await serialize_vehicle_request_summary(db, db_req)
    serialized_request["dealers_contacted"] = bootstrapped_count
    return serialized_request

@app.get("/api/vehicle-requests/{request_id}")
async def get_vehicle_request(request_id: int, db: AsyncSession = Depends(get_db)):
    req = await db.get(VehicleRequest, request_id)
    if not req:
        raise HTTPException(status_code=404, detail="Request not found")

    return await serialize_vehicle_request_summary(db, req)

@app.get("/api/vehicle-requests/{request_id}/conversations")
async def get_conversations(request_id: int, db: AsyncSession = Depends(get_db)):
    c_result = await db.execute(select(Conversation).where(Conversation.vehicle_request_id == request_id))
    conversations = c_result.scalars().all()

    out = []
    for conversation in conversations:
        dealer = await db.get(Dealer, conversation.dealer_id)

        m_result = await db.execute(
            select(Message).where(Message.conversation_id == conversation.id).order_by(Message.id.asc())
        )
        messages = [serialize_message(message) for message in m_result.scalars().all()]

        q_result = await db.execute(
            select(Quote).where(Quote.conversation_id == conversation.id).order_by(Quote.id.desc())
        )
        quotes = [await serialize_quote(db, quote) for quote in q_result.scalars().all()]

        out.append({
            "id": conversation.id,
            "state": conversation.state.value if hasattr(conversation.state, "value") else str(conversation.state),
            "channel": conversation.channel.value if hasattr(conversation.channel, "value") else str(conversation.channel),
            "dealer": serialize_dealer(dealer) if dealer else None,
            "messages": messages,
            "quotes": quotes
        })

    return out


@app.get("/api/vehicle-requests/{request_id}/artifacts")
async def list_request_artifacts(request_id: int, db: AsyncSession = Depends(get_db)):
    request_record = await db.get(VehicleRequest, request_id)
    if not request_record:
        raise HTTPException(status_code=404, detail="Request not found")

    artifact_result = await db.execute(
        select(Artifact).where(Artifact.vehicle_request_id == request_id).order_by(Artifact.created_at.desc())
    )
    return [await serialize_artifact(db, artifact) for artifact in artifact_result.scalars().all()]


@app.get("/api/dealers")
async def list_dealers(db: AsyncSession = Depends(get_db)):
    dealer_result = await db.execute(select(Dealer).order_by(Dealer.active.desc(), Dealer.response_score.desc(), Dealer.id.asc()))
    return [serialize_dealer(dealer) for dealer in dealer_result.scalars().all()]


@app.post("/api/dealers")
async def create_dealer(
    req: CreateDealerRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    require_admin_operator(request)
    normalized_email = req.contact_email.strip().lower()
    if not normalized_email:
        raise HTTPException(status_code=400, detail="Dealer contact email is required")

    dealer = Dealer(
        rooftop_name=req.rooftop_name.strip(),
        group_name=req.group_name.strip(),
        state=req.state.strip().upper(),
        city=req.city.strip(),
        franchise_brand=req.franchise_brand.strip(),
        primary_domain=req.primary_domain.strip().lower(),
        contact_name=req.contact_name.strip() if req.contact_name else None,
        contact_email=normalized_email,
        response_score=req.response_score,
        active=True,
    )
    db.add(dealer)
    await db.flush()
    await record_request_audit_event(
        db,
        request,
        event_type="dealer.created",
        entity_type="dealer",
        entity_id=str(dealer.id),
        payload={
            "rooftop_name": dealer.rooftop_name,
            "franchise_brand": dealer.franchise_brand,
            "contact_email": dealer.contact_email,
        },
    )
    await db.commit()
    await db.refresh(dealer)
    return serialize_dealer(dealer)


@app.post("/api/dealers/{dealer_id}/status")
async def update_dealer_status(
    dealer_id: int,
    req: UpdateDealerStatusRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    require_admin_operator(request)
    dealer = await db.get(Dealer, dealer_id)
    if not dealer:
        raise HTTPException(status_code=404, detail="Dealer not found")

    dealer.active = req.active
    await record_request_audit_event(
        db,
        request,
        event_type="dealer.status_updated",
        entity_type="dealer",
        entity_id=str(dealer.id),
        payload={"active": dealer.active, "contact_email": dealer.contact_email},
    )
    await db.commit()
    await db.refresh(dealer)
    return serialize_dealer(dealer)


@app.get("/api/compare-board")
async def get_compare_board(db: AsyncSession = Depends(get_db)):
    conversation_result = await db.execute(select(Conversation).order_by(Conversation.id.desc()))
    rows: list[dict[str, Any]] = []

    for conversation in conversation_result.scalars().all():
        quote_result = await db.execute(
            select(Quote).where(Quote.conversation_id == conversation.id).order_by(Quote.id.desc()).limit(1)
        )
        latest_quote = quote_result.scalar_one_or_none()
        if latest_quote is None:
            continue

        dealer = await db.get(Dealer, conversation.dealer_id)
        vehicle_request = await db.get(VehicleRequest, conversation.vehicle_request_id)
        suspicious_fee_result = await db.execute(
            select(func.count(FeeLine.id)).where(
                FeeLine.quote_id == latest_quote.id,
                FeeLine.is_suspicious.is_(True),
            )
        )
        rows.append(
            {
                "conversation_id": conversation.id,
                "request_id": conversation.vehicle_request_id,
                "request_label": (
                    f"{vehicle_request.year_range or 'New'} {vehicle_request.make} {vehicle_request.model} {vehicle_request.trim}"
                    if vehicle_request
                    else "Unknown request"
                ),
                "dealer_name": dealer.rooftop_name if dealer else "Unknown Dealer",
                "vehicle_price": latest_quote.vehicle_price,
                "dealer_addons_total": latest_quote.dealer_addons_total,
                "doc_fee": latest_quote.doc_fee,
                "tax_and_registration": (latest_quote.tax or 0) + (latest_quote.registration or 0),
                "clean_otd": latest_quote.out_the_door_total,
                "parse_confidence": latest_quote.parse_confidence,
                "quote_status": latest_quote.status.value if hasattr(latest_quote.status, "value") else str(latest_quote.status),
                "conversation_state": conversation.state.value if hasattr(conversation.state, "value") else str(conversation.state),
                "has_suspicious_fees": bool(suspicious_fee_result.scalar_one() or 0),
            }
        )

    rows.sort(key=lambda row: row["clean_otd"] or float("inf"))
    return rows

# ============================
# Upload & Parse
# ============================
@app.post("/api/uploads")
async def upload_artifact(
    request: Request,
    file: UploadFile = File(...),
    vehicle_request_id: int | None = Form(default=None),
    conversation_id: int | None = Form(default=None),
    parse_quote: bool = Form(default=True),
    db: AsyncSession = Depends(get_db),
):
    file_bytes = await file.read()
    if not file_bytes:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")

    if len(file_bytes) > artifact_size_limit_bytes():
        raise HTTPException(status_code=413, detail="Artifact exceeds configured size limit")

    conversation: Conversation | None = None
    if conversation_id is not None:
        conversation = await db.get(Conversation, conversation_id)
        if not conversation:
            raise HTTPException(status_code=404, detail="Conversation not found")
        if vehicle_request_id is not None and conversation.vehicle_request_id != vehicle_request_id:
            raise HTTPException(status_code=400, detail="Conversation does not belong to the supplied request")
        vehicle_request_id = conversation.vehicle_request_id

    if vehicle_request_id is not None:
        vehicle_request = await db.get(VehicleRequest, vehicle_request_id)
        if not vehicle_request:
            raise HTTPException(status_code=404, detail="Vehicle request not found")

    prepared = prepare_artifact(
        filename=file.filename or "upload.bin",
        content_type=file.content_type,
        blob_bytes=file_bytes,
    )
    actor_email = request.headers.get("x-otdzen-operator-email", "").strip().lower() or None

    artifact = Artifact(
        id=prepared.artifact_id,
        vehicle_request_id=vehicle_request_id,
        conversation_id=conversation_id,
        filename=prepared.filename,
        content_type=prepared.content_type,
        size_bytes=prepared.size_bytes,
        sha256=prepared.sha256,
        extracted_text=prepared.extracted_text,
        uploaded_by_email=actor_email,
        blob_bytes=prepared.blob_bytes,
    )
    db.add(artifact)
    await db.flush()

    created_quote: Quote | None = None
    if parse_quote and conversation and prepared.extracted_text:
        created_quote = await parse_and_persist_quote(
            db,
            conversation=conversation,
            raw_text=prepared.extracted_text,
            source_artifact_id=artifact.id,
        )

    await record_request_audit_event(
        db,
        request,
        event_type="artifact.uploaded",
        entity_type="artifact",
        entity_id=artifact.id,
        payload={
            "vehicle_request_id": artifact.vehicle_request_id,
            "conversation_id": artifact.conversation_id,
            "filename": artifact.filename,
            "content_type": artifact.content_type,
            "size_bytes": artifact.size_bytes,
            "quote_id": created_quote.id if created_quote else None,
        },
    )

    if created_quote:
        await record_request_audit_event(
            db,
            request,
            event_type="quote.ingested",
            entity_type="quote",
            entity_id=str(created_quote.id),
            payload={
                "conversation_id": conversation.id,
                "dealer_id": conversation.dealer_id,
                "source_artifact_id": artifact.id,
                "out_the_door_total": created_quote.out_the_door_total,
                "parse_confidence": created_quote.parse_confidence,
            },
        )

    await db.commit()
    await db.refresh(artifact)

    return {
        "artifact": await serialize_artifact(db, artifact),
        "quote": await serialize_quote(db, created_quote) if created_quote else None,
    }

@app.post("/api/quotes/parse", response_model=QuoteParseResult)
async def parse_quote(req: ParseRequest):
    return await parse_quote_text(req.raw_text)


class OperatorLoginRequest(BaseModel):
    email: str
    password: str


class OperatorLogoutRequest(BaseModel):
    email: str
    name: str | None = None
    role: str | None = None


class CreateOperatorUserRequest(BaseModel):
    email: str
    name: str
    password: str
    role: str = "operator"


class UpdateOperatorStatusRequest(BaseModel):
    active: bool


class RotateOperatorPasswordRequest(BaseModel):
    password: str


@app.post("/api/operator-auth/login")
async def operator_login(req: OperatorLoginRequest, db: AsyncSession = Depends(get_db)):
    await sync_operator_users_from_env(db, commit=True)
    operator = await authenticate_operator_user(db, req.email, req.password)

    if not operator:
        raise HTTPException(status_code=401, detail="Invalid credentials")

    await record_audit_event(
        db,
        actor_type="operator",
        actor_id=operator.email,
        event_type="operator.login",
        entity_type="operator_user",
        entity_id=str(operator.id),
        payload={
            "actor_name": operator.name,
            "actor_role": operator.role,
        },
    )
    await db.commit()

    return {
        "id": operator.id,
        "email": operator.email,
        "name": operator.name,
        "role": operator.role,
    }


@app.post("/api/operator-auth/logout")
async def operator_logout(req: OperatorLogoutRequest, db: AsyncSession = Depends(get_db)):
    normalized_email = normalize_operator_email(req.email)
    if not normalized_email:
        raise HTTPException(status_code=400, detail="Email is required")

    from packages.db.models import OperatorUser

    result = await db.execute(select(OperatorUser).where(OperatorUser.email == normalized_email))
    operator = result.scalar_one_or_none()

    await record_audit_event(
        db,
        actor_type="operator",
        actor_id=normalized_email,
        event_type="operator.logout",
        entity_type="operator_user",
        entity_id=str(operator.id) if operator else normalized_email,
        payload={
            "actor_name": req.name or (operator.name if operator else normalized_email),
            "actor_role": req.role or (operator.role if operator else "operator"),
        },
    )
    await db.commit()
    return {"status": "ok"}


@app.get("/api/operator-users")
async def list_operator_users(request: Request, db: AsyncSession = Depends(get_db)):
    require_admin_operator(request)
    result = await db.execute(select(OperatorUser).order_by(OperatorUser.created_at.asc(), OperatorUser.id.asc()))
    return [serialize_operator_user(operator) for operator in result.scalars().all()]


@app.post("/api/operator-users")
async def create_operator_user(
    req: CreateOperatorUserRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    require_admin_operator(request)
    normalized_email = normalize_operator_email(req.email)
    if not normalized_email:
        raise HTTPException(status_code=400, detail="Email is required")

    existing_result = await db.execute(select(OperatorUser).where(OperatorUser.email == normalized_email))
    if existing_result.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Operator already exists")

    operator = OperatorUser(
        email=normalized_email,
        name=req.name.strip() or normalized_email,
        role=req.role.strip().lower() or "operator",
        password_hash=hash_operator_password(req.password),
        active=True,
    )
    db.add(operator)
    await db.flush()
    await record_request_audit_event(
        db,
        request,
        event_type="operator_user.created",
        entity_type="operator_user",
        entity_id=str(operator.id),
        payload={
            "email": operator.email,
            "name": operator.name,
            "role": operator.role,
            "active": operator.active,
        },
    )
    await db.commit()
    await db.refresh(operator)
    return serialize_operator_user(operator)


@app.post("/api/operator-users/{operator_id}/status")
async def update_operator_user_status(
    operator_id: int,
    req: UpdateOperatorStatusRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    require_admin_operator(request)
    operator = await db.get(OperatorUser, operator_id)
    if not operator:
        raise HTTPException(status_code=404, detail="Operator not found")

    operator.active = req.active
    await record_request_audit_event(
        db,
        request,
        event_type="operator_user.status_updated",
        entity_type="operator_user",
        entity_id=str(operator.id),
        payload={
            "email": operator.email,
            "active": operator.active,
        },
    )
    await db.commit()
    await db.refresh(operator)
    return serialize_operator_user(operator)


@app.post("/api/operator-users/{operator_id}/rotate-password")
async def rotate_operator_user_password(
    operator_id: int,
    req: RotateOperatorPasswordRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    require_admin_operator(request)
    operator = await db.get(OperatorUser, operator_id)
    if not operator:
        raise HTTPException(status_code=404, detail="Operator not found")

    operator.password_hash = hash_operator_password(req.password)
    await record_request_audit_event(
        db,
        request,
        event_type="operator_user.password_rotated",
        entity_type="operator_user",
        entity_id=str(operator.id),
        payload={
            "email": operator.email,
        },
    )
    await db.commit()
    await db.refresh(operator)
    return serialize_operator_user(operator)


@app.get("/api/audit-events")
async def get_audit_events(limit: int = 50, db: AsyncSession = Depends(get_db)):
    clamped_limit = max(1, min(limit, 100))
    result = await db.execute(
        select(AuditEvent).order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc()).limit(clamped_limit)
    )
    return [serialize_audit_event(event) for event in result.scalars().all()]

# ============================
# Email Integration Webhook
# ============================
@app.post("/api/webhooks/inbound-email")
async def process_inbound_email(payload: dict, request: Request, db: AsyncSession = Depends(get_db)):
    import re

    to_address = payload.get("to", "")
    match = re.search(r"reply\+(\d+)@", to_address)

    if match:
        conv_id = int(match.group(1))
        conv = await db.get(Conversation, conv_id)
    else:
        res = await db.execute(select(Conversation).order_by(Conversation.id.desc()).limit(1))
        conv = res.scalar_one_or_none()
        
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")

    msg = Message(
        conversation_id=conv.id,
        direction=MessageDirection.INBOUND,
        channel=ConversationChannel.EMAIL,
        subject=payload.get("subject", "No Subject"),
        body_text=payload.get("text", ""),
        raw_payload=payload,
        received_at=datetime.utcnow(),
    )
    db.add(msg)
    await db.flush()

    raw_text = payload.get("text", "")
    created_quote = await parse_and_persist_quote(
        db,
        conversation=conv,
        raw_text=raw_text,
        source_message_id=msg.id,
    )

    if created_quote:
        await record_request_audit_event(
            db,
            request,
            event_type="quote.ingested",
            entity_type="quote",
            entity_id=str(created_quote.id),
            payload={
                "conversation_id": conv.id,
                "dealer_id": conv.dealer_id,
                "source_message_id": msg.id,
                "out_the_door_total": created_quote.out_the_door_total,
                "parse_confidence": created_quote.parse_confidence,
            },
        )

    await db.commit()

    if created_quote:
        from services.orchestrator.counter import evaluate_quote_and_draft_counter

        req = await db.get(VehicleRequest, conv.vehicle_request_id)
        if req:
            await evaluate_quote_and_draft_counter(created_quote, req, conv, db)

    return {"status": "processed"}

# ============================
# Policy & Approvals
# ============================
class ResolveGateRequest(BaseModel):
    action: str  # "approve" or "reject"

@app.get("/api/approvals")
async def get_approvals(db: AsyncSession = Depends(get_db)):
    res = await db.execute(
        select(ApprovalGate).where(ApprovalGate.status == GateStatus.PENDING).order_by(ApprovalGate.created_at.desc())
    )
    return [serialize_model(gate) for gate in res.scalars().all()]

@app.post("/api/approvals/{gate_id}/resolve")
async def resolve_gate(
    gate_id: int,
    req: ResolveGateRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    gate = await db.get(ApprovalGate, gate_id)
    if not gate:
        raise HTTPException(status_code=404, detail="Gate not found")
        
    if req.action == "approve":
        gate.status = GateStatus.APPROVED
    else:
        gate.status = GateStatus.REJECTED

    gate.resolved_at = datetime.utcnow()
    await record_request_audit_event(
        db,
        request,
        event_type="approval_gate.resolved",
        entity_type="approval_gate",
        entity_id=str(gate.id),
        payload={
            "action": req.action,
            "new_status": gate.status.value if hasattr(gate.status, "value") else str(gate.status),
            "conversation_id": gate.conversation_id,
        },
    )
    await db.commit()
    return {"status": "success", "gate_id": gate.id, "new_status": gate.status}

@app.post("/api/messages/{message_id}/send")
async def send_draft_message(message_id: int, request: Request, db: AsyncSession = Depends(get_db)):
    msg = await db.get(Message, message_id)
    if not msg:
        raise HTTPException(status_code=404, detail="Message not found")

    if msg.sent_at:
        raise HTTPException(status_code=400, detail="Message already sent")

    conv = await db.get(Conversation, msg.conversation_id)
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")

    dealer = await db.get(Dealer, conv.dealer_id)
    if dealer is None or not dealer.contact_email:
        raise HTTPException(status_code=400, detail="Dealer contact email is not configured")

    try:
        provider_message_id = await email_adapter.send_outbound(
            to_address=dealer.contact_email,
            subject=msg.subject,
            body=msg.body_text,
            conversation_id=conv.id
        )
        msg.sent_at = datetime.utcnow()
        msg.raw_payload = {
            "provider": email_adapter.provider,
            "provider_message_id": provider_message_id,
            "to_address": dealer.contact_email,
        }
        conv.state = ConversationState.AWAITING_DEALER
        await record_request_audit_event(
            db,
            request,
            event_type="message.sent",
            entity_type="message",
            entity_id=str(msg.id),
            payload={
                "conversation_id": msg.conversation_id,
                "subject": msg.subject,
                "channel": msg.channel.value if hasattr(msg.channel, "value") else str(msg.channel),
                "provider": email_adapter.provider,
                "to_address": dealer.contact_email,
                "provider_message_id": provider_message_id,
            },
        )
        await db.commit()
        return {
            "status": "success",
            "sent_at": msg.sent_at.isoformat(),
            "provider_message_id": provider_message_id,
            "provider": email_adapter.provider,
        }
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as e:
        import logging
        logging.error(f"Failed to send email: {e}")
        raise HTTPException(status_code=500, detail="Failed to send email")

@app.post("/api/approvals/{conversation_id}/action")
async def execute_gated_action(conversation_id: int, action: str, db: AsyncSession = Depends(get_db)):
    """
    Simulates a gated action (like credit app, deposit)
    that needs to pass the policy evaluation and audit layer.
    """
    req = PolicyEvalRequest(actor="buyer", action_type=action, target_id=str(conversation_id), payload={})
    res = await policy_service.evaluate_action(req)
    
    if not res.allowed:
        from packages.db.models import ApprovalGate, GateStatus, GateType
        gate = ApprovalGate(
            buyer_id=1,
            conversation_id=conversation_id,
            gate_type=GateType(res.gate_required),
            summary=f"Action blocked: {action}. Please review and approve.",
            status=GateStatus.PENDING
        )
        db.add(gate)
        await db.commit()

        raise HTTPException(status_code=403, detail={"message": res.reason, "gate_required": res.gate_required})
    
    return {"status": "success", "action": action, "conversation": conversation_id, "message": "Policy passed."}

@app.post("/api/conversations/bootstrap")
async def start_conversation(request_id: int, db: AsyncSession = Depends(get_db)):
    vehicle_request = await db.get(VehicleRequest, request_id)
    if vehicle_request is None:
        raise HTTPException(status_code=404, detail="Request not found")

    from services.orchestrator.sourcing import source_dealers_for_request

    bootstrapped_count = await source_dealers_for_request(vehicle_request, db)
    return {
        "status": vehicle_request.status.value if hasattr(vehicle_request.status, "value") else str(vehicle_request.status),
        "bootstrapped_count": bootstrapped_count,
    }
