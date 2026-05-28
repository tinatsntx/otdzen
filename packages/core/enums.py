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


class ClosingDocumentType(str, enum.Enum):
    BUYERS_ORDER = "buyers_order"
    PURCHASE_WORKSHEET = "purchase_worksheet"
    RETAIL_INSTALLMENT_CONTRACT = "retail_installment_contract"
    LEASE_WORKSHEET = "lease_worksheet"
    DEALER_ADDENDUM = "dealer_addendum"
    CASH_DUE_SUMMARY = "cash_due_summary"
    FINAL_FEE_SHEET = "final_fee_sheet"
    TRADE_PAYOFF_SUMMARY = "trade_payoff_summary"
    OTHER = "other"


class ClosingAuditStatus(str, enum.Enum):
    UPLOADED = "uploaded"
    PARSED = "parsed"
    NEEDS_CLARIFICATION = "needs_clarification"
    DRIFT_DETECTED = "drift_detected"
    CLEAR = "clear"
    FAILED = "failed"


class ClosingDriftType(str, enum.Enum):
    TOTAL_DUE_CHANGED = "total_due_changed"
    CASH_DUE_CHANGED = "cash_due_changed"
    MONTHLY_PAYMENT_CHANGED = "monthly_payment_changed"
    APR_CHANGED = "apr_changed"
    TERM_CHANGED = "term_changed"
    DOWN_PAYMENT_CHANGED = "down_payment_changed"
    DOC_FEE_CHANGED = "doc_fee_changed"
    TAX_TITLE_REGISTRATION_CHANGED = "tax_title_registration_changed"
    ADD_ON_REINSERTED = "add_on_reinserted"
    NEW_FEE_ADDED = "new_fee_added"
    REBATE_REMOVED = "rebate_removed"
    FINANCE_TERMS_ON_CASH_DEAL = "finance_terms_on_cash_deal"
    TRADE_VALUE_CHANGED = "trade_value_changed"
    TRADE_PAYOFF_CHANGED = "trade_payoff_changed"
    WARRANTY_OR_PRODUCT_INSERTED = "warranty_or_product_inserted"
    CONTRACT_OR_SIGNATURE_REQUIRED = "contract_or_signature_required"
    DEPOSIT_OR_PAYMENT_REQUESTED = "deposit_or_payment_requested"
    TITLE_REGISTRATION_COMMITMENT = "title_registration_commitment"
    IDENTITY_OR_CREDIT_SENSITIVE = "identity_or_credit_sensitive"
    AMBIGUOUS_TERM = "ambiguous_term"
    OTHER = "other"


class ClosingDriftSeverity(str, enum.Enum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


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
