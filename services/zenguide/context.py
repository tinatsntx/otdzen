from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.enums import GateStatus, QuoteStatus, RequestStatus
from packages.db.models import (
    ApprovalGate,
    Artifact,
    Buyer,
    ClosingAudit,
    ClosingDriftItem,
    Conversation,
    Dealer,
    FeeLine,
    Message,
    Quote,
    VehicleRequest,
)
from packages.schemas.core import SourceRecordRef


@dataclass(frozen=True)
class ZenGuideContext:
    context_type: str
    context_id: str | None
    summary: str
    snapshot: dict[str, Any]
    source_refs: list[SourceRecordRef]
    suggested_actions: list[str]


class ZenGuideContextBuilder:
    def __init__(self, db: AsyncSession, buyer: Buyer):
        self.db = db
        self.buyer = buyer

    async def build(self, context_type: str, context_id: str | None = None) -> ZenGuideContext:
        normalized = context_type.strip().lower()
        if normalized == "dashboard":
            return await self._dashboard()
        if normalized == "vehicle_request":
            return await self._vehicle_request(_required_int(context_id, "vehicle request"))
        if normalized == "upload":
            return await self._upload(context_id)
        if normalized == "quote":
            return await self._quote(_required_int(context_id, "quote"))
        if normalized == "leaderboard":
            return await self._leaderboard(_optional_int(context_id))
        if normalized == "conversation":
            return await self._conversation(_required_int(context_id, "conversation"))
        if normalized == "approval_gate":
            return await self._approval_gate(_required_int(context_id, "approval gate"))
        if normalized == "close_readiness":
            return await self._close_readiness(_optional_int(context_id))
        if normalized == "support":
            return await self._support(context_id)
        raise HTTPException(status_code=400, detail="Unsupported ZenGuide context type")

    async def latest_quote_for_context(self, context_type: str | None, context_id: str | None) -> Quote | None:
        normalized = (context_type or "").strip().lower()
        if normalized == "quote":
            return await self._get_owned_quote(_required_int(context_id, "quote"))
        if normalized in {"vehicle_request", "leaderboard"} and context_id:
            request = await self._get_owned_request(_required_int(context_id, "vehicle request"))
            return await self._latest_quote_for_request(request.id)
        if normalized == "conversation":
            conversation = await self._get_owned_conversation(_required_int(context_id, "conversation"))
            return await self._latest_quote_for_conversation(conversation.id)
        if normalized in {"upload", "close_readiness", "support"} and context_id and str(context_id).isdigit():
            return await self._latest_quote_for_request(int(context_id))
        return await self._latest_quote_for_buyer()

    async def _current_request(self) -> VehicleRequest | None:
        return (
            await self.db.execute(
                select(VehicleRequest)
                .where(
                    VehicleRequest.buyer_id == self.buyer.id,
                    VehicleRequest.status.notin_([RequestStatus.COMPLETED, RequestStatus.ABANDONED]),
                )
                .order_by(VehicleRequest.updated_at.desc().nullslast(), VehicleRequest.id.desc())
                .limit(1)
            )
        ).scalar_one_or_none()

    async def _dashboard(self) -> ZenGuideContext:
        request_rows = (
            await self.db.execute(
                select(VehicleRequest)
                .where(
                    VehicleRequest.buyer_id == self.buyer.id,
                    VehicleRequest.status.notin_([RequestStatus.COMPLETED, RequestStatus.ABANDONED]),
                )
                .order_by(VehicleRequest.updated_at.desc().nullslast(), VehicleRequest.id.desc())
                .limit(1)
            )
        ).scalars().all()
        current_request = request_rows[0] if request_rows else None
        pending_approvals = (
            await self.db.execute(
                select(ApprovalGate)
                .where(ApprovalGate.buyer_id == self.buyer.id, ApprovalGate.status == GateStatus.PENDING)
                .order_by(ApprovalGate.created_at.desc(), ApprovalGate.id.desc())
                .limit(5)
            )
        ).scalars().all()
        latest_quote = await self._latest_quote_for_buyer()
        snapshot = {
            "buyer_id": self.buyer.id,
            "current_request": _request_payload(current_request) if current_request else None,
            "active_requests": [_request_payload(item) for item in request_rows],
            "pending_approval_count": len(pending_approvals),
            "pending_approvals": [_gate_payload(item) for item in pending_approvals],
            "latest_quote_id": latest_quote.id if latest_quote else None,
        }
        refs = [_ref("buyer", self.buyer.id, "Buyer workspace")]
        if current_request:
            refs.append(_ref("vehicle_request", current_request.id, _vehicle_label(current_request)))
        refs.extend(_ref("approval_gate", item.id, item.summary) for item in pending_approvals)
        if latest_quote:
            refs.append(_ref("quote", latest_quote.id, "Latest normalized quote"))
        approval_summary = f"{len(pending_approvals)} pending approval{'s' if len(pending_approvals) != 1 else ''}"
        if current_request:
            summary = f"Current request: {_vehicle_label(current_request)}. {approval_summary}."
        else:
            summary = f"No current active request. {approval_summary}."
        return ZenGuideContext(
            context_type="dashboard",
            context_id=None,
            summary=summary,
            snapshot=snapshot,
            source_refs=refs,
            suggested_actions=[
                "What should I do next?",
                "Explain my current buying status",
                "Show anything that needs my approval",
            ],
        )

    async def _upload(self, context_id: str | None) -> ZenGuideContext:
        artifact: Artifact | None = None
        vehicle_request: VehicleRequest | None = None
        if context_id and not str(context_id).isdigit():
            artifact = await self.db.get(Artifact, context_id)
            if artifact is None:
                raise HTTPException(status_code=404, detail="Upload artifact not found")
            if artifact.buyer_id is not None and artifact.buyer_id != self.buyer.id:
                raise HTTPException(status_code=404, detail="Upload artifact not found")
            if artifact.vehicle_request_id:
                vehicle_request = await self._get_owned_request(artifact.vehicle_request_id)
            elif artifact.buyer_id != self.buyer.id:
                raise HTTPException(status_code=404, detail="Upload artifact not found")
        elif context_id:
            vehicle_request = await self._get_owned_request(int(context_id))
        else:
            vehicle_request = await self._current_request()

        artifacts: list[Artifact] = []
        if vehicle_request:
            artifacts = (
                await self.db.execute(
                    select(Artifact)
                    .where(Artifact.vehicle_request_id == vehicle_request.id)
                    .order_by(Artifact.created_at.desc(), Artifact.id.desc())
                    .limit(5)
                )
            ).scalars().all()
        elif artifact:
            artifacts = [artifact]

        quote_ids = [item.id for item in (await self._recent_quotes_for_request(vehicle_request.id, limit=5))] if vehicle_request else []
        refs = []
        if vehicle_request:
            refs.append(_ref("vehicle_request", vehicle_request.id, _vehicle_label(vehicle_request)))
        refs.extend(_ref("upload_artifact", item.id, item.filename) for item in artifacts[:3])
        snapshot = {
            "vehicle_request": _request_payload(vehicle_request) if vehicle_request else None,
            "artifacts": [_artifact_payload(item) for item in artifacts],
            "recent_quote_ids": quote_ids,
            "parseable_requirements": [
                "VIN or stock number",
                "selling price",
                "doc fee",
                "tax",
                "title/registration",
                "mandatory add-ons",
                "final OTD total",
            ],
        }
        summary = (
            f"Upload context for {_vehicle_label(vehicle_request)} with {len(artifacts)} recent artifact"
            f"{'s' if len(artifacts) != 1 else ''}."
            if vehicle_request
            else "Upload context. A quote file should include itemized OTD, VIN or stock, fees, taxes, and add-ons."
        )
        return ZenGuideContext(
            context_type="upload",
            context_id=str(vehicle_request.id) if vehicle_request else artifact.id if artifact else None,
            summary=summary,
            snapshot=snapshot,
            source_refs=refs,
            suggested_actions=[
                "What should I upload?",
                "Is this enough to compare?",
                "Ask the dealer for an itemized OTD quote",
                "Why did parsing confidence come back low?",
            ],
        )

    async def _vehicle_request(self, request_id: int) -> ZenGuideContext:
        vehicle_request = await self._get_owned_request(request_id)
        quotes = (
            await self.db.execute(
                select(Quote)
                .where(
                    Quote.vehicle_request_id == vehicle_request.id,
                    Quote.buyer_id == self.buyer.id,
                    Quote.status != QuoteStatus.SUPERSEDED,
                )
                .order_by(Quote.created_at.desc().nullslast(), Quote.id.desc())
                .limit(5)
            )
        ).scalars().all()
        pending_approvals = (
            await self.db.execute(
                select(ApprovalGate)
                .where(
                    ApprovalGate.buyer_id == self.buyer.id,
                    ApprovalGate.vehicle_request_id == vehicle_request.id,
                    ApprovalGate.status == GateStatus.PENDING,
                )
                .order_by(ApprovalGate.created_at.desc(), ApprovalGate.id.desc())
                .limit(5)
            )
        ).scalars().all()
        conversation_count = (
            await self.db.execute(
                select(func.count(Conversation.id)).where(
                    Conversation.buyer_id == self.buyer.id,
                    Conversation.vehicle_request_id == vehicle_request.id,
                )
            )
        ).scalar_one()
        latest_quote = quotes[0] if quotes else None
        snapshot = {
            "vehicle_request": _request_payload(vehicle_request),
            "conversation_count": conversation_count,
            "recent_quotes": [_quote_payload(item) for item in quotes],
            "latest_quote_id": latest_quote.id if latest_quote else None,
            "pending_approvals": [_gate_payload(item) for item in pending_approvals],
        }
        refs = [_ref("vehicle_request", vehicle_request.id, _vehicle_label(vehicle_request))]
        refs.extend(_ref("quote", quote.id, f"Quote {quote.id}") for quote in quotes)
        refs.extend(_ref("approval_gate", gate.id, gate.summary) for gate in pending_approvals)
        return ZenGuideContext(
            context_type="vehicle_request",
            context_id=str(vehicle_request.id),
            summary=(
                f"{_vehicle_label(vehicle_request)} with target OTD {_money(vehicle_request.target_otd)} "
                f"and {len(quotes)} recent normalized quote{'s' if len(quotes) != 1 else ''}."
            ),
            snapshot=snapshot,
            source_refs=refs,
            suggested_actions=[
                "Review my target OTD",
                "What details are missing?",
                "Is my request specific enough for dealers?",
                "Explain the latest quote in plain English",
                "Draft a safe dealer clarification",
            ],
        )

    async def _close_readiness(self, request_id: int | None) -> ZenGuideContext:
        vehicle_request = await self._get_owned_request(request_id) if request_id is not None else await self._current_request()
        if vehicle_request is None:
            raise HTTPException(status_code=404, detail="No active request is available for close readiness")
        latest_quote = await self._latest_quote_for_request(vehicle_request.id)
        pending_approvals = (
            await self.db.execute(
                select(ApprovalGate)
                .where(
                    ApprovalGate.buyer_id == self.buyer.id,
                    ApprovalGate.vehicle_request_id == vehicle_request.id,
                    ApprovalGate.status == GateStatus.PENDING,
                )
                .order_by(ApprovalGate.created_at.desc(), ApprovalGate.id.desc())
                .limit(5)
            )
        ).scalars().all()
        closing_audits = (
            await self.db.execute(
                select(ClosingAudit)
                .where(
                    ClosingAudit.buyer_id == self.buyer.id,
                    ClosingAudit.vehicle_request_id == vehicle_request.id,
                )
                .order_by(ClosingAudit.created_at.desc(), ClosingAudit.id.desc())
                .limit(3)
            )
        ).scalars().all()
        drift_counts: dict[int, int] = {}
        if closing_audits:
            audit_ids = [item.id for item in closing_audits]
            rows = (
                await self.db.execute(
                    select(ClosingDriftItem.closing_audit_id, func.count(ClosingDriftItem.id))
                    .where(ClosingDriftItem.closing_audit_id.in_(audit_ids))
                    .group_by(ClosingDriftItem.closing_audit_id)
                )
            ).all()
            drift_counts = {int(audit_id): int(count) for audit_id, count in rows}
        refs = [_ref("vehicle_request", vehicle_request.id, _vehicle_label(vehicle_request))]
        if latest_quote:
            refs.append(_ref("quote", latest_quote.id, "Latest close-readiness quote"))
        refs.extend(_ref("approval_gate", gate.id, gate.summary) for gate in pending_approvals)
        refs.extend(_ref("closing_audit", audit.id, f"Closing audit {audit.id}") for audit in closing_audits)
        checklist = [
            {"label": "Final VIN/stock matches request", "status": "needs_review"},
            {"label": "Clean OTD total matches latest verified quote", "status": "complete" if latest_quote else "missing"},
            {"label": "Pending approval gates resolved", "status": "complete" if not pending_approvals else "needs_approval"},
            {"label": "Add-ons removed or disclosed", "status": "needs_review"},
            {"label": "Taxes/title/registration separated", "status": "complete" if latest_quote and latest_quote.registration is not None and latest_quote.tax is not None else "missing"},
        ]
        return ZenGuideContext(
            context_type="close_readiness",
            context_id=str(vehicle_request.id),
            summary=(
                f"Close-readiness check for {_vehicle_label(vehicle_request)}. "
                f"{len(pending_approvals)} pending approval{'s' if len(pending_approvals) != 1 else ''}."
            ),
            snapshot={
                "vehicle_request": _request_payload(vehicle_request),
                "latest_quote": _quote_payload(latest_quote) if latest_quote else None,
                "pending_approvals": [_gate_payload(item) for item in pending_approvals],
                "closing_audits": [_closing_audit_payload(item, drift_counts.get(item.id, 0)) for item in closing_audits],
                "checklist": checklist,
            },
            source_refs=refs,
            suggested_actions=[
                "Am I close-ready?",
                "What should I verify before going in?",
                "Compare buyer's order to quote",
                "What should I watch for in the finance office?",
                "Create my close checklist",
            ],
        )

    async def _support(self, context_id: str | None) -> ZenGuideContext:
        dashboard = await self._dashboard()
        snapshot = {
            **dashboard.snapshot,
            "support_context_id": context_id,
            "support_topics": [
                "quote upload",
                "quote pending status",
                "message blocked by policy",
                "approval pending",
                "missing data",
                "workflow status",
            ],
        }
        return ZenGuideContext(
            context_type="support",
            context_id=context_id,
            summary="ZenGuide support context for the buyer workspace.",
            snapshot=snapshot,
            source_refs=dashboard.source_refs,
            suggested_actions=[
                "Why is my quote pending?",
                "Why did ZenGuide block this?",
                "What do I do next?",
                "Where do I upload another quote?",
                "What does this status mean?",
            ],
        )

    async def _quote(self, quote_id: int) -> ZenGuideContext:
        quote = await self._get_owned_quote(quote_id)
        vehicle_request = await self._request_for_quote(quote)
        dealer = await self.db.get(Dealer, quote.dealer_id) if quote.dealer_id else None
        fees = await self._fee_lines(quote.id)
        refs = [_ref("quote", quote.id, f"Quote {quote.id}")]
        if vehicle_request:
            refs.append(_ref("vehicle_request", vehicle_request.id, _vehicle_label(vehicle_request)))
        if dealer:
            refs.append(_ref("dealer", dealer.id, dealer.rooftop_name or "Dealer"))
        refs.extend(_ref("fee_line", fee.id, fee.label) for fee in fees if fee.is_suspicious or fee.needs_clarification)
        snapshot = {
            "quote": _quote_payload(quote),
            "dealer": _dealer_payload(dealer),
            "vehicle_request": _request_payload(vehicle_request) if vehicle_request else None,
            "fee_lines": [_fee_payload(fee) for fee in fees],
        }
        return ZenGuideContext(
            context_type="quote",
            context_id=str(quote.id),
            summary=(
                f"Quote {quote.id} shows OTD {_money(quote.out_the_door_total)} and clean OTD "
                f"{_money(quote.clean_out_the_door_total)}."
            ),
            snapshot=snapshot,
            source_refs=refs,
            suggested_actions=[
                "Explain this quote in plain English",
                "Flag suspicious or negotiable fees",
                "What should I ask the dealer to clarify?",
                "Recommend a safe counter using verified data",
            ],
        )

    async def _leaderboard(self, request_id: int | None) -> ZenGuideContext:
        if request_id is not None:
            vehicle_request = await self._get_owned_request(request_id)
            requests = [vehicle_request]
        else:
            requests = (
                await self.db.execute(
                    select(VehicleRequest)
                    .where(VehicleRequest.buyer_id == self.buyer.id)
                    .order_by(VehicleRequest.updated_at.desc().nullslast(), VehicleRequest.id.desc())
                    .limit(3)
                )
            ).scalars().all()
        request_ids = [item.id for item in requests]
        quotes: list[Quote] = []
        if request_ids:
            quotes = (
                await self.db.execute(
                    select(Quote)
                    .where(
                        Quote.buyer_id == self.buyer.id,
                        Quote.vehicle_request_id.in_(request_ids),
                        Quote.status != QuoteStatus.SUPERSEDED,
                    )
                    .order_by(Quote.clean_out_the_door_total.asc().nullslast(), Quote.id.desc())
                    .limit(12)
                )
            ).scalars().all()
        fees_by_quote = await self._fees_by_quote([quote.id for quote in quotes])
        rows = []
        for index, quote in enumerate(quotes, start=1):
            fees = fees_by_quote.get(quote.id, [])
            rows.append(
                {
                    **_quote_payload(quote),
                    "rank": index,
                    "suspicious_fee_count": sum(1 for fee in fees if fee.is_suspicious),
                    "non_comparable_reasons": quote.non_comparable_reason_codes_json or [],
                }
            )
        refs = [_ref("vehicle_request", item.id, _vehicle_label(item)) for item in requests]
        refs.extend(_ref("quote", quote.id, f"Ranked quote {quote.id}") for quote in quotes[:5])
        best = rows[0] if rows else None
        return ZenGuideContext(
            context_type="leaderboard",
            context_id=str(request_id) if request_id is not None else None,
            summary=(
                f"Best current clean OTD appears to be {_money(best.get('clean_out_the_door_total'))} on quote {best.get('id')}."
                if best
                else "No comparable quote rows are available yet."
            ),
            snapshot={"requests": [_request_payload(item) for item in requests], "leaderboard_rows": rows},
            source_refs=refs,
            suggested_actions=[
                "Which offer is best on clean OTD?",
                "Why is this offer not comparable?",
                "Draft a safe counter using verified data",
            ],
        )

    async def _conversation(self, conversation_id: int) -> ZenGuideContext:
        conversation = await self._get_owned_conversation(conversation_id)
        dealer = await self.db.get(Dealer, conversation.dealer_id) if conversation.dealer_id else None
        messages = (
            await self.db.execute(
                select(Message)
                .where(Message.conversation_id == conversation.id)
                .order_by(Message.created_at.desc(), Message.id.desc())
                .limit(6)
            )
        ).scalars().all()
        latest_quote = await self._latest_quote_for_conversation(conversation.id)
        refs = [_ref("conversation", conversation.id, conversation.subject_line or "Dealer conversation")]
        if dealer:
            refs.append(_ref("dealer", dealer.id, dealer.rooftop_name or "Dealer"))
        if latest_quote:
            refs.append(_ref("quote", latest_quote.id, f"Latest quote {latest_quote.id}"))
        snapshot = {
            "conversation": _conversation_payload(conversation),
            "dealer": _dealer_payload(dealer),
            "recent_messages": [_message_payload(item) for item in messages],
            "latest_quote_id": latest_quote.id if latest_quote else None,
        }
        return ZenGuideContext(
            context_type="conversation",
            context_id=str(conversation.id),
            summary=f"Dealer thread with {dealer.rooftop_name if dealer else 'dealer'} has {len(messages)} recent messages in context.",
            snapshot=snapshot,
            source_refs=refs,
            suggested_actions=[
                "Summarize this dealer thread",
                "Draft the next reply",
                "Check whether this message needs approval",
            ],
        )

    async def _approval_gate(self, gate_id: int) -> ZenGuideContext:
        gate = await self.db.get(ApprovalGate, gate_id)
        if gate is None or gate.buyer_id != self.buyer.id:
            raise HTTPException(status_code=404, detail="Approval gate not found")
        refs = [_ref("approval_gate", gate.id, gate.summary)]
        if gate.vehicle_request_id:
            refs.append(_ref("vehicle_request", gate.vehicle_request_id, "Related request"))
        if gate.conversation_id:
            refs.append(_ref("conversation", gate.conversation_id, "Related dealer thread"))
        snapshot = {"approval_gate": _gate_payload(gate)}
        return ZenGuideContext(
            context_type="approval_gate",
            context_id=str(gate.id),
            summary=f"Approval gate {gate.id}: {gate.summary}",
            snapshot=snapshot,
            source_refs=refs,
            suggested_actions=[
                "Explain why approval is required",
                "What happens if I approve?",
                "What happens if I reject?",
            ],
        )

    async def _get_owned_request(self, request_id: int) -> VehicleRequest:
        vehicle_request = await self.db.get(VehicleRequest, request_id)
        if vehicle_request is None or vehicle_request.buyer_id != self.buyer.id:
            raise HTTPException(status_code=404, detail="Vehicle request not found")
        return vehicle_request

    async def _get_owned_conversation(self, conversation_id: int) -> Conversation:
        conversation = await self.db.get(Conversation, conversation_id)
        if conversation is None or conversation.buyer_id != self.buyer.id:
            raise HTTPException(status_code=404, detail="Conversation not found")
        return conversation

    async def _get_owned_quote(self, quote_id: int) -> Quote:
        quote = await self.db.get(Quote, quote_id)
        if quote is None:
            raise HTTPException(status_code=404, detail="Quote not found")
        quote_buyer_id = quote.buyer_id
        if quote_buyer_id is None and quote.conversation_id:
            conversation = await self.db.get(Conversation, quote.conversation_id)
            quote_buyer_id = conversation.buyer_id if conversation else None
        if quote_buyer_id != self.buyer.id:
            raise HTTPException(status_code=404, detail="Quote not found")
        return quote

    async def _request_for_quote(self, quote: Quote) -> VehicleRequest | None:
        if quote.vehicle_request_id:
            return await self._get_owned_request(quote.vehicle_request_id)
        if quote.conversation_id:
            conversation = await self._get_owned_conversation(quote.conversation_id)
            if conversation.vehicle_request_id:
                return await self._get_owned_request(conversation.vehicle_request_id)
        return None

    async def _latest_quote_for_request(self, request_id: int) -> Quote | None:
        return (
            await self.db.execute(
                select(Quote)
                .where(
                    Quote.buyer_id == self.buyer.id,
                    Quote.vehicle_request_id == request_id,
                    Quote.status != QuoteStatus.SUPERSEDED,
                )
                .order_by(Quote.created_at.desc().nullslast(), Quote.id.desc())
                .limit(1)
            )
        ).scalar_one_or_none()

    async def _latest_quote_for_conversation(self, conversation_id: int) -> Quote | None:
        return (
            await self.db.execute(
                select(Quote)
                .where(Quote.conversation_id == conversation_id, Quote.status != QuoteStatus.SUPERSEDED)
                .order_by(Quote.created_at.desc().nullslast(), Quote.id.desc())
                .limit(1)
            )
        ).scalar_one_or_none()

    async def _latest_quote_for_buyer(self) -> Quote | None:
        return (
            await self.db.execute(
                select(Quote)
                .where(Quote.buyer_id == self.buyer.id, Quote.status != QuoteStatus.SUPERSEDED)
                .order_by(Quote.created_at.desc().nullslast(), Quote.id.desc())
                .limit(1)
            )
        ).scalar_one_or_none()

    async def _recent_quotes_for_request(self, request_id: int, *, limit: int) -> list[Quote]:
        return (
            await self.db.execute(
                select(Quote)
                .where(
                    Quote.buyer_id == self.buyer.id,
                    Quote.vehicle_request_id == request_id,
                    Quote.status != QuoteStatus.SUPERSEDED,
                )
                .order_by(Quote.created_at.desc().nullslast(), Quote.id.desc())
                .limit(limit)
            )
        ).scalars().all()

    async def _fee_lines(self, quote_id: int) -> list[FeeLine]:
        return (
            await self.db.execute(select(FeeLine).where(FeeLine.quote_id == quote_id).order_by(FeeLine.id.asc()))
        ).scalars().all()

    async def _fees_by_quote(self, quote_ids: list[int]) -> dict[int, list[FeeLine]]:
        if not quote_ids:
            return {}
        rows = (
            await self.db.execute(select(FeeLine).where(FeeLine.quote_id.in_(quote_ids)).order_by(FeeLine.id.asc()))
        ).scalars().all()
        grouped: dict[int, list[FeeLine]] = {}
        for row in rows:
            grouped.setdefault(row.quote_id, []).append(row)
        return grouped


def _request_payload(request: VehicleRequest | None) -> dict[str, Any] | None:
    if request is None:
        return None
    return {
        "id": request.id,
        "make": request.make,
        "model": request.model,
        "trim": request.trim,
        "year_range": request.year_range,
        "target_otd": request.target_otd,
        "walk_away_otd": request.walk_away_otd,
        "finance_mode": _value(request.finance_mode),
        "status": _value(request.status),
        "radius_miles": request.radius_miles,
        "purchase_state": request.purchase_state,
        "search_city": request.search_city,
    }


def _quote_payload(quote: Quote) -> dict[str, Any]:
    return {
        "id": quote.id,
        "conversation_id": quote.conversation_id,
        "buyer_id": quote.buyer_id,
        "vehicle_request_id": quote.vehicle_request_id,
        "dealer_id": quote.dealer_id,
        "vehicle_price": quote.vehicle_price,
        "dealer_discount": quote.dealer_discount or 0,
        "manufacturer_incentives": quote.manufacturer_incentives or 0,
        "dealer_addons_total": quote.dealer_addons_total or 0,
        "doc_fee": quote.doc_fee or 0,
        "tax": quote.tax or 0,
        "registration": quote.registration or 0,
        "other_fees_total": quote.other_fees_total or 0,
        "out_the_door_total": quote.out_the_door_total or 0,
        "clean_out_the_door_total": quote.clean_out_the_door_total,
        "comparability_status": quote.comparability_status,
        "non_comparable_reason_codes": quote.non_comparable_reason_codes_json or [],
        "comparable_score": quote.comparable_score or 0,
        "parse_confidence": quote.parse_confidence or 0,
        "needs_clarification": bool(quote.needs_clarification),
        "clarification_reason": quote.clarification_reason,
        "status": _value(quote.status),
        "source_artifact_id": quote.source_artifact_id,
    }


def _fee_payload(fee: FeeLine) -> dict[str, Any]:
    return {
        "id": fee.id,
        "quote_id": fee.quote_id,
        "label": fee.label,
        "amount": fee.amount or 0,
        "type": _value(fee.line_type),
        "is_mandatory": bool(fee.is_mandatory),
        "is_suspicious": bool(fee.is_suspicious),
        "needs_clarification": bool(fee.needs_clarification),
        "notes": fee.notes,
        "flag_reason": _fee_flag_reason(fee),
        "dealer_controlled": _value(fee.line_type) not in {"tax", "registration", "rebate"},
    }


def _dealer_payload(dealer: Dealer | None) -> dict[str, Any] | None:
    if dealer is None:
        return None
    return {
        "id": dealer.id,
        "rooftop_name": dealer.rooftop_name,
        "city": dealer.city,
        "state": dealer.state,
        "franchise_brand": dealer.franchise_brand,
        "contact_email": dealer.contact_email,
    }


def _conversation_payload(conversation: Conversation) -> dict[str, Any]:
    return {
        "id": conversation.id,
        "dealer_id": conversation.dealer_id,
        "vehicle_request_id": conversation.vehicle_request_id,
        "channel": _value(conversation.channel),
        "state": _value(conversation.state),
        "subject_line": conversation.subject_line,
        "dealer_email": conversation.dealer_email,
        "policy_snapshot_id": conversation.policy_snapshot_id,
    }


def _message_payload(message: Message) -> dict[str, Any]:
    return {
        "id": message.id,
        "direction": _value(message.direction),
        "channel": _value(message.channel),
        "subject": message.subject,
        "body_preview": (message.body_text or "")[:500],
        "delivery_status": message.delivery_status,
        "policy_status": message.policy_status,
        "requires_buyer_approval": bool(message.requires_buyer_approval),
        "approval_gate_id": message.approval_gate_id,
    }


def _gate_payload(gate: ApprovalGate) -> dict[str, Any]:
    return {
        "id": gate.id,
        "buyer_id": gate.buyer_id,
        "vehicle_request_id": gate.vehicle_request_id,
        "conversation_id": gate.conversation_id,
        "message_id": gate.message_id,
        "gate_type": _value(gate.gate_type),
        "summary": gate.summary,
        "status": _value(gate.status),
        "metadata_json": gate.metadata_json or {},
    }


def _artifact_payload(artifact: Artifact) -> dict[str, Any]:
    return {
        "id": artifact.id,
        "vehicle_request_id": artifact.vehicle_request_id,
        "conversation_id": artifact.conversation_id,
        "filename": artifact.filename,
        "content_type": artifact.content_type,
        "size_bytes": artifact.size_bytes,
        "artifact_type": artifact.artifact_type,
        "status": artifact.status,
        "created_at": artifact.created_at,
    }


def _closing_audit_payload(audit: ClosingAudit, drift_count: int) -> dict[str, Any]:
    return {
        "id": audit.id,
        "quote_id": audit.quote_id,
        "conversation_id": audit.conversation_id,
        "upload_artifact_id": audit.upload_artifact_id,
        "document_type": _value(audit.document_type),
        "status": _value(audit.status),
        "expected_total_otd": audit.expected_total_otd,
        "detected_total_due": audit.detected_total_due,
        "material_drift": bool(audit.material_drift),
        "drift_summary": audit.drift_summary,
        "confidence_score": audit.confidence_score,
        "needs_buyer_review": bool(audit.needs_buyer_review),
        "drift_count": drift_count,
    }


def _vehicle_label(request: VehicleRequest) -> str:
    return " ".join(str(item).strip() for item in [request.year_range, request.make, request.model, request.trim] if item)


def _ref(record_type: str, record_id: int | str, label: str) -> SourceRecordRef:
    return SourceRecordRef(record_type=record_type, record_id=str(record_id), label=label)


def _required_int(value: str | None, label: str) -> int:
    parsed = _optional_int(value)
    if parsed is None:
        raise HTTPException(status_code=400, detail=f"ZenGuide {label} context_id is required")
    return parsed


def _optional_int(value: str | None) -> int | None:
    if value in (None, ""):
        return None
    try:
        return int(str(value))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="ZenGuide context_id must be numeric") from None


def _value(value: Any) -> Any:
    return value.value if hasattr(value, "value") else value


def _money(value: float | None) -> str:
    if value is None:
        return "unknown"
    return f"${value:,.0f}"


def _fee_flag_reason(fee: FeeLine) -> str:
    label = (fee.label or "").lower()
    if "protection" in label:
        return "Protection products are dealer add-ons, not government taxes, title, or registration fees."
    if any(token in label for token in ("nitrogen", "etch", "paint", "tint", "coating")):
        return "This looks like a dealer-installed appearance/protection product that can usually be removed or discounted."
    if bool(fee.needs_clarification):
        return "The normalized quote marks this fee line as needing clarification."
    return "Flagged as a dealer-controlled fee that should be verified before comparison."
