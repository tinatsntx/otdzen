from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any
from datetime import datetime
from packages.core.enums import FinanceMode, RequestStatus, QuoteStatus, FeeLineType

# Vehicle Requests
class VehicleRequestCreate(BaseModel):
    buyer_id: int
    year_range: str
    make: str
    model: str
    trim: str
    drivetrain: Optional[str] = None
    color_preferences: List[str] = Field(default_factory=list)
    option_constraints: List[str] = Field(default_factory=list)
    msrp_cap: float
    target_otd: float
    finance_mode: FinanceMode
    radius_miles: int

class VehicleRequestOut(VehicleRequestCreate):
    id: int
    status: RequestStatus
    
    class Config:
        from_attributes = True

# Quotes
class FeeLineOut(BaseModel):
    type: FeeLineType
    label: str
    amount: float
    is_mandatory: bool
    is_suspicious: bool

class QuoteParseResult(BaseModel):
    comparable_score: float
    parse_confidence: float
    out_the_door_total: float
    vehicle_price: Optional[float] = None
    dealer_discount: float = 0
    manufacturer_incentives: float = 0
    fees: List[FeeLineOut]
    is_ambiguous: bool

# Policies & Approvals
class PolicyEvalRequest(BaseModel):
    actor: str
    action_type: str
    target_id: str
    payload: Dict[str, Any]

class PolicyEvalResponse(BaseModel):
    allowed: bool
    gate_required: Optional[str] = None
    reason: Optional[str] = None
