from __future__ import annotations

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from packages.db.models import Buyer, Dealer, DealerContactPoint, VehicleRequest
from packages.schemas.core import ContactDiscoveryRunRequest
from services.api.main import bootstrap_email_from_contact_discovery, execute_contact_discovery_run


async def discover_dealer_contact_job(
    db: AsyncSession,
    *,
    buyer: Buyer,
    vehicle_request: VehicleRequest,
    dealer: Dealer,
    entry_url: str | None = None,
    force_refresh: bool = False,
    auto_send_email: bool = True,
    request: Request | None = None,
) -> dict:
    return await execute_contact_discovery_run(
        db,
        request=request,
        buyer=buyer,
        vehicle_request=vehicle_request,
        dealer=dealer,
        run_request=ContactDiscoveryRunRequest(
            buyer_id=buyer.id,
            vehicle_request_id=vehicle_request.id,
            entry_url=entry_url,
            force_refresh=force_refresh,
            auto_send_email=auto_send_email,
        ),
    )


async def bootstrap_email_from_discovered_contact_job(
    db: AsyncSession,
    *,
    vehicle_request: VehicleRequest,
    dealer: Dealer,
    contact_point: DealerContactPoint,
    request: Request | None = None,
) -> dict:
    conversation, draft, auto_sent, send_error, _created_draft = await bootstrap_email_from_contact_discovery(
        db,
        request=request,
        vehicle_request=vehicle_request,
        dealer=dealer,
        contact_point=contact_point,
        auto_send_email=True,
    )
    return {
        "conversation_id": conversation.id,
        "draft_message_id": draft.id,
        "auto_sent": auto_sent,
        "send_error": send_error,
    }
