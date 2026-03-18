from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.middleware.trustedhost import TrustedHostMiddleware

from packages.core.enums import (
    ConversationChannel,
    ConversationState,
    FinanceMode,
    GateStatus,
    GateType,
    MessageDirection,
    QuoteStatus,
    RequestStatus,
)
from packages.core.us_states import normalize_us_state_code
from packages.db.database import get_db
from packages.db.models import (
    ApprovalGate,
    Artifact,
    AuditEvent,
    BenchmarkSnapshot,
    Buyer,
    Conversation,
    Dealer,
    FeeLine,
    InventoryUnit,
    Message,
    OperatorUser,
    Quote,
    VehicleRequest,
)
from packages.schemas.core import (
    BuyerLoginRequest,
    BuyerPasswordResetRequest,
    BuyerRegisterRequest,
    PolicyEvalRequest,
    QuoteParseResult,
    RequestCoverageOut,
    VehicleCatalogOptionsOut,
    VehiclePricingGuidanceOut,
    VehicleRequestCreate,
)
from services.api.audit import record_audit_event, record_request_audit_event, serialize_audit_event
from services.api.buyer_accounts import (
    authenticate_buyer,
    create_buyer_account,
    normalize_buyer_email,
    reset_buyer_password,
    serialize_buyer,
)
from services.api.operator_accounts import (
    authenticate_operator_user,
    hash_operator_password,
    normalize_operator_email,
    serialize_operator_user,
    sync_operator_users_from_env,
)
from services.api.security import (
    ApiAccessMiddleware,
    RateLimitMiddleware,
    SecurityHeadersMiddleware,
    get_allowed_hosts,
    get_allowed_origins,
)
from services.catalog.vehicle_catalog import vehicle_catalog_service
from services.evaluation.benchmarking import DealCandidate, BenchmarkSnapshotValues, build_benchmark_snapshot
from services.ingest.artifacts import artifact_size_limit_bytes, prepare_artifact
from services.ingest.parser import parse_quote_text
from services.ingest.persistence import persist_quote_parse
from services.messaging.adapter import email_adapter
from services.messaging.threading import extract_thread_headers, match_conversation_for_inbound
from services.orchestrator.counter import evaluate_quote_and_draft_counter
from services.orchestrator.sourcing import (
    build_request_dealer_coverage,
    resolve_request_purchase_state,
    source_dealers_for_request,
    summarize_request_dealer_coverage,
)
from services.policy.middleware import policy_service
from services.pricing.clean_otd import QuoteFinancials, quote_financials_from_models
from services.pricing.intake_guidance import intake_pricing_guidance_service
from services.pricing.money import cents_to_float


app = FastAPI(title="OTDZEN API", docs_url=None, redoc_url=None, openapi_url=None)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_allowed_origins(),
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=[
        "Content-Type",
        "X-OTDZEN-Internal-Key",
        "X-OTDZEN-Webhook-Secret",
        "X-OTDZEN-Buyer-Id",
        "X-OTDZEN-Buyer-Email",
        "X-OTDZEN-Buyer-Name",
        "X-OTDZEN-Operator-Email",
        "X-OTDZEN-Operator-Name",
        "X-OTDZEN-Operator-Role",
    ],
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=get_allowed_hosts())
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(RateLimitMiddleware)
app.add_middleware(ApiAccessMiddleware)


BUYER_ID_HEADER = "x-otdzen-buyer-id"
BUYER_EMAIL_HEADER = "x-otdzen-buyer-email"
BUYER_NAME_HEADER = "x-otdzen-buyer-name"
OPERATOR_EMAIL_HEADER = "x-otdzen-operator-email"
OPERATOR_NAME_HEADER = "x-otdzen-operator-name"
OPERATOR_ROLE_HEADER = "x-otdzen-operator-role"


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


class ResolveGateRequest(BaseModel):
    action: str


@dataclass(frozen=True)
class QuoteContext:
    conversation: Conversation
    dealer: Dealer | None
    quote: Quote
    fees: list[FeeLine]
    financials: QuoteFinancials


def serialize_model(instance: Any, *, exclude: set[str] | None = None) -> dict[str, Any]:
    excluded = exclude or set()
    serialized: dict[str, Any] = {}
    for key, value in instance.__dict__.items():
        if key.startswith("_") or key in excluded:
            continue
        if isinstance(value, datetime):
            serialized[key] = value.isoformat()
        elif hasattr(value, "value"):
            serialized[key] = value.value
        else:
            serialized[key] = value
    return serialized


def serialize_dealer(dealer: Dealer) -> dict[str, Any]:
    return serialize_model(dealer)


def serialize_message(message: Message) -> dict[str, Any]:
    payload = serialize_model(message)
    payload["direction"] = message.direction.value if hasattr(message.direction, "value") else message.direction
    payload["channel"] = message.channel.value if hasattr(message.channel, "value") else message.channel
    return payload


def serialize_fee_line(fee: FeeLine) -> dict[str, Any]:
    return {
        "id": fee.id,
        "type": fee.line_type.value if hasattr(fee.line_type, "value") else fee.line_type,
        "label": fee.label,
        "amount": fee.amount,
        "is_mandatory": fee.is_mandatory,
        "is_suspicious": fee.is_suspicious,
        "notes": fee.notes,
    }


async def serialize_quote(db: AsyncSession, quote: Quote) -> dict[str, Any]:
    fee_result = await db.execute(select(FeeLine).where(FeeLine.quote_id == quote.id).order_by(FeeLine.id.asc()))
    fee_lines = fee_result.scalars().all()
    serialized_quote = serialize_model(quote)
    financials = quote_financials_from_models(quote, fee_lines)
    serialized_quote["fees"] = [serialize_fee_line(fee) for fee in fee_lines]
    serialized_quote["has_suspicious_fees"] = financials.suspicious_fees_cents > 0
    serialized_quote["suspicious_fees_total"] = cents_to_float(financials.suspicious_fees_cents)
    serialized_quote["clean_out_the_door_total"] = (
        quote.clean_out_the_door_total
        if quote.clean_out_the_door_total is not None
        else cents_to_float(financials.clean_otd_cents)
    )
    return serialized_quote


async def serialize_artifact(db: AsyncSession, artifact: Artifact) -> dict[str, Any]:
    serialized_artifact = serialize_model(artifact, exclude={"blob_bytes"})
    quote_result = await db.execute(
        select(Quote.id).where(Quote.source_artifact_id == artifact.id).order_by(Quote.id.desc())
    )
    serialized_artifact["quote_ids"] = quote_result.scalars().all()
    return serialized_artifact


def serialize_inventory_unit(unit: InventoryUnit) -> dict[str, Any]:
    serialized = serialize_model(unit)
    if serialized.get("source_metadata") is None:
        serialized["source_metadata"] = {}
    return serialized


def require_admin_operator(request: Request) -> tuple[str, str, str]:
    role = request.headers.get(OPERATOR_ROLE_HEADER, "").strip().lower()
    email = request.headers.get(OPERATOR_EMAIL_HEADER, "").strip().lower()
    name = request.headers.get(OPERATOR_NAME_HEADER, "").strip() or email or "operator"
    if role != "admin" or not email:
        raise HTTPException(status_code=403, detail="Admin operator access required")
    return email, name, role


async def current_buyer(request: Request, db: AsyncSession) -> Buyer | None:
    raw_id = request.headers.get(BUYER_ID_HEADER, "").strip()
    if raw_id.isdigit():
        buyer = await db.get(Buyer, int(raw_id))
        if buyer is not None:
            return buyer

    buyer_email = normalize_buyer_email(request.headers.get(BUYER_EMAIL_HEADER, ""))
    if not buyer_email:
        return None

    result = await db.execute(select(Buyer).where(Buyer.email == buyer_email))
    return result.scalar_one_or_none()


async def require_buyer(request: Request, db: AsyncSession) -> Buyer:
    buyer = await current_buyer(request, db)
    if buyer is None:
        raise HTTPException(status_code=401, detail="Buyer authentication required")
    return buyer


async def ensure_request_access(
    db: AsyncSession,
    request: Request,
    request_id: int,
) -> VehicleRequest:
    vehicle_request = await db.get(VehicleRequest, request_id)
    if vehicle_request is None:
        raise HTTPException(status_code=404, detail="Request not found")

    buyer = await current_buyer(request, db)
    if buyer is not None and vehicle_request.buyer_id != buyer.id:
        raise HTTPException(status_code=404, detail="Request not found")

    return vehicle_request


async def request_dealers_contacted(db: AsyncSession, request_id: int) -> int:
    count_result = await db.execute(
        select(func.count(Conversation.id)).where(Conversation.vehicle_request_id == request_id)
    )
    return int(count_result.scalar_one() or 0)


async def load_request_quote_contexts(db: AsyncSession, request_id: int) -> list[QuoteContext]:
    conversation_result = await db.execute(
        select(Conversation).where(Conversation.vehicle_request_id == request_id).order_by(Conversation.id.asc())
    )
    contexts: list[QuoteContext] = []

    for conversation in conversation_result.scalars().all():
        quote_result = await db.execute(
            select(Quote)
            .where(
                Quote.conversation_id == conversation.id,
                Quote.status != QuoteStatus.SUPERSEDED,
            )
            .order_by(Quote.id.desc())
            .limit(1)
        )
        quote = quote_result.scalar_one_or_none()
        if quote is None:
            continue

        fee_result = await db.execute(select(FeeLine).where(FeeLine.quote_id == quote.id).order_by(FeeLine.id.asc()))
        fees = fee_result.scalars().all()
        dealer = await db.get(Dealer, conversation.dealer_id) if conversation.dealer_id else None
        contexts.append(
            QuoteContext(
                conversation=conversation,
                dealer=dealer,
                quote=quote,
                fees=fees,
                financials=quote_financials_from_models(quote, fees),
            )
        )

    return contexts


async def request_best_otd(db: AsyncSession, request_id: int) -> float | None:
    contexts = await load_request_quote_contexts(db, request_id)
    if not contexts:
        return None
    return min(context.quote.out_the_door_total for context in contexts if context.quote.out_the_door_total is not None)


async def request_best_clean_otd(db: AsyncSession, request_id: int) -> float | None:
    contexts = await load_request_quote_contexts(db, request_id)
    if not contexts:
        return None
    best_cents = min(context.financials.clean_otd_cents for context in contexts)
    return cents_to_float(best_cents)


def build_request_status_note(
    vehicle_request: VehicleRequest,
    *,
    purchase_state: str | None,
    matching_dealer_count: int,
    in_state_dealer_count: int,
    within_radius_count: int,
    dealers_contacted: int,
    effective_status: RequestStatus,
) -> str | None:
    if effective_status == RequestStatus.NO_DEALER_COVERAGE:
        if matching_dealer_count == 0:
            return f"No active {vehicle_request.make} dealer contacts are available in the roster yet."
        if purchase_state:
            return (
                f"No active {vehicle_request.make} dealer contacts are available inside the configured "
                f"{purchase_state} search area yet. Increase the radius or add a dealer to continue."
            )
        return f"No active {vehicle_request.make} dealer contacts are available in the roster yet."

    if (
        purchase_state
        and matching_dealer_count > 0
        and within_radius_count == 0
        and dealers_contacted > 0
    ):
        return (
            f"No active {vehicle_request.make} contacts were available inside the configured "
            f"{purchase_state} search area, so outreach expanded to the wider roster."
        )

    if (
        purchase_state
        and matching_dealer_count > 0
        and in_state_dealer_count == 0
        and within_radius_count > 0
        and dealers_contacted > 0
    ):
        return (
            f"No in-state {vehicle_request.make} contacts were available in {purchase_state}, "
            "so outreach started with the closest out-of-state dealers inside the search area."
        )

    return None


async def summarize_request_status(
    db: AsyncSession,
    vehicle_request: VehicleRequest,
    *,
    dealers_contacted: int,
) -> tuple[RequestStatus, str | None, str | None]:
    purchase_state = await resolve_request_purchase_state(vehicle_request, db)
    coverage = await summarize_request_dealer_coverage(vehicle_request, db)

    effective_status = vehicle_request.status
    if dealers_contacted > 0 and vehicle_request.status in {
        RequestStatus.SOURCING,
        RequestStatus.NO_DEALER_COVERAGE,
    }:
        effective_status = RequestStatus.AWAITING_QUOTES
    elif dealers_contacted == 0:
        if vehicle_request.status in {RequestStatus.SOURCING, RequestStatus.NO_DEALER_COVERAGE} and coverage.matching_dealer_count == 0:
            effective_status = RequestStatus.NO_DEALER_COVERAGE
        elif vehicle_request.status == RequestStatus.NO_DEALER_COVERAGE and coverage.matching_dealer_count > 0:
            effective_status = RequestStatus.SOURCING

    status_note = build_request_status_note(
        vehicle_request,
        purchase_state=purchase_state,
        matching_dealer_count=coverage.matching_dealer_count,
        in_state_dealer_count=coverage.in_state_dealer_count,
        within_radius_count=coverage.within_radius_count,
        dealers_contacted=dealers_contacted,
        effective_status=effective_status,
    )
    return effective_status, purchase_state, status_note


async def serialize_vehicle_request_summary(
    db: AsyncSession,
    vehicle_request: VehicleRequest,
) -> dict[str, Any]:
    serialized_request = serialize_model(vehicle_request)
    dealers_contacted = await request_dealers_contacted(db, vehicle_request.id)
    effective_status, purchase_state, status_note = await summarize_request_status(
        db,
        vehicle_request,
        dealers_contacted=dealers_contacted,
    )
    serialized_request["status"] = effective_status.value
    serialized_request["purchase_state"] = purchase_state
    serialized_request["status_note"] = status_note
    serialized_request["dealers_contacted"] = dealers_contacted
    serialized_request["best_otd"] = await request_best_otd(db, vehicle_request.id)
    serialized_request["best_clean_otd"] = await request_best_clean_otd(db, vehicle_request.id)
    return serialized_request


def coverage_outreach_status(
    conversation: Conversation | None,
    *,
    has_inventory_match: bool,
    has_unsent_outbound: bool,
    has_sent_outbound: bool,
    has_inbound: bool,
    quote_count: int,
) -> tuple[str, str | None]:
    if conversation is None:
        if has_inventory_match:
            return "inventory_verified", "Exact in-stock unit verified before outreach."
        return "not_contacted", "Eligible dealer in the current search area."

    if quote_count > 0:
        return "quote_received", "Dealer pricing received and attached to this request."
    if has_inbound:
        return "dealer_replied", "Dealer replied but no normalized quote is attached yet."
    if has_sent_outbound or conversation.state == ConversationState.AWAITING_DEALER:
        return "awaiting_reply", "Initial outreach was sent and is awaiting dealer response."
    if has_unsent_outbound or conversation.state == ConversationState.DRAFTING:
        return "draft_ready", "Draft outreach exists but has not been sent yet."
    return "thread_started", "Dealer thread exists but no outbound status is available yet."


async def build_request_coverage_payload(
    db: AsyncSession,
    vehicle_request: VehicleRequest,
) -> dict[str, Any]:
    coverage_snapshot = await build_request_dealer_coverage(vehicle_request, db, refresh_inventory=True)
    conversation_result = await db.execute(
        select(Conversation)
        .where(Conversation.vehicle_request_id == vehicle_request.id)
        .order_by(Conversation.id.asc())
    )
    conversations = conversation_result.scalars().all()
    conversations_by_dealer = {conversation.dealer_id: conversation for conversation in conversations if conversation.dealer_id}

    conversation_ids = [conversation.id for conversation in conversations]
    messages_by_conversation: dict[int, list[Message]] = {}
    quote_counts_by_conversation: dict[int, int] = {}
    if conversation_ids:
        message_result = await db.execute(
            select(Message)
            .where(Message.conversation_id.in_(conversation_ids))
            .order_by(Message.id.asc())
        )
        for message in message_result.scalars().all():
            messages_by_conversation.setdefault(message.conversation_id, []).append(message)

        quote_result = await db.execute(select(Quote).where(Quote.conversation_id.in_(conversation_ids)))
        for quote in quote_result.scalars().all():
            quote_counts_by_conversation[quote.conversation_id] = quote_counts_by_conversation.get(quote.conversation_id, 0) + 1

    dealers = []
    for entry in coverage_snapshot.entries[:12]:
        conversation = conversations_by_dealer.get(entry.dealer.id)
        messages = messages_by_conversation.get(conversation.id, []) if conversation is not None else []
        quote_count = quote_counts_by_conversation.get(conversation.id, 0) if conversation is not None else 0
        latest_sent = max(
            (message.sent_at for message in messages if message.sent_at is not None),
            default=None,
        )
        status, reason = coverage_outreach_status(
            conversation,
            has_inventory_match=bool(entry.inventory_units),
            has_unsent_outbound=any(
                message.direction == MessageDirection.OUTBOUND and message.sent_at is None for message in messages
            ),
            has_sent_outbound=any(
                message.direction == MessageDirection.OUTBOUND and message.sent_at is not None for message in messages
            ),
            has_inbound=any(message.direction == MessageDirection.INBOUND for message in messages),
            quote_count=quote_count,
        )
        dealers.append(
            {
                "dealer": serialize_dealer(entry.dealer),
                "within_search_area": entry.within_search_area,
                "approximate_distance_miles": (
                    round(entry.approximate_distance_miles, 1)
                    if entry.approximate_distance_miles is not None
                    else None
                ),
                "inventory_match_count": len(entry.inventory_units),
                "inventory_units": [serialize_inventory_unit(unit) for unit in entry.inventory_units[:3]],
                "conversation_id": conversation.id if conversation is not None else None,
                "outreach_status": status,
                "latest_sent_at": latest_sent.isoformat() if latest_sent is not None else None,
                "last_activity_at": (
                    conversation.last_message_at.isoformat()
                    if conversation is not None and conversation.last_message_at is not None
                    else None
                ),
                "quote_count": quote_count,
                "status_reason": reason,
            }
        )

    return {
        "purchase_state": coverage_snapshot.summary.preferred_state,
        "radius_miles": vehicle_request.radius_miles,
        "search_expanded": coverage_snapshot.search_expanded,
        "total_matching_dealers": coverage_snapshot.summary.matching_dealer_count,
        "in_search_area_dealers": coverage_snapshot.summary.within_radius_count,
        "exact_inventory_dealers": sum(1 for entry in coverage_snapshot.entries if entry.inventory_units),
        "dealers_contacted": len(conversations_by_dealer),
        "dealers": dealers,
    }


async def build_compare_rows(
    db: AsyncSession,
    vehicle_request: VehicleRequest,
) -> list[dict[str, Any]]:
    contexts = await load_request_quote_contexts(db, vehicle_request.id)
    rows: list[dict[str, Any]] = []

    for context in contexts:
        clean_otd = context.quote.clean_out_the_door_total or cents_to_float(context.financials.clean_otd_cents)
        rows.append(
            {
                "conversation_id": context.conversation.id,
                "quote_id": context.quote.id,
                "request_id": vehicle_request.id,
                "request_label": (
                    f"{vehicle_request.year_range or 'New'} {vehicle_request.make} "
                    f"{vehicle_request.model} {vehicle_request.trim}"
                ),
                "dealer_name": context.dealer.rooftop_name if context.dealer else "Unknown Dealer",
                "dealer_email": context.dealer.contact_email if context.dealer else None,
                "quoted_otd": context.quote.out_the_door_total or 0,
                "clean_otd": clean_otd,
                "suspicious_fees_total": cents_to_float(context.financials.suspicious_fees_cents),
                "discount_total": (context.quote.dealer_discount or 0) + (context.quote.manufacturer_incentives or 0),
                "delta_to_target": round(clean_otd - (vehicle_request.target_otd or 0), 2),
                "delta_to_best": 0.0,
                "parse_confidence": context.quote.parse_confidence or 0,
                "quote_status": context.quote.status.value if hasattr(context.quote.status, "value") else str(context.quote.status),
                "conversation_state": (
                    context.conversation.state.value
                    if hasattr(context.conversation.state, "value")
                    else str(context.conversation.state)
                ),
                "has_suspicious_fees": context.financials.suspicious_fees_cents > 0,
            }
        )

    rows.sort(key=lambda row: row["clean_otd"] or float("inf"))
    if rows:
        best_clean = rows[0]["clean_otd"]
        for row in rows:
            row["delta_to_best"] = round(row["clean_otd"] - best_clean, 2)
    return rows


async def get_or_create_benchmark_snapshot(
    db: AsyncSession,
    vehicle_request: VehicleRequest,
) -> tuple[BenchmarkSnapshot, BenchmarkSnapshotValues, list[QuoteContext], bool]:
    contexts = await load_request_quote_contexts(db, vehicle_request.id)
    candidates = [
        DealCandidate(
            quote_id=context.quote.id,
            conversation_id=context.conversation.id,
            dealer_name=context.dealer.rooftop_name if context.dealer else "Unknown Dealer",
            clean_otd_cents=context.financials.clean_otd_cents,
            quoted_otd_cents=context.financials.quoted_otd_cents,
            suspicious_fees_cents=context.financials.suspicious_fees_cents,
            parse_confidence=context.quote.parse_confidence or 0,
        )
        for context in contexts
    ]
    values = build_benchmark_snapshot(vehicle_request, candidates)
    basis_quote_id = min(candidates, key=lambda item: item.clean_otd_cents).quote_id if candidates else None

    latest_result = await db.execute(
        select(BenchmarkSnapshot)
        .where(BenchmarkSnapshot.vehicle_request_id == vehicle_request.id)
        .order_by(BenchmarkSnapshot.created_at.desc(), BenchmarkSnapshot.id.desc())
        .limit(1)
    )
    latest_snapshot = latest_result.scalar_one_or_none()
    if (
        latest_snapshot is not None
        and latest_snapshot.basis_quote_id == basis_quote_id
        and latest_snapshot.sample_size == values.sample_size
    ):
        return latest_snapshot, values, contexts, False

    snapshot = BenchmarkSnapshot(
        vehicle_request_id=vehicle_request.id,
        basis_quote_id=basis_quote_id,
        sample_size=values.sample_size,
        best_clean_otd=cents_to_float(values.best_clean_otd_cents),
        median_clean_otd=cents_to_float(values.median_clean_otd_cents),
        target_low_otd=cents_to_float(values.target_low_otd_cents),
        target_high_otd=cents_to_float(values.target_high_otd_cents),
        strong_deal_threshold=cents_to_float(values.strong_deal_threshold_cents),
        walk_away_threshold=cents_to_float(values.walk_away_threshold_cents),
        recommended_next_counter=cents_to_float(values.recommended_next_counter_cents),
        summary_json=values.summary,
    )
    db.add(snapshot)
    await db.flush()
    return snapshot, values, contexts, True


def serialize_benchmark_snapshot(snapshot: BenchmarkSnapshot) -> dict[str, Any]:
    return {
        "id": snapshot.id,
        "vehicle_request_id": snapshot.vehicle_request_id,
        "sample_size": snapshot.sample_size,
        "best_clean_otd": snapshot.best_clean_otd,
        "median_clean_otd": snapshot.median_clean_otd,
        "target_low_otd": snapshot.target_low_otd,
        "target_high_otd": snapshot.target_high_otd,
        "strong_deal_threshold": snapshot.strong_deal_threshold,
        "walk_away_threshold": snapshot.walk_away_threshold,
        "recommended_next_counter": snapshot.recommended_next_counter,
        "summary_json": snapshot.summary_json or {},
        "created_at": snapshot.created_at.isoformat() if snapshot.created_at else None,
    }


async def build_strategy_payload(
    db: AsyncSession,
    vehicle_request: VehicleRequest,
) -> dict[str, Any]:
    snapshot, values, contexts, _created = await get_or_create_benchmark_snapshot(db, vehicle_request)
    best_clean_otd = min((context.financials.clean_otd_cents for context in contexts), default=None)
    explanation = [
        (
            f"Based on {values.sample_size} live quote(s), the current clean OTD floor is "
            f"${cents_to_float(values.best_clean_otd_cents):,.2f}."
        ),
        (
            f"The target range is anchored between ${cents_to_float(values.target_low_otd_cents):,.2f} "
            f"and ${cents_to_float(values.target_high_otd_cents):,.2f}."
        ),
        (
            f"Treat ${cents_to_float(values.walk_away_threshold_cents):,.2f} as the walk-away ceiling and "
            f"counter next at ${cents_to_float(values.recommended_next_counter_cents):,.2f}."
        ),
    ]
    return {
        "vehicle_request_id": vehicle_request.id,
        "benchmark_snapshot": serialize_benchmark_snapshot(snapshot),
        "target_otd_low": cents_to_float(values.target_low_otd_cents),
        "target_otd_high": cents_to_float(values.target_high_otd_cents),
        "strong_deal_threshold": cents_to_float(values.strong_deal_threshold_cents),
        "walk_away_threshold": cents_to_float(values.walk_away_threshold_cents),
        "recommended_next_counter": cents_to_float(values.recommended_next_counter_cents),
        "current_best_clean_otd": cents_to_float(best_clean_otd) if best_clean_otd is not None else None,
        "explanation": explanation,
    }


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


async def latest_thread_reference(db: AsyncSession, conversation_id: int) -> str | None:
    message_result = await db.execute(
        select(Message)
        .where(
            Message.conversation_id == conversation_id,
            Message.external_message_id.is_not(None),
        )
        .order_by(Message.id.desc())
        .limit(1)
    )
    latest_message = message_result.scalar_one_or_none()
    return latest_message.external_message_id if latest_message is not None else None


async def find_gate_override(
    db: AsyncSession,
    *,
    buyer_id: int,
    message_id: int,
    gate_type: GateType,
) -> ApprovalGate | None:
    gate_result = await db.execute(
        select(ApprovalGate)
        .where(
            ApprovalGate.buyer_id == buyer_id,
            ApprovalGate.message_id == message_id,
            ApprovalGate.gate_type == gate_type,
            ApprovalGate.status == GateStatus.APPROVED,
        )
        .order_by(ApprovalGate.id.desc())
        .limit(1)
    )
    return gate_result.scalar_one_or_none()


async def create_or_update_approval_gate(
    db: AsyncSession,
    *,
    buyer_id: int,
    conversation_id: int,
    message_id: int | None,
    gate_type: GateType,
    summary: str,
    metadata: dict[str, Any],
) -> ApprovalGate:
    existing_result = await db.execute(
        select(ApprovalGate)
        .where(
            ApprovalGate.buyer_id == buyer_id,
            ApprovalGate.message_id == message_id,
            ApprovalGate.gate_type == gate_type,
            ApprovalGate.status == GateStatus.PENDING,
        )
        .order_by(ApprovalGate.id.desc())
        .limit(1)
    )
    existing_gate = existing_result.scalar_one_or_none()
    if existing_gate is not None:
        existing_gate.summary = summary
        existing_gate.metadata_json = metadata
        return existing_gate

    gate = ApprovalGate(
        buyer_id=buyer_id,
        conversation_id=conversation_id,
        message_id=message_id,
        gate_type=gate_type,
        summary=summary,
        metadata_json=metadata,
        status=GateStatus.PENDING,
    )
    db.add(gate)
    await db.flush()
    return gate


async def send_message_via_policy(
    db: AsyncSession,
    request: Request,
    *,
    message: Message,
    conversation: Conversation,
    dealer: Dealer,
) -> dict[str, Any]:
    policy_decision = await policy_service.evaluate_outbound_message(
        subject=message.subject,
        body=message.body_text,
    )
    audit_event = await record_request_audit_event(
        db,
        request,
        event_type="policy.checked",
        entity_type="message",
        entity_id=str(message.id),
        payload={
            "conversation_id": conversation.id,
            "allowed": policy_decision.allowed,
            "gate_required": policy_decision.gate_required,
            "matched_terms": policy_decision.matched_terms,
            "severity": policy_decision.severity,
        },
    )
    message.policy_decision_id = str(audit_event.id)

    if not policy_decision.allowed:
        gate_type = GateType(policy_decision.gate_required)
        gate_override = await find_gate_override(
            db,
            buyer_id=conversation.buyer_id,
            message_id=message.id,
            gate_type=gate_type,
        )
        if gate_override is None:
            gate = await create_or_update_approval_gate(
                db,
                buyer_id=conversation.buyer_id,
                conversation_id=conversation.id,
                message_id=message.id,
                gate_type=gate_type,
                summary=policy_decision.reason or f"Approval required for {gate_type.value}",
                metadata={
                    "matched_terms": policy_decision.matched_terms,
                    "message_subject": message.subject,
                    "dealer_email": dealer.contact_email,
                },
            )
            message.policy_status = "blocked"
            await record_request_audit_event(
                db,
                request,
                event_type="approval_gate.created",
                entity_type="approval_gate",
                entity_id=str(gate.id),
                payload={
                    "conversation_id": conversation.id,
                    "message_id": message.id,
                    "gate_type": gate.gate_type.value,
                },
            )
            await db.commit()
            raise HTTPException(
                status_code=403,
                detail={
                    "message": policy_decision.reason,
                    "gate_required": gate_type.value,
                    "gate_id": gate.id,
                },
            )

    provider_message_id = await email_adapter.send_outbound(
        to_address=dealer.contact_email,
        subject=message.subject or conversation.subject_line or "OTDZEN request",
        body=message.body_text or "",
        conversation_id=conversation.id,
        in_reply_to=await latest_thread_reference(db, conversation.id),
    )
    now = datetime.utcnow()
    message.sent_at = now
    message.external_message_id = provider_message_id
    message.to_address = dealer.contact_email
    message.from_address = email_adapter.from_email or None
    message.raw_payload = {
        "provider": email_adapter.provider,
        "provider_message_id": provider_message_id,
        "to_address": dealer.contact_email,
    }
    message.policy_status = "allowed"
    conversation.state = ConversationState.AWAITING_DEALER
    conversation.last_message_at = now
    await record_request_audit_event(
        db,
        request,
        event_type="message.sent",
        entity_type="message",
        entity_id=str(message.id),
        payload={
            "conversation_id": message.conversation_id,
            "subject": message.subject,
            "provider": email_adapter.provider,
            "to_address": dealer.contact_email,
            "provider_message_id": provider_message_id,
        },
    )
    await db.commit()
    return {
        "status": "success",
        "sent_at": now.isoformat(),
        "provider_message_id": provider_message_id,
        "provider": email_adapter.provider,
    }


async def auto_send_bootstrapped_messages(
    db: AsyncSession,
    request: Request,
    *,
    request_id: int,
) -> int:
    if not email_adapter.is_configured():
        return 0

    message_result = await db.execute(
        select(Message)
        .join(Conversation, Conversation.id == Message.conversation_id)
        .where(
            Conversation.vehicle_request_id == request_id,
            Message.direction == MessageDirection.OUTBOUND,
            Message.sent_at.is_(None),
        )
        .order_by(Message.id.asc())
    )
    sent_count = 0
    for message in message_result.scalars().all():
        conversation = await db.get(Conversation, message.conversation_id)
        if conversation is None:
            continue
        dealer = await db.get(Dealer, conversation.dealer_id)
        if dealer is None or not dealer.contact_email:
            continue
        send_result = await send_message_via_policy(db, request, message=message, conversation=conversation, dealer=dealer)
        await record_request_audit_event(
            db,
            request,
            event_type="dealer_outreach.auto_sent",
            entity_type="vehicle_request",
            entity_id=str(request_id),
            payload={
                "conversation_id": conversation.id,
                "dealer_id": dealer.id,
                "dealer_name": dealer.rooftop_name,
                "to_address": dealer.contact_email,
                "sent_at": send_result["sent_at"],
            },
        )
        await db.commit()
        sent_count += 1
    return sent_count


@app.get("/health")
async def health_check() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/api/vehicle-catalog/years")
async def get_vehicle_catalog_years(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> VehicleCatalogOptionsOut:
    await require_buyer(request, db)
    return await vehicle_catalog_service.list_years()


@app.get("/api/vehicle-catalog/makes")
async def get_vehicle_catalog_makes(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> VehicleCatalogOptionsOut:
    await require_buyer(request, db)
    return await vehicle_catalog_service.list_makes()


@app.get("/api/vehicle-catalog/models")
async def get_vehicle_catalog_models(
    request: Request,
    make: str = Query(..., min_length=1, max_length=80),
    year: str = Query(..., min_length=4, max_length=9),
    db: AsyncSession = Depends(get_db),
) -> VehicleCatalogOptionsOut:
    await require_buyer(request, db)
    return await vehicle_catalog_service.list_models(make=make, year=year)


@app.get("/api/vehicle-catalog/trims")
async def get_vehicle_catalog_trims(
    request: Request,
    make: str = Query(..., min_length=1, max_length=80),
    model: str = Query(..., min_length=1, max_length=120),
    year: str = Query(..., min_length=4, max_length=9),
    db: AsyncSession = Depends(get_db),
) -> VehicleCatalogOptionsOut:
    await require_buyer(request, db)
    return await vehicle_catalog_service.list_trims(make=make, model=model, year=year)


@app.get("/api/vehicle-catalog/pricing-guidance")
async def get_vehicle_pricing_guidance(
    request: Request,
    purchase_state: str = Query(..., min_length=2, max_length=2),
    make: str = Query(..., min_length=1, max_length=80),
    model: str = Query(..., min_length=1, max_length=120),
    trim: str = Query(..., min_length=1, max_length=120),
    year: str = Query(..., min_length=4, max_length=9),
    radius_miles: int = Query(100, ge=25, le=1000),
    finance_mode: FinanceMode = Query(FinanceMode.CASH),
    db: AsyncSession = Depends(get_db),
) -> VehiclePricingGuidanceOut:
    await require_buyer(request, db)
    return await intake_pricing_guidance_service.get_guidance(
        purchase_state=purchase_state,
        year=year,
        make=make,
        model=model,
        trim=trim,
        radius_miles=radius_miles,
        finance_mode=finance_mode,
    )


@app.post("/api/auth/register")
async def register_buyer(
    req: BuyerRegisterRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    try:
        buyer = await create_buyer_account(
            db,
            email=req.email,
            legal_name=req.legal_name,
            password=req.password,
            home_state=req.home_state,
            phone=req.phone,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    await record_request_audit_event(
        db,
        request,
        event_type="buyer.registered",
        entity_type="buyer",
        entity_id=str(buyer.id),
        payload={"email": buyer.email, "home_state": buyer.home_state},
    )
    await db.commit()
    await db.refresh(buyer)
    return serialize_buyer(buyer)


@app.post("/api/auth/login")
async def login_buyer(
    req: BuyerLoginRequest,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    buyer = await authenticate_buyer(db, req.email, req.password)
    if buyer is None:
        raise HTTPException(status_code=401, detail="Invalid credentials")

    await record_audit_event(
        db,
        actor_type="buyer",
        actor_id=str(buyer.id),
        event_type="buyer.login",
        entity_type="buyer",
        entity_id=str(buyer.id),
        payload={"actor_name": buyer.legal_name, "actor_email": buyer.email},
    )
    await db.commit()
    return serialize_buyer(buyer)


@app.post("/api/auth/reset-password")
async def reset_buyer_password_route(
    req: BuyerPasswordResetRequest,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    buyer = await reset_buyer_password(
        db,
        email=req.email,
        legal_name=req.legal_name,
        home_state=req.home_state,
        password=req.password,
        phone=req.phone,
    )
    if buyer is None:
        raise HTTPException(status_code=401, detail="Could not verify buyer account")

    await record_audit_event(
        db,
        actor_type="buyer",
        actor_id=str(buyer.id),
        event_type="buyer.password_reset",
        entity_type="buyer",
        entity_id=str(buyer.id),
        payload={"actor_name": buyer.legal_name, "actor_email": buyer.email},
    )
    await db.commit()
    await db.refresh(buyer)
    return serialize_buyer(buyer)


@app.get("/api/auth/me")
async def get_buyer_me(request: Request, db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    buyer = await require_buyer(request, db)
    return serialize_buyer(buyer)


@app.get("/api/dashboard/stats")
async def get_dashboard_stats(request: Request, db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    buyer = await current_buyer(request, db)

    request_query = select(func.count(VehicleRequest.id))
    approvals_query = select(func.count(ApprovalGate.id)).where(ApprovalGate.status == GateStatus.PENDING)
    quotes_query = select(func.count(Quote.id))
    if buyer is not None:
        request_query = request_query.where(VehicleRequest.buyer_id == buyer.id)
        approvals_query = approvals_query.where(ApprovalGate.buyer_id == buyer.id)
        conversation_ids = (
            select(Conversation.id)
            .join(VehicleRequest, VehicleRequest.id == Conversation.vehicle_request_id)
            .where(VehicleRequest.buyer_id == buyer.id)
        )
        quotes_query = quotes_query.where(Quote.conversation_id.in_(conversation_ids))

    active_requests = int((await db.execute(request_query)).scalar_one() or 0)
    pending_approvals = int((await db.execute(approvals_query)).scalar_one() or 0)
    quotes_received = int((await db.execute(quotes_query)).scalar_one() or 0)

    latest_audit_query = select(AuditEvent).order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc()).limit(1)
    if buyer is not None:
        latest_audit_query = latest_audit_query.where(
            (AuditEvent.actor_id == str(buyer.id)) | (AuditEvent.entity_id == str(buyer.id))
        )
    latest_audit = (await db.execute(latest_audit_query)).scalar_one_or_none()
    last_activity = latest_audit.created_at.isoformat() if latest_audit and latest_audit.created_at else "No activity yet"

    return {
        "active_requests": active_requests,
        "pending_approvals": pending_approvals,
        "quotes_received": quotes_received,
        "last_activity": last_activity,
    }


@app.get("/api/vehicle-requests")
async def list_vehicle_requests(request: Request, db: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    buyer = await current_buyer(request, db)
    request_query = select(VehicleRequest).order_by(VehicleRequest.updated_at.desc(), VehicleRequest.id.desc())
    if buyer is not None:
        request_query = request_query.where(VehicleRequest.buyer_id == buyer.id)
    result = await db.execute(request_query)
    requests = result.scalars().all()
    return [await serialize_vehicle_request_summary(db, vehicle_request) for vehicle_request in requests]


@app.post("/api/vehicle-requests")
async def create_vehicle_request(
    req: VehicleRequestCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    buyer = await current_buyer(request, db)
    buyer_id = buyer.id if buyer is not None else req.buyer_id
    if buyer_id is None:
        raise HTTPException(status_code=401, detail="Buyer authentication required")

    buyer_record = await db.get(Buyer, buyer_id)
    if buyer_record is None:
        fallback_purchase_state = normalize_us_state_code(req.purchase_state) or "TX"
        buyer_record = Buyer(
            id=buyer_id,
            email=f"buyer{buyer_id}@mock.com",
            legal_name=request.headers.get(BUYER_NAME_HEADER, "Deal Rescue Buyer") or "Deal Rescue Buyer",
            home_state=fallback_purchase_state,
            active=True,
        )
        db.add(buyer_record)
        await db.flush()

    purchase_state = normalize_us_state_code(req.purchase_state) or normalize_us_state_code(buyer_record.home_state)
    if purchase_state is None:
        raise HTTPException(status_code=400, detail="Purchase state is required to source nearby dealers")

    if not await vehicle_catalog_service.is_supported_model(
        make=req.make,
        model=req.model,
        year=req.year_range,
    ):
        raise HTTPException(
            status_code=400,
            detail="Selected model is not a current supported offering for this make and model year",
        )

    db_request = VehicleRequest(
        **req.model_dump(exclude={"buyer_id", "purchase_state"}),
        buyer_id=buyer_record.id,
        purchase_state=purchase_state,
        status=RequestStatus.SOURCING,
    )
    db.add(db_request)
    await db.flush()

    bootstrapped_count = await source_dealers_for_request(db_request, db)
    await record_request_audit_event(
        db,
        request,
        event_type="vehicle_request.created",
        entity_type="vehicle_request",
        entity_id=str(db_request.id),
        payload={
            "buyer_id": db_request.buyer_id,
            "purchase_state": db_request.purchase_state,
            "make": db_request.make,
            "model": db_request.model,
            "trim": db_request.trim,
            "target_otd": db_request.target_otd,
        },
    )
    await db.commit()
    await db.refresh(db_request)

    sent_count = 0
    try:
        sent_count = await auto_send_bootstrapped_messages(db, request, request_id=db_request.id)
    except RuntimeError:
        sent_count = 0

    serialized_request = await serialize_vehicle_request_summary(db, db_request)
    serialized_request["dealers_contacted"] = bootstrapped_count
    serialized_request["auto_sent_threads"] = sent_count
    return serialized_request


@app.get("/api/vehicle-requests/{request_id}")
async def get_vehicle_request(
    request_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    vehicle_request = await ensure_request_access(db, request, request_id)
    return await serialize_vehicle_request_summary(db, vehicle_request)


@app.get("/api/vehicle-requests/{request_id}/coverage")
async def get_request_coverage(
    request_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> RequestCoverageOut:
    vehicle_request = await ensure_request_access(db, request, request_id)
    payload = await build_request_coverage_payload(db, vehicle_request)
    return RequestCoverageOut.model_validate(payload)


@app.get("/api/vehicle-requests/{request_id}/conversations")
async def get_conversations(
    request_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    await ensure_request_access(db, request, request_id)
    conversation_result = await db.execute(
        select(Conversation).where(Conversation.vehicle_request_id == request_id).order_by(Conversation.id.asc())
    )
    conversations = conversation_result.scalars().all()
    output: list[dict[str, Any]] = []

    for conversation in conversations:
        dealer = await db.get(Dealer, conversation.dealer_id) if conversation.dealer_id else None
        message_result = await db.execute(
            select(Message).where(Message.conversation_id == conversation.id).order_by(Message.id.asc())
        )
        quote_result = await db.execute(
            select(Quote).where(Quote.conversation_id == conversation.id).order_by(Quote.id.desc())
        )
        output.append(
            {
                "id": conversation.id,
                "state": conversation.state.value if hasattr(conversation.state, "value") else str(conversation.state),
                "channel": conversation.channel.value if hasattr(conversation.channel, "value") else str(conversation.channel),
                "subject_line": conversation.subject_line,
                "dealer": serialize_dealer(dealer) if dealer else None,
                "messages": [serialize_message(message) for message in message_result.scalars().all()],
                "quotes": [await serialize_quote(db, quote) for quote in quote_result.scalars().all()],
            }
        )

    return output


@app.get("/api/vehicle-requests/{request_id}/artifacts")
async def list_request_artifacts(
    request_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    await ensure_request_access(db, request, request_id)
    artifact_result = await db.execute(
        select(Artifact).where(Artifact.vehicle_request_id == request_id).order_by(Artifact.created_at.desc())
    )
    return [await serialize_artifact(db, artifact) for artifact in artifact_result.scalars().all()]


@app.get("/api/vehicle-requests/{request_id}/compare-table")
async def get_request_compare_table(
    request_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    vehicle_request = await ensure_request_access(db, request, request_id)
    return await build_compare_rows(db, vehicle_request)


@app.get("/api/vehicle-requests/{request_id}/strategy")
async def get_request_strategy(
    request_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    vehicle_request = await ensure_request_access(db, request, request_id)
    strategy = await build_strategy_payload(db, vehicle_request)
    await record_request_audit_event(
        db,
        request,
        event_type="benchmark_snapshot.generated",
        entity_type="vehicle_request",
        entity_id=str(vehicle_request.id),
        payload={"sample_size": strategy["benchmark_snapshot"]["sample_size"]},
    )
    await db.commit()
    return strategy


@app.get("/api/vehicle-requests/{request_id}/activity")
async def get_request_activity(
    request_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    await ensure_request_access(db, request, request_id)
    event_result = await db.execute(
        select(AuditEvent)
        .where(
            (AuditEvent.entity_type == "vehicle_request") & (AuditEvent.entity_id == str(request_id))
        )
        .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
    )
    return [serialize_audit_event(event) for event in event_result.scalars().all()]


@app.get("/api/dealers")
async def list_dealers(db: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    dealer_result = await db.execute(
        select(Dealer).order_by(Dealer.active.desc(), Dealer.response_score.desc(), Dealer.id.asc())
    )
    return [serialize_dealer(dealer) for dealer in dealer_result.scalars().all()]


@app.post("/api/dealers")
async def create_dealer(
    req: CreateDealerRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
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
) -> dict[str, Any]:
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
async def get_compare_board(request: Request, db: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    buyer = await current_buyer(request, db)
    request_query = select(VehicleRequest).order_by(VehicleRequest.updated_at.desc(), VehicleRequest.id.desc())
    if buyer is not None:
        request_query = request_query.where(VehicleRequest.buyer_id == buyer.id)

    request_result = await db.execute(request_query)
    rows: list[dict[str, Any]] = []
    for vehicle_request in request_result.scalars().all():
        rows.extend(await build_compare_rows(db, vehicle_request))
    rows.sort(key=lambda row: row["clean_otd"] or float("inf"))
    if rows:
        best_clean = rows[0]["clean_otd"]
        for row in rows:
            row["delta_to_best"] = round(row["clean_otd"] - best_clean, 2)
    return rows


@app.post("/api/uploads")
async def upload_artifact(
    request: Request,
    file: UploadFile = File(...),
    vehicle_request_id: int | None = Form(default=None),
    conversation_id: int | None = Form(default=None),
    parse_quote: bool = Form(default=True),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    file_bytes = await file.read()
    if not file_bytes:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")
    if len(file_bytes) > artifact_size_limit_bytes():
        raise HTTPException(status_code=413, detail="Artifact exceeds configured size limit")

    conversation: Conversation | None = None
    if conversation_id is not None:
        conversation = await db.get(Conversation, conversation_id)
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        if vehicle_request_id is not None and conversation.vehicle_request_id != vehicle_request_id:
            raise HTTPException(status_code=400, detail="Conversation does not belong to the supplied request")
        vehicle_request_id = conversation.vehicle_request_id

    if vehicle_request_id is not None:
        await ensure_request_access(db, request, vehicle_request_id)

    prepared = prepare_artifact(
        filename=file.filename or "upload.bin",
        content_type=file.content_type,
        blob_bytes=file_bytes,
    )
    actor_email = request.headers.get(OPERATOR_EMAIL_HEADER, "").strip().lower() or request.headers.get(
        BUYER_EMAIL_HEADER,
        "",
    ).strip().lower() or None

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
    if created_quote is not None:
        await record_request_audit_event(
            db,
            request,
            event_type="quote.ingested",
            entity_type="quote",
            entity_id=str(created_quote.id),
            payload={
                "conversation_id": conversation.id if conversation else None,
                "dealer_id": conversation.dealer_id if conversation else None,
                "source_artifact_id": artifact.id,
                "out_the_door_total": created_quote.out_the_door_total,
                "clean_out_the_door_total": created_quote.clean_out_the_door_total,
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
async def parse_quote(req: ParseRequest) -> QuoteParseResult:
    return await parse_quote_text(req.raw_text)


@app.post("/api/operator-auth/login")
async def operator_login(req: BuyerLoginRequest, db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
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
        payload={"actor_name": operator.name, "actor_role": operator.role},
    )
    await db.commit()
    return {"id": operator.id, "email": operator.email, "name": operator.name, "role": operator.role}


@app.post("/api/operator-auth/logout")
async def operator_logout(req: OperatorLogoutRequest, db: AsyncSession = Depends(get_db)) -> dict[str, str]:
    normalized_email = normalize_operator_email(req.email)
    if not normalized_email:
        raise HTTPException(status_code=400, detail="Email is required")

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
async def list_operator_users(request: Request, db: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    require_admin_operator(request)
    result = await db.execute(select(OperatorUser).order_by(OperatorUser.created_at.asc(), OperatorUser.id.asc()))
    return [serialize_operator_user(operator) for operator in result.scalars().all()]


@app.post("/api/operator-users")
async def create_operator_user(
    req: CreateOperatorUserRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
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
        payload={"email": operator.email, "name": operator.name, "role": operator.role, "active": operator.active},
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
) -> dict[str, Any]:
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
        payload={"email": operator.email, "active": operator.active},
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
) -> dict[str, Any]:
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
        payload={"email": operator.email},
    )
    await db.commit()
    await db.refresh(operator)
    return serialize_operator_user(operator)


@app.get("/api/audit-events")
async def get_audit_events(
    request: Request,
    limit: int = Query(default=50, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    buyer = await current_buyer(request, db)
    query = select(AuditEvent).order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc()).limit(limit)
    if buyer is not None:
        query = query.where(
            (AuditEvent.actor_id == str(buyer.id)) | (AuditEvent.entity_id == str(buyer.id))
        )
    result = await db.execute(query)
    return [serialize_audit_event(event) for event in result.scalars().all()]


@app.post("/api/webhooks/inbound-email")
async def process_inbound_email(
    payload: dict[str, Any],
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    conversation = await match_conversation_for_inbound(db, payload)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")

    headers = extract_thread_headers(payload)
    external_message_id = headers["message_id"]
    if external_message_id:
        duplicate_result = await db.execute(
            select(Message).where(Message.external_message_id == external_message_id).limit(1)
        )
        if duplicate_result.scalar_one_or_none() is not None:
            return {"status": "duplicate"}

    message = Message(
        conversation_id=conversation.id,
        direction=MessageDirection.INBOUND,
        channel=ConversationChannel.EMAIL,
        subject=headers["subject"] or "Dealer reply",
        body_text=payload.get("text", "") or "",
        from_address=headers["from"],
        to_address=headers["to"],
        external_message_id=external_message_id,
        in_reply_to=headers["in_reply_to"],
        thread_id=headers["references"] or external_message_id,
        raw_payload=payload,
        received_at=datetime.utcnow(),
        policy_status="ingested",
    )
    db.add(message)
    await db.flush()

    conversation.last_message_at = message.received_at
    conversation.state = ConversationState.AWAITING_PARSE
    await record_request_audit_event(
        db,
        request,
        event_type="message.ingested",
        entity_type="message",
        entity_id=str(message.id),
        payload={
            "conversation_id": conversation.id,
            "from_address": message.from_address,
            "external_message_id": message.external_message_id,
        },
    )

    created_quote = await parse_and_persist_quote(
        db,
        conversation=conversation,
        raw_text=message.body_text or "",
        source_message_id=message.id,
    )
    if created_quote is not None:
        await record_request_audit_event(
            db,
            request,
            event_type="quote.ingested",
            entity_type="quote",
            entity_id=str(created_quote.id),
            payload={
                "conversation_id": conversation.id,
                "dealer_id": conversation.dealer_id,
                "source_message_id": message.id,
                "out_the_door_total": created_quote.out_the_door_total,
                "clean_out_the_door_total": created_quote.clean_out_the_door_total,
                "parse_confidence": created_quote.parse_confidence,
            },
        )
        conversation.state = ConversationState.AWAITING_BUYER

    await db.commit()

    if created_quote is not None:
        vehicle_request = await db.get(VehicleRequest, conversation.vehicle_request_id)
        if vehicle_request is not None:
            await evaluate_quote_and_draft_counter(created_quote, vehicle_request, conversation, db)

    return {"status": "processed"}


@app.get("/api/approvals")
async def get_approvals(request: Request, db: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    buyer = await current_buyer(request, db)
    query = (
        select(ApprovalGate)
        .where(ApprovalGate.status == GateStatus.PENDING)
        .order_by(ApprovalGate.created_at.desc(), ApprovalGate.id.desc())
    )
    if buyer is not None:
        query = query.where(ApprovalGate.buyer_id == buyer.id)
    result = await db.execute(query)
    return [serialize_model(gate) for gate in result.scalars().all()]


@app.post("/api/approvals/{gate_id}/resolve")
async def resolve_gate(
    gate_id: int,
    req: ResolveGateRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    gate = await db.get(ApprovalGate, gate_id)
    if gate is None:
        raise HTTPException(status_code=404, detail="Gate not found")

    buyer = await current_buyer(request, db)
    if buyer is not None and gate.buyer_id != buyer.id:
        raise HTTPException(status_code=404, detail="Gate not found")

    gate.status = GateStatus.APPROVED if req.action == "approve" else GateStatus.REJECTED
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
            "message_id": gate.message_id,
        },
    )
    await db.commit()
    return {"status": "success", "gate_id": gate.id, "new_status": gate.status.value}


@app.post("/api/messages/{message_id}/send")
async def send_draft_message(
    message_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    message = await db.get(Message, message_id)
    if message is None:
        raise HTTPException(status_code=404, detail="Message not found")
    if message.sent_at:
        raise HTTPException(status_code=400, detail="Message already sent")

    conversation = await db.get(Conversation, message.conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")

    vehicle_request = await ensure_request_access(db, request, conversation.vehicle_request_id)
    dealer = await db.get(Dealer, conversation.dealer_id)
    if dealer is None or not dealer.contact_email:
        raise HTTPException(status_code=400, detail="Dealer contact email is not configured")
    if message.direction != MessageDirection.OUTBOUND:
        raise HTTPException(status_code=400, detail="Only outbound drafts can be sent")

    try:
        response = await send_message_via_policy(db, request, message=message, conversation=conversation, dealer=dealer)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Failed to send email") from exc

    vehicle_request.status = RequestStatus.AWAITING_RESPONSE
    await db.commit()
    return response


@app.post("/api/approvals/{conversation_id}/action")
async def execute_gated_action(
    conversation_id: int,
    action: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    conversation = await db.get(Conversation, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")

    await ensure_request_access(db, request, conversation.vehicle_request_id)
    policy_request = PolicyEvalRequest(actor="buyer", action_type=action, target_id=str(conversation_id), payload={})
    policy_result = await policy_service.evaluate_action(policy_request)
    if not policy_result.allowed:
        gate = await create_or_update_approval_gate(
            db,
            buyer_id=conversation.buyer_id,
            conversation_id=conversation_id,
            message_id=None,
            gate_type=GateType(policy_result.gate_required),
            summary=f"Action blocked: {action}. Buyer approval required.",
            metadata={"matched_terms": policy_result.matched_terms},
        )
        await record_request_audit_event(
            db,
            request,
            event_type="approval_gate.created",
            entity_type="approval_gate",
            entity_id=str(gate.id),
            payload={"conversation_id": conversation_id, "gate_type": gate.gate_type.value},
        )
        await db.commit()
        raise HTTPException(status_code=403, detail={"message": policy_result.reason, "gate_required": policy_result.gate_required})

    return {"status": "success", "action": action, "conversation": conversation_id, "message": "Policy passed."}


@app.post("/api/conversations/bootstrap")
async def start_conversation(
    request_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    vehicle_request = await ensure_request_access(db, request, request_id)
    bootstrapped_count = await source_dealers_for_request(vehicle_request, db)
    await record_request_audit_event(
        db,
        request,
        event_type="conversations.bootstrapped",
        entity_type="vehicle_request",
        entity_id=str(vehicle_request.id),
        payload={"bootstrapped_count": bootstrapped_count},
    )
    await db.commit()
    return {
        "status": vehicle_request.status.value if hasattr(vehicle_request.status, "value") else str(vehicle_request.status),
        "bootstrapped_count": bootstrapped_count,
    }
