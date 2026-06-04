from __future__ import annotations

from collections.abc import Awaitable, Callable

from fastapi import APIRouter, Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from packages.db.database import get_db
from packages.db.models import Buyer
from packages.schemas.core import (
    CounterRecommendationDTO,
    DealerMessageDraftDTO,
    QuoteExplanationDTO,
    ZenGuideCounterRecommendationRequest,
    ZenGuideDealerMessageDraftRequest,
    ZenGuideExplainQuoteRequest,
    ZenGuideMessageCreateRequest,
    ZenGuideMessageResponse,
    ZenGuidePolicyCheckRequest,
    ZenGuidePolicyDecisionDTO,
    ZenGuideSessionCreateRequest,
    ZenGuideSessionOut,
)
from services.zenguide.service import ZenGuideService


RequireBuyer = Callable[[Request, AsyncSession], Awaitable[Buyer]]


def build_zenguide_router(require_buyer: RequireBuyer) -> APIRouter:
    router = APIRouter(prefix="/api/zenguide", tags=["zenguide"])

    @router.post("/sessions", response_model=ZenGuideSessionOut)
    async def create_zenguide_session(
        payload: ZenGuideSessionCreateRequest,
        request: Request,
        db: AsyncSession = Depends(get_db),
    ) -> ZenGuideSessionOut:
        buyer = await require_buyer(request, db)
        return await ZenGuideService(db, buyer, request).create_or_get_session(payload)

    @router.get("/sessions/{session_id}", response_model=ZenGuideSessionOut)
    async def get_zenguide_session(
        session_id: int,
        request: Request,
        db: AsyncSession = Depends(get_db),
    ) -> ZenGuideSessionOut:
        buyer = await require_buyer(request, db)
        return await ZenGuideService(db, buyer, request).get_session(session_id)

    @router.post("/sessions/{session_id}/messages", response_model=ZenGuideMessageResponse)
    async def post_zenguide_message(
        session_id: int,
        payload: ZenGuideMessageCreateRequest,
        request: Request,
        db: AsyncSession = Depends(get_db),
    ) -> ZenGuideMessageResponse:
        buyer = await require_buyer(request, db)
        return await ZenGuideService(db, buyer, request).post_message(session_id, payload)

    @router.post("/actions/draft-dealer-message", response_model=DealerMessageDraftDTO)
    async def draft_zenguide_dealer_message(
        payload: ZenGuideDealerMessageDraftRequest,
        request: Request,
        db: AsyncSession = Depends(get_db),
    ) -> DealerMessageDraftDTO:
        buyer = await require_buyer(request, db)
        return await ZenGuideService(db, buyer, request).draft_dealer_message(payload)

    @router.post("/actions/explain-quote", response_model=QuoteExplanationDTO)
    async def explain_zenguide_quote(
        payload: ZenGuideExplainQuoteRequest,
        request: Request,
        db: AsyncSession = Depends(get_db),
    ) -> QuoteExplanationDTO:
        buyer = await require_buyer(request, db)
        return await ZenGuideService(db, buyer, request).explain_quote(payload)

    @router.post("/actions/recommend-counter", response_model=CounterRecommendationDTO)
    async def recommend_zenguide_counter(
        payload: ZenGuideCounterRecommendationRequest,
        request: Request,
        db: AsyncSession = Depends(get_db),
    ) -> CounterRecommendationDTO:
        buyer = await require_buyer(request, db)
        return await ZenGuideService(db, buyer, request).recommend_counter(payload)

    @router.post("/actions/check-policy", response_model=ZenGuidePolicyDecisionDTO)
    async def check_zenguide_policy(
        payload: ZenGuidePolicyCheckRequest,
        request: Request,
        db: AsyncSession = Depends(get_db),
    ) -> ZenGuidePolicyDecisionDTO:
        buyer = await require_buyer(request, db)
        return await ZenGuideService(db, buyer, request).check_policy(payload)

    return router
