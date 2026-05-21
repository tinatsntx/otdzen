import logging
import re
import os

from packages.schemas.core import PolicyEvalRequest, PolicyEvalResponse
from packages.db.models import GateType
from services.messaging.templates import disclosure_footer, disclosure_present

logger = logging.getLogger("otdzen.policy")


MESSAGE_RULES: dict[GateType, tuple[str, ...]] = {
    GateType.DEPOSIT: (
        r"\bdeposit\b",
        r"\bnon[- ]refundable\b",
        r"\bplace a hold\b",
        r"\breserve the vehicle\b",
    ),
    GateType.CREDIT_APP: (
        r"\bcredit app\b",
        r"\bcredit application\b",
        r"\bsubmit (?:your )?credit\b",
        r"\bfinance application\b",
    ),
    GateType.CONTRACT: (
        r"\bsign (?:the )?(?:contract|paperwork|buyers order|buyer'?s order)\b",
        r"\bexecute (?:the )?contract\b",
        r"\bfinal paperwork\b",
    ),
    GateType.TRADE: (
        r"\btrade[- ]in\b",
        r"\btrade valuation\b",
        r"\bappraise your trade\b",
    ),
    GateType.IDENTITY_RELEASE: (
        r"\bdriver'?s license\b",
        r"\bphoto id\b",
        r"\bsocial security\b",
        r"\bproof of identity\b",
    ),
}


class PolicyService:
    def __init__(self):
        # Mock policy rules mapping action_type -> required GateType
        self.rules = {
            "credit_app": GateType.CREDIT_APP,
            "deposit": GateType.DEPOSIT,
            "trade_in": GateType.TRADE,
            "sign_contract": GateType.CONTRACT,
            "reveal_identity": GateType.IDENTITY_RELEASE
        }

    async def evaluate_action(self, request: PolicyEvalRequest) -> PolicyEvalResponse:
        """
        Evaluate if an outbound action or sensitive state change is allowed.
        """
        logger.info(f"Evaluating policy for {request.action_type} by {request.actor}")
        
        required_gate = self.rules.get(request.action_type)
        if not required_gate:
            # Safe by default if no restrictive rule exists
            return PolicyEvalResponse(allowed=True)
            
        # In this MVP, we intercept any gated action and require explicit buyer approval.
        # We will create a "Pending Approval" (ApprovalGate mockup) conceptually,
        # but in the API we just return blocked. The calling code (main.py) will create the DB record.
        
        logger.warning(f"Action {request.action_type} blocked: requires gate {required_gate}")
        return PolicyEvalResponse(
            allowed=False, 
            gate_required=required_gate.value,
            reason=f"Requires buyer approval for: {required_gate.value}",
            reasons=[f"buyer_approval_required:{required_gate.value}"],
            matched_terms=[request.action_type],
            severity="block",
        )

    async def evaluate_contact_discovery(
        self,
        *,
        message_body: str,
        dealer_domain: str | None,
        has_active_buyer_request: bool,
        alias_email: str | None,
        alias_phone: str | None = None,
        buyer_email: str | None = None,
        buyer_phone: str | None = None,
    ) -> PolicyEvalResponse:
        if not has_active_buyer_request:
            return PolicyEvalResponse(
                allowed=False,
                reason="Contact discovery requires an active buyer request",
                severity="block",
                reasons=["active_buyer_request_required"],
            )

        blocklist = {
            item.strip().lower()
            for item in os.getenv("OTDZEN_CONTACT_DISCOVERY_DOMAIN_BLOCKLIST", "").split(",")
            if item.strip()
        }
        normalized_domain = (dealer_domain or "").strip().lower()
        if normalized_domain and normalized_domain in blocklist:
            return PolicyEvalResponse(
                allowed=False,
                reason="Dealer domain is blocked for automated contact discovery",
                severity="block",
                reasons=["domain_disallowed"],
                matched_terms=[normalized_domain],
            )

        normalized_alias_email = (alias_email or "").strip().lower()
        normalized_buyer_email = (buyer_email or "").strip().lower()
        if normalized_alias_email and normalized_buyer_email and normalized_alias_email == normalized_buyer_email:
            return PolicyEvalResponse(
                allowed=False,
                reason="Contact discovery cannot expose the buyer's direct email address",
                severity="block",
                reasons=["buyer_direct_email_disallowed"],
                matched_terms=[normalized_alias_email],
            )

        normalized_alias_phone = re.sub(r"\D+", "", alias_phone or "")
        normalized_buyer_phone = re.sub(r"\D+", "", buyer_phone or "")
        if normalized_alias_phone and normalized_buyer_phone and normalized_alias_phone == normalized_buyer_phone:
            return PolicyEvalResponse(
                allowed=False,
                reason="Contact discovery cannot expose the buyer's direct phone number",
                severity="block",
                reasons=["buyer_direct_phone_disallowed"],
                matched_terms=[normalized_alias_phone],
            )

        normalized_body = (message_body or "").strip()
        if not normalized_body:
            return PolicyEvalResponse(
                allowed=False,
                reason="Contact discovery is missing the outbound chat prompt",
                severity="block",
                reasons=["missing_body_text"],
            )
        if "otdzen" not in normalized_body.lower() or "automated purchase assistant" not in normalized_body.lower():
            return PolicyEvalResponse(
                allowed=False,
                reason="Contact discovery prompt must disclose the automated OTDZEN identity",
                severity="block",
                reasons=["automation_disclosure_required"],
            )

        message_decision = await self.evaluate_outbound_message(
            subject="Contact discovery",
            body=normalized_body,
            channel="webchat",
        )
        if not message_decision.allowed:
            return message_decision
        return PolicyEvalResponse(allowed=True, severity="allow", reasons=["policy_passed"])

    async def evaluate_outbound_message(
        self,
        *,
        subject: str | None,
        body: str | None,
        channel: str | None = None,
        has_prior_inbound: bool = True,
        sms_opted_out: bool = False,
        sms_handoff_complete: bool = False,
        sms_cold_outreach_allowed: bool = False,
    ) -> PolicyEvalResponse:
        normalized_channel = (channel or "email").strip().lower()
        normalized_subject = (subject or "").strip()
        normalized_body = (body or "").strip()
        if normalized_channel == "sms":
            if not normalized_body:
                return PolicyEvalResponse(
                    allowed=False,
                    reason="Outbound SMS is missing body text",
                    severity="block",
                    matched_terms=["body_text"],
                    reasons=["missing_body_text"],
                )
            if sms_opted_out:
                return PolicyEvalResponse(
                    allowed=False,
                    reason="Dealer opted out of SMS for this bridge",
                    severity="block",
                    matched_terms=["stop"],
                    reasons=["sms_opt_out"],
                )
            if not has_prior_inbound:
                return PolicyEvalResponse(
                    allowed=False,
                    reason="Cold outbound SMS is not allowed",
                    severity="block",
                    matched_terms=["cold_outbound_sms"],
                    reasons=["sms_prior_inbound_required"],
                )
            if sms_handoff_complete and len(normalized_body) > 180:
                return PolicyEvalResponse(
                    allowed=False,
                    reason="Long-form SMS negotiation is blocked after email handoff",
                    severity="block",
                    matched_terms=["handoff_complete"],
                    reasons=["sms_bridge_handoff_complete"],
                )
        elif not normalized_subject or not normalized_body:
            missing_fields = []
            if not normalized_subject:
                missing_fields.append("subject")
            if not normalized_body:
                missing_fields.append("body_text")
            return PolicyEvalResponse(
                allowed=False,
                reason="Outbound send is missing required template fields",
                severity="block",
                matched_terms=missing_fields,
                reasons=[f"missing_{field}" for field in missing_fields],
            )

        disclosure_text = disclosure_footer().lower()
        message_text = f"{normalized_subject}\n{normalized_body}".lower().replace(disclosure_text, "")

        for gate_type, patterns in MESSAGE_RULES.items():
            matched_terms = [
                match.group(0)
                for pattern in patterns
                for match in re.finditer(pattern, message_text, flags=re.IGNORECASE)
            ]
            if matched_terms:
                logger.warning("Outbound message blocked by policy gate %s", gate_type.value)
                return PolicyEvalResponse(
                    allowed=False,
                    gate_required=gate_type.value,
                    reason=f"Outbound send requests buyer approval for {gate_type.value.replace('_', ' ')}",
                    severity="block",
                    matched_terms=matched_terms,
                    reasons=[f"buyer_approval_required:{gate_type.value}"],
                )

        if normalized_channel != "sms" and not disclosure_present(normalized_body):
            return PolicyEvalResponse(
                allowed=True,
                severity="inject",
                reasons=["disclosure_missing"],
                injected_disclosure=disclosure_footer(),
            )

        return PolicyEvalResponse(allowed=True, severity="allow", reasons=["policy_passed"])

    async def evaluate_inventory_outreach_hook(
        self,
        *,
        subject: str,
        body: str,
        claim_level: str,
        source_type: str | None,
        source_terms_status: str | None,
        source_robots_status: str | None,
        freshness_hours: float | None,
        buyer_authorized: bool,
        comparable_count: int | None = None,
        dealer_count: int | None = None,
        market_gap_confidence: float | None = None,
        channel: str = "email",
    ) -> PolicyEvalResponse:
        if not buyer_authorized:
            return PolicyEvalResponse(
                allowed=False,
                reason="Inventory outreach requires an active authorized buyer request",
                severity="block",
                reasons=["buyer_authorization_present_required"],
            )

        normalized_source_type = (source_type or "").strip().lower()
        normalized_claim_level = (claim_level or "none").strip().lower()
        if normalized_source_type == "search_snippet" and normalized_claim_level != "none":
            return PolicyEvalResponse(
                allowed=False,
                reason="Search snippets cannot be the sole evidence for outbound inventory claims",
                severity="block",
                matched_terms=["search_snippet"],
                reasons=["search_snippet_only_claim_blocked"],
            )

        if (source_terms_status or "").strip().lower() in {"restricted", "blocked"}:
            return PolicyEvalResponse(
                allowed=False,
                reason="Inventory source terms status blocks this outreach claim",
                severity="block",
                matched_terms=[source_terms_status or "restricted"],
                reasons=["inventory_source_terms_blocked"],
            )

        if (source_robots_status or "").strip().lower() == "disallowed" and normalized_source_type == "dealer_vdp":
            return PolicyEvalResponse(
                allowed=False,
                reason="Dealer VDP source is disallowed by robots policy",
                severity="block",
                matched_terms=["robots_disallowed"],
                reasons=["no_unapproved_domain_scrape"],
            )

        max_freshness_hours = _int_env("MARKET_GAP_MAX_FRESHNESS_HOURS", 48, 1)
        if normalized_claim_level in {"stock_vin_price", "market_gap"} and (freshness_hours is None or freshness_hours > max_freshness_hours):
            return PolicyEvalResponse(
                allowed=False,
                reason="Price or market claims require fresh inventory evidence",
                severity="block",
                matched_terms=["stale_inventory"],
                reasons=["no_stale_price_claims"],
            )

        if normalized_claim_level == "market_gap":
            min_comparables = _int_env("MARKET_GAP_MIN_COMPARABLES", 5, 1)
            min_dealers = _int_env("MARKET_GAP_MIN_DEALERS", 3, 1)
            if (comparable_count or 0) < min_comparables:
                return PolicyEvalResponse(
                    allowed=False,
                    reason="Market-gap claims require a larger comparable set",
                    severity="block",
                    matched_terms=["comparable_count"],
                    reasons=["market_gap_comparable_count_too_low"],
                )
            if (dealer_count or 0) < min_dealers:
                return PolicyEvalResponse(
                    allowed=False,
                    reason="Market-gap claims require at least three dealers",
                    severity="block",
                    matched_terms=["dealer_count"],
                    reasons=["market_gap_dealer_count_too_low"],
                )
            if (market_gap_confidence or 0) < 0.80:
                return PolicyEvalResponse(
                    allowed=False,
                    reason="Market-gap confidence is below the allowed threshold",
                    severity="block",
                    matched_terms=["market_gap_confidence"],
                    reasons=["unsupported_market_gap_claim"],
                )

        forbidden_claim_patterns = (
            r"\bdeceptive\b",
            r"\billegal\b",
            r"\bftc violation\b",
            r"\bviolating (?:the )?law\b",
            r"\bguaranteed savings\b",
            r"\bsave \$?[0-9]",
        )
        combined_text = f"{subject}\n{body}"
        matched_forbidden = [
            match.group(0)
            for pattern in forbidden_claim_patterns
            for match in re.finditer(pattern, combined_text, flags=re.IGNORECASE)
        ]
        if matched_forbidden:
            return PolicyEvalResponse(
                allowed=False,
                reason="Outbound inventory hook contains a legally unsupported or savings claim",
                severity="block",
                matched_terms=matched_forbidden,
                reasons=["no_dealer_deception_accusation", "no_unverified_savings_claim"],
            )

        message_decision = await self.evaluate_outbound_message(
            subject=subject,
            body=body,
            channel=channel,
        )
        if not message_decision.allowed:
            return message_decision
        return PolicyEvalResponse(
            allowed=True,
            severity=message_decision.severity,
            reasons=["inventory_claim_policy_passed", *message_decision.reasons],
            injected_disclosure=message_decision.injected_disclosure,
        )

policy_service = PolicyService()


def _int_env(name: str, default: int, minimum: int) -> int:
    raw_value = os.getenv(name, "").strip()
    if not raw_value:
        return default
    try:
        return max(int(raw_value), minimum)
    except ValueError:
        return default
