import logging
import re
import os

from packages.schemas.core import PolicyEvalRequest, PolicyEvalResponse
from packages.db.models import GateType
from services.messaging.templates import disclosure_footer, disclosure_present

logger = logging.getLogger("otdzen.policy")

# Increment this whenever the outbound message rules or their interpretation
# changes. Persisting the version lets a buyer approval bind to the exact
# policy ruleset that evaluated the approved copy.
OUTBOUND_MESSAGE_POLICY_VERSION = "outbound-message-policy-v1"


MESSAGE_RULES: dict[GateType, tuple[str, ...]] = {
    GateType.DEPOSIT: (
        r"\bdeposit\b",
        r"\bdown payment\b",
        r"\bauthori[sz]e (?:a )?(?:payment|charge)\b",
        r"\bcharge (?:the )?(?:card|buyer)\b",
        r"\bnon[- ]refundable\b",
        r"\bplace a hold\b",
        r"\breserve the vehicle\b",
    ),
    GateType.CREDIT_APP: (
        r"\bcredit app\b",
        r"\bcredit application\b",
        r"\bsubmit (?:your )?credit\b",
        r"\bfinance application\b",
        r"\bsubmit (?:a )?(?:loan|lender) application\b",
    ),
    GateType.TITLE_REGISTRATION: (
        r"\btitle (?:application|paperwork|commitment|transfer)\b",
        r"\bregistration (?:application|paperwork|commitment|transfer)\b",
        r"\bregister (?:the )?vehicle\b",
        r"\bcommit(?:ting)? to (?:title|registration)\b",
        r"\btitle commitment\b",
        r"\bregistration commitment\b",
    ),
    GateType.CONTRACT: (
        r"\bsign (?:the )?(?:contract|paperwork|buyers order|buyer'?s order)\b",
        r"\bsignature required\b",
        r"\bbuyer signature\b",
        r"\bexecute (?:the )?contract\b",
        r"\bfinal paperwork\b",
        r"\baccept (?:the )?(?:contract|purchase order|buyers order|buyer'?s order)\b",
        r"\bsend (?:the )?purchase order\b",
        r"\bissue (?:the )?purchase order\b",
        r"\bpurchase order\b",
        r"\blegal commitment\b",
        r"\bbinding purchase\b",
    ),
    GateType.TRADE: (
        r"\btrade[- ]in\b",
        r"\btrade valuation\b",
        r"\bappraise your trade\b",
        r"\btransfer (?:the )?trade\b",
    ),
    GateType.IDENTITY_RELEASE: (
        r"\bdriver'?s license\b",
        r"\bphoto id\b",
        r"\bsocial security\b",
        r"\bproof of identity\b",
        r"\brelease (?:the )?(?:buyer'?s )?identity\b",
        r"\bsend (?:the )?(?:buyer'?s )?(?:id|identity)\b",
    ),
}

HUMAN_IMPERSONATION_PATTERNS = (
    r"\bi am (?:a )?human\b",
    r"\bnot (?:an? )?(?:bot|automated|ai)\b",
    r"\byour human negotiator\b",
    r"\bhuman agent\b",
    r"\breal person\b",
)

UNSUPPORTED_SAVINGS_PATTERNS = (
    r"\bguaranteed savings\b",
    r"\bguarantee(?:d)? (?:you )?save\b",
    r"\bsave \$?[0-9]",
    r"\blowest price\b",
    r"\bunbeatable\b",
)

BEST_DEAL_PATTERNS = (
    r"\bbest deal\b",
    r"\bbest offer\b",
    r"\bbest current offer\b",
    r"\bbeats? any quote\b",
)

BLOCKED_ACTION_TYPES = {
    "autonomous_voice",
    "voice_call",
    "human_impersonation",
    "pretend_human",
}

DIRECT_SEND_ACTION_TYPES = {
    "outbound_send",
    "dealer_send",
    "send_dealer_message",
    "send_message",
}

UNSUPPORTED_SAVINGS_ACTION_TYPES = {
    "unsupported_savings_claim",
    "unsupported_savings",
    "savings_claim",
    "guaranteed_savings_claim",
}


class PolicyService:
    def __init__(self):
        # Mock policy rules mapping action_type -> required GateType
        self.rules = {
            "credit_app": GateType.CREDIT_APP,
            "credit_application": GateType.CREDIT_APP,
            "submit_credit_app": GateType.CREDIT_APP,
            "submit_credit_application": GateType.CREDIT_APP,
            "lender_application": GateType.CREDIT_APP,
            "deposit": GateType.DEPOSIT,
            "authorize_deposit": GateType.DEPOSIT,
            "payment_authorization": GateType.DEPOSIT,
            "vehicle_hold": GateType.DEPOSIT,
            "payment_hold": GateType.DEPOSIT,
            "title_registration": GateType.TITLE_REGISTRATION,
            "title": GateType.TITLE_REGISTRATION,
            "registration": GateType.TITLE_REGISTRATION,
            "title_commitment": GateType.TITLE_REGISTRATION,
            "registration_commitment": GateType.TITLE_REGISTRATION,
            "title_transfer": GateType.TITLE_REGISTRATION,
            "registration_transfer": GateType.TITLE_REGISTRATION,
            "trade": GateType.TRADE,
            "trade_in": GateType.TRADE,
            "trade_transfer": GateType.TRADE,
            "trade_title_transfer": GateType.TRADE,
            "sign_contract": GateType.CONTRACT,
            "contract_acceptance": GateType.CONTRACT,
            "purchase_order": GateType.CONTRACT,
            "purchase_order_acceptance": GateType.CONTRACT,
            "buyer_order": GateType.CONTRACT,
            "buyers_order": GateType.CONTRACT,
            "signature": GateType.CONTRACT,
            "final_signature": GateType.CONTRACT,
            "legal_commitment": GateType.CONTRACT,
            "binding_commitment": GateType.CONTRACT,
            "reveal_identity": GateType.IDENTITY_RELEASE,
            "identity_release": GateType.IDENTITY_RELEASE,
            "identity_document": GateType.IDENTITY_RELEASE,
            "driver_license_release": GateType.IDENTITY_RELEASE,
        }

    def describe_rules(self) -> list[dict[str, str | None]]:
        return [
            {
                "code": "approval.credit_application",
                "title": "Credit applications need buyer approval",
                "severity": "block",
                "gate_type": GateType.CREDIT_APP.value,
                "description": "OTDZEN cannot submit credit or lender applications without explicit buyer approval.",
            },
            {
                "code": "approval.deposit_payment",
                "title": "Deposits and payments need buyer approval",
                "severity": "block",
                "gate_type": GateType.DEPOSIT.value,
                "description": "OTDZEN cannot authorize deposits, card charges, or payment holds without explicit buyer approval.",
            },
            {
                "code": "approval.title_registration",
                "title": "Title and registration commitments need buyer approval",
                "severity": "block",
                "gate_type": GateType.TITLE_REGISTRATION.value,
                "description": "OTDZEN cannot make DMV, title, or registration commitments for the buyer without approval.",
            },
            {
                "code": "approval.trade_contract",
                "title": "Trade, contract, and purchase commitments need buyer approval",
                "severity": "block",
                "gate_type": GateType.CONTRACT.value,
                "description": "Trade transfer decisions, buyer orders, contracts, and binding purchase obligations stay gated.",
            },
            {
                "code": "channel.email_first",
                "title": "Email-first, no autonomous voice",
                "severity": "block",
                "gate_type": None,
                "description": "Launch scope blocks autonomous voice outreach; outbound dealer actions use email/webform stubs.",
            },
            {
                "code": "identity.automated_agent_disclosure",
                "title": "Automated purchase agent disclosure",
                "severity": "inject",
                "gate_type": None,
                "description": "Outbound copy must disclose OTDZEN as an authorized automated purchase agent.",
            },
            {
                "code": "claims.no_unsupported_savings",
                "title": "No unsupported savings claims",
                "severity": "block",
                "gate_type": GateType.UNSUPPORTED_SAVINGS_CLAIM.value,
                "description": "Savings and best-deal claims require verified quote evidence.",
            },
        ]

    async def evaluate_action(self, request: PolicyEvalRequest) -> PolicyEvalResponse:
        """
        Evaluate if an outbound action or sensitive state change is allowed.
        """
        logger.info(f"Evaluating policy for {request.action_type} by {request.actor}")
        
        action_type = request.action_type.strip().lower()
        required_gate = self.rules.get(action_type)
        if action_type in BLOCKED_ACTION_TYPES:
            return PolicyEvalResponse(
                allowed=False,
                reason="Action is outside launch scope and cannot be approved for autonomous execution",
                severity="block",
                matched_terms=[action_type],
                blocked_terms=[action_type],
                reasons=["launch_scope_block"],
                audit_payload={"action_type": action_type},
            )

        if action_type in DIRECT_SEND_ACTION_TYPES:
            return PolicyEvalResponse(
                allowed=False,
                reason="ZenGuide cannot execute outbound dealer-facing sends directly",
                severity="block",
                matched_terms=[action_type],
                blocked_terms=[action_type],
                reasons=["no_direct_outbound_send"],
                audit_payload={"action_type": action_type},
            )

        if action_type in UNSUPPORTED_SAVINGS_ACTION_TYPES:
            return PolicyEvalResponse(
                allowed=False,
                gate_required=GateType.UNSUPPORTED_SAVINGS_CLAIM.value,
                reason="Unsupported savings claims are blocked until backed by verified quote evidence",
                severity="block",
                matched_terms=[action_type],
                blocked_terms=[action_type],
                reasons=["unsupported_savings_claim"],
                audit_payload={"action_type": action_type},
            )

        if not required_gate:
            # Safe by default if no restrictive rule exists
            return PolicyEvalResponse(allowed=True, audit_payload={"action_type": request.action_type})
            
        # In this MVP, we intercept any gated action and require explicit buyer approval.
        # We will create a "Pending Approval" (ApprovalGate mockup) conceptually,
        # but in the API we just return blocked. The calling code (main.py) will create the DB record.
        
        logger.warning(f"Action {action_type} blocked: requires gate {required_gate}")
        return PolicyEvalResponse(
            allowed=False, 
            requires_buyer_approval=True,
            gate_required=required_gate.value,
            reason=f"Requires buyer approval for: {required_gate.value}",
            reasons=[f"buyer_approval_required:{required_gate.value}"],
            matched_terms=[action_type],
            blocked_terms=[action_type],
            severity="block",
            audit_payload={"action_type": action_type, "gate_type": required_gate.value},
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
        verified_quote_available: bool = False,
        quote_data_available: bool = False,
    ) -> PolicyEvalResponse:
        normalized_channel = (channel or "email").strip().lower()
        normalized_subject = (subject or "").strip()
        normalized_body = (body or "").strip()
        if normalized_channel == "voice":
            return PolicyEvalResponse(
                allowed=False,
                reason="Autonomous voice outreach is outside OTDZEN launch scope",
                severity="block",
                matched_terms=["voice"],
                blocked_terms=["voice"],
                reasons=["no_autonomous_voice"],
                audit_payload={"channel": normalized_channel},
            )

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

        matched_human = [
            match.group(0)
            for pattern in HUMAN_IMPERSONATION_PATTERNS
            for match in re.finditer(pattern, message_text, flags=re.IGNORECASE)
        ]
        if matched_human:
            return PolicyEvalResponse(
                allowed=False,
                reason="Outbound messages may not imply OTDZEN is a human negotiator",
                severity="block",
                matched_terms=matched_human,
                blocked_terms=matched_human,
                reasons=["no_human_impersonation"],
                audit_payload={"channel": normalized_channel},
            )

        matched_savings = [
            match.group(0)
            for pattern in UNSUPPORTED_SAVINGS_PATTERNS
            for match in re.finditer(pattern, message_text, flags=re.IGNORECASE)
        ]
        if matched_savings:
            return PolicyEvalResponse(
                allowed=False,
                gate_required=GateType.UNSUPPORTED_SAVINGS_CLAIM.value,
                reason="Unsupported savings claims are blocked until backed by verified quote evidence",
                severity="block",
                matched_terms=matched_savings,
                blocked_terms=matched_savings,
                reasons=["unsupported_savings_claim"],
                audit_payload={"channel": normalized_channel, "verified_quote_available": verified_quote_available},
            )

        matched_best_deal = [
            match.group(0)
            for pattern in BEST_DEAL_PATTERNS
            for match in re.finditer(pattern, message_text, flags=re.IGNORECASE)
        ]
        if matched_best_deal and (not quote_data_available or not verified_quote_available):
            return PolicyEvalResponse(
                allowed=False,
                gate_required=GateType.UNSUPPORTED_SAVINGS_CLAIM.value,
                reason="Best-deal claims are blocked until verified quote data supports them",
                severity="block",
                matched_terms=matched_best_deal,
                blocked_terms=matched_best_deal,
                reasons=["best_deal_claim_requires_verified_quote"],
                audit_payload={
                    "channel": normalized_channel,
                    "quote_data_available": quote_data_available,
                    "verified_quote_available": verified_quote_available,
                },
            )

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
                    requires_buyer_approval=True,
                    gate_required=gate_type.value,
                    reason=f"Outbound send requests buyer approval for {gate_type.value.replace('_', ' ')}",
                    severity="block",
                    matched_terms=matched_terms,
                    blocked_terms=matched_terms,
                    reasons=[f"buyer_approval_required:{gate_type.value}"],
                    audit_payload={"channel": normalized_channel, "gate_type": gate_type.value},
                )

        if normalized_channel != "sms" and not disclosure_present(normalized_body):
            return PolicyEvalResponse(
                allowed=True,
                severity="inject",
                reasons=["disclosure_missing"],
                injected_disclosure=disclosure_footer(),
                audit_payload={"channel": normalized_channel},
            )

        return PolicyEvalResponse(
            allowed=True,
            severity="allow",
            reasons=["policy_passed"],
            audit_payload={"channel": normalized_channel},
        )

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
