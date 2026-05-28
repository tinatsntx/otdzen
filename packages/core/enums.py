import enum


class FinanceMode(str, enum.Enum):
    CASH = "cash"
    FINANCE = "finance"
    LEASE = "lease"
    UNDECIDED = "undecided"


class RequestStatus(str, enum.Enum):
    SOURCING = "sourcing_candidates"
    NO_DEALER_COVERAGE = "needs_dealer_coverage"
    CONVERSATIONS_BOOTSTRAPPED = "conversations_bootstrapped"
    AWAITING_QUOTES = "awaiting_dealer_quotes"
    QUOTE_PARSED = "quote_parsed"
    QUOTE_VERIFIED = "quote_verified_or_low_confidence"
    COUNTER_RECOMMENDED = "counter_recommended"
    COUNTER_SENT = "counter_sent"
    AWAITING_RESPONSE = "awaiting_dealer_response"
    LEADERBOARD_UPDATED = "leaderboard_updated"
    BUYER_APPROVAL_NEEDED = "buyer_approval_needed"
    CLOSE_READY = "close_ready"
    COMPLETED = "completed"
    ABANDONED = "abandoned"


class ConversationChannel(str, enum.Enum):
    EMAIL = "email"
    WEBFORM = "webform"
    WEBCHAT = "webchat"
    SMS = "sms"
    VOICE = "voice"


class ConversationState(str, enum.Enum):
    DRAFT = "draft"
    ACTIVE = "active"
    PAUSED = "paused"
    DRAFTING = "drafting"
    AWAITING_DEALER = "awaiting_dealer"
    AWAITING_PARSE = "awaiting_parse"
    COUNTERING = "countering"
    AWAITING_BUYER = "awaiting_buyer"
    CLOSED = "closed"


class MessageDirection(str, enum.Enum):
    OUTBOUND = "outbound"
    INBOUND = "inbound"


class QuoteStatus(str, enum.Enum):
    DRAFT = "draft"
    PARSED = "parsed"
    NEEDS_CLARIFICATION = "needs_clarification"
    VERIFIED = "verified"
    REJECTED = "rejected"
    SUPERSEDED = "superseded"


class FeeLineType(str, enum.Enum):
    DOC = "doc"
    ADDON = "addon"
    TAX = "tax"
    REGISTRATION = "registration"
    REBATE = "rebate"
    FINANCE_CONDITION = "finance_condition"
    OTHER = "other"


class GateType(str, enum.Enum):
    DEPOSIT = "deposit"
    CREDIT_APP = "credit_app"
    TITLE_REGISTRATION = "title_registration"
    TRADE = "trade"
    CONTRACT = "contract"
    IDENTITY_RELEASE = "identity_release"
    UNSUPPORTED_SAVINGS_CLAIM = "unsupported_savings_claim"
    OUTBOUND_MESSAGE = "outbound_message"
    OTHER = "other"


class GateStatus(str, enum.Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"


class PolicyRuleSeverity(str, enum.Enum):
    BLOCK = "block"
    WARN = "warn"
    INJECT = "inject"


class ActorType(str, enum.Enum):
    BUYER = "buyer"
    SYSTEM = "system"
    DEALER = "dealer"
    OPERATOR = "operator"
    POLICY = "policy"
    PARSER = "parser"
    OIDC = "oidc"
    EMAIL_ADAPTER = "email_adapter"
