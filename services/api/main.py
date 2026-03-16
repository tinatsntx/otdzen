from fastapi import FastAPI, Depends, HTTPException, Request, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
import time

from packages.schemas.core import VehicleRequestCreate, QuoteParseResult, FeeLineOut, PolicyEvalRequest
from packages.db.models import RequestStatus, FinanceMode, FeeLineType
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
from packages.db.models import AuditEvent, Buyer, OperatorUser, VehicleRequest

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

mock_stats = {
    "active_requests": 0,
    "pending_approvals": 1,
    "quotes_received": 8,
    "last_activity": "Just now"
}

# ============================
# Dashboard
# ============================
@app.get("/api/dashboard/stats")
async def get_dashboard_stats(db: AsyncSession = Depends(get_db)):
    from packages.db.models import ApprovalGate, GateStatus
    
    # Update active requests count dynamically from the DB
    result = await db.execute(select(func.count(VehicleRequest.id)))
    active_requests = result.scalar_one()
    
    # Calculate real pending approvals from DB
    approvals_result = await db.execute(select(func.count(ApprovalGate.id)).where(ApprovalGate.status == GateStatus.PENDING))
    pending_approvals = approvals_result.scalar_one()

    latest_audit_result = await db.execute(
        select(AuditEvent).order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc()).limit(1)
    )
    latest_audit = latest_audit_result.scalar_one_or_none()
    last_activity = latest_audit.created_at.isoformat() if latest_audit and latest_audit.created_at else "No activity yet"

    return {
        "active_requests": active_requests,
        "pending_approvals": pending_approvals,
        "quotes_received": 8,
        "last_activity": last_activity,
    }

# ============================
# Vehicle Requests
# ============================
@app.get("/api/vehicle-requests")
async def list_vehicle_requests(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(VehicleRequest))
    requests = result.scalars().all()
    # Add mock dealers_contacted and best_otd since we aren't joining quotes yet
    out = []
    for r in requests:
        dict_r = {k: v for k, v in r.__dict__.items() if not k.startswith('_')}
        dict_r["dealers_contacted"] = 0
        dict_r["best_otd"] = None
        out.append(dict_r)
    return out

@app.post("/api/vehicle-requests")
async def create_vehicle_request(
    req: VehicleRequestCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    from packages.db.models import RequestStatus
    # For MVP: autocreate the mock buyer if they don't exist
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
    
    # 2. Automatically Source Dealers and bootstrap conversations!
    # Instead of doing it inline which blocks the response, we'd normally put it in a background task.
    # For MVP, we will run it inline.
    from services.orchestrator.sourcing import source_dealers_for_request
    await source_dealers_for_request(db_req, db)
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

    # Return formatted similar to what frontend expects
    dict_r = {k: v for k, v in db_req.__dict__.items() if not k.startswith('_')}
    dict_r["dealers_contacted"] = 2 # Hardcoded based on our orchestrator logic for now
    dict_r["best_otd"] = None
    return dict_r

@app.get("/api/vehicle-requests/{request_id}")
async def get_vehicle_request(request_id: int, db: AsyncSession = Depends(get_db)):
    req = await db.get(VehicleRequest, request_id)
    if not req:
        raise HTTPException(status_code=404, detail="Request not found")
    
    # Calculate dealers contacted from DB
    from packages.db.models import Conversation
    count_res = await db.execute(select(func.count(Conversation.id)).where(Conversation.vehicle_request_id == request_id))
    dealers_contacted = count_res.scalar_one()
    
    dict_r = {k: v for k, v in req.__dict__.items() if not k.startswith('_')}
    dict_r["dealers_contacted"] = dealers_contacted
    dict_r["best_otd"] = None # calculate later
    return dict_r

@app.get("/api/vehicle-requests/{request_id}/conversations")
async def get_conversations(request_id: int, db: AsyncSession = Depends(get_db)):
    from packages.db.models import Conversation, Dealer, Message, Quote

    # Relationships are not configured for async eager loading in this MVP,
    # so fetch the related dealer/messages/quotes explicitly.
    c_result = await db.execute(select(Conversation).where(Conversation.vehicle_request_id == request_id))
    conversations = c_result.scalars().all()
    
    out = []
    for c in conversations:
        dealer = await db.get(Dealer, c.dealer_id)
        
        m_result = await db.execute(select(Message).where(Message.conversation_id == c.id).order_by(Message.id.asc()))
        messages = [{k:v for k,v in m.__dict__.items() if not k.startswith('_')} for m in m_result.scalars().all()]
        
        q_result = await db.execute(select(Quote).where(Quote.conversation_id == c.id).order_by(Quote.id.desc()))
        quotes = [{k:v for k,v in q.__dict__.items() if not k.startswith('_')} for q in q_result.scalars().all()]
        
        out.append({
            "id": c.id,
            "state": c.state,
            "channel": c.channel,
            "dealer": {k:v for k,v in dealer.__dict__.items() if not k.startswith('_')} if dealer else None,
            "messages": messages,
            "quotes": quotes
        })
        
    return out

# ============================
# Upload & Parse
# ============================
@app.post("/api/uploads")
async def upload_artifact(file: UploadFile = File(...)):
    # Mock upload to S3 / Object Store
    artifact_id = f"artifact_{int(time.time())}"
    return {"artifact_id": artifact_id, "filename": file.filename}

from pydantic import BaseModel

class ParseRequest(BaseModel):
    raw_text: str

@app.post("/api/quotes/parse", response_model=QuoteParseResult)
async def parse_quote(req: ParseRequest):
    from services.ingest.parser import parse_quote_text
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
    """
    Simulates receiving an inbound email from SendGrid/SES.
    1. Extracts conversation ID from the 'to' address
    2. Runs AI Parsing to extract Quote
    3. Saves Message and Quote to actual database
    """
    from packages.db.models import Conversation, Message, MessageDirection, ConversationChannel, Quote, FeeLine, QuoteStatus
    from services.ingest.parser import parse_quote_text, summarize_quote_components
    import re
    
    # 1. Parse 'to' address to find conversation ID
    to_address = payload.get("to", "")
    match = re.search(r"reply\+(\d+)@", to_address)
    
    # Find conversation based on email structure or fallback to latest for MVP
    if match:
        conv_id = int(match.group(1))
        conv = await db.get(Conversation, conv_id)
    else:
        res = await db.execute(select(Conversation).order_by(Conversation.id.desc()).limit(1))
        conv = res.scalar_one_or_none()
        
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
            
    # 2. Save Message
    msg = Message(
        conversation_id=conv.id,
        direction=MessageDirection.INBOUND,
        channel=ConversationChannel.EMAIL,
        subject=payload.get("subject", "No Subject"),
        body_text=payload.get("text", "")
    )
    db.add(msg)
    await db.commit()
    await db.refresh(msg)
    
    # 3. AI Parse the text
    raw_text = payload.get("text", "")
    if len(raw_text) > 20: 
        try:
            parsed = await parse_quote_text(raw_text)
            quote_totals = summarize_quote_components(parsed)
            
            # 4. Save Quote
            quote = Quote(
                conversation_id=conv.id,
                dealer_id=conv.dealer_id,
                source_message_id=msg.id,
                vehicle_price=parsed.vehicle_price,
                dealer_discount=parsed.dealer_discount,
                manufacturer_incentives=parsed.manufacturer_incentives,
                dealer_addons_total=quote_totals.dealer_addons_total,
                doc_fee=quote_totals.doc_fee,
                tax=quote_totals.tax,
                registration=quote_totals.registration,
                other_fees_total=quote_totals.other_fees_total,
                out_the_door_total=parsed.out_the_door_total,
                comparable_score=parsed.comparable_score,
                parse_confidence=parsed.parse_confidence,
                status=QuoteStatus.VERIFIED if not parsed.is_ambiguous else QuoteStatus.DRAFT
            )
            db.add(quote)
            await db.flush()
            
            # Save Fees
            for fee in parsed.fees:
                f = FeeLine(
                    quote_id=quote.id,
                    line_type=fee.type,
                    label=fee.label,
                    amount=fee.amount,
                    is_mandatory=fee.is_mandatory,
                    is_suspicious=fee.is_suspicious
                )
                db.add(f)
            await record_request_audit_event(
                db,
                request,
                event_type="quote.ingested",
                entity_type="quote",
                entity_id=str(quote.id),
                payload={
                    "conversation_id": conv.id,
                    "dealer_id": conv.dealer_id,
                    "out_the_door_total": parsed.out_the_door_total,
                    "parse_confidence": parsed.parse_confidence,
                },
            )
            await db.commit()
            
            # 5. Evaluate and Counter
            from services.orchestrator.counter import evaluate_quote_and_draft_counter
            from packages.db.models import VehicleRequest
            req = await db.get(VehicleRequest, conv.vehicle_request_id)
            if req:
                await evaluate_quote_and_draft_counter(quote, req, conv, db)
                
        except Exception as e:
            import logging
            logging.error(f"Failed to parse inbound email: {e}")
            
    return {"status": "processed"}

# ============================
# Policy & Approvals
# ============================
from pydantic import BaseModel

class ResolveGateRequest(BaseModel):
    action: str  # "approve" or "reject"

@app.get("/api/approvals")
async def get_approvals(db: AsyncSession = Depends(get_db)):
    from packages.db.models import ApprovalGate, GateStatus
    res = await db.execute(select(ApprovalGate).where(ApprovalGate.status == GateStatus.PENDING).order_by(ApprovalGate.created_at.desc()))
    return [{k:v for k,v in g.__dict__.items() if not k.startswith('_')} for g in res.scalars().all()]

@app.post("/api/approvals/{gate_id}/resolve")
async def resolve_gate(
    gate_id: int,
    req: ResolveGateRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    from packages.db.models import ApprovalGate, GateStatus
    import datetime
    gate = await db.get(ApprovalGate, gate_id)
    if not gate:
        raise HTTPException(status_code=404, detail="Gate not found")
        
    if req.action == "approve":
        gate.status = GateStatus.APPROVED
    else:
        gate.status = GateStatus.REJECTED
        
    gate.resolved_at = datetime.datetime.utcnow()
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
    from packages.db.models import Message, ConversationState, Conversation
    import datetime
    msg = await db.get(Message, message_id)
    if not msg:
        raise HTTPException(status_code=404, detail="Message not found")
        
    if msg.sent_at:
        raise HTTPException(status_code=400, detail="Message already sent")
        
    conv = await db.get(Conversation, msg.conversation_id)
    
    # Send it using the adapter
    try:
        thread_id = await email_adapter.send_outbound(
            to_address="sales@mockdealer.com", # Hardcoded in MVP
            subject=msg.subject,
            body=msg.body_text,
            conversation_id=conv.id
        )
        msg.sent_at = datetime.datetime.utcnow()
        if conv:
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
            },
        )
        await db.commit()
        return {"status": "success", "sent_at": msg.sent_at.isoformat()}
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
async def start_conversation(request_id: int):
    # Mock starting a conversation with a dealer
    message_id = await email_adapter.send_outbound(
        to_address="sales@mockdealer.com",
        subject="Request for new vehicle out-the-door price",
        body="I'm interested in the 4Runner. Please provide a clean OTD quote.",
        conversation_id=999
    )
    return {"status": RequestStatus.CONVERSATIONS_BOOTSTRAPPED, "thread": message_id}
