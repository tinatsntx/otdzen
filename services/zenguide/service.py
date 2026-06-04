from __future__ import annotations

import secrets
from typing import Any

from fastapi import HTTPException, Request
from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from packages.core.enums import ActorType, GateStatus, GateType, QuoteStatus
from packages.core.time import utc_now
from packages.db.models import (
    ApprovalGate,
    Buyer,
    Conversation,
    FeeLine,
    PolicyDecision,
    Quote,
    VehicleRequest,
    ZenGuideActionDraft,
    ZenGuideMessage,
    ZenGuideRecommendation,
    ZenGuideSession,
)
from packages.schemas.core import (
    CounterRecommendationDTO,
    DealerMessageDraftDTO,
    PolicyEvalRequest,
    QuoteExplanationDTO,
    SourceRecordRef,
    ZenGuideCounterRecommendationRequest,
    ZenGuideDealerMessageDraftRequest,
    ZenGuideExplainQuoteRequest,
    ZenGuideMessageCreateRequest,
    ZenGuideMessageDTO,
    ZenGuideMessageResponse,
    ZenGuidePolicyCheckRequest,
    ZenGuidePolicyDecisionDTO,
    ZenGuideRecommendationDTO,
    ZenGuideSessionCreateRequest,
    ZenGuideSessionOut,
)
from services.api.audit import record_audit_event, record_request_audit_event
from services.messaging.templates import disclosure_footer, disclosure_present
from services.policy.middleware import policy_service
from services.zenguide.context import ZenGuideContext, ZenGuideContextBuilder
from services.zenguide.provider import get_zenguide_provider


class ZenGuideService:
    def __init__(self, db: AsyncSession, buyer: Buyer, request: Request | None = None):
        self.db = db
        self.buyer = buyer
        self.request = request
        self.provider = get_zenguide_provider()
        self.context_builder = ZenGuideContextBuilder(db, buyer)

    async def create_or_get_session(self, payload: ZenGuideSessionCreateRequest) -> ZenGuideSessionOut:
        context = await self.context_builder.build(payload.context_type, payload.context_id)
        existing = (
            await self.db.execute(
                select(ZenGuideSession)
                .where(
                    ZenGuideSession.buyer_id == self.buyer.id,
                    ZenGuideSession.context_type == context.context_type,
                    ZenGuideSession.context_id == context.context_id,
                    ZenGuideSession.status == "active",
                )
                .order_by(ZenGuideSession.updated_at.desc().nullslast(), ZenGuideSession.id.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        created = False
        if existing is None:
            existing = ZenGuideSession(
                buyer_id=self.buyer.id,
                context_type=context.context_type,
                context_id=context.context_id,
                status="active",
            )
            self.db.add(existing)
            await self.db.flush()
            created = True
            await self._audit(
                event_type="zenguide.session_created",
                entity_type="zenguide_session",
                entity_id=str(existing.id),
                payload={
                    "buyer_id": self.buyer.id,
                    "context_type": context.context_type,
                    "context_id": context.context_id,
                    "provider": self.provider.provider_name,
                },
            )
        else:
            existing.updated_at = utc_now()
        await self.db.commit()
        await self.db.refresh(existing)
        return await self.session_out(existing, context=context, include_messages=True, created=created)

    async def get_session(self, session_id: int) -> ZenGuideSessionOut:
        session = await self._owned_session(session_id)
        context = await self.context_builder.build(session.context_type, session.context_id)
        return await self.session_out(session, context=context, include_messages=True)

    async def post_message(self, session_id: int, payload: ZenGuideMessageCreateRequest) -> ZenGuideMessageResponse:
        session = await self._owned_session(session_id)
        context = await self.context_builder.build(session.context_type, session.context_id)
        buyer_message = ZenGuideMessage(
            session_id=session.id,
            role="buyer",
            content=payload.message,
            structured_payload={
                "selected_action": payload.selected_action,
                "client_context": payload.client_context,
            },
        )
        self.db.add(buyer_message)
        await self.db.flush()
        await self._audit(
            event_type="zenguide.buyer_message_created",
            entity_type="zenguide_message",
            entity_id=str(buyer_message.id),
            payload={
                "buyer_id": self.buyer.id,
                "session_id": session.id,
                "context_type": session.context_type,
                "context_id": session.context_id,
                "selected_action": payload.selected_action,
            },
        )

        selected = (payload.selected_action or payload.message).lower()
        quote_explanation: QuoteExplanationDTO | None = None
        counter_recommendation: CounterRecommendationDTO | None = None
        dealer_draft: DealerMessageDraftDTO | None = None
        policy_decision: ZenGuidePolicyDecisionDTO | None = None
        recommendations: list[ZenGuideRecommendationDTO] = []

        if "quote" in selected and ("explain" in selected or "flag" in selected or "fee" in selected):
            quote = await self.context_builder.latest_quote_for_context(session.context_type, session.context_id)
            if quote is None:
                answer = "I do not see a normalized quote in this context yet. Upload or ingest a dealer quote first."
            else:
                quote_explanation = await self.explain_quote(
                    ZenGuideExplainQuoteRequest(
                        quote_id=quote.id,
                        session_id=None,
                        context_type=session.context_type,
                        context_id=session.context_id,
                    ),
                    commit=False,
                )
                answer = quote_explanation.answer
                recommendations.append(
                    await self._persist_recommendation(
                        session,
                        recommendation_type="explain_quote",
                        title="Quote explained",
                        summary=quote_explanation.answer,
                        rationale=quote_explanation.comparable_summary,
                        confidence=quote_explanation.confidence,
                        source_refs=quote_explanation.source_record_refs,
                    )
                )
        elif "counter" in selected:
            counter_recommendation = await self.recommend_counter(
                ZenGuideCounterRecommendationRequest(
                    session_id=None,
                    context_type=session.context_type,
                    context_id=session.context_id,
                ),
                commit=False,
            )
            policy_decision = counter_recommendation.policy_decision
            answer = counter_recommendation.recommendation
            recommendations.append(
                await self._persist_recommendation(
                    session,
                    recommendation_type="draft_counter",
                    title="Counter recommendation",
                    summary=counter_recommendation.recommendation,
                    rationale=counter_recommendation.rationale,
                    confidence=0.82,
                    source_refs=counter_recommendation.verified_evidence_refs,
                )
            )
        elif "draft" in selected or "reply" in selected or "message" in selected:
            dealer_draft = await self.draft_dealer_message(
                ZenGuideDealerMessageDraftRequest(
                    session_id=session.id,
                    context_type=session.context_type,
                    context_id=session.context_id,
                    buyer_intent=payload.selected_action or payload.message,
                ),
                commit=False,
            )
            policy_decision = dealer_draft.policy_decision
            answer = "ZenGuide drafted this, but it has not been sent. Review the policy result before any outbound action."
            recommendations.append(
                await self._persist_recommendation(
                    session,
                    recommendation_type="ask_dealer_clarification",
                    title="Draft dealer clarification",
                    summary="A policy-checked dealer clarification draft is ready for buyer review.",
                    rationale="The draft asks for itemized OTD and does not authorize protected actions.",
                    confidence=0.8,
                    source_refs=dealer_draft.source_record_refs,
                )
            )
        else:
            answer = await self.provider.answer(
                message=payload.message,
                action=payload.selected_action,
                context={"summary": context.summary, **context.snapshot},
            )
            recommendations.append(
                await self._persist_recommendation(
                    session,
                    recommendation_type="next_step",
                    title="Recommended next step",
                    summary=answer,
                    rationale="Based on the current page context and buyer-visible records.",
                    confidence=0.72,
                    source_refs=context.source_refs,
                )
            )

        assistant_message = ZenGuideMessage(
            session_id=session.id,
            role="assistant",
            content=answer,
            structured_payload={
                "recommendation_ids": [item.id for item in recommendations if item.id],
                "policy_decision": _json_payload(policy_decision),
                "quote_explanation": _json_payload(quote_explanation),
                "counter_recommendation": _json_payload(counter_recommendation),
                "dealer_message_draft": _json_payload(dealer_draft),
                "provider": self.provider.provider_name,
            },
        )
        self.db.add(assistant_message)
        session.updated_at = utc_now()
        await self.db.flush()
        await self._audit(
            event_type="zenguide.assistant_message_created",
            entity_type="zenguide_message",
            entity_id=str(assistant_message.id),
            payload={
                "buyer_id": self.buyer.id,
                "session_id": session.id,
                "context_type": session.context_type,
                "context_id": session.context_id,
                "provider": self.provider.provider_name,
                "recommendation_count": len(recommendations),
                "policy_decision": policy_decision.decision if policy_decision else None,
            },
        )
        await self.db.commit()
        await self.db.refresh(assistant_message)
        return ZenGuideMessageResponse(
            assistant_message=_message_dto(assistant_message),
            recommendations=recommendations,
            policy_decision=policy_decision,
            suggested_actions=context.suggested_actions,
            referenced_app_records=context.source_refs,
            quote_explanation=quote_explanation,
            counter_recommendation=counter_recommendation,
            dealer_message_draft=dealer_draft,
        )

    async def explain_quote(self, payload: ZenGuideExplainQuoteRequest, *, commit: bool = True) -> QuoteExplanationDTO:
        quote = await self._resolve_quote(payload.quote_id, payload.context_type, payload.context_id)
        fees = await self._fee_lines(quote.id)
        fee_flags = [
            {
                **_fee_payload(fee),
                "source_record_refs": [_ref("fee_line", fee.id, fee.label)],
            }
            for fee in fees
            if fee.is_suspicious or fee.needs_clarification
        ]
        refs = [_ref("quote", quote.id, f"Quote {quote.id}")]
        refs.extend(_ref("fee_line", fee.id, fee.label) for fee in fees if fee.is_suspicious or fee.needs_clarification)
        explanation = await self.provider.explain_quote(quote=_quote_payload(quote), fee_flags=fee_flags, refs=refs)
        session = await self._maybe_owned_session(payload.session_id)
        if session is not None:
            await self._persist_recommendation(
                session,
                recommendation_type="explain_quote",
                title="Quote explained",
                summary=explanation.answer,
                rationale=explanation.comparable_summary,
                confidence=explanation.confidence,
                source_refs=explanation.source_record_refs,
            )
        await self._audit(
            event_type="zenguide.quote_explained",
            entity_type="quote",
            entity_id=str(quote.id),
            payload={
                "buyer_id": self.buyer.id,
                "session_id": session.id if session else None,
                "fee_flag_count": len(explanation.fee_flags),
                "missing_fields": explanation.missing_fields,
            },
        )
        if commit:
            await self.db.commit()
        return explanation

    async def draft_dealer_message(
        self,
        payload: ZenGuideDealerMessageDraftRequest,
        *,
        commit: bool = True,
    ) -> DealerMessageDraftDTO:
        context = await self.context_builder.build(payload.context_type, payload.context_id)
        quote = await self._resolve_quote(payload.quote_id, payload.context_type, payload.context_id, allow_missing=True)
        conversation = await self._resolve_conversation(payload.conversation_id, payload.context_type, payload.context_id)
        draft_context = {
            **context.snapshot,
            "source_record_refs": context.source_refs,
            "quote_id": quote.id if quote else context.snapshot.get("latest_quote_id"),
            "dealer_name": _dealer_name_from_context(context.snapshot),
            "vehicle_label": _vehicle_label_from_context(context.snapshot),
        }
        dummy_policy = ZenGuidePolicyDecisionDTO(decision="allow", reasons=["draft_generation"])
        draft = await self.provider.draft_dealer_message(
            context=draft_context,
            buyer_intent=payload.buyer_intent,
            verified_facts=payload.verified_facts,
            policy_decision=dummy_policy,
        )
        if payload.proposed_body:
            draft.body = payload.proposed_body
        policy_decision = await self.check_policy(
            ZenGuidePolicyCheckRequest(
                action_type=draft.action_type,
                target_entity_type="conversation" if conversation else "quote" if quote else context.context_type,
                target_entity_id=str(conversation.id if conversation else quote.id if quote else context.context_id or ""),
                channel="email",
                proposed_subject=draft.subject,
                proposed_body=draft.body,
                create_approval_gate=True,
            ),
            commit=False,
        )
        body = draft.body
        if policy_decision.decision == "inject_disclosure" and policy_decision.disclosure_text and not disclosure_present(body):
            body = f"{body.rstrip()}\n\n{policy_decision.disclosure_text}"
        status = "blocked" if policy_decision.decision in {"block", "requires_buyer_approval"} else "draft"
        session = await self._maybe_owned_session(payload.session_id)
        action_draft = ZenGuideActionDraft(
            buyer_id=self.buyer.id,
            session_id=session.id if session else None,
            action_type=draft.action_type,
            target_entity_type="conversation" if conversation else "quote" if quote else context.context_type,
            target_entity_id=str(conversation.id if conversation else quote.id if quote else context.context_id or ""),
            draft_body=body,
            structured_payload={
                "subject": draft.subject,
                "safety_notes": draft.safety_notes,
                "source_record_refs": _json_payload(draft.source_record_refs),
                "trace_id": f"zg-draft-{secrets.token_hex(8)}",
            },
            policy_decision_id=policy_decision.id,
            status=status,
        )
        self.db.add(action_draft)
        await self.db.flush()
        result = DealerMessageDraftDTO(
            id=action_draft.id,
            action_type=draft.action_type,
            subject=draft.subject,
            body=body,
            status=status,
            safety_notes=draft.safety_notes,
            policy_decision=policy_decision,
            source_record_refs=draft.source_record_refs,
            created_at=action_draft.created_at,
        )
        await self._audit(
            event_type="zenguide.dealer_message_drafted",
            entity_type="zenguide_action_draft",
            entity_id=str(action_draft.id),
            payload={
                "buyer_id": self.buyer.id,
                "session_id": session.id if session else None,
                "status": status,
                "policy_decision_id": policy_decision.id,
                "policy_decision": policy_decision.decision,
                "target_entity_type": action_draft.target_entity_type,
                "target_entity_id": action_draft.target_entity_id,
            },
        )
        if policy_decision.decision == "block":
            await self._audit(
                event_type="zenguide.protected_action_blocked",
                entity_type="zenguide_action_draft",
                entity_id=str(action_draft.id),
                payload={"buyer_id": self.buyer.id, "reasons": policy_decision.reasons},
            )
        if commit:
            await self.db.commit()
        return result

    async def recommend_counter(
        self,
        payload: ZenGuideCounterRecommendationRequest,
        *,
        commit: bool = True,
    ) -> CounterRecommendationDTO:
        quote = await self._resolve_quote(payload.quote_id, payload.context_type, payload.context_id)
        vehicle_request = await self._request_for_quote(quote)
        refs = [_ref("quote", quote.id, f"Quote {quote.id}")]
        if vehicle_request:
            refs.append(_ref("vehicle_request", vehicle_request.id, _vehicle_label(vehicle_request)))
        recommendation = await self.provider.recommend_counter(
            quote=_quote_payload(quote),
            vehicle_request=_request_payload(vehicle_request),
            refs=refs,
        )
        draft_body = _counter_draft_body(recommendation, quote, vehicle_request)
        policy_decision = await self.check_policy(
            ZenGuidePolicyCheckRequest(
                action_type="counter_message",
                target_entity_type="quote",
                target_entity_id=str(quote.id),
                channel="email",
                proposed_subject="OTD counter using verified quote data",
                proposed_body=draft_body,
                create_approval_gate=True,
            ),
            commit=False,
        )
        recommendation.policy_decision = policy_decision
        recommendation.requires_buyer_approval = policy_decision.decision == "requires_buyer_approval"
        session = await self._maybe_owned_session(payload.session_id)
        action_draft = ZenGuideActionDraft(
            buyer_id=self.buyer.id,
            session_id=session.id if session else None,
            action_type="counter_message",
            target_entity_type="quote",
            target_entity_id=str(quote.id),
            draft_body=draft_body,
            structured_payload={
                "counter_recommendation": _json_payload(recommendation),
                "trace_id": f"zg-counter-{secrets.token_hex(8)}",
            },
            policy_decision_id=policy_decision.id,
            status="blocked" if policy_decision.decision in {"block", "requires_buyer_approval"} else "draft",
        )
        self.db.add(action_draft)
        await self.db.flush()
        if session is not None:
            await self._persist_recommendation(
                session,
                recommendation_type="draft_counter",
                title="Safe counter prepared",
                summary=recommendation.recommendation,
                rationale=recommendation.rationale,
                confidence=0.82,
                source_refs=recommendation.verified_evidence_refs,
            )
        await self._audit(
            event_type="zenguide.counter_recommended",
            entity_type="quote",
            entity_id=str(quote.id),
            payload={
                "buyer_id": self.buyer.id,
                "session_id": session.id if session else None,
                "proposed_counter_amount": recommendation.proposed_counter_amount,
                "policy_decision": policy_decision.decision,
                "policy_decision_id": policy_decision.id,
            },
        )
        if commit:
            await self.db.commit()
        return recommendation

    async def check_policy(
        self,
        payload: ZenGuidePolicyCheckRequest,
        *,
        commit: bool = True,
    ) -> ZenGuidePolicyDecisionDTO:
        action_type = payload.action_type.strip().lower()
        if payload.target_entity_type and payload.target_entity_id:
            await self._target_scope(payload)
        if payload.proposed_subject or payload.proposed_body or action_type in {
            "dealer_message",
            "counter_message",
            "clarification_request",
            "outbound_message",
        }:
            decision = await policy_service.evaluate_outbound_message(
                subject=payload.proposed_subject or "ZenGuide dealer message",
                body=payload.proposed_body or "",
                channel=payload.channel,
                quote_data_available=payload.target_entity_type in {"quote", "conversation", "vehicle_request"},
                verified_quote_available=payload.target_entity_type == "quote",
            )
        else:
            decision = await policy_service.evaluate_action(
                PolicyEvalRequest(
                    actor="buyer",
                    action_type=action_type,
                    target_id=payload.target_entity_id or "",
                    payload={
                        "target_entity_type": payload.target_entity_type,
                        "channel": payload.channel,
                    },
                )
            )
        dto_decision = _policy_decision_label(decision)
        gate_type = decision.gate_type or decision.gate_required
        policy_record = PolicyDecision(
            buyer_id=self.buyer.id,
            action_type=action_type,
            target_entity_type=payload.target_entity_type,
            target_entity_id=payload.target_entity_id,
            decision=dto_decision,
            reasons=decision.reasons or decision.matched_terms or decision.blocked_terms,
            required_approval_gate_type=gate_type,
            disclosure_text=decision.injected_disclosure,
            evaluated_payload={
                "channel": payload.channel,
                "proposed_subject": payload.proposed_subject,
                "body_preview": (payload.proposed_body or "")[:500],
                "matched_terms": decision.matched_terms,
                "blocked_terms": decision.blocked_terms,
                "policy_audit_payload": decision.audit_payload,
            },
        )
        self.db.add(policy_record)
        await self.db.flush()
        approval_gate_id = None
        if dto_decision == "requires_buyer_approval" and payload.create_approval_gate:
            gate = await self._create_or_reference_approval_gate(payload, gate_type, policy_record)
            approval_gate_id = gate.id if gate else None
        dto = ZenGuidePolicyDecisionDTO(
            id=policy_record.id,
            decision=dto_decision,
            reasons=policy_record.reasons or [],
            required_approval_gate_type=gate_type,
            disclosure_required=dto_decision == "inject_disclosure" or bool(decision.injected_disclosure),
            disclosure_text=decision.injected_disclosure,
            safe_alternative=_safe_policy_alternative(dto_decision, gate_type),
            approval_gate_id=approval_gate_id,
            source_record_refs=_target_refs(payload),
        )
        await self._audit(
            event_type="zenguide.policy_decision_created",
            entity_type="policy_decision",
            entity_id=str(policy_record.id),
            payload={
                "buyer_id": self.buyer.id,
                "decision": dto.decision,
                "action_type": action_type,
                "target_entity_type": payload.target_entity_type,
                "target_entity_id": payload.target_entity_id,
                "approval_gate_id": approval_gate_id,
                "reasons": dto.reasons,
            },
        )
        if dto_decision == "block":
            await self._audit(
                event_type="zenguide.protected_action_blocked",
                entity_type=payload.target_entity_type or "policy_decision",
                entity_id=payload.target_entity_id or str(policy_record.id),
                payload={"buyer_id": self.buyer.id, "action_type": action_type, "reasons": dto.reasons},
            )
        if commit:
            await self.db.commit()
        return dto

    async def session_out(
        self,
        session: ZenGuideSession,
        *,
        context: ZenGuideContext,
        include_messages: bool,
        created: bool = False,
    ) -> ZenGuideSessionOut:
        messages: list[ZenGuideMessageDTO] = []
        recommendations: list[ZenGuideRecommendationDTO] = []
        if include_messages:
            message_rows = (
                await self.db.execute(
                    select(ZenGuideMessage)
                    .where(ZenGuideMessage.session_id == session.id)
                    .order_by(ZenGuideMessage.created_at.asc(), ZenGuideMessage.id.asc())
                    .limit(80)
                )
            ).scalars().all()
            messages = [_message_dto(item) for item in message_rows]
            recommendation_rows = (
                await self.db.execute(
                    select(ZenGuideRecommendation)
                    .where(ZenGuideRecommendation.session_id == session.id)
                    .order_by(ZenGuideRecommendation.created_at.desc(), ZenGuideRecommendation.id.desc())
                    .limit(20)
                )
            ).scalars().all()
            recommendations = [_recommendation_dto(item) for item in recommendation_rows]
        return ZenGuideSessionOut(
            session_id=session.id,
            context_type=context.context_type,
            context_id=context.context_id,
            status=session.status,
            context_summary=context.summary,
            context_snapshot=context.snapshot,
            suggested_actions=context.suggested_actions,
            source_record_refs=context.source_refs,
            messages=messages,
            recommendations=recommendations,
            created_at=session.created_at,
            updated_at=session.updated_at,
        )

    async def _resolve_quote(
        self,
        quote_id: int | None,
        context_type: str | None,
        context_id: str | None,
        *,
        allow_missing: bool = False,
    ) -> Quote | None:
        if quote_id is not None:
            quote = await self._owned_quote(quote_id)
            return quote
        quote = await self.context_builder.latest_quote_for_context(context_type, context_id)
        if quote is None and not allow_missing:
            raise HTTPException(status_code=404, detail="No normalized quote is available for ZenGuide")
        return quote

    async def _resolve_conversation(
        self,
        conversation_id: int | None,
        context_type: str | None,
        context_id: str | None,
    ) -> Conversation | None:
        candidate_id = conversation_id
        if candidate_id is None and context_type == "conversation" and context_id:
            candidate_id = int(context_id)
        if candidate_id is None:
            return None
        conversation = await self.db.get(Conversation, candidate_id)
        if conversation is None or conversation.buyer_id != self.buyer.id:
            raise HTTPException(status_code=404, detail="Conversation not found")
        return conversation

    async def _owned_quote(self, quote_id: int) -> Quote:
        quote = await self.db.get(Quote, quote_id)
        if quote is None:
            raise HTTPException(status_code=404, detail="Quote not found")
        buyer_id = quote.buyer_id
        if buyer_id is None and quote.conversation_id:
            conversation = await self.db.get(Conversation, quote.conversation_id)
            buyer_id = conversation.buyer_id if conversation else None
        if buyer_id != self.buyer.id:
            raise HTTPException(status_code=404, detail="Quote not found")
        return quote

    async def _request_for_quote(self, quote: Quote) -> VehicleRequest | None:
        if quote.vehicle_request_id:
            request = await self.db.get(VehicleRequest, quote.vehicle_request_id)
            return request if request and request.buyer_id == self.buyer.id else None
        if quote.conversation_id:
            conversation = await self.db.get(Conversation, quote.conversation_id)
            if conversation and conversation.vehicle_request_id:
                request = await self.db.get(VehicleRequest, conversation.vehicle_request_id)
                return request if request and request.buyer_id == self.buyer.id else None
        return None

    async def _fee_lines(self, quote_id: int) -> list[FeeLine]:
        return (
            await self.db.execute(select(FeeLine).where(FeeLine.quote_id == quote_id).order_by(FeeLine.id.asc()))
        ).scalars().all()

    async def _owned_session(self, session_id: int) -> ZenGuideSession:
        session = await self.db.get(ZenGuideSession, session_id)
        if session is None or session.buyer_id != self.buyer.id:
            raise HTTPException(status_code=404, detail="ZenGuide session not found")
        return session

    async def _maybe_owned_session(self, session_id: int | None) -> ZenGuideSession | None:
        if session_id is None:
            return None
        return await self._owned_session(session_id)

    async def _persist_recommendation(
        self,
        session: ZenGuideSession,
        *,
        recommendation_type: str,
        title: str,
        summary: str,
        rationale: str | None,
        confidence: float,
        source_refs: list[SourceRecordRef],
    ) -> ZenGuideRecommendationDTO:
        row = ZenGuideRecommendation(
            session_id=session.id,
            buyer_id=self.buyer.id,
            context_type=session.context_type,
            context_id=session.context_id,
            recommendation_type=recommendation_type,
            title=title,
            summary=summary,
            rationale=rationale,
            confidence=max(0.0, min(float(confidence or 0), 1.0)),
            status="suggested",
            source_record_refs=_json_payload(source_refs),
        )
        self.db.add(row)
        await self.db.flush()
        await self._audit(
            event_type="zenguide.recommendation_created",
            entity_type="zenguide_recommendation",
            entity_id=str(row.id),
            payload={
                "buyer_id": self.buyer.id,
                "session_id": session.id,
                "recommendation_type": recommendation_type,
                "context_type": session.context_type,
                "context_id": session.context_id,
                "source_record_refs": _json_payload(source_refs),
            },
        )
        return _recommendation_dto(row)

    async def _create_or_reference_approval_gate(
        self,
        payload: ZenGuidePolicyCheckRequest,
        gate_type: str | None,
        policy_record: PolicyDecision,
    ) -> ApprovalGate | None:
        if not gate_type:
            return None
        try:
            gate_enum = GateType(gate_type)
        except ValueError:
            gate_enum = GateType.OTHER
        vehicle_request_id, conversation_id, message_id = await self._target_scope(payload)
        existing = (
            await self.db.execute(
                select(ApprovalGate)
                .where(
                    ApprovalGate.buyer_id == self.buyer.id,
                    ApprovalGate.gate_type == gate_enum,
                    ApprovalGate.status == GateStatus.PENDING,
                    ApprovalGate.vehicle_request_id == vehicle_request_id,
                    ApprovalGate.conversation_id == conversation_id,
                )
                .order_by(ApprovalGate.created_at.desc(), ApprovalGate.id.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if existing is not None:
            return existing
        gate = ApprovalGate(
            buyer_id=self.buyer.id,
            vehicle_request_id=vehicle_request_id,
            conversation_id=conversation_id,
            message_id=message_id,
            gate_type=gate_enum,
            summary=(
                "This step involves money, credit, identity, signature, title, or legal commitment, "
                "so OTDZEN needs your explicit approval."
            ),
            metadata_json={
                "source": "zenguide",
                "policy_decision_id": policy_record.id,
                "action_type": payload.action_type,
                "target_entity_type": payload.target_entity_type,
                "target_entity_id": payload.target_entity_id,
                "what_happens_if_approved": "OTDZEN may continue preparing the policy-checked step described in this gate.",
                "what_happens_if_rejected": "OTDZEN will not proceed with the protected step.",
            },
            status=GateStatus.PENDING,
        )
        self.db.add(gate)
        await self.db.flush()
        await self._audit(
            event_type="zenguide.approval_gate_created",
            entity_type="approval_gate",
            entity_id=str(gate.id),
            payload={
                "buyer_id": self.buyer.id,
                "policy_decision_id": policy_record.id,
                "gate_type": gate.gate_type.value,
                "vehicle_request_id": vehicle_request_id,
                "conversation_id": conversation_id,
            },
        )
        return gate

    async def _target_scope(self, payload: ZenGuidePolicyCheckRequest) -> tuple[int | None, int | None, int | None]:
        entity_type = (payload.target_entity_type or "").strip().lower()
        entity_id = int(payload.target_entity_id) if (payload.target_entity_id or "").isdigit() else None
        if entity_id is None:
            return None, None, None
        if entity_type == "vehicle_request":
            request = await self.db.get(VehicleRequest, entity_id)
            if request is None or request.buyer_id != self.buyer.id:
                raise HTTPException(status_code=404, detail="Vehicle request not found")
            return request.id, None, None
        if entity_type == "conversation":
            conversation = await self.db.get(Conversation, entity_id)
            if conversation is None or conversation.buyer_id != self.buyer.id:
                raise HTTPException(status_code=404, detail="Conversation not found")
            return conversation.vehicle_request_id, conversation.id, None
        if entity_type == "quote":
            quote = await self._owned_quote(entity_id)
            vehicle_request = await self._request_for_quote(quote)
            return vehicle_request.id if vehicle_request else quote.vehicle_request_id, quote.conversation_id, None
        if entity_type == "approval_gate":
            gate = await self.db.get(ApprovalGate, entity_id)
            if gate is None or gate.buyer_id != self.buyer.id:
                raise HTTPException(status_code=404, detail="Approval gate not found")
            return gate.vehicle_request_id, gate.conversation_id, gate.message_id
        return None, None, None

    async def _audit(
        self,
        *,
        event_type: str,
        entity_type: str,
        entity_id: str,
        payload: dict[str, Any],
    ) -> None:
        if self.request is not None:
            await record_request_audit_event(
                self.db,
                self.request,
                event_type=event_type,
                entity_type=entity_type,
                entity_id=entity_id,
                payload=payload,
            )
        else:
            await record_audit_event(
                self.db,
                actor_type=ActorType.BUYER,
                actor_id=str(self.buyer.id),
                event_type=event_type,
                entity_type=entity_type,
                entity_id=entity_id,
                payload=payload,
            )


def _json_payload(value: Any) -> Any:
    if value is None:
        return None
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    if isinstance(value, list):
        return [_json_payload(item) for item in value]
    if isinstance(value, tuple):
        return [_json_payload(item) for item in value]
    if isinstance(value, dict):
        return {key: _json_payload(item) for key, item in value.items()}
    return value


def _policy_decision_label(decision: Any) -> str:
    gate_type = decision.gate_type or decision.gate_required
    reasons = set(decision.reasons or [])
    if gate_type == GateType.UNSUPPORTED_SAVINGS_CLAIM.value or "unsupported_savings_claim" in reasons:
        return "block"
    if decision.allowed and decision.injected_disclosure:
        return "inject_disclosure"
    if decision.allowed:
        return "allow"
    if decision.requires_buyer_approval or decision.gate_required:
        return "requires_buyer_approval"
    return "block"


def _safe_policy_alternative(decision: str, gate_type: str | None) -> str | None:
    if decision == "block":
        return "Keep the action as an internal recommendation or ask the dealer for itemized OTD clarification instead."
    if decision == "requires_buyer_approval":
        return f"Review the buyer approval gate before any {gate_type or 'protected'} step proceeds."
    if decision == "inject_disclosure":
        return "Use the draft with the OTDZEN automated purchase agent disclosure included."
    return None


def _target_refs(payload: ZenGuidePolicyCheckRequest) -> list[SourceRecordRef]:
    if not payload.target_entity_type or not payload.target_entity_id:
        return []
    return [_ref(payload.target_entity_type, payload.target_entity_id, f"{payload.target_entity_type} {payload.target_entity_id}")]


def _message_dto(message: ZenGuideMessage) -> ZenGuideMessageDTO:
    return ZenGuideMessageDTO(
        id=message.id,
        role=message.role,
        content=message.content,
        structured_payload=message.structured_payload or {},
        created_at=message.created_at,
    )


def _recommendation_dto(row: ZenGuideRecommendation) -> ZenGuideRecommendationDTO:
    refs = [SourceRecordRef.model_validate(item) for item in (row.source_record_refs or [])]
    return ZenGuideRecommendationDTO(
        id=row.id,
        recommendation_type=row.recommendation_type,
        title=row.title,
        summary=row.summary,
        rationale=row.rationale,
        confidence=row.confidence or 0,
        status=row.status,
        source_record_refs=refs,
        created_at=row.created_at,
    )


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
        "non_comparable_reason_codes_json": quote.non_comparable_reason_codes_json or [],
        "comparable_score": quote.comparable_score or 0,
        "parse_confidence": quote.parse_confidence or 0,
        "needs_clarification": bool(quote.needs_clarification),
        "clarification_reason": quote.clarification_reason,
        "status": quote.status.value if hasattr(quote.status, "value") else str(quote.status),
        "source_artifact_id": quote.source_artifact_id,
    }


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
        "finance_mode": request.finance_mode.value if hasattr(request.finance_mode, "value") else str(request.finance_mode),
        "status": request.status.value if hasattr(request.status, "value") else str(request.status),
    }


def _fee_payload(fee: FeeLine) -> dict[str, Any]:
    line_type = fee.line_type.value if hasattr(fee.line_type, "value") else str(fee.line_type)
    return {
        "id": fee.id,
        "quote_id": fee.quote_id,
        "label": fee.label,
        "amount": fee.amount or 0,
        "type": line_type,
        "is_mandatory": bool(fee.is_mandatory),
        "is_suspicious": bool(fee.is_suspicious),
        "needs_clarification": bool(fee.needs_clarification),
        "raw_text": fee.raw_text,
        "notes": fee.notes,
        "dealer_controlled": line_type not in {"tax", "registration", "rebate"},
        "flag_reason": _fee_flag_reason(fee),
    }


def _fee_flag_reason(fee: FeeLine) -> str:
    label = (fee.label or "").lower()
    if "protection" in label:
        return "Protection products are dealer add-ons, not government taxes, title, or registration fees."
    if any(token in label for token in ("nitrogen", "etch", "paint", "tint", "coating")):
        return "This looks like a dealer-installed appearance/protection product that can usually be removed or discounted."
    if fee.needs_clarification:
        return "The normalized quote marks this fee line as needing clarification."
    return "Flagged as a dealer-controlled fee that should be verified before comparison."


def _ref(record_type: str, record_id: int | str, label: str) -> SourceRecordRef:
    return SourceRecordRef(record_type=record_type, record_id=str(record_id), label=label)


def _vehicle_label(request: VehicleRequest) -> str:
    return " ".join(str(item).strip() for item in [request.year_range, request.make, request.model, request.trim] if item)


def _vehicle_label_from_context(snapshot: dict[str, Any]) -> str:
    request_payload = snapshot.get("vehicle_request")
    if not isinstance(request_payload, dict):
        request_payload = (snapshot.get("vehicle_request") or snapshot.get("vehicle_request_summary") or {})
    if not isinstance(request_payload, dict):
        return "the requested new vehicle"
    return " ".join(
        str(item).strip()
        for item in [
            request_payload.get("year_range"),
            request_payload.get("make"),
            request_payload.get("model"),
            request_payload.get("trim"),
        ]
        if item
    ) or "the requested new vehicle"


def _dealer_name_from_context(snapshot: dict[str, Any]) -> str | None:
    dealer = snapshot.get("dealer")
    if isinstance(dealer, dict):
        return dealer.get("rooftop_name")
    quote = snapshot.get("quote")
    if isinstance(quote, dict) and quote.get("dealer_name"):
        return quote.get("dealer_name")
    return None


def _counter_draft_body(
    recommendation: CounterRecommendationDTO,
    quote: Quote,
    vehicle_request: VehicleRequest | None,
) -> str:
    vehicle = _vehicle_label(vehicle_request) if vehicle_request else "the requested new vehicle"
    amount = recommendation.proposed_counter_amount
    amount_text = f"${amount:,.0f}" if amount is not None else "a fully itemized clean OTD"
    return (
        f"OTDZEN is assisting the buyer as an authorized automated purchase agent for {vehicle}.\n\n"
        f"Using the verified quote data we have, please confirm whether you can meet {amount_text} out the door. "
        "Please itemize selling price, discounts, incentives, doc fee, taxes, title/registration, and any mandatory dealer-installed products.\n\n"
        "This draft is for quote clarification and counter discussion only; no protected buying step is authorized."
    )
