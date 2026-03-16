import logging
from typing import Dict, Any, Optional
from packages.schemas.core import PolicyEvalRequest, PolicyEvalResponse
from packages.db.models import GateType

logger = logging.getLogger("otdzen.policy")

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
            reason=f"Requires buyer approval for: {required_gate.value}"
        )

policy_service = PolicyService()
