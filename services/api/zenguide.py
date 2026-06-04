from __future__ import annotations

from collections.abc import Awaitable, Callable

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.ext.asyncio import AsyncSession

from packages.db.database import get_db
from packages.db.models import Buyer
from packages.schemas.core import (
    ApprovalExplanationDTO,
    CounterRecommendationDTO,
    DealerMessageDraftDTO,
    FeeTranslationDTO,
    OfferComparisonDTO,
    QuoteExplanationDTO,
    ZenGuideApprovalExplanationRequest,
    ZenGuideCompareOffersRequest,
    ZenGuideContextOut,
    ZenGuideContextRequest,
    ZenGuideCounterRecommendationRequest,
    ZenGuideDealerMessageDraftRequest,
    ZenGuideExplainQuoteRequest,
    ZenGuideMessageCreateRequest,
    ZenGuideMessageResponse,
    ZenGuidePolicyCheckRequest,
    ZenGuidePolicyDecisionDTO,
    ZenGuideRecommendationStatusOut,
    ZenGuideSessionCreateRequest,
    ZenGuideSessionOut,
    ZenGuideTranslateFeesRequest,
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

    @router.get("/context", response_model=ZenGuideContextOut)
    async def get_zenguide_context(
        request: Request,
        context_type: str = Query(..., min_length=1, max_length=80),
        context_id: str | None = Query(default=None, max_length=120),
        db: AsyncSession = Depends(get_db),
    ) -> ZenGuideContextOut:
        buyer = await require_buyer(request, db)
        return await ZenGuideService(db, buyer, request).get_context(
            ZenGuideContextRequest(context_type=context_type, context_id=context_id)
        )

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

    @router.post("/actions/translate-fees", response_model=FeeTranslationDTO)
    async def translate_zenguide_fees(
        payload: ZenGuideTranslateFeesRequest,
        request: Request,
        db: AsyncSession = Depends(get_db),
    ) -> FeeTranslationDTO:
        buyer = await require_buyer(request, db)
        return await ZenGuideService(db, buyer, request).translate_fees(payload)

    @router.post("/actions/compare-offers", response_model=OfferComparisonDTO)
    async def compare_zenguide_offers(
        payload: ZenGuideCompareOffersRequest,
        request: Request,
        db: AsyncSession = Depends(get_db),
    ) -> OfferComparisonDTO:
        buyer = await require_buyer(request, db)
        return await ZenGuideService(db, buyer, request).compare_offers(payload)

    @router.post("/actions/recommend-counter", response_model=CounterRecommendationDTO)
    async def recommend_zenguide_counter(
        payload: ZenGuideCounterRecommendationRequest,
        request: Request,
        db: AsyncSession = Depends(get_db),
    ) -> CounterRecommendationDTO:
        buyer = await require_buyer(request, db)
        return await ZenGuideService(db, buyer, request).recommend_counter(payload)

    @router.post("/actions/explain-approval", response_model=ApprovalExplanationDTO)
    async def explain_zenguide_approval(
        payload: ZenGuideApprovalExplanationRequest,
        request: Request,
        db: AsyncSession = Depends(get_db),
    ) -> ApprovalExplanationDTO:
        buyer = await require_buyer(request, db)
        return await ZenGuideService(db, buyer, request).explain_approval(payload)

    @router.post("/actions/check-policy", response_model=ZenGuidePolicyDecisionDTO)
    async def check_zenguide_policy(
        payload: ZenGuidePolicyCheckRequest,
        request: Request,
        db: AsyncSession = Depends(get_db),
    ) -> ZenGuidePolicyDecisionDTO:
        buyer = await require_buyer(request, db)
        return await ZenGuideService(db, buyer, request).check_policy(payload)

    @router.post("/recommendations/{recommendation_id}/accept", response_model=ZenGuideRecommendationStatusOut)
    async def accept_zenguide_recommendation(
        recommendation_id: int,
        request: Request,
        db: AsyncSession = Depends(get_db),
    ) -> ZenGuideRecommendationStatusOut:
        buyer = await require_buyer(request, db)
        return await ZenGuideService(db, buyer, request).update_recommendation_status(recommendation_id, "accepted")

    @router.post("/recommendations/{recommendation_id}/dismiss", response_model=ZenGuideRecommendationStatusOut)
    async def dismiss_zenguide_recommendation(
        recommendation_id: int,
        request: Request,
        db: AsyncSession = Depends(get_db),
    ) -> ZenGuideRecommendationStatusOut:
        buyer = await require_buyer(request, db)
        return await ZenGuideService(db, buyer, request).update_recommendation_status(recommendation_id, "dismissed")

    return router
