import logging
import re

from packages.schemas.core import PolicyEvalRequest, PolicyEvalResponse
from packages.db.models import GateType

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
            matched_terms=[request.action_type],
        )

    async def evaluate_outbound_message(
        self,
        *,
        subject: str | None,
        body: str | None,
    ) -> PolicyEvalResponse:
        message_text = f"{subject or ''}\n{body or ''}".strip().lower()
        if not message_text:
            return PolicyEvalResponse(allowed=True, severity="allow")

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
                )

        return PolicyEvalResponse(allowed=True, severity="allow")

policy_service = PolicyService()
