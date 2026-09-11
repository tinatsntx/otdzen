from __future__ import annotations

import asyncio
from collections import Counter
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from email.policy import default as email_default_policy
from email.parser import BytesParser
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import secrets
from typing import Any, NoReturn

from fastapi import (
    BackgroundTasks,
    Body,
    Depends,
    FastAPI,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import JSONResponse, RedirectResponse

from packages.core.enums import (
    ActorType,
    ClosingAuditStatus,
    ClosingDocumentType,
    ClosingDriftSeverity,
    ClosingDriftType,
    ConversationChannel,
    ConversationState,
    FinanceMode,
    FeeLineType,
    GateStatus,
    GateType,
    MessageDirection,
    QuoteStatus,
    RequestStatus,
)
from packages.core.local_market import normalize_market_city
from packages.core.time import utc_fromtimestamp, utc_now
from packages.core.us_states import normalize_us_state_code
from packages.db.database import AsyncSessionLocal, get_db
from packages.db.models import (
    ApprovalGate,
    Artifact,
    AuthenticatedWebhookReceipt,
    AutopilotActivationPayment,
    AutopilotActivationRequest,
    AutopilotApprovalDigest,
    AutopilotDealerTarget,
    AutopilotDealerTargetSet,
    AutopilotExecutionProviderApprovalEvidence,
    AutopilotNoopExecutionItem,
    AutopilotNoopExecutionReport,
    AutopilotOutreachRun,
    AutopilotPreLiveReleaseCandidateSnapshot,
    AutopilotPreflightReport,
    AutopilotTargetEnvelope,
    AutopilotTargetEnvelopeSet,
    AutomationRecoveryAction,
    AuditEvent,
    BenchmarkSnapshot,
    Buyer,
    BuyerCommunicationConsent,
    BuyerContactMethod,
    BuyerIdentityVerification,
    ClosingAudit,
    ClosingDriftItem,
    ContactDiscoveryAttempt,
    ContactEvidence,
    Conversation,
    DealerEventTag,
    Dealer,
    DealerContactPoint,
    EmailDeliveryEvent,
    FeeLine,
    InventorySnapshot,
    InventorySource,
    InventoryUnit,
    LaunchInterest,
    LaunchInterestEvidenceSnapshot,
    LaunchInterestReleaseCandidateBundle,
    MaskedNumberBinding,
    MarketComparableSet,
    Message,
    MessageAttachment,
    OperatorUser,
    OutreachHook,
    Purchase,
    Quote,
    RouteStrategy,
    SmsBridgeState,
    SourcingJob,
    VehicleRequest,
    VoiceCallAttempt,
    VoiceRelayNonce,
    WebchatTranscript,
    WebformAttempt,
    WebformRecipe,
)
from packages.schemas.core import (
    ApprovalDecisionRequest,
    AutopilotActivationListItemOut,
    AutopilotActivationCheckoutOut,
    AutopilotActivationCheckoutRequest,
    AutopilotCompActivationRequest,
    AutopilotActivationPaymentGateOut,
    AutopilotActivationRequestOut,
    AutopilotActivationSummaryOut,
    AutopilotActivationStatusOut,
    AutopilotAuthorizationOut,
    AutopilotDealerTargetOut,
    AutopilotDealerTargetSetReviewOut,
    AutopilotDealerTargetSetOut,
    AutopilotExecutionReadinessOut,
    AutopilotExecutionProviderApprovalEvidenceCreateRequest,
    AutopilotExecutionProviderApprovalEvidenceListOut,
    AutopilotExecutionProviderApprovalEvidenceOut,
    AutopilotExecutionProviderApprovalPacketListOut,
    AutopilotExecutionProviderApprovalPacketOut,
    AutopilotExecutionProviderApprovalValidationListOut,
    AutopilotExecutionProviderApprovalValidationOut,
    AutopilotExecutionProviderRegistryOut,
    AutopilotExecutionProviderResultOut,
    AutopilotExecutionProviderValidateRequest,
    AutopilotEvidencePackOut,
    AutopilotFinalOutreachReadinessOut,
    AutopilotLaunchEligibilityDecisionOut,
    AutopilotLaunchEligibilityEvaluateRequest,
    AutopilotLaunchEligibilityRuleOut,
    AutopilotNoopExecutionItemOut,
    AutopilotNoopExecutionReportOut,
    AutopilotOutreachRunCancelRequest,
    AutopilotOutreachRunLifecycleOut,
    AutopilotOutreachPlanDealerOut,
    AutopilotOutreachPlanOut,
    AutopilotKickoffPlanOut,
    AutopilotOutreachRunOut,
    AutopilotQuoteYieldSummaryOut,
    AutopilotOutreachRunStageOut,
    AutopilotPreLiveRunbookOut,
    AutopilotPreLiveReleaseCandidateSnapshotDriftOut,
    AutopilotPreLiveReleaseCandidateSnapshotListOut,
    AutopilotPreLiveReleaseCandidateSnapshotOut,
    AutopilotPreflightReportOut,
    AutopilotPreflightRunOut,
    AutopilotReadinessOut,
    AutopilotStripeWebhookOut,
    AutopilotIdentityGateOut,
    AutopilotInternalCanaryPlanRequest,
    AutopilotTargetEnvelopeOut,
    AutopilotTargetEnvelopeReviewOut,
    AutopilotTargetEnvelopeSetOut,
    AutomationHealthOut,
    AutomationRecoveryActionOut,
    AutomationRecoveryExecuteRequest,
    AutomationRecoveryPlanRequest,
    BuyerLoginRequest,
    BuyerPasswordResetConfirmRequest,
    BuyerPasswordResetRequest,
    BuyerPhoneContactMethodOut,
    BuyerPhoneContactMethodRequest,
    BuyerRegisterRequest,
    BuyerSmsConsentOut,
    BuyerSmsConsentRequest,
    BootstrapInventoryHookRequest,
    ClosingAuditAcknowledgeRequest,
    ClosingAuditClarificationRequest,
    ClosingAuditOut,
    ClosingDriftItemOut,
    ConversationBootstrapRequest,
    ContactDiscoveryRunRequest,
    InventoryCandidateOut,
    MarketComparableCreate,
    MarketComparableSetOut,
    MaskedNumberAllocateRequest,
    OidcAuthorizationCodeRequest,
    OidcAuthorizeRequest,
    OutreachHookOut,
    PublicQuoteAuditOut,
    RouteStrategySelectRequest,
    ComputeTargetPriceRequest,
    ComputeTargetPriceResponse,
    CheckoutSessionCreateRequest,
    CheckoutSessionOut,
    PricePlanOut,
    PolicyEvalRequest,
    ProductEventSummaryOut,
    PurchaseOut,
    PurchaseStripeWebhookOut,
    QuoteParseResult,
    LaunchInterestCreate,
    LaunchInterestEvidenceSnapshotListOut,
    LaunchInterestEvidenceSnapshotOut,
    LaunchInterestListOut,
    LaunchInterestOut,
    LaunchInterestQueueItemOut,
    LaunchInterestReleaseCandidateBundleListOut,
    LaunchInterestReleaseCandidateBundleOut,
    LaunchInterestSummaryOut,
    LaunchInterestUpdateRequest,
    ResolveMsrpRequest,
    ResolveMsrpResponse,
    ResolveVehicleRequest,
    ResolveVehicleResponse,
    RequestCoverageOut,
    VehicleCatalogOptionsOut,
    VehiclePricingGuidanceOut,
    VehicleRequestCreate,
    VehicleRequestPatch,
    SourcingJobCreate,
    SourcingJobOut,
    StripeIdentityStatusOut,
    StripeIdentityVerificationSessionOut,
    StripeIdentityVerificationSessionRequest,
    StripeIdentityWebhookOut,
    WebformPrepareRequest,
    WebformRecipeCreate,
    WebformSubmitRequest,
)
from services.analytics.autopilot_outcomes import build_autopilot_quote_yield_summary
from services.analytics.events import build_product_event_summary, record_product_event
from services.orchestrator.autopilot_activation import (
    build_autopilot_kickoff_draft,
    build_autopilot_kickoff_plan,
)
from services.orchestrator.autopilot_approval_digest import (
    AUTOPILOT_DISPATCH_APPROVAL_KIND,
    AUTOPILOT_DISPATCH_APPROVAL_METADATA_KEY,
    AutopilotApprovalDigestError,
    approval_envelope_from_records,
    approval_scope_from_records,
    autopilot_approval_digest_record_values,
    build_autopilot_approval_digest,
    validate_persisted_autopilot_approval_digest,
)
from services.orchestrator.autopilot_dispatch_executor import (
    AutopilotDispatchBlocked,
    execute_autopilot_run,
)
from services.orchestrator.autopilot_internal_canary import (
    AutopilotInternalCanaryError,
    prepare_internal_canary_contact_and_draft,
    prepare_internal_canary_target_plan,
)
from services.orchestrator.live_execution_providers import (
    AUTOPILOT_STUB_PROVIDER_NAMES,
    LiveExecutionProviderBlocked,
    requested_autopilot_execution_provider,
    resolve_autopilot_execution_transport,
)
from services.automation.health import ChannelRuntimeConfig, build_automation_health
from services.automation.recovery import (
    build_recovery_plan,
    create_or_get_recovery_action,
    recovery_plan_payload,
    serialize_recovery_action,
)
from services.api.audit import (
    record_audit_event,
    record_request_audit_event,
    serialize_audit_event,
)
from services.observability import init_sentry
from services.api.buyer_accounts import (
    authenticate_buyer,
    create_buyer_account,
    normalize_buyer_email,
    password_auth_allowed,
    password_signup_allowed,
    serialize_buyer,
)
from services.api.apple_auth import (
    APPLE_OAUTH_COOKIE,
    authenticate_apple_callback,
    build_apple_authorization_url,
    clear_apple_oauth_state_cookie,
    create_apple_oauth_state,
    parse_apple_user_profile,
    read_apple_oauth_state,
    set_apple_oauth_state_cookie,
)
from services.api.google_auth import (
    GOOGLE_OAUTH_COOKIE,
    authenticate_google_callback,
    assert_auth_origin_allowed,
    build_google_authorization_url,
    buyer_from_session_cookie,
    clear_buyer_session_cookie,
    clear_google_oauth_state_cookie,
    create_google_oauth_state,
    frontend_redirect_path,
    frontend_url,
    read_google_oauth_state,
    set_buyer_session_cookie,
    set_google_oauth_state_cookie,
)
from services.api.internal_records import (
    is_internal_buyer_record,
    is_internal_comp_buyer_record,
    is_internal_dealer_record,
)
from services.api.oidc import (
    OIDCAuthenticationError,
    OIDCConfigurationError,
    authenticate_oidc_authorization_code,
    build_authorization_url,
    buyer_for_oidc_claims,
)
from services.api.operator_accounts import (
    authenticate_operator_user,
    hash_operator_password,
    normalize_operator_email,
    serialize_operator_user,
    sync_operator_users_from_env,
    verify_operator_password_hash,
)
from services.api.password_reset import (
    create_password_reset_token,
    password_reset_token_matches_buyer,
    read_password_reset_token,
    send_password_reset_email,
)
from services.api.subscriber_notifications import (
    notify_new_subscriber,
    subscriber_alerts_enabled,
)
from services.api.security import (
    ApiAccessMiddleware,
    RateLimitMiddleware,
    SecurityHeadersMiddleware,
    get_allowed_hosts,
    get_allowed_origins,
)
from services.billing.membership import (
    count_active_requests_for_buyer,
    get_buyer_membership_plan,
)
from services.billing.autopilot_activation import (
    AutopilotCompActivationError,
    apply_stripe_autopilot_activation_webhook_event,
    autopilot_stripe_config,
    create_autopilot_activation_checkout,
    ensure_autopilot_activation_payment,
    get_autopilot_activation_payment,
    is_internal_comp_activation_payment,
    issue_internal_comp_autopilot_activation,
    payment_event_payload,
    payment_gate_summary,
    verify_stripe_webhook_signature,
)
from services.billing.checkout import (
    CheckoutConflictError,
    CheckoutError,
    CheckoutProviderError,
    CheckoutUnavailableError,
    apply_stripe_checkout_event,
    checkout_config,
    create_checkout_session,
    get_buyer_purchase,
    package_checkout_buyer_allowed,
    package_checkout_rollout_mode,
    serialize_purchase,
)
from services.billing.entitlements import (
    CAPABILITY_AUTOPILOT_REQUEST,
    CAPABILITY_CLOSING_SHIELD,
    CAPABILITY_DOCUMENT_SCAN,
    CAPABILITY_VEHICLE_WORKSPACE,
    EntitlementDeniedError,
    EntitlementError,
    EntitlementExhaustedError,
    consume_entitlement,
    resolve_entitlement,
)
from services.catalog.vehicle_catalog import vehicle_catalog_service
from services.identity.stripe_identity import (
    apply_stripe_identity_webhook_event,
    create_or_reuse_identity_verification_session,
    default_identity_return_url,
    get_autopilot_activation_for_identity_gate,
    get_identity_verification,
    get_sms_consent,
    identity_gate_summary,
    record_buyer_sms_message,
    record_sms_consent_decision,
    refresh_identity_verification_from_stripe,
    stripe_identity_config,
    upsert_buyer_phone_contact_method,
)
from services.evaluation.benchmarking import (
    DealCandidate,
    BenchmarkSnapshotValues,
    build_benchmark_snapshot,
)
from services.ingest.artifacts import artifact_size_limit_bytes, prepare_artifact
from services.ingest.artifact_storage import load_artifact_blob, persist_artifact_blob
from services.ingest.parser import (
    llm_parser_enabled,
    llm_parser_has_api_key,
    llm_parser_model,
    llm_parser_requested,
    parse_quote_text,
)
from services.ingest.public_audit import build_public_quote_audit
from services.ingest.public_audit_store import (
    attach_public_audit_to_request,
    build_public_audit_session_id,
    find_public_audit_imported_request,
    load_public_audit_snapshot,
    persist_public_audit_artifact,
)
from services.ingest.persistence import persist_quote_parse
from services.ingest.quote_review import (
    determine_missing_quote_items,
    message_needs_clarification,
    request_vehicle_label,
)
from services.inventory.sourcing import inventory_sourcing_service
from services.messaging.adapter import email_adapter
from services.messaging.buyer_notifications import (
    enqueue_new_quote_notification,
    enqueue_pending_approval_notification,
)
from services.messaging.dealer_tags import (
    dealer_tag_definition,
    detect_dealer_tags,
    pick_reply_driving_tag,
    render_dealer_tag_follow_up,
)
from services.messaging.email_renderer import render_freeform_html_fallback
from services.messaging.email_threading import build_outbound_thread_headers
from services.messaging.routing import (
    find_recipe_for_contact_point,
    seed_contact_points_for_dealer,
    select_route_strategy,
)
from services.messaging.sms_bridge import (
    allocate_masked_number_binding,
    bootstrap_email_handoff_from_bridge,
    ensure_email_contact_point,
    ensure_sms_contact_point,
    get_or_create_sms_bridge_state,
    normalize_sms_phone,
    parse_sms_bridge_entities,
    release_masked_number_binding,
)
from services.messaging.sms_consent import (
    SMS_OPT_IN_TEXT,
    SMS_OPT_IN_TEXT_VERSION,
    client_ip_from_request,
    sanitize_source_path,
    user_agent_from_request,
)
from services.messaging.twilio_gateway import (
    cancel_outbound_voice_call,
    conversation_relay_enabled,
    conversation_relay_ws_url,
    messaging_response_xml,
    public_webhook_url,
    send_outbound_sms,
    send_outbound_voice_call,
    sms_status_callback_url,
    twilio_messaging_service_sid,
    twilio_outbound_configured,
    twilio_phone_number,
    twilio_phone_number_sid,
    twilio_validate_signature,
    twilio_voice_enabled,
    twilio_voice_number,
    twilio_voice_outbound_configured,
    twilio_webhook_base_url,
    validate_webhook_request,
    validate_websocket_request,
    voice_ai_response_xml,
    voice_fallback_response_xml,
    voice_hangup_response_xml,
    voice_inbound_response_xml,
    voice_outbound_fallback_response_xml,
    voice_outbound_relay_response_xml,
    voice_say_preview_response_xml,
)
from services.messaging.voice_agent import (
    VoiceRelaySession,
    extract_voice_structured_result,
    normalize_voice_contact_email,
    normalize_voice_phone,
    stream_inbound_voice_reply,
    run_voice_response_with_deadline,
    stream_voice_reply,
    voice_business_hours_open,
    voice_cooldown_seconds,
    voice_terminal_end_delay_seconds,
    voicemail_drop_enabled,
)
from services.messaging.threading import (
    extract_thread_headers,
    match_conversation_for_inbound,
)
from services.messaging.templates import (
    OUTBOUND_TEMPLATE_VERSION,
    ensure_disclosure,
    render_agent_identity_response,
    render_contact_discovery_request,
    render_clarification_request,
    render_initial_quote_request,
)
from services.messaging.inventory_hooks import generate_inventory_outreach_hook
from services.messaging.webchat_discovery import (
    contact_discovery_url_safety_reason,
    evaluate_email_trust,
    increment_metric,
    metric_snapshot,
    normalize_contact_discovery_navigation_url,
    run_contact_discovery_browser,
)
from services.messaging.webchat_discovery.controls import (
    contact_discovery_canary_enabled,
    contact_discovery_chat_first_enabled,
    contact_discovery_chat_fallback_enabled,
    contact_discovery_cooldown_until as contact_discovery_cooldown_deadline,
    contact_discovery_kill_switch_enabled,
    contact_discovery_max_chat_turns,
    contact_discovery_min_attempts_before_email_fallback,
    contact_discovery_rep_chat_enabled,
    contact_discovery_reply_timeout_seconds,
    contact_discovery_trust_threshold,
    contact_discovery_widget_wait_seconds,
)
from services.messaging.webchat_discovery.models import (
    BrowserDiscoveryResult,
    CONTACT_DISCOVERY_CHAT_ENGAGED,
    CONTACT_DISCOVERY_CAPTCHA_BLOCKED,
    CONTACT_DISCOVERY_FAILURE_STATUSES,
    CONTACT_DISCOVERY_FOUND_EMAIL,
    CONTACT_DISCOVERY_POLICY_BLOCKED,
    CONTACT_DISCOVERY_REQUIRES_LOGIN,
    CONTACT_DISCOVERY_WIDGET_LOAD_TIMEOUT,
)
from services.messaging.webforms import (
    build_webform_submission_payload,
    execute_webform_recipe,
)
from services.closing.audit import audit_closing_terms, closing_audit_from_payload
from services.orchestrator.autopilot_evidence import build_autopilot_evidence_pack
from services.orchestrator.autopilot_execution_readiness import (
    build_autopilot_execution_readiness,
    evaluate_autopilot_final_outreach_readiness,
)
from services.orchestrator.autopilot_noop_execution import (
    AutopilotNoopExecutionError,
    AutopilotNoopExecutionNotFound,
    latest_autopilot_noop_execution_report_for_run,
    load_autopilot_noop_execution_items,
    noop_execution_event_payload,
    run_autopilot_noop_execution,
)
from services.orchestrator.autopilot_pre_live_runbook import (
    build_autopilot_pre_live_runbook,
)
from services.orchestrator.autopilot_pre_live_snapshot import (
    build_pre_live_release_candidate_snapshot_drift,
    create_pre_live_release_candidate_snapshot,
    list_pre_live_release_candidate_snapshots,
    serialize_pre_live_release_candidate_snapshot,
)
from services.orchestrator.execution_provider import (
    EXECUTION_PROVIDER_CONTRACT_VERSION,
    ExecutionProviderRequest,
    execute_execution_provider,
    list_execution_provider_capabilities,
)
from services.orchestrator.execution_provider_manifest import (
    EXECUTION_PROVIDER_APPROVAL_APPROVED,
    EXECUTION_PROVIDER_APPROVAL_EVIDENCE_ALLOWED_STATUSES,
    EXECUTION_PROVIDER_APPROVAL_PACKET_VERSION,
    EXECUTION_PROVIDER_APPROVAL_VALIDATION_VERSION,
    EXECUTION_PROVIDER_MANIFEST_VERSION,
    get_execution_provider_approval_packet,
    list_execution_provider_approval_packets,
    list_execution_provider_approval_validations,
    normalize_manifest_provider_name,
    validate_execution_provider_approval_packet,
)
from services.orchestrator.autopilot_envelopes import (
    AutopilotEnvelopeError,
    build_autopilot_target_envelope_set,
    latest_autopilot_target_envelope_set_for_target_set,
    load_autopilot_target_envelopes,
)
from services.orchestrator.autopilot_readiness import (
    AutopilotReadinessSignals,
    evaluate_autopilot_readiness,
)
from services.orchestrator.autopilot_targeting import (
    AutopilotTargetingError,
    build_autopilot_dealer_target_set,
    latest_autopilot_dealer_target_set_for_run,
    load_autopilot_dealer_targets,
)
from services.orchestrator.counter import evaluate_quote_and_draft_counter
from services.orchestrator.sourcing import (
    bootstrap_pending_requests_for_dealer,
    bootstrap_email_conversation_for_request_dealer,
    build_request_dealer_coverage,
    brand_matches_make,
    DealerCoverageSummary,
    dealer_distance_miles,
    dealer_within_search_area,
    load_pending_contact_discovery_candidates,
    resolve_request_purchase_state,
    source_dealers_for_request,
    summarize_request_dealer_coverage,
)
from services.policy.middleware import policy_service
from services.policy.launch_eligibility import (
    AUTOPILOT_DRAFT_REVIEW_CHANNEL,
    AUTOPILOT_DRAFT_REVIEW_DISCLOSURE_VERSION,
    AutopilotLaunchEligibilityDecision,
    evaluate_autopilot_launch_eligibility,
    list_autopilot_launch_eligibility_rules,
    serialize_launch_eligibility_rule,
)
from services.pricing.clean_otd import QuoteFinancials, quote_financials_from_models
from services.pricing.intelligence import (
    build_request_price_plan,
    compute_target_payload,
    recompute_quote_target,
    resolve_msrp_payload,
    resolve_vehicle_payload,
)
from services.pricing.market_gap import compute_market_comparable_set
from services.pricing.intake_guidance import intake_pricing_guidance_service
from services.pricing.money import cents_to_float


logger = logging.getLogger("otdzen.api")
_imap_poller_task: asyncio.Task[None] | None = None
_outbound_retry_task: asyncio.Task[None] | None = None


async def _start_background_workers() -> None:
    global _imap_poller_task, _outbound_retry_task
    if (
        _imap_poller_task is None
        and background_workers_enabled()
        and email_adapter.imap_enabled
    ):
        _imap_poller_task = asyncio.create_task(imap_polling_loop())
    if (
        _outbound_retry_task is None
        and background_workers_enabled()
        and email_adapter.is_configured()
    ):
        _outbound_retry_task = asyncio.create_task(outbound_retry_loop())


async def _stop_background_workers() -> None:
    global _imap_poller_task, _outbound_retry_task
    if _imap_poller_task is not None:
        _imap_poller_task.cancel()
        try:
            await _imap_poller_task
        except asyncio.CancelledError:
            pass
        finally:
            _imap_poller_task = None
    if _outbound_retry_task is not None:
        _outbound_retry_task.cancel()
        try:
            await _outbound_retry_task
        except asyncio.CancelledError:
            pass
        finally:
            _outbound_retry_task = None


@asynccontextmanager
async def app_lifespan(_app: FastAPI):
    await _start_background_workers()
    try:
        yield
    finally:
        await _stop_background_workers()


init_sentry("api")

app = FastAPI(
    title="OTDZEN API",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
    lifespan=app_lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_allowed_origins(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=[
        "Content-Type",
        "Authorization",
        "X-OTDZEN-Internal-Key",
        "X-OTDZEN-Webhook-Secret",
        "X-OTDZEN-Buyer-Id",
        "X-OTDZEN-Buyer-Email",
        "X-OTDZEN-Buyer-Name",
        "X-OTDZEN-Buyer-Session-Version",
        "X-OTDZEN-Operator-Email",
        "X-OTDZEN-Operator-Name",
        "X-OTDZEN-Operator-Role",
        "X-OTDZEN-Operator-Session-Version",
    ],
)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=get_allowed_hosts())
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(RateLimitMiddleware)
app.add_middleware(ApiAccessMiddleware)


BUYER_ID_HEADER = "x-otdzen-buyer-id"
BUYER_EMAIL_HEADER = "x-otdzen-buyer-email"
BUYER_NAME_HEADER = "x-otdzen-buyer-name"
BUYER_SESSION_VERSION_HEADER = "x-otdzen-buyer-session-version"
OPERATOR_EMAIL_HEADER = "x-otdzen-operator-email"
OPERATOR_NAME_HEADER = "x-otdzen-operator-name"
OPERATOR_ROLE_HEADER = "x-otdzen-operator-role"
OPERATOR_SESSION_VERSION_HEADER = "x-otdzen-operator-session-version"
LAUNCH_PRICING_PATH = (
    Path(__file__).resolve().parents[2] / "packages" / "core" / "launch_pricing.json"
)
LAUNCH_INTEREST_CONFIRMATION_MESSAGE = (
    "You're on the founding access list. No payment was collected. "
    "No subscription was started. We'll email you when this package is ready."
)
LAUNCH_INTEREST_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
LAUNCH_INTEREST_OPERATOR_EMAIL_RE = re.compile(
    r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b"
)
LAUNCH_INTEREST_OPERATOR_PHONE_RE = re.compile(
    r"(?<!\w)(?:\+?1[\s.-]?)?(?:\(?\d{3}\)?[\s.-]?)\d{3}[\s.-]?\d{4}(?!\w)"
)
LAUNCH_INTEREST_OPERATOR_ZIP_RE = re.compile(r"\b\d{5}(?:-\d{4})?\b")
LAUNCH_INTEREST_ALLOWED_STATUSES = {
    "new",
    "reviewed",
    "invited",
    "waitlisted",
    "archived",
}
LAUNCH_INVITE_APPROVAL_ALLOWED_STATUSES = {
    "not_reviewed",
    "approved_for_future_send",
    "needs_revision",
    "blocked",
}
LAUNCH_INTEREST_INTERNAL_NOTE_MAX_LENGTH = 2000
LAUNCH_INVITE_APPROVAL_NOTE_MAX_LENGTH = 1000
LAUNCH_INTEREST_READINESS_SIGNAL_SCORE = 20
LAUNCH_INTEREST_READINESS_READY_SCORE = 100


def package_entitlement_enforcement_enabled(
    *,
    buyer_id: int | None = None,
) -> bool:
    explicitly_enabled = os.getenv(
        "OTDZEN_PACKAGE_ENTITLEMENT_ENFORCEMENT_ENABLED",
        "",
    ).strip().lower() in {"1", "true", "yes", "on"}
    if not explicitly_enabled:
        return False
    configured_rollout_mode = os.getenv(
        "OTDZEN_PACKAGE_ENTITLEMENT_ROLLOUT_MODE"
    )
    if configured_rollout_mode is None:
        config = checkout_config()
        if config.mode == "disabled":
            return False
        rollout_mode = package_checkout_rollout_mode(config)
        canary_allowed = (
            buyer_id is not None
            and package_checkout_buyer_allowed(buyer_id, config=config)
        )
    else:
        normalized_rollout_mode = configured_rollout_mode.strip().lower()
        rollout_mode = (
            normalized_rollout_mode
            if normalized_rollout_mode in {"disabled", "canary", "public"}
            else "disabled"
        )
        entitlement_canary_ids = os.getenv(
            "OTDZEN_PACKAGE_ENTITLEMENT_CANARY_BUYER_IDS",
            os.getenv("OTDZEN_PACKAGE_CHECKOUT_CANARY_BUYER_IDS", ""),
        )
        canary_allowed = buyer_id is not None and str(buyer_id) in {
            value.strip()
            for value in entitlement_canary_ids.split(",")
            if value.strip().isdigit() and int(value.strip()) > 0
        }
    if rollout_mode == "public":
        return True
    return rollout_mode == "canary" and canary_allowed


def _raise_entitlement_http_error(exc: EntitlementError) -> NoReturn:
    status_code = (
        402
        if isinstance(exc, (EntitlementDeniedError, EntitlementExhaustedError))
        else 409
    )
    raise HTTPException(
        status_code=status_code,
        detail={
            "code": exc.code,
            "message": str(exc),
        },
    ) from exc


async def require_package_entitlement(
    db: AsyncSession,
    *,
    buyer_id: int,
    capability: str,
    vehicle_request_id: int | None = None,
) -> None:
    if not package_entitlement_enforcement_enabled(buyer_id=buyer_id):
        return
    resolution = await resolve_entitlement(
        db,
        buyer_id=buyer_id,
        capability=capability,
        vehicle_request_id=vehicle_request_id,
    )
    if resolution.purchase is None:
        _raise_entitlement_http_error(
            EntitlementDeniedError("A qualifying paid purchase is required")
        )
    if not resolution.enabled:
        _raise_entitlement_http_error(
            EntitlementExhaustedError(
                f"{capability} entitlement has been exhausted"
            )
        )


async def consume_package_entitlement(
    db: AsyncSession,
    *,
    buyer_id: int,
    capability: str,
    idempotency_key: str,
    vehicle_request_id: int | None,
    resource_type: str,
    resource_id: str,
) -> None:
    if not package_entitlement_enforcement_enabled(buyer_id=buyer_id):
        return
    try:
        await consume_entitlement(
            db,
            buyer_id=buyer_id,
            capability=capability,
            idempotency_key=idempotency_key,
            vehicle_request_id=vehicle_request_id,
            resource_type=resource_type,
            resource_id=resource_id,
        )
    except EntitlementError as exc:
        _raise_entitlement_http_error(exc)


def background_workers_enabled() -> bool:
    return os.getenv("OTDZEN_DISABLE_BACKGROUND_WORKERS", "").strip().lower() not in {
        "1",
        "true",
        "yes",
    }


def outbound_retry_seconds() -> int:
    raw_value = os.getenv("OTDZEN_OUTBOUND_RETRY_SECONDS", "").strip()
    if raw_value:
        try:
            return max(int(raw_value), 15)
        except ValueError:
            pass
    return 60


def load_public_launch_package_ids() -> set[str]:
    try:
        payload = json.loads(LAUNCH_PRICING_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        logger.exception(
            "Unable to load canonical launch pricing from %s", LAUNCH_PRICING_PATH
        )
        return set()

    package_ids: set[str] = set()
    for package in payload.get("packages", []):
        if not isinstance(package, dict):
            continue
        package_id = str(package.get("id") or "").strip()
        if package_id:
            package_ids.add(package_id)
    return package_ids


def normalize_launch_interest_text(value: str | None, *, max_length: int) -> str | None:
    normalized = " ".join((value or "").strip().split())
    if not normalized:
        return None
    return normalized[:max_length]


def valid_launch_interest_email(value: str) -> bool:
    return bool(LAUNCH_INTEREST_EMAIL_RE.match(value))


def launch_interest_status(value: str | None) -> str:
    normalized = str(value or "").strip().lower()
    if normalized in LAUNCH_INTEREST_ALLOWED_STATUSES:
        return normalized
    return "new"


def require_launch_interest_status(value: str | None) -> str:
    normalized = str(value or "").strip().lower()
    if normalized not in LAUNCH_INTEREST_ALLOWED_STATUSES:
        raise HTTPException(status_code=422, detail="Unknown launch interest status")
    return normalized


def launch_invite_approval_status(value: str | None) -> str:
    normalized = str(value or "").strip().lower()
    if normalized in LAUNCH_INVITE_APPROVAL_ALLOWED_STATUSES:
        return normalized
    return "not_reviewed"


def require_launch_invite_approval_status(value: str | None) -> str:
    normalized = str(value or "").strip().lower()
    if normalized not in LAUNCH_INVITE_APPROVAL_ALLOWED_STATUSES:
        raise HTTPException(
            status_code=422, detail="Unknown launch invite approval status"
        )
    return normalized


def normalize_launch_interest_internal_note(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = value.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized:
        return None
    if len(normalized) > LAUNCH_INTEREST_INTERNAL_NOTE_MAX_LENGTH:
        raise HTTPException(status_code=422, detail="Internal note is too long")
    return normalized


def normalize_launch_invite_approval_note(value: str | None) -> str | None:
    if value is None:
        return None
    normalized = value.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not normalized:
        return None
    if len(normalized) > LAUNCH_INVITE_APPROVAL_NOTE_MAX_LENGTH:
        raise HTTPException(status_code=422, detail="Invite approval note is too long")
    return normalized


def redact_launch_interest_operator_text(
    value: str | None, *, max_length: int
) -> str | None:
    normalized = normalize_launch_interest_text(value, max_length=max_length * 2)
    if not normalized:
        return None
    redacted = LAUNCH_INTEREST_OPERATOR_EMAIL_RE.sub("[redacted email]", normalized)
    redacted = LAUNCH_INTEREST_OPERATOR_PHONE_RE.sub("[redacted phone]", redacted)
    redacted = LAUNCH_INTEREST_OPERATOR_ZIP_RE.sub("[redacted ZIP]", redacted)
    redacted = " ".join(redacted.split())
    return redacted[:max_length] if redacted else None


def strip_launch_interest_sensitive_text(
    value: str | None, *, max_length: int
) -> str | None:
    normalized = normalize_launch_interest_text(value, max_length=max_length * 2)
    if not normalized:
        return None
    stripped = LAUNCH_INTEREST_OPERATOR_EMAIL_RE.sub("", normalized)
    stripped = LAUNCH_INTEREST_OPERATOR_PHONE_RE.sub("", stripped)
    stripped = LAUNCH_INTEREST_OPERATOR_ZIP_RE.sub("", stripped)
    stripped = " ".join(stripped.split())
    return stripped[:max_length] if stripped else None


def launch_interest_location_kind(value: str) -> str:
    normalized = value.strip()
    digits = "".join(char for char in normalized if char.isdigit())
    if len(digits) >= 5:
        return "zip"
    if len(normalized) == 2 and normalized.isalpha():
        return "state"
    return "region"


def mask_launch_interest_email(value: str | None) -> str:
    normalized = normalize_buyer_email(value or "")
    local_part, separator, domain = normalized.partition("@")
    if not separator or not local_part or not domain:
        return "redacted"
    return f"{local_part[0]}***@{domain}"


def launch_interest_location_summary(value: str | None) -> dict[str, str | None]:
    normalized = " ".join((value or "").strip().split())
    if not normalized:
        return {
            "state": None,
            "zip_prefix": None,
            "location_label": "Unknown",
            "bucket": "Unknown",
        }

    state = normalize_us_state_code(normalized)
    if state:
        return {
            "state": state,
            "zip_prefix": None,
            "location_label": state,
            "bucket": state,
        }

    digits = "".join(char for char in normalized if char.isdigit())
    if len(digits) >= 3:
        zip_prefix = f"{digits[:3]}**"
        return {
            "state": None,
            "zip_prefix": zip_prefix,
            "location_label": f"ZIP {zip_prefix}",
            "bucket": f"ZIP {zip_prefix}",
        }

    return {
        "state": None,
        "zip_prefix": None,
        "location_label": "Provided",
        "bucket": "Provided",
    }


def launch_interest_timing_bucket(value: str | None) -> str:
    normalized = normalize_launch_interest_text(value, max_length=80)
    if not normalized:
        return "Not specified"

    lower = normalized.lower()
    if any(
        token in lower
        for token in (
            "this month",
            "asap",
            "immediate",
            "right now",
            "today",
            "this week",
            "next week",
        )
    ):
        return "This month"
    if (
        re.search(r"\b(?:30|thirty)\s*(?:day|days)?\b", lower)
        or "1 month" in lower
        or "one month" in lower
    ):
        return "30 days"
    if (
        re.search(r"\b(?:60|sixty)\s*(?:day|days)?\b", lower)
        or "2 months" in lower
        or "two months" in lower
    ):
        return "60 days"
    if (
        re.search(r"\b(?:90|ninety)\s*(?:day|days)?\b", lower)
        or "3 months" in lower
        or "three months" in lower
        or "later" in lower
    ):
        return "90+ days"
    if "brows" in lower or "research" in lower or "not sure" in lower:
        return "Browsing"
    return "Provided"


def parse_launch_interest_vehicle(value: str | None) -> dict[str, Any]:
    normalized = strip_launch_interest_sensitive_text(value, max_length=160)
    if not normalized:
        return {
            "vehicle_context_provided": False,
            "vehicle_year": None,
            "vehicle_make": None,
            "vehicle_model": None,
        }

    tokens = [re.sub(r"[^A-Za-z0-9-]", "", token) for token in normalized.split()]
    tokens = [token for token in tokens if token]
    vehicle_year: int | None = None
    if tokens and re.fullmatch(r"(?:19|20)\d{2}", tokens[0]):
        vehicle_year = int(tokens.pop(0))

    vehicle_make = tokens[0] if tokens else None
    vehicle_model = " ".join(tokens[1:]) if len(tokens) > 1 else None
    return {
        "vehicle_context_provided": True,
        "vehicle_year": vehicle_year,
        "vehicle_make": vehicle_make,
        "vehicle_model": vehicle_model,
    }


def evaluate_launch_interest_readiness(interest: LaunchInterest) -> dict[str, Any]:
    location = launch_interest_location_summary(interest.zip_or_state)
    vehicle = parse_launch_interest_vehicle(interest.vehicle_year_make_model)
    timing_bucket = launch_interest_timing_bucket(interest.timing)
    status = launch_interest_status(interest.status)
    score = 0
    reasons: list[str] = []

    def score_signal(passed: bool, ready_reason: str, missing_reason: str) -> None:
        nonlocal score
        if passed:
            score += LAUNCH_INTEREST_READINESS_SIGNAL_SCORE
            reasons.append(ready_reason)
        else:
            reasons.append(missing_reason)

    score_signal(bool(interest.package_id), "Package selected", "Package missing")
    score_signal(bool(location["state"]), "State supplied", "State missing")
    score_signal(
        bool(vehicle["vehicle_context_provided"]),
        "Vehicle supplied",
        "Vehicle missing",
    )
    score_signal(timing_bucket != "Not specified", "Timing supplied", "Timing missing")

    if status == "archived":
        reasons.append("Archived submissions are not launch ready")
    elif status == "invited":
        reasons.append("Already invited")
    elif status == "waitlisted":
        reasons.append("Manually waitlisted")
    else:
        score_signal(
            status == "reviewed",
            "Review status is reviewed",
            "Review status still new",
        )

    return {
        "launch_ready": status == "reviewed"
        and score >= LAUNCH_INTEREST_READINESS_READY_SCORE,
        "launch_readiness_score": min(score, LAUNCH_INTEREST_READINESS_READY_SCORE),
        "launch_readiness_reasons": reasons,
    }


def format_launch_interest_package_label(value: str | None) -> str:
    normalized = normalize_launch_interest_text(value, max_length=80)
    if not normalized:
        return "Unknown package"
    return " ".join(
        part[:1].upper() + part[1:]
        for part in normalized.replace("-", "_").split("_")
        if part
    )


def format_launch_interest_status_label(value: str | None) -> str:
    status = launch_interest_status(value)
    return " ".join(part[:1].upper() + part[1:] for part in status.split("_") if part)


def format_launch_interest_vehicle_label(vehicle: dict[str, Any]) -> str:
    parts = [
        vehicle.get("vehicle_year"),
        vehicle.get("vehicle_make"),
        vehicle.get("vehicle_model"),
    ]
    return " ".join(str(part) for part in parts if part) or "Vehicle context provided"


def lower_first_character(value: str) -> str:
    return value[:1].lower() + value[1:] if value else value


def build_launch_interest_prep_pack(
    interest: LaunchInterest,
    readiness: dict[str, Any] | None = None,
) -> dict[str, Any]:
    readiness = readiness or evaluate_launch_interest_readiness(interest)
    location = launch_interest_location_summary(interest.zip_or_state)
    vehicle = parse_launch_interest_vehicle(interest.vehicle_year_make_model)
    timing_bucket = launch_interest_timing_bucket(interest.timing)
    status = launch_interest_status(interest.status)
    package_label = format_launch_interest_package_label(interest.package_id)
    location_label = str(location["location_label"] or "Unknown")

    vehicle_timing_signals: list[str] = []
    if vehicle["vehicle_context_provided"]:
        vehicle_timing_signals.append(
            f"Vehicle supplied: {format_launch_interest_vehicle_label(vehicle)}"
        )
    else:
        vehicle_timing_signals.append("Vehicle missing")

    if timing_bucket != "Not specified":
        vehicle_timing_signals.append(f"Timing supplied: {timing_bucket}")
    else:
        vehicle_timing_signals.append("Timing missing")

    ready = bool(readiness["launch_ready"])
    if status == "invited":
        recommended_next_step = (
            "Already invited; do not re-enter the launch invite queue."
        )
    elif status == "waitlisted":
        recommended_next_step = (
            "Keep waitlisted until an operator changes status after manual review."
        )
    elif status == "archived":
        recommended_next_step = "Archived; no launch access follow-up."
    elif ready:
        recommended_next_step = "Manually review buyer context and decide whether to grant launch access outside OTDZEN automation."
    else:
        recommended_next_step = "Complete the missing readiness context before any manual launch-access decision."

    if ready:
        invite_prep_summary = (
            f"Ready for manual launch-access review: {package_label} interest in {location_label} "
            "has package, location, vehicle, timing, and reviewed status."
        )
    else:
        invite_prep_summary = (
            f"Not launch-ready yet: {package_label} interest in {location_label} needs manual review "
            "of the readiness reasons before any access decision."
        )

    return {
        "invite_prep_summary": invite_prep_summary,
        "package_interest": package_label,
        "buyer_context": (
            f"Masked contact {mask_launch_interest_email(interest.email)}; "
            f"location {location_label}; review status {format_launch_interest_status_label(status)}."
        ),
        "vehicle_timing_signals": vehicle_timing_signals,
        "readiness_reasons": list(readiness["launch_readiness_reasons"]),
        "recommended_manual_next_step": recommended_next_step,
        "no_send_safety_status": (
            "Read-only prep pack only. No email draft generated, no invite sent, no checkout started, "
            "no payment collected, no automation started, and no dealer outreach started."
        ),
        "no_email_draft_generated": True,
        "no_invite_sent": True,
        "no_checkout_started": True,
        "no_dealer_outreach_started": True,
    }


def build_launch_interest_invite_template(
    interest: LaunchInterest,
    readiness: dict[str, Any] | None = None,
) -> dict[str, Any]:
    readiness = readiness or evaluate_launch_interest_readiness(interest)
    location = launch_interest_location_summary(interest.zip_or_state)
    vehicle = parse_launch_interest_vehicle(interest.vehicle_year_make_model)
    timing_bucket = launch_interest_timing_bucket(interest.timing)
    status = launch_interest_status(interest.status)
    package_label = format_launch_interest_package_label(interest.package_id)
    score = int(readiness["launch_readiness_score"])
    ready = bool(readiness["launch_ready"])

    state_signal = location["state"] or "State missing"
    location_signal = str(location["location_label"] or "Unknown")
    vehicle_signal = (
        f"Vehicle supplied: {format_launch_interest_vehicle_label(vehicle)}"
        if vehicle["vehicle_context_provided"]
        else "Vehicle missing"
    )
    timing_signal = (
        f"Timing supplied: {timing_bucket}"
        if timing_bucket != "Not specified"
        else "Timing missing"
    )
    status_label = format_launch_interest_status_label(status)
    state_summary = f"state {state_signal}" if location["state"] else "state missing"

    template_inputs = [
        f"Package: {package_label}",
        f"State: {state_signal}",
        f"Location: {location_signal}",
        timing_signal,
        vehicle_signal,
        f"Review status: {status_label}",
        f"Launch readiness score: {score}/100",
    ]
    package_summary = (
        f"{package_label}; {state_summary}; location {location_signal}; "
        f"{lower_first_character(timing_signal)}; {lower_first_character(vehicle_signal)}; "
        f"review status {status_label}; launch readiness score {score}/100."
    )

    if status == "invited":
        invite_subject = "OTDZEN founding access: already invited"
        invite_preview = (
            "This record is already marked invited. Keep this invite template as read-only reference only. "
            "No payment has been collected, no subscription has started, and no dealer outreach has started."
        )
        what_happens_next = "Already invited; do not resend or execute an invite from OTDZEN automation."
    elif status == "waitlisted":
        invite_subject = "OTDZEN founding access: waitlist review"
        invite_preview = (
            "This record is waitlisted. Keep the buyer in control and revisit the launch-access decision "
            "after manual operator review."
        )
        what_happens_next = (
            "Keep waitlisted until an operator changes status after manual review."
        )
    elif status == "archived":
        invite_subject = "OTDZEN founding access: archived"
        invite_preview = "This record is archived. Do not use invite content for launch access follow-up from this queue row."
        what_happens_next = "Archived; no launch access follow-up."
    elif ready:
        invite_subject = f"OTDZEN founding access: {package_label} next step"
        invite_preview = (
            f"Hi, this is OTDZEN. Your {package_label} interest is ready for a manual launch-access review. "
            f"We have {lower_first_character(vehicle_signal)}, {lower_first_character(timing_signal)}, and state {state_signal}. "
            "No payment has been collected, no subscription has started, and no dealer outreach has started."
        )
        what_happens_next = (
            "Operator may manually decide whether to grant launch access. The buyer stays in control of any "
            "future workspace, checkout, or Autopilot step."
        )
    else:
        invite_subject = "OTDZEN founding access: manual review needed"
        invite_preview = (
            "This record is not ready for an invite preview. Review the readiness reasons before using invite "
            "content. No payment has been collected, no subscription has started, and no dealer outreach has started."
        )
        what_happens_next = "Complete the missing readiness context before any manual launch-access decision."

    return {
        "invite_subject": invite_subject,
        "invite_preview": invite_preview,
        "package_summary": package_summary,
        "what_happens_next": what_happens_next,
        "safety_boundary": (
            "Design-gated preview only. No send capability exists, no email provider integration exists, "
            "no email draft exists, no email generation job exists, no notification record exists, no queue execution occurs, "
            "no Stripe runtime is used, no checkout starts, no payment is collected, no subscription starts, and no dealer outreach starts."
        ),
        "template_inputs": template_inputs,
        "read_only": True,
        "preview_only": True,
        "non_editing": True,
        "non_sending": True,
        "non_executing": True,
        "no_send_capability_exists": True,
        "no_email_draft_created": True,
        "no_email_provider_integration": True,
        "no_email_generation_job_created": True,
        "no_notification_record_created": True,
        "no_queue_execution": True,
        "no_invite_sent": True,
        "no_checkout_started": True,
        "no_payment_collected": True,
        "no_subscription_started": True,
        "no_dealer_outreach_started": True,
        "no_stripe_runtime_used": True,
    }


def launch_interest_duplicate_update_count(interest: LaunchInterest) -> int:
    metadata = (
        interest.metadata_json if isinstance(interest.metadata_json, dict) else {}
    )
    raw_count = metadata.get("duplicate_submission_count")
    if raw_count is None and metadata.get("last_duplicate_submission_at"):
        return 1
    try:
        return max(int(raw_count or 0), 0)
    except (TypeError, ValueError):
        return 0


def launch_interest_has_duplicate_update(interest: LaunchInterest) -> bool:
    return launch_interest_duplicate_update_count(interest) > 0


def launch_interest_duplicate_metadata(interest: LaunchInterest) -> dict[str, Any]:
    metadata = (
        interest.metadata_json if isinstance(interest.metadata_json, dict) else {}
    )
    duplicate_count = launch_interest_duplicate_update_count(interest) + 1
    return {
        **metadata,
        "form_version": "founding-access-v1",
        "duplicate_submission_count": duplicate_count,
        "last_duplicate_submission_at": utc_now().isoformat(),
    }


LAUNCH_INTEREST_EVIDENCE_SNAPSHOT_VERSION = (
    "founding-access-invite-evidence-snapshot-v1"
)


def canonical_launch_interest_snapshot_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True)


def launch_interest_snapshot_hash(value: Any) -> str:
    return hashlib.sha256(
        canonical_launch_interest_snapshot_json(value).encode("utf-8")
    ).hexdigest()


def launch_interest_snapshot_timestamp(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def launch_interest_evidence_safety_boundaries() -> dict[str, Any]:
    return {
        "copy": "Immutable no-send evidence snapshot.",
        "read_only": True,
        "immutable": True,
        "privacy_safe": True,
        "non_executing": True,
        "no_email_draft_created": True,
        "no_invite_sent": True,
        "no_email_provider_called": True,
        "no_notification_created": True,
        "no_queue_execution": True,
        "no_checkout_started": True,
        "no_payment_collected": True,
        "no_subscription_started": True,
        "no_dealer_outreach_started": True,
        "no_stripe_runtime_used": True,
        "raw_email_included": False,
        "full_zip_included": False,
        "internal_note_text_included": False,
        "approval_note_text_included": False,
    }


def build_launch_interest_evidence_snapshot_payload(
    interest: LaunchInterest,
    *,
    created_at: datetime | None = None,
) -> dict[str, Any]:
    created_at = created_at or utc_now()
    readiness = evaluate_launch_interest_readiness(interest)
    recent = serialize_launch_interest_recent_submission(interest)
    prep_pack = build_launch_interest_prep_pack(interest, readiness)
    invite_template = build_launch_interest_invite_template(interest, readiness)
    approval_status = launch_invite_approval_status(interest.invite_approval_status)
    source_record = {
        **recent,
        "created_at": launch_interest_snapshot_timestamp(interest.created_at),
        "updated_at": launch_interest_snapshot_timestamp(interest.updated_at),
        "reviewed_at": launch_interest_snapshot_timestamp(interest.reviewed_at),
        "internal_note_present": bool(interest.internal_note),
        "internal_note_length": len(interest.internal_note or ""),
    }
    readiness_snapshot = {
        "launch_ready": bool(readiness["launch_ready"]),
        "launch_readiness_score": int(readiness["launch_readiness_score"]),
        "launch_readiness_reasons": list(readiness["launch_readiness_reasons"]),
        "source_status": launch_interest_status(interest.status),
        "source_updated_at": launch_interest_snapshot_timestamp(interest.updated_at),
        "stale_readiness_instruction": (
            "Snapshot is immutable. Create a new snapshot after status, approval, or readiness changes."
        ),
    }
    approval_snapshot = {
        "invite_approval_status": approval_status,
        "approved_for_future_send": approval_status == "approved_for_future_send",
        "approval_requires_launch_ready_reviewed": True,
        "future_send_approval_only": True,
        "approval_note_present": bool(interest.invite_approval_note),
        "approval_note_length": len(interest.invite_approval_note or ""),
        "approval_reviewed_at": launch_interest_snapshot_timestamp(
            interest.invite_approval_reviewed_at
        ),
        "approval_reviewer": redact_launch_interest_operator_text(
            interest.invite_approval_reviewed_by,
            max_length=80,
        ),
    }
    safety_boundaries = launch_interest_evidence_safety_boundaries()
    snapshot_payload = {
        "snapshot_version": LAUNCH_INTEREST_EVIDENCE_SNAPSHOT_VERSION,
        "launch_interest_id": interest.id,
        "snapshot_created_at": launch_interest_snapshot_timestamp(created_at),
        "source_record": source_record,
        "readiness_snapshot": readiness_snapshot,
        "prep_pack_snapshot": prep_pack,
        "invite_template_snapshot": invite_template,
        "approval_snapshot": approval_snapshot,
        "safety_boundaries": safety_boundaries,
    }
    fingerprint_basis = {
        "snapshot_version": LAUNCH_INTEREST_EVIDENCE_SNAPSHOT_VERSION,
        "launch_interest_id": interest.id,
        "source_record": source_record,
        "readiness_snapshot": readiness_snapshot,
        "prep_pack_snapshot": prep_pack,
        "invite_template_snapshot": invite_template,
        "approval_snapshot": approval_snapshot,
        "safety_boundaries": safety_boundaries,
    }
    fingerprint = launch_interest_snapshot_hash(fingerprint_basis)
    snapshot_key = f"launch-interest-evidence-{interest.id}-{fingerprint[:16]}"
    return {
        "launch_interest_id": interest.id,
        "snapshot_key": snapshot_key,
        "snapshot_version": LAUNCH_INTEREST_EVIDENCE_SNAPSHOT_VERSION,
        "status": launch_interest_status(interest.status),
        "launch_ready": bool(readiness["launch_ready"]),
        "launch_readiness_score": int(readiness["launch_readiness_score"]),
        "invite_approval_status": approval_status,
        "source_updated_at": interest.updated_at,
        "snapshot_payload_json": snapshot_payload,
        "readiness_snapshot_json": readiness_snapshot,
        "prep_pack_snapshot_json": prep_pack,
        "invite_template_snapshot_json": invite_template,
        "approval_snapshot_json": approval_snapshot,
        "safety_boundaries_json": safety_boundaries,
        "fingerprint": fingerprint,
        "read_only": True,
        "immutable": True,
        "privacy_safe": True,
        "no_email_draft_created": True,
        "no_invite_sent": True,
        "no_email_provider_called": True,
        "no_notification_created": True,
        "no_queue_execution": True,
        "no_checkout_started": True,
        "no_payment_collected": True,
        "no_subscription_started": True,
        "no_dealer_outreach_started": True,
        "no_stripe_runtime_used": True,
        "created_at": created_at,
    }


def serialize_launch_interest_evidence_snapshot(
    snapshot: LaunchInterestEvidenceSnapshot,
    *,
    current_fingerprint: str | None = None,
) -> dict[str, Any]:
    state_fingerprint_match = (
        current_fingerprint is None or current_fingerprint == snapshot.fingerprint
    )
    return {
        "id": snapshot.id,
        "launch_interest_id": snapshot.launch_interest_id,
        "snapshot_key": snapshot.snapshot_key,
        "snapshot_version": snapshot.snapshot_version
        or LAUNCH_INTEREST_EVIDENCE_SNAPSHOT_VERSION,
        "status": launch_interest_status(snapshot.status),
        "launch_ready": bool(snapshot.launch_ready),
        "launch_readiness_score": int(snapshot.launch_readiness_score or 0),
        "invite_approval_status": launch_invite_approval_status(
            snapshot.invite_approval_status
        ),
        "source_updated_at": snapshot.source_updated_at,
        "snapshot_payload_json": snapshot.snapshot_payload_json or {},
        "readiness_snapshot_json": snapshot.readiness_snapshot_json or {},
        "prep_pack_snapshot_json": snapshot.prep_pack_snapshot_json or {},
        "invite_template_snapshot_json": snapshot.invite_template_snapshot_json or {},
        "approval_snapshot_json": snapshot.approval_snapshot_json or {},
        "safety_boundaries_json": snapshot.safety_boundaries_json or {},
        "fingerprint": snapshot.fingerprint,
        "read_only": bool(snapshot.read_only),
        "immutable": bool(snapshot.immutable),
        "privacy_safe": bool(snapshot.privacy_safe),
        "no_email_draft_created": bool(snapshot.no_email_draft_created),
        "no_invite_sent": bool(snapshot.no_invite_sent),
        "no_email_provider_called": bool(snapshot.no_email_provider_called),
        "no_notification_created": bool(snapshot.no_notification_created),
        "no_queue_execution": bool(snapshot.no_queue_execution),
        "no_checkout_started": bool(snapshot.no_checkout_started),
        "no_payment_collected": bool(snapshot.no_payment_collected),
        "no_subscription_started": bool(snapshot.no_subscription_started),
        "no_dealer_outreach_started": bool(snapshot.no_dealer_outreach_started),
        "no_stripe_runtime_used": bool(snapshot.no_stripe_runtime_used),
        "current_fingerprint": current_fingerprint,
        "state_fingerprint_match": state_fingerprint_match,
        "stale_readiness": not state_fingerprint_match,
        "created_by_operator_id": snapshot.created_by_operator_id,
        "created_at": snapshot.created_at,
    }


async def serialize_launch_interest_evidence_snapshot_with_current_state(
    db: AsyncSession,
    snapshot: LaunchInterestEvidenceSnapshot,
) -> dict[str, Any]:
    current_interest = await db.get(LaunchInterest, snapshot.launch_interest_id)
    current_fingerprint: str | None = None
    if current_interest is not None:
        current_fingerprint = str(
            build_launch_interest_evidence_snapshot_payload(current_interest)[
                "fingerprint"
            ]
        )
    return serialize_launch_interest_evidence_snapshot(
        snapshot, current_fingerprint=current_fingerprint
    )


async def create_launch_interest_evidence_snapshot(
    db: AsyncSession,
    interest: LaunchInterest,
    *,
    operator_user_id: int | None = None,
) -> tuple[dict[str, Any], bool]:
    payload = build_launch_interest_evidence_snapshot_payload(interest)
    existing = (
        await db.execute(
            select(LaunchInterestEvidenceSnapshot).where(
                LaunchInterestEvidenceSnapshot.fingerprint
                == str(payload["fingerprint"])
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        return serialize_launch_interest_evidence_snapshot(
            existing,
            current_fingerprint=str(payload["fingerprint"]),
        ), False

    snapshot = LaunchInterestEvidenceSnapshot(
        launch_interest_id=int(payload["launch_interest_id"]),
        snapshot_key=str(payload["snapshot_key"]),
        snapshot_version=str(payload["snapshot_version"]),
        status=str(payload["status"]),
        launch_ready=bool(payload["launch_ready"]),
        launch_readiness_score=int(payload["launch_readiness_score"]),
        invite_approval_status=str(payload["invite_approval_status"]),
        source_updated_at=payload.get("source_updated_at"),
        snapshot_payload_json=payload["snapshot_payload_json"],
        readiness_snapshot_json=payload["readiness_snapshot_json"],
        prep_pack_snapshot_json=payload["prep_pack_snapshot_json"],
        invite_template_snapshot_json=payload["invite_template_snapshot_json"],
        approval_snapshot_json=payload["approval_snapshot_json"],
        safety_boundaries_json=payload["safety_boundaries_json"],
        fingerprint=str(payload["fingerprint"]),
        read_only=True,
        immutable=True,
        privacy_safe=True,
        no_email_draft_created=True,
        no_invite_sent=True,
        no_email_provider_called=True,
        no_notification_created=True,
        no_queue_execution=True,
        no_checkout_started=True,
        no_payment_collected=True,
        no_subscription_started=True,
        no_dealer_outreach_started=True,
        no_stripe_runtime_used=True,
        created_by_operator_id=operator_user_id,
        created_at=payload["created_at"],
    )
    db.add(snapshot)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        reconciled = (
            await db.execute(
                select(LaunchInterestEvidenceSnapshot).where(
                    LaunchInterestEvidenceSnapshot.fingerprint
                    == str(payload["fingerprint"])
                )
            )
        ).scalar_one_or_none()
        if reconciled is None:
            logger.exception(
                "Launch interest evidence snapshot unique conflict could not be reconciled"
            )
            raise HTTPException(
                status_code=409,
                detail="Launch interest evidence snapshot could not be reconciled",
            )
        return serialize_launch_interest_evidence_snapshot(
            reconciled,
            current_fingerprint=str(payload["fingerprint"]),
        ), False
    return serialize_launch_interest_evidence_snapshot(
        snapshot,
        current_fingerprint=str(payload["fingerprint"]),
    ), True


LAUNCH_INTEREST_RELEASE_CANDIDATE_BUNDLE_VERSION = (
    "founding-access-release-candidate-bundle-v1"
)


def launch_interest_release_candidate_safety_boundaries() -> dict[str, Any]:
    return {
        "copy": "Release candidate bundle",
        "review_copy": "Immutable review artifact",
        "ready_copy": "Ready for Launch Review",
        "no_send_copy": "No Send Capability",
        "no_payment_copy": "No Payment Capability",
        "no_dealer_copy": "No Dealer Outreach Capability",
        "read_only": True,
        "immutable": True,
        "privacy_safe": True,
        "non_executing": True,
        "no_email_draft_created": True,
        "no_email_generation": True,
        "no_invite_sent": True,
        "no_email_provider_called": True,
        "no_notification_created": True,
        "no_queue_execution": True,
        "no_checkout_started": True,
        "no_payment_collected": True,
        "no_subscription_started": True,
        "no_dealer_outreach_started": True,
        "no_stripe_runtime_used": True,
        "raw_email_included": False,
        "full_zip_included": False,
        "internal_note_text_included": False,
        "approval_note_text_included": False,
    }


async def load_launch_interest_evidence_snapshots_for_bundle(
    db: AsyncSession,
    interest_id: int,
    *,
    limit: int = 25,
) -> list[LaunchInterestEvidenceSnapshot]:
    result = await db.execute(
        select(LaunchInterestEvidenceSnapshot)
        .where(LaunchInterestEvidenceSnapshot.launch_interest_id == interest_id)
        .order_by(
            LaunchInterestEvidenceSnapshot.created_at.desc(),
            LaunchInterestEvidenceSnapshot.id.desc(),
        )
        .limit(limit)
    )
    return list(result.scalars().all())


def build_launch_interest_release_candidate_evidence_refs(
    interest: LaunchInterest,
    evidence_snapshots: list[LaunchInterestEvidenceSnapshot],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], bool]:
    current_evidence_fingerprint = str(
        build_launch_interest_evidence_snapshot_payload(interest)["fingerprint"]
    )
    refs: list[dict[str, Any]] = []
    fingerprint_refs: list[dict[str, Any]] = []
    for snapshot in evidence_snapshots:
        state_match = snapshot.fingerprint == current_evidence_fingerprint
        ref = {
            "id": snapshot.id,
            "snapshot_key": snapshot.snapshot_key,
            "snapshot_version": snapshot.snapshot_version
            or LAUNCH_INTEREST_EVIDENCE_SNAPSHOT_VERSION,
            "fingerprint": snapshot.fingerprint,
            "status": launch_interest_status(snapshot.status),
            "launch_ready": bool(snapshot.launch_ready),
            "launch_readiness_score": int(snapshot.launch_readiness_score or 0),
            "invite_approval_status": launch_invite_approval_status(
                snapshot.invite_approval_status
            ),
            "state_fingerprint_match": state_match,
            "stale_snapshot": not state_match,
            "created_at": launch_interest_snapshot_timestamp(snapshot.created_at),
        }
        refs.append(ref)
        fingerprint_refs.append(
            {
                "snapshot_key": ref["snapshot_key"],
                "snapshot_version": ref["snapshot_version"],
                "fingerprint": ref["fingerprint"],
                "status": ref["status"],
                "launch_ready": ref["launch_ready"],
                "launch_readiness_score": ref["launch_readiness_score"],
                "invite_approval_status": ref["invite_approval_status"],
                "state_fingerprint_match": ref["state_fingerprint_match"],
                "stale_snapshot": ref["stale_snapshot"],
            }
        )
    has_current_snapshot = any(bool(ref["state_fingerprint_match"]) for ref in refs)
    missing_current_snapshot = bool(refs) and not has_current_snapshot
    return refs, fingerprint_refs, missing_current_snapshot


def build_launch_interest_release_candidate_bundle_payload(
    interest: LaunchInterest,
    evidence_snapshots: list[LaunchInterestEvidenceSnapshot],
    *,
    created_at: datetime | None = None,
) -> dict[str, Any]:
    created_at = created_at or utc_now()
    readiness = evaluate_launch_interest_readiness(interest)
    recent = serialize_launch_interest_recent_submission(interest)
    prep_pack = build_launch_interest_prep_pack(interest, readiness)
    invite_template = build_launch_interest_invite_template(interest, readiness)
    approval_status = launch_invite_approval_status(interest.invite_approval_status)
    evidence_refs, fingerprint_evidence_refs, stale_snapshot = (
        build_launch_interest_release_candidate_evidence_refs(
            interest, evidence_snapshots
        )
    )
    source_status = launch_interest_status(interest.status)
    safety_boundaries = launch_interest_release_candidate_safety_boundaries()
    source_record = {
        **recent,
        "created_at": launch_interest_snapshot_timestamp(interest.created_at),
        "updated_at": launch_interest_snapshot_timestamp(interest.updated_at),
        "reviewed_at": launch_interest_snapshot_timestamp(interest.reviewed_at),
        "internal_note_present": bool(interest.internal_note),
        "internal_note_length": len(interest.internal_note or ""),
    }
    readiness_snapshot = {
        "launch_ready": bool(readiness["launch_ready"]),
        "launch_readiness_score": int(readiness["launch_readiness_score"]),
        "launch_readiness_reasons": list(readiness["launch_readiness_reasons"]),
        "source_status": source_status,
        "source_updated_at": launch_interest_snapshot_timestamp(interest.updated_at),
    }
    approval_snapshot = {
        "invite_approval_status": approval_status,
        "approved_for_future_send": approval_status == "approved_for_future_send",
        "future_send_approval_only": True,
        "approval_note_present": bool(interest.invite_approval_note),
        "approval_note_length": len(interest.invite_approval_note or ""),
        "approval_reviewed_at": launch_interest_snapshot_timestamp(
            interest.invite_approval_reviewed_at
        ),
        "approval_reviewer": redact_launch_interest_operator_text(
            interest.invite_approval_reviewed_by,
            max_length=80,
        ),
    }

    blockers: list[str] = []
    warnings: list[str] = []
    if source_status == "archived":
        blockers.append("Archived records are not launch review candidates.")
    if source_status == "invited":
        blockers.append("Already invited records are not launch review candidates.")
    if not bool(readiness["launch_ready"]):
        blockers.append("Launch readiness is incomplete.")
    if approval_status == "blocked":
        blockers.append("Invite approval gate is blocked.")
    elif approval_status == "needs_revision":
        blockers.append("Invite approval gate needs revision.")
    elif approval_status != "approved_for_future_send":
        blockers.append("Invite approval gate is not approved for future send.")
    if not evidence_refs:
        blockers.append("Missing immutable evidence snapshot.")
    if not invite_template.get("invite_subject") or not invite_template.get(
        "invite_preview"
    ):
        blockers.append("Missing invite template.")
    if stale_snapshot:
        blockers.append("Evidence snapshot is stale.")
    if source_status == "waitlisted":
        warnings.append(
            "Waitlisted record requires manual capacity review before launch access."
        )

    if not blockers:
        release_candidate_status = "ready_for_launch_review"
    elif approval_status == "blocked" or source_status in {"archived", "invited"}:
        release_candidate_status = "blocked"
    else:
        release_candidate_status = "needs_review"

    release_gate_snapshot = {
        "release_candidate_status": release_candidate_status,
        "ready_for_launch_review": release_candidate_status
        == "ready_for_launch_review",
        "blockers": blockers,
        "warnings": warnings,
        "requires_manual_operator_review": True,
        "requires_future_send_milestone": True,
        "requires_future_billing_milestone": True,
        "no_send_capability": True,
        "no_payment_capability": True,
        "no_dealer_outreach_capability": True,
        "stale_snapshot": stale_snapshot,
    }
    bundle_payload = {
        "bundle_version": LAUNCH_INTEREST_RELEASE_CANDIDATE_BUNDLE_VERSION,
        "launch_interest_id": interest.id,
        "bundle_created_at": launch_interest_snapshot_timestamp(created_at),
        "source_record": source_record,
        "readiness_snapshot": readiness_snapshot,
        "prep_pack_snapshot": prep_pack,
        "invite_template_snapshot": invite_template,
        "approval_snapshot": approval_snapshot,
        "evidence_snapshot_refs": evidence_refs,
        "release_gate_snapshot": release_gate_snapshot,
        "safety_boundaries": safety_boundaries,
    }
    fingerprint_basis = {
        "bundle_version": LAUNCH_INTEREST_RELEASE_CANDIDATE_BUNDLE_VERSION,
        "launch_interest_id": interest.id,
        "source_record": source_record,
        "readiness_snapshot": readiness_snapshot,
        "prep_pack_snapshot": prep_pack,
        "invite_template_snapshot": invite_template,
        "approval_snapshot": approval_snapshot,
        "evidence_snapshot_refs": fingerprint_evidence_refs,
        "release_gate_snapshot": release_gate_snapshot,
        "safety_boundaries": safety_boundaries,
    }
    fingerprint = launch_interest_snapshot_hash(fingerprint_basis)
    return {
        "launch_interest_id": interest.id,
        "bundle_key": f"launch-interest-release-candidate-{interest.id}-{fingerprint[:16]}",
        "bundle_version": LAUNCH_INTEREST_RELEASE_CANDIDATE_BUNDLE_VERSION,
        "status": release_candidate_status,
        "launch_ready": bool(readiness["launch_ready"]),
        "readiness_score": int(readiness["launch_readiness_score"]),
        "approval_status": approval_status,
        "source_updated_at": interest.updated_at,
        "evidence_snapshot_ids": [
            int(ref["id"]) for ref in evidence_refs if ref.get("id") is not None
        ],
        "bundle_payload_json": bundle_payload,
        "readiness_snapshot_json": readiness_snapshot,
        "prep_pack_snapshot_json": prep_pack,
        "invite_template_snapshot_json": invite_template,
        "approval_snapshot_json": approval_snapshot,
        "evidence_snapshot_refs_json": evidence_refs,
        "release_gate_snapshot_json": release_gate_snapshot,
        "blockers_json": blockers,
        "warnings_json": warnings,
        "safety_boundaries_json": safety_boundaries,
        "fingerprint": fingerprint,
        "read_only": True,
        "immutable": True,
        "privacy_safe": True,
        "no_email_draft_created": True,
        "no_invite_sent": True,
        "no_email_provider_called": True,
        "no_notification_created": True,
        "no_queue_execution": True,
        "no_checkout_started": True,
        "no_payment_collected": True,
        "no_subscription_started": True,
        "no_dealer_outreach_started": True,
        "no_stripe_runtime_used": True,
        "created_at": created_at,
    }


def serialize_launch_interest_release_candidate_bundle(
    bundle: LaunchInterestReleaseCandidateBundle,
    *,
    current_fingerprint: str | None = None,
) -> dict[str, Any]:
    state_fingerprint_match = (
        current_fingerprint is None or current_fingerprint == bundle.fingerprint
    )
    stored_payload = (
        bundle.bundle_payload_json
        if isinstance(bundle.bundle_payload_json, dict)
        else {}
    )
    release_gate_snapshot = (
        bundle.release_gate_snapshot_json
        if isinstance(bundle.release_gate_snapshot_json, dict)
        else {}
    )
    stale_snapshot = bool(release_gate_snapshot.get("stale_snapshot"))
    return {
        "id": bundle.id,
        "launch_interest_id": bundle.launch_interest_id,
        "bundle_key": bundle.bundle_key,
        "bundle_version": bundle.bundle_version
        or LAUNCH_INTEREST_RELEASE_CANDIDATE_BUNDLE_VERSION,
        "status": bundle.status,
        "launch_ready": bool(bundle.launch_ready),
        "readiness_score": int(bundle.readiness_score or 0),
        "approval_status": launch_invite_approval_status(bundle.approval_status),
        "source_updated_at": bundle.source_updated_at,
        "evidence_snapshot_ids": list(bundle.evidence_snapshot_ids or []),
        "bundle_payload_json": stored_payload,
        "readiness_snapshot_json": bundle.readiness_snapshot_json or {},
        "prep_pack_snapshot_json": bundle.prep_pack_snapshot_json or {},
        "invite_template_snapshot_json": bundle.invite_template_snapshot_json or {},
        "approval_snapshot_json": bundle.approval_snapshot_json or {},
        "evidence_snapshot_refs_json": list(bundle.evidence_snapshot_refs_json or []),
        "release_gate_snapshot_json": bundle.release_gate_snapshot_json or {},
        "blockers_json": list(bundle.blockers_json or []),
        "warnings_json": list(bundle.warnings_json or []),
        "safety_boundaries_json": bundle.safety_boundaries_json or {},
        "fingerprint": bundle.fingerprint,
        "read_only": bool(bundle.read_only),
        "immutable": bool(bundle.immutable),
        "privacy_safe": bool(bundle.privacy_safe),
        "no_email_draft_created": bool(bundle.no_email_draft_created),
        "no_invite_sent": bool(bundle.no_invite_sent),
        "no_email_provider_called": bool(bundle.no_email_provider_called),
        "no_notification_created": bool(bundle.no_notification_created),
        "no_queue_execution": bool(bundle.no_queue_execution),
        "no_checkout_started": bool(bundle.no_checkout_started),
        "no_payment_collected": bool(bundle.no_payment_collected),
        "no_subscription_started": bool(bundle.no_subscription_started),
        "no_dealer_outreach_started": bool(bundle.no_dealer_outreach_started),
        "no_stripe_runtime_used": bool(bundle.no_stripe_runtime_used),
        "current_fingerprint": current_fingerprint,
        "state_fingerprint_match": state_fingerprint_match,
        "stale_readiness": not state_fingerprint_match,
        "stale_snapshot": stale_snapshot or not state_fingerprint_match,
        "created_by_operator_id": bundle.created_by_operator_id,
        "created_at": bundle.created_at,
    }


async def serialize_launch_interest_release_candidate_bundle_with_current_state(
    db: AsyncSession,
    bundle: LaunchInterestReleaseCandidateBundle,
) -> dict[str, Any]:
    current_interest = await db.get(LaunchInterest, bundle.launch_interest_id)
    current_fingerprint: str | None = None
    if current_interest is not None:
        evidence_snapshots = await load_launch_interest_evidence_snapshots_for_bundle(
            db, current_interest.id
        )
        current_fingerprint = str(
            build_launch_interest_release_candidate_bundle_payload(
                current_interest,
                evidence_snapshots,
            )["fingerprint"]
        )
    return serialize_launch_interest_release_candidate_bundle(
        bundle, current_fingerprint=current_fingerprint
    )


async def create_launch_interest_release_candidate_bundle(
    db: AsyncSession,
    interest: LaunchInterest,
    *,
    operator_user_id: int | None = None,
) -> tuple[dict[str, Any], bool]:
    evidence_snapshots = await load_launch_interest_evidence_snapshots_for_bundle(
        db, interest.id
    )
    payload = build_launch_interest_release_candidate_bundle_payload(
        interest, evidence_snapshots
    )
    existing = (
        await db.execute(
            select(LaunchInterestReleaseCandidateBundle).where(
                LaunchInterestReleaseCandidateBundle.fingerprint
                == str(payload["fingerprint"])
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        return serialize_launch_interest_release_candidate_bundle(
            existing,
            current_fingerprint=str(payload["fingerprint"]),
        ), False

    bundle = LaunchInterestReleaseCandidateBundle(
        launch_interest_id=int(payload["launch_interest_id"]),
        bundle_key=str(payload["bundle_key"]),
        bundle_version=str(payload["bundle_version"]),
        status=str(payload["status"]),
        launch_ready=bool(payload["launch_ready"]),
        readiness_score=int(payload["readiness_score"]),
        approval_status=str(payload["approval_status"]),
        source_updated_at=payload.get("source_updated_at"),
        evidence_snapshot_ids=payload["evidence_snapshot_ids"],
        bundle_payload_json=payload["bundle_payload_json"],
        readiness_snapshot_json=payload["readiness_snapshot_json"],
        prep_pack_snapshot_json=payload["prep_pack_snapshot_json"],
        invite_template_snapshot_json=payload["invite_template_snapshot_json"],
        approval_snapshot_json=payload["approval_snapshot_json"],
        evidence_snapshot_refs_json=payload["evidence_snapshot_refs_json"],
        release_gate_snapshot_json=payload["release_gate_snapshot_json"],
        blockers_json=payload["blockers_json"],
        warnings_json=payload["warnings_json"],
        safety_boundaries_json=payload["safety_boundaries_json"],
        fingerprint=str(payload["fingerprint"]),
        read_only=True,
        immutable=True,
        privacy_safe=True,
        no_email_draft_created=True,
        no_invite_sent=True,
        no_email_provider_called=True,
        no_notification_created=True,
        no_queue_execution=True,
        no_checkout_started=True,
        no_payment_collected=True,
        no_subscription_started=True,
        no_dealer_outreach_started=True,
        no_stripe_runtime_used=True,
        created_by_operator_id=operator_user_id,
        created_at=payload["created_at"],
    )
    db.add(bundle)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        reconciled = (
            await db.execute(
                select(LaunchInterestReleaseCandidateBundle).where(
                    LaunchInterestReleaseCandidateBundle.fingerprint
                    == str(payload["fingerprint"])
                )
            )
        ).scalar_one_or_none()
        if reconciled is None:
            logger.exception(
                "Launch interest release candidate bundle unique conflict could not be reconciled"
            )
            raise HTTPException(
                status_code=409,
                detail="Launch interest release candidate bundle could not be reconciled",
            )
        return serialize_launch_interest_release_candidate_bundle(
            reconciled,
            current_fingerprint=str(payload["fingerprint"]),
        ), False
    return serialize_launch_interest_release_candidate_bundle(
        bundle,
        current_fingerprint=str(payload["fingerprint"]),
    ), True


def serialize_launch_interest_recent_submission(
    interest: LaunchInterest,
) -> dict[str, Any]:
    location = launch_interest_location_summary(interest.zip_or_state)
    vehicle = parse_launch_interest_vehicle(interest.vehicle_year_make_model)
    return {
        "id": interest.id,
        "package_id": interest.package_id,
        "status": launch_interest_status(interest.status),
        "masked_email": mask_launch_interest_email(interest.email),
        "state": location["state"],
        "zip_prefix": location["zip_prefix"],
        "location_label": location["location_label"],
        **vehicle,
        "timing": launch_interest_timing_bucket(interest.timing),
        "source": redact_launch_interest_operator_text(interest.source, max_length=80),
        "duplicate_update_recorded": launch_interest_has_duplicate_update(interest),
        "created_at": interest.created_at,
        "updated_at": interest.updated_at,
    }


def serialize_launch_interest_queue_item(interest: LaunchInterest) -> dict[str, Any]:
    readiness = evaluate_launch_interest_readiness(interest)
    return {
        **serialize_launch_interest_recent_submission(interest),
        **readiness,
        "launch_prep_pack": build_launch_interest_prep_pack(interest, readiness),
        "launch_invite_template": build_launch_interest_invite_template(
            interest, readiness
        ),
        "internal_note": interest.internal_note,
        "reviewed_at": interest.reviewed_at,
        "invite_approval_status": launch_invite_approval_status(
            interest.invite_approval_status
        ),
        "invite_approval_note": interest.invite_approval_note,
        "invite_approval_reviewed_at": interest.invite_approval_reviewed_at,
        "invite_approval_reviewer": redact_launch_interest_operator_text(
            interest.invite_approval_reviewed_by,
            max_length=80,
        ),
        "invite_approval_future_send_only": True,
        "invite_approval_no_send_triggered": True,
        "invite_approval_no_notification_created": True,
    }


def launch_interest_matches_state_filter(
    interest: LaunchInterest, state_filter: str | None
) -> bool:
    if not state_filter:
        return True
    location = launch_interest_location_summary(interest.zip_or_state)
    normalized_state = normalize_us_state_code(state_filter)
    if normalized_state:
        return location["state"] == normalized_state
    normalized_filter = state_filter.strip().lower()
    return normalized_filter in {
        str(location["state"] or "").lower(),
        str(location["zip_prefix"] or "").lower(),
        str(location["location_label"] or "").lower(),
        str(location["bucket"] or "").lower(),
    }


def launch_interest_matches_timing_filter(
    interest: LaunchInterest, timing_filter: str | None
) -> bool:
    if not timing_filter:
        return True
    return (
        launch_interest_timing_bucket(interest.timing).lower()
        == timing_filter.strip().lower()
    )


def launch_interest_priority_key(
    interest: LaunchInterest,
) -> tuple[bool, int, datetime, int]:
    readiness = evaluate_launch_interest_readiness(interest)
    return (
        bool(readiness["launch_ready"]),
        int(readiness["launch_readiness_score"]),
        interest.updated_at or interest.created_at or datetime.min,
        interest.id or 0,
    )


async def build_launch_interest_summary(
    db: AsyncSession, *, recent_limit: int = 10
) -> dict[str, Any]:
    result = await db.execute(select(LaunchInterest))
    interests = result.scalars().all()

    by_package = Counter(interest.package_id or "unknown" for interest in interests)
    by_state = Counter(
        str(launch_interest_location_summary(interest.zip_or_state)["bucket"])
        for interest in interests
    )
    by_timing = Counter(
        launch_interest_timing_bucket(interest.timing) for interest in interests
    )
    with_vehicle_count = sum(
        1
        for interest in interests
        if parse_launch_interest_vehicle(interest.vehicle_year_make_model)[
            "vehicle_context_provided"
        ]
    )
    idempotent_update_count = sum(
        launch_interest_duplicate_update_count(interest) for interest in interests
    )

    recent = sorted(
        interests,
        key=lambda interest: (
            interest.updated_at or interest.created_at or datetime.min,
            interest.id or 0,
        ),
        reverse=True,
    )[:recent_limit]

    return {
        "generated_at": utc_now(),
        "total_count": len(interests),
        "by_package": dict(sorted(by_package.items())),
        "by_state": dict(sorted(by_state.items())),
        "by_timing": dict(sorted(by_timing.items())),
        "with_vehicle_count": with_vehicle_count,
        "idempotent_update_count": idempotent_update_count,
        "recent_submissions": [
            serialize_launch_interest_recent_submission(interest) for interest in recent
        ],
        "no_payment_collected": True,
        "no_subscription_started": True,
        "no_checkout_session_created": True,
        "no_outbound_email_campaign_started": True,
    }


async def build_launch_interest_queue(
    db: AsyncSession,
    *,
    status: str | None = None,
    package_id: str | None = None,
    state: str | None = None,
    timing: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    normalized_status = require_launch_interest_status(status) if status else None
    normalized_package = normalize_launch_interest_text(package_id, max_length=80)
    normalized_state = normalize_launch_interest_text(state, max_length=32)
    normalized_timing = normalize_launch_interest_text(timing, max_length=80)

    query = select(LaunchInterest).order_by(
        LaunchInterest.updated_at.desc(),
        LaunchInterest.created_at.desc(),
        LaunchInterest.id.desc(),
    )
    if normalized_package:
        query = query.where(LaunchInterest.package_id == normalized_package)
    if normalized_status:
        if normalized_status == "new":
            query = query.where(
                or_(
                    LaunchInterest.status == "new",
                    LaunchInterest.status.is_(None),
                    LaunchInterest.status == "",
                )
            )
        else:
            query = query.where(LaunchInterest.status == normalized_status)

    result = await db.execute(query)
    filtered_interests = [
        interest
        for interest in result.scalars().all()
        if launch_interest_matches_state_filter(interest, normalized_state)
        and launch_interest_matches_timing_filter(interest, normalized_timing)
    ]
    prioritized_interests = sorted(
        filtered_interests, key=launch_interest_priority_key, reverse=True
    )

    return {
        "generated_at": utc_now(),
        "total_count": len(filtered_interests),
        "filters": {
            "status": normalized_status,
            "package_id": normalized_package,
            "state": normalized_state,
            "timing": normalized_timing,
            "limit": limit,
        },
        "submissions": [
            serialize_launch_interest_queue_item(interest)
            for interest in prioritized_interests[:limit]
        ],
        "no_payment_collected": True,
        "no_subscription_started": True,
        "no_checkout_session_created": True,
        "no_outbound_email_started": True,
        "no_dealer_outreach_started": True,
    }


async def imap_polling_loop() -> None:
    while True:
        try:
            async with AsyncSessionLocal() as db:
                result = await poll_imap_inbox(db, request=None, max_messages=20)
                if any(int(count or 0) for count in result.values()):
                    await record_request_audit_event(
                        db,
                        None,
                        event_type="messaging.imap_poll",
                        entity_type="messaging",
                        entity_id="imap",
                        payload=result,
                    )
                    await db.commit()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("IMAP polling loop failed")
        await asyncio.sleep(email_adapter.imap_poll_seconds)


async def outbound_retry_loop() -> None:
    while True:
        try:
            async with AsyncSessionLocal() as db:
                sent_count = await auto_send_bootstrapped_messages(
                    db, request=None, request_id=None
                )
                if sent_count > 0:
                    await record_request_audit_event(
                        db,
                        None,
                        event_type="messaging.outbound_retry",
                        entity_type="messaging",
                        entity_id="outbound",
                        payload={"sent_count": sent_count},
                    )
                    await db.commit()
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("Outbound retry loop failed")
        await asyncio.sleep(outbound_retry_seconds())


class CreateDealerRequest(BaseModel):
    rooftop_name: str
    group_name: str
    state: str
    city: str
    franchise_brand: str
    primary_domain: str
    contact_name: str | None = None
    contact_email: str
    response_score: float = 0.5


class UpdateDealerStatusRequest(BaseModel):
    active: bool


class UpdateVehicleRequestSearchAreaRequest(BaseModel):
    purchase_state: str | None = None
    search_city: str | None = Field(default=None, max_length=80)
    radius_miles: int


class ParseRequest(BaseModel):
    raw_text: str | None = None
    upload_artifact_id: str | None = None
    dealer_id: int | None = None
    conversation_id: int | None = None


class OperatorLogoutRequest(BaseModel):
    email: str
    name: str | None = None
    role: str | None = None


class CreateOperatorUserRequest(BaseModel):
    email: str
    name: str
    password: str
    role: str = "operator"


class UpdateOperatorStatusRequest(BaseModel):
    active: bool


class RotateOperatorPasswordRequest(BaseModel):
    password: str


class ResolveGateRequest(BaseModel):
    action: str
    reason: str | None = None


class VoiceCallCreateRequest(BaseModel):
    conversation_id: int
    dealer_id: int
    target_phone: str
    vehicle_request_id: int | None = None
    call_purpose: str | None = None


@dataclass(frozen=True)
class QuoteContext:
    conversation: Conversation
    dealer: Dealer | None
    quote: Quote
    fees: list[FeeLine]
    financials: QuoteFinancials


def serialize_model(
    instance: Any, *, exclude: set[str] | None = None
) -> dict[str, Any]:
    excluded = exclude or set()
    serialized: dict[str, Any] = {}
    for key, value in instance.__dict__.items():
        if key.startswith("_") or key in excluded:
            continue
        if isinstance(value, datetime):
            serialized[key] = value.isoformat()
        elif hasattr(value, "value"):
            serialized[key] = value.value
        else:
            serialized[key] = value
    return serialized


def serialize_dealer(dealer: Dealer) -> dict[str, Any]:
    return serialize_model(dealer)


def serialize_delivery_event(event: EmailDeliveryEvent) -> dict[str, Any]:
    return serialize_model(event)


def serialize_message_attachment(attachment: MessageAttachment) -> dict[str, Any]:
    return serialize_model(attachment)


def serialize_dealer_event_tag(tag: DealerEventTag) -> dict[str, Any]:
    payload = serialize_model(tag)
    definition = dealer_tag_definition(tag.tag)
    payload["auto_applied"] = bool(
        definition and tag.confidence >= definition.auto_apply_threshold
    )
    payload["board_square"] = definition.board_square if definition else None
    payload["email_applicability"] = (
        definition.email_applicability if definition else None
    )
    payload["category"] = definition.category if definition else None
    payload["recommended_next_reply"] = (
        definition.recommended_next_reply if definition else None
    )
    payload["internal_action"] = definition.internal_action if definition else None
    return payload


def format_money_value(value: float | None) -> str | None:
    if value is None:
        return None
    return f"${value:,.2f}"


def serialize_closing_audit_event(event: AuditEvent) -> dict[str, Any]:
    payload = dict(event.payload_json or {})
    payload.setdefault("id", f"closing-audit-{event.id}")
    payload.setdefault(
        "created_at", event.created_at.isoformat() if event.created_at else None
    )
    return closing_audit_from_payload(payload).model_dump()


def enum_value(value: Any) -> Any:
    return value.value if hasattr(value, "value") else value


def parse_closing_document_type(value: str | None) -> ClosingDocumentType:
    normalized = (value or "").strip().lower().replace("-", "_").replace(" ", "_")
    if not normalized:
        return ClosingDocumentType.OTHER
    aliases = {
        "buyers_order": ClosingDocumentType.BUYERS_ORDER,
        "buyer_order": ClosingDocumentType.BUYERS_ORDER,
        "purchase_order": ClosingDocumentType.BUYERS_ORDER,
        "purchase_worksheet": ClosingDocumentType.PURCHASE_WORKSHEET,
        "worksheet": ClosingDocumentType.PURCHASE_WORKSHEET,
        "ric": ClosingDocumentType.RETAIL_INSTALLMENT_CONTRACT,
        "risc": ClosingDocumentType.RETAIL_INSTALLMENT_CONTRACT,
        "retail_installment_contract": ClosingDocumentType.RETAIL_INSTALLMENT_CONTRACT,
        "lease": ClosingDocumentType.LEASE_WORKSHEET,
        "lease_worksheet": ClosingDocumentType.LEASE_WORKSHEET,
        "dealer_addendum": ClosingDocumentType.DEALER_ADDENDUM,
        "cash_due": ClosingDocumentType.CASH_DUE_SUMMARY,
        "cash_due_summary": ClosingDocumentType.CASH_DUE_SUMMARY,
        "final_fee_sheet": ClosingDocumentType.FINAL_FEE_SHEET,
        "fee_sheet": ClosingDocumentType.FINAL_FEE_SHEET,
        "trade_payoff": ClosingDocumentType.TRADE_PAYOFF_SUMMARY,
        "trade_payoff_summary": ClosingDocumentType.TRADE_PAYOFF_SUMMARY,
    }
    if normalized in aliases:
        return aliases[normalized]
    for document_type in ClosingDocumentType:
        if normalized in {document_type.value, document_type.name.lower()}:
            return document_type
    return ClosingDocumentType.OTHER


def map_closing_drift_type(label: str) -> ClosingDriftType:
    normalized = label.strip().lower()
    if "total" in normalized:
        return ClosingDriftType.TOTAL_DUE_CHANGED
    if "monthly" in normalized:
        return ClosingDriftType.MONTHLY_PAYMENT_CHANGED
    if "apr" in normalized:
        return ClosingDriftType.APR_CHANGED
    if "term" in normalized:
        return ClosingDriftType.TERM_CHANGED
    if "down payment" in normalized:
        return ClosingDriftType.DOWN_PAYMENT_CHANGED
    if "finance terms on cash" in normalized:
        return ClosingDriftType.FINANCE_TERMS_ON_CASH_DEAL
    if "add-on" in normalized or "add-ons" in normalized:
        return ClosingDriftType.ADD_ON_REINSERTED
    return ClosingDriftType.OTHER


def map_closing_drift_severity(severity: str | None) -> ClosingDriftSeverity:
    normalized = (severity or "").strip().lower()
    if normalized in {"block", "critical"}:
        return ClosingDriftSeverity.CRITICAL
    if normalized in {"warn", "warning"}:
        return ClosingDriftSeverity.WARNING
    return ClosingDriftSeverity.INFO


def closing_drift_requires_approval(
    item: ClosingDriftItemOut, material_drift: bool
) -> bool:
    return bool(item.requires_approval) or (item.severity or "").lower() in {
        "block",
        "critical",
    }


def map_closing_approval_gate_type(
    value: str | None, item: ClosingDriftItemOut
) -> GateType:
    normalized = (value or "").strip().lower()
    by_value = {gate_type.value: gate_type for gate_type in GateType}
    by_name = {gate_type.name.lower(): gate_type for gate_type in GateType}
    if normalized in by_value:
        return by_value[normalized]
    if normalized in by_name:
        return by_name[normalized]
    drift_type = (item.drift_type or "").lower()
    if drift_type == ClosingDriftType.DEPOSIT_OR_PAYMENT_REQUESTED.value:
        return GateType.DEPOSIT
    if drift_type == ClosingDriftType.TITLE_REGISTRATION_COMMITMENT.value:
        return GateType.TITLE_REGISTRATION
    if drift_type in {
        ClosingDriftType.TRADE_VALUE_CHANGED.value,
        ClosingDriftType.TRADE_PAYOFF_CHANGED.value,
    }:
        return GateType.TRADE
    if drift_type == ClosingDriftType.IDENTITY_OR_CREDIT_SENSITIVE.value:
        return GateType.CREDIT_APP
    return GateType.CONTRACT


async def serialize_closing_drift_item(
    db: AsyncSession,
    item: ClosingDriftItem,
    *,
    gate_status_by_id: dict[int, str] | None = None,
    gates_by_id: dict[int, ApprovalGate] | None = None,
) -> dict[str, Any]:
    gate_status = None
    gate = None
    if item.approval_gate_id is not None:
        if gate_status_by_id is not None:
            gate_status = gate_status_by_id.get(item.approval_gate_id)
        else:
            gate = await db.get(ApprovalGate, item.approval_gate_id)
            gate_status = enum_value(gate.status) if gate is not None else None
    gate_type = None
    gate_summary = None
    if item.approval_gate_id is not None:
        gate = (
            gates_by_id.get(item.approval_gate_id) if gates_by_id is not None else gate
        )
        if gate is None:
            gate = await db.get(ApprovalGate, item.approval_gate_id)
        gate_type = enum_value(gate.gate_type) if gate is not None else None
        gate_summary = gate.summary if gate is not None else None
    return ClosingDriftItemOut(
        id=item.id,
        closing_audit_id=item.closing_audit_id,
        drift_type=enum_value(item.drift_type),
        label=item.label,
        severity=enum_value(item.severity),
        explanation=item.explanation or "",
        expected_amount=item.expected_amount,
        detected_amount=item.detected_amount,
        delta_amount=item.delta_amount,
        expected_value=item.expected_value or format_money_value(item.expected_amount),
        observed_value=item.observed_value or format_money_value(item.detected_amount),
        delta_value=item.delta_value or format_money_value(item.delta_amount),
        requires_approval=bool(item.requires_approval),
        approval_gate_id=item.approval_gate_id,
        approval_gate_type=gate_type,
        approval_gate_status=gate_status,
        approval_gate_summary=gate_summary,
        evidence_text=item.evidence_text,
        acknowledged_at=item.acknowledged_at,
        acknowledged_by_buyer_id=item.acknowledged_by_buyer_id,
        created_at=item.created_at,
    ).model_dump()


async def serialize_closing_audit_record(
    db: AsyncSession,
    audit: ClosingAudit,
    *,
    include_detail: bool = False,
) -> dict[str, Any]:
    drift_result = await db.execute(
        select(ClosingDriftItem)
        .where(ClosingDriftItem.closing_audit_id == audit.id)
        .order_by(ClosingDriftItem.id.asc())
    )
    drift_items = drift_result.scalars().all()

    gate_ids = sorted(
        {
            item.approval_gate_id
            for item in drift_items
            if item.approval_gate_id is not None
        }
    )
    gates_by_id: dict[int, ApprovalGate] = {}
    if gate_ids:
        gate_result = await db.execute(
            select(ApprovalGate).where(ApprovalGate.id.in_(gate_ids))
        )
        gates_by_id = {gate.id: gate for gate in gate_result.scalars().all()}
    gate_status_by_id = {
        gate_id: enum_value(gate.status) for gate_id, gate in gates_by_id.items()
    }
    approval_gate_id = gate_ids[0] if gate_ids else None

    artifact = (
        await db.get(Artifact, audit.upload_artifact_id)
        if audit.upload_artifact_id
        else None
    )
    latest_quote = (
        await db.get(Quote, audit.quote_id) if audit.quote_id is not None else None
    )
    raw_parser_output = (
        audit.raw_parser_output if isinstance(audit.raw_parser_output, dict) else {}
    )
    detected_terms = raw_parser_output.get("detected_terms")
    if not isinstance(detected_terms, dict):
        detected_terms = {
            "total_due": audit.detected_total_due,
            "cash_due": audit.detected_cash_due,
            "monthly_payment": audit.detected_monthly_payment,
            "apr_percent": audit.detected_apr,
            "term_months": audit.detected_term_months,
            "down_payment": audit.detected_down_payment,
            "trade_value": audit.detected_trade_allowance,
            "payoff": audit.detected_trade_payoff,
        }
    recommended_action = raw_parser_output.get("recommended_action")
    if not isinstance(recommended_action, str) or not recommended_action:
        recommended_action = (
            "Do not sign yet. Review the flagged drift items and require the dealer to correct the paperwork or explain the change in writing."
            if audit.material_drift
            else "Proceed carefully, but keep the paperwork attached to the request record."
        )
    clarification_message = (
        await db.get(Message, audit.clarification_message_id)
        if audit.clarification_message_id
        else None
    )
    acknowledgeable_count = sum(1 for item in drift_items if not item.requires_approval)
    acknowledged_count = sum(
        1
        for item in drift_items
        if not item.requires_approval and item.acknowledged_at is not None
    )

    payload = ClosingAuditOut(
        id=audit.id,
        request_id=audit.vehicle_request_id,
        conversation_id=audit.conversation_id,
        quote_id=audit.quote_id,
        artifact_id=audit.upload_artifact_id,
        upload_artifact_id=audit.upload_artifact_id,
        document_type=enum_value(audit.document_type),
        status=enum_value(audit.status),
        filename=artifact.filename if artifact is not None else None,
        uploaded_by_email=artifact.uploaded_by_email if artifact is not None else None,
        created_at=audit.created_at,
        updated_at=audit.updated_at,
        summary=audit.drift_summary or "Closing paperwork review recorded.",
        recommended_action=recommended_action,
        material_drift=bool(audit.material_drift),
        approval_gate_id=approval_gate_id,
        approval_gate_status=gate_status_by_id.get(approval_gate_id)
        if approval_gate_id is not None
        else None,
        latest_quote_clean_otd=latest_quote.clean_out_the_door_total
        if latest_quote is not None
        else None,
        expected_total_otd=audit.expected_total_otd,
        detected_total_due=audit.detected_total_due,
        detected_cash_due=audit.detected_cash_due,
        detected_monthly_payment=audit.detected_monthly_payment,
        detected_apr=audit.detected_apr,
        detected_term_months=audit.detected_term_months,
        detected_down_payment=audit.detected_down_payment,
        detected_trade_allowance=audit.detected_trade_allowance,
        detected_trade_payoff=audit.detected_trade_payoff,
        detected_doc_fee=audit.detected_doc_fee,
        detected_tax=audit.detected_tax,
        detected_title_registration=audit.detected_title_registration,
        detected_add_ons_total=audit.detected_add_ons_total,
        detected_other_fees_total=audit.detected_other_fees_total,
        confidence_score=audit.confidence_score,
        needs_buyer_review=bool(audit.needs_buyer_review),
        acknowledged_at=audit.acknowledged_at,
        acknowledged_by_buyer_id=audit.acknowledged_by_buyer_id,
        acknowledgement_note=audit.acknowledgement_note,
        acknowledgement_available=acknowledgeable_count > acknowledged_count,
        acknowledged_drift_item_count=acknowledged_count,
        acknowledgeable_drift_item_count=acknowledgeable_count,
        clarification_message_id=audit.clarification_message_id,
        clarification_requested_at=audit.clarification_requested_at,
        clarification_delivery_status=clarification_message.delivery_status
        if clarification_message is not None
        else None,
        clarification_policy_status=clarification_message.policy_status
        if clarification_message is not None
        else None,
        clarification_policy_decision=(
            clarification_message.policy_decision_json
            if clarification_message is not None
            and isinstance(clarification_message.policy_decision_json, dict)
            else None
        ),
        extracted_text_preview=(artifact.extracted_text or "")[:2500]
        if artifact is not None and include_detail
        else None,
        detected_terms=detected_terms,
        drift_items=[
            ClosingDriftItemOut.model_validate(
                await serialize_closing_drift_item(
                    db,
                    item,
                    gate_status_by_id=gate_status_by_id,
                    gates_by_id=gates_by_id,
                )
            )
            for item in drift_items
        ],
        source_artifact=await serialize_artifact(db, artifact)
        if artifact is not None and include_detail
        else None,
    )
    return payload.model_dump()


def serialize_dealer_contact_point(point: DealerContactPoint) -> dict[str, Any]:
    payload = serialize_model(point)
    if payload.get("metadata_json") is None:
        payload["metadata_json"] = {}
    return payload


def serialize_route_strategy(strategy: RouteStrategy) -> dict[str, Any]:
    payload = serialize_model(strategy)
    if payload.get("rationale_json") is None:
        payload["rationale_json"] = []
    return payload


def serialize_masked_number_binding(binding: MaskedNumberBinding) -> dict[str, Any]:
    payload = serialize_model(binding)
    if payload.get("metadata_json") is None:
        payload["metadata_json"] = {}
    return payload


def serialize_sms_bridge_state(state: SmsBridgeState) -> dict[str, Any]:
    payload = serialize_model(state)
    if payload.get("metadata_json") is None:
        payload["metadata_json"] = {}
    return payload


def serialize_webform_recipe(recipe: WebformRecipe) -> dict[str, Any]:
    payload = serialize_model(recipe)
    if payload.get("recipe_json") is None:
        payload["recipe_json"] = {}
    return payload


def serialize_contact_evidence(evidence: ContactEvidence) -> dict[str, Any]:
    payload = serialize_model(evidence)
    if payload.get("payload_json") is None:
        payload["payload_json"] = {}
    return payload


def serialize_voice_call_attempt(attempt: VoiceCallAttempt) -> dict[str, Any]:
    payload = serialize_model(attempt)
    if payload.get("structured_result_json") is None:
        payload["structured_result_json"] = {}
    if payload.get("raw_event_json") is None:
        payload["raw_event_json"] = {}
    payload["transcript_preview"] = (attempt.transcript_text or "").strip()[
        :500
    ] or None
    payload["do_not_call"] = bool(attempt.do_not_call_requested_at)
    return payload


def mask_phone_number(value: str | None) -> str | None:
    normalized = normalize_sms_phone(value)
    if not normalized or len(normalized) < 4:
        return None
    return f"***{normalized[-4:]}"


def serialize_conversation_voice_attempt(attempt: VoiceCallAttempt) -> dict[str, Any]:
    structured_result = (
        attempt.structured_result_json
        if isinstance(attempt.structured_result_json, dict)
        else {}
    )
    invalid_contact_reason = structured_result.get("invalid_contact_reason")
    if (
        not invalid_contact_reason
        and attempt.call_result == "failed"
        and not attempt.followup_contact_email
    ):
        invalid_contact_reason = structured_result.get("rejection_reason")
    return {
        "id": attempt.id,
        "conversation_id": attempt.conversation_id,
        "dealer_id": attempt.dealer_id,
        "vehicle_request_id": attempt.vehicle_request_id,
        "status": attempt.status,
        "call_result": attempt.call_result,
        "answered_by": attempt.answered_by,
        "started_at": attempt.started_at.isoformat() if attempt.started_at else None,
        "answered_at": attempt.answered_at.isoformat() if attempt.answered_at else None,
        "ended_at": attempt.ended_at.isoformat() if attempt.ended_at else None,
        "duration_seconds": attempt.duration_seconds,
        "attempt_number": attempt.attempt_number,
        "purpose": attempt.purpose,
        "summary": attempt.summary,
        "target_phone_masked": mask_phone_number(attempt.target_phone),
        "followup_channel": attempt.followup_channel,
        "followup_contact_name": attempt.followup_contact_name,
        "followup_contact_email": attempt.followup_contact_email,
        "invalid_contact_reason": str(invalid_contact_reason)
        if invalid_contact_reason
        else None,
        "created_at": attempt.created_at.isoformat() if attempt.created_at else None,
        "updated_at": attempt.updated_at.isoformat() if attempt.updated_at else None,
    }


def serialize_webchat_transcript(entry: WebchatTranscript) -> dict[str, Any]:
    payload = serialize_model(entry)
    if payload.get("extracted_emails_json") is None:
        payload["extracted_emails_json"] = []
    if payload.get("metadata_json") is None:
        payload["metadata_json"] = {}
    return payload


async def serialize_contact_discovery_attempt(
    db: AsyncSession,
    attempt: ContactDiscoveryAttempt,
) -> dict[str, Any]:
    payload = serialize_model(attempt)
    if payload.get("metrics_json") is None:
        payload["metrics_json"] = {}
    if payload.get("trust_reasons_json") is None:
        payload["trust_reasons_json"] = []
    transcript_count_result = await db.execute(
        select(func.count(WebchatTranscript.id)).where(
            WebchatTranscript.contact_discovery_attempt_id == attempt.id
        )
    )
    evidence_result = await db.execute(
        select(ContactEvidence)
        .where(ContactEvidence.contact_discovery_attempt_id == attempt.id)
        .order_by(ContactEvidence.id.asc())
    )
    payload["transcript_count"] = int(transcript_count_result.scalar_one() or 0)
    payload["evidence"] = [
        serialize_contact_evidence(item) for item in evidence_result.scalars().all()
    ]
    return payload


async def serialize_webform_attempt(
    db: AsyncSession, attempt: WebformAttempt
) -> dict[str, Any]:
    payload = serialize_model(attempt)
    if payload.get("request_payload_json") is None:
        payload["request_payload_json"] = {}
    if payload.get("result_json") is None:
        payload["result_json"] = {}
    evidence_result = await db.execute(
        select(ContactEvidence)
        .where(ContactEvidence.webform_attempt_id == attempt.id)
        .order_by(ContactEvidence.id.asc())
    )
    payload["evidence"] = [
        serialize_contact_evidence(item) for item in evidence_result.scalars().all()
    ]
    return payload


async def load_message_dealer_tags(
    db: AsyncSession, message_id: int
) -> list[dict[str, Any]]:
    tag_result = await db.execute(
        select(DealerEventTag)
        .where(DealerEventTag.message_id == message_id)
        .order_by(DealerEventTag.confidence.desc(), DealerEventTag.id.asc())
    )
    return [serialize_dealer_event_tag(tag) for tag in tag_result.scalars().all()]


async def load_conversation_dealer_tags(
    db: AsyncSession, conversation_id: int
) -> list[dict[str, Any]]:
    tag_result = await db.execute(
        select(DealerEventTag)
        .where(DealerEventTag.conversation_id == conversation_id)
        .order_by(DealerEventTag.confidence.desc(), DealerEventTag.id.desc())
    )
    rolled_up: dict[str, DealerEventTag] = {}
    for tag in tag_result.scalars().all():
        current = rolled_up.get(tag.tag)
        if current is None or tag.confidence > current.confidence:
            rolled_up[tag.tag] = tag
    return [serialize_dealer_event_tag(tag) for tag in rolled_up.values()]


async def serialize_message(db: AsyncSession, message: Message) -> dict[str, Any]:
    payload = serialize_model(message, exclude={"raw_payload"})
    payload["direction"] = (
        message.direction.value
        if hasattr(message.direction, "value")
        else message.direction
    )
    payload["channel"] = (
        message.channel.value if hasattr(message.channel, "value") else message.channel
    )
    raw_payload = message.raw_payload if isinstance(message.raw_payload, dict) else {}
    invalid_contact_reason = None
    if (message.delivery_status or "") == "invalid_contact" or (
        message.policy_status or ""
    ) == "invalid_contact":
        invalid_contact_reason = (
            raw_payload.get("invalidated_reason")
            or raw_payload.get("invalid_contact_reason")
            or "invalid_contact"
        )
        payload["to_address"] = None
        payload["external_to"] = None
    payload["invalid_contact_reason"] = invalid_contact_reason
    attachment_result = await db.execute(
        select(MessageAttachment)
        .where(MessageAttachment.message_id == message.id)
        .order_by(MessageAttachment.id.asc())
    )
    delivery_result = await db.execute(
        select(EmailDeliveryEvent)
        .where(EmailDeliveryEvent.message_id == message.id)
        .order_by(EmailDeliveryEvent.occurred_at.asc(), EmailDeliveryEvent.id.asc())
    )
    payload["attachments"] = [
        serialize_message_attachment(attachment)
        for attachment in attachment_result.scalars().all()
    ]
    payload["delivery_events"] = [
        serialize_delivery_event(event) for event in delivery_result.scalars().all()
    ]
    payload["dealer_tags"] = await load_message_dealer_tags(db, message.id)
    return payload


def serialize_fee_line(fee: FeeLine) -> dict[str, Any]:
    line_type = (
        fee.line_type.value if hasattr(fee.line_type, "value") else str(fee.line_type)
    )
    flag_reason = fee_flag_reason(fee)
    return {
        "id": fee.id,
        "type": line_type,
        "label": fee.label,
        "amount": fee.amount,
        "is_mandatory": fee.is_mandatory,
        "is_suspicious": fee.is_suspicious,
        "notes": fee.notes,
        "flag_reason": flag_reason,
    }


def fee_flag_reason(fee: FeeLine) -> str | None:
    line_type = (
        fee.line_type.value if hasattr(fee.line_type, "value") else str(fee.line_type)
    )
    if not (
        fee.is_suspicious
        or (line_type == FeeLineType.ADDON.value and not fee.is_mandatory)
    ):
        return None

    label = (fee.label or "").lower()
    if "protection" in label:
        return "Protection products are dealer add-ons, not government taxes, title, or registration fees."
    if any(
        token in label for token in ("nitrogen", "etch", "paint", "tint", "coating")
    ):
        return "This looks like a dealer-installed appearance/protection product that can usually be removed or discounted."
    if line_type == FeeLineType.ADDON.value and not fee.is_mandatory:
        return "Marked optional or removable, so it is excluded from clean OTD."
    return "Flagged as a dealer add-on or non-government fee that needs dealer confirmation."


async def serialize_quote(db: AsyncSession, quote: Quote) -> dict[str, Any]:
    fee_result = await db.execute(
        select(FeeLine).where(FeeLine.quote_id == quote.id).order_by(FeeLine.id.asc())
    )
    fee_lines = fee_result.scalars().all()
    serialized_quote = serialize_model(quote)
    financials = quote_financials_from_models(quote, fee_lines)
    serialized_quote["fees"] = [serialize_fee_line(fee) for fee in fee_lines]
    serialized_quote["has_suspicious_fees"] = financials.suspicious_fees_cents > 0
    serialized_quote["suspicious_fees_total"] = cents_to_float(
        financials.suspicious_fees_cents
    )
    serialized_quote["clean_out_the_door_total"] = (
        quote.clean_out_the_door_total
        if quote.clean_out_the_door_total is not None
        else cents_to_float(financials.clean_otd_cents)
    )
    return serialized_quote


def normalized_fee_type(fee: FeeLine) -> str:
    line_type = (
        fee.line_type.value if hasattr(fee.line_type, "value") else str(fee.line_type)
    )
    return {
        FeeLineType.DOC.value: "doc_fee",
        FeeLineType.ADDON.value: "dealer_add_on",
        FeeLineType.TAX.value: "tax",
        FeeLineType.REGISTRATION.value: "registration",
        FeeLineType.REBATE.value: "incentive",
        FeeLineType.FINANCE_CONDITION.value: "incentive",
        FeeLineType.OTHER.value: "other",
    }.get(line_type, line_type)


def serialize_normalized_fee_line(fee: FeeLine) -> dict[str, Any]:
    return {
        "id": fee.id,
        "label": fee.label,
        "amount": fee.amount,
        "fee_type": normalized_fee_type(fee),
        "is_mandatory": bool(fee.is_mandatory),
        "is_suspicious": bool(fee.is_suspicious),
        "needs_clarification": bool(getattr(fee, "needs_clarification", False)),
        "raw_text": getattr(fee, "raw_text", None),
        "flag_reason": fee_flag_reason(fee),
    }


def normalized_quote_status(quote: Quote) -> str:
    status = quote.status.value if hasattr(quote.status, "value") else str(quote.status)
    if status == QuoteStatus.DRAFT.value and bool(
        getattr(quote, "needs_clarification", False)
    ):
        return QuoteStatus.NEEDS_CLARIFICATION.value
    return status


def quote_raw_parser_output(quote: Quote) -> dict[str, Any]:
    raw_output = getattr(quote, "raw_parser_output", None)
    if isinstance(raw_output, dict):
        return raw_output
    return {}


async def serialize_normalized_quote(db: AsyncSession, quote: Quote) -> dict[str, Any]:
    fee_result = await db.execute(
        select(FeeLine).where(FeeLine.quote_id == quote.id).order_by(FeeLine.id.asc())
    )
    fee_lines = fee_result.scalars().all()
    raw_output = quote_raw_parser_output(quote)
    financials = quote_financials_from_models(quote, fee_lines)
    vehicle_request_id = getattr(quote, "vehicle_request_id", None)
    buyer_id = getattr(quote, "buyer_id", None)
    if vehicle_request_id is None or buyer_id is None:
        conversation = await db.get(Conversation, quote.conversation_id)
        if conversation is not None:
            vehicle_request_id = vehicle_request_id or conversation.vehicle_request_id
            buyer_id = buyer_id or conversation.buyer_id
    needs_clarification = bool(
        getattr(quote, "needs_clarification", False)
        or normalized_quote_status(quote) == QuoteStatus.NEEDS_CLARIFICATION.value
        or (quote.parse_confidence or 0) < 0.65
    )
    clarification_reason = getattr(quote, "clarification_reason", None)
    if needs_clarification and not clarification_reason:
        clarification_reason = "Quote needs buyer-visible review because parser confidence or itemization is incomplete."

    return {
        "id": quote.id,
        "buyer_id": buyer_id,
        "vehicle_request_id": vehicle_request_id,
        "dealer_id": quote.dealer_id,
        "upload_artifact_id": quote.source_artifact_id,
        "source_type": getattr(quote, "source_type", None)
        or (
            "upload"
            if quote.source_artifact_id
            else "email"
            if quote.source_message_id
            else "parser_stub"
        ),
        "status": normalized_quote_status(quote),
        "msrp": raw_output.get("msrp"),
        "sale_price": quote.vehicle_price,
        "dealer_discount": quote.dealer_discount or 0,
        "incentives": quote.manufacturer_incentives or 0,
        "dealer_add_ons": quote.dealer_addons_total or 0,
        "doc_fee": quote.doc_fee or 0,
        "tax": quote.tax or 0,
        "title_registration": quote.registration or 0,
        "other_fees": quote.other_fees_total or 0,
        "total_otd": quote.out_the_door_total or 0,
        "clean_otd": quote.clean_out_the_door_total
        if quote.clean_out_the_door_total is not None
        else cents_to_float(financials.clean_otd_cents),
        "confidence_score": quote.parse_confidence or 0,
        "needs_clarification": needs_clarification,
        "clarification_reason": clarification_reason,
        "raw_parser_output": raw_output,
        "fee_lines": [serialize_normalized_fee_line(fee) for fee in fee_lines],
        "created_at": quote.created_at.isoformat()
        if getattr(quote, "created_at", None)
        else None,
        "updated_at": quote.updated_at.isoformat()
        if getattr(quote, "updated_at", None)
        else None,
    }


async def ensure_artifact_access(
    db: AsyncSession,
    request: Request,
    artifact_id: str,
) -> Artifact:
    artifact = await db.get(Artifact, artifact_id)
    if artifact is None:
        raise HTTPException(status_code=404, detail="Upload artifact not found")

    buyer = await require_buyer(request, db)
    if artifact.buyer_id is not None and artifact.buyer_id != buyer.id:
        raise HTTPException(status_code=404, detail="Upload artifact not found")
    if artifact.vehicle_request_id is None:
        raise HTTPException(
            status_code=400,
            detail="Upload artifact is not attached to a vehicle request",
        )
    await ensure_request_access(db, request, artifact.vehicle_request_id)
    return artifact


async def ensure_quote_access(
    db: AsyncSession,
    request: Request,
    quote_id: int,
) -> tuple[Quote, Conversation | None, VehicleRequest]:
    quote = await db.get(Quote, quote_id)
    if quote is None:
        raise HTTPException(status_code=404, detail="Quote not found")

    conversation = (
        await db.get(Conversation, quote.conversation_id)
        if quote.conversation_id
        else None
    )
    request_id = getattr(quote, "vehicle_request_id", None) or (
        conversation.vehicle_request_id if conversation is not None else None
    )
    if request_id is None:
        raise HTTPException(status_code=404, detail="Quote not found")
    vehicle_request = await ensure_request_access(db, request, request_id)
    return quote, conversation, vehicle_request


async def load_quote_ids_by_artifact_id(
    db: AsyncSession,
    artifact_ids: list[str],
) -> dict[str, list[int]]:
    unique_ids = list(
        dict.fromkeys(artifact_id for artifact_id in artifact_ids if artifact_id)
    )
    if not unique_ids:
        return {}

    quote_result = await db.execute(
        select(Quote.source_artifact_id, Quote.id)
        .where(Quote.source_artifact_id.in_(unique_ids))
        .order_by(Quote.source_artifact_id.asc(), Quote.id.desc())
    )
    quote_ids_by_artifact: dict[str, list[int]] = {
        artifact_id: [] for artifact_id in unique_ids
    }
    for artifact_id, quote_id in quote_result.all():
        if artifact_id:
            quote_ids_by_artifact.setdefault(artifact_id, []).append(quote_id)
    return quote_ids_by_artifact


async def serialize_artifact(
    db: AsyncSession,
    artifact: Artifact,
    *,
    quote_ids: list[int] | None = None,
) -> dict[str, Any]:
    serialized_artifact = serialize_model(artifact, exclude={"blob_bytes"})
    if quote_ids is None:
        quote_ids = (await load_quote_ids_by_artifact_id(db, [artifact.id])).get(
            artifact.id, []
        )
    serialized_artifact["quote_ids"] = quote_ids
    return serialized_artifact


def artifact_content_disposition(artifact: Artifact) -> str:
    content_type = (artifact.content_type or "").split(";", 1)[0].strip().lower()
    disposition = (
        "inline"
        if content_type in {"application/pdf", "image/jpeg", "image/png", "text/plain"}
        else "attachment"
    )
    filename = (
        re.sub(r"[^A-Za-z0-9._ -]+", "_", artifact.filename or "artifact.bin").strip()
        or "artifact.bin"
    )
    return f'{disposition}; filename="{filename}"'


def serialize_inventory_unit(unit: InventoryUnit) -> dict[str, Any]:
    serialized = serialize_model(unit)
    if serialized.get("source_metadata") is None:
        serialized["source_metadata"] = {}
    return serialized


async def load_inventory_source(
    db: AsyncSession, source_id: int | None
) -> InventorySource | None:
    if source_id is None:
        return None
    return await db.get(InventorySource, source_id)


def serialize_market_comparable_set(
    comparable_set: MarketComparableSet,
    *,
    allowed_claim_level: str,
) -> dict[str, Any]:
    return {
        "market_comparable_set_id": comparable_set.id,
        "comparable_count": comparable_set.comparable_count,
        "dealer_count": comparable_set.dealer_count,
        "median_advertised_price": comparable_set.median_advertised_price,
        "median_msrp": comparable_set.median_msrp,
        "median_discount_from_msrp": comparable_set.median_discount_from_msrp,
        "target_price_gap": comparable_set.target_price_gap,
        "target_discount_gap": comparable_set.target_discount_gap,
        "confidence_score": comparable_set.confidence_score,
        "allowed_claim_level": allowed_claim_level,
    }


def serialize_outreach_hook_response(
    hook: OutreachHook,
    *,
    policy_status: str,
    reasons: list[str] | None = None,
    message_id: int | None = None,
) -> dict[str, Any]:
    return {
        "conversation_id": hook.conversation_id,
        "message_id": message_id,
        "outreach_hook_id": hook.id,
        "policy_status": policy_status,
        "subject": hook.subject,
        "body_text": hook.body_text,
        "hook_type": hook.hook_type,
        "claim_level": hook.claim_level,
        "reasons": reasons or [],
    }


async def persist_blob_artifact(
    db: AsyncSession,
    *,
    filename: str,
    content_type: str | None,
    blob_bytes: bytes,
    vehicle_request_id: int | None,
    conversation_id: int | None,
    uploaded_by_email: str | None,
    enable_image_ocr: bool = False,
) -> Artifact:
    prepared = prepare_artifact(
        filename=filename,
        content_type=content_type,
        blob_bytes=blob_bytes,
        enable_image_ocr=enable_image_ocr,
    )
    buyer_id = None
    if vehicle_request_id is not None:
        vehicle_request = await db.get(VehicleRequest, vehicle_request_id)
        buyer_id = vehicle_request.buyer_id if vehicle_request is not None else None
    artifact = Artifact(
        id=prepared.artifact_id,
        buyer_id=buyer_id,
        vehicle_request_id=vehicle_request_id,
        conversation_id=conversation_id,
        filename=prepared.filename,
        content_type=prepared.content_type,
        size_bytes=prepared.size_bytes,
        sha256=prepared.sha256,
        extracted_text=prepared.extracted_text,
        uploaded_by_email=uploaded_by_email,
        storage_key=prepared.artifact_id,
        artifact_type=infer_artifact_type(prepared.filename, prepared.content_type),
        status="uploaded",
        blob_bytes=persist_artifact_blob(prepared.artifact_id, prepared.blob_bytes),
    )
    db.add(artifact)
    await db.flush()
    return artifact


def infer_artifact_type(filename: str | None, content_type: str | None) -> str:
    normalized_name = (filename or "").lower()
    normalized_type = (content_type or "").split(";", 1)[0].strip().lower()
    if normalized_type == "application/pdf" or normalized_name.endswith(".pdf"):
        return "quote_pdf"
    if normalized_type.startswith("image/") or normalized_name.endswith(
        (".png", ".jpg", ".jpeg", ".webp")
    ):
        return "quote_image"
    if normalized_type in {"text/plain", "text/html"} or normalized_name.endswith(
        (".txt", ".html", ".htm")
    ):
        return "quote_text"
    if normalized_type == "message/rfc822" or normalized_name.endswith(".eml"):
        return "email_attachment"
    return "other"


async def list_closing_audit_events_for_request(
    db: AsyncSession,
    *,
    request_id: int,
) -> list[dict[str, Any]]:
    audit_result = await db.execute(
        select(ClosingAudit)
        .where(ClosingAudit.vehicle_request_id == request_id)
        .order_by(ClosingAudit.created_at.desc(), ClosingAudit.id.desc())
    )
    audits = audit_result.scalars().all()
    if audits:
        return [
            await serialize_closing_audit_record(db, audit, include_detail=False)
            for audit in audits
        ]

    result = await db.execute(
        select(AuditEvent)
        .where(
            AuditEvent.entity_type == "vehicle_request",
            AuditEvent.entity_id == str(request_id),
            AuditEvent.event_type == "closing_audit.completed",
        )
        .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
    )
    return [serialize_closing_audit_event(event) for event in result.scalars().all()]


async def latest_quote_for_conversation(
    db: AsyncSession, conversation_id: int
) -> Quote | None:
    result = await db.execute(
        select(Quote)
        .where(Quote.conversation_id == conversation_id)
        .order_by(Quote.id.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def persist_manual_dealer_tag(
    db: AsyncSession,
    *,
    conversation_id: int,
    quote_id: int | None,
    tag_id: str,
    evidence_ref: str,
    confidence: float = 1.0,
) -> DealerEventTag:
    tag = DealerEventTag(
        conversation_id=conversation_id,
        quote_id=quote_id,
        tag=tag_id,
        confidence=confidence,
        evidence_ref=evidence_ref[:255],
    )
    db.add(tag)
    await db.flush()
    return tag


async def serialize_conversation(
    db: AsyncSession, conversation: Conversation
) -> dict[str, Any]:
    dealer = (
        await db.get(Dealer, conversation.dealer_id) if conversation.dealer_id else None
    )
    contact_target = (
        await resolve_conversation_sms_target(db, conversation)
        if conversation.channel == ConversationChannel.SMS
        else resolve_conversation_email_target(conversation, dealer)
    )
    message_result = await db.execute(
        select(Message)
        .where(Message.conversation_id == conversation.id)
        .order_by(Message.id.asc())
    )
    quote_result = await db.execute(
        select(Quote)
        .where(Quote.conversation_id == conversation.id)
        .order_by(Quote.id.desc())
    )
    voice_attempt_result = await db.execute(
        select(VoiceCallAttempt)
        .where(VoiceCallAttempt.conversation_id == conversation.id)
        .order_by(VoiceCallAttempt.created_at.desc(), VoiceCallAttempt.id.desc())
    )
    return {
        "id": conversation.id,
        "state": conversation.state.value
        if hasattr(conversation.state, "value")
        else str(conversation.state),
        "channel": conversation.channel.value
        if hasattr(conversation.channel, "value")
        else str(conversation.channel),
        "subject_line": conversation.subject_line,
        "dealer_email": conversation.dealer_email,
        "channel_strategy": conversation.channel_strategy,
        "preferred_record_channel": conversation.preferred_record_channel,
        "masked_number_binding_id": conversation.masked_number_binding_id,
        "route_strategy_id": conversation.route_strategy_id,
        "contact_target": contact_target,
        "last_message_at": conversation.last_message_at.isoformat()
        if conversation.last_message_at
        else None,
        "dealer": serialize_dealer(dealer) if dealer else None,
        "messages": [
            await serialize_message(db, message)
            for message in message_result.scalars().all()
        ],
        "quotes": [
            await serialize_quote(db, quote) for quote in quote_result.scalars().all()
        ],
        "voice_attempts": [
            serialize_conversation_voice_attempt(attempt)
            for attempt in voice_attempt_result.scalars().all()
        ],
        "dealer_tags": await load_conversation_dealer_tags(db, conversation.id),
    }


def resolve_conversation_email_target(
    conversation: Conversation, dealer: Dealer | None
) -> str | None:
    email_target = (conversation.dealer_email or "").strip().lower()
    if email_target and "@" in email_target:
        return email_target
    dealer_email = (
        (dealer.contact_email or "").strip().lower() if dealer is not None else ""
    )
    return dealer_email or None


async def resolve_conversation_sms_target(
    db: AsyncSession,
    conversation: Conversation,
) -> str | None:
    binding = await active_masked_binding_for_conversation(db, conversation.id)
    if binding is not None and binding.external_number:
        return normalize_sms_phone(binding.external_number)
    state = await latest_sms_bridge_state(db, conversation.id)
    if state is not None and state.dealer_phone:
        return normalize_sms_phone(state.dealer_phone)
    return None


def require_admin_operator(request: Request) -> tuple[str, str, str]:
    if not getattr(request.state, "api_access_authorized", False):
        raise HTTPException(status_code=403, detail="Admin operator access required")
    role = request.headers.get(OPERATOR_ROLE_HEADER, "").strip().lower()
    email = request.headers.get(OPERATOR_EMAIL_HEADER, "").strip().lower()
    name = request.headers.get(OPERATOR_NAME_HEADER, "").strip() or email or "operator"
    if (
        role != "admin"
        or not email
        or (
            request.headers.get(OPERATOR_SESSION_VERSION_HEADER)
            and not getattr(request.state, "operator_identity_authorized", False)
        )
    ):
        raise HTTPException(status_code=403, detail="Admin operator access required")
    return email, name, role


def require_operator(request: Request) -> tuple[str, str, str]:
    if not getattr(request.state, "api_access_authorized", False):
        raise HTTPException(status_code=403, detail="Operator access required")
    role = request.headers.get(OPERATOR_ROLE_HEADER, "").strip().lower()
    email = request.headers.get(OPERATOR_EMAIL_HEADER, "").strip().lower()
    name = request.headers.get(OPERATOR_NAME_HEADER, "").strip() or email or "operator"
    if (
        role not in {"admin", "operator"}
        or not email
        or (
            request.headers.get(OPERATOR_SESSION_VERSION_HEADER)
            and not getattr(request.state, "operator_identity_authorized", False)
        )
    ):
        raise HTTPException(status_code=403, detail="Operator access required")
    return email, name, role


async def current_buyer(request: Request, db: AsyncSession) -> Buyer | None:
    oidc_claims = getattr(request.state, "oidc_access_token_claims", None)
    if isinstance(oidc_claims, dict):
        mapped = await buyer_for_oidc_claims(
            db,
            oidc_claims,
            create_if_missing=False,
            link_existing_by_email=False,
        )
        if mapped is None:
            raise HTTPException(
                status_code=401, detail="OIDC identity is not linked to an active buyer"
            )
        buyer = mapped[0]
        remember_authenticated_buyer(request, buyer)
        return buyer

    cookie_buyer = await buyer_from_session_cookie(request, db)
    if cookie_buyer is not None:
        remember_authenticated_buyer(request, cookie_buyer)
        return cookie_buyer

    if not bool(getattr(request.state, "api_access_authorized", False)):
        return None

    raw_id = request.headers.get(BUYER_ID_HEADER, "").strip()
    if raw_id.isdigit():
        buyer = await db.get(Buyer, int(raw_id))
        buyer_email = normalize_buyer_email(
            request.headers.get(BUYER_EMAIL_HEADER, "")
        )
        raw_session_version = request.headers.get(
            BUYER_SESSION_VERSION_HEADER, ""
        ).strip()
        try:
            session_version = int(raw_session_version) if raw_session_version else None
        except ValueError:
            return None
        if (
            buyer is not None
            and buyer.active
            and (
                session_version is None
                or not buyer_email
                or normalize_buyer_email(buyer.email or "") == buyer_email
            )
            and (
                session_version is None
                or int(buyer.session_version or 1) == session_version
            )
        ):
            remember_authenticated_buyer(request, buyer)
            return buyer
        return None

    buyer_email = normalize_buyer_email(request.headers.get(BUYER_EMAIL_HEADER, ""))
    if not buyer_email:
        return None

    result = await db.execute(select(Buyer).where(Buyer.email == buyer_email))
    buyer = result.scalar_one_or_none()
    if buyer is not None and buyer.active:
        raw_session_version = request.headers.get(
            BUYER_SESSION_VERSION_HEADER, ""
        ).strip()
        try:
            session_version = int(raw_session_version) if raw_session_version else None
        except ValueError:
            return None
        if (
            session_version is not None
            and int(buyer.session_version or 1) != session_version
        ):
            return None
        remember_authenticated_buyer(request, buyer)
        return buyer
    return None


async def require_buyer(request: Request, db: AsyncSession) -> Buyer:
    buyer = await current_buyer(request, db)
    if buyer is None:
        raise HTTPException(status_code=401, detail="Buyer authentication required")
    return buyer


from services.api.zenguide import build_zenguide_router
from services.api.buyer_notification_routes import (
    build_buyer_notification_router,
)


app.include_router(build_zenguide_router(require_buyer))
from services.api.mobile_auth import native_login_response, router as mobile_auth_router
app.include_router(mobile_auth_router)
app.include_router(build_buyer_notification_router())
from services.api.pilot import build_pilot_router
from packages.db.pilot_models import PilotEngagement
from services.pilot.contract import business_deadline as pilot_business_deadline
app.include_router(build_pilot_router(require_buyer, require_operator, require_admin_operator))


async def ensure_request_access(
    db: AsyncSession,
    request: Request,
    request_id: int,
) -> VehicleRequest:
    vehicle_request = await db.get(VehicleRequest, request_id)
    if vehicle_request is None:
        raise HTTPException(status_code=404, detail="Request not found")

    buyer = await current_buyer(request, db)
    if buyer is not None and vehicle_request.buyer_id != buyer.id:
        raise HTTPException(status_code=404, detail="Request not found")
    if buyer is None and not has_operator_session(request):
        raise HTTPException(status_code=401, detail="Buyer authentication required")
    if buyer is None and vehicle_request.buyer_id:
        request_buyer = await db.get(Buyer, vehicle_request.buyer_id)
        if is_internal_buyer_record(request_buyer):
            raise HTTPException(status_code=404, detail="Request not found")

    return vehicle_request


async def ensure_buyer_request_access(
    db: AsyncSession,
    request: Request,
    request_id: int,
) -> tuple[Buyer, VehicleRequest]:
    buyer = await require_buyer(request, db)
    vehicle_request = await db.get(VehicleRequest, request_id)
    if vehicle_request is None or vehicle_request.buyer_id != buyer.id:
        raise HTTPException(status_code=404, detail="Request not found")
    return buyer, vehicle_request


async def serialize_buyer_profile(db: AsyncSession, buyer: Buyer) -> dict[str, Any]:
    payload = serialize_buyer(buyer)
    active_request_count_result = await db.execute(
        select(func.count(VehicleRequest.id)).where(
            VehicleRequest.buyer_id == buyer.id,
            VehicleRequest.status.notin_(
                [RequestStatus.COMPLETED, RequestStatus.ABANDONED]
            ),
        )
    )
    latest_request_result = await db.execute(
        select(func.max(VehicleRequest.created_at)).where(
            VehicleRequest.buyer_id == buyer.id
        )
    )
    latest_request_at = latest_request_result.scalar_one_or_none()
    payload["active"] = bool(buyer.active)
    payload["account_status"] = buyer.account_status
    payload["active_request_count"] = int(active_request_count_result.scalar_one() or 0)
    payload["latest_request_at"] = (
        latest_request_at.isoformat() if latest_request_at else None
    )
    return payload


def has_operator_session(request: Request) -> bool:
    return bool(
        normalize_operator_email(request.headers.get(OPERATOR_EMAIL_HEADER, ""))
    )


def remember_authenticated_buyer(request: Request, buyer: Buyer) -> None:
    request.state.authenticated_buyer_id = str(buyer.id)
    request.state.authenticated_buyer_email = buyer.email or ""
    request.state.authenticated_buyer_name = buyer.legal_name or ""


async def load_buyers_by_id(db: AsyncSession, buyer_ids: list[int]) -> dict[int, Buyer]:
    unique_ids = list(dict.fromkeys(buyer_id for buyer_id in buyer_ids if buyer_id))
    if not unique_ids:
        return {}
    result = await db.execute(select(Buyer).where(Buyer.id.in_(unique_ids)))
    return {buyer.id: buyer for buyer in result.scalars().all()}


async def load_dealers_by_id(
    db: AsyncSession, dealer_ids: list[int]
) -> dict[int, Dealer]:
    unique_ids = list(dict.fromkeys(dealer_id for dealer_id in dealer_ids if dealer_id))
    if not unique_ids:
        return {}
    result = await db.execute(select(Dealer).where(Dealer.id.in_(unique_ids)))
    return {dealer.id: dealer for dealer in result.scalars().all()}


async def load_vehicle_requests_by_id(
    db: AsyncSession,
    request_ids: list[int],
) -> dict[int, VehicleRequest]:
    unique_ids = list(
        dict.fromkeys(request_id for request_id in request_ids if request_id)
    )
    if not unique_ids:
        return {}
    result = await db.execute(
        select(VehicleRequest).where(VehicleRequest.id.in_(unique_ids))
    )
    return {
        vehicle_request.id: vehicle_request
        for vehicle_request in result.scalars().all()
    }


async def load_artifacts_by_id(
    db: AsyncSession, artifact_ids: list[str]
) -> dict[str, Artifact]:
    unique_ids = list(
        dict.fromkeys(artifact_id for artifact_id in artifact_ids if artifact_id)
    )
    if not unique_ids:
        return {}
    result = await db.execute(select(Artifact).where(Artifact.id.in_(unique_ids)))
    return {artifact.id: artifact for artifact in result.scalars().all()}


def coerce_positive_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, str):
        normalized = value.strip()
        if normalized.isdigit():
            parsed = int(normalized)
            return parsed if parsed > 0 else None
    return None


def payload_int_values(payload: dict[str, Any], *keys: str) -> set[int]:
    values: set[int] = set()
    for key in keys:
        parsed = coerce_positive_int(payload.get(key))
        if parsed is not None:
            values.add(parsed)
    return values


def payload_text_values(payload: dict[str, Any], *keys: str) -> set[str]:
    values: set[str] = set()
    for key in keys:
        raw = payload.get(key)
        if isinstance(raw, str) and raw.strip():
            values.add(raw.strip())
    return values


async def load_conversations_by_id(
    db: AsyncSession, conversation_ids: list[int]
) -> dict[int, Conversation]:
    unique_ids = list(
        dict.fromkeys(
            conversation_id for conversation_id in conversation_ids if conversation_id
        )
    )
    if not unique_ids:
        return {}
    result = await db.execute(
        select(Conversation).where(Conversation.id.in_(unique_ids))
    )
    return {conversation.id: conversation for conversation in result.scalars().all()}


async def load_approval_gates_by_id(
    db: AsyncSession, gate_ids: list[int]
) -> dict[int, ApprovalGate]:
    unique_ids = list(dict.fromkeys(gate_id for gate_id in gate_ids if gate_id))
    if not unique_ids:
        return {}
    result = await db.execute(
        select(ApprovalGate).where(ApprovalGate.id.in_(unique_ids))
    )
    return {gate.id: gate for gate in result.scalars().all()}


async def load_messages_by_id(
    db: AsyncSession, message_ids: list[int]
) -> dict[int, Message]:
    unique_ids = list(
        dict.fromkeys(message_id for message_id in message_ids if message_id)
    )
    if not unique_ids:
        return {}
    result = await db.execute(select(Message).where(Message.id.in_(unique_ids)))
    return {message.id: message for message in result.scalars().all()}


async def load_quotes_by_id(db: AsyncSession, quote_ids: list[int]) -> dict[int, Quote]:
    unique_ids = list(dict.fromkeys(quote_id for quote_id in quote_ids if quote_id))
    if not unique_ids:
        return {}
    result = await db.execute(select(Quote).where(Quote.id.in_(unique_ids)))
    return {quote.id: quote for quote in result.scalars().all()}


@dataclass(frozen=True)
class InternalRecordLookup:
    buyer_ids: set[int]
    request_ids: set[int]
    conversation_ids: set[int]
    gate_ids: set[int]
    message_ids: set[int]
    quote_ids: set[int]
    artifact_ids: set[str]


async def build_internal_record_lookup(
    db: AsyncSession,
    *,
    buyer_ids: list[int] | None = None,
    request_ids: list[int] | None = None,
    conversation_ids: list[int] | None = None,
    gate_ids: list[int] | None = None,
    message_ids: list[int] | None = None,
    quote_ids: list[int] | None = None,
    artifact_ids: list[str] | None = None,
) -> InternalRecordLookup:
    candidate_buyer_ids = set(buyer_ids or [])
    candidate_request_ids = set(request_ids or [])
    candidate_conversation_ids = set(conversation_ids or [])
    candidate_gate_ids = set(gate_ids or [])
    candidate_message_ids = set(message_ids or [])
    candidate_quote_ids = set(quote_ids or [])
    candidate_artifact_ids = set(artifact_ids or [])

    gates_by_id = await load_approval_gates_by_id(db, list(candidate_gate_ids))
    for gate in gates_by_id.values():
        if gate.buyer_id:
            candidate_buyer_ids.add(gate.buyer_id)
        if gate.vehicle_request_id:
            candidate_request_ids.add(gate.vehicle_request_id)
        if gate.conversation_id:
            candidate_conversation_ids.add(gate.conversation_id)
        if gate.message_id:
            candidate_message_ids.add(gate.message_id)

    messages_by_id = await load_messages_by_id(db, list(candidate_message_ids))
    for message in messages_by_id.values():
        if message.buyer_id:
            candidate_buyer_ids.add(message.buyer_id)
        if message.conversation_id:
            candidate_conversation_ids.add(message.conversation_id)
        if message.approval_gate_id:
            candidate_gate_ids.add(message.approval_gate_id)

    quotes_by_id = await load_quotes_by_id(db, list(candidate_quote_ids))
    for quote in quotes_by_id.values():
        if quote.buyer_id:
            candidate_buyer_ids.add(quote.buyer_id)
        if quote.vehicle_request_id:
            candidate_request_ids.add(quote.vehicle_request_id)
        if quote.conversation_id:
            candidate_conversation_ids.add(quote.conversation_id)
        if quote.source_artifact_id:
            candidate_artifact_ids.add(quote.source_artifact_id)

    artifacts_by_id = await load_artifacts_by_id(db, list(candidate_artifact_ids))
    for artifact in artifacts_by_id.values():
        if artifact.buyer_id:
            candidate_buyer_ids.add(artifact.buyer_id)
        if artifact.vehicle_request_id:
            candidate_request_ids.add(artifact.vehicle_request_id)
        if artifact.conversation_id:
            candidate_conversation_ids.add(artifact.conversation_id)

    conversations_by_id = await load_conversations_by_id(
        db, list(candidate_conversation_ids)
    )
    for conversation in conversations_by_id.values():
        if conversation.buyer_id:
            candidate_buyer_ids.add(conversation.buyer_id)
        if conversation.vehicle_request_id:
            candidate_request_ids.add(conversation.vehicle_request_id)

    requests_by_id = await load_vehicle_requests_by_id(db, list(candidate_request_ids))
    for vehicle_request in requests_by_id.values():
        if vehicle_request.buyer_id:
            candidate_buyer_ids.add(vehicle_request.buyer_id)

    buyers_by_id = await load_buyers_by_id(db, list(candidate_buyer_ids))
    internal_buyer_ids = {
        buyer_id
        for buyer_id, buyer in buyers_by_id.items()
        if is_internal_buyer_record(buyer)
    }
    internal_request_ids = {
        request_id
        for request_id, vehicle_request in requests_by_id.items()
        if vehicle_request.buyer_id in internal_buyer_ids
    }
    internal_conversation_ids = {
        conversation_id
        for conversation_id, conversation in conversations_by_id.items()
        if conversation.buyer_id in internal_buyer_ids
        or conversation.vehicle_request_id in internal_request_ids
    }
    internal_gate_ids = {
        gate_id
        for gate_id, gate in gates_by_id.items()
        if gate.buyer_id in internal_buyer_ids
        or gate.vehicle_request_id in internal_request_ids
        or gate.conversation_id in internal_conversation_ids
    }
    internal_message_ids = {
        message_id
        for message_id, message in messages_by_id.items()
        if message.buyer_id in internal_buyer_ids
        or message.conversation_id in internal_conversation_ids
        or (
            message.approval_gate_id is not None
            and message.approval_gate_id in internal_gate_ids
        )
    }
    internal_quote_ids = {
        quote_id
        for quote_id, quote in quotes_by_id.items()
        if quote.buyer_id in internal_buyer_ids
        or quote.vehicle_request_id in internal_request_ids
        or quote.conversation_id in internal_conversation_ids
    }
    internal_artifact_ids = {
        artifact_id
        for artifact_id, artifact in artifacts_by_id.items()
        if artifact.buyer_id in internal_buyer_ids
        or artifact.vehicle_request_id in internal_request_ids
        or artifact.conversation_id in internal_conversation_ids
    }

    return InternalRecordLookup(
        buyer_ids=internal_buyer_ids,
        request_ids=internal_request_ids,
        conversation_ids=internal_conversation_ids,
        gate_ids=internal_gate_ids,
        message_ids=internal_message_ids,
        quote_ids=internal_quote_ids,
        artifact_ids=internal_artifact_ids,
    )


async def filter_visible_operator_approval_gates(
    db: AsyncSession,
    gates: list[ApprovalGate],
) -> list[ApprovalGate]:
    lookup = await build_internal_record_lookup(
        db,
        buyer_ids=[gate.buyer_id for gate in gates if gate.buyer_id],
        request_ids=[
            gate.vehicle_request_id for gate in gates if gate.vehicle_request_id
        ],
        conversation_ids=[
            gate.conversation_id for gate in gates if gate.conversation_id
        ],
        gate_ids=[gate.id for gate in gates if gate.id],
        message_ids=[gate.message_id for gate in gates if gate.message_id],
    )
    return [gate for gate in gates if gate.id not in lookup.gate_ids]


def audit_event_record_links(
    event: AuditEvent,
) -> tuple[set[int], set[int], set[int], set[int], set[int], set[int], set[str]]:
    payload = event.payload_json if isinstance(event.payload_json, dict) else {}
    buyer_ids: set[int] = set()
    request_ids: set[int] = set()
    conversation_ids: set[int] = set()
    gate_ids: set[int] = set()
    message_ids: set[int] = set()
    quote_ids: set[int] = set()
    artifact_ids: set[str] = set()

    if event.buyer_id:
        buyer_ids.add(event.buyer_id)
    if enum_value(event.actor_type) == "buyer":
        actor_buyer_id = coerce_positive_int(event.actor_id)
        if actor_buyer_id is not None:
            buyer_ids.add(actor_buyer_id)

    entity_id = coerce_positive_int(event.entity_id)
    if entity_id is not None:
        if event.entity_type == "buyer":
            buyer_ids.add(entity_id)
        elif event.entity_type == "vehicle_request":
            request_ids.add(entity_id)
        elif event.entity_type == "conversation":
            conversation_ids.add(entity_id)
        elif event.entity_type == "approval_gate":
            gate_ids.add(entity_id)
        elif event.entity_type == "message":
            message_ids.add(entity_id)
        elif event.entity_type == "quote":
            quote_ids.add(entity_id)
    if event.entity_type in {"artifact", "upload_artifact"} and event.entity_id:
        artifact_ids.add(event.entity_id)

    buyer_ids.update(
        payload_int_values(
            payload, "buyer_id", "requested_by_buyer_id", "acknowledged_by_buyer_id"
        )
    )
    request_ids.update(payload_int_values(payload, "vehicle_request_id", "request_id"))
    conversation_ids.update(payload_int_values(payload, "conversation_id"))
    gate_ids.update(payload_int_values(payload, "approval_gate_id", "gate_id"))
    message_ids.update(payload_int_values(payload, "message_id", "source_message_id"))
    quote_ids.update(payload_int_values(payload, "quote_id"))
    artifact_ids.update(
        payload_text_values(
            payload, "artifact_id", "upload_artifact_id", "source_artifact_id"
        )
    )
    return (
        buyer_ids,
        request_ids,
        conversation_ids,
        gate_ids,
        message_ids,
        quote_ids,
        artifact_ids,
    )


async def filter_visible_operator_audit_events(
    db: AsyncSession,
    events: list[AuditEvent],
) -> list[AuditEvent]:
    event_links = {event.id: audit_event_record_links(event) for event in events}
    lookup = await build_internal_record_lookup(
        db,
        buyer_ids=[buyer_id for links in event_links.values() for buyer_id in links[0]],
        request_ids=[
            request_id for links in event_links.values() for request_id in links[1]
        ],
        conversation_ids=[
            conversation_id
            for links in event_links.values()
            for conversation_id in links[2]
        ],
        gate_ids=[gate_id for links in event_links.values() for gate_id in links[3]],
        message_ids=[
            message_id for links in event_links.values() for message_id in links[4]
        ],
        quote_ids=[quote_id for links in event_links.values() for quote_id in links[5]],
        artifact_ids=[
            artifact_id for links in event_links.values() for artifact_id in links[6]
        ],
    )

    visible_events: list[AuditEvent] = []
    for event in events:
        (
            buyer_ids,
            request_ids,
            conversation_ids,
            gate_ids,
            message_ids,
            quote_ids,
            artifact_ids,
        ) = event_links[event.id]
        if buyer_ids & lookup.buyer_ids:
            continue
        if request_ids & lookup.request_ids:
            continue
        if conversation_ids & lookup.conversation_ids:
            continue
        if gate_ids & lookup.gate_ids:
            continue
        if message_ids & lookup.message_ids:
            continue
        if quote_ids & lookup.quote_ids:
            continue
        if artifact_ids & lookup.artifact_ids:
            continue
        visible_events.append(event)
    return visible_events


async def load_request_conversation_pairs(
    db: AsyncSession,
    request_id: int,
    *,
    exclude_internal_dealers: bool = False,
) -> list[tuple[Conversation, Dealer | None]]:
    conversation_result = await db.execute(
        select(Conversation)
        .where(Conversation.vehicle_request_id == request_id)
        .order_by(Conversation.id.asc())
    )
    conversations = conversation_result.scalars().all()
    dealers_by_id = await load_dealers_by_id(
        db,
        [
            conversation.dealer_id
            for conversation in conversations
            if conversation.dealer_id
        ],
    )
    pairs: list[tuple[Conversation, Dealer | None]] = []
    for conversation in conversations:
        dealer = (
            dealers_by_id.get(conversation.dealer_id)
            if conversation.dealer_id
            else None
        )
        if exclude_internal_dealers and is_internal_dealer_record(dealer):
            continue
        pairs.append((conversation, dealer))
    return pairs


async def request_dealers_contacted(db: AsyncSession, request_id: int) -> int:
    return len(
        await load_request_conversation_pairs(
            db, request_id, exclude_internal_dealers=True
        )
    )


def quote_has_plausible_total(
    quote: Quote, vehicle_request: VehicleRequest | None
) -> bool:
    total = quote.out_the_door_total
    if total is None or total <= 0:
        return False

    if (
        quote.vehicle_price is not None
        and quote.vehicle_price >= 10000
        and total < quote.vehicle_price * 0.7
    ):
        return False

    target_otd = vehicle_request.target_otd if vehicle_request is not None else None
    if target_otd is not None and target_otd >= 10000 and total < target_otd * 0.5:
        return False

    return True


async def load_request_quote_contexts(
    db: AsyncSession,
    request_id: int,
    *,
    exclude_internal_dealers: bool = False,
) -> list[QuoteContext]:
    contexts: list[QuoteContext] = []
    vehicle_request = await db.get(VehicleRequest, request_id)

    for conversation, dealer in await load_request_conversation_pairs(
        db,
        request_id,
        exclude_internal_dealers=exclude_internal_dealers,
    ):
        quote_result = await db.execute(
            select(Quote)
            .where(
                Quote.conversation_id == conversation.id,
                Quote.status != QuoteStatus.SUPERSEDED,
            )
            .order_by(Quote.id.desc())
            .limit(1)
        )
        quote = quote_result.scalar_one_or_none()
        if quote is None:
            continue
        if not quote_has_plausible_total(quote, vehicle_request):
            continue

        fee_result = await db.execute(
            select(FeeLine)
            .where(FeeLine.quote_id == quote.id)
            .order_by(FeeLine.id.asc())
        )
        fees = fee_result.scalars().all()
        contexts.append(
            QuoteContext(
                conversation=conversation,
                dealer=dealer,
                quote=quote,
                fees=fees,
                financials=quote_financials_from_models(quote, fees),
            )
        )

    return contexts


async def request_best_otd(db: AsyncSession, request_id: int) -> float | None:
    contexts = await load_request_quote_contexts(
        db, request_id, exclude_internal_dealers=True
    )
    if not contexts:
        return None
    return min(
        context.quote.out_the_door_total
        for context in contexts
        if context.quote.out_the_door_total is not None
    )


async def request_best_clean_otd(db: AsyncSession, request_id: int) -> float | None:
    contexts = await load_request_quote_contexts(
        db, request_id, exclude_internal_dealers=True
    )
    if not contexts:
        return None
    best_cents = min(context.financials.clean_otd_cents for context in contexts)
    return cents_to_float(best_cents)


def build_request_status_note(
    vehicle_request: VehicleRequest,
    *,
    purchase_state: str | None,
    search_city: str | None,
    matching_dealer_count: int,
    in_state_dealer_count: int,
    within_radius_count: int,
    dealers_contacted: int,
    effective_status: RequestStatus,
    membership_label: str,
    dealer_outreach_cap: int,
) -> str | None:
    market_label = describe_request_market(purchase_state, search_city)

    if (
        dealers_contacted >= dealer_outreach_cap
        and matching_dealer_count > dealers_contacted
    ):
        return (
            f"{membership_label} plan automatically contacted the first {dealer_outreach_cap} eligible "
            f"{vehicle_request.make} dealers for this request. Upgrade to widen AI dealer competition."
        )

    if effective_status == RequestStatus.NO_DEALER_COVERAGE:
        if matching_dealer_count == 0:
            if purchase_state or search_city:
                return (
                    f"Automatic dealer discovery has not found any active {vehicle_request.make} rooftops in "
                    f"{market_label} yet. Retry dealer sourcing to rescan official dealer sites."
                )
            return (
                f"Automatic dealer discovery has not found any active {vehicle_request.make} rooftops yet. "
                "Retry dealer sourcing to rescan official dealer sites."
            )
        if purchase_state or search_city:
            return (
                f"No active {vehicle_request.make} rooftops are currently eligible inside the configured "
                f"{market_label} preference. Broaden approximate expansion or retry dealer sourcing."
            )
        return (
            f"No active {vehicle_request.make} rooftops are currently eligible for automatic outreach. "
            "Retry dealer sourcing to rescan official dealer sites."
        )

    if (
        (purchase_state or search_city)
        and matching_dealer_count > 0
        and within_radius_count == 0
        and dealers_contacted > 0
    ):
        return (
            f"No active {vehicle_request.make} rooftops were available inside the configured "
            f"{market_label} preference, so outreach expanded to the wider dealer set."
        )

    if (
        purchase_state
        and matching_dealer_count > 0
        and in_state_dealer_count == 0
        and within_radius_count > 0
        and dealers_contacted > 0
    ):
        return (
            f"No in-state {vehicle_request.make} rooftops were available in {purchase_state}, "
            "so outreach started with the closest out-of-state dealers inside the approximate expansion limit."
        )

    return None


async def summarize_request_status(
    db: AsyncSession,
    vehicle_request: VehicleRequest,
    *,
    dealers_contacted: int,
    buyer: Buyer | None = None,
    buyer_loaded: bool = False,
) -> tuple[RequestStatus, str | None, str | None, DealerCoverageSummary]:
    purchase_state = await resolve_request_purchase_state(
        vehicle_request,
        db,
        buyer=buyer,
        buyer_loaded=buyer_loaded,
    )
    search_city = normalize_market_city(vehicle_request.search_city)
    coverage = await summarize_request_dealer_coverage(vehicle_request, db)
    if not buyer_loaded:
        buyer = (
            await db.get(Buyer, vehicle_request.buyer_id)
            if vehicle_request.buyer_id
            else None
        )
    membership_plan = get_buyer_membership_plan(buyer)

    effective_status = vehicle_request.status
    if dealers_contacted > 0 and vehicle_request.status in {
        RequestStatus.SOURCING,
        RequestStatus.NO_DEALER_COVERAGE,
    }:
        effective_status = RequestStatus.AWAITING_QUOTES
    elif dealers_contacted == 0:
        if (
            vehicle_request.status
            in {RequestStatus.SOURCING, RequestStatus.NO_DEALER_COVERAGE}
            and coverage.matching_dealer_count == 0
        ):
            effective_status = RequestStatus.NO_DEALER_COVERAGE
        elif (
            vehicle_request.status == RequestStatus.NO_DEALER_COVERAGE
            and coverage.matching_dealer_count > 0
        ):
            effective_status = RequestStatus.SOURCING

    if (
        effective_status == RequestStatus.SOURCING
        and dealers_contacted == 0
        and coverage.matching_dealer_count > 0
    ):
        if contact_discovery_chat_first_enabled():
            ready_note = (
                f"OTDZEN is checking dealer websites across the {describe_request_market(purchase_state, search_city)} "
                "search set first so it can reach an actual internet-sales contact before email outreach starts."
            )
            if (search_city or purchase_state) and coverage.within_radius_count == 0:
                ready_note = (
                    f"No dealers are currently cached inside the {describe_request_market(purchase_state, search_city)} "
                    "preference, so website-first sourcing is working through the wider matching rooftop set."
                )
        else:
            ready_note = (
                f"Matching dealer contacts are now available in the {describe_request_market(purchase_state, search_city)} "
                "search set. Retry dealer sourcing to start outreach."
            )
            if (search_city or purchase_state) and coverage.within_radius_count == 0:
                ready_note = (
                    f"No dealers are currently cached inside the {describe_request_market(purchase_state, search_city)} "
                    "preference, but wider matching rooftops are available. Retry dealer sourcing to widen outreach."
                )
        return (
            effective_status,
            purchase_state,
            ready_note,
            coverage,
        )

    status_note = build_request_status_note(
        vehicle_request,
        purchase_state=purchase_state,
        search_city=search_city,
        matching_dealer_count=coverage.matching_dealer_count,
        in_state_dealer_count=coverage.in_state_dealer_count,
        within_radius_count=coverage.within_radius_count,
        dealers_contacted=dealers_contacted,
        effective_status=effective_status,
        membership_label=membership_plan.label,
        dealer_outreach_cap=membership_plan.max_dealer_outreach,
    )
    return effective_status, purchase_state, status_note, coverage


async def serialize_vehicle_request_summary(
    db: AsyncSession,
    vehicle_request: VehicleRequest,
    *,
    buyer: Buyer | None = None,
    buyer_loaded: bool = False,
) -> dict[str, Any]:
    serialized_request = serialize_model(vehicle_request)
    if not buyer_loaded:
        buyer = (
            await db.get(Buyer, vehicle_request.buyer_id)
            if vehicle_request.buyer_id
            else None
        )
    dealers_contacted = await request_dealers_contacted(db, vehicle_request.id)
    (
        effective_status,
        purchase_state,
        status_note,
        coverage,
    ) = await summarize_request_status(
        db,
        vehicle_request,
        dealers_contacted=dealers_contacted,
        buyer=buyer,
        buyer_loaded=True,
    )
    serialized_request["status"] = effective_status.value
    serialized_request["purchase_state"] = purchase_state
    serialized_request["registration_state"] = (
        normalize_us_state_code(vehicle_request.registration_state) or purchase_state
    )
    serialized_request["search_city"] = normalize_market_city(
        vehicle_request.search_city
    )
    serialized_request["status_note"] = status_note
    serialized_request["dealers_contacted"] = dealers_contacted
    serialized_request["internal_record"] = is_internal_buyer_record(buyer)
    serialized_request["retry_sourcing_available"] = (
        effective_status == RequestStatus.SOURCING
        and dealers_contacted == 0
        and coverage.matching_dealer_count > 0
        and not contact_discovery_chat_first_enabled()
    )
    serialized_request["best_otd"] = await request_best_otd(db, vehicle_request.id)
    serialized_request["best_clean_otd"] = await request_best_clean_otd(
        db, vehicle_request.id
    )
    return serialized_request


def coverage_outreach_status(
    conversation: Conversation | None,
    *,
    has_inventory_match: bool,
    has_draft_outbound: bool,
    has_send_failed_outbound: bool,
    has_sent_outbound: bool,
    has_draft_sms_outbound: bool,
    has_sent_sms_outbound: bool,
    has_inbound: bool,
    quote_count: int,
) -> tuple[str, str | None]:
    if conversation is None:
        if has_inventory_match:
            return "inventory_verified", "Exact in-stock unit verified before outreach."
        return "not_contacted", "Eligible dealer in the current search area."

    if quote_count > 0:
        return "quote_received", "Dealer pricing received and attached to this request."
    if has_inbound:
        return (
            "dealer_replied",
            "Dealer replied but no normalized quote is attached yet.",
        )
    if has_sent_sms_outbound:
        return (
            "awaiting_reply",
            "SMS outreach was sent to the dealer phone captured from the website and is awaiting reply.",
        )
    if has_sent_outbound or conversation.state == ConversationState.AWAITING_DEALER:
        return (
            "awaiting_reply",
            "Initial outreach was sent and is awaiting dealer response.",
        )
    if has_draft_sms_outbound:
        return "queued_for_send", "Dealer SMS outreach is queued for send."
    if has_send_failed_outbound:
        return (
            "auto_retry",
            "Automated RFQ send hit a delivery error and will retry automatically.",
        )
    if has_draft_outbound or conversation.state == ConversationState.DRAFTING:
        return "queued_for_send", "Automated RFQ is queued for send."
    return (
        "thread_started",
        "Dealer thread exists but no outbound status is available yet.",
    )


def has_usable_contact_email(value: str | None) -> bool:
    normalized = (value or "").strip().lower()
    return "@" in normalized


def _contact_discovery_metrics(
    attempt: ContactDiscoveryAttempt | None,
) -> dict[str, Any]:
    if attempt is None:
        return {}
    metrics = attempt.metrics_json
    return metrics if isinstance(metrics, dict) else {}


def _contact_discovery_metric_int(metrics: dict[str, Any], key: str) -> int:
    raw_value = metrics.get(key)
    try:
        return max(int(raw_value or 0), 0)
    except (TypeError, ValueError):
        return 0


def _contact_discovery_prompt_progress(
    attempt: ContactDiscoveryAttempt | None,
) -> tuple[bool, int, int]:
    metrics = _contact_discovery_metrics(attempt)
    chat_opened = bool(metrics.get("chat_opened"))
    sent_prompt_count = _contact_discovery_metric_int(metrics, "outbound_message_count")
    dealer_reply_count = _contact_discovery_metric_int(metrics, "dealer_reply_count")
    return chat_opened, sent_prompt_count, dealer_reply_count


def coverage_contact_discovery_status(
    latest_attempt: ContactDiscoveryAttempt | None,
) -> tuple[str | None, str | None]:
    if latest_attempt is None:
        return None, None

    latest_status = (latest_attempt.status or "").strip().lower()
    bootstrap_status = (latest_attempt.bootstrap_status or "").strip().lower()
    chat_opened, sent_prompt_count, dealer_reply_count = (
        _contact_discovery_prompt_progress(latest_attempt)
    )
    if latest_status == "running":
        return "running", "Website contact discovery is in progress for this dealer."
    if latest_status == CONTACT_DISCOVERY_CHAT_ENGAGED or (
        chat_opened and sent_prompt_count > 0
    ):
        if dealer_reply_count > 0:
            return (
                "engaged",
                f"Website chat opened and exchanged {sent_prompt_count} OTDZEN prompt(s) with {dealer_reply_count} dealer repl{'y' if dealer_reply_count == 1 else 'ies'}, but no direct email was captured yet.",
            )
        return (
            "engaged",
            f"Website chat opened and OTDZEN sent {sent_prompt_count} prompt(s), but no dealer reply was captured before the attempt ended.",
        )
    if latest_attempt.contact_point_id and bootstrap_status.startswith("bootstrapped"):
        return (
            "bootstrapped",
            "Website contact discovery found a trusted contact route and started outreach.",
        )
    if latest_attempt.contact_point_id or latest_status == "succeeded":
        if bootstrap_status == "discovered_only":
            return (
                "discovered_only",
                "Website contact discovery found a contact route, but it did not meet auto-bootstrap trust rules.",
            )
        return "completed", "Website contact discovery completed for this dealer."
    return (
        "failed",
        latest_attempt.failure_reason
        or "Website contact discovery did not find a usable contact route.",
    )


def missing_contact_outreach_status(
    latest_attempt: ContactDiscoveryAttempt | None,
) -> tuple[str, str]:
    discovery_status, discovery_reason = coverage_contact_discovery_status(
        latest_attempt
    )
    if discovery_status == "running":
        return (
            "contact_discovery_running",
            discovery_reason
            or "Website contact discovery is in progress for this dealer.",
        )
    if discovery_status == "engaged":
        return (
            "contact_discovery_engaged",
            discovery_reason or "Website chat reached a live rep.",
        )
    if discovery_status in {"completed", "discovered_only"}:
        return (
            "contact_discovery_completed",
            discovery_reason or "Website contact discovery completed.",
        )
    if discovery_status == "failed":
        return (
            "contact_discovery_blocked",
            discovery_reason
            or "Website contact discovery did not find a usable contact route.",
        )
    return (
        "contact_discovery_needed",
        "No direct sales email is on file for this dealer yet, and website contact discovery has not started.",
    )


def auto_contact_discovery_outreach_status(
    *,
    dealer: Dealer,
    latest_attempt: ContactDiscoveryAttempt | None,
    attempt_count: int,
) -> tuple[str, str]:
    discovery_status, discovery_reason = coverage_contact_discovery_status(
        latest_attempt
    )
    direct_email = has_usable_contact_email(dealer.contact_email)
    min_attempts_before_fallback = (
        contact_discovery_min_attempts_before_email_fallback()
    )
    if discovery_status == "running":
        return (
            "contact_discovery_running",
            discovery_reason
            or "Website-first sourcing is currently checking this dealer.",
        )
    if discovery_status == "engaged":
        if direct_email:
            return (
                "contact_discovery_engaged",
                "Website chat reached a live rep first. OTDZEN is still trying to capture a direct salesperson email before falling back to the stored mailbox.",
            )
        return (
            "contact_discovery_engaged",
            discovery_reason or "Website chat reached a live rep.",
        )
    if discovery_status == "bootstrapped":
        return (
            "contact_discovery_completed",
            discovery_reason
            or "Website contact discovery already found a contact route.",
        )
    if (
        discovery_status in {"discovered_only", "failed"}
        and attempt_count < min_attempts_before_fallback
    ):
        attempt_label = (
            f"attempt {attempt_count} of {min_attempts_before_fallback}"
            if attempt_count > 0
            else "initial pass"
        )
        return (
            "contact_discovery_queued",
            f"Website-first sourcing is still retrying live dealer chat before email fallback is allowed ({attempt_label}).",
        )
    if discovery_status == "discovered_only":
        if direct_email:
            return (
                "contact_discovery_fallback_ready",
                "Website contact discovery found a contact route but held it under trust rules. Stored dealer email is available as fallback.",
            )
        return (
            "contact_discovery_completed",
            discovery_reason or "Website contact discovery completed.",
        )
    if discovery_status == "failed":
        if direct_email:
            return (
                "contact_discovery_fallback_ready",
                "Website-first sourcing ran first. The stored dealer email is now the fallback path for outreach.",
            )
        return (
            "contact_discovery_blocked",
            discovery_reason
            or "Website contact discovery did not find a usable contact route.",
        )
    return (
        "contact_discovery_queued",
        "Website-first sourcing will check this dealer's site for an internet-sales contact before email outreach starts.",
    )


async def build_request_coverage_payload(
    db: AsyncSession,
    vehicle_request: VehicleRequest,
) -> dict[str, Any]:
    coverage_snapshot = await build_request_dealer_coverage(
        vehicle_request, db, refresh_inventory=False
    )
    buyer = (
        await db.get(Buyer, vehicle_request.buyer_id)
        if vehicle_request.buyer_id
        else None
    )
    membership_plan = get_buyer_membership_plan(buyer)
    preferred_state = coverage_snapshot.summary.preferred_state
    website_chat_first = contact_discovery_chat_first_enabled()
    conversation_result = await db.execute(
        select(Conversation)
        .where(Conversation.vehicle_request_id == vehicle_request.id)
        .order_by(Conversation.id.asc())
    )
    conversations = conversation_result.scalars().all()
    conversations_by_dealer = {
        conversation.dealer_id: conversation
        for conversation in conversations
        if conversation.dealer_id
    }

    conversation_ids = [conversation.id for conversation in conversations]
    messages_by_conversation: dict[int, list[Message]] = {}
    quote_counts_by_conversation: dict[int, int] = {}
    if conversation_ids:
        message_result = await db.execute(
            select(Message)
            .where(Message.conversation_id.in_(conversation_ids))
            .order_by(Message.id.asc())
        )
        for message in message_result.scalars().all():
            messages_by_conversation.setdefault(message.conversation_id, []).append(
                message
            )

        quote_result = await db.execute(
            select(Quote).where(Quote.conversation_id.in_(conversation_ids))
        )
        for quote in quote_result.scalars().all():
            quote_counts_by_conversation[quote.conversation_id] = (
                quote_counts_by_conversation.get(quote.conversation_id, 0) + 1
            )

    brand_dealer_result = await db.execute(
        select(Dealer)
        .where(Dealer.active.is_(True))
        .order_by(Dealer.response_score.desc(), Dealer.id.asc())
    )
    brand_dealers = [
        dealer
        for dealer in brand_dealer_result.scalars().all()
        if brand_matches_make(dealer.franchise_brand, vehicle_request.make)
    ]
    scoped_dealer_ids = {entry.dealer.id for entry in coverage_snapshot.entries}
    scoped_dealer_ids.update(conversations_by_dealer.keys())
    if not scoped_dealer_ids:
        scoped_dealer_ids = {dealer.id for dealer in brand_dealers}
    scoped_brand_dealers = [
        dealer for dealer in brand_dealers if dealer.id in scoped_dealer_ids
    ]
    eligible_entries_by_dealer = {
        entry.dealer.id: entry
        for entry in coverage_snapshot.entries
        if entry.dealer.id in scoped_dealer_ids
    }

    contact_attempts_by_dealer: dict[int, list[ContactDiscoveryAttempt]] = {}
    latest_contact_attempt_by_dealer: dict[int, ContactDiscoveryAttempt] = {}
    if scoped_brand_dealers:
        attempt_result = await db.execute(
            select(ContactDiscoveryAttempt)
            .where(
                ContactDiscoveryAttempt.vehicle_request_id == vehicle_request.id,
                ContactDiscoveryAttempt.dealer_id.in_(
                    [dealer.id for dealer in scoped_brand_dealers]
                ),
            )
            .order_by(
                ContactDiscoveryAttempt.dealer_id.asc(),
                ContactDiscoveryAttempt.started_at.desc(),
                ContactDiscoveryAttempt.id.desc(),
            )
        )
        for attempt in attempt_result.scalars().all():
            contact_attempts_by_dealer.setdefault(attempt.dealer_id, []).append(attempt)
            latest_contact_attempt_by_dealer.setdefault(attempt.dealer_id, attempt)

    voice_attempts_by_dealer: dict[int, list[VoiceCallAttempt]] = {}
    latest_voice_attempt_by_dealer: dict[int, VoiceCallAttempt] = {}
    if scoped_brand_dealers:
        voice_attempt_result = await db.execute(
            select(VoiceCallAttempt)
            .where(
                VoiceCallAttempt.vehicle_request_id == vehicle_request.id,
                VoiceCallAttempt.dealer_id.in_(
                    [dealer.id for dealer in scoped_brand_dealers]
                ),
            )
            .order_by(
                VoiceCallAttempt.dealer_id.asc(),
                VoiceCallAttempt.created_at.desc(),
                VoiceCallAttempt.id.desc(),
            )
        )
        for attempt in voice_attempt_result.scalars().all():
            voice_attempts_by_dealer.setdefault(attempt.dealer_id, []).append(attempt)
            latest_voice_attempt_by_dealer.setdefault(attempt.dealer_id, attempt)

    def dealer_rank_key(dealer: Dealer) -> tuple[int, int, int, int, float, float, int]:
        eligible_entry = eligible_entries_by_dealer.get(dealer.id)
        distance = (
            eligible_entry.approximate_distance_miles
            if eligible_entry is not None
            else dealer_distance_miles(vehicle_request, preferred_state, dealer)
        )
        within_search_area = (
            eligible_entry.within_search_area
            if eligible_entry is not None
            else dealer_within_search_area(vehicle_request, preferred_state, dealer)
        )
        best_unit = (
            eligible_entry.inventory_units[0]
            if eligible_entry and eligible_entry.inventory_units
            else None
        )
        best_price = (
            best_unit.advertised_price
            if best_unit is not None and best_unit.advertised_price is not None
            else (
                best_unit.msrp
                if best_unit is not None and best_unit.msrp is not None
                else float("inf")
            )
        )
        return (
            0 if within_search_area else 1,
            0 if normalize_us_state_code(dealer.state) == preferred_state else 1,
            0 if has_usable_contact_email(dealer.contact_email) else 1,
            0 if eligible_entry and eligible_entry.inventory_units else 1,
            distance if distance is not None else float("inf"),
            best_price,
            dealer.id,
        )

    dealers = []
    for dealer in sorted(scoped_brand_dealers, key=dealer_rank_key)[:20]:
        entry = eligible_entries_by_dealer.get(dealer.id)
        conversation = conversations_by_dealer.get(dealer.id)
        messages = (
            messages_by_conversation.get(conversation.id, [])
            if conversation is not None
            else []
        )
        quote_count = (
            quote_counts_by_conversation.get(conversation.id, 0)
            if conversation is not None
            else 0
        )
        latest_sent = max(
            (message.sent_at for message in messages if message.sent_at is not None),
            default=None,
        )
        latest_attempt = latest_contact_attempt_by_dealer.get(dealer.id)
        attempt_count = len(contact_attempts_by_dealer.get(dealer.id, []))
        latest_voice_attempt = latest_voice_attempt_by_dealer.get(dealer.id)
        voice_attempt_count = len(voice_attempts_by_dealer.get(dealer.id, []))
        latest_voice_attempt_at = None
        if latest_voice_attempt is not None:
            latest_voice_attempt_at = (
                latest_voice_attempt.ended_at
                or latest_voice_attempt.started_at
                or latest_voice_attempt.created_at
            )
        chat_opened, sent_prompt_count, dealer_reply_count = (
            _contact_discovery_prompt_progress(latest_attempt)
        )
        discovery_status, _ = coverage_contact_discovery_status(latest_attempt)
        if conversation is not None or entry is not None:
            status, reason = coverage_outreach_status(
                conversation,
                has_inventory_match=bool(entry.inventory_units)
                if entry is not None
                else False,
                has_draft_outbound=any(
                    message.direction == MessageDirection.OUTBOUND
                    and message.sent_at is None
                    and message.channel != ConversationChannel.SMS
                    and (message.delivery_status or "draft") == "draft"
                    for message in messages
                ),
                has_send_failed_outbound=any(
                    message.direction == MessageDirection.OUTBOUND
                    and message.sent_at is None
                    and (message.delivery_status or "") == "send_failed"
                    for message in messages
                ),
                has_sent_outbound=any(
                    message.direction == MessageDirection.OUTBOUND
                    and message.channel != ConversationChannel.SMS
                    and message.sent_at is not None
                    for message in messages
                ),
                has_draft_sms_outbound=any(
                    message.direction == MessageDirection.OUTBOUND
                    and message.channel == ConversationChannel.SMS
                    and message.sent_at is None
                    and (message.delivery_status or "draft") == "draft"
                    for message in messages
                ),
                has_sent_sms_outbound=any(
                    message.direction == MessageDirection.OUTBOUND
                    and message.channel == ConversationChannel.SMS
                    and message.sent_at is not None
                    for message in messages
                ),
                has_inbound=any(
                    message.direction == MessageDirection.INBOUND
                    for message in messages
                ),
                quote_count=quote_count,
            )
        elif website_chat_first and default_contact_discovery_entry_url(dealer):
            status, reason = auto_contact_discovery_outreach_status(
                dealer=dealer,
                latest_attempt=latest_attempt,
                attempt_count=attempt_count,
            )
        elif has_usable_contact_email(dealer.contact_email):
            status = "not_contacted"
            reason = (
                "Dealer has a direct sales email on file and is eligible for outreach."
            )
        else:
            status, reason = missing_contact_outreach_status(latest_attempt)

        within_search_area = (
            entry.within_search_area
            if entry is not None
            else dealer_within_search_area(vehicle_request, preferred_state, dealer)
        )
        approximate_distance_miles = (
            round(entry.approximate_distance_miles, 1)
            if entry is not None and entry.approximate_distance_miles is not None
            else (
                round(
                    dealer_distance_miles(vehicle_request, preferred_state, dealer), 1
                )
                if dealer_distance_miles(vehicle_request, preferred_state, dealer)
                is not None
                else None
            )
        )
        dealers.append(
            {
                "dealer": serialize_dealer(dealer),
                "within_search_area": within_search_area,
                "approximate_distance_miles": approximate_distance_miles,
                "inventory_match_count": len(entry.inventory_units)
                if entry is not None
                else 0,
                "inventory_units": [
                    serialize_inventory_unit(unit)
                    for unit in (entry.inventory_units[:3] if entry is not None else [])
                ],
                "conversation_id": conversation.id
                if conversation is not None
                else None,
                "outreach_status": status,
                "latest_sent_at": latest_sent.isoformat()
                if latest_sent is not None
                else None,
                "last_activity_at": (
                    conversation.last_message_at.isoformat()
                    if conversation is not None
                    and conversation.last_message_at is not None
                    else None
                ),
                "quote_count": quote_count,
                "status_reason": reason,
                "contact_email_available": has_usable_contact_email(
                    dealer.contact_email
                ),
                "contact_discovery_attempt_count": attempt_count,
                "contact_discovery_status": discovery_status,
                "contact_discovery_attempt_id": latest_attempt.id
                if latest_attempt is not None
                else None,
                "contact_discovery_last_attempt_at": (
                    (
                        latest_attempt.finished_at or latest_attempt.started_at
                    ).isoformat()
                    if latest_attempt is not None
                    and (latest_attempt.finished_at or latest_attempt.started_at)
                    is not None
                    else None
                ),
                "contact_discovery_failure_reason": latest_attempt.failure_reason
                if latest_attempt is not None
                else None,
                "contact_discovery_chat_opened": chat_opened,
                "contact_discovery_sent_prompt_count": sent_prompt_count,
                "contact_discovery_dealer_reply_count": dealer_reply_count,
                "contact_discovery_available": default_contact_discovery_entry_url(
                    dealer
                )
                is not None,
                "voice_attempt_count": voice_attempt_count,
                "voice_last_attempt_at": latest_voice_attempt_at.isoformat()
                if latest_voice_attempt_at is not None
                else None,
                "voice_status": latest_voice_attempt.status
                if latest_voice_attempt is not None
                else None,
                "voice_result": latest_voice_attempt.call_result
                if latest_voice_attempt is not None
                else None,
            }
        )

    eligible_email_dealers = sum(
        1
        for dealer in scoped_brand_dealers
        if has_usable_contact_email(dealer.contact_email)
    )
    contact_discovery_queued = sum(
        1
        for dealer_payload in dealers
        if dealer_payload["outreach_status"]
        in {
            "contact_discovery_queued",
            "contact_discovery_running",
            "contact_discovery_engaged",
        }
    )
    contact_discovery_successes = sum(
        1
        for attempt in latest_contact_attempt_by_dealer.values()
        if attempt.contact_point_id is not None
        or (attempt.status or "").strip().lower() == "succeeded"
    )

    return {
        "purchase_state": coverage_snapshot.summary.preferred_state,
        "search_city": coverage_snapshot.summary.preferred_city,
        "radius_miles": vehicle_request.radius_miles,
        "search_expanded": coverage_snapshot.search_expanded,
        "total_matching_dealers": len(scoped_brand_dealers),
        "in_search_area_dealers": sum(
            1
            for dealer in scoped_brand_dealers
            if dealer_within_search_area(vehicle_request, preferred_state, dealer)
        ),
        "exact_inventory_dealers": sum(
            1 for entry in coverage_snapshot.entries if entry.inventory_units
        ),
        "dealers_contacted": len(conversations_by_dealer),
        "eligible_email_dealers": eligible_email_dealers,
        "dealers_missing_email": max(
            len(scoped_brand_dealers) - eligible_email_dealers, 0
        ),
        "plan_tier": membership_plan.tier,
        "plan_max_dealer_outreach": membership_plan.max_dealer_outreach,
        "remaining_outreach_slots": max(
            membership_plan.max_dealer_outreach - len(conversations_by_dealer), 0
        ),
        "coverage_capped": len(scoped_brand_dealers)
        > membership_plan.max_dealer_outreach,
        "contact_discovery_queued": contact_discovery_queued,
        "contact_discovery_attempts_started": sum(
            len(attempts) for attempts in contact_attempts_by_dealer.values()
        ),
        "contact_discovery_successes": contact_discovery_successes,
        "dealers": dealers,
    }


async def build_compare_rows(
    db: AsyncSession,
    vehicle_request: VehicleRequest,
) -> list[dict[str, Any]]:
    contexts = await load_request_quote_contexts(
        db, vehicle_request.id, exclude_internal_dealers=True
    )
    rows: list[dict[str, Any]] = []

    for context in contexts:
        clean_otd = context.quote.clean_out_the_door_total or cents_to_float(
            context.financials.clean_otd_cents
        )
        source_artifact = (
            await db.get(Artifact, context.quote.source_artifact_id)
            if context.quote.source_artifact_id
            else None
        )
        rows.append(
            {
                "conversation_id": context.conversation.id,
                "quote_id": context.quote.id,
                "request_id": vehicle_request.id,
                "request_label": (
                    f"{vehicle_request.year_range or 'New'} {vehicle_request.make} "
                    f"{vehicle_request.model} {vehicle_request.trim}"
                ),
                "dealer_name": context.dealer.rooftop_name
                if context.dealer
                else "Unknown Dealer",
                "dealer_email": context.dealer.contact_email
                if context.dealer
                else None,
                "quoted_otd": context.quote.out_the_door_total or 0,
                "clean_otd": clean_otd,
                "suspicious_fees_total": cents_to_float(
                    context.financials.suspicious_fees_cents
                ),
                "discount_total": (context.quote.dealer_discount or 0)
                + (context.quote.manufacturer_incentives or 0),
                "delta_to_target": round(
                    clean_otd - (vehicle_request.target_otd or 0), 2
                ),
                "delta_to_best": 0.0,
                "parse_confidence": context.quote.parse_confidence or 0,
                "quote_status": context.quote.status.value
                if hasattr(context.quote.status, "value")
                else str(context.quote.status),
                "source_artifact_id": context.quote.source_artifact_id,
                "source_filename": source_artifact.filename
                if source_artifact is not None
                else None,
                "source_content_type": source_artifact.content_type
                if source_artifact is not None
                else None,
                "suspicious_fee_lines": [
                    serialize_fee_line(fee)
                    for fee in context.fees
                    if fee.is_suspicious
                    or (
                        (
                            fee.line_type.value
                            if hasattr(fee.line_type, "value")
                            else str(fee.line_type)
                        )
                        == FeeLineType.ADDON.value
                        and not fee.is_mandatory
                    )
                ],
                "conversation_state": (
                    context.conversation.state.value
                    if hasattr(context.conversation.state, "value")
                    else str(context.conversation.state)
                ),
                "has_suspicious_fees": context.financials.suspicious_fees_cents > 0,
            }
        )

    rows.sort(key=lambda row: row["clean_otd"] or float("inf"))
    if rows:
        best_clean = rows[0]["clean_otd"]
        for row in rows:
            row["delta_to_best"] = round(row["clean_otd"] - best_clean, 2)
    return rows


async def build_leaderboard_rows(
    db: AsyncSession,
    vehicle_request: VehicleRequest,
) -> list[dict[str, Any]]:
    conversation_pairs = await load_request_conversation_pairs(
        db, vehicle_request.id, exclude_internal_dealers=True
    )
    dealers_by_conversation = {
        conversation.id: dealer for conversation, dealer in conversation_pairs
    }
    conversation_ids = [conversation.id for conversation, _dealer in conversation_pairs]
    if not conversation_ids:
        return []

    quote_result = await db.execute(
        select(Quote)
        .where(
            Quote.conversation_id.in_(conversation_ids),
            Quote.status != QuoteStatus.SUPERSEDED,
        )
        .order_by(Quote.created_at.desc().nullslast(), Quote.id.desc())
    )
    quotes = quote_result.scalars().all()
    quote_ids = [quote.id for quote in quotes]

    fees_by_quote: dict[int, list[FeeLine]] = {}
    if quote_ids:
        fee_result = await db.execute(
            select(FeeLine)
            .where(FeeLine.quote_id.in_(quote_ids))
            .order_by(FeeLine.id.asc())
        )
        for fee in fee_result.scalars().all():
            fees_by_quote.setdefault(fee.quote_id, []).append(fee)

    rows: list[dict[str, Any]] = []
    for quote in quotes:
        fees = fees_by_quote.get(quote.id, [])
        financials = quote_financials_from_models(quote, fees)
        # Rank written offers, not unaccepted hypothetical fee reductions or
        # stale persisted "clean" totals computed by earlier parser versions.
        clean_otd = cents_to_float(financials.quoted_otd_cents)
        dealer = dealers_by_conversation.get(quote.conversation_id)
        suspicious_count = sum(1 for fee in fees if fee.is_suspicious)
        status = normalized_quote_status(quote)
        rows.append(
            {
                "rank": 0,
                "best_current_offer": False,
                "quote_id": quote.id,
                "conversation_id": quote.conversation_id,
                "dealer_name": dealer.rooftop_name
                if dealer
                else "Uploaded Quote Dealer",
                "dealer_email": dealer.contact_email if dealer else None,
                "msrp": quote_raw_parser_output(quote).get("msrp"),
                "sale_price": quote.vehicle_price,
                "incentives": quote.manufacturer_incentives or 0,
                "dealer_add_ons": quote.dealer_addons_total or 0,
                "dealer_controlled_fees": (quote.dealer_addons_total or 0)
                + (quote.doc_fee or 0)
                + (quote.other_fees_total or 0),
                "tax_title_registration": (quote.tax or 0) + (quote.registration or 0),
                "total_otd": quote.out_the_door_total or 0,
                "comparable_total_otd": clean_otd,
                "confidence_score": quote.parse_confidence or 0,
                "suspicious_fee_count": suspicious_count,
                "status": status,
                "created_at": quote.created_at.isoformat()
                if getattr(quote, "created_at", None)
                else None,
                "_sort_created_at": quote.created_at or datetime.min,
                "_sort_created_at_ts": quote.created_at.timestamp()
                if getattr(quote, "created_at", None)
                else 0,
            }
        )

    rows.sort(
        key=lambda row: (
            0 if row["status"] == QuoteStatus.VERIFIED.value else 1,
            row["comparable_total_otd"] or float("inf"),
            -(row["confidence_score"] or 0),
            row["suspicious_fee_count"],
            -row["_sort_created_at_ts"],
        )
    )
    for index, row in enumerate(rows, start=1):
        row["rank"] = index
        row["best_current_offer"] = index == 1 and row["status"] == QuoteStatus.VERIFIED.value
        row.pop("_sort_created_at", None)
        row.pop("_sort_created_at_ts", None)
    return rows


async def get_or_create_benchmark_snapshot(
    db: AsyncSession,
    vehicle_request: VehicleRequest,
) -> tuple[BenchmarkSnapshot, BenchmarkSnapshotValues, list[QuoteContext], bool]:
    contexts = await load_request_quote_contexts(
        db, vehicle_request.id, exclude_internal_dealers=True
    )
    candidates = [
        DealCandidate(
            quote_id=context.quote.id,
            conversation_id=context.conversation.id,
            dealer_name=context.dealer.rooftop_name
            if context.dealer
            else "Unknown Dealer",
            clean_otd_cents=context.financials.clean_otd_cents,
            quoted_otd_cents=context.financials.quoted_otd_cents,
            suspicious_fees_cents=context.financials.suspicious_fees_cents,
            parse_confidence=context.quote.parse_confidence or 0,
        )
        for context in contexts
    ]
    values = build_benchmark_snapshot(vehicle_request, candidates)
    basis_quote_id = (
        min(candidates, key=lambda item: item.clean_otd_cents).quote_id
        if candidates
        else None
    )

    latest_result = await db.execute(
        select(BenchmarkSnapshot)
        .where(BenchmarkSnapshot.vehicle_request_id == vehicle_request.id)
        .order_by(BenchmarkSnapshot.created_at.desc(), BenchmarkSnapshot.id.desc())
        .limit(1)
    )
    latest_snapshot = latest_result.scalar_one_or_none()
    if (
        latest_snapshot is not None
        and latest_snapshot.basis_quote_id == basis_quote_id
        and latest_snapshot.sample_size == values.sample_size
    ):
        return latest_snapshot, values, contexts, False

    snapshot = BenchmarkSnapshot(
        vehicle_request_id=vehicle_request.id,
        basis_quote_id=basis_quote_id,
        sample_size=values.sample_size,
        best_clean_otd=cents_to_float(values.best_clean_otd_cents),
        median_clean_otd=cents_to_float(values.median_clean_otd_cents),
        target_low_otd=cents_to_float(values.target_low_otd_cents),
        target_high_otd=cents_to_float(values.target_high_otd_cents),
        strong_deal_threshold=cents_to_float(values.strong_deal_threshold_cents),
        walk_away_threshold=cents_to_float(values.walk_away_threshold_cents),
        recommended_next_counter=cents_to_float(values.recommended_next_counter_cents),
        summary_json=values.summary,
    )
    db.add(snapshot)
    await db.flush()
    return snapshot, values, contexts, True


def serialize_benchmark_snapshot(snapshot: BenchmarkSnapshot) -> dict[str, Any]:
    return {
        "id": snapshot.id,
        "vehicle_request_id": snapshot.vehicle_request_id,
        "sample_size": snapshot.sample_size,
        "best_clean_otd": snapshot.best_clean_otd,
        "median_clean_otd": snapshot.median_clean_otd,
        "target_low_otd": snapshot.target_low_otd,
        "target_high_otd": snapshot.target_high_otd,
        "strong_deal_threshold": snapshot.strong_deal_threshold,
        "walk_away_threshold": snapshot.walk_away_threshold,
        "recommended_next_counter": snapshot.recommended_next_counter,
        "summary_json": snapshot.summary_json or {},
        "created_at": snapshot.created_at.isoformat() if snapshot.created_at else None,
    }


async def build_strategy_payload(
    db: AsyncSession,
    vehicle_request: VehicleRequest,
) -> dict[str, Any]:
    snapshot, values, contexts, _created = await get_or_create_benchmark_snapshot(
        db, vehicle_request
    )
    best_clean_otd = min(
        (context.financials.clean_otd_cents for context in contexts), default=None
    )
    explanation = [
        (
            f"Based on {values.sample_size} live quote(s), the current clean OTD floor is "
            f"${cents_to_float(values.best_clean_otd_cents):,.2f}."
        ),
        (
            f"The target range is anchored between ${cents_to_float(values.target_low_otd_cents):,.2f} "
            f"and ${cents_to_float(values.target_high_otd_cents):,.2f}."
        ),
        (
            f"Treat ${cents_to_float(values.walk_away_threshold_cents):,.2f} as the walk-away ceiling and "
            f"counter next at ${cents_to_float(values.recommended_next_counter_cents):,.2f}."
        ),
    ]
    return {
        "vehicle_request_id": vehicle_request.id,
        "benchmark_snapshot": serialize_benchmark_snapshot(snapshot),
        "target_otd_low": cents_to_float(values.target_low_otd_cents),
        "target_otd_high": cents_to_float(values.target_high_otd_cents),
        "strong_deal_threshold": cents_to_float(values.strong_deal_threshold_cents),
        "walk_away_threshold": cents_to_float(values.walk_away_threshold_cents),
        "recommended_next_counter": cents_to_float(
            values.recommended_next_counter_cents
        ),
        "current_best_clean_otd": cents_to_float(best_clean_otd)
        if best_clean_otd is not None
        else None,
        "explanation": explanation,
    }


async def parse_and_persist_quote(
    db: AsyncSession,
    *,
    conversation: Conversation,
    raw_text: str,
    source_message_id: int | None = None,
    source_artifact_id: str | None = None,
) -> Quote | None:
    quote, _parsed = await parse_and_persist_quote_result(
        db,
        conversation=conversation,
        raw_text=raw_text,
        source_message_id=source_message_id,
        source_artifact_id=source_artifact_id,
    )
    return quote


async def parse_and_persist_quote_result(
    db: AsyncSession,
    *,
    conversation: Conversation,
    raw_text: str,
    source_message_id: int | None = None,
    source_artifact_id: str | None = None,
) -> tuple[Quote | None, QuoteParseResult | None]:
    normalized_text = raw_text.strip()
    if len(normalized_text) < 20:
        return None, None

    parsed = await parse_quote_text(normalized_text)
    if parsed.out_the_door_total <= 0:
        return None, parsed

    quote = await persist_quote_parse(
        db,
        conversation=conversation,
        parsed=parsed,
        source_message_id=source_message_id,
        source_artifact_id=source_artifact_id,
    )
    await record_product_event(
        db,
        event_name="quote_parsed",
        actor_type="parser",
        buyer_id=conversation.buyer_id,
        vehicle_request_id=conversation.vehicle_request_id,
        entity_type="quote",
        entity_id=quote.id,
        source=quote.source_type or "parser_stub",
        properties={
            "conversation_id": conversation.id,
            "dealer_id": conversation.dealer_id,
            "source_message_present": source_message_id is not None,
            "source_artifact_present": source_artifact_id is not None,
            "out_the_door_total": quote.out_the_door_total,
            "clean_out_the_door_total": quote.clean_out_the_door_total,
            "parse_confidence": quote.parse_confidence,
            "needs_clarification": bool(parsed.is_ambiguous),
            "fee_line_count": len(parsed.fees),
        },
    )
    return quote, parsed


async def create_upload_quote_conversation(
    db: AsyncSession,
    *,
    buyer: Buyer,
    vehicle_request: VehicleRequest,
    dealer_id: int | None = None,
) -> tuple[Conversation, Dealer]:
    dealer = await db.get(Dealer, dealer_id) if dealer_id is not None else None
    if dealer is None:
        dealer = Dealer(
            rooftop_name="Uploaded Quote Dealer",
            group_name="Quote uploads",
            state=vehicle_request.purchase_state or buyer.home_state or "NA",
            city=vehicle_request.search_city or "",
            franchise_brand=vehicle_request.make or "",
            primary_domain="uploaded-quote.local",
            contact_email=None,
            response_score=0.0,
            active=True,
        )
        db.add(dealer)
        await db.flush()

    conversation = Conversation(
        buyer_id=buyer.id,
        dealer_id=dealer.id,
        vehicle_request_id=vehicle_request.id,
        channel=ConversationChannel.EMAIL,
        state=ConversationState.AWAITING_PARSE,
        subject_line=f"Uploaded quote: {request_vehicle_label(vehicle_request)}",
        dealer_email=dealer.contact_email,
        disclosure_version="upload-parser-stub-v1",
        policy_snapshot_id="upload-parser-stub-v1",
        policy_snapshot_json={"source": "buyer_upload", "delivery": "none"},
    )
    db.add(conversation)
    await db.flush()
    return conversation, dealer


def build_parse_source_text(
    message: Message,
    *,
    attachment_artifacts: list[Artifact],
) -> str:
    parts = [message.body_text or ""]
    if not message.body_text and message.body_html:
        html_prepared = prepare_artifact(
            filename=f"message-{message.id}.html",
            content_type="text/html",
            blob_bytes=message.body_html.encode("utf-8"),
        )
        if html_prepared.extracted_text:
            parts.append(html_prepared.extracted_text)

    for artifact in attachment_artifacts:
        if artifact.extracted_text:
            parts.append(f"Attachment {artifact.filename}\n{artifact.extracted_text}")

    return "\n\n".join(part.strip() for part in parts if part and part.strip())


def parse_source_artifact_id(
    message: Message,
    *,
    attachment_artifacts: list[Artifact],
) -> str | None:
    for artifact in attachment_artifacts:
        if artifact.extracted_text:
            return artifact.id
    return (
        message.raw_payload_path
        if not (message.body_text or "").strip() and message.body_html
        else None
    )


async def conversation_has_pending_outbound_message(
    db: AsyncSession, conversation_id: int
) -> bool:
    result = await db.execute(
        select(Message.id)
        .where(
            Message.conversation_id == conversation_id,
            Message.direction == MessageDirection.OUTBOUND,
            Message.sent_at.is_(None),
        )
        .limit(1)
    )
    return result.scalar_one_or_none() is not None


async def persist_detected_dealer_tags(
    db: AsyncSession,
    *,
    conversation: Conversation,
    message: Message,
    created_quote: Quote | None,
    parsed: QuoteParseResult | None,
    raw_text: str,
    buyer: Buyer | None,
) -> list[Any]:
    existing_tag_result = await db.execute(
        select(DealerEventTag).where(DealerEventTag.message_id == message.id)
    )
    for existing_tag in existing_tag_result.scalars().all():
        await db.delete(existing_tag)

    prior_quote_result = await db.execute(
        select(Quote.out_the_door_total)
        .where(
            Quote.conversation_id == conversation.id,
            Quote.id != created_quote.id if created_quote is not None else True,
        )
        .order_by(Quote.id.asc())
    )
    prior_conversation_tag_result = await db.execute(
        select(DealerEventTag.tag).where(
            DealerEventTag.conversation_id == conversation.id,
            or_(
                DealerEventTag.message_id.is_(None),
                DealerEventTag.message_id != message.id,
            )
            if message.id is not None
            else True,
        )
    )

    detected_tags = detect_dealer_tags(
        raw_text,
        subject=message.subject,
        from_address=message.from_address,
        parsed_quote=parsed,
        prior_quote_totals=[
            value for value in prior_quote_result.scalars().all() if value is not None
        ],
        prior_conversation_tags=prior_conversation_tag_result.scalars().all(),
        buyer_names=[buyer.legal_name] if buyer and buyer.legal_name else [],
    )
    for detected_tag in detected_tags:
        db.add(
            DealerEventTag(
                conversation_id=conversation.id,
                message_id=message.id,
                quote_id=created_quote.id if created_quote is not None else None,
                tag=detected_tag.tag_id,
                confidence=detected_tag.confidence,
                evidence_ref=detected_tag.evidence_ref,
            )
        )
    await db.flush()
    return detected_tags


async def draft_inbound_follow_up(
    db: AsyncSession,
    *,
    request: Request | None,
    conversation: Conversation,
    vehicle_request: VehicleRequest,
    inbound_message: Message,
    parsed: QuoteParseResult | None,
    raw_text: str,
    detected_tags: list[Any],
) -> Message | None:
    if await conversation_has_pending_outbound_message(db, conversation.id):
        return None

    rendered_template = None
    reason = ""
    reply_driver_tag = pick_reply_driving_tag(detected_tags)
    if reply_driver_tag is not None:
        if reply_driver_tag.tag_id in {
            "agent_detection_or_ai_redirect",
            "agent_recognized_by_dealer",
        }:
            rendered_template = render_agent_identity_response(
                vehicle_request,
                thread_subject=conversation.subject_line or inbound_message.subject,
            )
        else:
            rendered_template = render_dealer_tag_follow_up(
                reply_driver_tag.tag_id,
                request_label=request_vehicle_label(vehicle_request),
                buyer_state=vehicle_request.purchase_state,
                raw_text=raw_text,
                thread_subject=conversation.subject_line or inbound_message.subject,
            )
        reason = "dealer_tag"
    elif message_needs_clarification(parsed):
        rendered_template = render_clarification_request(
            vehicle_request,
            missing_items=determine_missing_quote_items(parsed, raw_text),
            thread_subject=conversation.subject_line or inbound_message.subject,
        )
        reason = "clarification"

    if rendered_template is None:
        return None

    draft = Message(
        conversation_id=conversation.id,
        direction=MessageDirection.OUTBOUND,
        channel=ConversationChannel.EMAIL,
        provider="sendgrid",
        subject=rendered_template.subject,
        body_text=rendered_template.body_text,
        body_html=rendered_template.body_html,
        raw_payload=template_payload(
            rendered_template.template_name,
            {
                **rendered_template.render_metadata,
                "auto_reply_reason": reason,
                "source_message_id": inbound_message.id,
                "reply_driver_tag": reply_driver_tag.tag_id
                if reply_driver_tag is not None
                else None,
            },
        ),
        delivery_status="draft",
        parse_status="not_applicable",
    )
    db.add(draft)
    await db.flush()
    conversation.state = ConversationState.DRAFTING
    conversation.disclosure_version = rendered_template.template_version
    await record_request_audit_event(
        db,
        request,
        event_type="message.auto_drafted",
        entity_type="message",
        entity_id=str(draft.id),
        payload={
            "conversation_id": conversation.id,
            "source_message_id": inbound_message.id,
            "reason": reason,
            "reply_driver_tag": reply_driver_tag.tag_id
            if reply_driver_tag is not None
            else None,
        },
    )
    return draft


async def auto_send_inbound_reply(
    db: AsyncSession,
    request: Request | None,
    *,
    message: Message,
    conversation: Conversation,
    reason: str,
) -> bool:
    if message.autopilot_outreach_run_id is not None:
        raise RuntimeError(
            "Autopilot-managed messages must use the dispatch executor"
        )
    if message.sent_at is not None or message.direction != MessageDirection.OUTBOUND:
        return False

    dealer = await db.get(Dealer, conversation.dealer_id)
    if dealer is None:
        return False

    channel_name = (
        message.channel.value
        if hasattr(message.channel, "value")
        else str(message.channel)
    )
    if channel_name == ConversationChannel.SMS.value:
        if not twilio_outbound_configured():
            return False
    elif not email_adapter.is_configured():
        return False
    elif not resolve_conversation_email_target(conversation, dealer):
        return False

    try:
        send_result = await send_message_via_policy(
            db,
            request,
            message=message,
            conversation=conversation,
            dealer=dealer,
        )
    except HTTPException as exc:
        await record_request_audit_event(
            db,
            request,
            event_type="message.auto_reply_send_blocked",
            entity_type="message",
            entity_id=str(message.id),
            payload={
                "conversation_id": conversation.id,
                "reason": reason,
                "status_code": exc.status_code,
                "detail": exc.detail,
            },
        )
        await db.commit()
        return False
    except Exception as exc:
        message.delivery_status = "send_failed"
        message.policy_status = "send_failed"
        await record_request_audit_event(
            db,
            request,
            event_type="message.auto_reply_send_failed",
            entity_type="message",
            entity_id=str(message.id),
            payload={
                "conversation_id": conversation.id,
                "reason": reason,
                "error": str(exc)[:500],
            },
        )
        await db.commit()
        return False

    await record_request_audit_event(
        db,
        request,
        event_type="message.auto_reply_sent",
        entity_type="message",
        entity_id=str(message.id),
        payload={
            "conversation_id": conversation.id,
            "reason": reason,
            "provider": send_result.get("provider"),
            "to_address": send_result.get("to_address"),
            "sent_at": send_result.get("sent_at"),
        },
    )
    await db.commit()
    return True


async def build_message_attachment_artifacts(
    db: AsyncSession,
    *,
    message: Message,
    attachments: list[tuple[str, str | None, bytes]],
    vehicle_request_id: int | None,
    uploaded_by_email: str | None,
) -> list[Artifact]:
    artifacts: list[Artifact] = []
    for filename, content_type, blob_bytes in attachments:
        artifact = await persist_blob_artifact(
            db,
            filename=filename,
            content_type=content_type,
            blob_bytes=blob_bytes,
            vehicle_request_id=vehicle_request_id,
            conversation_id=message.conversation_id,
            uploaded_by_email=uploaded_by_email,
        )
        db.add(
            MessageAttachment(
                message_id=message.id,
                artifact_id=artifact.id,
                filename=artifact.filename,
                content_type=artifact.content_type,
                size_bytes=artifact.size_bytes,
                storage_path=artifact.id,
                sha256=artifact.sha256,
            )
        )
        artifacts.append(artifact)
    await db.flush()
    return artifacts


def template_payload(
    template_name: str | None, render_metadata: dict[str, Any] | None = None
) -> dict[str, Any]:
    metadata = dict(render_metadata or {})
    if template_name:
        metadata.setdefault("template_name", template_name)
    return {"render": metadata}


async def latest_thread_reference(
    db: AsyncSession, conversation_id: int
) -> dict[str, str | None]:
    message_result = await db.execute(
        select(Message)
        .where(
            Message.conversation_id == conversation_id,
            (Message.internet_message_id.is_not(None))
            | (Message.external_message_id.is_not(None)),
        )
        .order_by(Message.id.desc())
        .limit(1)
    )
    latest_message = message_result.scalar_one_or_none()
    if latest_message is None:
        return {"subject": None, "message_id": None, "references": None}
    return {
        "subject": latest_message.subject,
        "message_id": latest_message.internet_message_id
        or latest_message.external_message_id,
        "references": latest_message.references_raw,
    }


async def find_gate_override(
    db: AsyncSession,
    *,
    buyer_id: int,
    message_id: int,
    gate_type: GateType,
) -> ApprovalGate | None:
    gate_result = await db.execute(
        select(ApprovalGate)
        .where(
            ApprovalGate.buyer_id == buyer_id,
            ApprovalGate.message_id == message_id,
            ApprovalGate.gate_type == gate_type,
            ApprovalGate.status == GateStatus.APPROVED,
        )
        .order_by(ApprovalGate.id.desc())
        .limit(1)
    )
    return gate_result.scalar_one_or_none()


async def create_or_update_approval_gate(
    db: AsyncSession,
    *,
    buyer_id: int,
    conversation_id: int,
    message_id: int | None,
    gate_type: GateType,
    summary: str,
    metadata: dict[str, Any],
    vehicle_request_id: int | None = None,
) -> ApprovalGate:
    if vehicle_request_id is None:
        conversation = await db.get(Conversation, conversation_id)
        vehicle_request_id = (
            conversation.vehicle_request_id if conversation is not None else None
        )
    existing_result = await db.execute(
        select(ApprovalGate)
        .where(
            ApprovalGate.buyer_id == buyer_id,
            ApprovalGate.message_id == message_id,
            ApprovalGate.gate_type == gate_type,
            ApprovalGate.status == GateStatus.PENDING,
        )
        .order_by(ApprovalGate.id.desc())
        .limit(1)
    )
    existing_gate = existing_result.scalar_one_or_none()
    if existing_gate is not None:
        existing_gate.summary = summary
        existing_gate.metadata_json = metadata
        existing_gate.vehicle_request_id = (
            existing_gate.vehicle_request_id or vehicle_request_id
        )
        return existing_gate

    gate = ApprovalGate(
        buyer_id=buyer_id,
        vehicle_request_id=vehicle_request_id,
        conversation_id=conversation_id,
        message_id=message_id,
        gate_type=gate_type,
        summary=summary,
        metadata_json=metadata,
        status=GateStatus.PENDING,
    )
    db.add(gate)
    await db.flush()
    await enqueue_pending_approval_notification(
        db,
        approval_gate=gate,
    )
    await record_product_event(
        db,
        event_name="approval_gate_created",
        actor_type="policy",
        buyer_id=buyer_id,
        vehicle_request_id=vehicle_request_id,
        entity_type="approval_gate",
        entity_id=gate.id,
        source="policy_gate",
        properties={
            "conversation_id": conversation_id,
            "message_id": message_id,
            "gate_type": gate_type.value,
            "metadata_keys": sorted(metadata.keys()),
        },
    )
    return gate


def policy_decision_payload(policy_decision: Any) -> dict[str, Any]:
    gate_type = (
        getattr(policy_decision, "gate_type", None) or policy_decision.gate_required
    )
    payload = {
        "allowed": bool(policy_decision.allowed),
        "requires_buyer_approval": bool(
            getattr(policy_decision, "requires_buyer_approval", False) or gate_type
        ),
        "gate_type": gate_type,
        "reason": policy_decision.reason,
        "disclosure_required": bool(
            getattr(policy_decision, "disclosure_required", False)
            or policy_decision.injected_disclosure
        ),
        "injected_disclosure": policy_decision.injected_disclosure,
        "blocked_terms": list(
            getattr(policy_decision, "blocked_terms", None)
            or policy_decision.matched_terms
            or []
        ),
        "matched_terms": policy_decision.matched_terms,
        "severity": policy_decision.severity,
        "reasons": policy_decision.reasons,
    }
    audit_payload = getattr(policy_decision, "audit_payload", None)
    if isinstance(audit_payload, dict):
        payload["audit_payload"] = audit_payload
    return payload


async def prepare_outbound_message_via_policy(
    db: AsyncSession,
    request: Request | None,
    *,
    message: Message,
    conversation: Conversation,
    dealer: Dealer | None,
) -> dict[str, Any]:
    channel_name = (
        message.channel.value
        if hasattr(message.channel, "value")
        else str(message.channel or "email")
    )
    policy_decision = await policy_service.evaluate_outbound_message(
        subject=message.subject,
        body=message.body_text,
        channel=channel_name,
    )
    decision_payload = policy_decision_payload(policy_decision)
    audit_event = await record_request_audit_event(
        db,
        request,
        event_type="outbound_message_policy_checked",
        entity_type="message",
        entity_id=str(message.id),
        payload={
            "buyer_id": conversation.buyer_id,
            "conversation_id": conversation.id,
            "vehicle_request_id": conversation.vehicle_request_id,
            **decision_payload,
        },
    )
    message.policy_decision_id = str(audit_event.id)
    message.policy_decision_json = decision_payload
    message.trace_id = message.trace_id or f"policy-{secrets.token_hex(8)}"
    conversation.policy_snapshot_id = str(audit_event.id)
    conversation.policy_snapshot_json = decision_payload

    if policy_decision.injected_disclosure:
        message.body_text = ensure_disclosure(message.body_text)
        message.body_html = None
        message.policy_status = "inject"

    if not policy_decision.allowed:
        message.requires_buyer_approval = bool(policy_decision.gate_required)
        message.delivery_status = "blocked"
        message.policy_status = (
            "approval_required" if policy_decision.gate_required else "blocked"
        )
        gate_payload = None
        if policy_decision.gate_required:
            gate_type = GateType(policy_decision.gate_required)
            gate = await create_or_update_approval_gate(
                db,
                buyer_id=conversation.buyer_id,
                conversation_id=conversation.id,
                message_id=message.id,
                gate_type=gate_type,
                summary=policy_decision.reason
                or f"Approval required for {gate_type.value}",
                metadata={
                    "matched_terms": policy_decision.matched_terms,
                    "blocked_terms": decision_payload["blocked_terms"],
                    "message_subject": message.subject,
                    "dealer_id": dealer.id if dealer else None,
                },
                vehicle_request_id=conversation.vehicle_request_id,
            )
            message.approval_gate_id = gate.id
            gate_payload = serialize_model(gate)
            await record_request_audit_event(
                db,
                request,
                event_type="approval_gate_created",
                entity_type="approval_gate",
                entity_id=str(gate.id),
                payload={
                    "buyer_id": conversation.buyer_id,
                    "vehicle_request_id": conversation.vehicle_request_id,
                    "conversation_id": conversation.id,
                    "message_id": message.id,
                    "gate_type": gate.gate_type.value,
                },
            )
        await record_request_audit_event(
            db,
            request,
            event_type="outbound_message_blocked",
            entity_type="message",
            entity_id=str(message.id),
            payload={
                "buyer_id": conversation.buyer_id,
                "vehicle_request_id": conversation.vehicle_request_id,
                "conversation_id": conversation.id,
                **decision_payload,
            },
        )
        await db.commit()
        return {
            "status": "blocked",
            "message": await serialize_message(db, message),
            "policy_decision": decision_payload,
            "approval_gate": gate_payload,
        }

    message.requires_buyer_approval = False
    message.delivery_status = "draft"
    message.policy_status = (
        "allowed" if policy_decision.severity == "allow" else policy_decision.severity
    )
    message.raw_payload = {
        **(message.raw_payload if isinstance(message.raw_payload, dict) else {}),
        "email_adapter": {
            "provider": "stub",
            "delivery": "not_sent",
            "external_thread_id": conversation.external_thread_key,
        },
    }
    conversation.state = ConversationState.DRAFTING
    conversation.updated_at = utc_now()
    await record_request_audit_event(
        db,
        request,
        event_type="outbound_message_queued_or_drafted",
        entity_type="message",
        entity_id=str(message.id),
        payload={
            "buyer_id": conversation.buyer_id,
            "vehicle_request_id": conversation.vehicle_request_id,
            "conversation_id": conversation.id,
            "delivery_state": message.delivery_status,
            **decision_payload,
        },
    )
    await db.commit()
    return {
        "status": "draft",
        "message": await serialize_message(db, message),
        "policy_decision": decision_payload,
    }


async def send_message_via_policy(
    db: AsyncSession,
    request: Request | None,
    *,
    message: Message,
    conversation: Conversation,
    dealer: Dealer,
) -> dict[str, Any]:
    if (await db.execute(select(PilotEngagement.id).where(PilotEngagement.vehicle_request_id == conversation.vehicle_request_id))).first():
        raise HTTPException(409, "Pilot dealer messages must use the engagement's reserved, approved email dispatcher")
    channel_name = (
        message.channel.value
        if hasattr(message.channel, "value")
        else str(message.channel)
    )
    sms_state = (
        await latest_sms_bridge_state(db, conversation.id)
        if channel_name == "sms"
        else None
    )
    resolved_target = (
        await resolve_conversation_sms_target(db, conversation)
        if channel_name == "sms"
        else resolve_conversation_email_target(conversation, dealer)
    )

    policy_decision = await policy_service.evaluate_outbound_message(
        subject=message.subject,
        body=message.body_text,
        channel=channel_name,
        has_prior_inbound=bool(sms_state and sms_state.last_inbound_at),
        sms_opted_out=bool(sms_state and sms_state.opt_out_at),
        sms_handoff_complete=bool(sms_state and sms_state.handoff_completed_at),
        sms_cold_outreach_allowed=False,
    )
    audit_event = await record_request_audit_event(
        db,
        request,
        event_type="policy.checked",
        entity_type="message",
        entity_id=str(message.id),
        payload={
            "conversation_id": conversation.id,
            "allowed": policy_decision.allowed,
            "gate_required": policy_decision.gate_required,
            "matched_terms": policy_decision.matched_terms,
            "severity": policy_decision.severity,
            "reasons": policy_decision.reasons,
        },
    )
    message.policy_decision_id = str(audit_event.id)
    message.policy_decision_json = policy_decision_payload(policy_decision)
    conversation.policy_snapshot_id = str(audit_event.id)
    conversation.policy_snapshot_json = message.policy_decision_json
    await record_request_audit_event(
        db,
        request,
        event_type="outbound_message_policy_checked",
        entity_type="message",
        entity_id=str(message.id),
        payload={
            "conversation_id": conversation.id,
            "vehicle_request_id": conversation.vehicle_request_id,
            "buyer_id": conversation.buyer_id,
            **message.policy_decision_json,
        },
    )

    if policy_decision.injected_disclosure:
        message.body_text = ensure_disclosure(message.body_text)
        message.body_html = None
        message.policy_status = "inject"

    if not policy_decision.allowed:
        if not policy_decision.gate_required:
            message.policy_status = "blocked"
            message.delivery_status = "blocked"
            message.requires_buyer_approval = False
            await record_request_audit_event(
                db,
                request,
                event_type="outbound_message_blocked",
                entity_type="message",
                entity_id=str(message.id),
                payload={
                    "conversation_id": conversation.id,
                    "vehicle_request_id": conversation.vehicle_request_id,
                    "buyer_id": conversation.buyer_id,
                    **message.policy_decision_json,
                },
            )
            await db.commit()
            raise HTTPException(
                status_code=400,
                detail={
                    "message": policy_decision.reason
                    or "Outbound message failed policy validation"
                },
            )
        gate_type = GateType(policy_decision.gate_required)
        gate_override = await find_gate_override(
            db,
            buyer_id=conversation.buyer_id,
            message_id=message.id,
            gate_type=gate_type,
        )
        if gate_override is None:
            gate = await create_or_update_approval_gate(
                db,
                buyer_id=conversation.buyer_id,
                conversation_id=conversation.id,
                message_id=message.id,
                gate_type=gate_type,
                summary=policy_decision.reason
                or f"Approval required for {gate_type.value}",
                metadata={
                    "matched_terms": policy_decision.matched_terms,
                    "message_subject": message.subject,
                    "target": resolved_target,
                },
                vehicle_request_id=conversation.vehicle_request_id,
            )
            message.policy_status = "approval_required"
            message.delivery_status = "approval_required"
            message.requires_buyer_approval = True
            message.approval_gate_id = gate.id
            await record_request_audit_event(
                db,
                request,
                event_type="approval_gate.created",
                entity_type="approval_gate",
                entity_id=str(gate.id),
                payload={
                    "conversation_id": conversation.id,
                    "message_id": message.id,
                    "gate_type": gate.gate_type.value,
                },
            )
            await record_request_audit_event(
                db,
                request,
                event_type="approval_gate_created",
                entity_type="approval_gate",
                entity_id=str(gate.id),
                payload={
                    "conversation_id": conversation.id,
                    "vehicle_request_id": conversation.vehicle_request_id,
                    "message_id": message.id,
                    "gate_type": gate.gate_type.value,
                    "buyer_id": conversation.buyer_id,
                },
            )
            await record_request_audit_event(
                db,
                request,
                event_type="outbound_message_blocked",
                entity_type="message",
                entity_id=str(message.id),
                payload={
                    "conversation_id": conversation.id,
                    "vehicle_request_id": conversation.vehicle_request_id,
                    "buyer_id": conversation.buyer_id,
                    **message.policy_decision_json,
                },
            )
            await db.commit()
            raise HTTPException(
                status_code=403,
                detail={
                    "message": policy_decision.reason,
                    "gate_required": gate_type.value,
                    "gate_id": gate.id,
                },
            )

    if channel_name == "sms":
        target_number = resolved_target
        if not target_number:
            raise HTTPException(
                status_code=400, detail="Dealer SMS target is not configured"
            )
        send_result = send_outbound_sms(
            to_number=target_number,
            body_text=message.body_text or "",
            status_callback_url=sms_status_callback_url(),
        )
        outbound_artifact = await persist_blob_artifact(
            db,
            filename=f"outbound-sms-{message.id}.json",
            content_type="application/json",
            blob_bytes=json.dumps(send_result.request_payload).encode("utf-8"),
            vehicle_request_id=conversation.vehicle_request_id,
            conversation_id=conversation.id,
            uploaded_by_email=request_actor_email(request),
        )
        now = utc_now()
        message.sent_at = now
        message.provider = send_result.provider
        message.provider_message_id = send_result.provider_message_id
        message.external_message_id = send_result.provider_message_id
        message.subject = message.subject or "SMS bridge"
        message.to_address = send_result.to_address
        message.from_address = send_result.from_address
        message.external_to = send_result.to_address
        message.external_from = send_result.from_address
        message.raw_payload_path = outbound_artifact.id
        message.raw_payload = {
            **dict(message.raw_payload or {}),
            "provider": send_result.provider,
            "provider_message_id": send_result.provider_message_id,
            "to_address": send_result.to_address,
            "from_address": send_result.from_address,
            "request": send_result.request_payload,
            "response": send_result.response_payload,
            "messaging_service_sid": send_result.messaging_service_sid,
        }
        message.delivery_status = (
            str(send_result.response_payload.get("status") or "queued").strip().lower()
        )
        message.parse_status = "not_applicable"
        message.policy_status = (
            "allowed"
            if policy_decision.severity == "allow"
            else policy_decision.severity
        )
        conversation.state = ConversationState.AWAITING_DEALER
        conversation.last_message_at = now
        conversation.preferred_record_channel = ConversationChannel.SMS.value
        conversation.channel_strategy = "sms_bridge"
        conversation.masked_number_binding_id = conversation.masked_number_binding_id
        if send_result.provider_message_id and not conversation.external_thread_key:
            conversation.external_thread_key = send_result.provider_message_id
        if sms_state is not None:
            sms_state.last_outbound_at = now
        db.add(
            EmailDeliveryEvent(
                message_id=message.id,
                provider=send_result.provider,
                event_type=message.delivery_status or "queued",
                provider_event_id=send_result.provider_message_id,
                occurred_at=now,
                payload_json=send_result.response_payload,
            )
        )
        await record_request_audit_event(
            db,
            request,
            event_type="message.sent",
            entity_type="message",
            entity_id=str(message.id),
            payload={
                "conversation_id": message.conversation_id,
                "provider": send_result.provider,
                "to_address": send_result.to_address,
                "provider_message_id": send_result.provider_message_id,
                "delivery_status": message.delivery_status,
            },
        )
        await record_request_audit_event(
            db,
            request,
            event_type="outbound_message_queued_or_drafted",
            entity_type="message",
            entity_id=str(message.id),
            payload={
                "conversation_id": message.conversation_id,
                "vehicle_request_id": conversation.vehicle_request_id,
                "buyer_id": conversation.buyer_id,
                "delivery_state": message.delivery_status,
                "provider": send_result.provider,
            },
        )
        await db.commit()
        return {
            "status": "success",
            "sent_at": now.isoformat(),
            "provider_message_id": send_result.provider_message_id,
            "internet_message_id": None,
            "provider": send_result.provider,
            "to_address": send_result.to_address,
        }

    target_email = resolved_target
    if not target_email:
        raise HTTPException(
            status_code=400, detail="Dealer contact email is not configured"
        )

    latest_reference = await latest_thread_reference(db, conversation.id)
    thread_headers = build_outbound_thread_headers(
        subject=message.subject or conversation.subject_line,
        parent_subject=latest_reference["subject"] or conversation.subject_line,
        parent_message_id=latest_reference["message_id"],
        previous_references=latest_reference["references"],
    )
    if not message.body_html and message.body_text:
        message.body_html = render_freeform_html_fallback(
            subject=thread_headers.subject,
            body_text=message.body_text,
            chrome_variant="reply" if thread_headers.in_reply_to else "initial",
        )
    send_result = await email_adapter.send_outbound(
        to_address=target_email,
        subject=thread_headers.subject or "OTDZEN request",
        body_text=message.body_text or "",
        body_html=message.body_html,
        conversation_id=conversation.id,
        message_id=message.id,
        dealer_id=dealer.id if dealer.id else None,
        vehicle_request_id=conversation.vehicle_request_id,
        in_reply_to=thread_headers.in_reply_to,
        references=thread_headers.references,
    )
    outbound_artifact = await persist_blob_artifact(
        db,
        filename=f"outbound-message-{message.id}.json",
        content_type="application/json",
        blob_bytes=json.dumps(send_result.request_payload).encode("utf-8"),
        vehicle_request_id=conversation.vehicle_request_id,
        conversation_id=conversation.id,
        uploaded_by_email=request_actor_email(request),
    )
    now = utc_now()
    message.sent_at = now
    message.provider = send_result.provider
    message.provider_message_id = send_result.provider_message_id
    message.internet_message_id = send_result.internet_message_id
    message.external_message_id = send_result.internet_message_id
    message.subject = thread_headers.subject
    message.to_address = target_email
    message.from_address = email_adapter.from_email or None
    message.in_reply_to = thread_headers.in_reply_to
    message.references_raw = thread_headers.references
    message.thread_id = (
        conversation.external_thread_key
        or conversation.thread_token
        or message.thread_id
    )
    message.raw_payload_path = outbound_artifact.id
    existing_raw_payload = dict(message.raw_payload or {})
    render_payload = dict(existing_raw_payload.get("render") or {})
    message.raw_payload = {
        **existing_raw_payload,
        "render": {
            **render_payload,
            "html_included": bool(message.body_html),
            "from_email": email_adapter.from_email or None,
            "reply_to_email": send_result.reply_to,
        },
        "provider": send_result.provider,
        "provider_message_id": send_result.provider_message_id,
        "internet_message_id": send_result.internet_message_id,
        "to_address": target_email,
        "reply_to": send_result.reply_to,
        "threading": {
            "subject": thread_headers.subject,
            "in_reply_to": thread_headers.in_reply_to,
            "references": thread_headers.references,
        },
        "archive": {
            "mode": send_result.archive_mode,
            "success": send_result.archive_success,
            "detail": send_result.archive_details,
        },
        "response": send_result.response_payload,
    }
    message.delivery_status = "queued"
    message.parse_status = "not_applicable"
    message.policy_status = (
        "allowed" if policy_decision.severity == "allow" else policy_decision.severity
    )
    conversation.state = ConversationState.AWAITING_DEALER
    conversation.last_message_at = now
    conversation.subject_line = thread_headers.subject
    conversation.disclosure_version = (
        conversation.disclosure_version or OUTBOUND_TEMPLATE_VERSION
    )
    if send_result.provider_message_id and not conversation.external_thread_key:
        conversation.external_thread_key = send_result.provider_message_id
    db.add(
        EmailDeliveryEvent(
            message_id=message.id,
            provider=send_result.provider,
            event_type="queued",
            provider_event_id=send_result.provider_message_id,
            occurred_at=now,
            payload_json=send_result.response_payload,
        )
    )
    await record_request_audit_event(
        db,
        request,
        event_type="message.sent",
        entity_type="message",
        entity_id=str(message.id),
        payload={
            "conversation_id": message.conversation_id,
            "subject": message.subject,
            "provider": send_result.provider,
            "to_address": target_email,
            "provider_message_id": send_result.provider_message_id,
            "internet_message_id": send_result.internet_message_id,
            "delivery_status": message.delivery_status,
        },
    )
    await record_request_audit_event(
        db,
        request,
        event_type="outbound_message_queued_or_drafted",
        entity_type="message",
        entity_id=str(message.id),
        payload={
            "conversation_id": message.conversation_id,
            "vehicle_request_id": conversation.vehicle_request_id,
            "buyer_id": conversation.buyer_id,
            "delivery_state": message.delivery_status,
            "provider": send_result.provider,
        },
    )
    await db.commit()
    return {
        "status": "success",
        "sent_at": now.isoformat(),
        "provider_message_id": send_result.provider_message_id,
        "internet_message_id": send_result.internet_message_id,
        "provider": send_result.provider,
        "to_address": target_email,
    }


def request_actor_email(request: Request | None) -> str | None:
    if request is None:
        return None
    operator_email = request.headers.get(OPERATOR_EMAIL_HEADER, "").strip().lower()
    if operator_email:
        return operator_email
    buyer_email = request.headers.get(BUYER_EMAIL_HEADER, "").strip().lower()
    return buyer_email or None


VOICE_ACTIVE_STATUSES = {
    "created",
    "queued",
    "initiated",
    "ringing",
    "answered",
    "in-progress",
    "connecting",
}
VOICE_COOLDOWN_RESULTS = {"busy", "no_answer"}
_voice_relay_sessions: dict[str, VoiceRelaySession] = {}


def dealer_voice_suppressed(dealer: Dealer | None) -> bool:
    if dealer is None:
        return False
    return bool(
        getattr(dealer, "do_not_call", False)
        or getattr(dealer, "suppress_voice", False)
    )


def voice_call_attempt_key(
    attempt_id: int | None, call_sid: str | None, session_id: str | None = None
) -> str:
    if call_sid:
        return f"call:{call_sid}"
    if attempt_id is not None:
        return f"attempt:{attempt_id}"
    if session_id:
        return f"session:{session_id}"
    return "unknown"


async def latest_voice_attempt(
    db: AsyncSession,
    *,
    conversation_id: int,
    dealer_id: int,
) -> VoiceCallAttempt | None:
    result = await db.execute(
        select(VoiceCallAttempt)
        .where(
            VoiceCallAttempt.conversation_id == conversation_id,
            VoiceCallAttempt.dealer_id == dealer_id,
        )
        .order_by(VoiceCallAttempt.created_at.desc(), VoiceCallAttempt.id.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def active_voice_attempt(
    db: AsyncSession,
    *,
    conversation_id: int,
    dealer_id: int,
) -> VoiceCallAttempt | None:
    result = await db.execute(
        select(VoiceCallAttempt)
        .where(
            VoiceCallAttempt.conversation_id == conversation_id,
            VoiceCallAttempt.dealer_id == dealer_id,
            VoiceCallAttempt.status.in_(VOICE_ACTIVE_STATUSES),
        )
        .order_by(VoiceCallAttempt.id.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def voice_attempt_for_call(
    db: AsyncSession,
    *,
    call_sid: str | None,
    attempt_id: int | None = None,
) -> VoiceCallAttempt | None:
    if call_sid:
        result = await db.execute(
            select(VoiceCallAttempt)
            .where(VoiceCallAttempt.twilio_call_sid == call_sid)
            .limit(1)
        )
        attempt = result.scalar_one_or_none()
        if attempt is not None:
            return attempt
    if attempt_id is not None:
        return await db.get(VoiceCallAttempt, attempt_id)
    return None


VOICE_RELAY_NONCE_TTL_SECONDS = 5 * 60


def voice_relay_nonce_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


async def issue_voice_relay_nonce(
    db: AsyncSession,
    *,
    attempt_id: int | None,
    call_sid: str | None,
) -> str:
    token = secrets.token_urlsafe(32)
    db.add(
        VoiceRelayNonce(
            token_hash=voice_relay_nonce_hash(token),
            attempt_id=attempt_id,
            call_sid=call_sid,
            expires_at=utc_now() + timedelta(seconds=VOICE_RELAY_NONCE_TTL_SECONDS),
        )
    )
    await db.flush()
    return token


async def consume_voice_relay_nonce(
    db: AsyncSession,
    *,
    token: str,
    attempt_id: int | None,
    call_sid: str | None,
) -> VoiceRelayNonce | None:
    if not token:
        return None
    result = await db.execute(
        select(VoiceRelayNonce)
        .where(VoiceRelayNonce.token_hash == voice_relay_nonce_hash(token))
        .with_for_update()
    )
    nonce = result.scalar_one_or_none()
    now = utc_now()
    if (
        nonce is None
        or nonce.consumed_at is not None
        or nonce.expires_at <= now
        or nonce.attempt_id != attempt_id
        or (nonce.call_sid or None) != (call_sid or None)
    ):
        return None
    nonce.consumed_at = now
    await db.flush()
    return nonce


async def next_voice_attempt_number(
    db: AsyncSession,
    *,
    conversation_id: int,
    dealer_id: int,
) -> int:
    count_result = await db.execute(
        select(func.count(VoiceCallAttempt.id)).where(
            VoiceCallAttempt.conversation_id == conversation_id,
            VoiceCallAttempt.dealer_id == dealer_id,
        )
    )
    return int(count_result.scalar_one() or 0) + 1


def _safe_call_duration(payload: dict[str, Any]) -> int | None:
    raw_value = str(
        payload.get("CallDuration") or payload.get("Duration") or ""
    ).strip()
    if not raw_value:
        return None
    try:
        return max(int(float(raw_value)), 0)
    except ValueError:
        return None


def _voice_result_from_status(call_status: str) -> str | None:
    normalized = call_status.strip().lower().replace("-", "_")
    if normalized in {"busy", "no_answer", "failed", "canceled"}:
        return normalized
    if normalized == "completed":
        return None
    return None


VOICE_TERMINAL_STATUSES = {
    "completed",
    "busy",
    "no-answer",
    "failed",
    "canceled",
}
VOICE_STATUS_ORDER = {
    "created": 0,
    "queued": 1,
    "initiated": 2,
    "ringing": 3,
    "answered": 4,
    "in-progress": 5,
}


def voice_status_transition_allowed(current_status: str | None, new_status: str) -> bool:
    current = (current_status or "").strip().lower()
    candidate = new_status.strip().lower()
    if not candidate or candidate == current:
        return True
    if current in VOICE_TERMINAL_STATUSES:
        return False
    if candidate in VOICE_TERMINAL_STATUSES:
        return True
    if current in VOICE_STATUS_ORDER and candidate in VOICE_STATUS_ORDER:
        return VOICE_STATUS_ORDER[candidate] >= VOICE_STATUS_ORDER[current]
    return True


async def persist_voice_contact_result(
    db: AsyncSession,
    *,
    attempt: VoiceCallAttempt,
    request: Request | None = None,
) -> Message | None:
    structured = attempt.structured_result_json or {}
    if not isinstance(structured, dict):
        structured = {}

    if structured.get("do_not_call") or attempt.call_result == "do_not_call":
        dealer = await db.get(Dealer, attempt.dealer_id) if attempt.dealer_id else None
        if dealer is not None:
            dealer.do_not_call = True
            dealer.suppress_voice = True
            dealer.voice_suppression_reason = "explicit_no_call_request"
            dealer.voice_suppression_source = f"voice_call_attempt:{attempt.id}"
            dealer.voice_suppressed_at = attempt.do_not_call_requested_at or utc_now()
        return None

    if attempt.call_result != "human_contact_captured":
        return None

    email_address = normalize_voice_contact_email(
        attempt.followup_contact_email or structured.get("contact_email")
    )
    if not email_address or not attempt.dealer_id:
        return None

    dealer = await db.get(Dealer, attempt.dealer_id)
    if dealer is None:
        return None
    conversation = (
        await db.get(Conversation, attempt.conversation_id)
        if attempt.conversation_id
        else None
    )
    vehicle_request = (
        await db.get(VehicleRequest, attempt.vehicle_request_id)
        if attempt.vehicle_request_id
        else None
    )

    contact_point = await ensure_email_contact_point(
        db,
        dealer=dealer,
        email_address=email_address,
        label="voice_quote_contact",
        contact_role="internet_sales",
        route_priority=4,
        score=float(structured.get("confidence") or 0.9),
        discovery_source="voice_ai",
        metadata_json={
            "voice_call_attempt_id": attempt.id,
            "call_result": attempt.call_result,
            "summary": attempt.summary,
            "captured_name": attempt.followup_contact_name,
            "captured_stock_number": attempt.stock_number,
            "captured_vin": attempt.vin,
        },
    )
    dealer.contact_email = email_address
    if attempt.followup_contact_name:
        dealer.contact_name = attempt.followup_contact_name

    if conversation is not None:
        conversation.channel = ConversationChannel.EMAIL
        conversation.dealer_email = email_address
        if vehicle_request is not None and not conversation.subject_line:
            conversation.subject_line = render_initial_quote_request(
                vehicle_request
            ).subject
        conversation.channel_strategy = "voice_contact_acquisition"
        conversation.preferred_record_channel = "email"
        existing_evidence_result = await db.execute(
            select(ContactEvidence)
            .where(
                ContactEvidence.conversation_id == conversation.id,
                ContactEvidence.dealer_contact_point_id == contact_point.id,
                ContactEvidence.evidence_type == "voice_contact_capture",
            )
            .limit(1)
        )
        if existing_evidence_result.scalar_one_or_none() is None:
            db.add(
                ContactEvidence(
                    conversation_id=conversation.id,
                    dealer_contact_point_id=contact_point.id,
                    evidence_type="voice_contact_capture",
                    payload_json={
                        "voice_call_attempt_id": attempt.id,
                        "call_result": attempt.call_result,
                        "summary": attempt.summary,
                        "confidence": structured.get("confidence"),
                        "stock_number": attempt.stock_number,
                        "vin": attempt.vin,
                    },
                )
            )

    if conversation is None or vehicle_request is None:
        return None

    existing_voice_message_result = await db.execute(
        select(Message)
        .where(
            Message.conversation_id == conversation.id,
            Message.direction == MessageDirection.OUTBOUND,
            Message.channel == ConversationChannel.EMAIL,
        )
        .order_by(Message.id.asc())
    )
    reusable_pending_message: Message | None = None
    for message in existing_voice_message_result.scalars().all():
        raw_payload = (
            message.raw_payload if isinstance(message.raw_payload, dict) else {}
        )
        raw_attempt_id = raw_payload.get("voice_call_attempt_id")
        try:
            message_attempt_id = (
                int(raw_attempt_id) if raw_attempt_id is not None else None
            )
        except (TypeError, ValueError):
            message_attempt_id = None
        message_to = normalize_voice_contact_email(message.to_address)
        is_voice_capture = (
            raw_payload.get("source") == "voice_ai_contact_capture"
            or message_attempt_id is not None
        )
        if message_attempt_id == attempt.id:
            if message.sent_at is None:
                message.to_address = email_address
                message.raw_payload = {
                    **raw_payload,
                    "voice_call_attempt_id": attempt.id,
                    "source": "voice_ai_contact_capture",
                }
                conversation.state = ConversationState.DRAFTING
            return message
        if (
            message.sent_at is not None
            and is_voice_capture
            and message_to == email_address
        ):
            return message
        if (
            reusable_pending_message is None
            and message.sent_at is None
            and (message.delivery_status or "")
            in {
                "draft",
                "send_failed",
            }
        ):
            reusable_pending_message = message

    if reusable_pending_message is not None:
        reusable_pending_message.to_address = email_address
        reusable_pending_message.provider = (
            reusable_pending_message.provider or "voice_contact_capture"
        )
        reusable_pending_message.raw_payload = {
            **(
                reusable_pending_message.raw_payload
                if isinstance(reusable_pending_message.raw_payload, dict)
                else {}
            ),
            "voice_call_attempt_id": attempt.id,
            "source": "voice_ai_contact_capture",
        }
        conversation.state = ConversationState.DRAFTING
        return reusable_pending_message

    existing_message_result = await db.execute(
        select(Message)
        .where(
            Message.conversation_id == conversation.id,
            Message.direction == MessageDirection.OUTBOUND,
            Message.channel == ConversationChannel.EMAIL,
            Message.sent_at.is_(None),
        )
        .order_by(Message.id.asc())
        .limit(1)
    )
    existing_message = existing_message_result.scalar_one_or_none()
    if existing_message is not None:
        existing_message.to_address = email_address
        existing_message.raw_payload = {
            **(
                existing_message.raw_payload
                if isinstance(existing_message.raw_payload, dict)
                else {}
            ),
            "voice_call_attempt_id": attempt.id,
            "source": "voice_ai_contact_capture",
        }
        conversation.state = ConversationState.DRAFTING
        return existing_message

    rendered = render_initial_quote_request(vehicle_request)
    draft = Message(
        conversation_id=conversation.id,
        direction=MessageDirection.OUTBOUND,
        channel=ConversationChannel.EMAIL,
        provider="voice_contact_capture",
        subject=rendered.subject,
        body_text=rendered.body_text,
        body_html=rendered.body_html,
        to_address=email_address,
        raw_payload={
            "render": rendered.render_metadata,
            "voice_call_attempt_id": attempt.id,
            "source": "voice_ai_contact_capture",
        },
        delivery_status="draft",
        parse_status="not_applicable",
        policy_status="pending",
    )
    db.add(draft)
    await db.flush()
    conversation.state = ConversationState.DRAFTING
    return draft


async def send_voice_contact_message_if_ready(
    db: AsyncSession,
    request: Request | None,
    *,
    message: Message | None,
) -> None:
    if message is None or message.sent_at is not None:
        return
    if (message.delivery_status or "") not in {"draft", "send_failed"}:
        return
    channel_name = (
        message.channel.value
        if hasattr(message.channel, "value")
        else str(message.channel)
    )
    if channel_name != ConversationChannel.EMAIL.value:
        return
    if not email_adapter.is_configured():
        return

    conversation = await db.get(Conversation, message.conversation_id)
    if conversation is None:
        return
    dealer = await db.get(Dealer, conversation.dealer_id)
    if dealer is None:
        return
    try:
        await send_message_via_policy(
            db, request, message=message, conversation=conversation, dealer=dealer
        )
    except HTTPException:
        return
    except RuntimeError as exc:
        message.delivery_status = "send_failed"
        message.policy_status = "send_failed"
        await record_request_audit_event(
            db,
            request,
            event_type="voice_contact_capture.auto_send_failed",
            entity_type="message",
            entity_id=str(message.id),
            payload={
                "conversation_id": conversation.id,
                "dealer_id": dealer.id,
                "dealer_name": dealer.rooftop_name,
                "error": str(exc),
            },
        )
    except Exception:
        logger.exception(
            "Voice contact capture automatic send failed for message %s", message.id
        )
        message.delivery_status = "send_failed"
        message.policy_status = "send_failed"
        await record_request_audit_event(
            db,
            request,
            event_type="voice_contact_capture.auto_send_failed",
            entity_type="message",
            entity_id=str(message.id),
            payload={
                "conversation_id": conversation.id,
                "dealer_id": dealer.id,
                "dealer_name": dealer.rooftop_name,
                "error": "Unhandled automatic send failure",
            },
        )


async def apply_voice_structured_result(
    db: AsyncSession,
    *,
    attempt: VoiceCallAttempt,
    structured: dict[str, Any],
    transcript_text: str | None = None,
    request: Request | None = None,
) -> Message | None:
    now = utc_now()
    call_result = str(
        structured.get("call_result") or attempt.call_result or "failed"
    ).strip()
    attempt.call_result = call_result
    attempt.structured_result_json = structured
    attempt.summary = (
        str(structured.get("short_summary") or attempt.summary or "").strip() or None
    )
    attempt.followup_channel = (
        str(
            structured.get("preferred_followup_channel")
            or attempt.followup_channel
            or ""
        ).strip()
        or None
    )
    attempt.followup_contact_name = (
        str(
            structured.get("contact_name") or attempt.followup_contact_name or ""
        ).strip()
        or None
    )
    structured_email = normalize_voice_contact_email(
        str(structured.get("contact_email") or "").strip()
    )
    if structured_email:
        attempt.followup_contact_email = structured_email
    elif call_result != "human_contact_captured":
        attempt.followup_contact_email = None
    attempt.followup_contact_phone = normalize_voice_phone(
        str(
            structured.get("contact_phone") or attempt.followup_contact_phone or ""
        ).strip()
    )
    attempt.stock_number = (
        str(structured.get("stock_number") or attempt.stock_number or "").strip()
        or None
    )
    attempt.vin = str(structured.get("vin") or attempt.vin or "").strip() or None
    if transcript_text:
        attempt.transcript_text = transcript_text
    if structured.get("do_not_call") or call_result == "do_not_call":
        attempt.do_not_call_requested_at = attempt.do_not_call_requested_at or now
    draft = await persist_voice_contact_result(db, attempt=attempt, request=request)
    attempt.updated_at = now
    await send_voice_contact_message_if_ready(db, request, message=draft)
    return draft


def default_contact_discovery_entry_url(dealer: Dealer) -> str | None:
    domain = (dealer.primary_domain or "").strip().lower().replace("www.", "")
    if not domain:
        return None
    if domain.startswith("http://") or domain.startswith("https://"):
        return domain
    return f"https://{domain}"


def contact_discovery_cooldown_until(
    attempt: ContactDiscoveryAttempt | None,
) -> datetime | None:
    return contact_discovery_cooldown_deadline(
        attempt.status if attempt is not None else None,
        attempt.finished_at if attempt is not None else None,
    )


async def best_active_email_contact_point(
    db: AsyncSession,
    *,
    dealer_id: int,
) -> DealerContactPoint | None:
    result = await db.execute(
        select(DealerContactPoint)
        .where(
            DealerContactPoint.dealer_id == dealer_id,
            DealerContactPoint.channel == "email",
            DealerContactPoint.is_active.is_(True),
            DealerContactPoint.contact_value.is_not(None),
        )
        .order_by(
            DealerContactPoint.last_verified_at.desc(),
            DealerContactPoint.score.desc(),
            DealerContactPoint.route_priority.asc(),
            DealerContactPoint.id.asc(),
        )
    )
    for point in result.scalars().all():
        if (point.metadata_json or {}).get("bootstrap_eligible", True):
            return point
    return None


async def latest_contact_discovery_attempt_for_scope(
    db: AsyncSession,
    *,
    buyer_id: int,
    vehicle_request_id: int,
    dealer_id: int,
) -> ContactDiscoveryAttempt | None:
    result = await db.execute(
        select(ContactDiscoveryAttempt)
        .where(
            ContactDiscoveryAttempt.buyer_id == buyer_id,
            ContactDiscoveryAttempt.vehicle_request_id == vehicle_request_id,
            ContactDiscoveryAttempt.dealer_id == dealer_id,
        )
        .order_by(ContactDiscoveryAttempt.id.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def persist_contact_discovery_artifacts(
    db: AsyncSession,
    *,
    attempt: ContactDiscoveryAttempt,
    artifacts: list[Any],
    uploaded_by_email: str | None,
) -> list[Artifact]:
    persisted: list[Artifact] = []
    for artifact in artifacts:
        persisted_artifact = await persist_blob_artifact(
            db,
            filename=artifact.filename,
            content_type=artifact.content_type,
            blob_bytes=artifact.blob_bytes,
            vehicle_request_id=attempt.vehicle_request_id,
            conversation_id=None,
            uploaded_by_email=uploaded_by_email,
        )
        db.add(
            ContactEvidence(
                dealer_contact_point_id=attempt.contact_point_id,
                contact_discovery_attempt_id=attempt.id,
                artifact_id=persisted_artifact.id,
                evidence_type=artifact.evidence_type,
                payload_json={
                    "artifact_id": persisted_artifact.id,
                    **(artifact.metadata or {}),
                },
            )
        )
        persisted.append(persisted_artifact)
    return persisted


async def persist_contact_discovery_transcripts(
    db: AsyncSession,
    *,
    attempt: ContactDiscoveryAttempt,
    transcript_entries: list[Any],
    uploaded_by_email: str | None,
) -> list[WebchatTranscript]:
    persisted: list[WebchatTranscript] = []
    transcript_payload: list[dict[str, Any]] = []
    for index, entry in enumerate(transcript_entries, start=1):
        record = WebchatTranscript(
            contact_discovery_attempt_id=attempt.id,
            conversation_role=entry.role,
            sequence_no=index,
            message_text=entry.text,
            message_timestamp=entry.timestamp,
            extracted_emails_json=entry.extracted_emails,
            raw_html_excerpt=entry.raw_html_excerpt,
            metadata_json=entry.metadata,
        )
        db.add(record)
        persisted.append(record)
        transcript_payload.append(
            {
                "role": entry.role,
                "text": entry.text,
                "timestamp": entry.timestamp.isoformat() if entry.timestamp else None,
                "extracted_emails": entry.extracted_emails,
                "metadata": entry.metadata,
            }
        )
    await db.flush()
    if transcript_payload:
        transcript_artifact = await persist_blob_artifact(
            db,
            filename=f"contact-discovery-{attempt.id}-transcript.json",
            content_type="application/json",
            blob_bytes=json.dumps(transcript_payload, indent=2).encode("utf-8"),
            vehicle_request_id=attempt.vehicle_request_id,
            conversation_id=None,
            uploaded_by_email=uploaded_by_email,
        )
        db.add(
            ContactEvidence(
                dealer_contact_point_id=attempt.contact_point_id,
                contact_discovery_attempt_id=attempt.id,
                artifact_id=transcript_artifact.id,
                evidence_type="contact_discovery_transcript_json",
                payload_json={"artifact_id": transcript_artifact.id},
            )
        )
    return persisted


async def bootstrap_email_from_contact_discovery(
    db: AsyncSession,
    *,
    request: Request | None,
    vehicle_request: VehicleRequest,
    dealer: Dealer,
    contact_point: DealerContactPoint,
    auto_send_email: bool,
) -> tuple[Conversation, Message, bool, str | None, bool]:
    normalized_email = (contact_point.contact_value or "").strip().lower()
    if "@" not in normalized_email:
        raise ValueError(
            "Discovered contact point does not contain a valid email address"
        )

    dealer.contact_email = normalized_email
    coverage_snapshot = await build_request_dealer_coverage(
        vehicle_request, db, refresh_inventory=False
    )
    lead_unit = next(
        (
            entry.inventory_units[0]
            for entry in coverage_snapshot.entries
            if entry.dealer.id == dealer.id and entry.inventory_units
        ),
        None,
    )
    (
        conversation,
        draft,
        created_draft,
    ) = await bootstrap_email_conversation_for_request_dealer(
        vehicle_request,
        dealer,
        db,
        contact_point=contact_point,
        dealer_email=normalized_email,
        inventory_unit=lead_unit,
    )
    auto_sent = False
    send_error: str | None = None
    if auto_send_email and created_draft and email_adapter.is_configured():
        try:
            await send_message_via_policy(
                db,
                request,
                message=draft,
                conversation=conversation,
                dealer=dealer,
            )
            auto_sent = True
        except HTTPException as exc:
            send_error = (
                json.dumps(exc.detail)
                if isinstance(exc.detail, dict)
                else str(exc.detail)
            )
        except RuntimeError as exc:
            send_error = str(exc)
    return conversation, draft, auto_sent, send_error, created_draft


def discovered_phone_candidates_from_browser_result(
    result: BrowserDiscoveryResult,
) -> list[str]:
    metrics = result.metrics_json if isinstance(result.metrics_json, dict) else {}
    workflow_summary = (
        metrics.get("workflow_summary")
        if isinstance(metrics.get("workflow_summary"), dict)
        else {}
    )
    raw_candidates: list[str] = []
    for bucket in (
        workflow_summary.get("phones"),
        metrics.get("page_scan_phones"),
    ):
        if isinstance(bucket, list):
            raw_candidates.extend(str(item) for item in bucket if item)

    normalized_candidates: list[str] = []
    seen: set[str] = set()
    for candidate in raw_candidates:
        normalized = normalize_sms_phone(candidate)
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        normalized_candidates.append(normalized)
    return normalized_candidates


def log_contact_discovery_event(event_name: str, **payload: Any) -> None:
    logger.info("%s %s", event_name, json.dumps(payload, sort_keys=True, default=str))


def describe_request_market(purchase_state: str | None, search_city: str | None) -> str:
    if purchase_state and search_city:
        return f"{search_city} area in {purchase_state}"
    if purchase_state:
        return purchase_state
    if search_city:
        return f"{search_city} area"
    return "the configured search area"


def boost_dealer_response_score(
    dealer: Dealer | None,
    *,
    created_quote: Quote | None,
    parsed: QuoteParseResult | None,
) -> None:
    if dealer is None:
        return

    current = max(float(dealer.response_score or 0.0), 0.0)
    increment = 0.14
    if created_quote is not None:
        increment += 0.18
    if parsed is not None and not message_needs_clarification(parsed):
        increment += 0.08
    dealer.response_score = min(current + increment, 1.0)


def map_delivery_status(event_type: str) -> str:
    return {
        "processed": "processed",
        "delivered": "delivered",
        "deferred": "deferred",
        "bounce": "bounced",
        "dropped": "dropped",
        "open": "opened",
        "click": "clicked",
        "spamreport": "spam_reported",
    }.get(event_type.lower(), event_type.lower())


def extract_rfc822_parts(
    raw_message: bytes,
) -> tuple[dict[str, str | None], str, str | None, list[tuple[str, str | None, bytes]]]:
    parsed_message = BytesParser(policy=email_default_policy).parsebytes(raw_message)
    headers = {
        "subject": str(parsed_message.get("subject", "")).strip() or None,
        "from": str(parsed_message.get("from", "")).strip() or None,
        "to": str(parsed_message.get("to", "")).strip() or None,
        "message_id": str(parsed_message.get("message-id", "")).strip() or None,
        "in_reply_to": str(parsed_message.get("in-reply-to", "")).strip() or None,
        "references": str(parsed_message.get("references", "")).strip() or None,
    }
    body_text = ""
    body_html: str | None = None
    attachments: list[tuple[str, str | None, bytes]] = []
    unnamed_index = 0

    if parsed_message.is_multipart():
        for part in parsed_message.walk():
            if part.get_content_maintype() == "multipart":
                continue
            content_type = part.get_content_type()
            content_disposition = part.get_content_disposition()
            filename = part.get_filename()
            payload_bytes = part.get_payload(decode=True) or b""
            if content_disposition == "attachment" or filename:
                unnamed_index += 1
                attachments.append(
                    (
                        filename or f"attachment-{unnamed_index}.bin",
                        content_type,
                        payload_bytes,
                    )
                )
                continue

            try:
                content = part.get_content()
            except Exception:
                content = payload_bytes.decode("utf-8", errors="replace")
            if content_type == "text/plain" and not body_text:
                body_text = str(content)
            elif content_type == "text/html" and not body_html:
                body_html = str(content)
    else:
        try:
            content = parsed_message.get_content()
        except Exception:
            content = raw_message.decode("utf-8", errors="replace")
        if parsed_message.get_content_type() == "text/html":
            body_html = str(content)
        else:
            body_text = str(content)

    return headers, body_text, body_html, attachments


async def parse_inbound_message(
    db: AsyncSession,
    *,
    request: Request | None,
    conversation: Conversation,
    message: Message,
    attachment_artifacts: list[Artifact],
    parse_source_text: str | None = None,
) -> tuple[Quote | None, QuoteParseResult | None]:
    parse_source_text = parse_source_text or build_parse_source_text(
        message, attachment_artifacts=attachment_artifacts
    )
    created_quote, parsed = await parse_and_persist_quote_result(
        db,
        conversation=conversation,
        raw_text=parse_source_text,
        source_message_id=message.id,
        source_artifact_id=parse_source_artifact_id(
            message, attachment_artifacts=attachment_artifacts
        ),
    )
    if parsed is None:
        message.parse_status = "skipped"
        return None, None
    if created_quote is None:
        message.parse_status = (
            "needs_clarification" if message_needs_clarification(parsed) else "skipped"
        )
        if message.parse_status == "needs_clarification":
            await record_request_audit_event(
                db,
                request,
                event_type="message.parse_needs_clarification",
                entity_type="message",
                entity_id=str(message.id),
                payload={
                    "conversation_id": conversation.id,
                    "parse_confidence": parsed.parse_confidence,
                    "is_ambiguous": parsed.is_ambiguous,
                    "quote_persisted": False,
                },
            )
        return None, parsed

    await record_request_audit_event(
        db,
        request,
        event_type="quote.ingested",
        entity_type="quote",
        entity_id=str(created_quote.id),
        payload={
            "conversation_id": conversation.id,
            "dealer_id": conversation.dealer_id,
            "source_message_id": message.id,
            "out_the_door_total": created_quote.out_the_door_total,
            "clean_out_the_door_total": created_quote.clean_out_the_door_total,
            "parse_confidence": created_quote.parse_confidence,
        },
    )

    if message_needs_clarification(parsed):
        message.parse_status = "needs_clarification"
        await record_request_audit_event(
            db,
            request,
            event_type="message.parse_needs_clarification",
            entity_type="message",
            entity_id=str(message.id),
            payload={
                "conversation_id": conversation.id,
                "parse_confidence": parsed.parse_confidence,
                "is_ambiguous": parsed.is_ambiguous,
            },
        )
        return created_quote, parsed

    message.parse_status = "parsed"
    conversation.state = ConversationState.AWAITING_BUYER
    return created_quote, parsed


def _normalized_message_reference(value: object) -> str:
    return str(value or "").strip().strip("<>").lower()


async def resolve_autopilot_inbound_parent(
    db: AsyncSession,
    *,
    conversation: Conversation,
    in_reply_to: str | None,
    references_raw: str | None,
) -> tuple[Message | None, bool]:
    """Resolve one exact Autopilot owner; ambiguity always fails closed."""

    result = await db.execute(
        select(Message)
        .where(
            Message.conversation_id == conversation.id,
            Message.direction == MessageDirection.OUTBOUND,
            Message.autopilot_outreach_run_id.is_not(None),
            Message.autopilot_dealer_target_id.is_not(None),
        )
        .order_by(Message.sent_at.desc(), Message.id.desc())
    )
    candidates = list(result.scalars().all())
    if not candidates:
        return None, False

    references = {
        _normalized_message_reference(item)
        for item in str(references_raw or "").split()
        if _normalized_message_reference(item)
    }
    direct_reference = _normalized_message_reference(in_reply_to)
    if direct_reference:
        references.add(direct_reference)
    if references:
        exact = [
            candidate
            for candidate in candidates
            if references
            & {
                _normalized_message_reference(candidate.internet_message_id),
                _normalized_message_reference(candidate.external_message_id),
                _normalized_message_reference(candidate.provider_message_id),
            }
        ]
        if len(exact) == 1:
            return exact[0], False
        if len(exact) > 1:
            return None, True

    owner_pairs = {
        (
            candidate.autopilot_outreach_run_id,
            candidate.autopilot_dealer_target_id,
        )
        for candidate in candidates
    }
    if len(owner_pairs) == 1:
        return candidates[0], False
    return None, True


async def ingest_inbound_message(
    db: AsyncSession,
    *,
    request: Request | None,
    conversation: Conversation,
    provider: str,
    payload: dict[str, Any],
    raw_payload_bytes: bytes,
    raw_payload_filename: str,
    raw_payload_content_type: str,
    body_text: str,
    body_html: str | None,
    attachments: list[tuple[str, str | None, bytes]],
    imap_uid: str | None = None,
) -> dict[str, Any]:
    headers = extract_thread_headers(payload)
    internet_message_id = headers["message_id"]
    duplicate_filters = []
    if internet_message_id:
        duplicate_filters.append(Message.internet_message_id == internet_message_id)
        duplicate_filters.append(Message.external_message_id == internet_message_id)
    if imap_uid:
        duplicate_filters.append(Message.imap_uid == imap_uid)
    if duplicate_filters:
        duplicate_result = await db.execute(
            select(Message).where(or_(*duplicate_filters)).limit(1)
        )
        duplicate_message = duplicate_result.scalar_one_or_none()
        if duplicate_message is not None:
            return {"status": "duplicate", "message_id": duplicate_message.id}

    autopilot_parent, autopilot_parent_ambiguous = (
        await resolve_autopilot_inbound_parent(
            db,
            conversation=conversation,
            in_reply_to=headers["in_reply_to"],
            references_raw=headers["references"],
        )
    )
    autopilot_managed = bool(
        autopilot_parent is not None
        or autopilot_parent_ambiguous
        or conversation.channel_strategy == "autopilot_stub_dispatch"
    )

    raw_artifact = await persist_blob_artifact(
        db,
        filename=raw_payload_filename,
        content_type=raw_payload_content_type,
        blob_bytes=raw_payload_bytes,
        vehicle_request_id=conversation.vehicle_request_id,
        conversation_id=conversation.id,
        uploaded_by_email=request_actor_email(request),
    )
    now = utc_now()
    message = Message(
        conversation_id=conversation.id,
        buyer_id=conversation.buyer_id,
        autopilot_outreach_run_id=(
            autopilot_parent.autopilot_outreach_run_id
            if autopilot_parent is not None
            else None
        ),
        autopilot_dealer_target_id=(
            autopilot_parent.autopilot_dealer_target_id
            if autopilot_parent is not None
            else None
        ),
        provider=provider,
        direction=MessageDirection.INBOUND,
        channel=ConversationChannel.EMAIL,
        subject=headers["subject"] or "Dealer reply",
        body_text=body_text or "",
        body_html=body_html,
        from_address=headers["from"],
        to_address=headers["to"],
        internet_message_id=internet_message_id,
        external_message_id=internet_message_id,
        in_reply_to=headers["in_reply_to"],
        references_raw=headers["references"],
        thread_id=conversation.external_thread_key
        or headers["references"]
        or internet_message_id,
        raw_payload_path=raw_artifact.id,
        raw_payload={
            **payload,
            "autopilot_parent_message_id": (
                autopilot_parent.id if autopilot_parent is not None else None
            ),
            "autopilot_parent_ambiguous": autopilot_parent_ambiguous,
        },
        delivery_status="received",
        parse_status="queued",
        received_at=now,
        policy_status="ingested",
        imap_uid=imap_uid,
    )
    db.add(message)
    await db.flush()

    attachment_artifacts = await build_message_attachment_artifacts(
        db,
        message=message,
        attachments=attachments,
        vehicle_request_id=conversation.vehicle_request_id,
        uploaded_by_email=request_actor_email(request),
    )

    conversation.last_message_at = message.received_at
    conversation.state = ConversationState.AWAITING_PARSE
    await record_request_audit_event(
        db,
        request,
        event_type="message.ingested",
        entity_type="message",
        entity_id=str(message.id),
        payload={
            "conversation_id": conversation.id,
            "provider": provider,
            "from_address": message.from_address,
            "internet_message_id": message.internet_message_id,
            "attachment_count": len(attachment_artifacts),
        },
    )

    parse_source_text = build_parse_source_text(
        message, attachment_artifacts=attachment_artifacts
    )
    created_quote, parsed = await parse_inbound_message(
        db,
        request=request,
        conversation=conversation,
        message=message,
        attachment_artifacts=attachment_artifacts,
        parse_source_text=parse_source_text,
    )
    buyer = (
        await db.get(Buyer, conversation.buyer_id) if conversation.buyer_id else None
    )
    detected_tags = await persist_detected_dealer_tags(
        db,
        conversation=conversation,
        message=message,
        created_quote=created_quote,
        parsed=parsed,
        raw_text=parse_source_text,
        buyer=buyer,
    )
    if detected_tags:
        await record_request_audit_event(
            db,
            request,
            event_type="dealer_tags.detected",
            entity_type="message",
            entity_id=str(message.id),
            payload={
                "conversation_id": conversation.id,
                "quote_id": created_quote.id if created_quote is not None else None,
                "tags": [tag.tag_id for tag in detected_tags],
            },
        )
    dealer = (
        await db.get(Dealer, conversation.dealer_id) if conversation.dealer_id else None
    )
    boost_dealer_response_score(
        dealer,
        created_quote=created_quote,
        parsed=parsed,
    )
    vehicle_request = await db.get(VehicleRequest, conversation.vehicle_request_id)
    drafted_follow_up = None
    if vehicle_request is not None and not autopilot_managed:
        drafted_follow_up = await draft_inbound_follow_up(
            db,
            request=request,
            conversation=conversation,
            vehicle_request=vehicle_request,
            inbound_message=message,
            parsed=parsed,
            raw_text=parse_source_text,
            detected_tags=detected_tags,
        )
        if drafted_follow_up is not None:
            render_payload = dict(
                (drafted_follow_up.raw_payload or {}).get("render") or {}
            )
            await auto_send_inbound_reply(
                db,
                request,
                message=drafted_follow_up,
                conversation=conversation,
                reason=str(
                    render_payload.get("auto_reply_reason") or "inbound_follow_up"
                ),
            )
    await db.commit()

    if (
        drafted_follow_up is None
        and created_quote is not None
        and parsed is not None
        and not message_needs_clarification(parsed)
        and vehicle_request is not None
        and not autopilot_managed
    ):
        quote_reply = await evaluate_quote_and_draft_counter(
            created_quote, vehicle_request, conversation, db
        )
        if quote_reply is not None:
            render_payload = dict((quote_reply.raw_payload or {}).get("render") or {})
            await auto_send_inbound_reply(
                db,
                request,
                message=quote_reply,
                conversation=conversation,
                reason=str(render_payload.get("auto_reply_reason") or "quote_reply"),
            )

    if created_quote is None and not autopilot_managed:
        from services.messaging.buyer_notifications import (
            enqueue_dealer_reply_notification,
        )
        await enqueue_dealer_reply_notification(db, message=message)
        await db.commit()

    return {
        "status": (
            "autopilot_parent_ambiguous"
            if autopilot_parent_ambiguous
            else "autopilot_queued"
            if autopilot_managed
            else "needs_clarification"
            if message.parse_status == "needs_clarification"
            else "processed"
        ),
        "message_id": message.id,
        "quote_id": created_quote.id if created_quote else None,
    }


async def locate_message_for_delivery_event(
    db: AsyncSession, event: dict[str, Any]
) -> Message | None:
    message_id = str(event.get("message_id", "")).strip()
    if message_id.isdigit():
        message = await db.get(Message, int(message_id))
        if message is not None:
            return message

    provider_message_id = str(event.get("sg_message_id", "")).strip() or None
    smtp_message_id = str(event.get("smtp-id", "")).strip().strip("<>") or None
    filters = []
    if provider_message_id:
        filters.append(Message.provider_message_id == provider_message_id)
    if smtp_message_id:
        filters.append(Message.internet_message_id == smtp_message_id)
        filters.append(Message.external_message_id == smtp_message_id)
    if not filters:
        return None

    result = await db.execute(
        select(Message).where(or_(*filters)).order_by(Message.id.desc()).limit(1)
    )
    return result.scalar_one_or_none()


async def process_delivery_events(
    db: AsyncSession,
    *,
    request: Request | None,
    events: list[dict[str, Any]],
) -> dict[str, int]:
    processed = 0
    duplicates = 0
    unmatched = 0

    for event in events:
        event_type = str(event.get("event", "")).strip().lower()
        if not event_type:
            continue
        provider_event_id = str(event.get("sg_event_id", "")).strip() or None
        if provider_event_id:
            existing_result = await db.execute(
                select(EmailDeliveryEvent)
                .where(EmailDeliveryEvent.provider_event_id == provider_event_id)
                .limit(1)
            )
            if existing_result.scalar_one_or_none() is not None:
                duplicates += 1
                continue

        if event_type in {"bounce", "dropped", "spamreport"}:
            from services.messaging.buyer_notifications import (
                suppress_buyer_email_for_delivery_event,
            )
            await suppress_buyer_email_for_delivery_event(
                db,
                buyer_email=event.get("email"),
                reason=f"sendgrid_{event_type}",
            )

        message = await locate_message_for_delivery_event(db, event)
        if message is None:
            unmatched += 1
            continue

        raw_timestamp = event.get("timestamp")
        try:
            occurred_at = utc_fromtimestamp(int(raw_timestamp))
        except (TypeError, ValueError):
            occurred_at = utc_now()
        message.delivery_status = map_delivery_status(event_type)
        if not message.provider_message_id:
            message.provider_message_id = (
                str(event.get("sg_message_id", "")).strip() or None
            )
        smtp_message_id = str(event.get("smtp-id", "")).strip().strip("<>")
        if smtp_message_id and not message.internet_message_id:
            message.internet_message_id = smtp_message_id
            message.external_message_id = smtp_message_id

        db.add(
            EmailDeliveryEvent(
                message_id=message.id,
                provider="sendgrid",
                event_type=event_type,
                provider_event_id=provider_event_id,
                occurred_at=occurred_at,
                payload_json=event,
            )
        )
        await record_request_audit_event(
            db,
            request,
            event_type="message.delivery_event",
            entity_type="message",
            entity_id=str(message.id),
            payload={
                "event_type": event_type,
                "delivery_status": message.delivery_status,
                "provider_event_id": provider_event_id,
            },
        )
        processed += 1

    await db.commit()
    return {"processed": processed, "duplicates": duplicates, "unmatched": unmatched}


async def poll_imap_inbox(
    db: AsyncSession,
    *,
    request: Request | None = None,
    max_messages: int = 20,
) -> dict[str, int]:
    envelopes = await email_adapter.poll_inbound(max_messages=max_messages)
    processed = 0
    duplicates = 0
    unmatched = 0

    for envelope in envelopes:
        headers, body_text, body_html, attachments = extract_rfc822_parts(
            envelope.raw_message
        )
        payload = {
            "from": headers["from"],
            "to": headers["to"],
            "subject": headers["subject"],
            "message_id": headers["message_id"],
            "in_reply_to": headers["in_reply_to"],
            "references": headers["references"],
            "email": envelope.raw_message.decode("utf-8", errors="replace"),
            "source": "imap",
        }
        conversation = await match_conversation_for_inbound(db, payload)
        if conversation is None:
            unmatched += 1
            await email_adapter.mark_inbound_seen(envelope.uid)
            continue

        result = await ingest_inbound_message(
            db,
            request=request,
            conversation=conversation,
            provider="imap",
            payload=payload,
            raw_payload_bytes=envelope.raw_message,
            raw_payload_filename=f"imap-{envelope.uid}.eml",
            raw_payload_content_type="message/rfc822",
            body_text=body_text,
            body_html=body_html,
            attachments=attachments,
            imap_uid=envelope.uid,
        )
        if result["status"] == "duplicate":
            duplicates += 1
        else:
            processed += 1
        await email_adapter.mark_inbound_seen(envelope.uid)

    return {"processed": processed, "duplicates": duplicates, "unmatched": unmatched}


async def auto_send_bootstrapped_messages(
    db: AsyncSession,
    request: Request | None,
    *,
    request_id: int | None,
) -> int:
    if not email_adapter.is_configured() and not twilio_outbound_configured():
        return 0

    message_query = (
        select(Message)
        .join(Conversation, Conversation.id == Message.conversation_id)
        .where(
            Message.direction == MessageDirection.OUTBOUND,
            Message.autopilot_outreach_run_id.is_(None),
            Message.sent_at.is_(None),
            or_(
                Message.delivery_status == "draft",
                and_(
                    Message.channel != ConversationChannel.SMS,
                    Message.delivery_status == "send_failed",
                ),
            ),
        )
        .order_by(Message.id.asc())
    )
    if request_id is not None:
        message_query = message_query.where(
            Conversation.vehicle_request_id == request_id
        )

    message_result = await db.execute(message_query)
    sent_count = 0
    for message in message_result.scalars().all():
        conversation = await db.get(Conversation, message.conversation_id)
        if conversation is None:
            continue
        # Dealer outreach is a paid-pilot capability. When entitlement
        # enforcement is live, requests without a qualifying Autopilot
        # purchase keep their drafts unsent.
        if package_entitlement_enforcement_enabled(
            buyer_id=conversation.buyer_id
        ):
            entitlement = await resolve_entitlement(
                db,
                buyer_id=conversation.buyer_id,
                capability=CAPABILITY_AUTOPILOT_REQUEST,
                vehicle_request_id=conversation.vehicle_request_id,
            )
            if entitlement.purchase is None or not entitlement.enabled:
                continue
        message_payload = (
            message.raw_payload if isinstance(message.raw_payload, dict) else {}
        )
        auto_send_attempts = int(message_payload.get("auto_send_attempts") or 0)
        if auto_send_attempts >= 3:
            continue
        message.raw_payload = {
            **message_payload,
            "auto_send_attempts": auto_send_attempts + 1,
        }
        dealer = await db.get(Dealer, conversation.dealer_id)
        channel_name = (
            message.channel.value
            if hasattr(message.channel, "value")
            else str(message.channel)
        )
        if dealer is None:
            continue
        if channel_name == "sms" and not twilio_outbound_configured():
            continue
        if channel_name != "sms" and not email_adapter.is_configured():
            continue
        try:
            send_result = await send_message_via_policy(
                db,
                request,
                message=message,
                conversation=conversation,
                dealer=dealer,
            )
        except HTTPException:
            continue
        except RuntimeError as exc:
            message.delivery_status = "send_failed"
            message.policy_status = "send_failed"
            if channel_name == "sms":
                message.raw_payload = {
                    **(
                        message.raw_payload
                        if isinstance(message.raw_payload, dict)
                        else {}
                    ),
                    "auto_send_retry_blocked": True,
                    "last_auto_send_error": str(exc)[:500],
                    "last_auto_send_failed_at": utc_now().isoformat(),
                }
            await record_request_audit_event(
                db,
                request,
                event_type="message.auto_send_failed",
                entity_type="message",
                entity_id=str(message.id),
                payload={
                    "conversation_id": conversation.id,
                    "dealer_id": dealer.id,
                    "dealer_name": dealer.rooftop_name,
                    "error": str(exc),
                },
            )
            await db.commit()
            continue
        except Exception:
            logger.exception(
                "Automatic outbound send failed for message %s", message.id
            )
            message.delivery_status = "send_failed"
            message.policy_status = "send_failed"
            if channel_name == "sms":
                message.raw_payload = {
                    **(
                        message.raw_payload
                        if isinstance(message.raw_payload, dict)
                        else {}
                    ),
                    "auto_send_retry_blocked": True,
                    "last_auto_send_error": "Unhandled automatic send failure",
                    "last_auto_send_failed_at": utc_now().isoformat(),
                }
            await record_request_audit_event(
                db,
                request,
                event_type="message.auto_send_failed",
                entity_type="message",
                entity_id=str(message.id),
                payload={
                    "conversation_id": conversation.id,
                    "dealer_id": dealer.id,
                    "dealer_name": dealer.rooftop_name,
                    "error": "Unhandled automatic send failure",
                },
            )
            await db.commit()
            continue
        await record_request_audit_event(
            db,
            request,
            event_type="dealer_outreach.auto_sent",
            entity_type="vehicle_request",
            entity_id=str(conversation.vehicle_request_id),
            payload={
                "conversation_id": conversation.id,
                "dealer_id": dealer.id,
                "dealer_name": dealer.rooftop_name,
                "to_address": send_result.get("to_address"),
                "sent_at": send_result["sent_at"],
            },
        )
        await db.commit()
        sent_count += 1
    return sent_count


async def source_created_vehicle_request_background(
    request_id: int,
    session_factory: async_sessionmaker[AsyncSession] | None = None,
) -> None:
    factory = session_factory or AsyncSessionLocal
    async with factory() as db:
        vehicle_request = await db.get(VehicleRequest, request_id)
        if vehicle_request is None:
            return

        try:
            bootstrapped_count = await source_dealers_for_request(vehicle_request, db)
            await record_request_audit_event(
                db,
                None,
                event_type="vehicle_request.sourcing_completed",
                entity_type="vehicle_request",
                entity_id=str(request_id),
                payload={"bootstrapped_count": bootstrapped_count},
            )
            await db.commit()

            sent_count = 0
            try:
                sent_count = await auto_send_bootstrapped_messages(
                    db, None, request_id=request_id
                )
            except RuntimeError:
                sent_count = 0
            if sent_count > 0:
                await record_request_audit_event(
                    db,
                    None,
                    event_type="vehicle_request.auto_send_completed",
                    entity_type="vehicle_request",
                    entity_id=str(request_id),
                    payload={"sent_count": sent_count},
                )
                await db.commit()
        except Exception:
            await db.rollback()
            logger.exception(
                "Background sourcing failed for vehicle request %s", request_id
            )
            failure_request = await db.get(VehicleRequest, request_id)
            if failure_request is None:
                return
            await record_request_audit_event(
                db,
                None,
                event_type="vehicle_request.sourcing_failed",
                entity_type="vehicle_request",
                entity_id=str(request_id),
                payload={"error": "Background sourcing failed"},
            )
            await db.commit()


@app.get("/health")
async def health_check(db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    """Liveness + readiness: DB probe, applied alembic revision, deploy SHA."""
    payload: dict[str, Any] = {"status": "ok"}
    try:
        revision = (
            await db.execute(text("SELECT version_num FROM alembic_version"))
        ).scalar_one_or_none()
    except Exception:
        return JSONResponse(
            status_code=503,
            content={"status": "unavailable", "database": "unreachable"},
        )
    payload["database"] = "ok"
    payload["alembic_revision"] = revision
    payload["git_sha"] = (
        os.getenv("RENDER_GIT_COMMIT")
        or os.getenv("GIT_SHA")
        or os.getenv("SOURCE_VERSION")
        or "unknown"
    )
    return payload


@app.get("/api/vehicle-catalog/years")
async def get_vehicle_catalog_years(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> VehicleCatalogOptionsOut:
    await require_buyer(request, db)
    return await vehicle_catalog_service.list_years()


@app.get("/api/vehicle-catalog/makes")
async def get_vehicle_catalog_makes(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> VehicleCatalogOptionsOut:
    await require_buyer(request, db)
    return await vehicle_catalog_service.list_makes()


@app.get("/api/vehicle-catalog/models")
async def get_vehicle_catalog_models(
    request: Request,
    make: str = Query(..., min_length=1, max_length=80),
    year: str = Query(..., min_length=4, max_length=9),
    db: AsyncSession = Depends(get_db),
) -> VehicleCatalogOptionsOut:
    await require_buyer(request, db)
    return await vehicle_catalog_service.list_models(make=make, year=year)


@app.get("/api/vehicle-catalog/trims")
async def get_vehicle_catalog_trims(
    request: Request,
    make: str = Query(..., min_length=1, max_length=80),
    model: str = Query(..., min_length=1, max_length=120),
    year: str = Query(..., min_length=4, max_length=9),
    db: AsyncSession = Depends(get_db),
) -> VehicleCatalogOptionsOut:
    await require_buyer(request, db)
    return await vehicle_catalog_service.list_trims(make=make, model=model, year=year)


@app.get("/api/vehicle-catalog/colors")
async def get_vehicle_catalog_colors(
    request: Request,
    make: str = Query(..., min_length=1, max_length=80),
    model: str = Query(..., min_length=1, max_length=120),
    year: str = Query(..., min_length=4, max_length=9),
    db: AsyncSession = Depends(get_db),
) -> VehicleCatalogOptionsOut:
    await require_buyer(request, db)
    return await vehicle_catalog_service.list_exterior_colors(
        make=make, model=model, year=year
    )


@app.get("/api/vehicle-catalog/pricing-guidance")
async def get_vehicle_pricing_guidance(
    request: Request,
    purchase_state: str = Query(..., min_length=2, max_length=2),
    make: str = Query(..., min_length=1, max_length=80),
    model: str = Query(..., min_length=1, max_length=120),
    trim: str = Query(..., min_length=1, max_length=120),
    year: str = Query(..., min_length=4, max_length=9),
    radius_miles: int = Query(100, ge=25, le=1000),
    finance_mode: FinanceMode = Query(FinanceMode.CASH),
    db: AsyncSession = Depends(get_db),
) -> VehiclePricingGuidanceOut:
    await require_buyer(request, db)
    return await intake_pricing_guidance_service.get_guidance(
        purchase_state=purchase_state,
        year=year,
        make=make,
        model=model,
        trim=trim,
        radius_miles=radius_miles,
        finance_mode=finance_mode,
    )


@app.post("/api/launch-interest", response_model=LaunchInterestOut)
async def create_launch_interest(
    req: LaunchInterestCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> LaunchInterestOut:
    package_id = req.package_id.strip()

    if req.website and req.website.strip():
        return LaunchInterestOut(
            package_id=package_id or "unknown",
            status="accepted",
            recorded=False,
            message=LAUNCH_INTEREST_CONFIRMATION_MESSAGE,
            no_checkout_started=True,
        )

    normalized_email = normalize_buyer_email(req.email)
    if not valid_launch_interest_email(normalized_email):
        raise HTTPException(status_code=422, detail="Valid email is required")

    valid_package_ids = load_public_launch_package_ids()
    if package_id not in valid_package_ids:
        raise HTTPException(
            status_code=400, detail="Package is not available for founding access"
        )

    zip_or_state = normalize_launch_interest_text(req.zip_or_state, max_length=32)
    if not zip_or_state or len(zip_or_state) < 2:
        raise HTTPException(status_code=422, detail="ZIP or state is required")

    vehicle_year_make_model = normalize_launch_interest_text(
        req.vehicle_year_make_model, max_length=160
    )
    timing = normalize_launch_interest_text(req.timing, max_length=80)
    source = normalize_launch_interest_text(req.source, max_length=80) or "homepage"

    result = await db.execute(
        select(LaunchInterest).where(
            LaunchInterest.normalized_email == normalized_email,
            LaunchInterest.package_id == package_id,
        )
    )
    interest = result.scalar_one_or_none()
    duplicate = interest is not None

    def apply_duplicate_update(existing_interest: LaunchInterest) -> None:
        existing_interest.email = normalized_email
        existing_interest.zip_or_state = zip_or_state
        existing_interest.vehicle_year_make_model = vehicle_year_make_model
        existing_interest.timing = timing
        existing_interest.source = source
        existing_interest.metadata_json = launch_interest_duplicate_metadata(
            existing_interest
        )
        existing_interest.updated_at = utc_now()

    if interest is None:
        interest = LaunchInterest(
            email=normalized_email,
            normalized_email=normalized_email,
            package_id=package_id,
            zip_or_state=zip_or_state,
            vehicle_year_make_model=vehicle_year_make_model,
            timing=timing,
            source=source,
            metadata_json={"form_version": "founding-access-v1"},
        )
        db.add(interest)
    else:
        apply_duplicate_update(interest)

    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        result = await db.execute(
            select(LaunchInterest).where(
                LaunchInterest.normalized_email == normalized_email,
                LaunchInterest.package_id == package_id,
            )
        )
        interest = result.scalar_one_or_none()
        if interest is None:
            logger.exception("Launch interest unique conflict could not be reconciled")
            raise HTTPException(
                status_code=409, detail="Launch interest could not be reconciled"
            )
        duplicate = True
        apply_duplicate_update(interest)
        await db.flush()

    try:
        await record_product_event(
            db,
            event_name="launch_interest_submitted",
            actor_type="public",
            entity_type="launch_interest",
            entity_id=interest.id,
            source=source,
            route=request.url.path,
            properties={
                "package_id": package_id,
                "location_kind": launch_interest_location_kind(zip_or_state),
                "vehicle_context_provided": vehicle_year_make_model is not None,
                "timing_provided": timing is not None,
                "duplicate": duplicate,
                "form_version": "founding-access-v1",
            },
        )
    except Exception:
        logger.exception("Launch interest analytics event write failed")

    await db.commit()
    await db.refresh(interest)

    return LaunchInterestOut(
        id=interest.id,
        package_id=interest.package_id,
        status="already_recorded" if duplicate else "recorded",
        duplicate=duplicate,
        recorded=True,
        message=LAUNCH_INTEREST_CONFIRMATION_MESSAGE,
        no_checkout_started=True,
        created_at=interest.created_at,
        updated_at=interest.updated_at,
    )


@app.post("/api/auth/register")
async def register_buyer(
    req: BuyerRegisterRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    if not password_signup_allowed():
        raise HTTPException(status_code=403, detail="Password signup is disabled")
    if req.sms_opt_in and not req.phone:
        raise HTTPException(status_code=400, detail="Phone is required for SMS opt-in")

    try:
        buyer = await create_buyer_account(
            db,
            email=req.email,
            legal_name=req.legal_name,
            password=req.password,
            home_state=req.home_state,
            phone=req.phone,
            sms_opt_in=bool(req.sms_opt_in),
            sms_opt_in_source_path=sanitize_source_path(req.sms_opt_in_source_path),
            sms_opt_in_ip=client_ip_from_request(request),
            sms_opt_in_user_agent=user_agent_from_request(request),
            subscription_tier=req.subscription_tier,
        )
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    await record_request_audit_event(
        db,
        request,
        event_type="buyer.registered",
        entity_type="buyer",
        entity_id=str(buyer.id),
        payload={
            "email": buyer.email,
            "home_state": buyer.home_state,
            "sms_opt_in": bool(buyer.sms_opt_in),
            "sms_opt_in_text_version": buyer.sms_opt_in_text_version,
        },
    )
    await record_product_event(
        db,
        event_name="buyer_account_created",
        actor_type="buyer",
        buyer_id=buyer.id,
        entity_type="buyer",
        entity_id=buyer.id,
        source="auth",
        route=request.url.path,
        properties={
            "home_state_present": bool(buyer.home_state),
            "sms_opt_in": bool(buyer.sms_opt_in),
            "subscription_tier": buyer.subscription_tier,
        },
    )
    await db.commit()
    await db.refresh(buyer)
    if subscriber_alerts_enabled():
        await notify_new_subscriber(buyer)
    return serialize_buyer(buyer)


@app.get("/api/auth/google/start")
async def google_oauth_start(request: Request) -> RedirectResponse:
    assert_auth_origin_allowed(request)
    try:
        state, cookie_value = create_google_oauth_state()
        authorization_url = await build_google_authorization_url(request, state)
    except OIDCConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    response = RedirectResponse(authorization_url, status_code=307)
    set_google_oauth_state_cookie(response, cookie_value)
    return response


def apple_auth_failure_reason(detail: str) -> str:
    normalized = detail.strip().lower()
    if "missing code or state" in normalized:
        return "missing_callback"
    if "state is invalid" in normalized:
        return "invalid_state"
    if "token exchange failed" in normalized:
        return "token_exchange"
    if "issuer" in normalized:
        return "invalid_issuer"
    if "audience" in normalized:
        return "invalid_audience"
    if "expired" in normalized or "expiration" in normalized:
        return "expired_token"
    if "nonce" in normalized:
        return "invalid_nonce"
    if "private relay" in normalized:
        return "private_relay"
    if "email is missing" in normalized:
        return "missing_email"
    if "email must be verified" in normalized:
        return "unverified_email"
    if "inactive buyer" in normalized or "active buyer" in normalized:
        return "inactive_buyer"
    if "conflicts" in normalized:
        return "identity_conflict"
    return "failed"


def apple_auth_failure_redirect(reason: str) -> RedirectResponse:
    response = RedirectResponse(
        f"{frontend_url()}/auth?error=invalid&provider=apple&reason={reason}",
        status_code=303,
    )
    clear_apple_oauth_state_cookie(response)
    return response


async def record_apple_auth_failure(
    db: AsyncSession, *, reason: str, detail: str
) -> None:
    safe_detail = detail.strip()[:240]
    logger.warning(
        "apple_auth_callback_failed reason=%s detail=%s", reason, safe_detail
    )
    try:
        await record_audit_event(
            db,
            actor_type="system",
            actor_id=None,
            event_type="auth.apple.callback.failure",
            entity_type="auth_provider",
            entity_id="apple",
            payload={"auth_provider": "apple", "reason": reason, "detail": safe_detail},
        )
        await db.commit()
    except Exception:
        await db.rollback()
        logger.warning("apple_auth_callback_failure_audit_failed", exc_info=True)


@app.get("/api/auth/apple/start")
async def apple_oauth_start(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    assert_auth_origin_allowed(request)
    try:
        state, cookie_value = create_apple_oauth_state()
        authorization_url = build_apple_authorization_url(state)
    except OIDCConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    await record_audit_event(
        db,
        actor_type="system",
        actor_id=None,
        event_type="auth.apple.start",
        entity_type="auth_provider",
        entity_id="apple",
        payload={
            "auth_provider": "apple",
            "scope": "name email",
            "response_mode": "form_post",
        },
    )
    await db.commit()

    response = RedirectResponse(authorization_url, status_code=307)
    set_apple_oauth_state_cookie(response, cookie_value)
    return response


@app.get("/api/auth/google/callback", name="google_oauth_callback")
async def google_oauth_callback(
    request: Request,
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    if error:
        raise HTTPException(status_code=401, detail=f"Google OAuth failed: {error}")
    if not code or not state:
        raise HTTPException(
            status_code=400, detail="Google OAuth callback is missing code or state"
        )

    stored_state = read_google_oauth_state(request.cookies.get(GOOGLE_OAUTH_COOKIE))
    if stored_state is None or not secrets.compare_digest(stored_state.state, state):
        raise HTTPException(status_code=401, detail="Google OAuth state is invalid")

    try:
        authenticated = await authenticate_google_callback(
            db,
            request,
            code=code,
            state=stored_state,
        )
    except OIDCConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except OIDCAuthenticationError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc

    buyer = authenticated.buyer
    identity = authenticated.identity
    if authenticated.created_buyer:
        await record_audit_event(
            db,
            actor_type="buyer",
            actor_id=str(buyer.id),
            event_type="auth.buyer.created",
            entity_type="buyer",
            entity_id=str(buyer.id),
            payload={
                "actor_name": buyer.legal_name,
                "actor_email": buyer.email,
                "auth_provider": identity.provider,
                "auth_identity_id": identity.id,
            },
        )
    elif authenticated.linked_existing_buyer:
        await record_audit_event(
            db,
            actor_type="buyer",
            actor_id=str(buyer.id),
            event_type="auth.identity.linked",
            entity_type="auth_identity",
            entity_id=str(identity.id),
            payload={
                "actor_name": buyer.legal_name,
                "actor_email": buyer.email,
                "auth_provider": identity.provider,
                "auth_identity_id": identity.id,
            },
        )
    await record_audit_event(
        db,
        actor_type="buyer",
        actor_id=str(buyer.id),
        event_type="auth.login",
        entity_type="buyer",
        entity_id=str(buyer.id),
        payload={
            "actor_name": buyer.legal_name,
            "actor_email": buyer.email,
            "auth_provider": identity.provider,
            "auth_identity_id": identity.id,
            "email_verified": bool(identity.email_verified),
            "created_buyer": authenticated.created_buyer,
        },
    )
    await db.commit()
    await db.refresh(buyer)

    redirect_path = frontend_redirect_path(authenticated.created_buyer)
    response = RedirectResponse(f"{frontend_url()}{redirect_path}", status_code=303)
    native_response = await native_login_response(request, buyer, db, provider="google")
    if native_response is not None:
        clear_google_oauth_state_cookie(native_response)
        return native_response
    clear_google_oauth_state_cookie(response)
    set_buyer_session_cookie(response, buyer)
    return response


@app.get("/api/auth/apple/callback")
async def apple_oauth_callback_get(
    error: str | None = Query(default=None),
) -> RedirectResponse:
    if error:
        response = RedirectResponse(
            f"{frontend_url()}/auth?error=invalid", status_code=303
        )
        clear_apple_oauth_state_cookie(response)
        return response
    raise HTTPException(
        status_code=405, detail="Apple Sign In uses POST form_post callbacks"
    )


@app.post("/api/auth/apple/callback", name="apple_oauth_callback")
async def apple_oauth_callback(
    request: Request,
    code: str | None = Form(default=None),
    state: str | None = Form(default=None),
    id_token: str | None = Form(default=None),
    user: str | None = Form(default=None),
    error: str | None = Form(default=None),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    if error:
        detail = f"Apple OAuth failed: {error}"
        await record_apple_auth_failure(db, reason="provider_error", detail=detail)
        return apple_auth_failure_redirect("provider_error")
    if not code or not state:
        detail = "Apple OAuth callback is missing code or state"
        reason = apple_auth_failure_reason(detail)
        await record_apple_auth_failure(db, reason=reason, detail=detail)
        return apple_auth_failure_redirect(reason)

    stored_state = read_apple_oauth_state(request.cookies.get(APPLE_OAUTH_COOKIE))
    if stored_state is None or not secrets.compare_digest(stored_state.state, state):
        detail = "Apple OAuth state is invalid"
        reason = apple_auth_failure_reason(detail)
        await record_apple_auth_failure(db, reason=reason, detail=detail)
        return apple_auth_failure_redirect(reason)

    try:
        authenticated = await authenticate_apple_callback(
            db,
            code=code,
            state=stored_state,
            posted_id_token=id_token,
            user_profile=parse_apple_user_profile(user),
        )
    except OIDCConfigurationError as exc:
        await db.rollback()
        await record_apple_auth_failure(db, reason="config", detail=str(exc))
        return apple_auth_failure_redirect("config")
    except OIDCAuthenticationError as exc:
        await db.rollback()
        reason = apple_auth_failure_reason(str(exc))
        await record_apple_auth_failure(db, reason=reason, detail=str(exc))
        return apple_auth_failure_redirect(reason)

    buyer = authenticated.buyer
    identity = authenticated.identity
    await record_audit_event(
        db,
        actor_type="buyer",
        actor_id=str(buyer.id),
        event_type="auth.apple.callback.success",
        entity_type="auth_identity",
        entity_id=str(identity.id),
        payload={
            "actor_name": buyer.legal_name,
            "actor_email": buyer.email,
            "auth_provider": identity.provider,
            "auth_identity_id": identity.id,
            "email_verified": bool(identity.email_verified),
            "created_buyer": authenticated.created_buyer,
        },
    )
    if authenticated.created_buyer:
        await record_audit_event(
            db,
            actor_type="buyer",
            actor_id=str(buyer.id),
            event_type="auth.buyer.created",
            entity_type="buyer",
            entity_id=str(buyer.id),
            payload={
                "actor_name": buyer.legal_name,
                "actor_email": buyer.email,
                "auth_provider": identity.provider,
                "auth_identity_id": identity.id,
            },
        )
    elif authenticated.linked_existing_buyer:
        await record_audit_event(
            db,
            actor_type="buyer",
            actor_id=str(buyer.id),
            event_type="auth.identity.linked",
            entity_type="auth_identity",
            entity_id=str(identity.id),
            payload={
                "actor_name": buyer.legal_name,
                "actor_email": buyer.email,
                "auth_provider": identity.provider,
                "auth_identity_id": identity.id,
            },
        )
    await record_audit_event(
        db,
        actor_type="buyer",
        actor_id=str(buyer.id),
        event_type="auth.login",
        entity_type="buyer",
        entity_id=str(buyer.id),
        payload={
            "actor_name": buyer.legal_name,
            "actor_email": buyer.email,
            "auth_provider": identity.provider,
            "auth_identity_id": identity.id,
            "email_verified": bool(identity.email_verified),
            "created_buyer": authenticated.created_buyer,
        },
    )
    await db.commit()
    await db.refresh(buyer)

    redirect_path = frontend_redirect_path(authenticated.created_buyer)
    response = RedirectResponse(f"{frontend_url()}{redirect_path}", status_code=303)
    clear_apple_oauth_state_cookie(response)
    native_response = await native_login_response(request, buyer, db, provider="apple")
    if native_response is not None:
        clear_apple_oauth_state_cookie(native_response)
        return native_response
    set_buyer_session_cookie(response, buyer)
    return response


@app.post("/api/auth/login")
async def login_buyer(
    req: BuyerLoginRequest,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    if not password_auth_allowed():
        raise HTTPException(
            status_code=403, detail="Password authentication is disabled"
        )
    buyer = await authenticate_buyer(db, req.email, req.password)
    if buyer is None:
        raise HTTPException(status_code=401, detail="Invalid credentials")

    await record_audit_event(
        db,
        actor_type="buyer",
        actor_id=str(buyer.id),
        event_type="buyer.login",
        entity_type="buyer",
        entity_id=str(buyer.id),
        payload={"actor_name": buyer.legal_name, "actor_email": buyer.email},
    )
    await db.commit()
    set_buyer_session_cookie(response, buyer)
    return serialize_buyer(buyer)


@app.post("/api/auth/logout")
async def logout_buyer(
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    buyer = await current_buyer(request, db)
    if buyer is not None:
        buyer.session_version = int(buyer.session_version or 1) + 1
        await record_audit_event(
            db,
            actor_type="buyer",
            actor_id=str(buyer.id),
            event_type="auth.logout",
            entity_type="buyer",
            entity_id=str(buyer.id),
            payload={"actor_name": buyer.legal_name, "actor_email": buyer.email},
        )
        await db.commit()
    clear_buyer_session_cookie(response)
    return {"status": "signed_out", "buyer_id": buyer.id if buyer is not None else None}


@app.post("/api/auth/reset-password")
async def request_buyer_password_reset(
    req: BuyerPasswordResetRequest,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    if not password_auth_allowed():
        raise HTTPException(
            status_code=403, detail="Password authentication is disabled"
        )

    normalized_email = normalize_buyer_email(req.email)
    buyer = (
        await db.execute(select(Buyer).where(Buyer.email == normalized_email))
    ).scalar_one_or_none()
    if buyer is not None and buyer.active and buyer.password_hash:
        token = create_password_reset_token(buyer)
        delivered = await send_password_reset_email(buyer, token)
        await record_audit_event(
            db,
            actor_type="buyer",
            actor_id=str(buyer.id),
            event_type="auth.password_reset.requested",
            entity_type="buyer",
            entity_id=str(buyer.id),
            payload={
                "actor_email": buyer.email,
                "email_delivered": delivered,
            },
        )
        await db.commit()
    return {"status": "ok"}


@app.post("/api/auth/reset-password/confirm")
async def confirm_buyer_password_reset(
    req: BuyerPasswordResetConfirmRequest,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    if not password_auth_allowed():
        raise HTTPException(
            status_code=403, detail="Password authentication is disabled"
        )

    payload = read_password_reset_token(req.token)
    buyer = None
    if payload is not None:
        buyer = await db.get(Buyer, int(payload["id"]))
    if (
        buyer is None
        or not buyer.active
        or not buyer.password_hash
        or not password_reset_token_matches_buyer(payload, buyer)
    ):
        raise HTTPException(
            status_code=400,
            detail="This reset link is invalid or has expired. Request a new one.",
        )

    buyer.password_hash = hash_operator_password(req.password)
    buyer.session_version = int(buyer.session_version or 1) + 1
    await record_audit_event(
        db,
        actor_type="buyer",
        actor_id=str(buyer.id),
        event_type="auth.password_reset.completed",
        entity_type="buyer",
        entity_id=str(buyer.id),
        payload={"actor_email": buyer.email},
    )
    await db.commit()
    await db.refresh(buyer)
    set_buyer_session_cookie(response, buyer)
    return serialize_buyer(buyer)


@app.post("/api/auth/oidc/authorize-url")
async def create_oidc_authorization_url(req: OidcAuthorizeRequest) -> dict[str, str]:
    try:
        authorization_url = await build_authorization_url(
            redirect_uri=req.redirect_uri,
            code_challenge=req.code_challenge,
            state=req.state,
            nonce=req.nonce,
            scope=req.scope,
        )
    except OIDCConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    return {"authorization_url": authorization_url}


@app.post("/api/auth/oidc/callback")
async def oidc_authorization_code_callback(
    req: OidcAuthorizationCodeRequest,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    try:
        authenticated = await authenticate_oidc_authorization_code(
            db,
            code=req.code,
            redirect_uri=req.redirect_uri,
            code_verifier=req.code_verifier,
            nonce=req.nonce,
        )
    except OIDCConfigurationError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except OIDCAuthenticationError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc

    buyer = authenticated.buyer
    identity = authenticated.identity
    await record_audit_event(
        db,
        actor_type="buyer",
        actor_id=str(buyer.id),
        event_type="buyer.oidc_login",
        entity_type="buyer",
        entity_id=str(buyer.id),
        payload={
            "actor_name": buyer.legal_name,
            "actor_email": buyer.email,
            "auth_identity_id": identity.id,
            "auth_provider": identity.provider,
            "issuer": identity.issuer,
        },
    )
    await db.commit()
    await db.refresh(buyer)
    payload = serialize_buyer(buyer)
    payload["auth_provider"] = identity.provider
    payload["auth_identity_id"] = identity.id
    return payload


@app.get("/api/auth/me")
async def get_buyer_me(
    request: Request, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    buyer = await require_buyer(request, db)
    return serialize_buyer(buyer)


@app.get("/api/account/export")
async def export_buyer_account(
    request: Request, db: AsyncSession = Depends(get_db)
) -> JSONResponse:
    buyer = await require_buyer(request, db)
    from services.privacy.account_lifecycle import export_buyer_account_data

    export = await export_buyer_account_data(db, int(buyer.id))
    return JSONResponse(
        export,
        headers={
            "content-disposition": f'attachment; filename="otdzen-account-{buyer.id}-export.json"'
        },
    )


@app.delete("/api/account")
async def delete_buyer_account(
    request: Request, db: AsyncSession = Depends(get_db)
) -> JSONResponse:
    buyer = await require_buyer(request, db)
    body: dict[str, Any] = {}
    try:
        parsed = await request.json()
        if isinstance(parsed, dict):
            body = parsed
    except json.JSONDecodeError:
        body = {}
    if str(body.get("confirm", "")).strip().upper() != "DELETE":
        raise HTTPException(
            status_code=400,
            detail="Account deletion requires confirm='DELETE' in the request body.",
        )
    # Re-authenticate: password accounts must prove the current password so a
    # hijacked session cookie cannot destroy the account.
    if buyer.password_hash:
        supplied_password = str(body.get("password", ""))
        if not supplied_password or not verify_operator_password_hash(
            supplied_password, buyer.password_hash
        ):
            raise HTTPException(
                status_code=403,
                detail="Account deletion requires your current password.",
            )
    # Refuse deletion while money or a pilot engagement is still in motion;
    # those flows must resolve or be cancelled first so refunds and records
    # stay consistent.
    active_engagement = (
        await db.execute(
            select(PilotEngagement.id)
            .where(
                PilotEngagement.buyer_id == buyer.id,
                PilotEngagement.cancelled_at.is_(None),
                PilotEngagement.completed_at.is_(None),
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    if active_engagement is not None:
        raise HTTPException(
            status_code=409,
            detail="An active pilot engagement must be cancelled before the account can be deleted.",
        )
    pending_money = (
        await db.execute(
            select(Purchase.id)
            .where(
                Purchase.buyer_id == buyer.id,
                Purchase.status.in_(["pending", "checkout_open", "processing"]),
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    if pending_money is not None:
        raise HTTPException(
            status_code=409,
            detail="A pending purchase must resolve before the account can be deleted.",
        )
    from services.privacy.account_lifecycle import delete_buyer_account_data

    counts = await delete_buyer_account_data(db, int(buyer.id))
    await db.commit()
    response = JSONResponse({"deleted": True, "tables": counts})
    clear_buyer_session_cookie(response)
    return response


@app.get("/api/buyers")
async def list_buyers(
    request: Request,
    limit: int = Query(12, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    require_operator(request)
    visible_buyers: list[Buyer] = []
    offset = 0
    batch_size = max(limit * 3, 24)
    while len(visible_buyers) < limit:
        result = await db.execute(
            select(Buyer)
            .order_by(Buyer.created_at.desc(), Buyer.id.desc())
            .offset(offset)
            .limit(batch_size)
        )
        batch = result.scalars().all()
        if not batch:
            break
        visible_buyers.extend(
            buyer for buyer in batch if not is_internal_buyer_record(buyer)
        )
        offset += len(batch)
    return [
        await serialize_buyer_profile(db, buyer) for buyer in visible_buyers[:limit]
    ]


@app.get("/api/dashboard/stats")
async def get_dashboard_stats(
    request: Request, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    buyer = await current_buyer(request, db)
    operator_session = buyer is None and has_operator_session(request)
    if buyer is None and not operator_session:
        raise HTTPException(status_code=401, detail="Buyer authentication required")
    approvals_query = select(func.count(ApprovalGate.id)).where(
        ApprovalGate.status == GateStatus.PENDING
    )
    active_request_query = select(VehicleRequest).where(
        VehicleRequest.status.notin_([RequestStatus.COMPLETED, RequestStatus.ABANDONED])
    )
    if buyer is not None:
        active_request_query = active_request_query.where(
            VehicleRequest.buyer_id == buyer.id
        )
        approvals_query = approvals_query.where(ApprovalGate.buyer_id == buyer.id)
    active_request_query = active_request_query.order_by(
        VehicleRequest.updated_at.desc(), VehicleRequest.id.desc()
    )

    active_request_result = await db.execute(active_request_query)
    active_requests_list = active_request_result.scalars().all()
    if operator_session:
        buyers_by_id = await load_buyers_by_id(
            db,
            [
                vehicle_request.buyer_id
                for vehicle_request in active_requests_list
                if vehicle_request.buyer_id
            ],
        )
        filtered_requests: list[VehicleRequest] = []
        for vehicle_request in active_requests_list:
            buyer_record = (
                buyers_by_id.get(vehicle_request.buyer_id)
                if vehicle_request.buyer_id
                else None
            )
            if is_internal_buyer_record(buyer_record):
                continue
            filtered_requests.append(vehicle_request)
        active_requests_list = filtered_requests

    active_requests = len(active_requests_list)
    if operator_session:
        pending_gate_result = await db.execute(
            select(ApprovalGate)
            .where(ApprovalGate.status == GateStatus.PENDING)
            .order_by(ApprovalGate.created_at.desc(), ApprovalGate.id.desc())
        )
        pending_approvals = len(
            await filter_visible_operator_approval_gates(
                db, pending_gate_result.scalars().all()
            )
        )
    else:
        pending_approvals = int((await db.execute(approvals_query)).scalar_one() or 0)
    if active_requests_list:
        active_request_ids = [
            vehicle_request.id for vehicle_request in active_requests_list
        ]
        quote_count_query = select(func.count(Quote.id)).where(
            Quote.conversation_id.in_(
                select(Conversation.id).where(
                    Conversation.vehicle_request_id.in_(active_request_ids)
                )
            )
        )
        quotes_received = int((await db.execute(quote_count_query)).scalar_one() or 0)
    else:
        quotes_received = 0

    latest_audit_query = (
        select(AuditEvent)
        .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
        .limit(1)
    )
    if buyer is not None:
        latest_audit_query = latest_audit_query.where(
            (AuditEvent.actor_id == str(buyer.id))
            | (AuditEvent.entity_id == str(buyer.id))
        )
    latest_audit = (await db.execute(latest_audit_query)).scalar_one_or_none()
    last_activity = (
        latest_audit.created_at.isoformat()
        if latest_audit and latest_audit.created_at
        else "No activity yet"
    )

    return {
        "active_requests": active_requests,
        "pending_approvals": pending_approvals,
        "quotes_received": quotes_received,
        "last_activity": last_activity,
    }


@app.get("/api/vehicle-requests")
async def list_vehicle_requests(
    request: Request,
    include_inactive: bool = Query(False),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    buyer = await current_buyer(request, db)
    operator_session = buyer is None and has_operator_session(request)
    if buyer is None and not operator_session:
        raise HTTPException(status_code=401, detail="Buyer authentication required")
    request_query = select(VehicleRequest).order_by(
        VehicleRequest.created_at.desc().nullslast(), VehicleRequest.id.desc()
    )
    if buyer is not None:
        request_query = request_query.where(VehicleRequest.buyer_id == buyer.id)
    if not include_inactive:
        request_query = request_query.where(
            VehicleRequest.status.notin_(
                [RequestStatus.COMPLETED, RequestStatus.ABANDONED]
            )
        )
    result = await db.execute(request_query)
    requests = result.scalars().all()
    buyers_by_id = await load_buyers_by_id(
        db,
        [
            vehicle_request.buyer_id
            for vehicle_request in requests
            if vehicle_request.buyer_id
        ],
    )
    if operator_session:
        requests = [
            vehicle_request
            for vehicle_request in requests
            if not is_internal_buyer_record(
                buyers_by_id.get(vehicle_request.buyer_id)
                if vehicle_request.buyer_id
                else None
            )
        ]
    return [
        await serialize_vehicle_request_summary(
            db,
            vehicle_request,
            buyer=buyers_by_id.get(vehicle_request.buyer_id)
            if vehicle_request.buyer_id
            else None,
            buyer_loaded=True,
        )
        for vehicle_request in requests
    ]


async def serialize_created_vehicle_request_response(
    db: AsyncSession, vehicle_request: VehicleRequest
) -> dict[str, Any]:
    try:
        payload = await serialize_vehicle_request_summary(db, vehicle_request)
    except Exception:
        logger.exception(
            "Failed to enrich created vehicle request %s response", vehicle_request.id
        )
        payload = serialize_model(vehicle_request)
        payload["status_note"] = "Request created. Dealer sourcing is queued."
        payload["purchase_state"] = vehicle_request.purchase_state
        payload["coverage"] = None

    payload["dealers_contacted"] = 0
    payload["auto_sent_threads"] = 0
    return payload


def public_audit_conversion_properties(
    audit: PublicQuoteAuditOut | None,
    *,
    failure_reason: str | None = None,
    duplicate_import: bool = False,
    quote_imported: bool | None = None,
) -> dict[str, Any]:
    properties: dict[str, Any] = {"duplicate_import": duplicate_import}
    if failure_reason is not None:
        properties["failure_reason"] = failure_reason
    if quote_imported is not None:
        properties["quote_imported"] = quote_imported
    if audit is None:
        return properties

    properties.update(
        {
            "vehicle_hint_present": bool(audit.vehicle_hint),
            "dealer_name_present": bool(audit.dealer_name),
            "quoted_otd_present": audit.quoted_otd is not None,
            "clean_otd_present": audit.clean_otd is not None,
            "suspicious_flag_count": len(audit.suspicious_flags),
            "missing_line_count": len(audit.missing_lines),
            "confidence_tier": audit.confidence.tier,
            "needs_clarification": audit.clarification is not None,
            "has_workspace_seed": audit.workspace_seed is not None,
        }
    )
    return properties


async def import_public_audit_quote_context(
    db: AsyncSession,
    *,
    buyer: Buyer,
    vehicle_request: VehicleRequest,
    audit: PublicQuoteAuditOut,
) -> Quote | None:
    parsed = audit.parsed_quote
    if parsed.out_the_door_total <= 0:
        return None

    artifact_result = await db.execute(
        select(Artifact)
        .where(
            Artifact.vehicle_request_id == vehicle_request.id,
            Artifact.uploaded_by_email == "public_audit",
        )
        .order_by(Artifact.created_at.asc(), Artifact.id.asc())
        .limit(1)
    )
    artifact = artifact_result.scalar_one_or_none()
    conversation, _dealer = await create_upload_quote_conversation(
        db,
        buyer=buyer,
        vehicle_request=vehicle_request,
    )
    if artifact is not None:
        artifact.conversation_id = conversation.id
        artifact.status = "parsed"

    quote = await persist_quote_parse(
        db,
        conversation=conversation,
        parsed=parsed,
        source_artifact_id=artifact.id if artifact else None,
    )
    quote.source_type = "public_audit"
    quote.needs_clarification = bool(audit.clarification or parsed.is_ambiguous)
    quote.status = (
        QuoteStatus.NEEDS_CLARIFICATION
        if quote.needs_clarification
        else QuoteStatus.PARSED
    )
    quote.clarification_reason = (
        audit.clarification.question
        if audit.clarification
        else quote.clarification_reason
    )
    raw_output = dict(quote.raw_parser_output or {})
    raw_output["public_audit_import"] = {
        "audit_session_present": audit.audit_session_id is not None,
        "confidence_tier": audit.confidence.tier,
        "suspicious_flag_count": len(audit.suspicious_flags),
        "missing_line_count": len(audit.missing_lines),
        "needs_clarification": audit.clarification is not None,
    }
    quote.raw_parser_output = raw_output
    vehicle_request.status = RequestStatus.QUOTE_PARSED

    await record_product_event(
        db,
        event_name="quote_parsed",
        actor_type="parser",
        buyer_id=buyer.id,
        anonymous_id=audit.audit_session_id,
        vehicle_request_id=vehicle_request.id,
        entity_type="quote",
        entity_id=quote.id,
        source="public_quote_audit_import",
        properties={
            "conversation_id": conversation.id,
            "source_artifact_present": artifact is not None,
            "out_the_door_total": quote.out_the_door_total,
            "clean_out_the_door_total": quote.clean_out_the_door_total,
            "parse_confidence": quote.parse_confidence,
            "needs_clarification": quote.needs_clarification,
            "fee_line_count": len(parsed.fees),
        },
    )
    return quote


@app.post("/api/vehicle-requests")
async def create_vehicle_request(
    req: VehicleRequestCreate,
    request: Request,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    buyer_record = await require_buyer(request, db)

    existing_public_audit = None
    if req.public_audit_session_id:
        existing_public_audit = await load_public_audit_snapshot(
            db,
            session_id=req.public_audit_session_id,
        )
        if existing_public_audit is None:
            await record_product_event(
                db,
                event_name="public_quote_audit_conversion_failed",
                actor_type="buyer",
                buyer_id=buyer_record.id,
                anonymous_id=req.public_audit_session_id,
                entity_type="public_audit_session",
                entity_id=req.public_audit_session_id,
                source="buyer_workspace",
                route=request.url.path,
                properties=public_audit_conversion_properties(
                    None, failure_reason="session_not_found"
                ),
            )
            await db.commit()
            raise HTTPException(
                status_code=400, detail="Public audit session could not be imported"
            )

        imported_request = await find_public_audit_imported_request(
            db,
            session_id=req.public_audit_session_id,
        )
        if imported_request is not None:
            if imported_request.buyer_id != buyer_record.id:
                await record_product_event(
                    db,
                    event_name="public_quote_audit_conversion_failed",
                    actor_type="buyer",
                    buyer_id=buyer_record.id,
                    anonymous_id=req.public_audit_session_id,
                    entity_type="public_audit_session",
                    entity_id=req.public_audit_session_id,
                    source="buyer_workspace",
                    route=request.url.path,
                    properties=public_audit_conversion_properties(
                        existing_public_audit,
                        failure_reason="already_claimed",
                    ),
                )
                await db.commit()
                raise HTTPException(
                    status_code=409,
                    detail="Public audit session has already been imported",
                )

            await record_product_event(
                db,
                event_name="public_quote_audit_conversion_started",
                actor_type="buyer",
                buyer_id=buyer_record.id,
                anonymous_id=req.public_audit_session_id,
                vehicle_request_id=imported_request.id,
                entity_type="public_audit_session",
                entity_id=req.public_audit_session_id,
                source="buyer_workspace",
                route=request.url.path,
                properties=public_audit_conversion_properties(
                    existing_public_audit, duplicate_import=True
                ),
            )
            await record_product_event(
                db,
                event_name="public_quote_audit_converted_to_request",
                actor_type="buyer",
                buyer_id=buyer_record.id,
                anonymous_id=req.public_audit_session_id,
                vehicle_request_id=imported_request.id,
                entity_type="vehicle_request",
                entity_id=imported_request.id,
                source="buyer_workspace",
                route=request.url.path,
                properties=public_audit_conversion_properties(
                    existing_public_audit,
                    duplicate_import=True,
                    quote_imported=True,
                ),
            )
            await db.commit()
            return await serialize_created_vehicle_request_response(
                db, imported_request
            )

    if existing_public_audit is None:
        await require_package_entitlement(
            db,
            buyer_id=buyer_record.id,
            capability=CAPABILITY_VEHICLE_WORKSPACE,
        )

    membership_plan = get_buyer_membership_plan(buyer_record)
    active_request_count = await count_active_requests_for_buyer(db, buyer_record.id)
    if active_request_count >= membership_plan.max_active_requests:
        raise HTTPException(
            status_code=403,
            detail=(
                f"{membership_plan.label} plan supports up to {membership_plan.max_active_requests} active "
                "Deal Rescue request(s). Upgrade to widen automated dealer competition."
            ),
        )

    purchase_state = normalize_us_state_code(
        req.purchase_state
    ) or normalize_us_state_code(buyer_record.home_state)
    registration_state = (
        normalize_us_state_code(req.registration_state) or purchase_state
    )
    search_city = normalize_market_city(req.search_city)
    if purchase_state is None:
        raise HTTPException(
            status_code=400,
            detail="Purchase state is required to source nearby dealers",
        )

    if not await vehicle_catalog_service.is_supported_model(
        make=req.make,
        model=req.model,
        year=req.year_range,
    ):
        raise HTTPException(
            status_code=400,
            detail="Selected model is not a current supported offering for this make and model year",
        )

    if req.public_audit_session_id:
        await record_product_event(
            db,
            event_name="public_quote_audit_conversion_started",
            actor_type="buyer",
            buyer_id=buyer_record.id,
            anonymous_id=req.public_audit_session_id,
            entity_type="public_audit_session",
            entity_id=req.public_audit_session_id,
            source="buyer_workspace",
            route=request.url.path,
            properties=public_audit_conversion_properties(existing_public_audit),
        )

    buyer_sms_phone = normalize_sms_phone(req.buyer_sms_phone)
    if req.sms_opt_in and not buyer_sms_phone:
        raise HTTPException(
            status_code=400, detail="Mobile phone is required for SMS opt-in"
        )
    if buyer_sms_phone and not buyer_record.phone:
        buyer_record.phone = buyer_sms_phone

    sms_opt_in = bool(req.sms_opt_in)
    sms_opt_in_timestamp = utc_now() if sms_opt_in else None

    # 3-field intake: year/make/model are the only required inputs. Pricing
    # targets and remaining fields default from the guidance service and stay
    # provisional until the buyer overrides them.
    resolved_trim = (req.trim or "").strip() or "Base"
    finance_mode = req.finance_mode or FinanceMode.CASH
    radius_miles = req.radius_miles or 100
    msrp_cap = req.msrp_cap
    target_otd = req.target_otd
    buyer_defined_pricing = msrp_cap is not None and target_otd is not None
    if not buyer_defined_pricing:
        # The guidance call is a paid web-search model call — bound it so a
        # slow provider can't hold request creation open.
        try:
            guidance = await asyncio.wait_for(
                intake_pricing_guidance_service.get_guidance(
                    purchase_state=purchase_state,
                    year=req.year_range,
                    make=req.make,
                    model=req.model,
                    trim=resolved_trim,
                    radius_miles=radius_miles,
                    finance_mode=finance_mode,
                ),
                timeout=float(
                    os.getenv("OTDZEN_INTAKE_GUIDANCE_TIMEOUT_SECONDS", "8") or 8
                ),
            )
        except Exception:  # guidance is best-effort; a slow provider must not block intake
            guidance = VehiclePricingGuidanceOut(source="manual_only")
        if msrp_cap is None:
            msrp_cap = guidance.suggested_msrp_cap
        if target_otd is None:
            target_otd = guidance.suggested_target_otd
        if resolved_trim == "Base" and guidance.resolved_trim:
            resolved_trim = guidance.resolved_trim

    db_request = VehicleRequest(
        **req.model_dump(
            exclude={
                "buyer_id",
                "public_audit_session_id",
                "purchase_state",
                "search_city",
                "registration_state",
                "pricing_mode",
                "target_mode",
                "pricing_confidence",
                "buyer_sms_phone",
                "sms_opt_in",
                "sms_opt_in_text_version",
                "sms_opt_in_source_path",
                "trim",
                "msrp_cap",
                "target_otd",
                "walk_away_otd",
                "finance_mode",
                "radius_miles",
            }
        ),
        trim=resolved_trim,
        msrp_cap=msrp_cap,
        target_otd=target_otd,
        walk_away_otd=req.walk_away_otd,
        finance_mode=finance_mode,
        radius_miles=radius_miles,
        buyer_id=buyer_record.id,
        purchase_state=purchase_state,
        registration_state=registration_state,
        pricing_mode=req.pricing_mode
        or ("buyer_defined" if buyer_defined_pricing else "provisional"),
        target_mode=req.target_mode
        or ("buyer_defined" if buyer_defined_pricing else "provisional"),
        pricing_confidence=req.pricing_confidence or "low",
        search_city=search_city,
        buyer_sms_phone=buyer_sms_phone,
        sms_opt_in=sms_opt_in,
        sms_opt_in_text_version=SMS_OPT_IN_TEXT_VERSION if sms_opt_in else None,
        sms_opt_in_text=SMS_OPT_IN_TEXT if sms_opt_in else None,
        sms_opt_in_timestamp=sms_opt_in_timestamp,
        sms_opt_in_source_path=sanitize_source_path(req.sms_opt_in_source_path)
        if sms_opt_in
        else None,
        sms_opt_in_ip=client_ip_from_request(request) if sms_opt_in else None,
        sms_opt_in_user_agent=user_agent_from_request(request) if sms_opt_in else None,
        status=RequestStatus.SOURCING,
    )
    db.add(db_request)
    await db.flush()
    if existing_public_audit is None:
        await consume_package_entitlement(
            db,
            buyer_id=buyer_record.id,
            capability=CAPABILITY_VEHICLE_WORKSPACE,
            idempotency_key=f"vehicle_workspace:vehicle_request:{db_request.id}",
            vehicle_request_id=db_request.id,
            resource_type="vehicle_request",
            resource_id=str(db_request.id),
        )

    imported_public_audit = None
    imported_public_quote = None
    if req.public_audit_session_id:
        imported_public_audit = await attach_public_audit_to_request(
            db,
            session_id=req.public_audit_session_id,
            vehicle_request=db_request,
        )
        if imported_public_audit is None:
            imported_public_audit = existing_public_audit
        if imported_public_audit is not None:
            imported_public_quote = await import_public_audit_quote_context(
                db,
                buyer=buyer_record,
                vehicle_request=db_request,
                audit=imported_public_audit,
            )
        await record_audit_event(
            db,
            actor_type="buyer",
            actor_id=str(buyer_record.id),
            event_type="public_audit.imported_to_workspace",
            entity_type="public_audit_session",
            entity_id=req.public_audit_session_id,
            payload={
                "vehicle_request_id": db_request.id,
                "buyer_id": buyer_record.id,
                "quote_id": imported_public_quote.id if imported_public_quote else None,
            },
        )
        await record_product_event(
            db,
            event_name="public_quote_audit_converted_to_request",
            actor_type="buyer",
            buyer_id=buyer_record.id,
            anonymous_id=req.public_audit_session_id,
            vehicle_request_id=db_request.id,
            entity_type="vehicle_request",
            entity_id=db_request.id,
            source="buyer_workspace",
            route=request.url.path,
            properties=public_audit_conversion_properties(
                imported_public_audit,
                quote_imported=imported_public_quote is not None,
            ),
        )

    await record_request_audit_event(
        db,
        request,
        event_type="vehicle_request.created",
        entity_type="vehicle_request",
        entity_id=str(db_request.id),
        payload={
            "buyer_id": db_request.buyer_id,
            "purchase_state": db_request.purchase_state,
            "search_city": db_request.search_city,
            "make": db_request.make,
            "model": db_request.model,
            "trim": db_request.trim,
            "target_otd": db_request.target_otd,
            "public_audit_session_id": req.public_audit_session_id,
            "public_audit_imported": imported_public_audit is not None,
            "buyer_sms_phone_present": bool(db_request.buyer_sms_phone),
            "sms_opt_in": bool(db_request.sms_opt_in),
            "sms_opt_in_text_version": db_request.sms_opt_in_text_version,
            "sms_opt_in_source_path": db_request.sms_opt_in_source_path,
        },
    )
    await record_request_audit_event(
        db,
        request,
        event_type="vehicle_request_created",
        entity_type="vehicle_request",
        entity_id=str(db_request.id),
        payload={
            "buyer_id": db_request.buyer_id,
            "make": db_request.make,
            "model": db_request.model,
            "finance_mode": db_request.finance_mode.value
            if hasattr(db_request.finance_mode, "value")
            else str(db_request.finance_mode),
        },
    )
    await record_product_event(
        db,
        event_name="vehicle_request_created",
        actor_type="buyer",
        buyer_id=buyer_record.id,
        vehicle_request_id=db_request.id,
        entity_type="vehicle_request",
        entity_id=db_request.id,
        source="buyer_workspace",
        route=request.url.path,
        properties={
            "purchase_state": db_request.purchase_state,
            "make": db_request.make,
            "model": db_request.model,
            "finance_mode": enum_value(db_request.finance_mode),
            "public_audit_imported": imported_public_audit is not None,
            "sms_opt_in": bool(db_request.sms_opt_in),
            "pricing_mode": db_request.pricing_mode,
        },
    )
    await record_request_audit_event(
        db,
        request,
        event_type="vehicle_request.sourcing_queued",
        entity_type="vehicle_request",
        entity_id=str(db_request.id),
        payload={"buyer_id": db_request.buyer_id},
    )
    await db.commit()
    await db.refresh(db_request)

    background_session_factory = (
        async_sessionmaker(bind=db.bind, expire_on_commit=False)
        if db.bind is not None
        else None
    )
    background_tasks.add_task(
        source_created_vehicle_request_background,
        db_request.id,
        background_session_factory,
    )

    return await serialize_created_vehicle_request_response(db, db_request)


@app.get("/api/vehicle-requests/{request_id}")
async def get_vehicle_request(
    request_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    vehicle_request = await ensure_request_access(db, request, request_id)
    return await serialize_vehicle_request_summary(db, vehicle_request)


def automation_runtime_config() -> ChannelRuntimeConfig:
    email_configured = email_adapter.is_configured()
    return ChannelRuntimeConfig(
        email_provider=email_adapter.provider,
        email_configured=email_configured,
        email_enabled=bool(
            email_configured
            or email_adapter.parse_enabled
            or email_adapter.imap_enabled
        ),
        webform_configured=True,
        webform_enabled=True,
        sms_configured=twilio_outbound_configured(),
        sms_enabled=twilio_outbound_configured(),
        voice_configured=twilio_voice_outbound_configured(),
        voice_enabled=twilio_voice_enabled(),
        contact_discovery_configured=True,
        contact_discovery_enabled=not contact_discovery_kill_switch_enabled(),
        live_chat_enabled=contact_discovery_chat_fallback_enabled()
        or contact_discovery_rep_chat_enabled(),
    )


@app.get(
    "/api/vehicle-requests/{request_id}/automation-health",
    response_model=AutomationHealthOut,
)
async def get_request_automation_health(
    request_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutomationHealthOut:
    vehicle_request = await ensure_request_access(db, request, request_id)
    return await build_automation_health(
        db,
        vehicle_request=vehicle_request,
        config=automation_runtime_config(),
    )


async def _autopilot_activation_requested(
    db: AsyncSession,
    *,
    request_id: int,
) -> bool:
    activation_result = await db.execute(
        select(AutopilotActivationRequest.id)
        .where(
            AutopilotActivationRequest.vehicle_request_id == request_id,
            AutopilotActivationRequest.status != "cancelled",
        )
        .limit(1)
    )
    if activation_result.scalar_one_or_none() is not None:
        return True
    result = await db.execute(
        select(AuditEvent.id)
        .where(
            AuditEvent.entity_type == "vehicle_request",
            AuditEvent.entity_id == str(request_id),
            AuditEvent.event_type == "autopilot.activation_requested",
        )
        .limit(1)
    )
    return result.scalar_one_or_none() is not None


async def get_autopilot_activation_for_request(
    db: AsyncSession,
    *,
    vehicle_request_id: int,
) -> AutopilotActivationRequest | None:
    result = await db.execute(
        select(AutopilotActivationRequest)
        .where(AutopilotActivationRequest.vehicle_request_id == vehicle_request_id)
        .order_by(
            AutopilotActivationRequest.created_at.desc(),
            AutopilotActivationRequest.id.desc(),
        )
        .limit(1)
    )
    return result.scalar_one_or_none()


async def build_identity_gate_for_buyer_request(
    db: AsyncSession,
    *,
    buyer_id: int,
    vehicle_request_id: int,
    activation: AutopilotActivationRequest | None = None,
) -> dict[str, Any]:
    identity_record = await get_identity_verification(
        db, buyer_id=buyer_id, vehicle_request_id=vehicle_request_id
    )
    consent = await get_sms_consent(
        db, buyer_id=buyer_id, vehicle_request_id=vehicle_request_id
    )
    if activation is None:
        activation = await get_autopilot_activation_for_identity_gate(
            db,
            buyer_id=buyer_id,
            vehicle_request_id=vehicle_request_id,
        )
    return identity_gate_summary(
        identity_record, consent=consent, activation=activation
    )


async def resolve_latest_identity_vehicle_request_for_buyer(
    db: AsyncSession,
    *,
    buyer: Buyer,
) -> tuple[VehicleRequest, AutopilotActivationRequest | None]:
    identity_result = await db.execute(
        select(BuyerIdentityVerification)
        .where(BuyerIdentityVerification.buyer_id == buyer.id)
        .order_by(
            BuyerIdentityVerification.updated_at.desc().nullslast(),
            BuyerIdentityVerification.created_at.desc().nullslast(),
            BuyerIdentityVerification.id.desc(),
        )
        .limit(5)
    )
    for identity_record in identity_result.scalars().all():
        vehicle_request = await db.get(
            VehicleRequest, identity_record.vehicle_request_id
        )
        if vehicle_request is not None and vehicle_request.buyer_id == buyer.id:
            activation = await get_autopilot_activation_for_identity_gate(
                db,
                buyer_id=buyer.id,
                vehicle_request_id=vehicle_request.id,
            )
            return vehicle_request, activation

    activation_result = await db.execute(
        select(AutopilotActivationRequest)
        .where(AutopilotActivationRequest.buyer_id == buyer.id)
        .order_by(
            AutopilotActivationRequest.requested_at.desc().nullslast(),
            AutopilotActivationRequest.created_at.desc().nullslast(),
            AutopilotActivationRequest.id.desc(),
        )
        .limit(5)
    )
    for activation in activation_result.scalars().all():
        vehicle_request = await db.get(VehicleRequest, activation.vehicle_request_id)
        if vehicle_request is not None and vehicle_request.buyer_id == buyer.id:
            return vehicle_request, activation

    raise HTTPException(status_code=404, detail="No Autopilot Identity request found.")


def serialize_autopilot_activation_summary(
    activation: AutopilotActivationRequest | None,
    *,
    payment_gate: dict[str, Any] | None = None,
    identity_gate: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    if activation is None:
        return None
    return {
        "id": activation.id,
        "vehicle_request_id": activation.vehicle_request_id,
        "buyer_id": activation.buyer_id,
        "status": activation.status,
        "requested_at": activation.requested_at,
        "blocked_reason": activation.blocked_reason,
        "kickoff_plan_prepared": bool(activation.kickoff_plan_json),
        "payment_gate": payment_gate or payment_gate_summary(None),
        "identity_gate": identity_gate or identity_gate_summary(None),
    }


def serialize_buyer_contact_method(
    contact_method: BuyerContactMethod,
) -> dict[str, Any]:
    return {
        "contact_method_id": contact_method.id,
        "buyer_id": contact_method.buyer_id,
        "vehicle_request_id": contact_method.vehicle_request_id,
        "contact_type": contact_method.contact_type,
        "status": contact_method.status,
        "value_last4": contact_method.value_last4,
        "verified": bool(contact_method.verified),
        "verified_source": contact_method.verified_source,
        "updated_at": contact_method.updated_at.isoformat()
        if contact_method.updated_at
        else None,
    }


def serialize_buyer_sms_consent(
    consent: BuyerCommunicationConsent, *, identity_gate: dict[str, Any]
) -> dict[str, Any]:
    return {
        "consent_id": consent.id,
        "buyer_id": consent.buyer_id,
        "vehicle_request_id": consent.vehicle_request_id,
        "channel": consent.channel,
        "purpose": consent.purpose,
        "status": consent.status,
        "contact_method_id": consent.contact_method_id,
        "consent_text_version": consent.consent_text_version,
        "updated_at": consent.updated_at.isoformat() if consent.updated_at else None,
        "identity_gate": identity_gate,
    }


def serialize_vehicle_request_operator_summary(
    vehicle_request: VehicleRequest | None,
) -> dict[str, Any]:
    if vehicle_request is None:
        return {}
    return {
        "id": vehicle_request.id,
        "make": vehicle_request.make,
        "model": vehicle_request.model,
        "trim": vehicle_request.trim,
        "year_range": vehicle_request.year_range,
        "purchase_state": vehicle_request.purchase_state,
        "search_city": vehicle_request.search_city,
        "radius_miles": vehicle_request.radius_miles,
        "target_otd": vehicle_request.target_otd,
        "walk_away_otd": vehicle_request.walk_away_otd,
        "finance_mode": vehicle_request.finance_mode.value
        if hasattr(vehicle_request.finance_mode, "value")
        else vehicle_request.finance_mode,
        "status": vehicle_request.status.value
        if hasattr(vehicle_request.status, "value")
        else vehicle_request.status,
    }


def serialize_buyer_operator_summary(buyer: Buyer | None) -> dict[str, Any]:
    if buyer is None:
        return {}
    return {
        "id": buyer.id,
        "home_state": buyer.home_state,
        "account_status": buyer.account_status,
        "subscription_tier": buyer.subscription_tier,
    }


async def serialize_autopilot_activation(
    db: AsyncSession,
    activation: AutopilotActivationRequest,
    *,
    include_summaries: bool = True,
) -> AutopilotActivationRequestOut:
    buyer = await db.get(Buyer, activation.buyer_id) if include_summaries else None
    vehicle_request = (
        await db.get(VehicleRequest, activation.vehicle_request_id)
        if include_summaries
        else None
    )
    payment = await get_autopilot_activation_payment(
        db, activation_request_id=activation.id
    )
    identity_gate = await build_identity_gate_for_buyer_request(
        db,
        buyer_id=activation.buyer_id,
        vehicle_request_id=activation.vehicle_request_id,
        activation=activation,
    )
    return AutopilotActivationRequestOut(
        id=activation.id,
        buyer_id=activation.buyer_id,
        vehicle_request_id=activation.vehicle_request_id,
        status=activation.status,
        readiness_snapshot_json=activation.readiness_snapshot_json or {},
        requested_at=activation.requested_at,
        requested_by_buyer_id=activation.requested_by_buyer_id,
        reviewed_at=activation.reviewed_at,
        reviewed_by_operator_id=activation.reviewed_by_operator_id,
        kickoff_plan_json=activation.kickoff_plan_json or {},
        blocked_reason=activation.blocked_reason,
        created_at=activation.created_at,
        updated_at=activation.updated_at,
        buyer_summary=serialize_buyer_operator_summary(buyer),
        vehicle_request_summary=serialize_vehicle_request_operator_summary(
            vehicle_request
        ),
        payment_gate=AutopilotActivationPaymentGateOut.model_validate(
            payment_gate_summary(payment)
        ),
        identity_gate=AutopilotIdentityGateOut.model_validate(identity_gate),
    )


async def serialize_autopilot_activation_list_item(
    db: AsyncSession,
    activation: AutopilotActivationRequest,
) -> AutopilotActivationListItemOut:
    serialized = await serialize_autopilot_activation(db, activation)
    snapshot = activation.readiness_snapshot_json or {}
    return AutopilotActivationListItemOut(
        id=activation.id,
        buyer_id=activation.buyer_id,
        vehicle_request_id=activation.vehicle_request_id,
        status=activation.status,
        requested_at=activation.requested_at,
        reviewed_at=activation.reviewed_at,
        blocked_reason=activation.blocked_reason,
        ready=bool(snapshot.get("ready")),
        blocking_reason_count=len(snapshot.get("blocking_reasons") or []),
        warning_count=len(snapshot.get("warnings") or []),
        kickoff_plan_prepared=bool(activation.kickoff_plan_json),
        buyer_summary=serialized.buyer_summary,
        vehicle_request_summary=serialized.vehicle_request_summary,
        payment_gate=serialized.payment_gate,
    )


async def filter_visible_operator_autopilot_activations(
    db: AsyncSession,
    activations: list[AutopilotActivationRequest],
) -> list[AutopilotActivationRequest]:
    lookup = await build_internal_record_lookup(
        db,
        buyer_ids=[
            activation.buyer_id for activation in activations if activation.buyer_id
        ],
        request_ids=[
            activation.vehicle_request_id
            for activation in activations
            if activation.vehicle_request_id
        ],
    )
    return [
        activation
        for activation in activations
        if activation.buyer_id not in lookup.buyer_ids
        and activation.vehicle_request_id not in lookup.request_ids
    ]


async def ensure_visible_operator_autopilot_activation(
    db: AsyncSession,
    activation_id: int,
) -> AutopilotActivationRequest:
    activation = await db.get(AutopilotActivationRequest, activation_id)
    if activation is None:
        raise HTTPException(status_code=404, detail="Autopilot activation not found")
    visible_activations = await filter_visible_operator_autopilot_activations(
        db, [activation]
    )
    if not visible_activations:
        raise HTTPException(status_code=404, detail="Autopilot activation not found")
    return activation


async def build_autopilot_readiness_response(
    db: AsyncSession,
    *,
    buyer: Buyer,
    vehicle_request: VehicleRequest,
    activation_requested: bool | None = None,
) -> AutopilotReadinessOut:
    request_id = vehicle_request.id
    quote_count = int(
        (
            await db.execute(
                select(func.count(Quote.id)).where(
                    Quote.vehicle_request_id == request_id,
                    Quote.status != QuoteStatus.SUPERSEDED,
                )
            )
        ).scalar_one()
        or 0
    )
    artifact_count = int(
        (
            await db.execute(
                select(func.count(Artifact.id)).where(
                    Artifact.vehicle_request_id == request_id
                )
            )
        ).scalar_one()
        or 0
    )
    conversation_count = len(
        await load_request_conversation_pairs(
            db, request_id, exclude_internal_dealers=True
        )
    )
    dealer_result = await db.execute(select(Dealer).where(Dealer.active.is_(True)))
    matching_dealer_count = sum(
        1
        for dealer in dealer_result.scalars().all()
        if not is_internal_dealer_record(dealer)
        and brand_matches_make(dealer.franchise_brand, vehicle_request.make)
    )
    pending_approval_count = int(
        (
            await db.execute(
                select(func.count(ApprovalGate.id)).where(
                    ApprovalGate.buyer_id == buyer.id,
                    ApprovalGate.status == GateStatus.PENDING,
                    or_(
                        ApprovalGate.vehicle_request_id == request_id,
                        ApprovalGate.conversation_id.in_(
                            select(Conversation.id).where(
                                Conversation.vehicle_request_id == request_id
                            )
                        ),
                    ),
                )
            )
        ).scalar_one()
        or 0
    )
    public_audit_imported = "Imported public quote audit session" in (
        vehicle_request.notes or ""
    )
    activation = await get_autopilot_activation_for_request(
        db, vehicle_request_id=request_id
    )
    signals = AutopilotReadinessSignals(
        new_vehicle_pilot=bool((await db.execute(select(PilotEngagement.id).where(PilotEngagement.vehicle_request_id == request_id, PilotEngagement.buyer_id == buyer.id))).first()),
        quote_count=quote_count,
        artifact_count=artifact_count,
        public_audit_imported=public_audit_imported,
        conversation_count=conversation_count,
        matching_dealer_count=matching_dealer_count,
        pending_approval_count=pending_approval_count,
        policy_ready=True,
        activation_requested=(
            await _autopilot_activation_requested(db, request_id=request_id)
            if activation_requested is None
            else activation_requested
        ),
    )
    readiness = AutopilotReadinessOut.model_validate(
        evaluate_autopilot_readiness(
            vehicle_request=vehicle_request,
            buyer=buyer,
            signals=signals,
        )
    )
    if activation is not None:
        activation_payment = await get_autopilot_activation_payment(
            db, activation_request_id=activation.id
        )
        activation_identity_gate = await build_identity_gate_for_buyer_request(
            db,
            buyer_id=activation.buyer_id,
            vehicle_request_id=activation.vehicle_request_id,
            activation=activation,
        )
        readiness.activation = AutopilotActivationSummaryOut.model_validate(
            serialize_autopilot_activation_summary(
                activation,
                payment_gate=payment_gate_summary(activation_payment),
                identity_gate=activation_identity_gate,
            )
        )
    else:
        readiness.activation = None
    return readiness


def autopilot_readiness_event_payload(
    readiness: AutopilotReadinessOut,
) -> dict[str, Any]:
    return {
        "ready": readiness.ready,
        "status": readiness.status,
        "blocking_reasons": readiness.blocking_reasons,
        "warnings": readiness.warnings,
        "checklist": [
            {
                "key": item.key,
                "status": item.status,
                "required": item.required,
            }
            for item in readiness.checklist
        ],
    }


async def create_or_update_autopilot_activation(
    db: AsyncSession,
    *,
    buyer: Buyer,
    vehicle_request: VehicleRequest,
    readiness_payload: dict[str, Any],
) -> tuple[AutopilotActivationRequest, bool]:
    now = utc_now()
    activation = await get_autopilot_activation_for_request(
        db, vehicle_request_id=vehicle_request.id
    )
    if activation is None:
        activation = AutopilotActivationRequest(
            buyer_id=buyer.id,
            vehicle_request_id=vehicle_request.id,
            status="requested",
            readiness_snapshot_json=readiness_payload,
            requested_at=now,
            requested_by_buyer_id=buyer.id,
            kickoff_plan_json={},
            blocked_reason=None,
            created_at=now,
            updated_at=now,
        )
        db.add(activation)
        await db.flush()
        return activation, True

    activation.buyer_id = buyer.id
    activation.status = (
        "requested"
        if activation.status != "kickoff_plan_prepared"
        else activation.status
    )
    activation.readiness_snapshot_json = readiness_payload
    activation.requested_at = activation.requested_at or now
    activation.requested_by_buyer_id = activation.requested_by_buyer_id or buyer.id
    activation.blocked_reason = None
    activation.updated_at = now
    await db.flush()
    return activation, False


AUTOPILOT_AUTOMATED_POLICY_REVIEW_KIND = "autopilot_automated_policy_review"
AUTOPILOT_POLICY_REQUIRED_APPROVAL_KIND = "autopilot_policy_required_buyer_approval"
AUTOPILOT_POLICY_SAFE_AUTHORIZATION_STATUS = "policy_safe_outreach_ready"
AUTOPILOT_POLICY_REQUIRED_AUTHORIZATION_STATUS = "pending_policy_buyer_approval"
AUTOPILOT_POLICY_BLOCKED_AUTHORIZATION_STATUS = "policy_blocked"
AUTOPILOT_SENSITIVE_BUYER_APPROVAL_GATE_TYPES = {
    GateType.DEPOSIT,
    GateType.CREDIT_APP,
    GateType.TITLE_REGISTRATION,
    GateType.TRADE,
    GateType.CONTRACT,
    GateType.IDENTITY_RELEASE,
}


def autopilot_outreach_authorization_satisfied(status: str | None) -> bool:
    return status in {
        AUTOPILOT_POLICY_SAFE_AUTHORIZATION_STATUS,
        "approved_no_outreach_started",
    }


def _autopilot_policy_payload_requires_buyer_approval(
    policy_payload: dict[str, Any],
) -> bool:
    return (
        _autopilot_policy_gate_type(policy_payload)
        in AUTOPILOT_SENSITIVE_BUYER_APPROVAL_GATE_TYPES
    )


def autopilot_policy_allows_with_authorization(
    policy_payload: dict[str, Any],
    *,
    authorization_status: str | None,
) -> bool:
    if bool(policy_payload.get("allowed")):
        return True
    return (
        _autopilot_policy_payload_requires_buyer_approval(policy_payload)
        and authorization_status == "approved_no_outreach_started"
    )


def _autopilot_policy_gate_type(policy_payload: dict[str, Any]) -> GateType:
    raw_gate_type = str(policy_payload.get("gate_type") or GateType.OTHER.value)
    try:
        return GateType(raw_gate_type)
    except ValueError:
        return GateType.OTHER


def _autopilot_policy_decision_summary(
    policy_payload: dict[str, Any],
) -> dict[str, Any]:
    return {
        "allowed": bool(policy_payload.get("allowed")),
        "severity": policy_payload.get("severity"),
        "reason": policy_payload.get("reason"),
        "requires_buyer_approval": _autopilot_policy_payload_requires_buyer_approval(
            policy_payload
        ),
        "gate_type": policy_payload.get("gate_type"),
        "reasons": list(policy_payload.get("reasons") or []),
    }


def _autopilot_policy_review_snapshot(
    *,
    status: str,
    packet: dict[str, Any],
    policy_payload: dict[str, Any],
    checked_at: str,
    approval_gate: ApprovalGate | None = None,
) -> dict[str, Any]:
    return {
        "kind": AUTOPILOT_AUTOMATED_POLICY_REVIEW_KIND,
        "status": status,
        "checked_at": checked_at,
        "reviewed_by": "ai_policy_pipeline",
        "manual_operator_review_required": False,
        "policy_allowed": bool(policy_payload.get("allowed")),
        "requires_buyer_approval": _autopilot_policy_payload_requires_buyer_approval(
            policy_payload
        ),
        "approval_gate_id": approval_gate.id if approval_gate is not None else None,
        "approval_gate_status": enum_value(approval_gate.status)
        if approval_gate is not None
        else None,
        "gate_type": policy_payload.get("gate_type"),
        "template_id": packet.get("template_id"),
        "template_version": packet.get("template_version"),
        "draft_fingerprint": packet.get("draft_fingerprint"),
        "policy_checked_draft_fingerprint": (
            policy_payload.get("policy_checked_draft_fingerprint")
            or packet.get("policy_checked_draft_fingerprint")
        ),
        "policy_decision_summary": _autopilot_policy_decision_summary(policy_payload),
        "outreach_triggered": False,
        "outbound_records_created": False,
        "forbidden_side_effects_confirmed": True,
        "buyer_approval_gates_preserved_for": [
            "money",
            "credit",
            "title",
            "trade",
            "deposit",
            "contract",
            "signature",
        ],
    }


def _autopilot_authorization_snapshot_from_policy_review(
    *,
    activation: AutopilotActivationRequest,
    vehicle_request: VehicleRequest,
    packet: dict[str, Any],
    policy_payload: dict[str, Any],
    status: str,
    checked_at: str,
    approval_gate: ApprovalGate | None = None,
) -> dict[str, Any]:
    scope = build_autopilot_authorization_scope(
        activation=activation,
        vehicle_request=vehicle_request,
        kickoff_draft_packet=packet,
    )
    return {
        "status": status,
        "approval_gate_id": approval_gate.id if approval_gate is not None else None,
        "approval_gate_status": enum_value(approval_gate.status)
        if approval_gate is not None
        else None,
        "gate_type": enum_value(approval_gate.gate_type)
        if approval_gate is not None
        else None,
        "requested_at": checked_at,
        "decided_at": checked_at
        if status == AUTOPILOT_POLICY_SAFE_AUTHORIZATION_STATUS
        else None,
        "reviewed_by": "ai_policy_pipeline",
        "manual_operator_review_required": False,
        "scope_summary": {
            **scope,
            "automated_policy_review": True,
            "policy_safe_outreach_authorized": status
            == AUTOPILOT_POLICY_SAFE_AUTHORIZATION_STATUS,
            "requires_buyer_approval": _autopilot_policy_payload_requires_buyer_approval(
                policy_payload
            ),
            "policy_decision_summary": _autopilot_policy_decision_summary(
                policy_payload
            ),
        },
        "outreach_triggered": False,
        "forbidden_side_effects_confirmed": True,
    }


async def _autopilot_policy_required_approval_gate(
    db: AsyncSession,
    *,
    activation: AutopilotActivationRequest,
    vehicle_request: VehicleRequest,
    packet: dict[str, Any],
    policy_payload: dict[str, Any],
) -> ApprovalGate:
    gate_type = _autopilot_policy_gate_type(policy_payload)
    draft_fingerprint = str(packet.get("draft_fingerprint") or "")
    result = await db.execute(
        select(ApprovalGate)
        .where(
            ApprovalGate.buyer_id == activation.buyer_id,
            ApprovalGate.vehicle_request_id == activation.vehicle_request_id,
            ApprovalGate.gate_type == gate_type,
        )
        .order_by(ApprovalGate.created_at.desc(), ApprovalGate.id.desc())
    )
    for gate in result.scalars().all():
        metadata = gate.metadata_json if isinstance(gate.metadata_json, dict) else {}
        if (
            metadata.get("kind") == AUTOPILOT_POLICY_REQUIRED_APPROVAL_KIND
            and int(metadata.get("activation_request_id") or 0) == activation.id
            and str(metadata.get("draft_fingerprint") or "") == draft_fingerprint
            and gate.status in {GateStatus.PENDING, GateStatus.APPROVED}
        ):
            return gate

    scope = {
        "kind": AUTOPILOT_POLICY_REQUIRED_APPROVAL_KIND,
        "activation_request_id": activation.id,
        "vehicle_request_id": vehicle_request.id,
        "template_id": packet.get("template_id"),
        "template_version": packet.get("template_version"),
        "draft_fingerprint": packet.get("draft_fingerprint"),
        "policy_checked_draft_fingerprint": (
            policy_payload.get("policy_checked_draft_fingerprint")
            or packet.get("policy_checked_draft_fingerprint")
        ),
        "gate_type": gate_type.value,
        "policy_decision_summary": _autopilot_policy_decision_summary(policy_payload),
        "forbidden_side_effects": [
            "no dealer outreach until this buyer approval gate is resolved",
            "no money, credit, title, trade, deposit, contract, or signature action without explicit buyer approval",
        ],
        "outreach_triggered": False,
        "outbound_records_created": False,
        "forbidden_side_effects_confirmed": True,
    }
    gate = ApprovalGate(
        buyer_id=activation.buyer_id,
        vehicle_request_id=activation.vehicle_request_id,
        conversation_id=None,
        message_id=None,
        gate_type=gate_type,
        summary=f"Buyer approval required before Autopilot may handle {gate_type.value.replace('_', ' ')}.",
        metadata_json=scope,
        status=GateStatus.PENDING,
    )
    db.add(gate)
    await db.flush()
    return gate


async def run_autopilot_automated_policy_review(
    db: AsyncSession,
    *,
    activation: AutopilotActivationRequest,
    vehicle_request: VehicleRequest,
    route: str | None = None,
) -> bool:
    plan = (
        activation.kickoff_plan_json
        if isinstance(activation.kickoff_plan_json, dict)
        else {}
    )
    base_plan = build_autopilot_kickoff_plan(
        vehicle_request=vehicle_request,
        readiness_snapshot=activation.readiness_snapshot_json or {},
    )
    packet = (
        plan.get("kickoff_draft_packet")
        if isinstance(plan.get("kickoff_draft_packet"), dict)
        else None
    )
    created_or_refreshed = False
    if packet is None:
        dealer_set_summary = await build_autopilot_dealer_set_summary(
            db, vehicle_request=vehicle_request
        )
        packet = build_autopilot_kickoff_draft(
            vehicle_request=vehicle_request,
            dealer_set_summary=dealer_set_summary,
            prepared_at=utc_now().isoformat(),
            activation_request_id=activation.id,
        )
        created_or_refreshed = True
    else:
        dealer_set_summary = (
            packet.get("dealer_set_summary")
            if isinstance(packet.get("dealer_set_summary"), dict)
            else {}
        )

    policy_payload = (
        packet.get("policy_decision_json")
        if isinstance(packet.get("policy_decision_json"), dict)
        else {}
    )
    if packet.get("draft_status") != "missing_context" and not policy_payload:
        quote_context = await quote_context_summary(
            db, vehicle_request_id=vehicle_request.id
        )
        try:
            policy_decision = await policy_service.evaluate_outbound_message(
                subject=str(packet.get("subject") or ""),
                body=str(packet.get("body_text") or ""),
                channel="email",
                quote_data_available=bool(quote_context["quote_data_available"]),
                verified_quote_available=bool(
                    quote_context["verified_quote_available"]
                ),
            )
            policy_payload = policy_decision_payload(policy_decision)
        except Exception as exc:
            policy_payload = {
                "allowed": False,
                "requires_buyer_approval": False,
                "reason": "Policy service error while running automated Autopilot review",
                "blocked_terms": [],
                "matched_terms": [],
                "severity": "block",
                "reasons": ["policy_service_error"],
                "audit_payload": {"error_type": exc.__class__.__name__},
            }
        policy_payload = apply_autopilot_policy_check_metadata(
            packet, policy_payload, checked_at=utc_now().isoformat()
        )
        if not bool(
            policy_payload.get("allowed")
        ) and not _autopilot_policy_payload_requires_buyer_approval(policy_payload):
            packet["draft_status"] = "blocked"
            packet["blocking_reasons"] = list(policy_payload.get("reasons") or []) or [
                str(policy_payload.get("reason") or "Policy blocked the draft.")
            ]
        created_or_refreshed = True

    checked_at = (
        str(
            policy_payload.get("policy_checked_at")
            or packet.get("policy_checked_at")
            or ""
        )
        or utc_now().isoformat()
    )
    approval_gate: ApprovalGate | None = None
    if _autopilot_policy_payload_requires_buyer_approval(policy_payload):
        approval_gate = await _autopilot_policy_required_approval_gate(
            db,
            activation=activation,
            vehicle_request=vehicle_request,
            packet=packet,
            policy_payload=policy_payload,
        )
        authorization_status = AUTOPILOT_POLICY_REQUIRED_AUTHORIZATION_STATUS
    elif (
        bool(policy_payload.get("allowed")) and packet.get("draft_status") == "prepared"
    ):
        authorization_status = AUTOPILOT_POLICY_SAFE_AUTHORIZATION_STATUS
    elif packet.get("draft_status") == "missing_context":
        authorization_status = "no_draft_yet"
    else:
        authorization_status = AUTOPILOT_POLICY_BLOCKED_AUTHORIZATION_STATUS

    existing_review = (
        plan.get("automated_policy_review")
        if isinstance(plan.get("automated_policy_review"), dict)
        else {}
    )
    review_snapshot = _autopilot_policy_review_snapshot(
        status=authorization_status,
        packet=packet,
        policy_payload=policy_payload,
        checked_at=checked_at,
        approval_gate=approval_gate,
    )
    authorization_snapshot = _autopilot_authorization_snapshot_from_policy_review(
        activation=activation,
        vehicle_request=vehicle_request,
        packet=packet,
        policy_payload=policy_payload,
        status=authorization_status,
        checked_at=checked_at,
        approval_gate=approval_gate,
    )
    activation.kickoff_plan_json = {
        **base_plan,
        **plan,
        "kickoff_draft_packet": packet,
        "automated_policy_review": review_snapshot,
        "autopilot_authorization": authorization_snapshot,
        "dealer_set_summary": dealer_set_summary,
        "draft_only": True,
        "outreach_triggered": False,
    }
    if packet.get("draft_status") == "prepared":
        activation.status = "kickoff_plan_prepared"
        activation.blocked_reason = None
    elif packet.get("draft_status") == "missing_context":
        activation.status = "blocked_missing_requirements"
        activation.blocked_reason = "; ".join(
            packet.get("blocking_reasons") or ["Missing Autopilot kickoff context."]
        )
    else:
        activation.status = "blocked_missing_requirements"
        activation.blocked_reason = str(
            policy_payload.get("reason")
            or "Policy blocked the Autopilot kickoff draft."
        )
    activation.reviewed_at = activation.reviewed_at or utc_now()
    activation.reviewed_by_operator_id = None
    activation.updated_at = utc_now()

    should_record_event = (
        created_or_refreshed
        or existing_review.get("draft_fingerprint")
        != review_snapshot.get("draft_fingerprint")
        or existing_review.get("status") != review_snapshot.get("status")
    )
    if not should_record_event:
        return False

    event_suffix = (
        "policy_safe"
        if authorization_status == AUTOPILOT_POLICY_SAFE_AUTHORIZATION_STATUS
        else "approval_required"
        if authorization_status == AUTOPILOT_POLICY_REQUIRED_AUTHORIZATION_STATUS
        else "blocked"
    )
    event_payload = {
        "buyer_id": activation.buyer_id,
        "vehicle_request_id": activation.vehicle_request_id,
        "activation_request_id": activation.id,
        "status": authorization_status,
        "draft_status": packet.get("draft_status"),
        "template_id": packet.get("template_id"),
        "template_version": packet.get("template_version"),
        "draft_fingerprint": packet.get("draft_fingerprint"),
        "policy_decision": _autopilot_policy_decision_summary(policy_payload),
        "approval_gate_id": approval_gate.id if approval_gate is not None else None,
        "manual_operator_review_required": False,
        "outreach_triggered": False,
        "outbound_records_created": False,
        "forbidden_side_effects_confirmed": True,
    }
    await record_audit_event(
        db,
        actor_type="system",
        actor_id="autopilot_policy_pipeline",
        event_type=f"autopilot.automated_policy_review_{event_suffix}",
        entity_type="autopilot_activation_request",
        entity_id=str(activation.id),
        payload=event_payload,
    )
    await record_product_event(
        db,
        event_name=f"autopilot_automated_policy_review_{event_suffix}",
        actor_type="system",
        buyer_id=activation.buyer_id,
        vehicle_request_id=activation.vehicle_request_id,
        entity_type="autopilot_activation_request",
        entity_id=activation.id,
        source="autopilot_policy_pipeline",
        route=route,
        properties=event_payload,
    )
    return True


@app.get(
    "/api/vehicle-requests/{request_id}/autopilot-readiness",
    response_model=AutopilotReadinessOut,
)
async def get_autopilot_readiness(
    request_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotReadinessOut:
    buyer, vehicle_request = await ensure_buyer_request_access(db, request, request_id)
    readiness = await build_autopilot_readiness_response(
        db, buyer=buyer, vehicle_request=vehicle_request
    )
    payload = autopilot_readiness_event_payload(readiness)
    await record_audit_event(
        db,
        actor_type="buyer",
        actor_id=str(buyer.id),
        event_type="autopilot.readiness_checked",
        entity_type="vehicle_request",
        entity_id=str(vehicle_request.id),
        payload={"buyer_id": buyer.id, **payload},
    )
    await record_product_event(
        db,
        event_name="autopilot_readiness_viewed",
        actor_type="buyer",
        buyer_id=buyer.id,
        vehicle_request_id=vehicle_request.id,
        entity_type="vehicle_request",
        entity_id=vehicle_request.id,
        source="buyer_workspace",
        route=request.url.path,
        properties=payload,
    )
    await db.commit()
    return readiness


@app.post(
    "/api/vehicle-requests/{request_id}/request-autopilot",
    response_model=AutopilotReadinessOut,
)
async def request_autopilot(
    request_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotReadinessOut:
    buyer, vehicle_request = await ensure_buyer_request_access(db, request, request_id)
    # The dedicated Autopilot activation checkout remains the source of truth
    # until it and generic purchases share one ledger. Enforcing the generic
    # entitlement here would block creation of the activation payment itself.
    readiness = await build_autopilot_readiness_response(
        db, buyer=buyer, vehicle_request=vehicle_request
    )
    payload = autopilot_readiness_event_payload(readiness)
    if not readiness.ready:
        await record_audit_event(
            db,
            actor_type="buyer",
            actor_id=str(buyer.id),
            event_type="autopilot.activation_blocked",
            entity_type="vehicle_request",
            entity_id=str(vehicle_request.id),
            payload={"buyer_id": buyer.id, **payload},
        )
        await record_audit_event(
            db,
            actor_type="buyer",
            actor_id=str(buyer.id),
            event_type="autopilot.activation_queue_blocked",
            entity_type="vehicle_request",
            entity_id=str(vehicle_request.id),
            payload={
                "buyer_id": buyer.id,
                **payload,
                "queue_record_created": False,
                "outreach_triggered": False,
            },
        )
        await record_product_event(
            db,
            event_name="autopilot_activation_blocked",
            actor_type="buyer",
            buyer_id=buyer.id,
            vehicle_request_id=vehicle_request.id,
            entity_type="vehicle_request",
            entity_id=vehicle_request.id,
            source="buyer_workspace",
            route=request.url.path,
            properties=payload,
        )
        await record_product_event(
            db,
            event_name="autopilot_activation_queue_blocked",
            actor_type="buyer",
            buyer_id=buyer.id,
            vehicle_request_id=vehicle_request.id,
            entity_type="vehicle_request",
            entity_id=vehicle_request.id,
            source="buyer_workspace",
            route=request.url.path,
            properties={
                **payload,
                "queue_record_created": False,
                "outreach_triggered": False,
            },
        )
        await db.commit()
        return readiness

    if readiness.activation_requested:
        activation = await get_autopilot_activation_for_request(
            db, vehicle_request_id=vehicle_request.id
        )
        if activation is not None:
            await run_autopilot_automated_policy_review(
                db,
                activation=activation,
                vehicle_request=vehicle_request,
                route=request.url.path,
            )
            payment = await ensure_autopilot_activation_payment(
                db, activation=activation
            )
            identity_gate = await build_identity_gate_for_buyer_request(
                db,
                buyer_id=activation.buyer_id,
                vehicle_request_id=activation.vehicle_request_id,
                activation=activation,
            )
            readiness.activation = AutopilotActivationSummaryOut.model_validate(
                serialize_autopilot_activation_summary(
                    activation,
                    payment_gate=payment_gate_summary(payment),
                    identity_gate=identity_gate,
                )
            )
            await db.commit()
            return readiness

    requested_readiness = await build_autopilot_readiness_response(
        db,
        buyer=buyer,
        vehicle_request=vehicle_request,
        activation_requested=True,
    )
    requested_payload = autopilot_readiness_event_payload(requested_readiness)
    activation, activation_created = await create_or_update_autopilot_activation(
        db,
        buyer=buyer,
        vehicle_request=vehicle_request,
        readiness_payload={
            **requested_payload,
            "activation_requested": True,
            "non_binding": True,
            "outreach_triggered": False,
        },
    )
    await run_autopilot_automated_policy_review(
        db,
        activation=activation,
        vehicle_request=vehicle_request,
        route=request.url.path,
    )
    payment = await ensure_autopilot_activation_payment(db, activation=activation)
    identity_gate = await build_identity_gate_for_buyer_request(
        db,
        buyer_id=activation.buyer_id,
        vehicle_request_id=activation.vehicle_request_id,
        activation=activation,
    )
    requested_readiness.activation = AutopilotActivationSummaryOut.model_validate(
        serialize_autopilot_activation_summary(
            activation,
            payment_gate=payment_gate_summary(payment),
            identity_gate=identity_gate,
        )
    )
    await record_audit_event(
        db,
        actor_type="buyer",
        actor_id=str(buyer.id),
        event_type="autopilot.activation_requested",
        entity_type="vehicle_request",
        entity_id=str(vehicle_request.id),
        payload={
            "buyer_id": buyer.id,
            **requested_payload,
            "non_binding": True,
            "outreach_triggered": False,
        },
    )
    if activation_created:
        await record_audit_event(
            db,
            actor_type="buyer",
            actor_id=str(buyer.id),
            event_type="autopilot.activation_queued",
            entity_type="autopilot_activation_request",
            entity_id=str(activation.id),
            payload={
                "buyer_id": buyer.id,
                "vehicle_request_id": vehicle_request.id,
                "status": activation.status,
                "activation_payment_id": payment.id,
                "payment_status": payment.status,
                "non_binding": True,
                "outreach_triggered": False,
            },
        )
    await record_product_event(
        db,
        event_name="autopilot_activation_requested",
        actor_type="buyer",
        buyer_id=buyer.id,
        vehicle_request_id=vehicle_request.id,
        entity_type="vehicle_request",
        entity_id=vehicle_request.id,
        source="buyer_workspace",
        route=request.url.path,
        properties={
            **requested_payload,
            "non_binding": True,
            "outreach_triggered": False,
        },
    )
    if activation_created:
        await record_product_event(
            db,
            event_name="autopilot_activation_queued",
            actor_type="buyer",
            buyer_id=buyer.id,
            vehicle_request_id=vehicle_request.id,
            entity_type="autopilot_activation_request",
            entity_id=activation.id,
            source="buyer_workspace",
            route=request.url.path,
            properties={
                "ready": requested_readiness.ready,
                "status": activation.status,
                "activation_payment_id": payment.id,
                "payment_status": payment.status,
                "non_binding": True,
                "outreach_triggered": False,
            },
        )
    await db.commit()
    return requested_readiness


@app.get(
    "/api/vehicle-requests/{request_id}/autopilot-activation",
    response_model=AutopilotActivationStatusOut,
)
async def get_vehicle_request_autopilot_activation(
    request_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotActivationStatusOut:
    buyer, vehicle_request = await ensure_buyer_request_access(db, request, request_id)
    activation = await get_autopilot_activation_for_request(
        db, vehicle_request_id=vehicle_request.id
    )
    if activation is not None and activation.buyer_id != buyer.id:
        raise HTTPException(status_code=404, detail="Autopilot activation not found")
    return AutopilotActivationStatusOut(
        vehicle_request_id=vehicle_request.id,
        activation=await serialize_autopilot_activation(db, activation)
        if activation is not None
        else None,
    )


@app.get(
    "/api/vehicle-requests/{request_id}/autopilot-payment-gate",
    response_model=AutopilotActivationPaymentGateOut,
)
async def get_vehicle_request_autopilot_payment_gate(
    request_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotActivationPaymentGateOut:
    buyer, vehicle_request = await ensure_buyer_request_access(db, request, request_id)
    activation = await get_autopilot_activation_for_request(
        db, vehicle_request_id=vehicle_request.id
    )
    if activation is None or activation.buyer_id != buyer.id:
        raise HTTPException(status_code=404, detail="Autopilot activation not found")
    payment = await ensure_autopilot_activation_payment(db, activation=activation)
    await db.commit()
    return AutopilotActivationPaymentGateOut.model_validate(
        payment_gate_summary(payment)
    )


@app.post(
    "/api/vehicle-requests/{request_id}/autopilot-payment-gate/checkout",
    response_model=AutopilotActivationCheckoutOut,
)
async def create_vehicle_request_autopilot_activation_checkout(
    request_id: int,
    request: Request,
    payload: AutopilotActivationCheckoutRequest | None = Body(default=None),
    db: AsyncSession = Depends(get_db),
) -> AutopilotActivationCheckoutOut:
    buyer, vehicle_request = await ensure_buyer_request_access(db, request, request_id)
    activation = await get_autopilot_activation_for_request(
        db, vehicle_request_id=vehicle_request.id
    )
    if activation is None or activation.buyer_id != buyer.id:
        raise HTTPException(status_code=404, detail="Autopilot activation not found")
    try:
        checkout = await create_autopilot_activation_checkout(
            db,
            activation=activation,
            buyer_email=buyer.email,
        )
    except Exception as exc:
        await record_audit_event(
            db,
            actor_type="buyer",
            actor_id=str(buyer.id),
            event_type="autopilot.activation_payment_checkout_failed",
            entity_type="autopilot_activation_request",
            entity_id=str(activation.id),
            payload={
                "buyer_id": buyer.id,
                "vehicle_request_id": vehicle_request.id,
                "activation_request_id": activation.id,
                "error_type": exc.__class__.__name__,
                "external_provider_called": True,
                "raw_sensitive_payload_stored": False,
            },
        )
        await db.commit()
        raise HTTPException(
            status_code=502, detail="Autopilot activation checkout could not be created"
        ) from exc

    payment = checkout["payment"]
    event_suffix = "created" if checkout.get("checkout_available") else "blocked"
    event_payload = {
        **payment_event_payload(
            payment, previous_status=checkout.get("previous_status")
        ),
        "checkout_available": bool(checkout.get("checkout_available")),
        "blocked_reasons": list(checkout.get("blocked_reasons") or []),
    }
    await record_audit_event(
        db,
        actor_type="buyer",
        actor_id=str(buyer.id),
        event_type=f"autopilot.activation_payment_checkout_{event_suffix}",
        entity_type="autopilot_activation_payment",
        entity_id=str(payment.id),
        payload=event_payload,
    )
    await record_product_event(
        db,
        event_name=f"autopilot_activation_payment_checkout_{event_suffix}",
        actor_type="buyer",
        buyer_id=buyer.id,
        vehicle_request_id=vehicle_request.id,
        entity_type="autopilot_activation_payment",
        entity_id=payment.id,
        source="buyer_workspace",
        route=request.url.path,
        properties=event_payload,
    )
    await db.commit()
    await db.refresh(payment)
    return AutopilotActivationCheckoutOut(
        payment_gate=AutopilotActivationPaymentGateOut.model_validate(
            checkout["payment_gate"]
        ),
        checkout_url=checkout.get("checkout_url"),
        checkout_available=bool(checkout.get("checkout_available")),
        external_provider_called=bool(checkout.get("external_provider_called")),
        blocked_reasons=list(checkout.get("blocked_reasons") or []),
    )


def _safe_identity_return_url(
    vehicle_request_id: int, requested_url: str | None
) -> str:
    config = stripe_identity_config()
    default_url = default_identity_return_url(vehicle_request_id, config=config)
    candidate = (requested_url or "").strip()
    if candidate and candidate.startswith(
        f"{config.app_url}/autopilot/identity/complete"
    ):
        return candidate
    return default_url


@app.post(
    "/api/identity/verification-session",
    response_model=StripeIdentityVerificationSessionOut,
)
async def create_identity_verification_session(
    request: Request,
    payload: StripeIdentityVerificationSessionRequest,
    db: AsyncSession = Depends(get_db),
) -> StripeIdentityVerificationSessionOut:
    buyer, vehicle_request = await ensure_buyer_request_access(
        db, request, payload.vehicle_request_id
    )
    activation = await get_autopilot_activation_for_identity_gate(
        db,
        buyer_id=buyer.id,
        vehicle_request_id=vehicle_request.id,
    )
    if activation is None:
        raise HTTPException(
            status_code=400,
            detail="Autopilot activation is required before Identity verification.",
        )
    if activation.status == "cancelled":
        raise HTTPException(
            status_code=400, detail="Autopilot activation is cancelled."
        )
    result = await create_or_reuse_identity_verification_session(
        db,
        buyer=buyer,
        vehicle_request=vehicle_request,
        return_url=_safe_identity_return_url(vehicle_request.id, payload.return_url),
        activation=activation,
    )
    identity_record = result["record"]
    gate = result["identity_gate"]
    event_suffix = "created" if result.get("verification_available") else "blocked"
    if result.get("blocked_reasons") == ["Stripe Identity is already verified."]:
        event_suffix = "reused"
    await record_audit_event(
        db,
        actor_type="buyer",
        actor_id=str(buyer.id),
        event_type=f"autopilot.identity_verification_session_{event_suffix}",
        entity_type="buyer_identity_verification",
        entity_id=str(identity_record.id),
        payload={
            "buyer_id": buyer.id,
            "vehicle_request_id": vehicle_request.id,
            "identity_status": identity_record.status,
            "stripe_verification_session_id": identity_record.stripe_verification_session_id,
            "stripe_verification_flow_id": identity_record.stripe_verification_flow_id,
            "verification_available": bool(result.get("verification_available")),
            "external_provider_called": bool(result.get("external_provider_called")),
            "blocked_reasons": list(result.get("blocked_reasons") or []),
            "raw_sensitive_payload_stored": False,
        },
    )
    await db.commit()
    return StripeIdentityVerificationSessionOut(
        identity_gate=AutopilotIdentityGateOut.model_validate(gate),
        verification_url=result.get("verification_url"),
        verification_available=bool(result.get("verification_available")),
        external_provider_called=bool(result.get("external_provider_called")),
        blocked_reasons=list(result.get("blocked_reasons") or []),
    )


@app.get("/api/identity/status", response_model=StripeIdentityStatusOut)
async def get_identity_status(
    request: Request,
    vehicle_request_id: int | None = Query(default=None, ge=1),
    db: AsyncSession = Depends(get_db),
) -> StripeIdentityStatusOut:
    if vehicle_request_id is None:
        buyer = await require_buyer(request, db)
        (
            vehicle_request,
            activation,
        ) = await resolve_latest_identity_vehicle_request_for_buyer(db, buyer=buyer)
    else:
        buyer, vehicle_request = await ensure_buyer_request_access(
            db, request, vehicle_request_id
        )
        activation = await get_autopilot_activation_for_identity_gate(
            db,
            buyer_id=buyer.id,
            vehicle_request_id=vehicle_request.id,
        )
    identity_record = await get_identity_verification(
        db,
        buyer_id=buyer.id,
        vehicle_request_id=vehicle_request.id,
    )
    refreshed = False
    if identity_record is not None:
        refreshed = await refresh_identity_verification_from_stripe(db, identity_record)
    gate = await build_identity_gate_for_buyer_request(
        db,
        buyer_id=buyer.id,
        vehicle_request_id=vehicle_request.id,
        activation=activation,
    )
    if refreshed:
        await db.commit()
    return StripeIdentityStatusOut(
        vehicle_request_id=vehicle_request.id,
        identity_gate=AutopilotIdentityGateOut.model_validate(gate),
    )


@app.post("/api/buyer/contact-methods/phone", response_model=BuyerPhoneContactMethodOut)
async def upsert_buyer_phone_contact_method_route(
    request: Request,
    payload: BuyerPhoneContactMethodRequest,
    db: AsyncSession = Depends(get_db),
) -> BuyerPhoneContactMethodOut:
    buyer = await require_buyer(request, db)
    vehicle_request = None
    if payload.vehicle_request_id is not None:
        access_buyer, vehicle_request = await ensure_buyer_request_access(
            db, request, payload.vehicle_request_id
        )
        if access_buyer.id != buyer.id:
            raise HTTPException(status_code=404, detail="Request not found")
    try:
        contact_method = await upsert_buyer_phone_contact_method(
            db,
            buyer=buyer,
            vehicle_request=vehicle_request,
            phone=payload.phone,
            verified=False,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await record_audit_event(
        db,
        actor_type="buyer",
        actor_id=str(buyer.id),
        event_type="buyer.contact_method_phone_upserted",
        entity_type="buyer_contact_method",
        entity_id=str(contact_method.id),
        payload={
            "buyer_id": buyer.id,
            "vehicle_request_id": vehicle_request.id
            if vehicle_request is not None
            else None,
            "contact_type": contact_method.contact_type,
            "value_last4": contact_method.value_last4,
            "raw_phone_stored": False,
        },
    )
    await db.commit()
    return BuyerPhoneContactMethodOut.model_validate(
        serialize_buyer_contact_method(contact_method)
    )


@app.post("/api/buyer/sms-consent", response_model=BuyerSmsConsentOut)
async def update_buyer_sms_consent(
    request: Request,
    payload: BuyerSmsConsentRequest,
    db: AsyncSession = Depends(get_db),
) -> BuyerSmsConsentOut:
    buyer, vehicle_request = await ensure_buyer_request_access(
        db, request, payload.vehicle_request_id
    )
    try:
        consent = await record_sms_consent_decision(
            db,
            buyer=buyer,
            vehicle_request=vehicle_request,
            status=payload.status,
            phone=payload.phone,
            source="buyer_workspace",
            source_path=sanitize_source_path(payload.source_path),
            ip_address=client_ip_from_request(request),
            user_agent=user_agent_from_request(request),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    identity_gate = await build_identity_gate_for_buyer_request(
        db,
        buyer_id=buyer.id,
        vehicle_request_id=vehicle_request.id,
    )
    await record_audit_event(
        db,
        actor_type="buyer",
        actor_id=str(buyer.id),
        event_type="buyer.sms_consent_updated",
        entity_type="buyer_communication_consent",
        entity_id=str(consent.id),
        payload={
            "buyer_id": buyer.id,
            "vehicle_request_id": vehicle_request.id,
            "status": consent.status,
            "channel": consent.channel,
            "purpose": consent.purpose,
            "contact_method_id": consent.contact_method_id,
            "raw_phone_stored": False,
        },
    )
    await db.commit()
    return BuyerSmsConsentOut.model_validate(
        serialize_buyer_sms_consent(consent, identity_gate=identity_gate)
    )


@app.post("/api/checkout-sessions", response_model=CheckoutSessionOut)
async def create_package_checkout_session(
    payload: CheckoutSessionCreateRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> CheckoutSessionOut:
    buyer = await require_buyer(request, db)
    try:
        result = await create_checkout_session(
            db,
            buyer_id=buyer.id,
            buyer_email=buyer.email,
            package_id=payload.package_id,
            idempotency_key=payload.idempotency_key,
            vehicle_request_id=payload.vehicle_request_id,
        )
    except CheckoutUnavailableError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except CheckoutConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except CheckoutProviderError as exc:
        await db.commit()
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except CheckoutError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    await db.commit()
    return CheckoutSessionOut(
        purchase=PurchaseOut.model_validate(
            serialize_purchase(result["purchase"])
        ),
        checkout_url=result.get("checkout_url"),
        checkout_available=bool(result.get("checkout_available")),
        external_provider_called=bool(result.get("external_provider_called")),
        reused=bool(result.get("reused")),
    )


@app.get("/api/checkout-sessions/availability")
async def package_checkout_availability(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    buyer = await require_buyer(request, db)
    config = checkout_config()
    return {
        "checkout_available": config.checkout_available,
        "buyer_allowed": package_checkout_buyer_allowed(buyer.id, config=config),
        "rollout_mode": package_checkout_rollout_mode(config),
        "checkout_mode": config.mode,
    }


@app.get("/api/purchases/{purchase_id}", response_model=PurchaseOut)
async def get_purchase(
    purchase_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> PurchaseOut:
    buyer = await require_buyer(request, db)
    purchase = await get_buyer_purchase(
        db,
        buyer_id=buyer.id,
        purchase_id=purchase_id,
    )
    if purchase is None:
        raise HTTPException(status_code=404, detail="Purchase not found")
    return PurchaseOut.model_validate(serialize_purchase(purchase))


@app.post(
    "/api/webhooks/stripe/checkout",
    response_model=PurchaseStripeWebhookOut,
)
async def stripe_package_checkout_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> PurchaseStripeWebhookOut:
    config = checkout_config()
    payload = await request.body()
    if not config.webhook_secret:
        raise HTTPException(
            status_code=503,
            detail="Package checkout Stripe webhook secret is not configured",
        )
    stripe_signature = request.headers.get("Stripe-Signature")
    if not verify_stripe_webhook_signature(
        payload,
        stripe_signature,
        config.webhook_secret,
    ):
        raise HTTPException(status_code=400, detail="Invalid Stripe webhook signature")
    if not await claim_authenticated_webhook_request(
        db,
        provider="stripe_checkout",
        timestamp=stripe_signature_timestamp(stripe_signature),
        payload=payload,
    ):
        await db.commit()
        return PurchaseStripeWebhookOut(
            processed=False,
            reason="duplicate_replay",
            purchase=None,
        )
    try:
        event = json.loads(payload.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=400,
            detail="Invalid Stripe webhook payload",
        ) from exc
    if not isinstance(event, dict):
        raise HTTPException(status_code=400, detail="Invalid Stripe webhook payload")

    result = await apply_stripe_checkout_event(db, event)
    await db.commit()
    purchase = result.get("purchase")
    return PurchaseStripeWebhookOut(
        processed=bool(result.get("processed")),
        reason=str(result.get("reason") or "unknown"),
        purchase=(
            PurchaseOut.model_validate(serialize_purchase(purchase))
            if isinstance(purchase, Purchase)
            else None
        ),
    )


@app.post("/api/webhooks/stripe", response_model=StripeIdentityWebhookOut)
@app.post("/api/webhooks/stripe/identity", response_model=StripeIdentityWebhookOut)
async def stripe_identity_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> StripeIdentityWebhookOut:
    config = stripe_identity_config()
    payload = await request.body()
    if not config.webhook_secret:
        raise HTTPException(
            status_code=503, detail="Stripe Identity webhook secret is not configured"
        )
    stripe_signature = request.headers.get("Stripe-Signature")
    if not verify_stripe_webhook_signature(
        payload, stripe_signature, config.webhook_secret
    ):
        raise HTTPException(status_code=400, detail="Invalid Stripe webhook signature")
    if not await claim_authenticated_webhook_request(
        db,
        provider="stripe_identity",
        timestamp=stripe_signature_timestamp(stripe_signature),
        payload=payload,
    ):
        await db.commit()
        return StripeIdentityWebhookOut(
            processed=False,
            reason="duplicate_replay",
        )
    try:
        event = json.loads(payload.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=400, detail="Invalid Stripe webhook payload"
        ) from exc
    if not isinstance(event, dict):
        raise HTTPException(status_code=400, detail="Invalid Stripe webhook payload")

    result = await apply_stripe_identity_webhook_event(db, event)
    identity_record = result.get("identity_verification")
    gate = None
    if isinstance(identity_record, BuyerIdentityVerification):
        gate = await build_identity_gate_for_buyer_request(
            db,
            buyer_id=identity_record.buyer_id,
            vehicle_request_id=identity_record.vehicle_request_id,
        )
        await record_audit_event(
            db,
            actor_type="system",
            actor_id="stripe_identity",
            event_type="autopilot.identity_verification_webhook_processed",
            entity_type="buyer_identity_verification",
            entity_id=str(identity_record.id),
            payload={
                "buyer_id": identity_record.buyer_id,
                "vehicle_request_id": identity_record.vehicle_request_id,
                "identity_status": identity_record.status,
                "previous_status": result.get("previous_status"),
                "webhook_event_id": event.get("id"),
                "webhook_event_type": event.get("type"),
                "webhook_reason": result.get("reason"),
                "email_verified": bool(identity_record.email_verified),
                "phone_verified": bool(identity_record.phone_verified),
                "raw_sensitive_payload_stored": False,
            },
        )
    await db.commit()
    return StripeIdentityWebhookOut(
        processed=bool(result.get("processed")),
        reason=str(result.get("reason") or "unknown"),
        identity_gate=AutopilotIdentityGateOut.model_validate(gate)
        if gate is not None
        else None,
    )


@app.post(
    "/api/webhooks/stripe/autopilot-activation",
    response_model=AutopilotStripeWebhookOut,
)
async def stripe_autopilot_activation_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotStripeWebhookOut:
    config = autopilot_stripe_config()
    payload = await request.body()
    if not config.webhook_secret:
        raise HTTPException(
            status_code=503, detail="Stripe webhook secret is not configured"
        )
    stripe_signature = request.headers.get("Stripe-Signature")
    if not verify_stripe_webhook_signature(
        payload, stripe_signature, config.webhook_secret
    ):
        raise HTTPException(status_code=400, detail="Invalid Stripe webhook signature")
    if not await claim_authenticated_webhook_request(
        db,
        provider="stripe_autopilot_activation",
        timestamp=stripe_signature_timestamp(stripe_signature),
        payload=payload,
    ):
        await db.commit()
        return AutopilotStripeWebhookOut(
            processed=False,
            reason="duplicate_replay",
        )
    try:
        event = json.loads(payload.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=400, detail="Invalid Stripe webhook payload"
        ) from exc
    if not isinstance(event, dict):
        raise HTTPException(status_code=400, detail="Invalid Stripe webhook payload")

    result = await apply_stripe_autopilot_activation_webhook_event(
        db, event, config=config
    )
    payment = result.get("payment")
    if isinstance(payment, AutopilotActivationPayment):
        pilot = (await db.execute(select(PilotEngagement).where(PilotEngagement.activation_request_id == payment.activation_request_id).with_for_update())).scalar_one_or_none()
        if pilot is not None:
            from services.pilot.lifecycle import synchronize_payment, queue_refund
            await synchronize_payment(db, pilot)
            if pilot.cancelled_at and not pilot.first_outreach_at:
                from packages.db.pilot_models import PilotAction
                uncertain = (await db.execute(select(PilotAction.id).where(PilotAction.engagement_id == pilot.id, PilotAction.status.in_(["sending", "unknown"])))).first()
                if not uncertain:
                    await queue_refund(db, pilot, "cancelled_before_outreach")
        if (
            result.get("previous_status") != "paid"
            and payment.status == "paid"
            and payment.refunded_at is None
        ):
            from services.messaging.buyer_notifications import (
                enqueue_payment_receipt_notification,
            )
            await enqueue_payment_receipt_notification(db, payment=payment)
        event_payload = payment_event_payload(
            payment, previous_status=result.get("previous_status")
        )
        await record_audit_event(
            db,
            actor_type="system",
            actor_id="stripe",
            event_type="autopilot.activation_payment_webhook_processed",
            entity_type="autopilot_activation_payment",
            entity_id=str(payment.id),
            payload={
                **event_payload,
                "webhook_event_id": event.get("id"),
                "webhook_event_type": event.get("type"),
                "webhook_reason": result.get("reason"),
            },
        )
        await record_product_event(
            db,
            event_name="autopilot_activation_payment_status_updated",
            actor_type="system",
            buyer_id=payment.buyer_id,
            vehicle_request_id=payment.vehicle_request_id,
            entity_type="autopilot_activation_payment",
            entity_id=payment.id,
            source="stripe_webhook",
            route=request.url.path,
            properties={
                **event_payload,
                "webhook_event_type": event.get("type"),
                "webhook_reason": result.get("reason"),
            },
        )
    # Persist Stripe payment truth before plan preparation. A temporarily
    # incomplete dealer plan must never roll back a valid paid transition.
    await db.commit()
    if (
        isinstance(payment, AutopilotActivationPayment)
        and payment.status == "paid"
        and payment.paid_at is not None
        and payment.refunded_at is None
        and payment.credit_issued_at is None
    ):
        try:
            activation = await db.get(
                AutopilotActivationRequest,
                payment.activation_request_id,
            )
            vehicle_request = await db.get(
                VehicleRequest,
                payment.vehicle_request_id,
            )
            if activation is None or vehicle_request is None:
                raise HTTPException(
                    status_code=409,
                    detail="Paid Autopilot activation context is incomplete",
                )
            await ensure_paid_autopilot_outreach_plan(
                db,
                activation=activation,
                vehicle_request=vehicle_request,
                request=request,
            )
            await db.commit()
        except Exception as exc:
            await db.rollback()
            await record_audit_event(
                db,
                actor_type="system",
                actor_id="autopilot_plan_builder",
                event_type="autopilot.outreach_plan_preparation_blocked",
                entity_type="autopilot_activation_payment",
                entity_id=str(payment.id),
                payload={
                    "buyer_id": payment.buyer_id,
                    "vehicle_request_id": payment.vehicle_request_id,
                    "activation_request_id": payment.activation_request_id,
                    "payment_status": "paid",
                    "reason_type": exc.__class__.__name__,
                    "retry_available": True,
                    "external_provider_called": False,
                },
            )
            await record_product_event(
                db,
                event_name="autopilot_outreach_plan_preparation_blocked",
                actor_type="system",
                buyer_id=payment.buyer_id,
                vehicle_request_id=payment.vehicle_request_id,
                entity_type="autopilot_activation_payment",
                entity_id=payment.id,
                source="stripe_webhook",
                route=request.url.path,
                properties={
                    "payment_status": "paid",
                    "reason_type": exc.__class__.__name__,
                    "retry_available": True,
                    "external_provider_called": False,
                },
            )
            await db.commit()
    return AutopilotStripeWebhookOut(
        processed=bool(result.get("processed")),
        reason=str(result.get("reason") or "unknown"),
        payment_gate=(
            AutopilotActivationPaymentGateOut.model_validate(
                payment_gate_summary(payment)
            )
            if isinstance(payment, AutopilotActivationPayment)
            else None
        ),
    )


async def get_vehicle_request_autopilot_authorization(
    request_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotAuthorizationOut:
    buyer, vehicle_request = await ensure_buyer_request_access(db, request, request_id)
    activation = await get_autopilot_activation_for_request(
        db, vehicle_request_id=vehicle_request.id
    )
    if activation is not None and activation.buyer_id != buyer.id:
        raise HTTPException(status_code=404, detail="Autopilot authorization not found")
    return await serialize_autopilot_authorization(
        db, vehicle_request=vehicle_request, activation=activation
    )


async def resolve_vehicle_request_autopilot_authorization(
    request_id: int,
    action: str,
    request: Request,
    db: AsyncSession,
) -> AutopilotAuthorizationOut:
    buyer, vehicle_request = await ensure_buyer_request_access(db, request, request_id)
    activation = await get_autopilot_activation_for_request(
        db, vehicle_request_id=vehicle_request.id
    )
    if activation is None or activation.buyer_id != buyer.id:
        raise HTTPException(status_code=404, detail="Autopilot authorization not found")
    gates = await autopilot_authorization_gates(db, activation=activation)
    pending_gate = next(
        (gate for gate in gates if gate.status == GateStatus.PENDING), None
    )
    current_gate = choose_autopilot_authorization_gate(gates)
    if pending_gate is None:
        if current_gate is not None and (
            (action == "approve" and current_gate.status == GateStatus.APPROVED)
            or (action == "reject" and current_gate.status == GateStatus.REJECTED)
        ):
            return await serialize_autopilot_authorization(
                db,
                vehicle_request=vehicle_request,
                activation=activation,
                gate=current_gate,
            )
        if current_gate is not None:
            raise HTTPException(
                status_code=409,
                detail="Autopilot authorization has already been decided",
            )
        raise HTTPException(
            status_code=404, detail="Pending Autopilot authorization not found"
        )

    now = utc_now()
    pending_gate.status = (
        GateStatus.APPROVED if action == "approve" else GateStatus.REJECTED
    )
    pending_gate.resolved_at = now
    pending_gate.decided_at = now
    pending_gate.decision_reason = f"autopilot_authorization_{action}"
    scope = (
        pending_gate.metadata_json
        if isinstance(pending_gate.metadata_json, dict)
        else {}
    )
    status = autopilot_authorization_status_for_gate(activation, pending_gate)
    update_activation_authorization_snapshot(
        activation, gate=pending_gate, status=status, scope=scope
    )
    event_suffix = "approved" if action == "approve" else "rejected"
    await record_audit_event(
        db,
        actor_type="buyer",
        actor_id=str(buyer.id),
        event_type=f"autopilot.authorization_{event_suffix}",
        entity_type="approval_gate",
        entity_id=str(pending_gate.id),
        payload={
            "buyer_id": buyer.id,
            "vehicle_request_id": vehicle_request.id,
            "activation_request_id": activation.id,
            "approval_gate_id": pending_gate.id,
            "gate_type": enum_value(pending_gate.gate_type),
            "new_status": enum_value(pending_gate.status),
            "outreach_triggered": False,
            "outbound_records_created": False,
        },
    )
    await record_product_event(
        db,
        event_name=f"autopilot_authorization_{event_suffix}",
        actor_type="buyer",
        buyer_id=buyer.id,
        vehicle_request_id=vehicle_request.id,
        entity_type="approval_gate",
        entity_id=pending_gate.id,
        source="buyer_workspace",
        route=request.url.path,
        properties={
            "status": status,
            "gate_status": enum_value(pending_gate.status),
            "gate_type": enum_value(pending_gate.gate_type),
            "outreach_triggered": False,
            "outbound_records_created": False,
        },
    )
    await db.commit()
    await db.refresh(pending_gate)
    await db.refresh(activation)
    return await serialize_autopilot_authorization(
        db,
        vehicle_request=vehicle_request,
        activation=activation,
        gate=pending_gate,
    )


async def approve_vehicle_request_autopilot_authorization(
    request_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotAuthorizationOut:
    return await resolve_vehicle_request_autopilot_authorization(
        request_id, "approve", request, db
    )


async def reject_vehicle_request_autopilot_authorization(
    request_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotAuthorizationOut:
    return await resolve_vehicle_request_autopilot_authorization(
        request_id, "reject", request, db
    )


@app.patch("/api/vehicle-requests/{request_id}")
async def patch_vehicle_request(
    request_id: int,
    req: VehicleRequestPatch,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    vehicle_request = await ensure_request_access(db, request, request_id)
    updates = req.model_dump(exclude_unset=True)
    if not updates:
        return await serialize_vehicle_request_summary(db, vehicle_request)

    if "walk_away_otd" in updates or "target_otd" in updates:
        new_target = updates.get("target_otd", vehicle_request.target_otd)
        new_walk_away = updates.get("walk_away_otd", vehicle_request.walk_away_otd)
        if (
            new_walk_away is not None
            and new_target is not None
            and new_walk_away < new_target
        ):
            raise HTTPException(
                status_code=400,
                detail="Walk-away OTD must be greater than or equal to Target OTD.",
            )

    if "purchase_state" in updates and updates["purchase_state"] is not None:
        updates["purchase_state"] = normalize_us_state_code(updates["purchase_state"])
    if "registration_state" in updates and updates["registration_state"] is not None:
        updates["registration_state"] = normalize_us_state_code(
            updates["registration_state"]
        )
    if "search_city" in updates and updates["search_city"] is not None:
        updates["search_city"] = normalize_market_city(updates["search_city"])
    if updates.get("radius_miles") is not None:
        updates["radius_miles"] = max(int(updates["radius_miles"]), 1)

    for field_name, value in updates.items():
        setattr(vehicle_request, field_name, value)
    vehicle_request.updated_at = utc_now()

    await record_request_audit_event(
        db,
        request,
        event_type="vehicle_request.updated",
        entity_type="vehicle_request",
        entity_id=str(vehicle_request.id),
        payload={
            "updated_fields": sorted(updates.keys()),
            "buyer_id": vehicle_request.buyer_id,
        },
    )
    await record_request_audit_event(
        db,
        request,
        event_type="vehicle_request_updated",
        entity_type="vehicle_request",
        entity_id=str(vehicle_request.id),
        payload={
            "updated_fields": sorted(updates.keys()),
            "buyer_id": vehicle_request.buyer_id,
        },
    )
    await db.commit()
    await db.refresh(vehicle_request)
    return await serialize_vehicle_request_summary(db, vehicle_request)


@app.delete("/api/vehicle-requests/{request_id}")
async def archive_vehicle_request(
    request_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    vehicle_request = await ensure_request_access(db, request, request_id)
    if vehicle_request.status != RequestStatus.ABANDONED:
        previous_status = (
            vehicle_request.status.value
            if hasattr(vehicle_request.status, "value")
            else str(vehicle_request.status)
        )
        vehicle_request.status = RequestStatus.ABANDONED
        await record_request_audit_event(
            db,
            request,
            event_type="vehicle_request.archived",
            entity_type="vehicle_request",
            entity_id=str(vehicle_request.id),
            payload={"previous_status": previous_status},
        )
        await db.commit()
        await db.refresh(vehicle_request)
    return await serialize_vehicle_request_summary(db, vehicle_request)


@app.get("/api/vehicle-requests/{request_id}/price-plan")
async def get_request_price_plan(
    request_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> PricePlanOut:
    vehicle_request = await ensure_request_access(db, request, request_id)
    payload = await build_request_price_plan(db, vehicle_request)
    await db.commit()
    return PricePlanOut.model_validate(payload)


@app.get("/api/vehicle-requests/{request_id}/coverage")
async def get_request_coverage(
    request_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> RequestCoverageOut:
    vehicle_request = await ensure_request_access(db, request, request_id)
    payload = await build_request_coverage_payload(db, vehicle_request)
    return RequestCoverageOut.model_validate(payload)


@app.post("/api/vehicle-requests/{request_id}/sourcing-jobs")
async def create_request_sourcing_job(
    request_id: int,
    req: SourcingJobCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> SourcingJobOut:
    vehicle_request = await ensure_request_access(db, request, request_id)
    if not req.new_only:
        raise HTTPException(
            status_code=400, detail="Only new-vehicle sourcing is supported"
        )
    source_plan = {
        "radius_miles": req.radius_miles,
        "sources": req.sources,
        "max_candidates": req.max_candidates,
        "new_only": req.new_only,
    }
    job = SourcingJob(
        vehicle_request_id=vehicle_request.id,
        status="queued",
        source_plan_json=source_plan,
    )
    db.add(job)
    await db.flush()
    await record_request_audit_event(
        db,
        request,
        event_type="inventory.source_checked",
        entity_type="vehicle_request",
        entity_id=str(vehicle_request.id),
        payload={"sourcing_job_id": job.id, "source_plan": source_plan},
    )

    try:
        snapshots = await inventory_sourcing_service.run_sourcing_job(
            db,
            job=job,
            vehicle_request=vehicle_request,
        )
    except Exception as exc:
        await record_request_audit_event(
            db,
            request,
            event_type="inventory.sourcing_failed",
            entity_type="sourcing_job",
            entity_id=str(job.id),
            payload={"vehicle_request_id": vehicle_request.id, "error": str(exc)[:300]},
        )
        await db.commit()
        raise HTTPException(
            status_code=500, detail="Inventory sourcing failed"
        ) from exc

    for snapshot in snapshots:
        await record_request_audit_event(
            db,
            request,
            event_type="inventory.snapshot_created",
            entity_type="inventory_snapshot",
            entity_id=str(snapshot.id),
            payload={
                "vehicle_request_id": vehicle_request.id,
                "dealer_id": snapshot.dealer_id,
                "source_id": snapshot.source_id,
                "vin": snapshot.vin,
                "stock_number": snapshot.stock_number,
                "inventory_confidence_score": snapshot.inventory_confidence_score,
            },
        )
        if snapshot.vin:
            await record_request_audit_event(
                db,
                request,
                event_type="inventory.vin_validated",
                entity_type="inventory_snapshot",
                entity_id=str(snapshot.id),
                payload={
                    "vehicle_request_id": vehicle_request.id,
                    "vin": snapshot.vin,
                    "conflict_flags": snapshot.conflict_flags_json or [],
                },
            )
    await db.commit()
    return SourcingJobOut(
        sourcing_job_id=job.id, status=job.status, created_snapshots=len(snapshots)
    )


@app.get("/api/vehicle-requests/{request_id}/inventory-candidates")
async def list_request_inventory_candidates(
    request_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> list[InventoryCandidateOut]:
    await ensure_request_access(db, request, request_id)
    candidates = await inventory_sourcing_service.list_candidates(
        db, vehicle_request_id=request_id
    )
    return [InventoryCandidateOut.model_validate(candidate) for candidate in candidates]


@app.post("/api/inventory-snapshots/{snapshot_id}/market-comparables")
async def create_inventory_market_comparables(
    snapshot_id: int,
    request: Request,
    req: MarketComparableCreate | None = None,
    db: AsyncSession = Depends(get_db),
) -> MarketComparableSetOut:
    snapshot = await db.get(InventorySnapshot, snapshot_id)
    if snapshot is None:
        raise HTTPException(status_code=404, detail="Inventory snapshot not found")
    vehicle_request = await ensure_request_access(
        db, request, snapshot.vehicle_request_id
    )
    payload = req or MarketComparableCreate()
    comparable_set, allowed_claim_level = await compute_market_comparable_set(
        db,
        target_snapshot=snapshot,
        radius_miles=payload.radius_miles or vehicle_request.radius_miles or 50,
        explicit_comparables=payload.comparables or None,
    )
    await record_request_audit_event(
        db,
        request,
        event_type="market.comparables_computed",
        entity_type="market_comparable_set",
        entity_id=str(comparable_set.id),
        payload={
            "vehicle_request_id": snapshot.vehicle_request_id,
            "target_inventory_snapshot_id": snapshot.id,
            "comparable_count": comparable_set.comparable_count,
            "dealer_count": comparable_set.dealer_count,
            "confidence_score": comparable_set.confidence_score,
            "allowed_claim_level": allowed_claim_level,
        },
    )
    await db.commit()
    return MarketComparableSetOut.model_validate(
        serialize_market_comparable_set(
            comparable_set, allowed_claim_level=allowed_claim_level
        )
    )


@app.post("/api/conversations/bootstrap-with-inventory-hook")
async def bootstrap_conversation_with_inventory_hook(
    req: BootstrapInventoryHookRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> OutreachHookOut:
    vehicle_request = await ensure_request_access(db, request, req.vehicle_request_id)
    dealer = await db.get(Dealer, req.dealer_id)
    if dealer is None:
        raise HTTPException(status_code=404, detail="Dealer not found")
    snapshot = await db.get(InventorySnapshot, req.inventory_snapshot_id)
    if snapshot is None or snapshot.vehicle_request_id != vehicle_request.id:
        raise HTTPException(status_code=404, detail="Inventory snapshot not found")
    if snapshot.dealer_id is not None and snapshot.dealer_id != dealer.id:
        raise HTTPException(
            status_code=400, detail="Inventory snapshot does not belong to this dealer"
        )
    source = await load_inventory_source(db, snapshot.source_id)
    comparable_set = None
    if req.market_comparable_set_id is not None:
        comparable_set = await db.get(MarketComparableSet, req.market_comparable_set_id)
        if (
            comparable_set is None
            or comparable_set.target_inventory_snapshot_id != snapshot.id
        ):
            raise HTTPException(
                status_code=404, detail="Market comparable set not found"
            )

    generated = generate_inventory_outreach_hook(
        vehicle_request=vehicle_request,
        dealer=dealer,
        snapshot=snapshot,
        source=source,
        market_comparable_set=comparable_set,
        preferred_hook_type=req.preferred_hook_type,
    )
    decision = await policy_service.evaluate_inventory_outreach_hook(
        subject=generated.subject,
        body=generated.body_text,
        claim_level=generated.claim_level,
        source_type=source.source_type if source is not None else None,
        source_terms_status=source.terms_review_status if source is not None else None,
        source_robots_status=source.robots_status if source is not None else None,
        freshness_hours=snapshot.freshness_hours,
        buyer_authorized=vehicle_request.buyer_id is not None
        and vehicle_request.status != RequestStatus.ABANDONED,
        comparable_count=comparable_set.comparable_count
        if comparable_set is not None
        else None,
        dealer_count=comparable_set.dealer_count
        if comparable_set is not None
        else None,
        market_gap_confidence=comparable_set.confidence_score
        if comparable_set is not None
        else None,
        channel=ConversationChannel.EMAIL.value,
    )
    body_text = generated.body_text
    if decision.injected_disclosure:
        body_text = ensure_disclosure(body_text)

    hook = OutreachHook(
        vehicle_request_id=vehicle_request.id,
        dealer_id=dealer.id,
        inventory_snapshot_id=snapshot.id,
        market_comparable_set_id=comparable_set.id
        if comparable_set is not None
        else None,
        hook_type=generated.hook_type,
        claim_level=generated.claim_level,
        subject=generated.subject,
        body_text=body_text,
        evidence_json=generated.evidence,
        policy_decision_id="inventory_claim_policy",
        status="approved" if decision.allowed else "blocked",
    )
    db.add(hook)
    await db.flush()
    await record_request_audit_event(
        db,
        request,
        event_type="outreach.hook_generated",
        entity_type="outreach_hook",
        entity_id=str(hook.id),
        payload={
            "vehicle_request_id": vehicle_request.id,
            "dealer_id": dealer.id,
            "inventory_snapshot_id": snapshot.id,
            "hook_type": hook.hook_type,
            "claim_level": hook.claim_level,
        },
    )
    await record_request_audit_event(
        db,
        request,
        event_type="outreach.claim_policy_checked",
        entity_type="outreach_hook",
        entity_id=str(hook.id),
        payload={
            "allowed": decision.allowed,
            "severity": decision.severity,
            "reasons": decision.reasons,
            "matched_terms": decision.matched_terms,
        },
    )
    if not decision.allowed:
        await db.commit()
        return OutreachHookOut.model_validate(
            serialize_outreach_hook_response(
                hook,
                policy_status="blocked",
                reasons=decision.reasons
                or ([decision.reason] if decision.reason else []),
            )
        )

    message_id = None
    if req.create_conversation:
        normalized_email = (dealer.contact_email or "").strip().lower()
        if not normalized_email:
            raise HTTPException(
                status_code=400, detail="Dealer contact email is not configured"
            )
        (
            conversation,
            message,
            created_draft,
        ) = await create_inventory_hook_conversation_draft(
            db,
            vehicle_request=vehicle_request,
            dealer=dealer,
            dealer_email=normalized_email,
            hook=hook,
        )
        hook.conversation_id = conversation.id
        message_id = message.id
        await record_request_audit_event(
            db,
            request,
            event_type="outreach.hook_drafted",
            entity_type="outreach_hook",
            entity_id=str(hook.id),
            payload={
                "vehicle_request_id": vehicle_request.id,
                "dealer_id": dealer.id,
                "conversation_id": conversation.id,
                "message_id": message.id,
                "created_draft": created_draft,
            },
        )
    await db.commit()
    return OutreachHookOut.model_validate(
        serialize_outreach_hook_response(
            hook,
            policy_status="approved",
            reasons=decision.reasons,
            message_id=message_id,
        )
    )


async def create_inventory_hook_conversation_draft(
    db: AsyncSession,
    *,
    vehicle_request: VehicleRequest,
    dealer: Dealer,
    dealer_email: str,
    hook: OutreachHook,
) -> tuple[Conversation, Message, bool]:
    existing_result = await db.execute(
        select(Conversation)
        .where(
            Conversation.vehicle_request_id == vehicle_request.id,
            Conversation.dealer_id == dealer.id,
        )
        .order_by(Conversation.id.asc())
    )
    conversations = existing_result.scalars().all()
    conversation = conversations[-1] if conversations else None
    if conversation is None:
        conversation = Conversation(
            buyer_id=vehicle_request.buyer_id,
            dealer_id=dealer.id,
            vehicle_request_id=vehicle_request.id,
            channel=ConversationChannel.EMAIL,
            state=ConversationState.DRAFTING,
            subject_line=hook.subject,
            thread_token=f"request-{vehicle_request.id}-dealer-{dealer.id}",
            external_thread_key=f"request-{vehicle_request.id}-dealer-{dealer.id}",
            dealer_email=dealer_email,
            last_message_at=utc_now(),
            disclosure_version=OUTBOUND_TEMPLATE_VERSION,
            policy_snapshot_id="inventory-hook-v1",
        )
        db.add(conversation)
        await db.flush()
    else:
        conversation.channel = ConversationChannel.EMAIL
        conversation.state = ConversationState.DRAFTING
        conversation.subject_line = hook.subject
        conversation.dealer_email = dealer_email
        conversation.last_message_at = utc_now()
        conversation.disclosure_version = (
            conversation.disclosure_version or OUTBOUND_TEMPLATE_VERSION
        )
        conversation.policy_snapshot_id = (
            conversation.policy_snapshot_id or "inventory-hook-v1"
        )

    pending_result = await db.execute(
        select(Message)
        .where(
            Message.conversation_id == conversation.id,
            Message.direction == MessageDirection.OUTBOUND,
            Message.channel == ConversationChannel.EMAIL,
            Message.sent_at.is_(None),
            Message.delivery_status.in_(["draft", "send_failed"]),
        )
        .order_by(Message.id.asc())
    )
    for pending in pending_result.scalars().all():
        raw_payload = (
            pending.raw_payload if isinstance(pending.raw_payload, dict) else {}
        )
        if (
            raw_payload.get("inventory_snapshot_id") == hook.inventory_snapshot_id
            and raw_payload.get("hook_type") == hook.hook_type
        ):
            pending.subject = hook.subject
            pending.body_text = hook.body_text
            pending.body_html = render_freeform_html_fallback(
                subject=hook.subject,
                body_text=hook.body_text,
                chrome_variant="initial",
            )
            pending.raw_payload = {
                **raw_payload,
                "inventory_hook_id": hook.id,
                "inventory_snapshot_id": hook.inventory_snapshot_id,
                "market_comparable_set_id": hook.market_comparable_set_id,
                "hook_type": hook.hook_type,
                "claim_level": hook.claim_level,
                "evidence": hook.evidence_json or {},
            }
            pending.policy_status = "approved"
            pending.delivery_status = "draft"
            return conversation, pending, False

    message = Message(
        conversation_id=conversation.id,
        provider="sendgrid",
        direction=MessageDirection.OUTBOUND,
        channel=ConversationChannel.EMAIL,
        subject=hook.subject,
        body_text=hook.body_text,
        body_html=render_freeform_html_fallback(
            subject=hook.subject,
            body_text=hook.body_text,
            chrome_variant="initial",
        ),
        to_address=dealer_email,
        raw_payload={
            "render": {
                "template_name": "dealer_inventory_hook",
                "template_version": "inventory-hook-v1",
            },
            "inventory_hook_id": hook.id,
            "inventory_snapshot_id": hook.inventory_snapshot_id,
            "market_comparable_set_id": hook.market_comparable_set_id,
            "hook_type": hook.hook_type,
            "claim_level": hook.claim_level,
            "evidence": hook.evidence_json or {},
        },
        delivery_status="draft",
        parse_status="not_applicable",
        policy_status="approved",
    )
    db.add(message)
    await db.flush()
    return conversation, message, True


@app.get("/api/vehicle-requests/{request_id}/conversations")
async def get_conversations(
    request_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    await ensure_request_access(db, request, request_id)
    conversation_result = await db.execute(
        select(Conversation)
        .where(Conversation.vehicle_request_id == request_id)
        .order_by(Conversation.id.asc())
    )
    return [
        await serialize_conversation(db, conversation)
        for conversation in conversation_result.scalars().all()
    ]


@app.get("/api/conversations/{conversation_id}")
async def get_conversation_detail(
    conversation_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    conversation = await db.get(Conversation, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    await ensure_request_access(db, request, conversation.vehicle_request_id)
    return await serialize_conversation(db, conversation)


@app.post("/api/conversations/{conversation_id}/send-next")
async def send_next_conversation_message(
    conversation_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    conversation = await db.get(Conversation, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")

    vehicle_request = await ensure_request_access(
        db, request, conversation.vehicle_request_id
    )
    dealer = await db.get(Dealer, conversation.dealer_id)
    if dealer is None:
        raise HTTPException(status_code=400, detail="Dealer is not configured")

    message_result = await db.execute(
        select(Message)
        .where(
            Message.conversation_id == conversation.id,
            Message.direction == MessageDirection.OUTBOUND,
            Message.sent_at.is_(None),
        )
        .order_by(Message.id.asc())
        .limit(1)
    )
    message = message_result.scalar_one_or_none()
    if message is None:
        rendered = render_initial_quote_request(vehicle_request)
        message = Message(
            conversation_id=conversation.id,
            buyer_id=conversation.buyer_id,
            direction=MessageDirection.OUTBOUND,
            channel=ConversationChannel.EMAIL,
            provider="stub",
            subject=rendered.subject,
            body_text=rendered.body_text,
            body_html=rendered.body_html,
            to_address=resolve_conversation_email_target(conversation, dealer),
            raw_payload=template_payload(
                rendered.template_name,
                {
                    **rendered.render_metadata,
                    "prepared_by": "send_next",
                    "delivery_adapter": "stub",
                },
            ),
            delivery_status="draft",
            parse_status="not_applicable",
            policy_status="pending",
        )
        db.add(message)
        await db.flush()

    return await prepare_outbound_message_via_policy(
        db,
        request,
        message=message,
        conversation=conversation,
        dealer=dealer,
    )


@app.post("/api/conversations/{conversation_id}/pause")
async def pause_conversation(
    conversation_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    conversation = await db.get(Conversation, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    await ensure_request_access(db, request, conversation.vehicle_request_id)
    conversation.state = ConversationState.PAUSED
    conversation.updated_at = utc_now()
    await record_request_audit_event(
        db,
        request,
        event_type="conversation_paused",
        entity_type="conversation",
        entity_id=str(conversation.id),
        payload={
            "buyer_id": conversation.buyer_id,
            "vehicle_request_id": conversation.vehicle_request_id,
        },
    )
    await db.commit()
    return await serialize_conversation(db, conversation)


@app.post("/api/conversations/{conversation_id}/resume")
async def resume_conversation(
    conversation_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    conversation = await db.get(Conversation, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    await ensure_request_access(db, request, conversation.vehicle_request_id)
    conversation.state = ConversationState.ACTIVE
    conversation.updated_at = utc_now()
    await record_request_audit_event(
        db,
        request,
        event_type="conversation_resumed",
        entity_type="conversation",
        entity_id=str(conversation.id),
        payload={
            "buyer_id": conversation.buyer_id,
            "vehicle_request_id": conversation.vehicle_request_id,
        },
    )
    await db.commit()
    return await serialize_conversation(db, conversation)


@app.get("/api/vehicle-requests/{request_id}/artifacts")
async def list_request_artifacts(
    request_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    await ensure_request_access(db, request, request_id)
    artifact_result = await db.execute(
        select(Artifact)
        .where(Artifact.vehicle_request_id == request_id)
        .order_by(Artifact.created_at.desc())
    )
    artifacts = artifact_result.scalars().all()
    quote_ids_by_artifact = await load_quote_ids_by_artifact_id(
        db, [artifact.id for artifact in artifacts]
    )
    return [
        await serialize_artifact(
            db,
            artifact,
            quote_ids=quote_ids_by_artifact.get(artifact.id, []),
        )
        for artifact in artifacts
    ]


@app.get("/api/artifacts/{artifact_id}/content")
async def get_artifact_content(
    artifact_id: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> Response:
    artifact = await db.get(Artifact, artifact_id)
    if artifact is None:
        raise HTTPException(status_code=404, detail="Artifact not found")

    if artifact.vehicle_request_id is not None:
        await ensure_request_access(db, request, artifact.vehicle_request_id)
    else:
        require_operator(request)

    return Response(
        content=load_artifact_blob(artifact),
        media_type=artifact.content_type or "application/octet-stream",
        headers={"content-disposition": artifact_content_disposition(artifact)},
    )


@app.get("/api/vehicle-requests/{request_id}/closing-audits")
async def list_request_closing_audits(
    request_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    await ensure_request_access(db, request, request_id)
    return await list_closing_audit_events_for_request(db, request_id=request_id)


@app.get("/api/closing-audits/{closing_audit_id}", response_model=ClosingAuditOut)
async def get_closing_audit_detail(
    closing_audit_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> ClosingAuditOut:
    closing_audit = await db.get(ClosingAudit, closing_audit_id)
    if closing_audit is None:
        raise HTTPException(status_code=404, detail="Closing audit not found")
    await ensure_request_access(db, request, closing_audit.vehicle_request_id)
    return ClosingAuditOut.model_validate(
        await serialize_closing_audit_record(db, closing_audit, include_detail=True)
    )


@app.post(
    "/api/vehicle-requests/{request_id}/closing-audits", response_model=ClosingAuditOut
)
async def create_request_closing_audit(
    request_id: int,
    request: Request,
    file: UploadFile = File(...),
    conversation_id: int | None = Form(default=None),
    quote_id: int | None = Form(default=None),
    document_type: str | None = Form(default=None),
    expected_total_due: float | None = Form(default=None),
    expected_monthly_payment: float | None = Form(default=None),
    expected_apr_percent: float | None = Form(default=None),
    expected_term_months: int | None = Form(default=None),
    expected_down_payment: float | None = Form(default=None),
    db: AsyncSession = Depends(get_db),
) -> ClosingAuditOut:
    vehicle_request = await ensure_request_access(db, request, request_id)
    await require_package_entitlement(
        db,
        buyer_id=vehicle_request.buyer_id,
        capability=CAPABILITY_CLOSING_SHIELD,
        vehicle_request_id=vehicle_request.id,
    )
    await require_package_entitlement(
        db,
        buyer_id=vehicle_request.buyer_id,
        capability=CAPABILITY_DOCUMENT_SCAN,
        vehicle_request_id=vehicle_request.id,
    )
    file_bytes = await file.read()
    if not file_bytes:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")
    if len(file_bytes) > artifact_size_limit_bytes():
        raise HTTPException(
            status_code=413, detail="Artifact exceeds configured size limit"
        )

    conversation: Conversation | None = None
    if conversation_id is not None:
        conversation = await db.get(Conversation, conversation_id)
        if conversation is None or conversation.vehicle_request_id != request_id:
            raise HTTPException(status_code=404, detail="Conversation not found")
        if conversation.buyer_id != vehicle_request.buyer_id:
            raise HTTPException(status_code=404, detail="Conversation not found")

    actor_email = request_actor_email(request)
    artifact = await persist_blob_artifact(
        db,
        filename=file.filename or "closing-document.bin",
        content_type=file.content_type,
        blob_bytes=file_bytes,
        vehicle_request_id=request_id,
        conversation_id=conversation_id,
        uploaded_by_email=actor_email,
        enable_image_ocr=True,
    )
    if not artifact.extracted_text:
        closing_audit = ClosingAudit(
            buyer_id=vehicle_request.buyer_id,
            vehicle_request_id=request_id,
            conversation_id=conversation.id if conversation is not None else None,
            upload_artifact_id=artifact.id,
            document_type=parse_closing_document_type(document_type),
            status=ClosingAuditStatus.FAILED,
            expected_total_otd=expected_total_due,
            material_drift=False,
            drift_summary="Could not read usable text from the uploaded closing document.",
            confidence_score=0.0,
            needs_buyer_review=True,
            raw_parser_output={
                "error": "no_extracted_text",
                "artifact_id": artifact.id,
                "filename": artifact.filename,
            },
        )
        db.add(closing_audit)
        await db.flush()
        await consume_package_entitlement(
            db,
            buyer_id=vehicle_request.buyer_id,
            capability=CAPABILITY_CLOSING_SHIELD,
            idempotency_key=f"closing_shield:closing_audit:{closing_audit.id}",
            vehicle_request_id=vehicle_request.id,
            resource_type="closing_audit",
            resource_id=str(closing_audit.id),
        )
        await consume_package_entitlement(
            db,
            buyer_id=vehicle_request.buyer_id,
            capability=CAPABILITY_DOCUMENT_SCAN,
            idempotency_key=f"document_scan:closing_audit:{closing_audit.id}",
            vehicle_request_id=vehicle_request.id,
            resource_type="closing_audit",
            resource_id=str(closing_audit.id),
        )
        await record_product_event(
            db,
            event_name="closing_audit_created",
            actor_type="buyer",
            buyer_id=vehicle_request.buyer_id,
            vehicle_request_id=request_id,
            entity_type="closing_audit",
            entity_id=closing_audit.id,
            source="closing_shield",
            route=request.url.path,
            properties={
                "status": enum_value(closing_audit.status),
                "paperwork_type": enum_value(closing_audit.document_type),
                "material_drift": False,
                "needs_buyer_review": True,
                "reason": "no_extracted_text",
            },
        )
        await record_request_audit_event(
            db,
            request,
            event_type="closing_audit.parse_failed",
            entity_type="closing_audit",
            entity_id=str(closing_audit.id),
            payload={
                "request_id": request_id,
                "artifact_id": artifact.id,
                "filename": artifact.filename,
                "reason": "no_extracted_text",
            },
        )
        await db.commit()
        raise HTTPException(
            status_code=400,
            detail="Could not read usable text from the uploaded closing document.",
        )

    latest_quote: Quote | None = None
    if quote_id is not None:
        selected_quote = await db.get(Quote, quote_id)
        if selected_quote is None:
            raise HTTPException(status_code=404, detail="Quote not found")
        quote_conversation = await db.get(Conversation, selected_quote.conversation_id)
        quote_request_id = selected_quote.vehicle_request_id or (
            quote_conversation.vehicle_request_id
            if quote_conversation is not None
            else None
        )
        quote_buyer_id = selected_quote.buyer_id or (
            quote_conversation.buyer_id if quote_conversation is not None else None
        )
        if quote_request_id != request_id or quote_buyer_id != vehicle_request.buyer_id:
            raise HTTPException(status_code=404, detail="Quote not found")
        latest_quote = selected_quote
    elif conversation is not None:
        latest_quote = await latest_quote_for_conversation(db, conversation.id)
    else:
        latest_quote_result = await db.execute(
            select(Quote)
            .join(Conversation, Conversation.id == Quote.conversation_id)
            .where(Conversation.vehicle_request_id == request_id)
            .order_by(Quote.id.desc())
            .limit(1)
        )
        latest_quote = latest_quote_result.scalar_one_or_none()

    computation = await audit_closing_terms(
        vehicle_request=vehicle_request,
        raw_text=artifact.extracted_text,
        latest_quote=latest_quote,
        expected_total_due=expected_total_due,
        expected_monthly_payment=expected_monthly_payment,
        expected_apr_percent=expected_apr_percent,
        expected_term_months=expected_term_months,
        expected_down_payment=expected_down_payment,
    )

    baseline_total_due = expected_total_due
    if baseline_total_due is None and latest_quote is not None:
        baseline_total_due = (
            latest_quote.clean_out_the_door_total or latest_quote.out_the_door_total
        )
    if baseline_total_due is None:
        baseline_total_due = vehicle_request.target_otd

    detected_terms = computation.detected_terms
    closing_audit = ClosingAudit(
        buyer_id=vehicle_request.buyer_id,
        vehicle_request_id=request_id,
        quote_id=latest_quote.id if latest_quote is not None else None,
        conversation_id=conversation.id if conversation is not None else None,
        upload_artifact_id=artifact.id,
        document_type=parse_closing_document_type(document_type),
        status=computation.status,
        expected_total_otd=baseline_total_due,
        detected_total_due=detected_terms.get("total_due"),
        detected_cash_due=detected_terms.get("cash_due")
        or detected_terms.get("total_due"),
        detected_monthly_payment=detected_terms.get("monthly_payment"),
        detected_apr=detected_terms.get("apr_percent"),
        detected_term_months=detected_terms.get("term_months"),
        detected_down_payment=detected_terms.get("down_payment"),
        detected_trade_allowance=detected_terms.get("trade_value"),
        detected_trade_payoff=detected_terms.get("payoff"),
        detected_doc_fee=detected_terms.get("doc_fee"),
        detected_tax=detected_terms.get("tax"),
        detected_title_registration=detected_terms.get("title_registration"),
        detected_add_ons_total=detected_terms.get("dealer_addons_total"),
        detected_other_fees_total=detected_terms.get("other_fees_total"),
        material_drift=computation.material_drift,
        drift_summary=computation.summary,
        confidence_score=computation.confidence_score,
        needs_buyer_review=computation.material_drift
        or computation.needs_clarification,
        raw_parser_output={
            "parser_version": "closing_audit_stub_v1",
            "artifact_id": artifact.id,
            "filename": artifact.filename,
            "detected_terms": detected_terms,
            "recommended_action": computation.recommended_action,
            "drift_item_count": len(computation.drift_items),
        },
    )
    db.add(closing_audit)
    await db.flush()
    await consume_package_entitlement(
        db,
        buyer_id=vehicle_request.buyer_id,
        capability=CAPABILITY_CLOSING_SHIELD,
        idempotency_key=f"closing_shield:closing_audit:{closing_audit.id}",
        vehicle_request_id=vehicle_request.id,
        resource_type="closing_audit",
        resource_id=str(closing_audit.id),
    )
    await consume_package_entitlement(
        db,
        buyer_id=vehicle_request.buyer_id,
        capability=CAPABILITY_DOCUMENT_SCAN,
        idempotency_key=f"document_scan:closing_audit:{closing_audit.id}",
        vehicle_request_id=vehicle_request.id,
        resource_type="closing_audit",
        resource_id=str(closing_audit.id),
    )
    await record_product_event(
        db,
        event_name="closing_audit_created",
        actor_type="buyer",
        buyer_id=vehicle_request.buyer_id,
        vehicle_request_id=request_id,
        entity_type="closing_audit",
        entity_id=closing_audit.id,
        source="closing_shield",
        route=request.url.path,
        properties={
            "status": enum_value(closing_audit.status),
            "paperwork_type": enum_value(closing_audit.document_type),
            "quote_id": latest_quote.id if latest_quote is not None else None,
            "conversation_id": conversation.id if conversation is not None else None,
            "material_drift": computation.material_drift,
            "needs_buyer_review": computation.material_drift
            or computation.needs_clarification,
            "confidence_score": computation.confidence_score,
            "drift_item_count": len(computation.drift_items),
        },
    )

    approval_gates_by_type: dict[GateType, ApprovalGate] = {}
    for item in computation.drift_items:
        if not closing_drift_requires_approval(item, computation.material_drift):
            continue
        gate_type = map_closing_approval_gate_type(item.approval_gate_type, item)
        if gate_type in approval_gates_by_type:
            continue
        approval_gate = ApprovalGate(
            buyer_id=vehicle_request.buyer_id,
            vehicle_request_id=request_id,
            conversation_id=conversation.id if conversation is not None else None,
            gate_type=gate_type,
            summary=f"Closing paperwork requires buyer approval: {gate_type.value}",
            metadata_json={
                "request_id": request_id,
                "closing_audit_id": closing_audit.id,
                "artifact_id": artifact.id,
                "filename": artifact.filename,
                "drift_items": [
                    drift_item.model_dump()
                    for drift_item in computation.drift_items
                    if closing_drift_requires_approval(
                        drift_item, computation.material_drift
                    )
                    and map_closing_approval_gate_type(
                        drift_item.approval_gate_type, drift_item
                    )
                    == gate_type
                ],
            },
            status=GateStatus.PENDING,
        )
        db.add(approval_gate)
        await db.flush()
        await record_product_event(
            db,
            event_name="approval_gate_created",
            actor_type="policy",
            buyer_id=vehicle_request.buyer_id,
            vehicle_request_id=request_id,
            entity_type="approval_gate",
            entity_id=approval_gate.id,
            source="closing_shield",
            route=request.url.path,
            properties={
                "closing_audit_id": closing_audit.id,
                "gate_type": gate_type.value,
                "conversation_id": conversation.id
                if conversation is not None
                else None,
            },
        )
        approval_gates_by_type[gate_type] = approval_gate

    if approval_gates_by_type:
        vehicle_request.status = RequestStatus.BUYER_APPROVAL_NEEDED
        await db.flush()
        for gate_type, gate in approval_gates_by_type.items():
            await record_request_audit_event(
                db,
                request,
                event_type="closing_audit.approval_gate_created",
                entity_type="approval_gate",
                entity_id=str(gate.id),
                payload={
                    "request_id": request_id,
                    "closing_audit_id": closing_audit.id,
                    "gate_type": gate_type.value,
                    "artifact_id": artifact.id,
                    "drift_item_count": len(gate.metadata_json.get("drift_items", []))
                    if isinstance(gate.metadata_json, dict)
                    else None,
                },
            )

    for item in computation.drift_items:
        requires_approval = closing_drift_requires_approval(
            item, computation.material_drift
        )
        gate_type = (
            map_closing_approval_gate_type(item.approval_gate_type, item)
            if requires_approval
            else None
        )
        approval_gate = (
            approval_gates_by_type.get(gate_type) if gate_type is not None else None
        )
        drift_type = item.drift_type or map_closing_drift_type(item.label).value
        db.add(
            ClosingDriftItem(
                closing_audit_id=closing_audit.id,
                drift_type=ClosingDriftType(drift_type)
                if drift_type in {value.value for value in ClosingDriftType}
                else map_closing_drift_type(item.label),
                label=item.label,
                explanation=item.explanation,
                expected_amount=item.expected_amount,
                detected_amount=item.detected_amount,
                delta_amount=item.delta_amount,
                expected_value=item.expected_value,
                observed_value=item.observed_value,
                delta_value=item.delta_value,
                severity=map_closing_drift_severity(item.severity),
                requires_approval=requires_approval,
                approval_gate_id=approval_gate.id
                if approval_gate is not None and requires_approval
                else None,
                evidence_text=(item.evidence_text or "")[:500] or None,
            )
        )

    if conversation is not None:
        if computation.material_drift:
            await persist_manual_dealer_tag(
                db,
                conversation_id=conversation.id,
                quote_id=latest_quote.id if latest_quote is not None else None,
                tag_id="closing_drift_detected",
                evidence_ref=artifact.filename,
            )
        if any(
            item.label == "Dealer add-ons present at close"
            for item in computation.drift_items
        ):
            await persist_manual_dealer_tag(
                db,
                conversation_id=conversation.id,
                quote_id=latest_quote.id if latest_quote is not None else None,
                tag_id="closing_add_on_insertion",
                evidence_ref=artifact.filename,
            )
        if any(
            item.label == "Finance terms on cash deal"
            for item in computation.drift_items
        ):
            await persist_manual_dealer_tag(
                db,
                conversation_id=conversation.id,
                quote_id=latest_quote.id if latest_quote is not None else None,
                tag_id="cash_buyer_finance_switch",
                evidence_ref=artifact.filename,
            )

    await db.flush()
    response_payload = await serialize_closing_audit_record(
        db, closing_audit, include_detail=True
    )

    await record_request_audit_event(
        db,
        request,
        event_type="closing_audit.completed",
        entity_type="closing_audit",
        entity_id=str(closing_audit.id),
        payload={
            "id": closing_audit.id,
            "request_id": request_id,
            "conversation_id": conversation.id if conversation is not None else None,
            "quote_id": latest_quote.id if latest_quote is not None else None,
            "artifact_id": artifact.id,
            "filename": artifact.filename,
            "document_type": enum_value(closing_audit.document_type),
            "status": enum_value(closing_audit.status),
            "summary": computation.summary,
            "material_drift": computation.material_drift,
            "approval_gate_ids": [gate.id for gate in approval_gates_by_type.values()],
            "drift_item_count": len(computation.drift_items),
        },
    )
    await db.commit()
    return ClosingAuditOut.model_validate(response_payload)


@app.post(
    "/api/closing-audits/{closing_audit_id}/acknowledge", response_model=ClosingAuditOut
)
async def acknowledge_closing_audit(
    closing_audit_id: int,
    request: Request,
    payload: ClosingAuditAcknowledgeRequest | None = Body(default=None),
    db: AsyncSession = Depends(get_db),
) -> ClosingAuditOut:
    buyer = await require_buyer(request, db)
    closing_audit = await db.get(ClosingAudit, closing_audit_id)
    if closing_audit is None or closing_audit.buyer_id != buyer.id:
        raise HTTPException(status_code=404, detail="Closing audit not found")
    await ensure_request_access(db, request, closing_audit.vehicle_request_id)

    drift_result = await db.execute(
        select(ClosingDriftItem)
        .where(ClosingDriftItem.closing_audit_id == closing_audit.id)
        .order_by(ClosingDriftItem.id.asc())
    )
    drift_items = drift_result.scalars().all()
    acknowledgeable_items = [item for item in drift_items if not item.requires_approval]
    if not acknowledgeable_items and any(
        item.requires_approval for item in drift_items
    ):
        raise HTTPException(
            status_code=409,
            detail="Approval-required closing findings cannot be acknowledged here.",
        )

    now = utc_now()
    for item in acknowledgeable_items:
        if item.acknowledged_at is None:
            item.acknowledged_at = now
            item.acknowledged_by_buyer_id = buyer.id
    closing_audit.acknowledged_at = now
    closing_audit.acknowledged_by_buyer_id = buyer.id
    closing_audit.acknowledgement_note = (
        payload.note if payload is not None else None
    ) or None
    closing_audit.updated_at = now

    await record_request_audit_event(
        db,
        request,
        event_type="closing_audit.acknowledged",
        entity_type="closing_audit",
        entity_id=str(closing_audit.id),
        payload={
            "request_id": closing_audit.vehicle_request_id,
            "buyer_id": buyer.id,
            "acknowledged_drift_item_ids": [item.id for item in acknowledgeable_items],
            "approval_required_item_count": sum(
                1 for item in drift_items if item.requires_approval
            ),
            "note_present": bool(payload and payload.note),
        },
    )
    await db.commit()
    return ClosingAuditOut.model_validate(
        await serialize_closing_audit_record(db, closing_audit, include_detail=True)
    )


def build_closing_clarification_copy(
    closing_audit: ClosingAudit, drift_items: list[ClosingDriftItem]
) -> tuple[str, str]:
    critical_labels = [item.label for item in drift_items if item.requires_approval]
    review_labels = [item.label for item in drift_items if not item.requires_approval]
    subject = "Clarification needed on final paperwork"
    body_lines = [
        "Hello,",
        "",
        "Please clarify the final paperwork for this vehicle before the buyer reviews any next step.",
        "",
        f"OTDZEN review ID: {closing_audit.id}",
    ]
    if (
        closing_audit.expected_total_otd is not None
        or closing_audit.detected_total_due is not None
    ):
        body_lines.extend(
            [
                f"Expected total: {format_money_value(closing_audit.expected_total_otd) or 'not available'}",
                f"Detected total: {format_money_value(closing_audit.detected_total_due) or 'not available'}",
            ]
        )
    if critical_labels:
        body_lines.extend(
            [
                "",
                "Items requiring buyer review:",
                *[f"- {label}" for label in critical_labels[:8]],
            ]
        )
    if review_labels:
        body_lines.extend(
            [
                "",
                "Other items needing explanation:",
                *[f"- {label}" for label in review_labels[:8]],
            ]
        )
    body_lines.extend(
        [
            "",
            "Please confirm the final out-the-door total, explain any changed fees or products, and identify whether any added products are optional.",
            "Please also identify whether any deposit, payment, signature, credit, title, registration, or trade language requires buyer action.",
            "Nothing is accepted, signed, paid, submitted, or authorized until the buyer confirms in writing.",
            "",
            "Thank you,",
            "OTDZEN Buying Desk",
        ]
    )
    return subject, "\n".join(body_lines)


@app.post("/api/closing-audits/{closing_audit_id}/request-clarification")
async def request_closing_audit_clarification(
    closing_audit_id: int,
    request: Request,
    payload: ClosingAuditClarificationRequest | None = Body(default=None),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    buyer = await require_buyer(request, db)
    closing_audit = await db.get(ClosingAudit, closing_audit_id)
    if closing_audit is None or closing_audit.buyer_id != buyer.id:
        raise HTTPException(status_code=404, detail="Closing audit not found")
    await ensure_request_access(db, request, closing_audit.vehicle_request_id)

    drift_result = await db.execute(
        select(ClosingDriftItem)
        .where(ClosingDriftItem.closing_audit_id == closing_audit.id)
        .order_by(ClosingDriftItem.id.asc())
    )
    drift_items = drift_result.scalars().all()

    existing_message = (
        await db.get(Message, closing_audit.clarification_message_id)
        if closing_audit.clarification_message_id
        else None
    )
    if existing_message is not None:
        return {
            "status": existing_message.delivery_status or "draft",
            "closing_audit": await serialize_closing_audit_record(
                db, closing_audit, include_detail=True
            ),
            "message": await serialize_message(db, existing_message),
            "policy_decision": existing_message.policy_decision_json
            if isinstance(existing_message.policy_decision_json, dict)
            else None,
        }

    conversation = (
        await db.get(Conversation, closing_audit.conversation_id)
        if closing_audit.conversation_id
        else None
    )
    if conversation is None:
        conversation_result = await db.execute(
            select(Conversation)
            .where(
                Conversation.vehicle_request_id == closing_audit.vehicle_request_id,
                Conversation.buyer_id == buyer.id,
            )
            .order_by(Conversation.id.asc())
            .limit(1)
        )
        conversation = conversation_result.scalar_one_or_none()

    subject, body_text = build_closing_clarification_copy(closing_audit, drift_items)
    if payload is not None and payload.note:
        body_text = (
            f"{body_text}\n\nBuyer note for context: {payload.note.strip()[:500]}"
        )

    if conversation is None:
        policy_decision = await policy_service.evaluate_outbound_message(
            subject=subject,
            body=body_text,
            channel=ConversationChannel.EMAIL.value,
        )
        decision_payload = policy_decision_payload(policy_decision)
        closing_audit.clarification_requested_at = utc_now()
        await record_request_audit_event(
            db,
            request,
            event_type="closing_audit.clarification_requested",
            entity_type="closing_audit",
            entity_id=str(closing_audit.id),
            payload={
                "request_id": closing_audit.vehicle_request_id,
                "buyer_id": buyer.id,
                "mode": "preview",
            },
        )
        await record_request_audit_event(
            db,
            request,
            event_type="closing_audit.policy_checked",
            entity_type="closing_audit",
            entity_id=str(closing_audit.id),
            payload={
                "request_id": closing_audit.vehicle_request_id,
                "buyer_id": buyer.id,
                "mode": "preview",
                "policy_status": "blocked" if not policy_decision.allowed else "draft",
                "policy_decision": decision_payload,
            },
        )
        await db.commit()
        return {
            "status": "preview_blocked" if not policy_decision.allowed else "preview",
            "closing_audit": await serialize_closing_audit_record(
                db, closing_audit, include_detail=True
            ),
            "draft_preview": {"subject": subject, "body_text": body_text},
            "policy_decision": decision_payload,
        }

    dealer = (
        await db.get(Dealer, conversation.dealer_id) if conversation.dealer_id else None
    )
    message = Message(
        conversation_id=conversation.id,
        buyer_id=buyer.id,
        provider="stub",
        direction=MessageDirection.OUTBOUND,
        channel=ConversationChannel.EMAIL,
        subject=subject,
        body_text=body_text,
        body_html=None,
        to_address=resolve_conversation_email_target(conversation, dealer)
        if dealer is not None
        else conversation.dealer_email,
        raw_payload={
            "closing_audit_id": closing_audit.id,
            "prepared_by": "closing_audit_clarification",
            "delivery_adapter": "stub",
            "note_present": bool(payload and payload.note),
        },
        delivery_status="draft",
        parse_status="not_applicable",
        policy_status="pending",
    )
    db.add(message)
    await db.flush()
    closing_audit.clarification_message_id = message.id
    closing_audit.clarification_requested_at = utc_now()
    closing_audit.updated_at = utc_now()
    await record_request_audit_event(
        db,
        request,
        event_type="closing_audit.clarification_requested",
        entity_type="closing_audit",
        entity_id=str(closing_audit.id),
        payload={
            "request_id": closing_audit.vehicle_request_id,
            "buyer_id": buyer.id,
            "conversation_id": conversation.id,
            "message_id": message.id,
            "mode": "draft",
        },
    )
    policy_result = await prepare_outbound_message_via_policy(
        db,
        request,
        message=message,
        conversation=conversation,
        dealer=dealer,
    )
    await record_request_audit_event(
        db,
        request,
        event_type="closing_audit.policy_checked",
        entity_type="closing_audit",
        entity_id=str(closing_audit.id),
        payload={
            "request_id": closing_audit.vehicle_request_id,
            "buyer_id": buyer.id,
            "conversation_id": conversation.id,
            "message_id": message.id,
            "policy_status": policy_result.get("status"),
            "policy_decision": policy_result.get("policy_decision"),
        },
    )
    await db.commit()
    return {
        "status": policy_result.get("status"),
        "closing_audit": await serialize_closing_audit_record(
            db, closing_audit, include_detail=True
        ),
        "message": policy_result.get("message"),
        "policy_decision": policy_result.get("policy_decision"),
    }


@app.get("/api/vehicle-requests/{request_id}/compare-table")
async def get_request_compare_table(
    request_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    vehicle_request = await ensure_request_access(db, request, request_id)
    return await build_compare_rows(db, vehicle_request)


@app.get("/api/vehicle-requests/{request_id}/leaderboard")
async def get_request_leaderboard(
    request_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    vehicle_request = await ensure_request_access(db, request, request_id)
    return await build_leaderboard_rows(db, vehicle_request)


@app.get("/api/vehicle-requests/{request_id}/strategy")
async def get_request_strategy(
    request_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    vehicle_request = await ensure_request_access(db, request, request_id)
    strategy = await build_strategy_payload(db, vehicle_request)
    await record_request_audit_event(
        db,
        request,
        event_type="benchmark_snapshot.generated",
        entity_type="vehicle_request",
        entity_id=str(vehicle_request.id),
        payload={"sample_size": strategy["benchmark_snapshot"]["sample_size"]},
    )
    await db.commit()
    return strategy


@app.post("/api/pricing/resolve-vehicle")
async def post_resolve_vehicle(
    req: ResolveVehicleRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> ResolveVehicleResponse:
    await require_buyer(request, db)
    if req.vehicle_request_id is not None:
        await ensure_request_access(db, request, req.vehicle_request_id)
    try:
        payload = await resolve_vehicle_payload(db, **req.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await db.commit()
    return ResolveVehicleResponse.model_validate(payload)


@app.post("/api/pricing/resolve-msrp")
async def post_resolve_msrp(
    req: ResolveMsrpRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> ResolveMsrpResponse:
    await require_buyer(request, db)
    if req.vehicle_request_id is not None:
        await ensure_request_access(db, request, req.vehicle_request_id)
    try:
        payload = await resolve_msrp_payload(db, **req.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await db.commit()
    return ResolveMsrpResponse.model_validate(payload)


@app.post("/api/pricing/compute-target")
async def post_compute_target(
    req: ComputeTargetPriceRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> ComputeTargetPriceResponse:
    await require_buyer(request, db)
    if req.vehicle_request_id is not None:
        await ensure_request_access(db, request, req.vehicle_request_id)
    elif req.quote_id is not None:
        quote = await db.get(Quote, req.quote_id)
        if quote is None:
            raise HTTPException(status_code=404, detail="Quote not found")
        conversation = await db.get(Conversation, quote.conversation_id)
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        await ensure_request_access(db, request, conversation.vehicle_request_id)
    try:
        payload = await compute_target_payload(db, **req.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await db.commit()
    return ComputeTargetPriceResponse.model_validate(payload)


@app.post("/api/quotes/{quote_id}/recompute-target")
async def post_recompute_quote_target(
    quote_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    quote = await db.get(Quote, quote_id)
    if quote is None:
        raise HTTPException(status_code=404, detail="Quote not found")
    conversation = await db.get(Conversation, quote.conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    await ensure_request_access(db, request, conversation.vehicle_request_id)
    try:
        payload = await recompute_quote_target(db, quote)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await db.commit()
    return payload


@app.get("/api/vehicle-requests/{request_id}/activity")
async def get_request_activity(
    request_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    await ensure_request_access(db, request, request_id)
    event_result = await db.execute(
        select(AuditEvent)
        .where(
            (AuditEvent.entity_type == "vehicle_request")
            & (AuditEvent.entity_id == str(request_id))
        )
        .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
    )
    return [serialize_audit_event(event) for event in event_result.scalars().all()]


@app.get("/api/dealers")
async def list_dealers(db: AsyncSession = Depends(get_db)) -> list[dict[str, Any]]:
    dealer_result = await db.execute(
        select(Dealer).order_by(
            Dealer.active.desc(), Dealer.response_score.desc(), Dealer.id.asc()
        )
    )
    return [serialize_dealer(dealer) for dealer in dealer_result.scalars().all()]


@app.post("/api/dealers")
async def create_dealer(
    req: CreateDealerRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    require_admin_operator(request)
    normalized_email = req.contact_email.strip().lower()
    if not normalized_email:
        raise HTTPException(status_code=400, detail="Dealer contact email is required")

    dealer = Dealer(
        rooftop_name=req.rooftop_name.strip(),
        group_name=req.group_name.strip(),
        state=req.state.strip().upper(),
        city=req.city.strip(),
        franchise_brand=req.franchise_brand.strip(),
        primary_domain=req.primary_domain.strip().lower(),
        contact_name=req.contact_name.strip() if req.contact_name else None,
        contact_email=normalized_email,
        response_score=req.response_score,
        active=True,
    )
    db.add(dealer)
    await db.flush()
    replay_result = await bootstrap_pending_requests_for_dealer(dealer, db)
    replay_sent_count = 0
    for replay_request_id in replay_result.request_ids:
        try:
            replay_sent_count += await auto_send_bootstrapped_messages(
                db, request, request_id=replay_request_id
            )
        except RuntimeError:
            continue
    await record_request_audit_event(
        db,
        request,
        event_type="dealer.created",
        entity_type="dealer",
        entity_id=str(dealer.id),
        payload={
            "rooftop_name": dealer.rooftop_name,
            "franchise_brand": dealer.franchise_brand,
            "contact_email": dealer.contact_email,
            "replayed_request_ids": replay_result.request_ids,
            "bootstrapped_conversations": replay_result.bootstrapped_conversations,
            "sent_conversations": replay_sent_count,
        },
    )
    await db.commit()
    await db.refresh(dealer)
    serialized = serialize_dealer(dealer)
    serialized["replayed_request_ids"] = replay_result.request_ids
    serialized["bootstrapped_conversations"] = replay_result.bootstrapped_conversations
    serialized["sent_conversations"] = replay_sent_count
    return serialized


@app.post("/api/dealers/{dealer_id}/status")
async def update_dealer_status(
    dealer_id: int,
    req: UpdateDealerStatusRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    require_admin_operator(request)
    dealer = await db.get(Dealer, dealer_id)
    if not dealer:
        raise HTTPException(status_code=404, detail="Dealer not found")

    was_active = bool(dealer.active)
    dealer.active = req.active
    replay_result = (
        await bootstrap_pending_requests_for_dealer(dealer, db)
        if dealer.active and not was_active
        else None
    )
    replay_sent_count = 0
    if replay_result:
        for replay_request_id in replay_result.request_ids:
            try:
                replay_sent_count += await auto_send_bootstrapped_messages(
                    db, request, request_id=replay_request_id
                )
            except RuntimeError:
                continue
    await record_request_audit_event(
        db,
        request,
        event_type="dealer.status_updated",
        entity_type="dealer",
        entity_id=str(dealer.id),
        payload={
            "active": dealer.active,
            "contact_email": dealer.contact_email,
            "replayed_request_ids": replay_result.request_ids if replay_result else [],
            "bootstrapped_conversations": replay_result.bootstrapped_conversations
            if replay_result
            else 0,
            "sent_conversations": replay_sent_count,
        },
    )
    await db.commit()
    await db.refresh(dealer)
    serialized = serialize_dealer(dealer)
    serialized["replayed_request_ids"] = (
        replay_result.request_ids if replay_result else []
    )
    serialized["bootstrapped_conversations"] = (
        replay_result.bootstrapped_conversations if replay_result else 0
    )
    serialized["sent_conversations"] = replay_sent_count
    return serialized


async def execute_contact_discovery_run(
    db: AsyncSession,
    *,
    request: Request | None,
    buyer: Buyer,
    vehicle_request: VehicleRequest,
    dealer: Dealer,
    run_request: ContactDiscoveryRunRequest,
) -> dict[str, Any]:
    if contact_discovery_kill_switch_enabled():
        increment_metric("contact_discovery.kill_switch_blocked")
        log_contact_discovery_event(
            "contact_discovery.run_blocked",
            dealer_id=dealer.id,
            vehicle_request_id=vehicle_request.id,
            reason="kill_switch_enabled",
        )
        raise HTTPException(
            status_code=503, detail="Contact discovery is disabled by kill switch"
        )

    supplied_entry_url = (run_request.entry_url or "").strip()
    entry_url = supplied_entry_url or default_contact_discovery_entry_url(dealer)
    if not entry_url:
        raise HTTPException(
            status_code=400,
            detail="Dealer contact discovery requires an entry URL or dealer domain",
        )
    safety_reason = contact_discovery_url_safety_reason(
        entry_url, dealer.primary_domain
    )
    if safety_reason is not None:
        raise HTTPException(
            status_code=400,
            detail=f"Contact discovery entry URL is not allowed: {safety_reason}",
        )
    entry_url = normalize_contact_discovery_navigation_url(entry_url)

    log_contact_discovery_event(
        "contact_discovery.run_started",
        dealer_id=dealer.id,
        buyer_id=buyer.id,
        vehicle_request_id=vehicle_request.id,
        entry_url=entry_url,
        force_refresh=run_request.force_refresh,
    )

    latest_attempt = await latest_contact_discovery_attempt_for_scope(
        db,
        buyer_id=buyer.id,
        vehicle_request_id=vehicle_request.id,
        dealer_id=dealer.id,
    )
    cooldown_until = contact_discovery_cooldown_until(latest_attempt)
    if (
        latest_attempt is not None
        and not run_request.force_refresh
        and cooldown_until is not None
        and cooldown_until > utc_now()
    ):
        serialized_attempt = await serialize_contact_discovery_attempt(
            db, latest_attempt
        )
        serialized_attempt["cooldown_until"] = cooldown_until.isoformat()
        contact_point = (
            await db.get(DealerContactPoint, latest_attempt.contact_point_id)
            if latest_attempt.contact_point_id
            else None
        )
        increment_metric("contact_discovery.cooldown_reused")
        log_contact_discovery_event(
            "contact_discovery.run_summary",
            dealer_id=dealer.id,
            vehicle_request_id=vehicle_request.id,
            status=latest_attempt.status,
            bootstrap_status=latest_attempt.bootstrap_status,
            reused_cooldown=True,
            cooldown_until=cooldown_until.isoformat(),
        )
        return {
            "attempt": serialized_attempt,
            "contact_point": serialize_dealer_contact_point(contact_point)
            if contact_point is not None
            else None,
            "conversation": None,
            "draft_message": None,
            "auto_sent": False,
            "send_error": None,
            "reused_cooldown": True,
        }

    existing_contact = (
        None
        if run_request.force_refresh
        else await best_active_email_contact_point(db, dealer_id=dealer.id)
    )
    if existing_contact is not None:
        existing_trust = evaluate_email_trust(
            email_address=existing_contact.contact_value,
            dealer_domain=dealer.primary_domain,
            rooftop_name=dealer.rooftop_name,
            source_type=existing_contact.discovery_source,
        )
        attempt = ContactDiscoveryAttempt(
            buyer_id=buyer.id,
            vehicle_request_id=vehicle_request.id,
            dealer_id=dealer.id,
            discovery_channel="page_scan",
            status=CONTACT_DISCOVERY_FOUND_EMAIL,
            entry_url=entry_url,
            final_url=entry_url,
            contact_point_id=existing_contact.id,
            started_at=utc_now(),
            finished_at=utc_now(),
            artifact_bundle_id=f"contact-discovery-{secrets.token_hex(6)}",
            bootstrap_status="reused_existing_contact",
            bootstrap_decision_reason="trusted_existing_contact_reused",
            trust_score=existing_trust.trust_score,
            trust_reasons_json=existing_trust.reasons,
            metrics_json={"reused_existing_contact": True},
        )
        db.add(attempt)
        await db.flush()
        conversation = None
        draft = None
        auto_sent = False
        send_error = None
        if existing_trust.should_bootstrap:
            (
                conversation,
                draft,
                auto_sent,
                send_error,
                created_draft,
            ) = await bootstrap_email_from_contact_discovery(
                db,
                request=request,
                vehicle_request=vehicle_request,
                dealer=dealer,
                contact_point=existing_contact,
                auto_send_email=run_request.auto_send_email,
            )
            attempt.bootstrap_status = (
                "bootstrapped_existing_contact"
                if created_draft
                else "existing_conversation_reused"
            )
            increment_metric("contact_discovery.bootstrap_success")
        else:
            attempt.bootstrap_status = "discovered_only"
            attempt.bootstrap_decision_reason = f"trust_score_below_threshold:{existing_trust.trust_score:.2f}<{contact_discovery_trust_threshold():.2f}"
            existing_contact.metadata_json = {
                **(existing_contact.metadata_json or {}),
                "bootstrap_eligible": False,
                "trust_score": existing_trust.trust_score,
                "trust_reasons": existing_trust.reasons,
            }
        await record_request_audit_event(
            db,
            request,
            event_type="contact_discovery.reused_existing_contact",
            entity_type="contact_discovery_attempt",
            entity_id=str(attempt.id),
            payload={
                "dealer_id": dealer.id,
                "vehicle_request_id": vehicle_request.id,
                "contact_point_id": existing_contact.id,
                "conversation_id": conversation.id
                if conversation is not None
                else None,
                "auto_sent": auto_sent,
                "bootstrap_status": attempt.bootstrap_status,
            },
        )
        await db.commit()
        log_contact_discovery_event(
            "contact_discovery.run_summary",
            dealer_id=dealer.id,
            vehicle_request_id=vehicle_request.id,
            status=attempt.status,
            bootstrap_status=attempt.bootstrap_status,
            trust_score=attempt.trust_score,
            reused_existing_contact=True,
            auto_sent=auto_sent,
        )
        return {
            "attempt": await serialize_contact_discovery_attempt(db, attempt),
            "contact_point": serialize_dealer_contact_point(existing_contact),
            "conversation": await serialize_conversation(db, conversation)
            if conversation is not None
            else None,
            "draft_message": await serialize_message(db, draft)
            if draft is not None
            else None,
            "auto_sent": auto_sent,
            "send_error": send_error,
            "reused_cooldown": False,
        }

    discovery_template = render_contact_discovery_request(vehicle_request)
    alias_email = email_adapter.from_email or os.getenv(
        "EMAIL_FROM", "quotes@otdzen.com"
    )
    policy_decision = await policy_service.evaluate_contact_discovery(
        message_body=discovery_template.body_text,
        dealer_domain=dealer.primary_domain,
        has_active_buyer_request=True,
        alias_email=alias_email,
        buyer_email=buyer.email,
        buyer_phone=buyer.phone,
    )

    attempt = ContactDiscoveryAttempt(
        buyer_id=buyer.id,
        vehicle_request_id=vehicle_request.id,
        dealer_id=dealer.id,
        discovery_channel="page_scan",
        status="running",
        entry_url=entry_url,
        started_at=utc_now(),
        artifact_bundle_id=f"contact-discovery-{secrets.token_hex(6)}",
        trust_reasons_json=[],
        metrics_json={},
    )
    db.add(attempt)
    await db.flush()

    await record_request_audit_event(
        db,
        request,
        event_type="contact_discovery.started",
        entity_type="contact_discovery_attempt",
        entity_id=str(attempt.id),
        payload={
            "dealer_id": dealer.id,
            "vehicle_request_id": vehicle_request.id,
            "entry_url": entry_url,
            "auto_send_email": run_request.auto_send_email,
        },
    )

    policy_event = await record_request_audit_event(
        db,
        request,
        event_type="contact_discovery.policy_checked",
        entity_type="contact_discovery_attempt",
        entity_id=str(attempt.id),
        payload={
            "dealer_id": dealer.id,
            "vehicle_request_id": vehicle_request.id,
            "allowed": policy_decision.allowed,
            "severity": policy_decision.severity,
            "reasons": policy_decision.reasons,
            "matched_terms": policy_decision.matched_terms,
        },
    )
    attempt.policy_decision_id = str(policy_event.id)
    if not policy_decision.allowed:
        attempt.status = CONTACT_DISCOVERY_POLICY_BLOCKED
        attempt.failure_reason = policy_decision.reason
        attempt.finished_at = utc_now()
        attempt.bootstrap_status = "blocked"
        attempt.bootstrap_decision_reason = policy_decision.reason
        attempt.metrics_json = {"policy_reasons": policy_decision.reasons}
        increment_metric("contact_discovery.policy_blocked")
        await db.commit()
        log_contact_discovery_event(
            "contact_discovery.run_summary",
            dealer_id=dealer.id,
            vehicle_request_id=vehicle_request.id,
            status=attempt.status,
            bootstrap_status=attempt.bootstrap_status,
            failure_reason=attempt.failure_reason,
        )
        return {
            "attempt": await serialize_contact_discovery_attempt(db, attempt),
            "contact_point": None,
            "conversation": None,
            "draft_message": None,
            "auto_sent": False,
            "send_error": policy_decision.reason,
            "reused_cooldown": False,
        }

    result = await run_contact_discovery_browser(
        entry_url=entry_url,
        dealer_domain=dealer.primary_domain,
        prompt_text=discovery_template.body_text,
        alias_name="OTDZEN Buyer Desk",
        alias_email=alias_email,
        alias_phone=None,
        timeout_seconds=contact_discovery_reply_timeout_seconds(),
        widget_wait_seconds=contact_discovery_widget_wait_seconds(),
        enable_chat_fallback=contact_discovery_chat_fallback_enabled(),
        enable_rep_chat=contact_discovery_rep_chat_enabled(),
        max_chat_turns=contact_discovery_max_chat_turns(),
    )
    attempt.discovery_channel = result.discovery_channel
    attempt.final_url = result.final_url
    attempt.chat_widget_origin = result.chat_widget_origin
    attempt.failure_reason = result.failure_reason
    attempt.metrics_json = result.metrics_json or {}

    await persist_contact_discovery_artifacts(
        db,
        attempt=attempt,
        artifacts=result.artifacts,
        uploaded_by_email=request_actor_email(request),
    )
    await persist_contact_discovery_transcripts(
        db,
        attempt=attempt,
        transcript_entries=result.transcript_entries,
        uploaded_by_email=request_actor_email(request),
    )

    discovered_phone_candidates = discovered_phone_candidates_from_browser_result(
        result
    )
    phone_contact_point = None
    if discovered_phone_candidates:
        phone_contact_point = await ensure_sms_contact_point(
            db,
            dealer=dealer,
            phone_number=discovered_phone_candidates[0],
            label="website_sales_phone",
            contact_role="sales",
            route_priority=14 if result.discovery_channel == "webchat" else 16,
            score=0.74 if result.discovery_channel == "webchat" else 0.68,
            discovery_source=f"{result.discovery_channel}_phone",
            metadata_json={
                "source_url": result.final_url or entry_url,
                "source_status": result.status,
                "captured_phone_candidates": discovered_phone_candidates,
                "bootstrap_eligible": True,
            },
        )

    contact_point = None
    conversation = None
    draft = None
    auto_sent = False
    send_error = None
    if result.contact_email is not None:
        trust_decision = evaluate_email_trust(
            email_address=result.contact_email.value,
            dealer_domain=dealer.primary_domain,
            rooftop_name=dealer.rooftop_name,
            source_type=result.contact_email.source_type,
        )
        attempt.trust_score = trust_decision.trust_score
        attempt.trust_reasons_json = trust_decision.reasons
        contact_point = await ensure_email_contact_point(
            db,
            dealer=dealer,
            email_address=result.contact_email.value,
            label=result.contact_email.label or "sales",
            contact_role=result.contact_email.label or "sales",
            route_priority=5
            if result.contact_email.source_type == "chat_response"
            else 8,
            score=result.contact_email.confidence,
            discovery_source=result.contact_email.source_type,
            metadata_json={
                "source_url": result.contact_email.source_url,
                "bootstrap_eligible": trust_decision.should_bootstrap,
                "trust_score": trust_decision.trust_score,
                "trust_reasons": trust_decision.reasons,
                **(result.contact_email.metadata or {}),
            },
        )
        attempt.contact_point_id = contact_point.id
        attempt.status = CONTACT_DISCOVERY_FOUND_EMAIL
        dealer.contact_email = (contact_point.contact_value or "").strip().lower()
        evidence_result = await db.execute(
            select(ContactEvidence).where(
                ContactEvidence.contact_discovery_attempt_id == attempt.id
            )
        )
        for evidence in evidence_result.scalars().all():
            if evidence.dealer_contact_point_id is None:
                evidence.dealer_contact_point_id = contact_point.id
        if trust_decision.should_bootstrap:
            (
                conversation,
                draft,
                auto_sent,
                send_error,
                created_draft,
            ) = await bootstrap_email_from_contact_discovery(
                db,
                request=request,
                vehicle_request=vehicle_request,
                dealer=dealer,
                contact_point=contact_point,
                auto_send_email=run_request.auto_send_email,
            )
            attempt.bootstrap_status = (
                "bootstrapped" if created_draft else "existing_conversation_reused"
            )
            attempt.bootstrap_decision_reason = "trusted_domain_match"
            increment_metric("contact_discovery.bootstrap_success")
        else:
            attempt.bootstrap_status = "discovered_only"
            attempt.bootstrap_decision_reason = f"trust_score_below_threshold:{trust_decision.trust_score:.2f}<{contact_discovery_trust_threshold():.2f}"
            increment_metric("contact_discovery.discovered_only")
        await record_request_audit_event(
            db,
            request,
            event_type="contact_discovery.succeeded",
            entity_type="contact_discovery_attempt",
            entity_id=str(attempt.id),
            payload={
                "dealer_id": dealer.id,
                "vehicle_request_id": vehicle_request.id,
                "contact_point_id": contact_point.id,
                "conversation_id": conversation.id
                if conversation is not None
                else None,
                "auto_sent": auto_sent,
                "bootstrap_status": attempt.bootstrap_status,
                "trust_score": attempt.trust_score,
            },
        )
        if result.discovery_channel == "page_scan":
            increment_metric("contact_discovery.page_scan_success")
        else:
            increment_metric("contact_discovery.chat_success")
    elif result.status == CONTACT_DISCOVERY_CHAT_ENGAGED:
        attempt.status = result.status
        attempt.bootstrap_status = "chat_only"
        attempt.bootstrap_decision_reason = (
            result.failure_reason or "chat_engaged_waiting_manual_review"
        )
        increment_metric("contact_discovery.chat_engaged")
        await record_request_audit_event(
            db,
            request,
            event_type="contact_discovery.chat_engaged",
            entity_type="contact_discovery_attempt",
            entity_id=str(attempt.id),
            payload={
                "dealer_id": dealer.id,
                "vehicle_request_id": vehicle_request.id,
                "status": result.status,
                "summary": (result.metrics_json or {}).get("workflow_summary"),
            },
        )
    else:
        attempt.status = result.status
        if phone_contact_point is not None:
            attempt.contact_point_id = phone_contact_point.id
            contact_point = phone_contact_point
            attempt.bootstrap_status = "sms_ready"
            attempt.bootstrap_decision_reason = "dealer_phone_captured"
        else:
            attempt.bootstrap_status = "not_bootstrapped"
            attempt.bootstrap_decision_reason = result.failure_reason
        increment_metric(f"contact_discovery.{result.status}")
        if result.status == CONTACT_DISCOVERY_CAPTCHA_BLOCKED:
            increment_metric("contact_discovery.captcha_blocks")
        elif result.status == CONTACT_DISCOVERY_REQUIRES_LOGIN:
            increment_metric("contact_discovery.login_required")
        elif result.status == CONTACT_DISCOVERY_WIDGET_LOAD_TIMEOUT:
            increment_metric("contact_discovery.timeouts")
        await record_request_audit_event(
            db,
            request,
            event_type="contact_discovery.failed",
            entity_type="contact_discovery_attempt",
            entity_id=str(attempt.id),
            payload={
                "dealer_id": dealer.id,
                "vehicle_request_id": vehicle_request.id,
                "status": result.status,
                "failure_reason": result.failure_reason,
            },
        )
    if phone_contact_point is not None:
        await record_request_audit_event(
            db,
            request,
            event_type="contact_discovery.phone_captured",
            entity_type="contact_discovery_attempt",
            entity_id=str(attempt.id),
            payload={
                "dealer_id": dealer.id,
                "vehicle_request_id": vehicle_request.id,
                "contact_point_id": phone_contact_point.id,
                "phone_number": phone_contact_point.contact_value,
                "candidate_count": len(discovered_phone_candidates),
            },
        )
    attempt.finished_at = utc_now()
    await db.commit()
    log_contact_discovery_event(
        "contact_discovery.run_summary",
        dealer_id=dealer.id,
        vehicle_request_id=vehicle_request.id,
        status=attempt.status,
        discovery_channel=attempt.discovery_channel,
        bootstrap_status=attempt.bootstrap_status,
        trust_score=attempt.trust_score,
        auto_sent=auto_sent,
        metrics=attempt.metrics_json,
        failure_reason=attempt.failure_reason,
    )
    return {
        "attempt": await serialize_contact_discovery_attempt(db, attempt),
        "contact_point": serialize_dealer_contact_point(contact_point)
        if contact_point is not None
        else None,
        "conversation": await serialize_conversation(db, conversation)
        if conversation is not None
        else None,
        "draft_message": await serialize_message(db, draft)
        if draft is not None
        else None,
        "auto_sent": auto_sent,
        "send_error": send_error,
        "reused_cooldown": False,
    }


async def run_contact_discovery_queue_iteration(
    db: AsyncSession,
    *,
    request: Request | None,
    max_runs: int,
) -> dict[str, Any]:
    if not contact_discovery_chat_first_enabled():
        return {
            "queued_candidates": 0,
            "runs_started": 0,
            "bootstrapped": 0,
            "auto_sent": 0,
            "fallback_bootstrapped": 0,
            "fallback_auto_sent": 0,
            "failures": 0,
            "reason": "chat_first_disabled",
        }

    candidates = await load_pending_contact_discovery_candidates(
        db, max_candidates=max_runs
    )
    if not candidates:
        return {
            "queued_candidates": 0,
            "runs_started": 0,
            "bootstrapped": 0,
            "auto_sent": 0,
            "fallback_bootstrapped": 0,
            "fallback_auto_sent": 0,
            "failures": 0,
        }

    runs_started = 0
    bootstrapped = 0
    auto_sent = 0
    failures = 0
    request_ids_to_reconcile: set[int] = set()

    for candidate in candidates:
        rerun = ContactDiscoveryRunRequest(
            buyer_id=candidate.buyer.id,
            vehicle_request_id=candidate.vehicle_request.id,
            entry_url=candidate.entry_url,
            force_refresh=False,
            auto_send_email=True,
        )
        try:
            result = await execute_contact_discovery_run(
                db,
                request=request,
                buyer=candidate.buyer,
                vehicle_request=candidate.vehicle_request,
                dealer=candidate.dealer,
                run_request=rerun,
            )
            runs_started += 1
            request_ids_to_reconcile.add(candidate.vehicle_request.id)
            if result.get("conversation") is not None:
                bootstrapped += 1
            if result.get("auto_sent"):
                auto_sent += 1
            attempt_payload = result.get("attempt") or {}
            attempt_status = str(attempt_payload.get("status") or "").strip().lower()
            if attempt_status in CONTACT_DISCOVERY_FAILURE_STATUSES:
                failures += 1
        except HTTPException as exc:
            failures += 1
            await record_request_audit_event(
                db,
                request,
                event_type="contact_discovery.auto_run_failed",
                entity_type="vehicle_request",
                entity_id=str(candidate.vehicle_request.id),
                payload={
                    "dealer_id": candidate.dealer.id,
                    "dealer_name": candidate.dealer.rooftop_name,
                    "entry_url": candidate.entry_url,
                    "queue_reason": candidate.queue_reason,
                    "error": exc.detail
                    if isinstance(exc.detail, str)
                    else str(exc.detail),
                },
            )
            await db.commit()
        except Exception:
            failures += 1
            logger.exception(
                "Automatic contact discovery run failed for request %s dealer %s",
                candidate.vehicle_request.id,
                candidate.dealer.id,
            )
            await record_request_audit_event(
                db,
                request,
                event_type="contact_discovery.auto_run_failed",
                entity_type="vehicle_request",
                entity_id=str(candidate.vehicle_request.id),
                payload={
                    "dealer_id": candidate.dealer.id,
                    "dealer_name": candidate.dealer.rooftop_name,
                    "entry_url": candidate.entry_url,
                    "queue_reason": candidate.queue_reason,
                    "error": "Unhandled contact discovery failure",
                },
            )
            await db.commit()

    fallback_bootstrapped = 0
    fallback_auto_sent = 0
    vehicle_requests_by_id = await load_vehicle_requests_by_id(
        db, sorted(request_ids_to_reconcile)
    )
    for request_id in sorted(request_ids_to_reconcile):
        vehicle_request = vehicle_requests_by_id.get(request_id)
        if vehicle_request is None:
            continue
        newly_bootstrapped = await source_dealers_for_request(vehicle_request, db)
        fallback_bootstrapped += newly_bootstrapped
        if newly_bootstrapped > 0:
            fallback_auto_sent += await auto_send_bootstrapped_messages(
                db, request, request_id=request_id
            )

    await db.commit()
    return {
        "queued_candidates": len(candidates),
        "runs_started": runs_started,
        "bootstrapped": bootstrapped,
        "auto_sent": auto_sent,
        "fallback_bootstrapped": fallback_bootstrapped,
        "fallback_auto_sent": fallback_auto_sent,
        "failures": failures,
    }


@app.get("/api/dealers/{dealer_id}/contact-points")
async def get_dealer_contact_points(
    dealer_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    require_admin_operator(request)
    dealer = await db.get(Dealer, dealer_id)
    if dealer is None:
        raise HTTPException(status_code=404, detail="Dealer not found")
    contact_points = await seed_contact_points_for_dealer(db, dealer)
    await db.commit()
    return [serialize_dealer_contact_point(point) for point in contact_points]


@app.post("/api/dealers/{dealer_id}/contact-points/discover")
async def discover_dealer_contact_points(
    dealer_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    require_admin_operator(request)
    dealer = await db.get(Dealer, dealer_id)
    if dealer is None:
        raise HTTPException(status_code=404, detail="Dealer not found")

    existing_result = await db.execute(
        select(func.count(DealerContactPoint.id)).where(
            DealerContactPoint.dealer_id == dealer.id
        )
    )
    before_count = int(existing_result.scalar_one() or 0)
    contact_points = await seed_contact_points_for_dealer(db, dealer)
    after_count = len(contact_points)
    await record_request_audit_event(
        db,
        request,
        event_type="dealer.contact_points_discovered",
        entity_type="dealer",
        entity_id=str(dealer.id),
        payload={
            "contact_point_count": after_count,
            "new_points": max(after_count - before_count, 0),
        },
    )
    await db.commit()
    return {
        "dealer_id": dealer.id,
        "contact_point_count": after_count,
        "new_points": max(after_count - before_count, 0),
        "contact_points": [
            serialize_dealer_contact_point(point) for point in contact_points
        ],
    }


@app.post("/api/contact-discovery/dealers/{dealer_id}/run")
async def run_dealer_contact_discovery(
    dealer_id: int,
    run_request: ContactDiscoveryRunRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    vehicle_request = await ensure_request_access(
        db, request, run_request.vehicle_request_id
    )
    buyer = await db.get(Buyer, vehicle_request.buyer_id)
    if buyer is None:
        raise HTTPException(
            status_code=404, detail="Buyer not found for vehicle request"
        )
    if run_request.buyer_id is not None and run_request.buyer_id != buyer.id:
        raise HTTPException(
            status_code=403,
            detail="Contact discovery buyer does not match the vehicle request owner",
        )
    dealer = await db.get(Dealer, dealer_id)
    if dealer is None:
        raise HTTPException(status_code=404, detail="Dealer not found")
    return await execute_contact_discovery_run(
        db,
        request=request,
        buyer=buyer,
        vehicle_request=vehicle_request,
        dealer=dealer,
        run_request=run_request,
    )


@app.get("/api/contact-discovery/{attempt_id}")
async def get_contact_discovery_attempt(
    attempt_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    attempt = await db.get(ContactDiscoveryAttempt, attempt_id)
    if attempt is None:
        raise HTTPException(
            status_code=404, detail="Contact discovery attempt not found"
        )
    await ensure_request_access(db, request, attempt.vehicle_request_id)
    contact_point = (
        await db.get(DealerContactPoint, attempt.contact_point_id)
        if attempt.contact_point_id
        else None
    )
    return {
        "attempt": await serialize_contact_discovery_attempt(db, attempt),
        "contact_point": serialize_dealer_contact_point(contact_point)
        if contact_point is not None
        else None,
    }


@app.get("/api/contact-discovery/{attempt_id}/transcript")
async def get_contact_discovery_transcript(
    attempt_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    attempt = await db.get(ContactDiscoveryAttempt, attempt_id)
    if attempt is None:
        raise HTTPException(
            status_code=404, detail="Contact discovery attempt not found"
        )
    await ensure_request_access(db, request, attempt.vehicle_request_id)
    transcript_result = await db.execute(
        select(WebchatTranscript)
        .where(WebchatTranscript.contact_discovery_attempt_id == attempt.id)
        .order_by(WebchatTranscript.sequence_no.asc(), WebchatTranscript.id.asc())
    )
    return [
        serialize_webchat_transcript(item) for item in transcript_result.scalars().all()
    ]


@app.get("/api/contact-discovery/{attempt_id}/artifacts")
async def get_contact_discovery_artifacts(
    attempt_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    attempt = await db.get(ContactDiscoveryAttempt, attempt_id)
    if attempt is None:
        raise HTTPException(
            status_code=404, detail="Contact discovery attempt not found"
        )
    await ensure_request_access(db, request, attempt.vehicle_request_id)
    evidence_result = await db.execute(
        select(ContactEvidence)
        .where(
            ContactEvidence.contact_discovery_attempt_id == attempt.id,
            ContactEvidence.artifact_id.is_not(None),
        )
        .order_by(ContactEvidence.id.asc())
    )
    payload: list[dict[str, Any]] = []
    evidence_items = evidence_result.scalars().all()
    artifacts_by_id = await load_artifacts_by_id(
        db,
        [
            str(evidence.artifact_id)
            for evidence in evidence_items
            if evidence.artifact_id
        ],
    )
    quote_ids_by_artifact = await load_quote_ids_by_artifact_id(
        db, list(artifacts_by_id.keys())
    )
    for evidence in evidence_items:
        artifact = artifacts_by_id.get(evidence.artifact_id)
        if artifact is None:
            continue
        payload.append(
            {
                "evidence": serialize_contact_evidence(evidence),
                "artifact": await serialize_artifact(
                    db,
                    artifact,
                    quote_ids=quote_ids_by_artifact.get(artifact.id, []),
                ),
            }
        )
    return payload


@app.post("/api/contact-discovery/{attempt_id}/retry")
async def retry_contact_discovery_attempt(
    attempt_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    attempt = await db.get(ContactDiscoveryAttempt, attempt_id)
    if attempt is None:
        raise HTTPException(
            status_code=404, detail="Contact discovery attempt not found"
        )
    vehicle_request = await ensure_request_access(
        db, request, attempt.vehicle_request_id
    )
    buyer = await db.get(Buyer, attempt.buyer_id)
    dealer = await db.get(Dealer, attempt.dealer_id)
    if buyer is None or dealer is None:
        raise HTTPException(
            status_code=404, detail="Contact discovery context is incomplete"
        )
    rerun = ContactDiscoveryRunRequest(
        buyer_id=buyer.id,
        vehicle_request_id=vehicle_request.id,
        entry_url=attempt.entry_url,
        force_refresh=True,
        auto_send_email=True,
    )
    return await execute_contact_discovery_run(
        db,
        request=request,
        buyer=buyer,
        vehicle_request=vehicle_request,
        dealer=dealer,
        run_request=rerun,
    )


@app.post("/api/contact-discovery/{attempt_id}/bootstrap-email")
async def bootstrap_contact_discovery_email(
    attempt_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    attempt = await db.get(ContactDiscoveryAttempt, attempt_id)
    if attempt is None:
        raise HTTPException(
            status_code=404, detail="Contact discovery attempt not found"
        )
    vehicle_request = await ensure_request_access(
        db, request, attempt.vehicle_request_id
    )
    dealer = await db.get(Dealer, attempt.dealer_id)
    contact_point = (
        await db.get(DealerContactPoint, attempt.contact_point_id)
        if attempt.contact_point_id
        else None
    )
    if dealer is None or contact_point is None:
        raise HTTPException(
            status_code=400,
            detail="Contact discovery attempt does not have a usable contact point",
        )
    trust_decision = evaluate_email_trust(
        email_address=contact_point.contact_value,
        dealer_domain=dealer.primary_domain,
        rooftop_name=dealer.rooftop_name,
        source_type=contact_point.discovery_source,
    )
    attempt.trust_score = trust_decision.trust_score
    attempt.trust_reasons_json = trust_decision.reasons
    contact_point.metadata_json = {
        **(contact_point.metadata_json or {}),
        "bootstrap_eligible": trust_decision.should_bootstrap,
        "trust_score": trust_decision.trust_score,
        "trust_reasons": trust_decision.reasons,
    }
    if not trust_decision.should_bootstrap:
        attempt.bootstrap_status = "discovered_only"
        attempt.bootstrap_decision_reason = f"manual_bootstrap_blocked:trust_score_below_threshold:{trust_decision.trust_score:.2f}<{contact_discovery_trust_threshold():.2f}"
        await db.commit()
        raise HTTPException(
            status_code=409,
            detail="Discovered contact point did not meet trust requirements for email bootstrap",
        )
    (
        conversation,
        draft,
        auto_sent,
        send_error,
        created_draft,
    ) = await bootstrap_email_from_contact_discovery(
        db,
        request=request,
        vehicle_request=vehicle_request,
        dealer=dealer,
        contact_point=contact_point,
        auto_send_email=True,
    )
    attempt.bootstrap_status = (
        "bootstrapped_manual" if created_draft else "existing_conversation_reused"
    )
    attempt.bootstrap_decision_reason = "manual_bootstrap_approved"
    increment_metric("contact_discovery.bootstrap_success")
    await record_request_audit_event(
        db,
        request,
        event_type="contact_discovery.email_bootstrapped",
        entity_type="contact_discovery_attempt",
        entity_id=str(attempt.id),
        payload={
            "dealer_id": dealer.id,
            "contact_point_id": contact_point.id,
            "conversation_id": conversation.id,
            "auto_sent": auto_sent,
            "bootstrap_status": attempt.bootstrap_status,
            "trust_score": attempt.trust_score,
        },
    )
    await db.commit()
    return {
        "attempt": await serialize_contact_discovery_attempt(db, attempt),
        "contact_point": serialize_dealer_contact_point(contact_point),
        "conversation": await serialize_conversation(db, conversation),
        "draft_message": await serialize_message(db, draft),
        "auto_sent": auto_sent,
        "send_error": send_error,
    }


@app.get("/api/admin/contact-discovery/metrics")
async def get_contact_discovery_metrics(request: Request) -> dict[str, Any]:
    require_admin_operator(request)
    return {
        "metrics": metric_snapshot(),
        "kill_switch_enabled": contact_discovery_kill_switch_enabled(),
        "chat_fallback_enabled": contact_discovery_chat_fallback_enabled(),
        "rep_chat_enabled": contact_discovery_rep_chat_enabled(),
        "max_chat_turns": contact_discovery_max_chat_turns(),
        "canary_enabled": contact_discovery_canary_enabled(),
    }


@app.get("/api/admin/webform-recipes")
async def list_webform_recipes(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    require_admin_operator(request)
    recipe_result = await db.execute(
        select(WebformRecipe).order_by(
            WebformRecipe.active.desc(), WebformRecipe.id.desc()
        )
    )
    return [
        serialize_webform_recipe(recipe) for recipe in recipe_result.scalars().all()
    ]


@app.post("/api/admin/webform-recipes")
async def create_webform_recipe(
    req: WebformRecipeCreate,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    require_admin_operator(request)
    recipe = WebformRecipe(
        dealer_id=req.dealer_id,
        dealer_domain=(req.dealer_domain or "").strip().lower() or None,
        form_url=req.form_url.strip(),
        version_label=req.version_label.strip(),
        recipe_json=req.recipe_json,
        active=req.active,
    )
    db.add(recipe)
    await db.flush()
    await record_request_audit_event(
        db,
        request,
        event_type="webform_recipe.created",
        entity_type="webform_recipe",
        entity_id=str(recipe.id),
        payload={
            "dealer_id": recipe.dealer_id,
            "dealer_domain": recipe.dealer_domain,
            "form_url": recipe.form_url,
        },
    )
    await db.commit()
    return serialize_webform_recipe(recipe)


@app.post("/api/conversations/{conversation_id}/route-strategy/select")
async def select_conversation_route_strategy(
    conversation_id: int,
    req: RouteStrategySelectRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    conversation = await db.get(Conversation, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    await ensure_request_access(db, request, conversation.vehicle_request_id)
    dealer = await db.get(Dealer, conversation.dealer_id)
    if dealer is None:
        raise HTTPException(status_code=404, detail="Dealer not found")
    try:
        strategy, contact_point = await select_route_strategy(
            db,
            conversation=conversation,
            dealer=dealer,
            preferred_channel=(req.preferred_channel or "").strip().lower() or None,
            force_contact_point_id=req.force_contact_point_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    await record_request_audit_event(
        db,
        request,
        event_type="route_strategy.selected",
        entity_type="conversation",
        entity_id=str(conversation.id),
        payload={
            "strategy_id": strategy.id,
            "contact_point_id": contact_point.id,
            "channel": strategy.channel,
            "score": strategy.score,
        },
    )
    await db.commit()
    return {
        "strategy": serialize_route_strategy(strategy),
        "contact_point": serialize_dealer_contact_point(contact_point),
    }


@app.post("/api/conversations/{conversation_id}/webform/prepare")
async def prepare_conversation_webform(
    conversation_id: int,
    req: WebformPrepareRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    conversation = await db.get(Conversation, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    await ensure_request_access(db, request, conversation.vehicle_request_id)

    try:
        attempt, contact_point, recipe = await prepare_webform_attempt_record(
            db,
            conversation=conversation,
            contact_point_id=req.contact_point_id,
            recipe_id=req.recipe_id,
            fields_json=req.fields_json,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    await record_request_audit_event(
        db,
        request,
        event_type="webform_attempt.prepared",
        entity_type="webform_attempt",
        entity_id=str(attempt.id),
        payload={
            "conversation_id": conversation.id,
            "contact_point_id": contact_point.id,
            "recipe_id": recipe.id if recipe else None,
        },
    )
    await db.commit()
    return {
        "attempt": await serialize_webform_attempt(db, attempt),
        "contact_point": serialize_dealer_contact_point(contact_point),
        "recipe": serialize_webform_recipe(recipe) if recipe is not None else None,
    }


@app.post("/api/conversations/{conversation_id}/webform/submit")
async def submit_conversation_webform(
    conversation_id: int,
    req: WebformSubmitRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    conversation = await db.get(Conversation, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    await ensure_request_access(db, request, conversation.vehicle_request_id)

    try:
        attempt, contact_point, recipe = await prepare_webform_attempt_record(
            db,
            conversation=conversation,
            contact_point_id=req.contact_point_id,
            recipe_id=req.recipe_id,
            fields_json=req.fields_json,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    request_payload = attempt.request_payload_json or {}
    try:
        execution = await execute_webform_recipe(
            target_url=str(request_payload.get("target_url") or ""),
            recipe_json=recipe.recipe_json if recipe is not None else {},
            fields=request_payload.get("fields") or {},
        )
    except RuntimeError as exc:
        attempt.status = "failed"
        attempt.result_json = {"error": str(exc)}
        await record_request_audit_event(
            db,
            request,
            event_type="webform_attempt.failed",
            entity_type="webform_attempt",
            entity_id=str(attempt.id),
            payload={"conversation_id": conversation.id, "error": str(exc)},
        )
        await db.commit()
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    attempt.status = execution.status
    attempt.result_json = execution.result_json
    attempt.submitted_at = utc_now()
    if execution.screenshot_bytes:
        screenshot_artifact = await persist_blob_artifact(
            db,
            filename=f"webform-attempt-{attempt.id}.png",
            content_type="image/png",
            blob_bytes=execution.screenshot_bytes,
            vehicle_request_id=conversation.vehicle_request_id,
            conversation_id=conversation.id,
            uploaded_by_email=request_actor_email(request),
        )
        attempt.screenshot_artifact_id = screenshot_artifact.id
        db.add(
            ContactEvidence(
                conversation_id=conversation.id,
                dealer_contact_point_id=contact_point.id,
                webform_attempt_id=attempt.id,
                artifact_id=screenshot_artifact.id,
                evidence_type="webform_screenshot",
                payload_json={"artifact_id": screenshot_artifact.id},
            )
        )
    if execution.dom_html:
        dom_artifact = await persist_blob_artifact(
            db,
            filename=f"webform-attempt-{attempt.id}.html",
            content_type="text/html",
            blob_bytes=execution.dom_html.encode("utf-8"),
            vehicle_request_id=conversation.vehicle_request_id,
            conversation_id=conversation.id,
            uploaded_by_email=request_actor_email(request),
        )
        attempt.dom_artifact_id = dom_artifact.id
        db.add(
            ContactEvidence(
                conversation_id=conversation.id,
                dealer_contact_point_id=contact_point.id,
                webform_attempt_id=attempt.id,
                artifact_id=dom_artifact.id,
                evidence_type="webform_dom",
                payload_json={"artifact_id": dom_artifact.id},
            )
        )

    await record_request_audit_event(
        db,
        request,
        event_type="webform_attempt.submitted",
        entity_type="webform_attempt",
        entity_id=str(attempt.id),
        payload={
            "conversation_id": conversation.id,
            "contact_point_id": contact_point.id,
            "recipe_id": recipe.id if recipe else None,
            "status": attempt.status,
        },
    )
    await db.commit()
    return {
        "attempt": await serialize_webform_attempt(db, attempt),
        "contact_point": serialize_dealer_contact_point(contact_point),
        "recipe": serialize_webform_recipe(recipe) if recipe is not None else None,
    }


@app.get("/api/webform-attempts/{attempt_id}")
async def get_webform_attempt(
    attempt_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    attempt = await db.get(WebformAttempt, attempt_id)
    if attempt is None:
        raise HTTPException(status_code=404, detail="Webform attempt not found")
    conversation = await db.get(Conversation, attempt.conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    await ensure_request_access(db, request, conversation.vehicle_request_id)
    return await serialize_webform_attempt(db, attempt)


@app.post("/api/conversations/{conversation_id}/masked-number/allocate")
async def allocate_conversation_masked_number(
    conversation_id: int,
    req: MaskedNumberAllocateRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    conversation = await db.get(Conversation, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    await ensure_request_access(db, request, conversation.vehicle_request_id)
    dealer = (
        await db.get(Dealer, conversation.dealer_id) if conversation.dealer_id else None
    )

    try:
        binding, state = await allocate_masked_number_binding(
            db,
            conversation=conversation,
            dealer=dealer,
            buyer_id=conversation.buyer_id,
            dealer_phone=req.dealer_phone,
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    await record_request_audit_event(
        db,
        request,
        event_type="sms_bridge.binding_allocated",
        entity_type="conversation",
        entity_id=str(conversation.id),
        payload={
            "binding_id": binding.id,
            "masked_number": binding.phone_number,
            "dealer_phone": binding.external_number,
        },
    )
    await db.commit()
    return {
        "conversation_id": conversation.id,
        "binding": serialize_masked_number_binding(binding),
        "state": serialize_sms_bridge_state(state),
    }


@app.post("/api/conversations/{conversation_id}/masked-number/release")
async def release_conversation_masked_number(
    conversation_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    conversation = await db.get(Conversation, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    await ensure_request_access(db, request, conversation.vehicle_request_id)
    binding, state = await release_masked_number_binding(db, conversation=conversation)
    await record_request_audit_event(
        db,
        request,
        event_type="sms_bridge.binding_released",
        entity_type="conversation",
        entity_id=str(conversation.id),
        payload={"binding_id": binding.id if binding else None},
    )
    await db.commit()
    return {
        "conversation_id": conversation.id,
        "binding": serialize_masked_number_binding(binding)
        if binding is not None
        else None,
        "state": serialize_sms_bridge_state(state) if state is not None else None,
    }


@app.get("/api/conversations/{conversation_id}/sms-bridge")
async def get_conversation_sms_bridge(
    conversation_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    conversation = await db.get(Conversation, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    await ensure_request_access(db, request, conversation.vehicle_request_id)
    return await load_sms_bridge_payload(db, conversation)


@app.post("/api/conversations/{conversation_id}/handoff/bootstrap-email")
async def bootstrap_conversation_email_handoff(
    conversation_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    conversation = await db.get(Conversation, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    await ensure_request_access(db, request, conversation.vehicle_request_id)
    dealer = await db.get(Dealer, conversation.dealer_id)
    vehicle_request = await db.get(VehicleRequest, conversation.vehicle_request_id)
    if dealer is None or vehicle_request is None:
        raise HTTPException(
            status_code=404, detail="Conversation context is incomplete"
        )
    try:
        state, draft = await bootstrap_email_handoff_from_bridge(
            db,
            conversation=conversation,
            dealer=dealer,
            vehicle_request=vehicle_request,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    await record_request_audit_event(
        db,
        request,
        event_type="sms_bridge.email_bootstrapped",
        entity_type="conversation",
        entity_id=str(conversation.id),
        payload={"email": conversation.dealer_email, "message_id": draft.id},
    )
    await db.commit()
    return {
        "conversation_id": conversation.id,
        "state": serialize_sms_bridge_state(state),
        "draft_message": await serialize_message(db, draft),
    }


@app.get("/api/compare-board")
async def get_compare_board(
    request: Request, db: AsyncSession = Depends(get_db)
) -> list[dict[str, Any]]:
    buyer = await current_buyer(request, db)
    operator_session = buyer is None and has_operator_session(request)
    request_query = (
        select(VehicleRequest)
        .where(
            VehicleRequest.status.notin_(
                [RequestStatus.COMPLETED, RequestStatus.ABANDONED]
            )
        )
        .order_by(VehicleRequest.updated_at.desc(), VehicleRequest.id.desc())
    )
    if buyer is not None:
        request_query = request_query.where(VehicleRequest.buyer_id == buyer.id)

    request_result = await db.execute(request_query)
    rows: list[dict[str, Any]] = []
    for vehicle_request in request_result.scalars().all():
        if operator_session:
            buyer_record = (
                await db.get(Buyer, vehicle_request.buyer_id)
                if vehicle_request.buyer_id
                else None
            )
            if is_internal_buyer_record(buyer_record):
                continue
        rows.extend(await build_compare_rows(db, vehicle_request))
    rows.sort(key=lambda row: row["clean_otd"] or float("inf"))
    if rows:
        best_clean = rows[0]["clean_otd"]
        for row in rows:
            row["delta_to_best"] = round(row["clean_otd"] - best_clean, 2)
    return rows


@app.post("/api/uploads")
async def upload_artifact(
    request: Request,
    file: UploadFile = File(...),
    vehicle_request_id: int | None = Form(default=None),
    conversation_id: int | None = Form(default=None),
    parse_quote: bool = Form(default=True),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    file_bytes = await file.read()
    if not file_bytes:
        raise HTTPException(status_code=400, detail="Uploaded file is empty")
    if len(file_bytes) > artifact_size_limit_bytes():
        raise HTTPException(
            status_code=413, detail="Artifact exceeds configured size limit"
        )

    buyer = await require_buyer(request, db)
    conversation: Conversation | None = None
    if conversation_id is not None:
        conversation = await db.get(Conversation, conversation_id)
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        if (
            vehicle_request_id is not None
            and conversation.vehicle_request_id != vehicle_request_id
        ):
            raise HTTPException(
                status_code=400,
                detail="Conversation does not belong to the supplied request",
            )
        vehicle_request_id = conversation.vehicle_request_id

    if vehicle_request_id is None:
        raise HTTPException(
            status_code=400,
            detail="Vehicle request is required for buyer quote uploads",
        )

    vehicle_request = await ensure_request_access(db, request, vehicle_request_id)
    if parse_quote:
        await require_package_entitlement(
            db,
            buyer_id=buyer.id,
            capability=CAPABILITY_DOCUMENT_SCAN,
            vehicle_request_id=vehicle_request.id,
        )

    prepared = prepare_artifact(
        filename=file.filename or "upload.bin",
        content_type=file.content_type,
        blob_bytes=file_bytes,
    )
    actor_email = (
        request.headers.get(OPERATOR_EMAIL_HEADER, "").strip().lower()
        or request.headers.get(BUYER_EMAIL_HEADER, "").strip().lower()
        or buyer.email
        or None
    )

    artifact = Artifact(
        id=prepared.artifact_id,
        buyer_id=buyer.id,
        vehicle_request_id=vehicle_request_id,
        conversation_id=conversation_id,
        filename=prepared.filename,
        content_type=prepared.content_type,
        size_bytes=prepared.size_bytes,
        sha256=prepared.sha256,
        extracted_text=prepared.extracted_text,
        uploaded_by_email=actor_email,
        storage_key=prepared.artifact_id,
        artifact_type=infer_artifact_type(prepared.filename, prepared.content_type),
        status="uploaded",
        blob_bytes=persist_artifact_blob(prepared.artifact_id, prepared.blob_bytes),
    )
    db.add(artifact)
    await db.flush()
    if parse_quote:
        await consume_package_entitlement(
            db,
            buyer_id=buyer.id,
            capability=CAPABILITY_DOCUMENT_SCAN,
            idempotency_key=f"document_scan:artifact:{artifact.id}",
            vehicle_request_id=vehicle_request.id,
            resource_type="artifact",
            resource_id=str(artifact.id),
        )

    created_quote: Quote | None = None
    parsed_quote: QuoteParseResult | None = None
    if parse_quote and prepared.extracted_text:
        if conversation is None:
            conversation, _dealer = await create_upload_quote_conversation(
                db,
                buyer=buyer,
                vehicle_request=vehicle_request,
            )
            artifact.conversation_id = conversation.id
        await record_request_audit_event(
            db,
            request,
            event_type="quote_parse_requested",
            entity_type="artifact",
            entity_id=artifact.id,
            payload={"vehicle_request_id": vehicle_request.id, "buyer_id": buyer.id},
        )
        created_quote, parsed_quote = await parse_and_persist_quote_result(
            db,
            conversation=conversation,
            raw_text=prepared.extracted_text,
            source_artifact_id=artifact.id,
        )
        artifact.status = "parsed" if created_quote is not None else "failed"

    await record_request_audit_event(
        db,
        request,
        event_type="artifact.uploaded",
        entity_type="artifact",
        entity_id=artifact.id,
        payload={
            "vehicle_request_id": artifact.vehicle_request_id,
            "conversation_id": artifact.conversation_id,
            "filename": artifact.filename,
            "content_type": artifact.content_type,
            "size_bytes": artifact.size_bytes,
            "quote_id": created_quote.id if created_quote else None,
        },
    )
    await record_request_audit_event(
        db,
        request,
        event_type="upload_created",
        entity_type="upload_artifact",
        entity_id=artifact.id,
        payload={
            "buyer_id": buyer.id,
            "vehicle_request_id": artifact.vehicle_request_id,
            "conversation_id": artifact.conversation_id,
            "filename": artifact.filename,
            "content_type": artifact.content_type,
            "size_bytes": artifact.size_bytes,
            "artifact_type": artifact.artifact_type,
            "status": artifact.status,
        },
    )
    if created_quote is not None:
        await record_request_audit_event(
            db,
            request,
            event_type="quote.ingested",
            entity_type="quote",
            entity_id=str(created_quote.id),
            payload={
                "conversation_id": conversation.id if conversation else None,
                "dealer_id": conversation.dealer_id if conversation else None,
                "source_artifact_id": artifact.id,
                "out_the_door_total": created_quote.out_the_door_total,
                "clean_out_the_door_total": created_quote.clean_out_the_door_total,
                "parse_confidence": created_quote.parse_confidence,
            },
        )
        await record_request_audit_event(
            db,
            request,
            event_type="quote_parsed",
            entity_type="quote",
            entity_id=str(created_quote.id),
            payload={
                "buyer_id": buyer.id,
                "vehicle_request_id": vehicle_request.id,
                "conversation_id": conversation.id if conversation else None,
                "source_artifact_id": artifact.id,
                "out_the_door_total": created_quote.out_the_door_total,
                "parse_confidence": created_quote.parse_confidence,
                "needs_clarification": bool(parsed_quote and parsed_quote.is_ambiguous),
            },
        )

    await db.commit()
    await db.refresh(artifact)
    return {
        "artifact": await serialize_artifact(db, artifact),
        "quote": await serialize_quote(db, created_quote) if created_quote else None,
    }


@app.post("/api/quotes/parse")
async def parse_quote(
    req: ParseRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    if req.raw_text is not None and req.upload_artifact_id is None:
        parsed = await parse_quote_text(req.raw_text)
        return parsed.model_dump(mode="json")

    if not req.upload_artifact_id:
        raise HTTPException(status_code=400, detail="upload_artifact_id is required")

    artifact = await ensure_artifact_access(db, request, req.upload_artifact_id)
    buyer = await require_buyer(request, db)
    vehicle_request = await ensure_request_access(
        db, request, artifact.vehicle_request_id
    )
    await require_package_entitlement(
        db,
        buyer_id=buyer.id,
        capability=CAPABILITY_DOCUMENT_SCAN,
        vehicle_request_id=vehicle_request.id,
    )
    await consume_package_entitlement(
        db,
        buyer_id=buyer.id,
        capability=CAPABILITY_DOCUMENT_SCAN,
        idempotency_key=f"document_scan:artifact:{artifact.id}",
        vehicle_request_id=vehicle_request.id,
        resource_type="artifact",
        resource_id=str(artifact.id),
    )

    conversation: Conversation | None = None
    if req.conversation_id is not None:
        conversation = await db.get(Conversation, req.conversation_id)
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        if (
            conversation.vehicle_request_id != vehicle_request.id
            or conversation.buyer_id != buyer.id
        ):
            raise HTTPException(status_code=404, detail="Conversation not found")
    elif artifact.conversation_id is not None:
        conversation = await db.get(Conversation, artifact.conversation_id)
        if conversation is not None and (
            conversation.vehicle_request_id != vehicle_request.id
            or conversation.buyer_id != buyer.id
        ):
            raise HTTPException(status_code=404, detail="Conversation not found")

    if conversation is None:
        conversation, _dealer = await create_upload_quote_conversation(
            db,
            buyer=buyer,
            vehicle_request=vehicle_request,
            dealer_id=req.dealer_id,
        )
        artifact.conversation_id = conversation.id

    source_text = (
        artifact.extracted_text or f"Uploaded quote artifact {artifact.filename}"
    )
    await record_request_audit_event(
        db,
        request,
        event_type="quote_parse_requested",
        entity_type="artifact",
        entity_id=artifact.id,
        payload={"buyer_id": buyer.id, "vehicle_request_id": vehicle_request.id},
    )
    created_quote, parsed = await parse_and_persist_quote_result(
        db,
        conversation=conversation,
        raw_text=source_text,
        source_artifact_id=artifact.id,
    )
    if created_quote is None:
        artifact.status = "failed"
        await record_request_audit_event(
            db,
            request,
            event_type="quote_parse_failed",
            entity_type="artifact",
            entity_id=artifact.id,
            payload={
                "buyer_id": buyer.id,
                "vehicle_request_id": vehicle_request.id,
                "parse_confidence": parsed.parse_confidence
                if parsed is not None
                else None,
            },
        )
        await db.commit()
        raise HTTPException(
            status_code=422,
            detail="Quote parser could not normalize a total OTD from this artifact",
        )

    artifact.status = "parsed"
    await record_request_audit_event(
        db,
        request,
        event_type="quote_parsed",
        entity_type="quote",
        entity_id=str(created_quote.id),
        payload={
            "buyer_id": buyer.id,
            "vehicle_request_id": vehicle_request.id,
            "conversation_id": conversation.id,
            "source_artifact_id": artifact.id,
            "out_the_door_total": created_quote.out_the_door_total,
            "parse_confidence": created_quote.parse_confidence,
            "needs_clarification": bool(parsed and parsed.is_ambiguous),
        },
    )
    await db.commit()
    await db.refresh(created_quote)
    normalized = await serialize_normalized_quote(db, created_quote)
    return {
        "quote": normalized,
        "normalized_quote": normalized,
        "artifact": await serialize_artifact(db, artifact),
    }


@app.get("/api/quotes/{quote_id}")
async def get_quote_detail(
    quote_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    quote, _conversation, _vehicle_request = await ensure_quote_access(
        db, request, quote_id
    )
    return await serialize_normalized_quote(db, quote)


@app.post("/api/quotes/{quote_id}/verify")
async def verify_quote(
    quote_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    quote, _conversation, vehicle_request = await ensure_quote_access(
        db, request, quote_id
    )
    previous_status = (
        quote.status.value if hasattr(quote.status, "value") else str(quote.status)
    )
    quote.status = QuoteStatus.VERIFIED
    quote.needs_clarification = False
    quote.clarification_reason = None
    quote.updated_at = utc_now()
    if vehicle_request.status in {
        RequestStatus.QUOTE_PARSED,
        RequestStatus.AWAITING_QUOTES,
    }:
        vehicle_request.status = RequestStatus.QUOTE_VERIFIED
    await record_request_audit_event(
        db,
        request,
        event_type="quote_verified",
        entity_type="quote",
        entity_id=str(quote.id),
        payload={
            "buyer_id": vehicle_request.buyer_id,
            "vehicle_request_id": vehicle_request.id,
            "previous_status": previous_status,
        },
    )
    await record_product_event(
        db,
        event_name="quote_verified",
        actor_type="buyer",
        buyer_id=vehicle_request.buyer_id,
        vehicle_request_id=vehicle_request.id,
        entity_type="quote",
        entity_id=quote.id,
        source="buyer_workspace",
        route=request.url.path,
        properties={
            "previous_status": previous_status,
            "dealer_id": quote.dealer_id,
            "out_the_door_total": quote.out_the_door_total,
            "clean_out_the_door_total": quote.clean_out_the_door_total,
            "parse_confidence": quote.parse_confidence,
        },
    )
    await enqueue_new_quote_notification(
        db,
        quote=quote,
    )
    await db.commit()
    await db.refresh(quote)
    return await serialize_normalized_quote(db, quote)


@app.get("/api/policies")
async def get_policies(
    request: Request, db: AsyncSession = Depends(get_db)
) -> list[dict[str, Any]]:
    await require_buyer(request, db)
    return policy_service.describe_rules()


@app.post("/api/public/quote-audit", response_model=PublicQuoteAuditOut)
async def public_quote_audit(
    request: Request,
    raw_text: str | None = Form(default=None),
    vehicle_hint: str | None = Form(default=None),
    file: UploadFile | None = File(default=None),
    db: AsyncSession = Depends(get_db),
) -> PublicQuoteAuditOut:
    extracted_parts: list[str] = []
    source_kind = "text"
    source_filename: str | None = None
    artifact_id: str | None = None
    session_id = build_public_audit_session_id()

    await record_audit_event(
        db,
        actor_type="system",
        actor_id=request.client.host if request.client else "public",
        event_type="public_audit.started",
        entity_type="public_audit_session",
        entity_id=session_id,
        payload={
            "source_kind": source_kind,
            "vehicle_hint": vehicle_hint,
        },
    )
    await record_product_event(
        db,
        event_name="public_quote_audit_started",
        actor_type="system",
        anonymous_id=session_id,
        entity_type="public_audit_session",
        entity_id=session_id,
        source="public_quote_audit",
        route=request.url.path,
        properties={
            "pasted_text_present": bool(raw_text and raw_text.strip()),
            "upload_present": file is not None,
            "vehicle_hint_present": bool(vehicle_hint),
        },
    )

    if file is not None:
        file_bytes = await file.read()
        if not file_bytes:
            raise HTTPException(status_code=400, detail="Uploaded file is empty")
        if len(file_bytes) > artifact_size_limit_bytes():
            raise HTTPException(
                status_code=413, detail="Artifact exceeds configured size limit"
            )
        prepared = prepare_artifact(
            filename=file.filename or "quote-upload.bin",
            content_type=file.content_type,
            blob_bytes=file_bytes,
            enable_image_ocr=True,
        )
        source_filename = prepared.filename
        source_kind = prepared.content_type or "file"
        artifact = await persist_public_audit_artifact(db, prepared=prepared)
        artifact_id = artifact.id
        await record_audit_event(
            db,
            actor_type="system",
            actor_id=request.client.host if request.client else "public",
            event_type="public_audit.artifact_uploaded",
            entity_type="public_audit_session",
            entity_id=session_id,
            payload={
                "artifact_id": artifact.id,
                "filename": artifact.filename,
                "content_type": artifact.content_type,
                "size_bytes": artifact.size_bytes,
                "sha256": artifact.sha256,
            },
        )
        if prepared.extracted_text:
            extracted_parts.append(prepared.extracted_text)

    if raw_text and raw_text.strip():
        extracted_parts.append(raw_text.strip())

    combined_text = "\n\n".join(
        part.strip() for part in extracted_parts if part and part.strip()
    )
    if not combined_text:
        raise HTTPException(
            status_code=400,
            detail="Paste quote text or upload a PDF, screenshot, EML, HTML, or text file.",
        )

    audit = await build_public_quote_audit(
        raw_text=combined_text,
        source_kind=source_kind,
        source_filename=source_filename,
        vehicle_hint=vehicle_hint,
        audit_session_id=session_id,
    )
    snapshot_payload = audit.model_dump(mode="json")
    parse_event_type = (
        "public_audit.parse_low_confidence"
        if audit.confidence.tier == "low"
        else "public_audit.parse_succeeded"
    )
    await record_audit_event(
        db,
        actor_type="system",
        actor_id=request.client.host if request.client else "public",
        event_type=parse_event_type,
        entity_type="public_audit_session",
        entity_id=session_id,
        payload={
            "artifact_id": artifact_id,
            "snapshot": snapshot_payload,
        },
    )
    await record_product_event(
        db,
        event_name="public_quote_audit_completed",
        actor_type="system",
        anonymous_id=session_id,
        entity_type="public_audit_session",
        entity_id=session_id,
        source="public_quote_audit",
        route=request.url.path,
        properties={
            "artifact_present": artifact_id is not None,
            "source_kind": source_kind,
            "confidence_tier": audit.confidence.tier,
            "verdict": audit.verdict,
            "quoted_otd_present": audit.quoted_otd is not None,
            "clean_otd_present": audit.clean_otd is not None,
            "suspicious_flag_count": len(audit.suspicious_flags),
            "missing_line_count": len(audit.missing_lines),
        },
    )
    await record_audit_event(
        db,
        actor_type="system",
        actor_id=request.client.host if request.client else "public",
        event_type="public_audit.reply_generated",
        entity_type="public_audit_session",
        entity_id=session_id,
        payload={
            "artifact_id": artifact_id,
            "reply_subject": audit.recommended_reply.subject,
        },
    )
    if audit.clarification is not None:
        await record_audit_event(
            db,
            actor_type="system",
            actor_id=request.client.host if request.client else "public",
            event_type="public_audit.clarification_requested",
            entity_type="public_audit_session",
            entity_id=session_id,
            payload={
                "artifact_id": artifact_id,
                "question": audit.clarification.question,
                "fields_blocked": audit.clarification.fields_blocked,
            },
        )
        await record_product_event(
            db,
            event_name="public_quote_audit_needs_clarification",
            actor_type="system",
            anonymous_id=session_id,
            entity_type="public_audit_session",
            entity_id=session_id,
            source="public_quote_audit",
            route=request.url.path,
            properties={
                "confidence_tier": audit.confidence.tier,
                "fields_blocked": audit.clarification.fields_blocked,
                "missing_line_count": len(audit.missing_lines),
            },
        )

    dealer_signal_key = (
        re.sub(r"[^a-z0-9]+", "-", audit.dealer_name.lower()).strip("-")
        if audit.dealer_name
        else None
    )
    if dealer_signal_key:
        if audit.totals.doc_fee:
            await record_audit_event(
                db,
                actor_type="system",
                actor_id=request.client.host if request.client else "public",
                event_type="dealer_signal.doc_fee_observed",
                entity_type="dealer_signal",
                entity_id=dealer_signal_key,
                payload={
                    "dealer_name": audit.dealer_name,
                    "session_id": session_id,
                    "doc_fee": audit.totals.doc_fee,
                    "vehicle_hint": audit.vehicle_hint,
                },
            )
        for add_on in audit.add_ons:
            await record_audit_event(
                db,
                actor_type="system",
                actor_id=request.client.host if request.client else "public",
                event_type="dealer_signal.add_on_observed",
                entity_type="dealer_signal",
                entity_id=dealer_signal_key,
                payload={
                    "dealer_name": audit.dealer_name,
                    "session_id": session_id,
                    "label": add_on.label,
                    "amount": add_on.amount,
                    "mandatory": add_on.is_mandatory,
                    "suspicious": add_on.is_suspicious,
                    "vehicle_hint": audit.vehicle_hint,
                },
            )
        if any(flag.code == "finance_condition" for flag in audit.suspicious_flags):
            await record_audit_event(
                db,
                actor_type="system",
                actor_id=request.client.host if request.client else "public",
                event_type="dealer_signal.finance_condition_flagged",
                entity_type="dealer_signal",
                entity_id=dealer_signal_key,
                payload={
                    "dealer_name": audit.dealer_name,
                    "session_id": session_id,
                    "vehicle_hint": audit.vehicle_hint,
                },
            )
        if audit.missing_lines:
            await record_audit_event(
                db,
                actor_type="system",
                actor_id=request.client.host if request.client else "public",
                event_type="dealer_signal.quote_incomplete",
                entity_type="dealer_signal",
                entity_id=dealer_signal_key,
                payload={
                    "dealer_name": audit.dealer_name,
                    "session_id": session_id,
                    "missing_fields": [item.field for item in audit.missing_lines],
                    "vehicle_hint": audit.vehicle_hint,
                },
            )
        if audit.clean_otd is not None and not audit.suspicious_flags:
            await record_audit_event(
                db,
                actor_type="system",
                actor_id=request.client.host if request.client else "public",
                event_type="dealer_signal.clean_quote_observed",
                entity_type="dealer_signal",
                entity_id=dealer_signal_key,
                payload={
                    "dealer_name": audit.dealer_name,
                    "session_id": session_id,
                    "clean_otd": audit.clean_otd,
                    "quoted_otd": audit.quoted_otd,
                    "vehicle_hint": audit.vehicle_hint,
                },
            )

    await db.commit()
    return audit


@app.get("/api/public/quote-audit/{session_id}", response_model=PublicQuoteAuditOut)
async def get_public_quote_audit(
    session_id: str,
    db: AsyncSession = Depends(get_db),
) -> PublicQuoteAuditOut:
    audit = await load_public_audit_snapshot(db, session_id=session_id)
    if audit is None:
        raise HTTPException(status_code=404, detail="Public audit session not found")
    return audit


@app.post("/api/operator-auth/login")
async def operator_login(
    req: BuyerLoginRequest, db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    await sync_operator_users_from_env(db, commit=True)
    operator = await authenticate_operator_user(db, req.email, req.password)
    if not operator:
        raise HTTPException(status_code=401, detail="Invalid credentials")

    await record_audit_event(
        db,
        actor_type="operator",
        actor_id=operator.email,
        event_type="operator.login",
        entity_type="operator_user",
        entity_id=str(operator.id),
        payload={"actor_name": operator.name, "actor_role": operator.role},
    )
    await db.commit()
    return {
        "id": operator.id,
        "email": operator.email,
        "name": operator.name,
        "role": operator.role,
        "sessionVersion": int(operator.session_version or 1),
    }


@app.post("/api/operator-auth/logout")
async def operator_logout(
    req: OperatorLogoutRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    normalized_email = normalize_operator_email(req.email)
    if not normalized_email:
        raise HTTPException(status_code=400, detail="Email is required")

    result = await db.execute(
        select(OperatorUser).where(OperatorUser.email == normalized_email)
    )
    operator = result.scalar_one_or_none()
    asserted_email = request.headers.get(OPERATOR_EMAIL_HEADER, "").strip().lower()
    if asserted_email and asserted_email != normalized_email:
        raise HTTPException(status_code=403, detail="Operator session mismatch")
    if operator is not None:
        operator.session_version = int(operator.session_version or 1) + 1
    await record_audit_event(
        db,
        actor_type="operator",
        actor_id=normalized_email,
        event_type="operator.logout",
        entity_type="operator_user",
        entity_id=str(operator.id) if operator else normalized_email,
        payload={
            "actor_name": req.name or (operator.name if operator else normalized_email),
            "actor_role": req.role or (operator.role if operator else "operator"),
        },
    )
    await db.commit()
    return {"status": "ok"}


@app.get("/api/operator-users")
async def list_operator_users(
    request: Request, db: AsyncSession = Depends(get_db)
) -> list[dict[str, Any]]:
    require_admin_operator(request)
    result = await db.execute(
        select(OperatorUser).order_by(
            OperatorUser.created_at.asc(), OperatorUser.id.asc()
        )
    )
    return [serialize_operator_user(operator) for operator in result.scalars().all()]


@app.post("/api/operator-users")
async def create_operator_user(
    req: CreateOperatorUserRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    require_admin_operator(request)
    normalized_email = normalize_operator_email(req.email)
    if not normalized_email:
        raise HTTPException(status_code=400, detail="Email is required")

    existing_result = await db.execute(
        select(OperatorUser).where(OperatorUser.email == normalized_email)
    )
    if existing_result.scalar_one_or_none():
        raise HTTPException(status_code=409, detail="Operator already exists")

    operator = OperatorUser(
        email=normalized_email,
        name=req.name.strip() or normalized_email,
        role=req.role.strip().lower() or "operator",
        password_hash=hash_operator_password(req.password),
        active=True,
    )
    db.add(operator)
    await db.flush()
    await record_request_audit_event(
        db,
        request,
        event_type="operator_user.created",
        entity_type="operator_user",
        entity_id=str(operator.id),
        payload={
            "email": operator.email,
            "name": operator.name,
            "role": operator.role,
            "active": operator.active,
        },
    )
    await db.commit()
    await db.refresh(operator)
    return serialize_operator_user(operator)


@app.post("/api/operator-users/{operator_id}/status")
async def update_operator_user_status(
    operator_id: int,
    req: UpdateOperatorStatusRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    require_admin_operator(request)
    operator = await db.get(OperatorUser, operator_id)
    if not operator:
        raise HTTPException(status_code=404, detail="Operator not found")

    operator.active = req.active
    operator.session_version = int(operator.session_version or 1) + 1
    await record_request_audit_event(
        db,
        request,
        event_type="operator_user.status_updated",
        entity_type="operator_user",
        entity_id=str(operator.id),
        payload={"email": operator.email, "active": operator.active},
    )
    await db.commit()
    await db.refresh(operator)
    return serialize_operator_user(operator)


@app.post("/api/operator-users/{operator_id}/rotate-password")
async def rotate_operator_user_password(
    operator_id: int,
    req: RotateOperatorPasswordRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    require_admin_operator(request)
    operator = await db.get(OperatorUser, operator_id)
    if not operator:
        raise HTTPException(status_code=404, detail="Operator not found")

    operator.password_hash = hash_operator_password(req.password)
    operator.session_version = int(operator.session_version or 1) + 1
    await record_request_audit_event(
        db,
        request,
        event_type="operator_user.password_rotated",
        entity_type="operator_user",
        entity_id=str(operator.id),
        payload={"email": operator.email},
    )
    await db.commit()
    await db.refresh(operator)
    return serialize_operator_user(operator)


@app.get("/api/audit-events")
async def get_audit_events(
    request: Request,
    limit: int = Query(default=50, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    buyer = await current_buyer(request, db)
    operator_session = buyer is None and has_operator_session(request)
    if buyer is None and not operator_session:
        raise HTTPException(status_code=401, detail="Buyer authentication required")
    query = select(AuditEvent).order_by(
        AuditEvent.created_at.desc(), AuditEvent.id.desc()
    )
    if buyer is not None:
        query = query.where(
            or_(
                AuditEvent.buyer_id == buyer.id,
                and_(
                    AuditEvent.actor_type == ActorType.BUYER,
                    AuditEvent.actor_id == str(buyer.id),
                ),
                and_(
                    AuditEvent.entity_type == "buyer",
                    AuditEvent.entity_id == str(buyer.id),
                ),
            )
        ).limit(limit)
        result = await db.execute(query)
        return [serialize_audit_event(event) for event in result.scalars().all()]

    visible_events: list[AuditEvent] = []
    offset = 0
    batch_size = max(limit * 3, 50)
    while len(visible_events) < limit:
        result = await db.execute(query.offset(offset).limit(batch_size))
        batch = result.scalars().all()
        if not batch:
            break
        visible_events.extend(await filter_visible_operator_audit_events(db, batch))
        offset += len(batch)
    return [serialize_audit_event(event) for event in visible_events[:limit]]


def legacy_inbound_secret_valid(request: Request) -> bool:
    configured_secret = os.getenv("OTDZEN_INBOUND_WEBHOOK_SECRET", "").strip()
    if not configured_secret:
        return False
    supplied_secret = request.headers.get("x-otdzen-webhook-secret", "")
    if not supplied_secret:
        return False
    return secrets.compare_digest(supplied_secret, configured_secret)


async def request_payload_from_form_or_json(request: Request) -> dict[str, Any]:
    content_type = request.headers.get("content-type", "").lower()
    if "application/json" in content_type:
        try:
            payload = await request.json()
        except Exception:
            return {}
        if not isinstance(payload, dict):
            return {}
        return {str(key): value for key, value in payload.items()}

    form = await request.form()
    payload: dict[str, Any] = {}
    for key, value in form.multi_items():
        if hasattr(value, "filename"):
            continue
        payload[str(key)] = str(value)
    return payload


def twiml_xml_response(
    xml_text: str, *, media_type: str = "application/xml"
) -> Response:
    return Response(content=xml_text, media_type=media_type)


def extract_twilio_media(payload: dict[str, Any]) -> list[dict[str, str | None]]:
    try:
        media_count = max(int(str(payload.get("NumMedia") or "0").strip() or "0"), 0)
    except ValueError:
        media_count = 0
    media_items: list[dict[str, str | None]] = []
    for index in range(media_count):
        media_items.append(
            {
                "url": str(payload.get(f"MediaUrl{index}") or "").strip() or None,
                "content_type": str(
                    payload.get(f"MediaContentType{index}") or ""
                ).strip()
                or None,
            }
        )
    return media_items


async def validate_twilio_request_or_403(
    request: Request,
    payload: dict[str, Any],
) -> None:
    if not validate_webhook_request(request, payload):
        raise HTTPException(status_code=403, detail="Invalid Twilio signature")


async def record_twilio_voice_event(
    db: AsyncSession,
    *,
    request: Request,
    event_type: str,
    payload: dict[str, Any],
) -> tuple[Conversation | None, bool]:
    call_sid = str(payload.get("CallSid") or "").strip()
    call_status = str(payload.get("CallStatus") or "").strip().lower() or None
    from_number = normalize_sms_phone(payload.get("From"))
    to_number = normalize_sms_phone(payload.get("To"))
    binding = await active_masked_binding_for_number(db, to_number)
    conversation = (
        await db.get(Conversation, binding.conversation_id)
        if binding is not None
        else None
    )

    if call_sid:
        existing_result = await db.execute(
            select(AuditEvent)
            .where(
                AuditEvent.entity_type == "twilio_voice_call",
                AuditEvent.entity_id == call_sid,
                AuditEvent.event_type == event_type,
            )
            .limit(1)
        )
        if existing_result.scalar_one_or_none() is not None:
            return conversation, True

    await record_request_audit_event(
        db,
        request,
        event_type=event_type,
        entity_type="twilio_voice_call",
        entity_id=call_sid or "unknown",
        payload={
            "call_sid": call_sid or None,
            "call_status": call_status,
            "from": from_number,
            "to": to_number,
            "direction": str(payload.get("Direction") or "").strip() or None,
            "duration": str(
                payload.get("CallDuration") or payload.get("Duration") or ""
            ).strip()
            or None,
            "account_sid": str(payload.get("AccountSid") or "").strip() or None,
            "conversation_id": conversation.id if conversation is not None else None,
            "dealer_id": conversation.dealer_id if conversation is not None else None,
            "request_url": public_webhook_url(request),
            "payload": payload,
        },
    )
    return conversation, False


async def latest_sms_bridge_state(
    db: AsyncSession, conversation_id: int
) -> SmsBridgeState | None:
    result = await db.execute(
        select(SmsBridgeState)
        .where(SmsBridgeState.conversation_id == conversation_id)
        .order_by(SmsBridgeState.id.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def active_masked_binding_for_conversation(
    db: AsyncSession,
    conversation_id: int,
) -> MaskedNumberBinding | None:
    result = await db.execute(
        select(MaskedNumberBinding)
        .where(
            MaskedNumberBinding.conversation_id == conversation_id,
            MaskedNumberBinding.status == "active",
        )
        .order_by(MaskedNumberBinding.id.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def active_masked_binding_for_number(
    db: AsyncSession,
    phone_number: str | None,
) -> MaskedNumberBinding | None:
    normalized_number = normalize_sms_phone(phone_number)
    if normalized_number is None:
        return None
    result = await db.execute(
        select(MaskedNumberBinding)
        .where(
            MaskedNumberBinding.phone_number == normalized_number,
            MaskedNumberBinding.status == "active",
        )
        .order_by(MaskedNumberBinding.id.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def active_masked_binding_for_sms_inbound(
    db: AsyncSession,
    *,
    to_number: str | None,
    from_number: str | None,
) -> MaskedNumberBinding | None:
    normalized_to = normalize_sms_phone(to_number)
    normalized_from = normalize_sms_phone(from_number)
    if normalized_to is None:
        return None

    result = await db.execute(
        select(MaskedNumberBinding)
        .where(
            MaskedNumberBinding.phone_number == normalized_to,
            MaskedNumberBinding.status == "active",
        )
        .order_by(MaskedNumberBinding.id.desc())
    )
    bindings = list(result.scalars().all())
    if not bindings:
        return None

    if normalized_from is not None:
        exact_match = next(
            (
                binding
                for binding in bindings
                if normalize_sms_phone(binding.external_number) == normalized_from
            ),
            None,
        )
        if exact_match is not None:
            return exact_match

    unclaimed_bindings = [
        binding
        for binding in bindings
        if not normalize_sms_phone(binding.external_number)
    ]
    if len(bindings) == 1 and len(unclaimed_bindings) == 1:
        return unclaimed_bindings[0]

    return None


async def activate_sms_opt_in_drafts(
    db: AsyncSession,
    *,
    conversation_id: int,
    opted_in_at: datetime,
    opt_in_keyword: str | None,
) -> list[Message]:
    result = await db.execute(
        select(Message)
        .where(
            Message.conversation_id == conversation_id,
            Message.direction == MessageDirection.OUTBOUND,
            Message.channel == ConversationChannel.SMS,
            Message.sent_at.is_(None),
            Message.delivery_status == "opt_in_required",
        )
        .order_by(Message.id.asc())
    )
    activated: list[Message] = []
    for message in result.scalars().all():
        raw_payload = (
            dict(message.raw_payload or {})
            if isinstance(message.raw_payload, dict)
            else {}
        )
        raw_payload.pop("sms_bridge_cold_outreach", None)
        raw_payload.update(
            {
                "sms_bridge_requires_dealer_opt_in": False,
                "dealer_sms_opted_in_at": opted_in_at.isoformat(),
                "dealer_sms_opt_in_source": "dealer_inbound_sms_keyword",
            }
        )
        if opt_in_keyword:
            raw_payload["dealer_sms_opt_in_keyword"] = opt_in_keyword
        message.raw_payload = raw_payload
        message.delivery_status = "draft"
        message.policy_status = "pending"
        activated.append(message)
    if activated:
        await db.flush()
    return activated


def _sms_sensitive_action_mentioned(body_text: str) -> bool:
    lowered = body_text.lower()
    sensitive_terms = (
        "approve",
        "pay",
        "deposit",
        "credit",
        "finance",
        "title",
        "registration",
        "trade",
        "contract",
        "sign",
    )
    return any(term in lowered for term in sensitive_terms)


@app.post("/api/webhooks/sms", include_in_schema=False)
async def process_buyer_sms_inbound(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> Response:
    raw_body = await request.body()
    payload = await request_payload_from_form_or_json(request)
    await validate_twilio_request_or_403(request, payload)
    if not await claim_authenticated_webhook_request(
        db,
        provider="twilio_buyer_sms_inbound",
        timestamp=request.headers.get("x-twilio-signature"),
        payload=raw_body,
    ):
        await db.commit()
        return twiml_xml_response(messaging_response_xml())
    message_sid = str(
        payload.get("MessageSid")
        or payload.get("SmsSid")
        or payload.get("message_sid")
        or ""
    ).strip()
    from_number = normalize_sms_phone(payload.get("From") or payload.get("from"))
    to_number = normalize_sms_phone(payload.get("To") or payload.get("to"))
    body_text = str(payload.get("Body") or payload.get("body") or "").strip()
    sms_message = await record_buyer_sms_message(
        db,
        provider_message_id=message_sid or None,
        direction="inbound",
        from_number=from_number,
        to_number=to_number,
        body_text=body_text,
        status="received",
        raw_payload_summary={
            "payload_bytes": len(raw_body),
            "message_sid": message_sid or None,
            "num_media": str(payload.get("NumMedia") or "0"),
            "request_url": public_webhook_url(request),
            "raw_body_stored": False,
        },
    )
    sensitive_mentioned = _sms_sensitive_action_mentioned(body_text)
    await record_request_audit_event(
        db,
        None,
        event_type="buyer.sms_message_received",
        entity_type="sms_message",
        entity_id=str(sms_message.id),
        payload={
            "buyer_id": sms_message.buyer_id,
            "vehicle_request_id": sms_message.vehicle_request_id,
            "message_sid": message_sid or None,
            "direction": "inbound",
            "from_last4": sms_message.from_last4,
            "to_last4": sms_message.to_last4,
            "sensitive_action_ignored": sensitive_mentioned,
            "approval_or_purchase_action_taken": False,
            "raw_body_stored": False,
        },
    )
    await db.commit()
    return twiml_xml_response(messaging_response_xml())


@app.post("/api/webhooks/sms/status", include_in_schema=False)
async def process_buyer_sms_status(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    raw_body = await request.body()
    payload = await request_payload_from_form_or_json(request)
    await validate_twilio_request_or_403(request, payload)
    if not await claim_authenticated_webhook_request(
        db,
        provider="twilio_buyer_sms_status",
        timestamp=request.headers.get("x-twilio-signature"),
        payload=raw_body,
    ):
        await db.commit()
        return {"status": "duplicate", "processed": 0}
    message_sid = str(
        payload.get("MessageSid")
        or payload.get("SmsSid")
        or payload.get("message_sid")
        or ""
    ).strip()
    delivery_status = (
        str(
            payload.get("SmsStatus")
            or payload.get("MessageStatus")
            or payload.get("sms_status")
            or ""
        )
        .strip()
        .lower()
    )
    failure_code = (
        str(payload.get("ErrorCode") or payload.get("error_code") or "").strip() or None
    )
    if not message_sid or not delivery_status:
        await db.commit()
        return {"status": "ignored"}
    sms_message = await record_buyer_sms_message(
        db,
        provider_message_id=message_sid,
        direction="outbound",
        from_number=payload.get("From") or payload.get("from"),
        to_number=payload.get("To") or payload.get("to"),
        body_text=None,
        status=delivery_status,
        failure_code=failure_code,
        raw_payload_summary={
            "payload_bytes": len(raw_body),
            "message_sid": message_sid,
            "request_url": public_webhook_url(request),
            "raw_body_stored": False,
        },
    )
    await record_request_audit_event(
        db,
        None,
        event_type="buyer.sms_delivery_status_updated",
        entity_type="sms_message",
        entity_id=str(sms_message.id),
        payload={
            "buyer_id": sms_message.buyer_id,
            "vehicle_request_id": sms_message.vehicle_request_id,
            "message_sid": message_sid,
            "delivery_status": delivery_status,
            "failure_code": failure_code,
            "raw_body_stored": False,
        },
    )
    await db.commit()
    return {"status": "updated", "message_id": sms_message.id}


async def load_sms_bridge_payload(
    db: AsyncSession, conversation: Conversation
) -> dict[str, Any]:
    binding = await active_masked_binding_for_conversation(db, conversation.id)
    state = await latest_sms_bridge_state(db, conversation.id)
    return {
        "conversation_id": conversation.id,
        "binding": serialize_masked_number_binding(binding)
        if binding is not None
        else None,
        "state": serialize_sms_bridge_state(state) if state is not None else None,
    }


async def resolve_webform_context(
    db: AsyncSession,
    *,
    conversation: Conversation,
    contact_point_id: int | None,
    recipe_id: int | None,
) -> tuple[
    Dealer, VehicleRequest, Buyer | None, DealerContactPoint, WebformRecipe | None
]:
    dealer = await db.get(Dealer, conversation.dealer_id)
    if dealer is None:
        raise ValueError("Dealer not found for conversation")
    vehicle_request = await db.get(VehicleRequest, conversation.vehicle_request_id)
    if vehicle_request is None:
        raise ValueError("Vehicle request not found for conversation")
    buyer = (
        await db.get(Buyer, conversation.buyer_id) if conversation.buyer_id else None
    )

    if contact_point_id is not None:
        contact_point = await db.get(DealerContactPoint, contact_point_id)
        if contact_point is None or contact_point.dealer_id != dealer.id:
            raise ValueError("Dealer contact point not found")
    else:
        contact_points = await seed_contact_points_for_dealer(db, dealer)
        contact_point = next(
            (
                point
                for point in contact_points
                if point.channel == "webform" and point.is_active
            ),
            None,
        )
        if contact_point is None:
            raise ValueError("No active webform contact point is available")
    if contact_point.channel != "webform":
        raise ValueError("Selected contact point is not a webform route")

    recipe = await db.get(WebformRecipe, recipe_id) if recipe_id is not None else None
    if recipe is None:
        recipe = await find_recipe_for_contact_point(
            db, dealer=dealer, contact_point=contact_point
        )
    return dealer, vehicle_request, buyer, contact_point, recipe


async def prepare_webform_attempt_record(
    db: AsyncSession,
    *,
    conversation: Conversation,
    contact_point_id: int | None,
    recipe_id: int | None,
    fields_json: dict[str, Any] | None,
) -> tuple[WebformAttempt, DealerContactPoint, WebformRecipe | None]:
    (
        dealer,
        vehicle_request,
        buyer,
        contact_point,
        recipe,
    ) = await resolve_webform_context(
        db,
        conversation=conversation,
        contact_point_id=contact_point_id,
        recipe_id=recipe_id,
    )
    target_url = recipe.form_url if recipe is not None else contact_point.endpoint_url
    if not target_url:
        raise ValueError("Webform route is missing a target URL")

    rendered = render_initial_quote_request(vehicle_request)
    binding = await active_masked_binding_for_conversation(db, conversation.id)
    fields = build_webform_submission_payload(
        buyer_name=buyer.legal_name if buyer is not None else "OTDZEN Buying Desk",
        sender_email=email_adapter.from_email
        or email_adapter.reply_to_address(conversation.id),
        sender_phone=binding.phone_number if binding is not None else None,
        subject=rendered.subject,
        message_body=rendered.body_text,
        overrides=fields_json or {},
    )

    attempt = WebformAttempt(
        conversation_id=conversation.id,
        dealer_id=dealer.id,
        dealer_contact_point_id=contact_point.id,
        webform_recipe_id=recipe.id if recipe is not None else None,
        provider="playwright",
        status="prepared",
        request_payload_json={
            "target_url": target_url,
            "fields": fields,
            "contact_point_id": contact_point.id,
            "recipe_id": recipe.id if recipe is not None else None,
        },
        result_json={},
    )
    db.add(attempt)
    await db.flush()
    db.add(
        ContactEvidence(
            conversation_id=conversation.id,
            dealer_contact_point_id=contact_point.id,
            webform_attempt_id=attempt.id,
            evidence_type="webform_prepared",
            payload_json={
                "target_url": target_url,
                "recipe_id": recipe.id if recipe is not None else None,
            },
        )
    )
    await db.flush()
    return attempt, contact_point, recipe


def authenticated_webhook_request_digest(
    *,
    provider: str,
    timestamp: str | None,
    payload: bytes,
) -> str:
    digest = hashlib.sha256()
    digest.update(provider.encode("utf-8"))
    digest.update(b"\0")
    digest.update((timestamp or "").encode("utf-8"))
    digest.update(b"\0")
    digest.update(payload)
    return digest.hexdigest()


def stripe_signature_timestamp(signature_header: str | None) -> str | None:
    if not signature_header:
        return None
    for part in signature_header.split(","):
        key, _, value = part.partition("=")
        if key.strip() == "t" and value.strip():
            return value.strip()
    return None


async def claim_authenticated_webhook_request(
    db: AsyncSession,
    *,
    provider: str,
    timestamp: str | None,
    payload: bytes,
) -> bool:
    receipt = AuthenticatedWebhookReceipt(
        provider=provider,
        request_digest=authenticated_webhook_request_digest(
            provider=provider,
            timestamp=timestamp,
            payload=payload,
        ),
        provider_timestamp=timestamp,
    )
    try:
        async with db.begin_nested():
            db.add(receipt)
            await db.flush()
    except IntegrityError:
        return False
    return True


@app.post("/api/webhooks/sendgrid/events")
async def process_sendgrid_events_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    raw_body = await request.body()
    signature = request.headers.get(
        "x-twilio-email-event-webhook-signature"
    )
    timestamp = request.headers.get(
        "x-twilio-email-event-webhook-timestamp"
    )
    if not email_adapter.verify_event_signature(
        signature=signature,
        timestamp=timestamp,
        payload=raw_body,
    ):
        raise HTTPException(
            status_code=403, detail="Invalid SendGrid event webhook signature"
        )
    if not await claim_authenticated_webhook_request(
        db,
        provider="sendgrid_events",
        timestamp=timestamp,
        payload=raw_body,
    ):
        return {"status": "duplicate", "processed": 0, "duplicates": 1, "unmatched": 0}
    signature_verified = bool(
        signature and timestamp and email_adapter.event_public_key
    )

    await record_request_audit_event(
        db,
        None,
        event_type="webhook.received",
        entity_type="sendgrid_event_webhook",
        entity_id="sendgrid",
        payload={
            "payload_bytes": len(raw_body),
            "signature_verified": signature_verified,
            "signature_scheme": (
                "ecdsa_sha256" if signature_verified else None
            ),
            "unsigned_override_used": not signature_verified,
        },
    )
    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except json.JSONDecodeError:
        await db.commit()
        return {"status": "ignored", "processed": 0, "duplicates": 0, "unmatched": 0}

    events = payload if isinstance(payload, list) else []
    verified_events = [
        {
            **event,
            "signature_verified": signature_verified,
            "signature_scheme": (
                "ecdsa_sha256" if signature_verified else None
            ),
            "raw_payload_included": False,
        }
        for event in events
        if isinstance(event, dict)
    ]
    result = await process_delivery_events(
        db,
        request=None,
        events=verified_events,
    )
    return {"status": "processed", **result}


@app.post("/api/webhooks/sendgrid/inbound")
async def process_sendgrid_inbound(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    if not email_adapter.parse_enabled:
        raise HTTPException(
            status_code=503, detail="SendGrid inbound parse is disabled"
        )

    raw_body = await request.body()
    signature = request.headers.get(
        "x-twilio-email-event-webhook-signature"
    )
    timestamp = request.headers.get(
        "x-twilio-email-event-webhook-timestamp"
    )
    if not email_adapter.verify_parse_signature(
        signature=signature,
        timestamp=timestamp,
        payload=raw_body,
    ):
        raise HTTPException(
            status_code=403, detail="Invalid SendGrid inbound webhook signature"
        )
    if not await claim_authenticated_webhook_request(
        db,
        provider="sendgrid_inbound",
        timestamp=timestamp,
        payload=raw_body,
    ):
        return {"status": "duplicate"}
    signature_verified = bool(
        signature and timestamp and email_adapter.parse_public_key
    )

    form = await request.form()
    payload: dict[str, Any] = {}
    attachments: list[tuple[str, str | None, bytes]] = []
    for key, value in form.multi_items():
        if hasattr(value, "filename") and hasattr(value, "read"):
            attachments.append(
                (
                    getattr(value, "filename", None) or key,
                    getattr(value, "content_type", None),
                    await value.read(),
                )
            )
        else:
            payload[key] = str(value)

    body_text = payload.get("text", "") or ""
    body_html = payload.get("html") or None
    raw_email = payload.get("email")
    if raw_email:
        (
            raw_email_headers,
            body_text,
            body_html,
            raw_email_attachments,
        ) = extract_rfc822_parts(raw_email.encode("utf-8", errors="replace"))
        for key, value in raw_email_headers.items():
            if value:
                payload[key] = value
        attachments.extend(raw_email_attachments)

    await record_request_audit_event(
        db,
        None,
        event_type="webhook.received",
        entity_type="sendgrid_inbound_webhook",
        entity_id="sendgrid",
        payload={
            "payload_bytes": len(raw_body),
            "attachment_count": len(attachments),
            "signature_verified": signature_verified,
            "signature_scheme": (
                "ecdsa_sha256" if signature_verified else None
            ),
            "unsigned_override_used": not signature_verified,
            "raw_mime_parsed": bool(raw_email),
        },
    )
    conversation = await match_conversation_for_inbound(db, payload)
    if conversation is None:
        await db.commit()
        return {"status": "unmatched"}

    return await ingest_inbound_message(
        db,
        request=None,
        conversation=conversation,
        provider="sendgrid",
        payload=payload,
        raw_payload_bytes=raw_body,
        raw_payload_filename=f"sendgrid-inbound-{utc_now().strftime('%Y%m%d%H%M%S')}.multipart",
        raw_payload_content_type=request.headers.get(
            "content-type", "multipart/form-data"
        ),
        body_text=body_text,
        body_html=body_html,
        attachments=attachments,
    )


@app.post("/api/webhooks/inbound-email")
async def process_inbound_email(
    payload: dict[str, Any],
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    if not legacy_inbound_secret_valid(request):
        raise HTTPException(status_code=403, detail="Forbidden")

    await record_request_audit_event(
        db,
        None,
        event_type="webhook.received",
        entity_type="legacy_inbound_webhook",
        entity_id="inbound_email",
        payload={"payload_bytes": len(json.dumps(payload))},
    )
    conversation = await match_conversation_for_inbound(db, payload)
    if conversation is None:
        await db.commit()
        return {"status": "unmatched"}

    return await ingest_inbound_message(
        db,
        request=request,
        conversation=conversation,
        provider="legacy_webhook",
        payload=payload,
        raw_payload_bytes=json.dumps(payload).encode("utf-8"),
        raw_payload_filename=f"legacy-inbound-{utc_now().strftime('%Y%m%d%H%M%S')}.json",
        raw_payload_content_type="application/json",
        body_text=payload.get("text", "") or payload.get("body_text", "") or "",
        body_html=payload.get("html") or None,
        attachments=[],
    )


@app.post("/twilio/sms/inbound")
@app.post("/api/webhooks/twilio/sms/inbound", include_in_schema=False)
async def process_twilio_sms_inbound(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> Response:
    raw_body = await request.body()
    payload = await request_payload_from_form_or_json(request)
    await validate_twilio_request_or_403(request, payload)
    if not await claim_authenticated_webhook_request(
        db,
        provider="twilio_sms_inbound",
        timestamp=request.headers.get("x-twilio-signature"),
        payload=raw_body,
    ):
        await db.commit()
        return twiml_xml_response(messaging_response_xml())
    message_sid = str(
        payload.get("MessageSid")
        or payload.get("SmsSid")
        or payload.get("message_sid")
        or ""
    ).strip()
    media_items = extract_twilio_media(payload)
    if media_items:
        payload["media"] = media_items

    await record_request_audit_event(
        db,
        None,
        event_type="webhook.received",
        entity_type="twilio_sms_inbound_webhook",
        entity_id="twilio_sms",
        payload={
            "payload_bytes": len(raw_body),
            "message_sid": message_sid or None,
            "request_url": public_webhook_url(request),
        },
    )

    from_number = normalize_sms_phone(payload.get("From") or payload.get("from"))
    to_number = normalize_sms_phone(payload.get("To") or payload.get("to"))
    binding = await active_masked_binding_for_sms_inbound(
        db,
        to_number=to_number,
        from_number=from_number,
    )
    if binding is None:
        await record_request_audit_event(
            db,
            None,
            event_type="sms_bridge.unmatched",
            entity_type="twilio_sms",
            entity_id=message_sid or "unknown",
            payload={
                "from": from_number,
                "to": to_number,
                "body": str(payload.get("Body") or payload.get("body") or "").strip()
                or None,
                "media_count": len(media_items),
                "reason": "no_active_binding_for_sender",
            },
        )
        await db.commit()
        return twiml_xml_response(messaging_response_xml())

    conversation = await db.get(Conversation, binding.conversation_id)
    if conversation is None:
        await db.commit()
        return twiml_xml_response(messaging_response_xml())

    if message_sid:
        duplicate_result = await db.execute(
            select(Message)
            .where(
                (Message.provider_message_id == message_sid)
                | (Message.external_message_id == message_sid)
            )
            .limit(1)
        )
        duplicate = duplicate_result.scalar_one_or_none()
        if duplicate is not None:
            await db.commit()
            return twiml_xml_response(messaging_response_xml())

    state = await get_or_create_sms_bridge_state(
        db,
        conversation_id=conversation.id,
        masked_number_binding_id=binding.id,
    )
    body_text = str(payload.get("Body") or payload.get("body") or "").strip()
    entities = parse_sms_bridge_entities(body_text)
    entities["media"] = media_items
    now = utc_now()

    binding.external_number = from_number or binding.external_number
    state.dealer_phone = from_number or state.dealer_phone
    state.last_inbound_at = now
    conversation.last_message_at = now
    if entities.get("salesperson_email"):
        state.salesperson_email = entities["salesperson_email"]
    if entities.get("vin"):
        state.captured_vin = entities["vin"]
    if entities.get("stock_number"):
        state.captured_stock_number = entities["stock_number"]

    activated_sms_drafts: list[Message] = []
    if entities.get("contains_stop"):
        state.opt_out_at = now
        state.state = "opted_out"
    else:
        if entities.get("contains_opt_in"):
            state.opt_out_at = None
            state.metadata_json = {
                **(state.metadata_json or {}),
                "dealer_sms_opted_in_at": now.isoformat(),
                "dealer_sms_opt_in_keyword": entities.get("opt_in_keyword"),
                "dealer_sms_opt_in_source": "dealer_inbound_sms_keyword",
            }
            activated_sms_drafts = await activate_sms_opt_in_drafts(
                db,
                conversation_id=conversation.id,
                opted_in_at=now,
                opt_in_keyword=entities.get("opt_in_keyword"),
            )
        if entities.get("contains_help"):
            state.state = "help_requested"
        elif entities.get("contains_quote_dialogue"):
            state.state = "quote_dialogue"
            conversation.channel_strategy = "sms_bridge"
            conversation.preferred_record_channel = "sms"
            conversation.state = ConversationState.AWAITING_PARSE
        elif state.handoff_completed_at:
            state.state = "handoff_complete"
        elif state.salesperson_email:
            state.state = "email_captured"
        elif state.captured_vin or state.captured_stock_number:
            state.state = "identifiers_captured"
        elif entities.get("contains_opt_in"):
            state.state = "opted_in"
        else:
            state.state = "awaiting_email"

    raw_artifact = await persist_blob_artifact(
        db,
        filename=f"twilio-sms-inbound-{message_sid or now.strftime('%Y%m%d%H%M%S')}.json",
        content_type="application/json",
        blob_bytes=json.dumps(payload).encode("utf-8"),
        vehicle_request_id=conversation.vehicle_request_id,
        conversation_id=conversation.id,
        uploaded_by_email=None,
    )
    message = Message(
        conversation_id=conversation.id,
        provider="twilio_sms",
        provider_message_id=message_sid or None,
        external_message_id=message_sid or None,
        direction=MessageDirection.INBOUND,
        channel=ConversationChannel.SMS,
        subject="SMS bridge",
        body_text=body_text,
        from_address=from_number,
        to_address=to_number,
        external_from=from_number,
        external_to=to_number,
        raw_payload_path=raw_artifact.id,
        raw_payload=payload,
        delivery_status="received",
        parse_status="queued"
        if entities.get("contains_quote_dialogue")
        else "not_applicable",
        received_at=now,
        policy_status="ingested",
        intent=entities.get("intent"),
        parsed_entities_json=entities,
    )
    db.add(message)
    await db.flush()

    created_quote = None
    parsed_quote = None
    if entities.get("contains_quote_dialogue") and not entities.get("contains_stop"):
        quote_history = list(
            (state.metadata_json or {}).get("quote_dialogue_messages") or []
        )[-9:]
        quote_history.append(
            {
                "message_id": message.id,
                "received_at": now.isoformat(),
                "body_preview": body_text[:240],
                "money_amounts": entities.get("money_amounts") or [],
                "quote_terms": entities.get("quote_terms") or [],
                "media_count": len(media_items),
            }
        )
        state.metadata_json = {
            **(state.metadata_json or {}),
            "last_quote_dialogue": quote_history[-1],
            "quote_dialogue_messages": quote_history,
        }
        created_quote, parsed_quote = await parse_inbound_message(
            db,
            request=request,
            conversation=conversation,
            message=message,
            attachment_artifacts=[],
            parse_source_text=body_text,
        )
        db.add(
            ContactEvidence(
                conversation_id=conversation.id,
                artifact_id=raw_artifact.id,
                evidence_type="sms_quote_dialogue",
                payload_json={
                    "message_id": message.id,
                    "from": from_number,
                    "to": to_number,
                    "intent": message.intent,
                    "quote_id": created_quote.id if created_quote is not None else None,
                    "parse_status": message.parse_status,
                    "money_amounts": entities.get("money_amounts") or [],
                    "quote_terms": entities.get("quote_terms") or [],
                    "body_preview": body_text[:240],
                },
            )
        )

    drafted_email = None
    bootstrapped_email = False
    if (
        state.salesperson_email
        and state.handoff_completed_at is None
        and state.opt_out_at is None
    ):
        dealer = await db.get(Dealer, conversation.dealer_id)
        vehicle_request = await db.get(VehicleRequest, conversation.vehicle_request_id)
        if dealer is not None and vehicle_request is not None:
            state, drafted_email = await bootstrap_email_handoff_from_bridge(
                db,
                conversation=conversation,
                dealer=dealer,
                vehicle_request=vehicle_request,
            )
            bootstrapped_email = True

    await record_request_audit_event(
        db,
        None,
        event_type="sms_bridge.message_ingested",
        entity_type="message",
        entity_id=str(message.id),
        payload={
            "conversation_id": conversation.id,
            "binding_id": binding.id,
            "intent": message.intent,
            "bootstrapped_email": bootstrapped_email,
            "dealer_phone": from_number,
            "activated_sms_draft_ids": [draft.id for draft in activated_sms_drafts],
            "quote_dialogue": bool(entities.get("contains_quote_dialogue")),
            "quote_id": created_quote.id if created_quote is not None else None,
            "quote_parse_status": message.parse_status,
            "quote_parse_confidence": parsed_quote.parse_confidence
            if parsed_quote is not None
            else None,
        },
    )
    await db.commit()
    return twiml_xml_response(messaging_response_xml())


@app.post("/twilio/sms/fallback")
async def process_twilio_sms_fallback(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> Response:
    payload = await request_payload_from_form_or_json(request)
    await validate_twilio_request_or_403(request, payload)
    await record_request_audit_event(
        db,
        None,
        event_type="twilio_sms.fallback_invoked",
        entity_type="twilio_sms",
        entity_id=str(payload.get("MessageSid") or payload.get("SmsSid") or "unknown"),
        payload={
            "from": normalize_sms_phone(payload.get("From") or payload.get("from")),
            "to": normalize_sms_phone(payload.get("To") or payload.get("to")),
            "request_url": public_webhook_url(request),
        },
    )
    await db.commit()
    return twiml_xml_response(messaging_response_xml())


@app.post("/twilio/sms/status")
@app.post("/api/webhooks/twilio/sms/status", include_in_schema=False)
async def process_twilio_sms_status(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    raw_body = await request.body()
    payload = await request_payload_from_form_or_json(request)
    await validate_twilio_request_or_403(request, payload)
    if not await claim_authenticated_webhook_request(
        db,
        provider="twilio_sms_status",
        timestamp=request.headers.get("x-twilio-signature"),
        payload=raw_body,
    ):
        await db.commit()
        return {"status": "duplicate", "processed": 0}
    await record_request_audit_event(
        db,
        None,
        event_type="webhook.received",
        entity_type="twilio_sms_status_webhook",
        entity_id="twilio_sms",
        payload={
            "payload_bytes": len(raw_body),
            "message_sid": str(
                payload.get("MessageSid") or payload.get("SmsSid") or ""
            ).strip()
            or None,
            "request_url": public_webhook_url(request),
        },
    )

    message_sid = str(
        payload.get("MessageSid")
        or payload.get("SmsSid")
        or payload.get("message_sid")
        or ""
    ).strip()
    delivery_status = (
        str(
            payload.get("SmsStatus")
            or payload.get("MessageStatus")
            or payload.get("sms_status")
            or ""
        )
        .strip()
        .lower()
    )
    if not message_sid or not delivery_status:
        await db.commit()
        return {"status": "ignored"}

    message_result = await db.execute(
        select(Message)
        .where(
            (Message.provider_message_id == message_sid)
            | (Message.external_message_id == message_sid)
        )
        .order_by(Message.id.desc())
        .limit(1)
    )
    message = message_result.scalar_one_or_none()
    if message is None:
        await db.commit()
        return {"status": "unmatched"}

    existing_event_result = await db.execute(
        select(EmailDeliveryEvent)
        .where(
            EmailDeliveryEvent.message_id == message.id,
            EmailDeliveryEvent.provider == "twilio_sms",
            EmailDeliveryEvent.event_type == delivery_status,
            EmailDeliveryEvent.provider_event_id == message_sid,
        )
        .limit(1)
    )
    if existing_event_result.scalar_one_or_none() is not None:
        await db.commit()
        return {
            "status": "duplicate",
            "message_id": message.id,
            "delivery_status": delivery_status,
        }

    message.delivery_status = delivery_status
    db.add(
        EmailDeliveryEvent(
            message_id=message.id,
            provider="twilio_sms",
            event_type=delivery_status,
            provider_event_id=message_sid,
            occurred_at=utc_now(),
            payload_json=payload,
        )
    )
    await record_request_audit_event(
        db,
        None,
        event_type="message.delivery_event",
        entity_type="message",
        entity_id=str(message.id),
        payload={
            "provider": "twilio_sms",
            "delivery_status": delivery_status,
            "provider_event_id": message_sid,
        },
    )
    await db.commit()
    return {
        "status": "processed",
        "message_id": message.id,
        "delivery_status": delivery_status,
    }


@app.get("/api/admin/voice/calls")
async def list_admin_voice_calls(
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    require_admin_operator(request)
    result = await db.execute(
        select(VoiceCallAttempt)
        .order_by(VoiceCallAttempt.created_at.desc(), VoiceCallAttempt.id.desc())
        .limit(limit)
    )
    return [serialize_voice_call_attempt(attempt) for attempt in result.scalars().all()]


@app.post("/api/admin/voice/calls")
async def create_admin_voice_call(
    req: VoiceCallCreateRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    operator_email, _, _ = require_admin_operator(request)
    if not twilio_voice_enabled():
        raise HTTPException(status_code=503, detail="Twilio voice is disabled")
    if not twilio_voice_outbound_configured():
        raise HTTPException(status_code=503, detail="Twilio voice is not configured")
    if not voice_business_hours_open():
        raise HTTPException(
            status_code=409, detail="Voice outreach is limited to business hours"
        )

    target_phone = normalize_voice_phone(req.target_phone)
    if target_phone is None:
        raise HTTPException(
            status_code=400, detail="target_phone must be a valid US E.164 phone number"
        )

    conversation = await db.get(Conversation, req.conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    dealer = await db.get(Dealer, req.dealer_id)
    if dealer is None:
        raise HTTPException(status_code=404, detail="Dealer not found")
    if conversation.dealer_id != dealer.id:
        raise HTTPException(
            status_code=400, detail="Conversation does not belong to dealer"
        )

    vehicle_request_id = req.vehicle_request_id or conversation.vehicle_request_id
    if (
        req.vehicle_request_id is not None
        and conversation.vehicle_request_id != req.vehicle_request_id
    ):
        raise HTTPException(
            status_code=400, detail="vehicle_request_id does not match conversation"
        )
    vehicle_request = (
        await db.get(VehicleRequest, vehicle_request_id) if vehicle_request_id else None
    )
    if vehicle_request_id and vehicle_request is None:
        raise HTTPException(status_code=404, detail="Vehicle request not found")

    if dealer_voice_suppressed(dealer):
        raise HTTPException(
            status_code=409, detail="Dealer is suppressed for voice outreach"
        )

    existing_active = await active_voice_attempt(
        db, conversation_id=conversation.id, dealer_id=dealer.id
    )
    if existing_active is not None:
        raise HTTPException(
            status_code=409,
            detail=f"Active voice call attempt already exists: {existing_active.id}",
        )

    latest_attempt = await latest_voice_attempt(
        db, conversation_id=conversation.id, dealer_id=dealer.id
    )
    if (
        latest_attempt is not None
        and (
            latest_attempt.call_result in VOICE_COOLDOWN_RESULTS
            or latest_attempt.status in {"busy", "no-answer"}
        )
        and latest_attempt.created_at is not None
        and latest_attempt.created_at
        > utc_now() - timedelta(seconds=voice_cooldown_seconds())
    ):
        raise HTTPException(
            status_code=409,
            detail="Recent no-answer or busy result is still cooling down",
        )

    from_phone = normalize_voice_phone(twilio_voice_number()) or twilio_voice_number()
    attempt = VoiceCallAttempt(
        conversation_id=conversation.id,
        dealer_id=dealer.id,
        vehicle_request_id=vehicle_request.id if vehicle_request is not None else None,
        target_phone=target_phone,
        from_phone=from_phone,
        direction="outbound",
        provider="twilio_voice",
        status="created",
        attempt_number=await next_voice_attempt_number(
            db, conversation_id=conversation.id, dealer_id=dealer.id
        ),
        purpose=(req.call_purpose or "contact_acquisition").strip()
        or "contact_acquisition",
        raw_event_json={"created_by": operator_email},
        created_at=utc_now(),
        updated_at=utc_now(),
    )
    db.add(attempt)
    await db.flush()

    try:
        call_result = send_outbound_voice_call(
            to_number=target_phone, attempt_id=attempt.id
        )
    except Exception as exc:
        attempt.status = "failed"
        attempt.call_result = "failed"
        attempt.summary = str(exc)[:500]
        attempt.raw_event_json = {
            **(attempt.raw_event_json or {}),
            "twilio_error": str(exc),
        }
        await record_request_audit_event(
            db,
            request,
            event_type="voice_call.create_failed",
            entity_type="voice_call_attempt",
            entity_id=str(attempt.id),
            payload={
                "conversation_id": conversation.id,
                "dealer_id": dealer.id,
                "error": str(exc),
            },
        )
        await db.commit()
        raise HTTPException(
            status_code=502, detail="Twilio failed to create outbound call"
        ) from exc

    attempt.twilio_call_sid = call_result.provider_call_id or None
    attempt.status = (
        str(call_result.response_payload.get("status") or "queued").strip().lower()
        or "queued"
    )
    attempt.started_at = utc_now()
    attempt.raw_event_json = {
        **(attempt.raw_event_json or {}),
        "twilio_request": call_result.request_payload,
        "twilio_response": call_result.response_payload,
    }
    await record_request_audit_event(
        db,
        request,
        event_type="voice_call.created",
        entity_type="voice_call_attempt",
        entity_id=str(attempt.id),
        payload={
            "conversation_id": conversation.id,
            "dealer_id": dealer.id,
            "vehicle_request_id": vehicle_request_id,
            "target_phone": target_phone,
            "from_phone": from_phone,
            "twilio_call_sid": attempt.twilio_call_sid,
            "purpose": attempt.purpose,
        },
    )
    await db.commit()
    await db.refresh(attempt)
    return serialize_voice_call_attempt(attempt)


@app.get("/api/admin/voice/calls/{call_id}")
async def get_admin_voice_call(
    call_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    require_admin_operator(request)
    attempt = await db.get(VoiceCallAttempt, call_id)
    if attempt is None:
        raise HTTPException(status_code=404, detail="Voice call attempt not found")
    return serialize_voice_call_attempt(attempt)


@app.post("/api/admin/voice/calls/{call_id}/cancel")
async def cancel_admin_voice_call(
    call_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    require_admin_operator(request)
    attempt = await db.get(VoiceCallAttempt, call_id)
    if attempt is None:
        raise HTTPException(status_code=404, detail="Voice call attempt not found")
    cancel_payload: dict[str, Any] | None = None
    if attempt.twilio_call_sid and attempt.status in VOICE_ACTIVE_STATUSES:
        try:
            cancel_payload = cancel_outbound_voice_call(
                call_sid=attempt.twilio_call_sid
            )
        except Exception as exc:
            raise HTTPException(
                status_code=502, detail="Twilio failed to cancel outbound call"
            ) from exc
    attempt.status = "canceled"
    attempt.call_result = attempt.call_result or "failed"
    attempt.ended_at = attempt.ended_at or utc_now()
    attempt.raw_event_json = {
        **(attempt.raw_event_json or {}),
        "cancel_payload": cancel_payload,
        "canceled_by": request_actor_email(request),
    }
    await record_request_audit_event(
        db,
        request,
        event_type="voice_call.canceled",
        entity_type="voice_call_attempt",
        entity_id=str(attempt.id),
        payload={
            "twilio_call_sid": attempt.twilio_call_sid,
            "cancel_payload": cancel_payload,
        },
    )
    await db.commit()
    await db.refresh(attempt)
    return serialize_voice_call_attempt(attempt)


def conversation_relay_action_metadata(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "call_sid": str(payload.get("CallSid") or "").strip() or None,
        "session_id": str(
            payload.get("SessionId") or payload.get("SessionSid") or ""
        ).strip()
        or None,
        "session_status": str(payload.get("SessionStatus") or "").strip() or None,
        "call_status": str(payload.get("CallStatus") or "").strip() or None,
        "error_code": str(payload.get("ErrorCode") or "").strip() or None,
        "error_message": str(payload.get("ErrorMessage") or "").strip() or None,
        "duration": str(
            payload.get("SessionDuration") or payload.get("CallDuration") or ""
        ).strip()
        or None,
    }


def conversation_relay_handoff_reason(payload: dict[str, Any]) -> str | None:
    raw_handoff_data = str(payload.get("HandoffData") or "").strip()
    if not raw_handoff_data:
        return None
    try:
        handoff_data = json.loads(raw_handoff_data)
    except json.JSONDecodeError:
        return None
    if not isinstance(handoff_data, dict):
        return None
    reason = str(
        handoff_data.get("reasonCode") or handoff_data.get("reason") or ""
    ).strip()
    return reason or None


@app.post("/voice/ai")
@app.post("/twilio/voice/ai")
async def process_twilio_voice_ai(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> Response:
    payload = await request_payload_from_form_or_json(request)
    await validate_twilio_request_or_403(request, payload)
    call_sid = str(payload.get("CallSid") or "").strip() or None
    relay_token = (
        await issue_voice_relay_nonce(db, attempt_id=None, call_sid=call_sid)
        if twilio_validate_signature()
        else None
    )
    await record_request_audit_event(
        db,
        request,
        event_type="twilio_voice.ai_twiml",
        entity_type="twilio_voice_call",
        entity_id=call_sid or "unknown",
        payload={
            **conversation_relay_action_metadata(payload),
            "request_url": public_webhook_url(request),
        },
    )
    await db.commit()
    return twiml_xml_response(
        voice_ai_response_xml(call_sid=call_sid, relay_token=relay_token),
        media_type="text/xml",
    )


@app.post("/voice/conversation-relay/action")
@app.post("/twilio/voice/conversation-relay/action")
async def process_twilio_voice_conversation_relay_action(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> Response:
    payload = await request_payload_from_form_or_json(request)
    await validate_twilio_request_or_403(request, payload)
    call_sid = str(payload.get("CallSid") or "").strip() or None
    handoff_reason = conversation_relay_handoff_reason(payload)
    await record_request_audit_event(
        db,
        request,
        event_type="twilio_voice.conversation_relay_action",
        entity_type="twilio_voice_call",
        entity_id=call_sid or "unknown",
        payload={
            **conversation_relay_action_metadata(payload),
            "handoff_reason": handoff_reason,
            "request_url": public_webhook_url(request),
        },
    )
    await db.commit()
    if handoff_reason and "live" in handoff_reason.lower():
        return twiml_xml_response(
            voice_outbound_fallback_response_xml(
                "A live phone handoff is not configured on this line. Please text this number or email quotes at otdzen dot com."
            ),
            media_type="text/xml",
        )
    return twiml_xml_response(
        voice_outbound_fallback_response_xml("The voice session has ended."),
        media_type="text/xml",
    )


@app.post("/voice/say-preview")
@app.post("/twilio/voice/say-preview")
async def process_twilio_voice_say_preview(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> Response:
    payload = await request_payload_from_form_or_json(request)
    await validate_twilio_request_or_403(request, payload)
    call_sid = str(payload.get("CallSid") or "").strip() or None
    preview_text = str(
        payload.get("text")
        or payload.get("Text")
        or payload.get("message")
        or payload.get("Message")
        or ""
    ).strip()
    preview_voice = (
        str(payload.get("voice") or payload.get("Voice") or "").strip() or None
    )
    await record_request_audit_event(
        db,
        request,
        event_type="twilio_voice.say_preview",
        entity_type="twilio_voice_call",
        entity_id=call_sid or "unknown",
        payload={
            "call_sid": call_sid,
            "voice": preview_voice,
            "request_url": public_webhook_url(request),
        },
    )
    await db.commit()
    return twiml_xml_response(
        voice_say_preview_response_xml(preview_text or None, voice=preview_voice),
        media_type="text/xml",
    )


@app.post("/twilio/voice/outbound/twiml")
async def process_twilio_voice_outbound_twiml(
    request: Request,
    attempt_id: int | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> Response:
    payload = await request_payload_from_form_or_json(request)
    await validate_twilio_request_or_403(request, payload)
    call_sid = str(payload.get("CallSid") or "").strip() or None
    attempt = await voice_attempt_for_call(db, call_sid=call_sid, attempt_id=attempt_id)
    if attempt is not None:
        if call_sid and not attempt.twilio_call_sid:
            attempt.twilio_call_sid = call_sid
        attempt.status = (
            str(payload.get("CallStatus") or attempt.status or "in-progress")
            .strip()
            .lower()
        )
        attempt.parent_call_sid = (
            str(payload.get("ParentCallSid") or attempt.parent_call_sid or "").strip()
            or None
        )
        attempt.raw_event_json = {
            **(attempt.raw_event_json or {}),
            "outbound_twiml": payload,
        }
    relay_token = (
        await issue_voice_relay_nonce(
            db,
            attempt_id=attempt.id,
            call_sid=call_sid,
        )
        if attempt is not None and twilio_validate_signature()
        else None
    )
    await record_twilio_voice_event(
        db,
        request=request,
        event_type="twilio_voice.outbound_twiml",
        payload=payload,
    )
    await db.commit()
    if attempt is None:
        return twiml_xml_response(
            voice_outbound_fallback_response_xml("The call attempt was not found.")
        )
    return twiml_xml_response(
        voice_outbound_relay_response_xml(
            attempt_id=attempt.id,
            call_sid=call_sid,
            relay_token=relay_token,
        )
    )


@app.post("/twilio/voice/outbound/action")
async def process_twilio_voice_outbound_action(
    request: Request,
    attempt_id: int | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> Response:
    payload = await request_payload_from_form_or_json(request)
    await validate_twilio_request_or_403(request, payload)
    call_sid = str(payload.get("CallSid") or "").strip() or None
    attempt = await voice_attempt_for_call(db, call_sid=call_sid, attempt_id=attempt_id)
    if attempt is not None:
        attempt.status = (
            str(payload.get("CallStatus") or attempt.status or "completed")
            .strip()
            .lower()
        )
        session_duration = _safe_call_duration(
            {"CallDuration": payload.get("SessionDuration")}
        )
        if session_duration is not None:
            attempt.duration_seconds = session_duration
        attempt.ended_at = attempt.ended_at or utc_now()
        attempt.raw_event_json = {
            **(attempt.raw_event_json or {}),
            "outbound_action": payload,
        }
        if attempt.transcript_text:
            structured = extract_voice_structured_result(
                attempt.transcript_text, fallback_result=attempt.call_result or "failed"
            )
            await apply_voice_structured_result(
                db,
                attempt=attempt,
                structured=structured.to_dict(),
                transcript_text=attempt.transcript_text,
                request=request,
            )
    await record_twilio_voice_event(
        db,
        request=request,
        event_type="twilio_voice.outbound_action",
        payload=payload,
    )
    await db.commit()
    handoff_reason = conversation_relay_handoff_reason(payload)
    if handoff_reason and "live" in handoff_reason.lower():
        return twiml_xml_response(
            voice_outbound_fallback_response_xml(
                "A live phone handoff is not configured on this line. Please text this number or try again shortly."
            )
        )
    return twiml_xml_response(voice_hangup_response_xml())


@app.post("/twilio/voice/amd")
async def process_twilio_voice_amd(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    payload = await request_payload_from_form_or_json(request)
    await validate_twilio_request_or_403(request, payload)
    call_sid = str(payload.get("CallSid") or "").strip() or None
    answered_by = str(payload.get("AnsweredBy") or "").strip().lower() or None
    attempt = await voice_attempt_for_call(db, call_sid=call_sid)
    if attempt is not None:
        attempt.answered_by = answered_by
        attempt.raw_event_json = {
            **(attempt.raw_event_json or {}),
            "amd": payload,
        }
        if answered_by == "human":
            attempt.answered_at = attempt.answered_at or utc_now()
            if attempt.status in {"created", "queued", "initiated", "ringing"}:
                attempt.status = "answered"
        elif answered_by and answered_by.startswith("machine"):
            attempt.call_result = "voicemail"
            attempt.status = "voicemail"
            attempt.summary = (
                "Answering Machine Detection classified the call as voicemail."
            )
            if not voicemail_drop_enabled():
                attempt.ended_at = attempt.ended_at or utc_now()
        elif answered_by == "fax":
            attempt.call_result = "failed"
            attempt.status = "failed"
            attempt.summary = "Answering Machine Detection classified the call as fax."
    await record_twilio_voice_event(
        db,
        request=request,
        event_type=f"twilio_voice.amd.{answered_by or 'unknown'}",
        payload=payload,
    )
    await db.commit()
    return {"status": "processed", "call_sid": call_sid, "answered_by": answered_by}


@app.post("/twilio/voice/inbound")
async def process_twilio_voice_inbound(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> Response:
    payload = await request_payload_from_form_or_json(request)
    await validate_twilio_request_or_403(request, payload)
    await record_twilio_voice_event(
        db,
        request=request,
        event_type="twilio_voice.inbound",
        payload=payload,
    )
    await db.commit()
    return twiml_xml_response(voice_inbound_response_xml())


@app.post("/twilio/voice/fallback")
async def process_twilio_voice_fallback(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> Response:
    payload = await request_payload_from_form_or_json(request)
    await validate_twilio_request_or_403(request, payload)
    await record_twilio_voice_event(
        db,
        request=request,
        event_type="twilio_voice.fallback",
        payload=payload,
    )
    await db.commit()
    return twiml_xml_response(voice_fallback_response_xml())


@app.post("/twilio/voice/status")
async def process_twilio_voice_status(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    payload = await request_payload_from_form_or_json(request)
    await validate_twilio_request_or_403(request, payload)
    call_status = str(payload.get("CallStatus") or "").strip().lower()
    call_sid = str(payload.get("CallSid") or "").strip()
    _, duplicate = await record_twilio_voice_event(
        db,
        request=request,
        event_type=f"twilio_voice.status.{call_status or 'unknown'}",
        payload=payload,
    )
    if duplicate:
        return {
            "status": "duplicate",
            "call_sid": call_sid or None,
            "call_status": call_status or None,
        }
    attempt = await voice_attempt_for_call(db, call_sid=call_sid)
    if attempt is not None:
        if call_status and voice_status_transition_allowed(attempt.status, call_status):
            attempt.status = call_status
        attempt.raw_event_json = {
            **(attempt.raw_event_json or {}),
            f"status_{call_status or 'unknown'}": payload,
        }
        duration = _safe_call_duration(payload)
        if duration is not None:
            attempt.duration_seconds = duration
        if call_status in {"answered", "in-progress"}:
            attempt.answered_at = attempt.answered_at or utc_now()
        if call_status in {"completed", "busy", "no-answer", "failed", "canceled"}:
            attempt.ended_at = attempt.ended_at or utc_now()
            status_result = _voice_result_from_status(call_status)
            if status_result and not attempt.call_result:
                attempt.call_result = status_result
            if call_status == "completed" and attempt.transcript_text:
                structured = extract_voice_structured_result(
                    attempt.transcript_text,
                    fallback_result=attempt.call_result or "failed",
                )
                await apply_voice_structured_result(
                    db,
                    attempt=attempt,
                    structured=structured.to_dict(),
                    transcript_text=attempt.transcript_text,
                    request=request,
                )
    await db.commit()
    return {
        "status": "processed",
        "call_sid": call_sid or None,
        "call_status": call_status or None,
    }


@app.websocket("/ws/twilio/conversation-relay")
@app.websocket("/twilio/voice/relay")
async def process_twilio_voice_relay(
    websocket: WebSocket,
    db: AsyncSession = Depends(get_db),
) -> None:
    raw_attempt_id = str(websocket.query_params.get("attempt_id") or "").strip()
    attempt_id = int(raw_attempt_id) if raw_attempt_id.isdigit() else None
    call_sid = str(websocket.query_params.get("call_sid") or "").strip() or None
    relay_token = str(websocket.query_params.get("relay_token") or "").strip()
    validation_urls = [str(websocket.url)]
    canonical_url = conversation_relay_ws_url(
        attempt_id=attempt_id,
        call_sid=call_sid,
        relay_token=relay_token or None,
    )
    if canonical_url not in validation_urls:
        validation_urls.append(canonical_url)
    if not any(
        validate_websocket_request(url, websocket.headers) for url in validation_urls
    ):
        await websocket.close(code=1008)
        return

    if twilio_validate_signature():
        nonce = await consume_voice_relay_nonce(
            db,
            token=relay_token,
            attempt_id=attempt_id,
            call_sid=call_sid,
        )
        if nonce is None:
            await db.rollback()
            await websocket.close(code=1008)
            return
        await db.commit()

    await websocket.accept()
    session = VoiceRelaySession(attempt_id=attempt_id)
    session_key = voice_call_attempt_key(attempt_id, None)
    _voice_relay_sessions[session_key] = session
    active_response_task: asyncio.Task[None] | None = None
    send_lock = asyncio.Lock()

    async def persist_session(*, terminal: bool = False) -> None:
        if session.is_general_voice_agent and session.attempt_id is None:
            return
        if session.attempt_id is None and not session.call_sid:
            return
        async with AsyncSessionLocal() as db:
            attempt = await voice_attempt_for_call(
                db, call_sid=session.call_sid, attempt_id=session.attempt_id
            )
            if attempt is None:
                return
            if session.call_sid and not attempt.twilio_call_sid:
                attempt.twilio_call_sid = session.call_sid
            if session.transcript_text:
                structured = session.latest_result.to_dict()
                await apply_voice_structured_result(
                    db,
                    attempt=attempt,
                    structured=structured,
                    transcript_text=session.transcript_text,
                    request=None,
                )
            if session.error_text:
                attempt.raw_event_json = {
                    **(attempt.raw_event_json or {}),
                    "relay_error": session.error_text,
                }
                attempt.status = "failed"
                attempt.call_result = attempt.call_result or "failed"
            if terminal:
                attempt.ended_at = attempt.ended_at or utc_now()
            else:
                attempt.status = (
                    "in-progress"
                    if attempt.status in {"created", "queued", "initiated", "ringing"}
                    else attempt.status
                )
            await db.commit()

    async def send_relay_json(payload: dict[str, Any]) -> None:
        async with send_lock:
            await websocket.send_json(payload)

    async def cancel_active_response() -> None:
        nonlocal active_response_task
        if active_response_task is None or active_response_task.done():
            active_response_task = None
            return
        active_response_task.cancel()
        try:
            await active_response_task
        except asyncio.CancelledError:
            pass
        finally:
            active_response_task = None

    async def send_text_stream(caller_text: str) -> None:
        try:
            session.interrupted = False
            stream = (
                stream_inbound_voice_reply(session, caller_text)
                if session.is_general_voice_agent
                else stream_voice_reply(session, caller_text)
            )
            async for token, _is_last in stream:
                if session.interrupted:
                    return
                terminal_response = session.objective_complete
                await send_relay_json(
                    {
                        "type": "text",
                        "token": token,
                        "last": False,
                        "interruptible": not terminal_response,
                        "preemptible": not terminal_response,
                        "lang": "en-US",
                    }
                )
            if not session.interrupted:
                terminal_response = session.objective_complete
                await send_relay_json(
                    {
                        "type": "text",
                        "token": "",
                        "last": True,
                        "interruptible": not terminal_response,
                        "preemptible": not terminal_response,
                        "lang": "en-US",
                    }
                )
            await persist_session(terminal=session.objective_complete)
            if session.objective_complete:
                await asyncio.sleep(
                    voice_terminal_end_delay_seconds(session.last_assistant_text)
                )
                # Keep handoffData metadata-only. Twilio does not treat this field as sensitive-data safe storage.
                await send_relay_json(
                    {
                        "type": "end",
                        "handoffData": json.dumps(
                            {
                                "reasonCode": session.handoff_reason
                                or session.latest_result.call_result
                                or "voice-session-complete",
                                "attempt_id": session.attempt_id,
                                "do_not_call": session.latest_result.do_not_call,
                            }
                        ),
                    }
                )
        except asyncio.CancelledError:
            raise

    async def send_live_handoff_end(reason: str) -> None:
        session.request_handoff(reason)
        await persist_session(terminal=True)
        # Keep handoffData metadata-only. Do not include transcripts, phone numbers, PCI, PHI, or other PII.
        await send_relay_json(
            {
                "type": "end",
                "handoffData": json.dumps(
                    {
                        "reasonCode": "live-agent-requested",
                        "trigger": reason,
                        "attempt_id": session.attempt_id,
                    }
                ),
            }
        )

    try:
        while True:
            message = await websocket.receive_json()
            message_type = str(message.get("type") or "").strip().lower()
            if message_type == "setup":
                custom_parameters = (
                    message.get("customParameters")
                    if isinstance(message.get("customParameters"), dict)
                    else {}
                )
                raw_custom_attempt_id = str(
                    custom_parameters.get("attempt_id") or ""
                ).strip()
                setup_call_sid = str(message.get("callSid") or "").strip() or None
                if twilio_validate_signature() and (
                    setup_call_sid != call_sid
                    or (
                        attempt_id is not None
                        and raw_custom_attempt_id != str(attempt_id)
                    )
                    or (attempt_id is None and bool(raw_custom_attempt_id))
                ):
                    await websocket.close(code=1008)
                    return
                if (
                    not twilio_validate_signature()
                    and session.attempt_id is None
                    and raw_custom_attempt_id.isdigit()
                ):
                    session.attempt_id = int(raw_custom_attempt_id)
                session.append_setup(message)
                session_key = voice_call_attempt_key(
                    session.attempt_id, session.call_sid, session.session_id
                )
                _voice_relay_sessions[session_key] = session
                await persist_session()
            elif message_type == "prompt":
                if message.get("last") is False:
                    continue
                caller_text = str(
                    message.get("voicePrompt") or message.get("prompt") or ""
                ).strip()
                if not caller_text:
                    continue
                await cancel_active_response()
                if (
                    session.is_general_voice_agent
                    and session.live_handoff_requested_by_text(caller_text)
                ):
                    await send_live_handoff_end("keyword")
                    continue
                ivr_selection = session.record_ivr_navigation(caller_text)
                if ivr_selection is not None:
                    await send_relay_json(
                        {
                            "type": "sendDigits",
                            "digits": ivr_selection.send_digits,
                        }
                    )
                    await persist_session()
                    continue
                if session.record_ivr_listen(caller_text):
                    await persist_session()
                    continue
                active_response_task = asyncio.create_task(
                    run_voice_response_with_deadline(session, send_text_stream, caller_text)
                )
            elif message_type == "interrupt":
                session.append_interrupt(message)
                await cancel_active_response()
                await persist_session()
            elif message_type == "dtmf":
                digit = session.append_dtmf(message)
                await cancel_active_response()
                if digit == "0":
                    await send_live_handoff_end("dtmf-0")
                else:
                    await persist_session()
            elif message_type == "error":
                session.append_error(message)
                await cancel_active_response()
                await persist_session(terminal=True)
                await send_relay_json(
                    {
                        "type": "end",
                        "handoffData": json.dumps(
                            {
                                "reasonCode": "relay_error",
                                "attempt_id": session.attempt_id,
                            }
                        ),
                    }
                )
            else:
                session.transcript.append(f"relay_unknown: {message_type or 'unknown'}")
                await persist_session()
    except WebSocketDisconnect:
        await cancel_active_response()
        await persist_session(terminal=True)
    finally:
        await cancel_active_response()
        for key, value in list(_voice_relay_sessions.items()):
            if value is session:
                _voice_relay_sessions.pop(key, None)


@app.get("/api/admin/automation-health", response_model=AutomationHealthOut)
async def get_admin_automation_health(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutomationHealthOut:
    require_admin_operator(request)
    return await build_automation_health(db, config=automation_runtime_config())


@app.get("/api/admin/product-events/summary", response_model=ProductEventSummaryOut)
async def get_admin_product_event_summary(
    request: Request,
    since_hours: int = Query(default=168, ge=1, le=8760),
    event_name: str | None = Query(default=None, min_length=1, max_length=128),
    db: AsyncSession = Depends(get_db),
) -> ProductEventSummaryOut:
    require_admin_operator(request)
    summary = await build_product_event_summary(
        db, since_hours=since_hours, event_name=event_name
    )
    return ProductEventSummaryOut.model_validate(summary)


@app.get(
    "/api/admin/autopilot/quote-yield-summary",
    response_model=AutopilotQuoteYieldSummaryOut,
)
async def get_admin_autopilot_quote_yield_summary(
    request: Request,
    since_hours: int = Query(default=720, ge=1, le=2160),
    db: AsyncSession = Depends(get_db),
) -> AutopilotQuoteYieldSummaryOut:
    require_admin_operator(request)
    summary = await build_autopilot_quote_yield_summary(db, since_hours=since_hours)
    return AutopilotQuoteYieldSummaryOut.model_validate(summary)


@app.get("/api/admin/launch-interest/summary", response_model=LaunchInterestSummaryOut)
async def get_admin_launch_interest_summary(
    request: Request,
    recent_limit: int = Query(default=10, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
) -> LaunchInterestSummaryOut:
    require_operator(request)
    summary = await build_launch_interest_summary(db, recent_limit=recent_limit)
    return LaunchInterestSummaryOut.model_validate(summary)


@app.get("/api/admin/launch-interest", response_model=LaunchInterestListOut)
async def list_admin_launch_interest(
    request: Request,
    status: str | None = Query(default=None, min_length=1, max_length=32),
    package_id: str | None = Query(default=None, min_length=1, max_length=80),
    state: str | None = Query(default=None, min_length=1, max_length=32),
    timing: str | None = Query(default=None, min_length=1, max_length=80),
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
) -> LaunchInterestListOut:
    require_operator(request)
    payload = await build_launch_interest_queue(
        db,
        status=status,
        package_id=package_id,
        state=state,
        timing=timing,
        limit=limit,
    )
    return LaunchInterestListOut.model_validate(payload)


@app.patch(
    "/api/admin/launch-interest/{interest_id}",
    response_model=LaunchInterestQueueItemOut,
)
async def update_admin_launch_interest(
    interest_id: int,
    req: LaunchInterestUpdateRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> LaunchInterestQueueItemOut:
    operator_email, operator_name, _ = require_operator(request)
    interest = await db.get(LaunchInterest, interest_id)
    if interest is None:
        raise HTTPException(status_code=404, detail="Launch interest not found")

    updates = req.model_dump(exclude_unset=True)
    if not updates:
        return LaunchInterestQueueItemOut.model_validate(
            serialize_launch_interest_queue_item(interest)
        )

    now = utc_now()
    previous_status = launch_interest_status(interest.status)
    previous_note = interest.internal_note
    previous_invite_approval_status = launch_invite_approval_status(
        interest.invite_approval_status
    )
    previous_invite_approval_note = interest.invite_approval_note
    status_changed = False
    note_changed = False
    invite_approval_changed = False

    if "status" in updates:
        next_status = require_launch_interest_status(updates.get("status"))
        status_changed = next_status != previous_status
        interest.status = next_status
        if next_status != "new" and interest.reviewed_at is None:
            interest.reviewed_at = now

    if "internal_note" in updates:
        next_note = normalize_launch_interest_internal_note(
            updates.get("internal_note")
        )
        note_changed = next_note != previous_note
        interest.internal_note = next_note
        if note_changed and interest.reviewed_at is None:
            interest.reviewed_at = now

    if "invite_approval_status" in updates:
        next_invite_approval_status = require_launch_invite_approval_status(
            updates.get("invite_approval_status")
        )
        invite_approval_changed = (
            next_invite_approval_status != previous_invite_approval_status
        )
        interest.invite_approval_status = next_invite_approval_status

    if "invite_approval_note" in updates:
        next_invite_approval_note = normalize_launch_invite_approval_note(
            updates.get("invite_approval_note")
        )
        invite_approval_changed = (
            invite_approval_changed
            or next_invite_approval_note != previous_invite_approval_note
        )
        interest.invite_approval_note = next_invite_approval_note

    if invite_approval_changed:
        if (
            launch_invite_approval_status(interest.invite_approval_status)
            == "not_reviewed"
        ):
            interest.invite_approval_reviewed_at = None
            interest.invite_approval_reviewed_by = None
        else:
            interest.invite_approval_reviewed_at = now
            interest.invite_approval_reviewed_by = operator_name or operator_email

    if (
        launch_invite_approval_status(interest.invite_approval_status)
        == "approved_for_future_send"
    ):
        final_readiness = evaluate_launch_interest_readiness(interest)
        if not final_readiness["launch_ready"]:
            raise HTTPException(
                status_code=422,
                detail="Invite approval requires a launch-ready reviewed interest",
            )

    if status_changed or note_changed or invite_approval_changed:
        interest.updated_at = now
        safe_base_payload = {
            "launch_interest_id": interest.id,
            "package_id": interest.package_id,
            "status": launch_interest_status(interest.status),
            "reviewed_at_recorded": interest.reviewed_at is not None,
            "invite_approval_status": launch_invite_approval_status(
                interest.invite_approval_status
            ),
            "invite_approval_reviewed_at_recorded": interest.invite_approval_reviewed_at
            is not None,
            "invite_approval_reviewer_recorded": bool(
                interest.invite_approval_reviewed_by
            ),
            "invite_sent": False,
            "email_draft_created": False,
            "email_provider_called": False,
            "notification_created": False,
            "queue_executed": False,
            "payment_collected": False,
            "checkout_session_created": False,
            "subscription_started": False,
            "dealer_outreach_started": False,
        }
        if status_changed:
            await record_audit_event(
                db,
                actor_type="operator",
                actor_id=operator_email,
                event_type="launch_interest.status_changed",
                entity_type="launch_interest",
                entity_id=str(interest.id),
                payload={
                    **safe_base_payload,
                    "previous_status": previous_status,
                    "next_status": launch_interest_status(interest.status),
                },
            )
        if note_changed:
            await record_audit_event(
                db,
                actor_type="operator",
                actor_id=operator_email,
                event_type="launch_interest.note_changed",
                entity_type="launch_interest",
                entity_id=str(interest.id),
                payload={
                    **safe_base_payload,
                    "previous_note_present": bool(previous_note),
                    "next_note_present": bool(interest.internal_note),
                    "next_note_length": len(interest.internal_note or ""),
                },
            )
        if invite_approval_changed:
            await record_audit_event(
                db,
                actor_type="operator",
                actor_id=operator_email,
                event_type="launch_interest.invite_approval_changed",
                entity_type="launch_interest",
                entity_id=str(interest.id),
                payload={
                    **safe_base_payload,
                    "previous_invite_approval_status": previous_invite_approval_status,
                    "next_invite_approval_status": launch_invite_approval_status(
                        interest.invite_approval_status
                    ),
                    "previous_invite_approval_note_present": bool(
                        previous_invite_approval_note
                    ),
                    "next_invite_approval_note_present": bool(
                        interest.invite_approval_note
                    ),
                    "next_invite_approval_note_length": len(
                        interest.invite_approval_note or ""
                    ),
                },
            )
        await record_product_event(
            db,
            event_name="launch_interest_operator_updated",
            actor_type="operator",
            entity_type="launch_interest",
            entity_id=interest.id,
            source="operator_launch_interest_queue",
            route=request.url.path,
            properties={
                "package_id": interest.package_id,
                "previous_status": previous_status,
                "status": launch_interest_status(interest.status),
                "status_changed": status_changed,
                "note_changed": note_changed,
                "note_present": bool(interest.internal_note),
                "reviewed_at_recorded": interest.reviewed_at is not None,
                "invite_approval_changed": invite_approval_changed,
                "invite_approval_status": launch_invite_approval_status(
                    interest.invite_approval_status
                ),
                "invite_approval_note_present": bool(interest.invite_approval_note),
                "invite_approval_reviewed_at_recorded": interest.invite_approval_reviewed_at
                is not None,
                "invite_sent": False,
                "email_draft_created": False,
                "email_provider_called": False,
                "notification_created": False,
                "queue_executed": False,
                "payment_collected": False,
                "checkout_session_created": False,
                "subscription_started": False,
                "dealer_outreach_started": False,
            },
        )

    await db.commit()
    await db.refresh(interest)
    return LaunchInterestQueueItemOut.model_validate(
        serialize_launch_interest_queue_item(interest)
    )


async def operator_user_id_for_email(db: AsyncSession, email: str) -> int | None:
    normalized = normalize_operator_email(email)
    if not normalized:
        return None
    result = await db.execute(
        select(OperatorUser.id)
        .where(OperatorUser.email == normalized, OperatorUser.active.is_(True))
        .limit(1)
    )
    return result.scalar_one_or_none()


@app.get(
    "/api/admin/launch-interest-evidence-snapshots",
    response_model=LaunchInterestEvidenceSnapshotListOut,
)
async def list_admin_launch_interest_evidence_snapshots(
    request: Request,
    launch_interest_id: int | None = Query(default=None, ge=1),
    limit: int = Query(default=50, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> LaunchInterestEvidenceSnapshotListOut:
    require_operator(request)
    query = select(LaunchInterestEvidenceSnapshot).order_by(
        LaunchInterestEvidenceSnapshot.created_at.desc(),
        LaunchInterestEvidenceSnapshot.id.desc(),
    )
    if launch_interest_id is not None:
        query = query.where(
            LaunchInterestEvidenceSnapshot.launch_interest_id == launch_interest_id
        )
    result = await db.execute(query.limit(limit))
    snapshots = [
        await serialize_launch_interest_evidence_snapshot_with_current_state(
            db, snapshot
        )
        for snapshot in result.scalars().all()
    ]
    return LaunchInterestEvidenceSnapshotListOut.model_validate(
        {"snapshots": snapshots}
    )


@app.get(
    "/api/admin/launch-interest-evidence-snapshots/{snapshot_id}",
    response_model=LaunchInterestEvidenceSnapshotOut,
)
async def get_admin_launch_interest_evidence_snapshot(
    snapshot_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> LaunchInterestEvidenceSnapshotOut:
    require_operator(request)
    snapshot = await db.get(LaunchInterestEvidenceSnapshot, snapshot_id)
    if snapshot is None:
        raise HTTPException(
            status_code=404, detail="Launch interest evidence snapshot not found"
        )
    return LaunchInterestEvidenceSnapshotOut.model_validate(
        await serialize_launch_interest_evidence_snapshot_with_current_state(
            db, snapshot
        )
    )


@app.post(
    "/api/admin/launch-interest/{interest_id}/evidence-snapshots",
    response_model=LaunchInterestEvidenceSnapshotOut,
)
async def create_admin_launch_interest_evidence_snapshot(
    interest_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> LaunchInterestEvidenceSnapshotOut:
    operator_email, _, _ = require_operator(request)
    interest = await db.get(LaunchInterest, interest_id)
    if interest is None:
        raise HTTPException(status_code=404, detail="Launch interest not found")

    operator_user_id = await operator_user_id_for_email(db, operator_email)
    snapshot_payload, created = await create_launch_interest_evidence_snapshot(
        db,
        interest,
        operator_user_id=operator_user_id,
    )
    if created:
        await record_audit_event(
            db,
            actor_type="operator",
            actor_id=operator_email,
            event_type="launch_interest.evidence_snapshot_created",
            entity_type="launch_interest_evidence_snapshot",
            entity_id=str(snapshot_payload["id"]),
            payload={
                "launch_interest_id": interest.id,
                "snapshot_key": snapshot_payload["snapshot_key"],
                "fingerprint": snapshot_payload["fingerprint"],
                "status": snapshot_payload["status"],
                "launch_ready": snapshot_payload["launch_ready"],
                "launch_readiness_score": snapshot_payload["launch_readiness_score"],
                "invite_approval_status": snapshot_payload["invite_approval_status"],
                "ui_copy": "Immutable no-send evidence snapshot.",
                "read_only": True,
                "immutable": True,
                "privacy_safe": True,
                "raw_email_included": False,
                "full_zip_included": False,
                "internal_note_text_included": False,
                "approval_note_text_included": False,
                "email_draft_created": False,
                "invite_sent": False,
                "email_provider_called": False,
                "notification_created": False,
                "queue_executed": False,
                "checkout_started": False,
                "payment_collected": False,
                "subscription_started": False,
                "dealer_outreach_started": False,
                "stripe_runtime_used": False,
            },
        )
        await db.commit()

    return LaunchInterestEvidenceSnapshotOut.model_validate(snapshot_payload)


@app.get(
    "/api/admin/launch-interest-release-candidate-bundles",
    response_model=LaunchInterestReleaseCandidateBundleListOut,
)
async def list_admin_launch_interest_release_candidate_bundles(
    request: Request,
    launch_interest_id: int | None = Query(default=None, ge=1),
    limit: int = Query(default=50, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> LaunchInterestReleaseCandidateBundleListOut:
    require_operator(request)
    query = select(LaunchInterestReleaseCandidateBundle).order_by(
        LaunchInterestReleaseCandidateBundle.created_at.desc(),
        LaunchInterestReleaseCandidateBundle.id.desc(),
    )
    if launch_interest_id is not None:
        query = query.where(
            LaunchInterestReleaseCandidateBundle.launch_interest_id
            == launch_interest_id
        )
    result = await db.execute(query.limit(limit))
    bundles = [
        await serialize_launch_interest_release_candidate_bundle_with_current_state(
            db, bundle
        )
        for bundle in result.scalars().all()
    ]
    return LaunchInterestReleaseCandidateBundleListOut.model_validate(
        {"bundles": bundles}
    )


@app.get(
    "/api/admin/launch-interest-release-candidate-bundles/{bundle_id}",
    response_model=LaunchInterestReleaseCandidateBundleOut,
)
async def get_admin_launch_interest_release_candidate_bundle(
    bundle_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> LaunchInterestReleaseCandidateBundleOut:
    require_operator(request)
    bundle = await db.get(LaunchInterestReleaseCandidateBundle, bundle_id)
    if bundle is None:
        raise HTTPException(
            status_code=404, detail="Launch interest release candidate bundle not found"
        )
    return LaunchInterestReleaseCandidateBundleOut.model_validate(
        await serialize_launch_interest_release_candidate_bundle_with_current_state(
            db, bundle
        )
    )


@app.post(
    "/api/admin/launch-interest/{interest_id}/release-candidate-bundles",
    response_model=LaunchInterestReleaseCandidateBundleOut,
)
async def create_admin_launch_interest_release_candidate_bundle(
    interest_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> LaunchInterestReleaseCandidateBundleOut:
    operator_email, _, _ = require_operator(request)
    interest = await db.get(LaunchInterest, interest_id)
    if interest is None:
        raise HTTPException(status_code=404, detail="Launch interest not found")

    operator_user_id = await operator_user_id_for_email(db, operator_email)
    bundle_payload, created = await create_launch_interest_release_candidate_bundle(
        db,
        interest,
        operator_user_id=operator_user_id,
    )
    if created:
        await record_audit_event(
            db,
            actor_type="operator",
            actor_id=operator_email,
            event_type="launch_interest.release_candidate_bundle_created",
            entity_type="launch_interest_release_candidate_bundle",
            entity_id=str(bundle_payload["id"]),
            payload={
                "launch_interest_id": interest.id,
                "bundle_key": bundle_payload["bundle_key"],
                "fingerprint": bundle_payload["fingerprint"],
                "bundle_status": bundle_payload["status"],
                "launch_ready": bundle_payload["launch_ready"],
                "readiness_score": bundle_payload["readiness_score"],
                "approval_status": bundle_payload["approval_status"],
                "evidence_snapshot_ids": bundle_payload["evidence_snapshot_ids"],
                "ui_copy": "Release candidate bundle",
                "review_copy": "Immutable review artifact",
                "ready_copy": "Ready for Launch Review",
                "read_only": True,
                "immutable": True,
                "privacy_safe": True,
                "raw_email_included": False,
                "full_zip_included": False,
                "internal_note_text_included": False,
                "approval_note_text_included": False,
                "email_draft_created": False,
                "invite_sent": False,
                "email_provider_called": False,
                "notification_created": False,
                "queue_executed": False,
                "checkout_started": False,
                "payment_collected": False,
                "subscription_started": False,
                "dealer_outreach_started": False,
                "stripe_runtime_used": False,
            },
        )
        await db.commit()

    return LaunchInterestReleaseCandidateBundleOut.model_validate(bundle_payload)


@app.get(
    "/api/admin/autopilot-activations",
    response_model=list[AutopilotActivationListItemOut],
)
async def list_admin_autopilot_activations(
    request: Request,
    status: str | None = Query(default=None, min_length=1, max_length=64),
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
) -> list[AutopilotActivationListItemOut]:
    require_operator(request)
    query = select(AutopilotActivationRequest).order_by(
        AutopilotActivationRequest.requested_at.desc(),
        AutopilotActivationRequest.id.desc(),
    )
    if status:
        query = query.where(AutopilotActivationRequest.status == status.strip().lower())
    visible_activations: list[AutopilotActivationRequest] = []
    offset = 0
    batch_size = max(limit * 3, 50)
    while len(visible_activations) < limit:
        result = await db.execute(query.offset(offset).limit(batch_size))
        batch = result.scalars().all()
        if not batch:
            break
        visible_activations.extend(
            await filter_visible_operator_autopilot_activations(db, batch)
        )
        offset += len(batch)
    return [
        await serialize_autopilot_activation_list_item(db, activation)
        for activation in visible_activations[:limit]
    ]


@app.get(
    "/api/admin/autopilot-activations/{activation_id}",
    response_model=AutopilotActivationRequestOut,
)
async def get_admin_autopilot_activation(
    activation_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotActivationRequestOut:
    require_operator(request)
    activation = await ensure_visible_operator_autopilot_activation(db, activation_id)
    return await serialize_autopilot_activation(db, activation)


@app.post(
    "/api/admin/autopilot-activations/{activation_id}/internal-comp",
    response_model=AutopilotActivationPaymentGateOut,
)
async def issue_admin_autopilot_internal_comp(
    activation_id: int,
    payload: AutopilotCompActivationRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotActivationPaymentGateOut:
    operator_email, _, _ = require_admin_operator(request)
    activation = await db.get(AutopilotActivationRequest, activation_id)
    if activation is None:
        raise HTTPException(
            status_code=404,
            detail="Autopilot activation not found",
        )
    if activation.status == "cancelled":
        raise HTTPException(
            status_code=409,
            detail="Cancelled Autopilot activation cannot be comped",
        )
    buyer = await db.get(Buyer, activation.buyer_id)
    vehicle_request = await db.get(
        VehicleRequest,
        activation.vehicle_request_id,
    )
    if (
        buyer is None
        or vehicle_request is None
        or vehicle_request.buyer_id != buyer.id
    ):
        raise HTTPException(
            status_code=409,
            detail="Autopilot activation scope is invalid",
        )

    try:
        payment, created = await issue_internal_comp_autopilot_activation(
            db,
            activation=activation,
            buyer=buyer,
        )
    except AutopilotCompActivationError as exc:
        status_code = (
            403
            if exc.reason_code
            == "autopilot_comp_internal_buyer_required"
            else 409
        )
        raise HTTPException(
            status_code=status_code,
            detail=exc.reason_code,
        ) from exc

    event_suffix = "activated" if created else "reused"
    event_payload = {
        "buyer_id": buyer.id,
        "vehicle_request_id": vehicle_request.id,
        "activation_request_id": activation.id,
        "activation_payment_id": payment.id,
        "reason_code": payload.reason_code,
        "internal_comp_activation": True,
        "internal_buyer_verified": True,
        "nominal_amount_cents": payment.amount_cents,
        "cash_value_cents": 0,
        "revenue_eligible": False,
        "payment_collected": False,
        "external_provider_called": False,
        "public_checkout_enabled": False,
    }
    await record_audit_event(
        db,
        actor_type="operator",
        actor_id=operator_email,
        event_type=f"autopilot.internal_comp_{event_suffix}",
        entity_type="autopilot_activation_payment",
        entity_id=str(payment.id),
        payload=event_payload,
    )
    if created:
        await record_product_event(
            db,
            event_name="autopilot_internal_comp_activated",
            actor_type="operator",
            buyer_id=buyer.id,
            vehicle_request_id=vehicle_request.id,
            entity_type="autopilot_activation_payment",
            entity_id=payment.id,
            source="operator_autopilot_canary",
            route=request.url.path,
            properties=event_payload,
            suppress_errors=False,
        )
    await db.commit()
    await db.refresh(payment)
    return AutopilotActivationPaymentGateOut.model_validate(
        payment_gate_summary(payment)
    )


@app.post(
    "/api/admin/autopilot-activations/{activation_id}/internal-canary-plan",
    response_model=AutopilotOutreachPlanOut,
)
async def prepare_admin_autopilot_internal_canary_plan(
    activation_id: int,
    payload: AutopilotInternalCanaryPlanRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotOutreachPlanOut:
    operator_email, _, _ = require_admin_operator(request)
    activation = await db.get(AutopilotActivationRequest, activation_id)
    if activation is None:
        raise HTTPException(
            status_code=404,
            detail="Autopilot activation not found",
        )
    buyer = await db.get(Buyer, activation.buyer_id)
    vehicle_request = await db.get(
        VehicleRequest,
        activation.vehicle_request_id,
    )
    payment = await get_autopilot_activation_payment(
        db,
        activation_request_id=activation.id,
    )
    if buyer is None or vehicle_request is None:
        raise HTTPException(
            status_code=409,
            detail="internal_canary_activation_scope_mismatch",
        )

    try:
        contact = await prepare_internal_canary_contact_and_draft(
            db,
            activation=activation,
            payment=payment,
            buyer=buyer,
            vehicle_request=vehicle_request,
            recipient=payload.recipient,
        )
        await run_autopilot_automated_policy_review(
            db,
            activation=activation,
            vehicle_request=vehicle_request,
            route=request.url.path,
        )
        run, _run_created = await _create_system_autopilot_outreach_run(
            db,
            activation=activation,
            vehicle_request=vehicle_request,
        )
        plan_records = await prepare_internal_canary_target_plan(
            db,
            activation=activation,
            payment=payment,
            buyer=buyer,
            vehicle_request=vehicle_request,
            run=run,
            contact=contact,
            created_by_operator_id=await operator_user_id_for_email(
                db,
                operator_email,
            ),
        )
        context = await ensure_paid_autopilot_outreach_plan(
            db,
            activation=activation,
            vehicle_request=vehicle_request,
            request=request,
        )
    except AutopilotInternalCanaryError as exc:
        await db.rollback()
        status_code = (
            400
            if exc.reason_code
            == "internal_canary_recipient_not_otdzen_owned"
            else 409
        )
        raise HTTPException(
            status_code=status_code,
            detail=exc.reason_code,
        ) from exc

    context_run, context_target_set, context_envelope_set, approval_gate = (
        context
    )
    if (
        context_run.id != run.id
        or context_target_set.id != plan_records.target_set.id
        or context_envelope_set.id != plan_records.envelope_set.id
        or approval_gate.status != GateStatus.PENDING
    ):
        await db.rollback()
        raise HTTPException(
            status_code=409,
            detail="internal_canary_review_plan_context_mismatch",
        )

    event_payload = {
        "buyer_id": buyer.id,
        "vehicle_request_id": vehicle_request.id,
        "activation_request_id": activation.id,
        "activation_payment_id": payment.id if payment is not None else None,
        "outreach_run_id": run.id,
        "target_set_id": plan_records.target_set.id,
        "envelope_set_id": plan_records.envelope_set.id,
        "target_envelope_id": plan_records.envelope.id,
        "approval_gate_id": approval_gate.id,
        "recipient_sha256": plan_records.contact.recipient_sha256,
        "internal_canary": True,
        "otdzen_owned_recipient": True,
        "recipient_count": 1,
        "approval_required": True,
        "approval_digest_created": False,
        "outbound_records_created": False,
        "external_provider_called": False,
        "raw_recipient_included": False,
        "created": plan_records.created,
        "outbound_side_effect_delta": plan_records.outbound_side_effect_delta,
    }
    await record_audit_event(
        db,
        actor_type="operator",
        actor_id=operator_email,
        event_type=(
            "autopilot.internal_canary_plan_prepared"
            if plan_records.created
            else "autopilot.internal_canary_plan_reused"
        ),
        entity_type="autopilot_outreach_run",
        entity_id=str(run.id),
        payload=event_payload,
    )
    await record_product_event(
        db,
        event_name=(
            "autopilot_internal_canary_plan_prepared"
            if plan_records.created
            else "autopilot_internal_canary_plan_reused"
        ),
        actor_type="operator",
        buyer_id=buyer.id,
        vehicle_request_id=vehicle_request.id,
        entity_type="autopilot_outreach_run",
        entity_id=run.id,
        source="operator_autopilot_canary",
        route=request.url.path,
        properties=event_payload,
        suppress_errors=False,
    )
    await db.commit()

    refreshed_context = (
        await db.get(AutopilotOutreachRun, context_run.id),
        await db.get(AutopilotDealerTargetSet, context_target_set.id),
        await db.get(AutopilotTargetEnvelopeSet, context_envelope_set.id),
        await db.get(ApprovalGate, approval_gate.id),
    )
    if any(item is None for item in refreshed_context):
        raise HTTPException(
            status_code=409,
            detail="internal_canary_review_plan_context_changed",
        )
    return await serialize_autopilot_outreach_plan(
        db,
        vehicle_request=vehicle_request,
        activation=activation,
        context=refreshed_context,  # type: ignore[arg-type]
    )


async def record_autopilot_evidence_pack_viewed(
    db: AsyncSession,
    request: Request,
    *,
    operator_email: str,
    activation: AutopilotActivationRequest,
    evidence_pack: dict[str, Any],
    entity_type: str,
    entity_id: str | int,
) -> None:
    payload = {
        "buyer_id": activation.buyer_id,
        "vehicle_request_id": activation.vehicle_request_id,
        "activation_request_id": activation.id,
        "staged_run_id": evidence_pack.get("staged_run_id"),
        "evidence_pack_id": evidence_pack.get("evidence_pack_id"),
        "outreach_triggered": False,
        "outbound_records_created": False,
    }
    try:
        async with db.begin_nested():
            await record_audit_event(
                db,
                actor_type="operator",
                actor_id=operator_email,
                event_type="autopilot.evidence_pack_viewed",
                entity_type=entity_type,
                entity_id=str(entity_id),
                payload=payload,
            )
    except Exception:
        logger.exception("Autopilot evidence pack audit event write failed")
    await record_product_event(
        db,
        event_name="autopilot_evidence_pack_viewed",
        actor_type="operator",
        buyer_id=activation.buyer_id,
        vehicle_request_id=activation.vehicle_request_id,
        entity_type=entity_type,
        entity_id=entity_id,
        source="operator_autopilot_queue",
        route=request.url.path,
        properties=payload,
    )


@app.get(
    "/api/admin/autopilot-activations/{activation_id}/evidence-pack",
    response_model=AutopilotEvidencePackOut,
)
async def get_admin_autopilot_activation_evidence_pack(
    activation_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotEvidencePackOut:
    operator_email, _, _ = require_operator(request)
    activation = await ensure_visible_operator_autopilot_activation(db, activation_id)
    pack = await build_autopilot_evidence_pack(db, activation=activation)
    await record_autopilot_evidence_pack_viewed(
        db,
        request,
        operator_email=operator_email,
        activation=activation,
        evidence_pack=pack,
        entity_type="autopilot_activation_request",
        entity_id=activation.id,
    )
    await db.commit()
    return AutopilotEvidencePackOut.model_validate(pack)


@app.get(
    "/api/admin/autopilot-activations/{activation_id}/execution-readiness",
    response_model=AutopilotExecutionReadinessOut,
)
async def get_admin_autopilot_activation_execution_readiness(
    activation_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotExecutionReadinessOut:
    require_operator(request)
    activation = await ensure_visible_operator_autopilot_activation(db, activation_id)
    payload = await build_autopilot_execution_readiness(db, activation=activation)
    return AutopilotExecutionReadinessOut.model_validate(payload)


async def prepare_admin_autopilot_kickoff_plan(
    activation_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotKickoffPlanOut:
    operator_email, _, _ = require_operator(request)
    activation = await ensure_visible_operator_autopilot_activation(db, activation_id)
    vehicle_request = await db.get(VehicleRequest, activation.vehicle_request_id)
    if vehicle_request is None:
        raise HTTPException(status_code=404, detail="Request not found")

    plan = build_autopilot_kickoff_plan(
        vehicle_request=vehicle_request,
        readiness_snapshot=activation.readiness_snapshot_json or {},
    )
    now = utc_now()
    activation.kickoff_plan_json = plan
    activation.status = "kickoff_plan_prepared"
    activation.reviewed_at = now
    activation.reviewed_by_operator_id = await operator_user_id_for_email(
        db, operator_email
    )
    activation.updated_at = now
    await record_audit_event(
        db,
        actor_type="operator",
        actor_id=operator_email,
        event_type="autopilot.kickoff_plan_prepared",
        entity_type="autopilot_activation_request",
        entity_id=str(activation.id),
        payload={
            "buyer_id": activation.buyer_id,
            "vehicle_request_id": activation.vehicle_request_id,
            "status": activation.status,
            "plan_only": True,
            "outreach_triggered": False,
            "forbidden_actions": plan.get("forbidden_actions", []),
        },
    )
    await record_product_event(
        db,
        event_name="autopilot_kickoff_plan_prepared",
        actor_type="operator",
        buyer_id=activation.buyer_id,
        vehicle_request_id=activation.vehicle_request_id,
        entity_type="autopilot_activation_request",
        entity_id=activation.id,
        source="operator_autopilot_queue",
        route=request.url.path,
        properties={
            "status": activation.status,
            "plan_only": True,
            "outreach_triggered": False,
            "forbidden_action_count": len(plan.get("forbidden_actions", [])),
        },
    )
    await db.commit()
    await db.refresh(activation)
    return AutopilotKickoffPlanOut(
        activation=await serialize_autopilot_activation(db, activation),
        plan=activation.kickoff_plan_json or {},
    )


async def build_autopilot_dealer_set_summary(
    db: AsyncSession,
    *,
    vehicle_request: VehicleRequest,
) -> dict[str, Any]:
    conversations = await load_request_conversation_pairs(
        db, vehicle_request.id, exclude_internal_dealers=True
    )
    dealer_result = await db.execute(select(Dealer).where(Dealer.active.is_(True)))
    matching_dealers = [
        dealer
        for dealer in dealer_result.scalars().all()
        if not is_internal_dealer_record(dealer)
        and brand_matches_make(dealer.franchise_brand, vehicle_request.make)
    ]
    return {
        "source": "existing_request_context",
        "conversation_count": len(conversations),
        "matching_dealer_count": len(matching_dealers),
        "available_dealer_count": len(conversations) or len(matching_dealers),
        "dealer_context_present": bool(conversations or matching_dealers),
    }


async def quote_context_summary(
    db: AsyncSession,
    *,
    vehicle_request_id: int,
) -> dict[str, bool | int]:
    quote_count = int(
        (
            await db.execute(
                select(func.count(Quote.id)).where(
                    Quote.vehicle_request_id == vehicle_request_id,
                    Quote.status != QuoteStatus.SUPERSEDED,
                )
            )
        ).scalar_one()
        or 0
    )
    verified_quote_count = int(
        (
            await db.execute(
                select(func.count(Quote.id)).where(
                    Quote.vehicle_request_id == vehicle_request_id,
                    Quote.status == QuoteStatus.VERIFIED,
                )
            )
        ).scalar_one()
        or 0
    )
    return {
        "quote_count": quote_count,
        "verified_quote_count": verified_quote_count,
        "quote_data_available": quote_count > 0,
        "verified_quote_available": verified_quote_count > 0,
    }


AUTOPILOT_AUTHORIZATION_KIND = "autopilot_outreach_authorization"
AUTOPILOT_AUTHORIZATION_GATE_TYPE = GateType.OUTBOUND_MESSAGE
AUTOPILOT_TARGET_SET_REVIEW_KIND = "autopilot_dealer_target_set_review"
AUTOPILOT_TARGET_SET_REVIEW_GATE_TYPE = GateType.OUTBOUND_MESSAGE
AUTOPILOT_TARGET_SET_REVIEW_FORBIDDEN_SIDE_EFFECTS = [
    "no dealer contact by this target-set review",
    "no email send",
    "no webform submit",
    "no SMS send",
    "no voice call",
    "no live chat",
    "no contact discovery",
    "no conversation bootstrap",
    "no message creation",
    "no money, credit, title, trade, deposit, contract, or signature action",
]
AUTOPILOT_TARGET_ENVELOPE_REVIEW_KIND = "autopilot_target_envelope_review"
AUTOPILOT_TARGET_ENVELOPE_REVIEW_GATE_TYPE = GateType.OUTBOUND_MESSAGE
AUTOPILOT_TARGET_ENVELOPE_REVIEW_FORBIDDEN_SIDE_EFFECTS = [
    "no dealer contact by this message-preview review",
    "no email send",
    "no webform submit",
    "no SMS send",
    "no voice call",
    "no live chat",
    "no contact discovery",
    "no conversation bootstrap",
    "no Message row creation",
    "no outbound channel record creation",
    "no money, credit, title, trade, deposit, contract, or signature action",
]


def _safe_preview(value: Any, *, limit: int = 2000) -> str:
    text = str(value or "").strip()
    return text[:limit]


def _activation_plan(activation: AutopilotActivationRequest) -> dict[str, Any]:
    return (
        activation.kickoff_plan_json
        if isinstance(activation.kickoff_plan_json, dict)
        else {}
    )


def _kickoff_draft_packet(
    activation: AutopilotActivationRequest,
) -> dict[str, Any] | None:
    plan = _activation_plan(activation)
    packet = plan.get("kickoff_draft_packet")
    return packet if isinstance(packet, dict) else None


def autopilot_policy_check_metadata(
    packet: dict[str, Any] | None,
    *,
    checked_at: str,
) -> dict[str, Any]:
    if packet is None:
        return {}
    return {
        "policy_checked_at": checked_at,
        "policy_checked_template_id": packet.get("template_id"),
        "policy_checked_template_version": packet.get("template_version"),
        "policy_checked_draft_fingerprint": packet.get("draft_fingerprint"),
    }


def with_autopilot_policy_check_metadata(
    policy_payload: dict[str, Any],
    *,
    packet: dict[str, Any] | None,
    checked_at: str,
) -> dict[str, Any]:
    if packet is None:
        return policy_payload
    metadata = autopilot_policy_check_metadata(packet, checked_at=checked_at)
    return {**policy_payload, **metadata}


def apply_autopilot_policy_check_metadata(
    packet: dict[str, Any],
    policy_payload: dict[str, Any],
    *,
    checked_at: str,
) -> dict[str, Any]:
    stamped_policy_payload = with_autopilot_policy_check_metadata(
        policy_payload, packet=packet, checked_at=checked_at
    )
    packet.update(autopilot_policy_check_metadata(packet, checked_at=checked_at))
    packet["policy_decision_json"] = stamped_policy_payload
    return stamped_policy_payload


def autopilot_kickoff_draft_snapshot(
    *,
    packet: dict[str, Any] | None,
    recommended_first_channel: str | None,
    dealer_set_summary: dict[str, Any],
    policy_payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    source = packet or {}
    policy = policy_payload if isinstance(policy_payload, dict) else {}
    return {
        "draft_status": source.get("draft_status"),
        "prepared_at": source.get("prepared_at"),
        "subject_preview": _safe_preview(source.get("subject"), limit=240)
        if packet
        else None,
        "recommended_first_channel": recommended_first_channel,
        "dealer_set_summary": source.get("dealer_set_summary")
        if packet
        else dealer_set_summary,
        "template_metadata_status": "available"
        if source.get("template_id") and source.get("draft_fingerprint")
        else "missing",
        "template_id": source.get("template_id"),
        "template_version": source.get("template_version"),
        "template_purpose": source.get("template_purpose"),
        "template_risk_level": source.get("template_risk_level"),
        "requires_policy_check": bool(source.get("requires_policy_check")),
        "allowed_channels": list(source.get("allowed_channels") or []),
        "template_inputs_summary": source.get("template_inputs_summary")
        if isinstance(source.get("template_inputs_summary"), dict)
        else {},
        "draft_fingerprint": source.get("draft_fingerprint"),
        "policy_checked_at": policy.get("policy_checked_at")
        or source.get("policy_checked_at"),
        "policy_checked_template_id": policy.get("policy_checked_template_id")
        or source.get("policy_checked_template_id"),
        "policy_checked_template_version": policy.get("policy_checked_template_version")
        or source.get("policy_checked_template_version"),
        "policy_checked_draft_fingerprint": policy.get(
            "policy_checked_draft_fingerprint"
        )
        or source.get("policy_checked_draft_fingerprint"),
    }


def _autopilot_authorization_gate_matches(
    gate: ApprovalGate, activation: AutopilotActivationRequest
) -> bool:
    metadata = gate.metadata_json if isinstance(gate.metadata_json, dict) else {}
    return (
        metadata.get("kind") == AUTOPILOT_AUTHORIZATION_KIND
        and int(metadata.get("activation_request_id") or 0) == activation.id
        and gate.buyer_id == activation.buyer_id
        and gate.vehicle_request_id == activation.vehicle_request_id
    )


async def autopilot_authorization_gates(
    db: AsyncSession,
    *,
    activation: AutopilotActivationRequest,
) -> list[ApprovalGate]:
    result = await db.execute(
        select(ApprovalGate)
        .where(
            ApprovalGate.buyer_id == activation.buyer_id,
            ApprovalGate.vehicle_request_id == activation.vehicle_request_id,
            ApprovalGate.gate_type == AUTOPILOT_AUTHORIZATION_GATE_TYPE,
        )
        .order_by(ApprovalGate.created_at.desc(), ApprovalGate.id.desc())
    )
    return [
        gate
        for gate in result.scalars().all()
        if _autopilot_authorization_gate_matches(gate, activation)
    ]


def choose_autopilot_authorization_gate(
    gates: list[ApprovalGate],
) -> ApprovalGate | None:
    for status in (GateStatus.PENDING, GateStatus.APPROVED):
        for gate in gates:
            if gate.status == status:
                return gate
    return gates[0] if gates else None


async def autopilot_authorization_gate(
    db: AsyncSession,
    *,
    activation: AutopilotActivationRequest,
) -> ApprovalGate | None:
    return choose_autopilot_authorization_gate(
        await autopilot_authorization_gates(db, activation=activation)
    )


def build_autopilot_authorization_scope(
    *,
    activation: AutopilotActivationRequest,
    vehicle_request: VehicleRequest,
    kickoff_draft_packet: dict[str, Any],
) -> dict[str, Any]:
    policy_decision = kickoff_draft_packet.get("policy_decision_json")
    if not isinstance(policy_decision, dict):
        policy_decision = {}
    return {
        "kind": AUTOPILOT_AUTHORIZATION_KIND,
        "vehicle_request_id": vehicle_request.id,
        "activation_request_id": activation.id,
        "kickoff_draft_status": kickoff_draft_packet.get("draft_status"),
        "draft_subject_preview": _safe_preview(
            kickoff_draft_packet.get("subject"), limit=240
        ),
        "template_id": kickoff_draft_packet.get("template_id"),
        "template_version": kickoff_draft_packet.get("template_version"),
        "draft_fingerprint": kickoff_draft_packet.get("draft_fingerprint"),
        "policy_checked_template_id": kickoff_draft_packet.get(
            "policy_checked_template_id"
        ),
        "policy_checked_template_version": kickoff_draft_packet.get(
            "policy_checked_template_version"
        ),
        "policy_checked_draft_fingerprint": kickoff_draft_packet.get(
            "policy_checked_draft_fingerprint"
        ),
        "target_otd": vehicle_request.target_otd,
        "walkaway_otd": vehicle_request.walk_away_otd,
        "finance_mode": enum_value(vehicle_request.finance_mode),
        "allowed_channels_preview": ["email", "webform"],
        "forbidden_side_effects": [
            "no dealer contact by this authorization action",
            "no email send",
            "no webform submit",
            "no SMS send",
            "no voice call",
            "no live chat",
            "no contact discovery",
            "no conversation bootstrap",
            "no message creation",
            "no deposit, payment, credit, title, trade, contract, or signature action",
        ],
        "policy_decision_summary": {
            "allowed": bool(policy_decision.get("allowed")),
            "severity": policy_decision.get("severity"),
            "reason": policy_decision.get("reason"),
            "requires_buyer_approval": bool(
                policy_decision.get("requires_buyer_approval")
            ),
        },
        "disclosure_text": _safe_preview(
            kickoff_draft_packet.get("disclosure_text"), limit=1000
        ),
        "outreach_triggered": False,
        "forbidden_side_effects_confirmed": True,
    }


def update_activation_authorization_snapshot(
    activation: AutopilotActivationRequest,
    *,
    gate: ApprovalGate | None,
    status: str,
    scope: dict[str, Any] | None = None,
) -> None:
    plan = _activation_plan(activation)
    current = (
        plan.get("autopilot_authorization")
        if isinstance(plan.get("autopilot_authorization"), dict)
        else {}
    )
    snapshot = {
        **current,
        "status": status,
        "approval_gate_id": gate.id if gate is not None else None,
        "approval_gate_status": enum_value(gate.status) if gate is not None else None,
        "gate_type": enum_value(gate.gate_type)
        if gate is not None
        else AUTOPILOT_AUTHORIZATION_GATE_TYPE.value,
        "requested_at": (
            gate.created_at.isoformat()
            if gate is not None and gate.created_at is not None
            else current.get("requested_at")
        ),
        "decided_at": (
            gate.decided_at.isoformat()
            if gate is not None and gate.decided_at is not None
            else current.get("decided_at")
        ),
        "scope_summary": scope or current.get("scope_summary") or {},
        "outreach_triggered": False,
        "forbidden_side_effects_confirmed": True,
    }
    activation.kickoff_plan_json = {**plan, "autopilot_authorization": snapshot}
    activation.updated_at = utc_now()


def autopilot_authorization_status_for_gate(
    activation: AutopilotActivationRequest | None, gate: ApprovalGate | None
) -> str:
    if activation is None or _kickoff_draft_packet(activation) is None:
        return "no_draft_yet"
    plan = _activation_plan(activation)
    snapshot = (
        plan.get("autopilot_authorization")
        if isinstance(plan.get("autopilot_authorization"), dict)
        else {}
    )
    if gate is None:
        snapshot_status = str(snapshot.get("status") or "").strip()
        if snapshot_status:
            return snapshot_status
        return "authorization_not_requested"
    if gate.status == GateStatus.PENDING:
        return "pending_buyer_authorization"
    if gate.status == GateStatus.APPROVED:
        return "approved_no_outreach_started"
    if gate.status == GateStatus.REJECTED:
        return "rejected_or_on_hold"
    if gate.status == GateStatus.EXPIRED:
        return "expired"
    return enum_value(gate.status) or "authorization_not_requested"


async def serialize_autopilot_authorization(
    db: AsyncSession,
    *,
    vehicle_request: VehicleRequest,
    activation: AutopilotActivationRequest | None = None,
    gate: ApprovalGate | None = None,
) -> AutopilotAuthorizationOut:
    if activation is None:
        activation = await get_autopilot_activation_for_request(
            db, vehicle_request_id=vehicle_request.id
        )
    if activation is not None and gate is None:
        gate = await autopilot_authorization_gate(db, activation=activation)
    packet = _kickoff_draft_packet(activation) if activation is not None else None
    authorization_snapshot = (
        _activation_plan(activation).get("autopilot_authorization")
        if activation is not None
        and isinstance(
            _activation_plan(activation).get("autopilot_authorization"), dict
        )
        else {}
    )
    scope = (
        gate.metadata_json
        if gate is not None and isinstance(gate.metadata_json, dict)
        else authorization_snapshot.get("scope_summary")
        if isinstance(authorization_snapshot.get("scope_summary"), dict)
        else {}
    )
    status = autopilot_authorization_status_for_gate(activation, gate)
    snapshot_gate_id = (
        authorization_snapshot.get("approval_gate_id")
        if isinstance(authorization_snapshot, dict)
        else None
    )
    snapshot_gate_status = (
        authorization_snapshot.get("approval_gate_status")
        if isinstance(authorization_snapshot, dict)
        else None
    )
    draft_summary = {
        "draft_status": packet.get("draft_status") if packet else None,
        "subject": packet.get("subject") if packet else None,
        "body_preview": _safe_preview(packet.get("body_text"), limit=2400)
        if packet
        else None,
        "webform_message_preview": _safe_preview(
            packet.get("webform_message_preview"), limit=1200
        )
        if packet
        else None,
        "disclosure_text": packet.get("disclosure_text") if packet else None,
    }
    scope_summary = {
        **scope,
        "vehicle_request_id": vehicle_request.id,
        "activation_request_id": activation.id if activation is not None else None,
        "target_otd": vehicle_request.target_otd,
        "walkaway_otd": vehicle_request.walk_away_otd,
        "finance_mode": enum_value(vehicle_request.finance_mode),
        "allowed_channels_preview": scope.get("allowed_channels_preview") or [],
        "forbidden_side_effects": scope.get("forbidden_side_effects") or [],
        "policy_decision_summary": scope.get("policy_decision_summary") or {},
        "outreach_triggered": False,
        "forbidden_side_effects_confirmed": True,
    }
    if status == AUTOPILOT_POLICY_SAFE_AUTHORIZATION_STATUS:
        buyer_safe_explanation = (
            "Automated AI and policy review cleared the policy-safe dealer outreach strategy for this request. "
            "No dealer has been contacted by that review. Money, credit, title, trade, deposit, contract, and signature "
            "actions still require your explicit approval."
        )
    elif status == AUTOPILOT_POLICY_REQUIRED_AUTHORIZATION_STATUS:
        buyer_safe_explanation = (
            "Policy detected an action that requires your explicit approval before Autopilot can continue. "
            "No dealer outreach or sensitive action has been performed."
        )
    elif status == AUTOPILOT_POLICY_BLOCKED_AUTHORIZATION_STATUS:
        buyer_safe_explanation = "Automated policy review blocked the current Autopilot draft. No dealer outreach or sensitive action has been performed."
    else:
        buyer_safe_explanation = (
            "This lets OTDZEN later begin policy-checked dealer outreach for this request. "
            "No dealer has been contacted yet. This approval does not authorize money, credit, title, trade, "
            "deposit, contract, or signature actions. You stay in control."
        )
    return AutopilotAuthorizationOut(
        vehicle_request_id=vehicle_request.id,
        authorization_status=status,
        approval_gate_id=gate.id if gate is not None else snapshot_gate_id,
        approval_gate_status=enum_value(gate.status)
        if gate is not None
        else snapshot_gate_status,
        activation_request_id=activation.id if activation is not None else None,
        draft_summary=draft_summary,
        scope_summary=scope_summary,
        created_at=gate.created_at if gate is not None else None,
        decided_at=gate.decided_at if gate is not None else None,
        buyer_safe_explanation=buyer_safe_explanation,
    )


AUTOPILOT_SIDE_EFFECT_MODELS: dict[str, Any] = {
    "conversations": Conversation,
    "messages": Message,
    "webforms": WebformAttempt,
    "sms_bridge_states": SmsBridgeState,
    "masked_number_bindings": MaskedNumberBinding,
    "voice_calls": VoiceCallAttempt,
    "contact_discovery": ContactDiscoveryAttempt,
    "webchat_transcripts": WebchatTranscript,
    "email_delivery_events": EmailDeliveryEvent,
}


async def autopilot_side_effect_counts(db: AsyncSession) -> dict[str, int]:
    counts: dict[str, int] = {}
    for name, model in AUTOPILOT_SIDE_EFFECT_MODELS.items():
        counts[name] = int(
            (await db.execute(select(func.count(model.id)))).scalar_one() or 0
        )
    return counts


def autopilot_side_effect_delta(
    before: dict[str, int], after: dict[str, int]
) -> dict[str, Any]:
    delta = {
        name: int(after.get(name, 0)) - int(before.get(name, 0))
        for name in sorted(set(before) | set(after))
    }
    return {
        "before": before,
        "after": after,
        "delta": delta,
        "all_zero": all(value == 0 for value in delta.values()),
    }


def autopilot_launch_state_code(
    vehicle_request: VehicleRequest | None, buyer: Buyer | None = None
) -> str | None:
    if vehicle_request is None:
        return None
    return (
        normalize_us_state_code(vehicle_request.purchase_state)
        or normalize_us_state_code(vehicle_request.registration_state)
        or normalize_us_state_code(buyer.home_state if buyer is not None else None)
    )


async def evaluate_launch_eligibility_for_request(
    db: AsyncSession,
    *,
    vehicle_request: VehicleRequest,
    buyer: Buyer | None = None,
    channel: str | None = None,
    disclosure_version: str | None = None,
) -> AutopilotLaunchEligibilityDecision:
    return await evaluate_autopilot_launch_eligibility(
        db,
        state_code=autopilot_launch_state_code(vehicle_request, buyer),
        channel=channel or AUTOPILOT_DRAFT_REVIEW_CHANNEL,
        disclosure_version=disclosure_version
        or AUTOPILOT_DRAFT_REVIEW_DISCLOSURE_VERSION,
    )


async def record_launch_eligibility_events(
    db: AsyncSession,
    request: Request,
    *,
    actor_id: str,
    buyer_id: int | None,
    vehicle_request_id: int | None,
    entity_type: str,
    entity_id: str | int,
    decision: AutopilotLaunchEligibilityDecision,
) -> None:
    event_suffix = "evaluated" if decision.allowed else "blocked"
    payload = {
        "buyer_id": buyer_id,
        "vehicle_request_id": vehicle_request_id,
        "status": decision.status,
        "allowed": decision.allowed,
        "state_code": decision.state_code,
        "channel": decision.channel,
        "disclosure_version": decision.disclosure_version,
        "reason": decision.reason,
        "matched_rule_id": decision.matched_rule_id,
        "matched_rule_count": decision.matched_rule_count,
        "outreach_triggered": False,
        "outbound_records_created": False,
    }
    try:
        async with db.begin_nested():
            await record_audit_event(
                db,
                actor_type="operator",
                actor_id=actor_id,
                event_type=f"autopilot.launch_eligibility_{event_suffix}",
                entity_type=entity_type,
                entity_id=str(entity_id),
                payload=payload,
            )
    except Exception:
        logger.exception("Autopilot launch eligibility audit event write failed")
    await record_product_event(
        db,
        event_name=f"autopilot_launch_eligibility_{event_suffix}",
        actor_type="operator",
        buyer_id=buyer_id,
        vehicle_request_id=vehicle_request_id,
        entity_type=entity_type,
        entity_id=entity_id,
        source="operator_autopilot_queue",
        route=request.url.path,
        properties=payload,
    )


@app.get(
    "/api/admin/autopilot-launch-eligibility",
    response_model=list[AutopilotLaunchEligibilityRuleOut],
)
async def list_admin_autopilot_launch_eligibility(
    request: Request,
    include_inactive: bool = Query(default=False),
    db: AsyncSession = Depends(get_db),
) -> list[AutopilotLaunchEligibilityRuleOut]:
    require_operator(request)
    rules = await list_autopilot_launch_eligibility_rules(
        db, include_inactive=include_inactive
    )
    return [
        AutopilotLaunchEligibilityRuleOut.model_validate(
            serialize_launch_eligibility_rule(rule)
        )
        for rule in rules
    ]


@app.post(
    "/api/admin/autopilot-launch-eligibility/evaluate",
    response_model=AutopilotLaunchEligibilityDecisionOut,
)
async def evaluate_admin_autopilot_launch_eligibility(
    payload: AutopilotLaunchEligibilityEvaluateRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotLaunchEligibilityDecisionOut:
    operator_email, _, _ = require_operator(request)
    vehicle_request: VehicleRequest | None = None
    buyer: Buyer | None = None
    run: AutopilotOutreachRun | None = None
    if payload.outreach_run_id is not None:
        run = await db.get(AutopilotOutreachRun, payload.outreach_run_id)
        if run is None:
            raise HTTPException(
                status_code=404, detail="Autopilot outreach run not found"
            )
        vehicle_request = await db.get(VehicleRequest, run.vehicle_request_id)
        buyer = await db.get(Buyer, run.buyer_id)
    elif payload.vehicle_request_id is not None:
        vehicle_request = await db.get(VehicleRequest, payload.vehicle_request_id)
        if vehicle_request is None:
            raise HTTPException(status_code=404, detail="Request not found")
        buyer = (
            await db.get(Buyer, vehicle_request.buyer_id)
            if vehicle_request.buyer_id is not None
            else None
        )

    state_code = payload.state_code or autopilot_launch_state_code(
        vehicle_request, buyer
    )
    if payload.channel is not None:
        channel = payload.channel
    elif run is not None and run.recommended_first_channel:
        channel = run.recommended_first_channel
    else:
        channel = AUTOPILOT_DRAFT_REVIEW_CHANNEL
    decision = await evaluate_autopilot_launch_eligibility(
        db,
        state_code=state_code,
        channel=channel,
        disclosure_version=payload.disclosure_version
        or AUTOPILOT_DRAFT_REVIEW_DISCLOSURE_VERSION,
    )
    await record_launch_eligibility_events(
        db,
        request,
        actor_id=operator_email,
        buyer_id=buyer.id if buyer is not None else None,
        vehicle_request_id=vehicle_request.id if vehicle_request is not None else None,
        entity_type="autopilot_launch_eligibility_rule",
        entity_id=decision.matched_rule_id or "unmatched",
        decision=decision,
    )
    await db.commit()
    return AutopilotLaunchEligibilityDecisionOut.model_validate(decision.to_payload())


def serialize_autopilot_preflight_report(
    report: AutopilotPreflightReport,
) -> AutopilotPreflightReportOut:
    return AutopilotPreflightReportOut(
        id=report.id,
        buyer_id=report.buyer_id,
        vehicle_request_id=report.vehicle_request_id,
        activation_request_id=report.activation_request_id,
        approval_gate_id=report.approval_gate_id,
        status=report.status,
        readiness_snapshot_json=report.readiness_snapshot_json or {},
        kickoff_draft_snapshot_json=report.kickoff_draft_snapshot_json or {},
        authorization_snapshot_json=report.authorization_snapshot_json or {},
        channel_health_snapshot_json=report.channel_health_snapshot_json or {},
        policy_decision_json=report.policy_decision_json or {},
        recommended_first_channel=report.recommended_first_channel,
        blocked_reasons_json=list(report.blocked_reasons_json or []),
        warnings_json=list(report.warnings_json or []),
        forbidden_side_effects_confirmed=bool(report.forbidden_side_effects_confirmed),
        side_effect_counts_json=report.side_effect_counts_json or {},
        created_by_operator_id=report.created_by_operator_id,
        created_at=report.created_at,
    )


async def latest_autopilot_preflight_report(
    db: AsyncSession,
    *,
    activation_id: int,
) -> AutopilotPreflightReport | None:
    result = await db.execute(
        select(AutopilotPreflightReport)
        .where(AutopilotPreflightReport.activation_request_id == activation_id)
        .order_by(
            AutopilotPreflightReport.created_at.desc(),
            AutopilotPreflightReport.id.desc(),
        )
        .limit(1)
    )
    return result.scalar_one_or_none()


def preflight_report_plan_snapshot(report: AutopilotPreflightReport) -> dict[str, Any]:
    readiness_snapshot = report.readiness_snapshot_json or {}
    authorization_snapshot = report.authorization_snapshot_json or {}
    channel_health_snapshot = report.channel_health_snapshot_json or {}
    policy_decision = report.policy_decision_json or {}
    launch_eligibility = (
        readiness_snapshot.get("launch_eligibility")
        if isinstance(readiness_snapshot.get("launch_eligibility"), dict)
        else {}
    )
    return {
        "id": report.id,
        "status": report.status,
        "approval_gate_id": report.approval_gate_id,
        "recommended_first_channel": report.recommended_first_channel,
        "checks": readiness_snapshot.get("checks")
        if isinstance(readiness_snapshot.get("checks"), dict)
        else {},
        "authorization_status": authorization_snapshot.get("authorization_status"),
        "approval_gate_status": authorization_snapshot.get("approval_gate_status"),
        "channel_health_status": {
            "channel_count": channel_health_snapshot.get("channel_count"),
            "total_stuck_count": channel_health_snapshot.get("total_stuck_count"),
            "total_policy_blocked_count": channel_health_snapshot.get(
                "total_policy_blocked_count"
            ),
        },
        "policy_decision": {
            "allowed": bool(policy_decision.get("allowed")),
            "severity": policy_decision.get("severity"),
            "reason": policy_decision.get("reason"),
        },
        "launch_eligibility": {
            "status": launch_eligibility.get("status"),
            "allowed": bool(launch_eligibility.get("allowed")),
            "state_code": launch_eligibility.get("state_code"),
            "channel": launch_eligibility.get("channel"),
            "disclosure_version": launch_eligibility.get("disclosure_version"),
            "reason": launch_eligibility.get("reason"),
            "matched_rule_id": launch_eligibility.get("matched_rule_id"),
        },
        "blocked_reasons": list(report.blocked_reasons_json or []),
        "warnings": list(report.warnings_json or []),
        "forbidden_side_effects_confirmed": bool(
            report.forbidden_side_effects_confirmed
        ),
        "side_effect_counts": report.side_effect_counts_json or {},
        "created_at": report.created_at.isoformat()
        if report.created_at is not None
        else None,
    }


def serialize_autopilot_outreach_run(
    run: AutopilotOutreachRun,
) -> AutopilotOutreachRunOut:
    return AutopilotOutreachRunOut(
        id=run.id,
        buyer_id=run.buyer_id,
        vehicle_request_id=run.vehicle_request_id,
        activation_request_id=run.activation_request_id,
        preflight_report_id=run.preflight_report_id,
        approval_gate_id=run.approval_gate_id,
        status=run.status,
        idempotency_key=run.idempotency_key,
        recommended_first_channel=run.recommended_first_channel,
        kickoff_draft_snapshot_json=run.kickoff_draft_snapshot_json or {},
        preflight_snapshot_json=run.preflight_snapshot_json or {},
        authorization_snapshot_json=run.authorization_snapshot_json or {},
        dealer_channel_plan_json=run.dealer_channel_plan_json or {},
        policy_decision_json=run.policy_decision_json or {},
        forbidden_side_effects_confirmed=bool(run.forbidden_side_effects_confirmed),
        side_effect_counts_json=run.side_effect_counts_json or {},
        staged_by_operator_id=run.staged_by_operator_id,
        staged_at=run.staged_at,
        expires_at=run.expires_at,
        cancelled_at=run.cancelled_at,
        cancel_reason=run.cancel_reason,
        created_at=run.created_at,
        updated_at=run.updated_at,
    )


def serialize_autopilot_dealer_target(
    target: AutopilotDealerTarget,
) -> AutopilotDealerTargetOut:
    return AutopilotDealerTargetOut(
        id=target.id,
        target_set_id=target.target_set_id,
        dealer_id=target.dealer_id,
        dealer_name=target.dealer_name,
        channel=target.channel,
        recommended_order=target.recommended_order,
        status=target.status,
        route_priority=target.route_priority,
        trust_score=target.trust_score,
        launch_eligibility_status=target.launch_eligibility_status,
        contact_point_id=target.contact_point_id,
        contact_evidence_summary_json=target.contact_evidence_summary_json or {},
        blocking_reasons_json=list(target.blocking_reasons_json or []),
        warnings_json=list(target.warnings_json or []),
        metadata_json=target.metadata_json or {},
        created_at=target.created_at,
    )


def _autopilot_target_set_review_gate_matches(
    gate: ApprovalGate, target_set: AutopilotDealerTargetSet
) -> bool:
    metadata = gate.metadata_json if isinstance(gate.metadata_json, dict) else {}
    return (
        metadata.get("kind") == AUTOPILOT_TARGET_SET_REVIEW_KIND
        and int(metadata.get("target_set_id") or 0) == target_set.id
        and gate.buyer_id == target_set.buyer_id
        and gate.vehicle_request_id == target_set.vehicle_request_id
    )


async def autopilot_target_set_review_gates(
    db: AsyncSession,
    *,
    target_set: AutopilotDealerTargetSet,
) -> list[ApprovalGate]:
    result = await db.execute(
        select(ApprovalGate)
        .where(
            ApprovalGate.buyer_id == target_set.buyer_id,
            ApprovalGate.vehicle_request_id == target_set.vehicle_request_id,
            ApprovalGate.gate_type == AUTOPILOT_TARGET_SET_REVIEW_GATE_TYPE,
        )
        .order_by(ApprovalGate.created_at.desc(), ApprovalGate.id.desc())
    )
    return [
        gate
        for gate in result.scalars().all()
        if _autopilot_target_set_review_gate_matches(gate, target_set)
    ]


def choose_autopilot_target_set_review_gate(
    gates: list[ApprovalGate],
) -> ApprovalGate | None:
    for status in (GateStatus.PENDING, GateStatus.APPROVED):
        for gate in gates:
            if gate.status == status:
                return gate
    return gates[0] if gates else None


async def autopilot_target_set_review_gate(
    db: AsyncSession,
    *,
    target_set: AutopilotDealerTargetSet,
) -> ApprovalGate | None:
    return choose_autopilot_target_set_review_gate(
        await autopilot_target_set_review_gates(db, target_set=target_set)
    )


def autopilot_target_set_review_status_for_gate(gate: ApprovalGate | None) -> str:
    if gate is None:
        return "not_requested"
    if gate.status == GateStatus.PENDING:
        return "pending_buyer"
    if gate.status == GateStatus.APPROVED:
        return "approved"
    if gate.status == GateStatus.REJECTED:
        return "rejected"
    if gate.status == GateStatus.EXPIRED:
        return "expired"
    return enum_value(gate.status) or "not_requested"


async def latest_autopilot_dealer_target_set_for_request(
    db: AsyncSession,
    *,
    vehicle_request_id: int,
) -> AutopilotDealerTargetSet | None:
    result = await db.execute(
        select(AutopilotDealerTargetSet)
        .where(AutopilotDealerTargetSet.vehicle_request_id == vehicle_request_id)
        .order_by(
            AutopilotDealerTargetSet.created_at.desc(),
            AutopilotDealerTargetSet.id.desc(),
        )
        .limit(1)
    )
    return result.scalar_one_or_none()


def build_autopilot_target_set_review_scope(
    *,
    target_set: AutopilotDealerTargetSet,
    targets: list[AutopilotDealerTarget],
) -> dict[str, Any]:
    target_status_counts: dict[str, int] = {}
    recommended_channels: list[str] = []
    for target in targets:
        target_status_counts[target.status] = (
            target_status_counts.get(target.status, 0) + 1
        )
        if target.channel not in recommended_channels:
            recommended_channels.append(target.channel)
    return {
        "kind": AUTOPILOT_TARGET_SET_REVIEW_KIND,
        "target_set_id": target_set.id,
        "activation_request_id": target_set.activation_request_id,
        "vehicle_request_id": target_set.vehicle_request_id,
        "outreach_run_id": target_set.outreach_run_id,
        "target_count": int(target_set.target_count or 0),
        "included_target_count": int(target_set.included_target_count or 0),
        "blocked_target_count": int(target_set.blocked_target_count or 0),
        "review_required_target_count": int(
            target_set.review_required_target_count or 0
        ),
        "missing_context_target_count": int(
            target_set.missing_context_target_count or 0
        ),
        "target_status_counts": target_status_counts,
        "recommended_channels": recommended_channels,
        "forbidden_side_effects": AUTOPILOT_TARGET_SET_REVIEW_FORBIDDEN_SIDE_EFFECTS,
        "target_set_status": target_set.status,
        "strategy_version": target_set.strategy_version,
        "outreach_triggered": False,
        "outbound_records_created": False,
        "forbidden_side_effects_confirmed": bool(
            target_set.forbidden_side_effects_confirmed
        ),
    }


def autopilot_target_set_review_explanation(status: str) -> str:
    if status == "pending_buyer":
        return (
            "Review the dealer target set. No dealer has been contacted yet. Approving this target set only approves "
            "the proposed dealer/channel list for a future policy-checked outreach step. It does not send email, "
            "submit webforms, send SMS, place calls, start live chat, start contact discovery, or authorize money, "
            "credit, title, trade, deposit, contract, or signature actions."
        )
    if status == "approved":
        return (
            "Target set approved for a future policy-checked outreach step only. No dealer outreach, channel delivery, "
            "money, credit, title, trade, deposit, contract, or signature action has been performed."
        )
    if status == "rejected":
        return "Target set is on hold. No dealer outreach or channel action has been performed."
    return "No dealer target set review is pending for this request."


async def serialize_autopilot_target_set_review(
    db: AsyncSession,
    *,
    vehicle_request: VehicleRequest,
    target_set: AutopilotDealerTargetSet | None = None,
    gate: ApprovalGate | None = None,
) -> AutopilotDealerTargetSetReviewOut:
    if target_set is None:
        target_set = await latest_autopilot_dealer_target_set_for_request(
            db, vehicle_request_id=vehicle_request.id
        )
    if target_set is None:
        return AutopilotDealerTargetSetReviewOut(
            review_status="not_available",
            vehicle_request_id=vehicle_request.id,
            buyer_safe_explanation="No dealer target set is ready for buyer review yet. No dealer has been contacted.",
            forbidden_side_effects=AUTOPILOT_TARGET_SET_REVIEW_FORBIDDEN_SIDE_EFFECTS,
        )
    targets = await load_autopilot_dealer_targets(db, target_set_id=target_set.id)
    if gate is None:
        gate = await autopilot_target_set_review_gate(db, target_set=target_set)
    status = autopilot_target_set_review_status_for_gate(gate)
    scope = (
        gate.metadata_json
        if gate is not None and isinstance(gate.metadata_json, dict)
        else {}
    )
    recommended_channels = scope.get("recommended_channels")
    if not isinstance(recommended_channels, list):
        recommended_channels = []
        for target in targets:
            if target.channel not in recommended_channels:
                recommended_channels.append(target.channel)
    forbidden_side_effects = scope.get("forbidden_side_effects")
    if not isinstance(forbidden_side_effects, list):
        forbidden_side_effects = AUTOPILOT_TARGET_SET_REVIEW_FORBIDDEN_SIDE_EFFECTS
    return AutopilotDealerTargetSetReviewOut(
        review_status=status,
        approval_gate_id=gate.id if gate is not None else None,
        approval_gate_status=enum_value(gate.status) if gate is not None else None,
        target_set_id=target_set.id,
        activation_request_id=target_set.activation_request_id,
        outreach_run_id=target_set.outreach_run_id,
        vehicle_request_id=target_set.vehicle_request_id,
        target_count=int(target_set.target_count or 0),
        included_target_count=int(target_set.included_target_count or 0),
        blocked_target_count=int(target_set.blocked_target_count or 0),
        review_required_target_count=int(target_set.review_required_target_count or 0),
        missing_context_target_count=int(target_set.missing_context_target_count or 0),
        recommended_channels=[str(channel) for channel in recommended_channels],
        forbidden_side_effects=[str(item) for item in forbidden_side_effects],
        buyer_safe_explanation=autopilot_target_set_review_explanation(status),
        targets=[serialize_autopilot_dealer_target(target) for target in targets],
        created_at=gate.created_at if gate is not None else target_set.created_at,
        decided_at=gate.decided_at if gate is not None else None,
    )


async def serialize_autopilot_dealer_target_set(
    db: AsyncSession,
    target_set: AutopilotDealerTargetSet,
) -> AutopilotDealerTargetSetOut:
    targets = await load_autopilot_dealer_targets(db, target_set_id=target_set.id)
    gate = await autopilot_target_set_review_gate(db, target_set=target_set)
    review_status = autopilot_target_set_review_status_for_gate(gate)
    return AutopilotDealerTargetSetOut(
        id=target_set.id,
        buyer_id=target_set.buyer_id,
        vehicle_request_id=target_set.vehicle_request_id,
        activation_request_id=target_set.activation_request_id,
        outreach_run_id=target_set.outreach_run_id,
        status=target_set.status,
        idempotency_key=target_set.idempotency_key,
        source=target_set.source,
        strategy_version=target_set.strategy_version,
        target_count=int(target_set.target_count or 0),
        included_target_count=int(target_set.included_target_count or 0),
        blocked_target_count=int(target_set.blocked_target_count or 0),
        review_required_target_count=int(target_set.review_required_target_count or 0),
        missing_context_target_count=int(target_set.missing_context_target_count or 0),
        side_effect_counts_json=target_set.side_effect_counts_json or {},
        forbidden_side_effects_confirmed=bool(
            target_set.forbidden_side_effects_confirmed
        ),
        created_by_operator_id=target_set.created_by_operator_id,
        buyer_review_status=review_status,
        approval_gate_id=gate.id if gate is not None else None,
        approval_gate_status=enum_value(gate.status) if gate is not None else None,
        approval_gate_summary=gate.summary if gate is not None else None,
        buyer_review_requested_at=gate.created_at if gate is not None else None,
        buyer_review_decided_at=gate.decided_at if gate is not None else None,
        created_at=target_set.created_at,
        updated_at=target_set.updated_at,
        targets=[serialize_autopilot_dealer_target(target) for target in targets],
    )


async def record_autopilot_dealer_target_set_events(
    db: AsyncSession,
    request: Request,
    *,
    operator_email: str,
    target_set: AutopilotDealerTargetSet,
    created: bool,
) -> None:
    if not created:
        return
    event_suffix = "built" if target_set.status == "ready" else "blocked"
    side_effect_counts = target_set.side_effect_counts_json or {}
    payload = {
        "buyer_id": target_set.buyer_id,
        "vehicle_request_id": target_set.vehicle_request_id,
        "activation_request_id": target_set.activation_request_id,
        "outreach_run_id": target_set.outreach_run_id,
        "target_set_id": target_set.id,
        "status": target_set.status,
        "strategy_version": target_set.strategy_version,
        "target_count": int(target_set.target_count or 0),
        "included_target_count": int(target_set.included_target_count or 0),
        "blocked_target_count": int(target_set.blocked_target_count or 0),
        "review_required_target_count": int(
            target_set.review_required_target_count or 0
        ),
        "missing_context_target_count": int(
            target_set.missing_context_target_count or 0
        ),
        "side_effect_delta": side_effect_counts.get("delta", {}),
        "forbidden_side_effects_confirmed": bool(
            target_set.forbidden_side_effects_confirmed
        ),
        "outbound_records_created": not bool(
            target_set.forbidden_side_effects_confirmed
        ),
        "outreach_triggered": False,
        "raw_contact_values_included": False,
    }
    await record_audit_event(
        db,
        actor_type="operator",
        actor_id=operator_email,
        event_type=f"autopilot.dealer_target_set_{event_suffix}",
        entity_type="autopilot_dealer_target_set",
        entity_id=str(target_set.id),
        payload=payload,
    )
    await record_product_event(
        db,
        event_name=f"autopilot_dealer_target_set_{event_suffix}",
        actor_type="operator",
        buyer_id=target_set.buyer_id,
        vehicle_request_id=target_set.vehicle_request_id,
        entity_type="autopilot_dealer_target_set",
        entity_id=target_set.id,
        source="operator_autopilot_queue",
        route=request.url.path,
        properties=payload,
    )


async def create_or_reuse_autopilot_target_set_review_gate(
    db: AsyncSession,
    *,
    target_set: AutopilotDealerTargetSet,
) -> tuple[ApprovalGate, bool]:
    existing_gate = await autopilot_target_set_review_gate(db, target_set=target_set)
    if existing_gate is not None and existing_gate.status in {
        GateStatus.PENDING,
        GateStatus.APPROVED,
    }:
        return existing_gate, False

    targets = await load_autopilot_dealer_targets(db, target_set_id=target_set.id)
    scope = build_autopilot_target_set_review_scope(
        target_set=target_set, targets=targets
    )
    gate = ApprovalGate(
        buyer_id=target_set.buyer_id,
        vehicle_request_id=target_set.vehicle_request_id,
        conversation_id=None,
        message_id=None,
        gate_type=AUTOPILOT_TARGET_SET_REVIEW_GATE_TYPE,
        summary="Review and approve the Autopilot dealer/channel target set before any future outreach step.",
        metadata_json=scope,
        status=GateStatus.PENDING,
    )
    db.add(gate)
    await db.flush()
    return gate, True


async def record_autopilot_target_set_review_event(
    db: AsyncSession,
    request: Request,
    *,
    event_suffix: str,
    actor_type: str,
    actor_id: str | None,
    gate: ApprovalGate,
    target_set: AutopilotDealerTargetSet,
) -> None:
    scope = gate.metadata_json if isinstance(gate.metadata_json, dict) else {}
    payload = {
        "buyer_id": target_set.buyer_id,
        "vehicle_request_id": target_set.vehicle_request_id,
        "activation_request_id": target_set.activation_request_id,
        "outreach_run_id": target_set.outreach_run_id,
        "target_set_id": target_set.id,
        "approval_gate_id": gate.id,
        "gate_type": enum_value(gate.gate_type),
        "gate_status": enum_value(gate.status),
        "review_status": autopilot_target_set_review_status_for_gate(gate),
        "target_count": int(target_set.target_count or 0),
        "included_target_count": int(target_set.included_target_count or 0),
        "blocked_target_count": int(target_set.blocked_target_count or 0),
        "review_required_target_count": int(
            target_set.review_required_target_count or 0
        ),
        "missing_context_target_count": int(
            target_set.missing_context_target_count or 0
        ),
        "recommended_channels": list(scope.get("recommended_channels") or []),
        "forbidden_side_effect_count": len(scope.get("forbidden_side_effects") or []),
        "outreach_triggered": False,
        "outbound_records_created": False,
        "raw_contact_values_included": False,
    }
    await record_audit_event(
        db,
        actor_type=actor_type,
        actor_id=actor_id,
        event_type=f"autopilot.dealer_target_set_review_{event_suffix}",
        entity_type="approval_gate",
        entity_id=str(gate.id),
        payload=payload,
    )
    await record_product_event(
        db,
        event_name=f"autopilot_dealer_target_set_review_{event_suffix}",
        actor_type=actor_type,
        buyer_id=target_set.buyer_id,
        vehicle_request_id=target_set.vehicle_request_id,
        entity_type="approval_gate",
        entity_id=gate.id,
        source="operator_autopilot_queue"
        if actor_type == "operator"
        else "buyer_request_detail",
        route=request.url.path,
        properties=payload,
    )


def _autopilot_target_envelope_review_gate_matches(
    gate: ApprovalGate,
    envelope_set: AutopilotTargetEnvelopeSet,
) -> bool:
    metadata = gate.metadata_json if isinstance(gate.metadata_json, dict) else {}
    return (
        metadata.get("kind") == AUTOPILOT_TARGET_ENVELOPE_REVIEW_KIND
        and int(metadata.get("envelope_set_id") or 0) == envelope_set.id
        and int(metadata.get("target_set_id") or 0) == envelope_set.target_set_id
        and gate.buyer_id == envelope_set.buyer_id
        and gate.vehicle_request_id == envelope_set.vehicle_request_id
    )


async def autopilot_target_envelope_review_gates(
    db: AsyncSession,
    *,
    envelope_set: AutopilotTargetEnvelopeSet,
) -> list[ApprovalGate]:
    result = await db.execute(
        select(ApprovalGate)
        .where(
            ApprovalGate.buyer_id == envelope_set.buyer_id,
            ApprovalGate.vehicle_request_id == envelope_set.vehicle_request_id,
            ApprovalGate.gate_type == AUTOPILOT_TARGET_ENVELOPE_REVIEW_GATE_TYPE,
        )
        .order_by(ApprovalGate.created_at.desc(), ApprovalGate.id.desc())
    )
    return [
        gate
        for gate in result.scalars().all()
        if _autopilot_target_envelope_review_gate_matches(gate, envelope_set)
    ]


def choose_autopilot_target_envelope_review_gate(
    gates: list[ApprovalGate],
) -> ApprovalGate | None:
    for status in (GateStatus.PENDING, GateStatus.APPROVED):
        for gate in gates:
            if gate.status == status:
                return gate
    return gates[0] if gates else None


async def autopilot_target_envelope_review_gate(
    db: AsyncSession,
    *,
    envelope_set: AutopilotTargetEnvelopeSet,
) -> ApprovalGate | None:
    return choose_autopilot_target_envelope_review_gate(
        await autopilot_target_envelope_review_gates(db, envelope_set=envelope_set)
    )


def autopilot_target_envelope_review_status_for_gate(gate: ApprovalGate | None) -> str:
    if gate is None:
        return "not_requested"
    if gate.status == GateStatus.PENDING:
        return "pending_buyer"
    if gate.status == GateStatus.APPROVED:
        return "approved"
    if gate.status == GateStatus.REJECTED:
        return "rejected"
    if gate.status == GateStatus.EXPIRED:
        return "expired"
    return enum_value(gate.status) or "not_requested"


async def latest_autopilot_target_envelope_set_for_request(
    db: AsyncSession,
    *,
    vehicle_request_id: int,
) -> AutopilotTargetEnvelopeSet | None:
    result = await db.execute(
        select(AutopilotTargetEnvelopeSet)
        .where(AutopilotTargetEnvelopeSet.vehicle_request_id == vehicle_request_id)
        .order_by(
            AutopilotTargetEnvelopeSet.created_at.desc(),
            AutopilotTargetEnvelopeSet.id.desc(),
        )
        .limit(1)
    )
    return result.scalar_one_or_none()


def build_autopilot_target_envelope_review_scope(
    *,
    envelope_set: AutopilotTargetEnvelopeSet,
    envelopes: list[AutopilotTargetEnvelope],
) -> dict[str, Any]:
    envelope_status_counts: dict[str, int] = {}
    channels: list[str] = []
    template_versions: list[str] = []
    fingerprints: list[str] = []
    preview_summaries: list[dict[str, Any]] = []
    for envelope in envelopes:
        envelope_status_counts[envelope.status] = (
            envelope_status_counts.get(envelope.status, 0) + 1
        )
        if envelope.channel not in channels:
            channels.append(envelope.channel)
        if (
            envelope.template_version
            and envelope.template_version not in template_versions
        ):
            template_versions.append(envelope.template_version)
        if (
            envelope.draft_fingerprint
            and envelope.draft_fingerprint not in fingerprints
        ):
            fingerprints.append(envelope.draft_fingerprint)
        preview_summaries.append(
            {
                "envelope_id": envelope.id,
                "target_id": envelope.target_id,
                "dealer_name": _safe_preview(envelope.dealer_name, limit=120),
                "channel": envelope.channel,
                "status": envelope.status,
                "launch_eligibility_status": envelope.launch_eligibility_status,
                "policy_allowed": bool(
                    (envelope.policy_decision_json or {}).get("allowed")
                ),
                "template_version": envelope.template_version,
                "draft_fingerprint": envelope.draft_fingerprint,
                "subject_preview": _safe_preview(envelope.subject_preview, limit=180),
            }
        )
    return {
        "kind": AUTOPILOT_TARGET_ENVELOPE_REVIEW_KIND,
        "envelope_set_id": envelope_set.id,
        "target_set_id": envelope_set.target_set_id,
        "activation_request_id": envelope_set.activation_request_id,
        "vehicle_request_id": envelope_set.vehicle_request_id,
        "outreach_run_id": envelope_set.outreach_run_id,
        "envelope_count": int(envelope_set.envelope_count or 0),
        "prepared_count": int(envelope_set.prepared_count or 0),
        "blocked_count": int(envelope_set.blocked_count or 0),
        "missing_context_count": int(envelope_set.missing_context_count or 0),
        "envelope_status_counts": envelope_status_counts,
        "channels": channels,
        "template_versions": template_versions,
        "draft_fingerprints": fingerprints,
        "preview_summaries": preview_summaries,
        "forbidden_side_effects": AUTOPILOT_TARGET_ENVELOPE_REVIEW_FORBIDDEN_SIDE_EFFECTS,
        "envelope_set_status": envelope_set.status,
        "side_effect_counts_json": envelope_set.side_effect_counts_json or {},
        "outreach_triggered": False,
        "outbound_records_created": False,
        "forbidden_side_effects_confirmed": bool(
            envelope_set.forbidden_side_effects_confirmed
        ),
    }


def autopilot_target_envelope_review_explanation(status: str) -> str:
    if status == "pending_buyer":
        return (
            "Review the message previews. No dealer has been contacted yet. Approving these previews only approves "
            "the proposed per-dealer message previews for a future policy-checked outreach step. It does not send email, "
            "submit webforms, send SMS, place calls, start live chat, or start contact discovery. It does not authorize "
            "money, credit, title, trade, deposit, contract, or signature actions."
        )
    if status == "approved":
        return (
            "Message previews approved for a future policy-checked outreach step only. No dealer outreach, channel delivery, "
            "money, credit, title, trade, deposit, contract, or signature action has been performed."
        )
    if status == "rejected":
        return "Message previews are on hold. No dealer outreach or channel action has been performed."
    return "No per-target message-preview review is pending for this request."


async def serialize_autopilot_target_envelope_review(
    db: AsyncSession,
    *,
    vehicle_request: VehicleRequest,
    envelope_set: AutopilotTargetEnvelopeSet | None = None,
    gate: ApprovalGate | None = None,
) -> AutopilotTargetEnvelopeReviewOut:
    if envelope_set is None:
        envelope_set = await latest_autopilot_target_envelope_set_for_request(
            db, vehicle_request_id=vehicle_request.id
        )
    if envelope_set is None:
        return AutopilotTargetEnvelopeReviewOut(
            review_status="not_available",
            vehicle_request_id=vehicle_request.id,
            buyer_safe_explanation="No per-target message previews are ready for buyer review yet. No dealer has been contacted.",
            forbidden_side_effects=AUTOPILOT_TARGET_ENVELOPE_REVIEW_FORBIDDEN_SIDE_EFFECTS,
        )
    envelopes = await load_autopilot_target_envelopes(
        db, envelope_set_id=envelope_set.id
    )
    if gate is None:
        gate = await autopilot_target_envelope_review_gate(
            db, envelope_set=envelope_set
        )
    status = autopilot_target_envelope_review_status_for_gate(gate)
    scope = (
        gate.metadata_json
        if gate is not None and isinstance(gate.metadata_json, dict)
        else {}
    )
    forbidden_side_effects = scope.get("forbidden_side_effects")
    if not isinstance(forbidden_side_effects, list):
        forbidden_side_effects = AUTOPILOT_TARGET_ENVELOPE_REVIEW_FORBIDDEN_SIDE_EFFECTS
    return AutopilotTargetEnvelopeReviewOut(
        review_status=status,
        approval_gate_id=gate.id if gate is not None else None,
        approval_gate_status=enum_value(gate.status) if gate is not None else None,
        envelope_set_id=envelope_set.id,
        target_set_id=envelope_set.target_set_id,
        activation_request_id=envelope_set.activation_request_id,
        outreach_run_id=envelope_set.outreach_run_id,
        vehicle_request_id=envelope_set.vehicle_request_id,
        envelope_count=int(envelope_set.envelope_count or 0),
        prepared_count=int(envelope_set.prepared_count or 0),
        blocked_count=int(envelope_set.blocked_count or 0),
        missing_context_count=int(envelope_set.missing_context_count or 0),
        forbidden_side_effects=[str(item) for item in forbidden_side_effects],
        buyer_safe_explanation=autopilot_target_envelope_review_explanation(status),
        envelopes=[
            serialize_autopilot_target_envelope(envelope) for envelope in envelopes
        ],
        created_at=gate.created_at if gate is not None else envelope_set.created_at,
        decided_at=gate.decided_at if gate is not None else None,
    )


async def create_or_reuse_autopilot_target_envelope_review_gate(
    db: AsyncSession,
    *,
    envelope_set: AutopilotTargetEnvelopeSet,
) -> tuple[ApprovalGate, bool]:
    existing_gate = await autopilot_target_envelope_review_gate(
        db, envelope_set=envelope_set
    )
    if existing_gate is not None and existing_gate.status in {
        GateStatus.PENDING,
        GateStatus.APPROVED,
    }:
        return existing_gate, False

    envelopes = await load_autopilot_target_envelopes(
        db, envelope_set_id=envelope_set.id
    )
    scope = build_autopilot_target_envelope_review_scope(
        envelope_set=envelope_set, envelopes=envelopes
    )
    gate = ApprovalGate(
        buyer_id=envelope_set.buyer_id,
        vehicle_request_id=envelope_set.vehicle_request_id,
        conversation_id=None,
        message_id=None,
        gate_type=AUTOPILOT_TARGET_ENVELOPE_REVIEW_GATE_TYPE,
        summary="Review and approve the Autopilot per-dealer message previews before any future outreach step.",
        metadata_json=scope,
        status=GateStatus.PENDING,
    )
    db.add(gate)
    await db.flush()
    return gate, True


async def record_autopilot_target_envelope_review_event(
    db: AsyncSession,
    request: Request,
    *,
    event_suffix: str,
    actor_type: str,
    actor_id: str | None,
    gate: ApprovalGate,
    envelope_set: AutopilotTargetEnvelopeSet,
) -> None:
    scope = gate.metadata_json if isinstance(gate.metadata_json, dict) else {}
    payload = {
        "buyer_id": envelope_set.buyer_id,
        "vehicle_request_id": envelope_set.vehicle_request_id,
        "activation_request_id": envelope_set.activation_request_id,
        "outreach_run_id": envelope_set.outreach_run_id,
        "target_set_id": envelope_set.target_set_id,
        "envelope_set_id": envelope_set.id,
        "approval_gate_id": gate.id,
        "gate_type": enum_value(gate.gate_type),
        "gate_status": enum_value(gate.status),
        "review_status": autopilot_target_envelope_review_status_for_gate(gate),
        "envelope_count": int(envelope_set.envelope_count or 0),
        "prepared_count": int(envelope_set.prepared_count or 0),
        "blocked_count": int(envelope_set.blocked_count or 0),
        "missing_context_count": int(envelope_set.missing_context_count or 0),
        "channels": list(scope.get("channels") or []),
        "forbidden_side_effect_count": len(scope.get("forbidden_side_effects") or []),
        "outreach_triggered": False,
        "outbound_records_created": False,
        "raw_contact_values_included": False,
        "messages_created": False,
        "conversations_created": False,
        "emails_sent": False,
        "webforms_submitted": False,
        "sms_sent": False,
        "voice_calls_placed": False,
        "contact_discovery_started": False,
    }
    await record_audit_event(
        db,
        actor_type=actor_type,
        actor_id=actor_id,
        event_type=f"autopilot.target_envelope_review_{event_suffix}",
        entity_type="approval_gate",
        entity_id=str(gate.id),
        payload=payload,
    )
    try:
        await record_product_event(
            db,
            event_name=f"autopilot_target_envelope_review_{event_suffix}",
            actor_type=actor_type,
            buyer_id=envelope_set.buyer_id,
            vehicle_request_id=envelope_set.vehicle_request_id,
            entity_type="approval_gate",
            entity_id=gate.id,
            source="operator_autopilot_queue"
            if actor_type == "operator"
            else "buyer_request_detail",
            route=request.url.path,
            properties=payload,
        )
    except Exception:
        logger.warning(
            "autopilot_target_envelope_review_product_event_failed", exc_info=True
        )


async def validate_autopilot_target_envelope_set_for_review(
    db: AsyncSession,
    *,
    envelope_set: AutopilotTargetEnvelopeSet,
    require_staged_run: bool = True,
) -> list[AutopilotTargetEnvelope]:
    target_set = await db.get(AutopilotDealerTargetSet, envelope_set.target_set_id)
    run = await db.get(AutopilotOutreachRun, envelope_set.outreach_run_id)
    activation = await db.get(
        AutopilotActivationRequest, envelope_set.activation_request_id
    )
    vehicle_request = await db.get(VehicleRequest, envelope_set.vehicle_request_id)
    if (
        target_set is None
        or run is None
        or activation is None
        or vehicle_request is None
    ):
        raise HTTPException(
            status_code=404, detail="Autopilot target envelope context not found"
        )
    if (
        target_set.id != envelope_set.target_set_id
        or target_set.vehicle_request_id != envelope_set.vehicle_request_id
        or target_set.buyer_id != envelope_set.buyer_id
        or target_set.activation_request_id != envelope_set.activation_request_id
        or target_set.outreach_run_id != envelope_set.outreach_run_id
        or run.activation_request_id != envelope_set.activation_request_id
        or run.vehicle_request_id != envelope_set.vehicle_request_id
        or activation.vehicle_request_id != envelope_set.vehicle_request_id
        or activation.buyer_id != envelope_set.buyer_id
        or vehicle_request.buyer_id != envelope_set.buyer_id
    ):
        raise HTTPException(
            status_code=400,
            detail="Autopilot target envelope set is not attached to its staged context",
        )
    if require_staged_run:
        if run.status != "staged":
            raise HTTPException(
                status_code=400,
                detail="Only active staged outreach runs can request message-preview review",
            )
        if run.expires_at is not None and run.expires_at <= utc_now():
            raise HTTPException(
                status_code=400,
                detail="Expired staged outreach runs cannot request message-preview review",
            )
    if not bool(envelope_set.forbidden_side_effects_confirmed):
        raise HTTPException(
            status_code=400,
            detail="Message previews must prove zero outbound side effects before buyer review",
        )
    envelopes = await load_autopilot_target_envelopes(
        db, envelope_set_id=envelope_set.id
    )
    if not any(envelope.status == "prepared" for envelope in envelopes):
        raise HTTPException(
            status_code=400,
            detail="At least one prepared target envelope is required for buyer review",
        )
    return envelopes


async def build_autopilot_dispatch_approval_scope(
    db: AsyncSession,
    *,
    envelope_set: AutopilotTargetEnvelopeSet,
    require_staged_run: bool = True,
):
    target_set = await db.get(
        AutopilotDealerTargetSet,
        envelope_set.target_set_id,
    )
    run = await db.get(AutopilotOutreachRun, envelope_set.outreach_run_id)
    activation = await db.get(
        AutopilotActivationRequest,
        envelope_set.activation_request_id,
    )
    vehicle_request = await db.get(
        VehicleRequest,
        envelope_set.vehicle_request_id,
    )
    if (
        target_set is None
        or run is None
        or activation is None
        or vehicle_request is None
    ):
        raise HTTPException(
            status_code=400,
            detail="Autopilot dispatch approval context is incomplete",
        )

    envelopes = await validate_autopilot_target_envelope_set_for_review(
        db,
        envelope_set=envelope_set,
        require_staged_run=require_staged_run,
    )
    targets = {
        target.id: target
        for target in await load_autopilot_dealer_targets(
            db,
            target_set_id=target_set.id,
        )
    }
    approval_envelopes = []
    for envelope in envelopes:
        if envelope.status != "prepared":
            continue
        target = targets.get(envelope.target_id)
        if target is None or target.dealer_id is None:
            raise HTTPException(
                status_code=400,
                detail="Each approved Autopilot target requires a dealer",
            )
        if target.contact_point_id is not None:
            contact_point = await db.get(
                DealerContactPoint,
                target.contact_point_id,
            )
            recipient = (
                str(contact_point.contact_value or "").strip().lower()
                if contact_point is not None
                else ""
            )
            contact_valid = bool(
                contact_point is not None
                and contact_point.is_active
                and contact_point.dealer_id == target.dealer_id
                and contact_point.channel == "email"
                and recipient
            )
        else:
            dealer = await db.get(Dealer, target.dealer_id)
            recipient = (
                str(dealer.contact_email or "").strip().lower()
                if dealer is not None
                else ""
            )
            contact_valid = bool(dealer is not None and dealer.active and recipient)
        if not contact_valid:
            raise HTTPException(
                status_code=400,
                detail="The approved Autopilot email contact is missing or stale",
            )
        final_body = ensure_disclosure(envelope.body_preview)
        fresh_policy = await policy_service.evaluate_outbound_message(
            subject=envelope.subject_preview,
            body=final_body,
            channel="email",
        )
        if fresh_policy.allowed is not True:
            raise HTTPException(
                status_code=400,
                detail=fresh_policy.reason
                or "Autopilot dispatch approval failed the current outbound policy",
            )
        try:
            approval_envelopes.append(
                approval_envelope_from_records(
                    envelope=envelope,
                    target=target,
                    recipient_reference=recipient,
                    final_disclosed_body=final_body,
                )
            )
        except AutopilotApprovalDigestError as exc:
            raise HTTPException(
                status_code=400,
                detail=f"Autopilot dispatch approval is invalid: {exc}",
            ) from exc

    try:
        return approval_scope_from_records(
            activation=activation,
            run=run,
            target_set=target_set,
            envelope_set=envelope_set,
            envelopes=approval_envelopes,
            target_otd=vehicle_request.target_otd,
            walk_away_otd=vehicle_request.walk_away_otd,
        )
    except AutopilotApprovalDigestError as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Autopilot dispatch approval is invalid: {exc}",
        ) from exc


AUTOPILOT_OUTREACH_PLAN_VERSION = "autopilot-outreach-plan-v1"


def _autopilot_outreach_plan_gate_matches(
    gate: ApprovalGate,
    *,
    envelope_set: AutopilotTargetEnvelopeSet,
) -> bool:
    metadata = gate.metadata_json if isinstance(gate.metadata_json, dict) else {}
    return (
        metadata.get("kind") == AUTOPILOT_DISPATCH_APPROVAL_KIND
        and int(metadata.get("activation_request_id") or 0)
        == envelope_set.activation_request_id
        and int(metadata.get("outreach_run_id") or 0)
        == envelope_set.outreach_run_id
        and int(metadata.get("target_set_id") or 0)
        == envelope_set.target_set_id
        and int(metadata.get("envelope_set_id") or 0) == envelope_set.id
        and gate.buyer_id == envelope_set.buyer_id
        and gate.vehicle_request_id == envelope_set.vehicle_request_id
    )


async def _autopilot_outreach_plan_gate(
    db: AsyncSession,
    *,
    envelope_set: AutopilotTargetEnvelopeSet,
) -> ApprovalGate | None:
    result = await db.execute(
        select(ApprovalGate)
        .where(
            ApprovalGate.buyer_id == envelope_set.buyer_id,
            ApprovalGate.vehicle_request_id == envelope_set.vehicle_request_id,
            ApprovalGate.gate_type == GateType.OUTBOUND_MESSAGE,
        )
        .order_by(ApprovalGate.created_at.desc(), ApprovalGate.id.desc())
    )
    return next(
        (
            gate
            for gate in result.scalars().all()
            if _autopilot_outreach_plan_gate_matches(
                gate,
                envelope_set=envelope_set,
            )
        ),
        None,
    )


async def _create_system_autopilot_outreach_run(
    db: AsyncSession,
    *,
    activation: AutopilotActivationRequest,
    vehicle_request: VehicleRequest,
) -> tuple[AutopilotOutreachRun, bool]:
    existing = await latest_autopilot_outreach_run(
        db,
        activation_id=activation.id,
    )
    if existing is not None and existing.status in {
        "staged",
        "executing",
        "partially_sent",
        "sent",
    }:
        return existing, False

    packet = _kickoff_draft_packet(activation)
    if packet is None or packet.get("draft_status") != "prepared":
        raise HTTPException(
            status_code=409,
            detail="The outreach plan is not ready yet",
        )
    policy_payload = (
        packet.get("policy_decision_json")
        if isinstance(packet.get("policy_decision_json"), dict)
        else {}
    )
    if policy_payload.get("allowed") is not True:
        raise HTTPException(
            status_code=409,
            detail="The outreach plan did not pass policy review",
        )

    preflight_key = (
        f"{AUTOPILOT_OUTREACH_PLAN_VERSION}:preflight:{activation.id}:"
        f"{packet.get('draft_fingerprint')}"
    )
    preflight_result = await db.execute(
        select(AutopilotPreflightReport)
        .where(
            AutopilotPreflightReport.activation_request_id == activation.id,
            AutopilotPreflightReport.status == "passed",
        )
        .order_by(
            AutopilotPreflightReport.created_at.desc(),
            AutopilotPreflightReport.id.desc(),
        )
        .limit(1)
    )
    preflight = preflight_result.scalar_one_or_none()
    if preflight is None:
        preflight = AutopilotPreflightReport(
            buyer_id=activation.buyer_id,
            vehicle_request_id=activation.vehicle_request_id,
            activation_request_id=activation.id,
            approval_gate_id=None,
            status="passed",
            readiness_snapshot_json={
                "source": AUTOPILOT_OUTREACH_PLAN_VERSION,
                "paid_plan_preparation": True,
                "checks": {
                    "kickoff_draft_exists": True,
                    "policy_allows_draft": True,
                    "buyer_plan_approval_pending": True,
                },
            },
            kickoff_draft_snapshot_json=autopilot_kickoff_draft_snapshot(
                packet=packet,
                recommended_first_channel="email_draft_review",
                dealer_set_summary=(
                    packet.get("dealer_set_summary")
                    if isinstance(packet.get("dealer_set_summary"), dict)
                    else {}
                ),
                policy_payload=policy_payload,
            ),
            authorization_snapshot_json={
                "status": "plan_review_required",
                "source": AUTOPILOT_OUTREACH_PLAN_VERSION,
            },
            channel_health_snapshot_json={
                "stub_transport_only": True,
                "external_provider_called": False,
            },
            policy_decision_json=policy_payload,
            recommended_first_channel="email_draft_review",
            blocked_reasons_json=[],
            warnings_json=[],
            forbidden_side_effects_confirmed=True,
            side_effect_counts_json={
                "all_zero": True,
                "delta": {},
                "idempotency_key": preflight_key,
            },
            created_by_operator_id=None,
        )
        db.add(preflight)
        await db.flush()

    run_key = (
        f"{AUTOPILOT_OUTREACH_PLAN_VERSION}:run:{activation.id}:"
        f"{preflight.id}:{packet.get('draft_fingerprint')}"
    )
    run_result = await db.execute(
        select(AutopilotOutreachRun).where(
            AutopilotOutreachRun.idempotency_key == run_key
        )
    )
    run = run_result.scalar_one_or_none()
    if run is not None:
        return run, False

    run = AutopilotOutreachRun(
        buyer_id=activation.buyer_id,
        vehicle_request_id=activation.vehicle_request_id,
        activation_request_id=activation.id,
        preflight_report_id=preflight.id,
        approval_gate_id=None,
        status="staged",
        idempotency_key=run_key,
        recommended_first_channel="email_draft_review",
        kickoff_draft_snapshot_json=preflight.kickoff_draft_snapshot_json,
        preflight_snapshot_json={
            "id": preflight.id,
            "status": "passed",
            "source": AUTOPILOT_OUTREACH_PLAN_VERSION,
        },
        authorization_snapshot_json={
            "status": "plan_review_required",
            "authorization_status": "plan_review_required",
            "source": AUTOPILOT_OUTREACH_PLAN_VERSION,
        },
        dealer_channel_plan_json={
            "stub_transport_only": True,
            "execution_enabled": False,
            "external_provider_called": False,
        },
        policy_decision_json=policy_payload,
        forbidden_side_effects_confirmed=True,
        side_effect_counts_json={"all_zero": True, "delta": {}},
        staged_by_operator_id=None,
        staged_at=utc_now(),
        expires_at=(
            pilot_business_deadline(utc_now(), 5)
            if (await db.execute(select(PilotEngagement.id).where(PilotEngagement.activation_request_id == activation.id))).first()
            else utc_now() + timedelta(hours=24)
        ),
    )
    db.add(run)
    await db.flush()
    return run, True


async def ensure_paid_autopilot_outreach_plan(
    db: AsyncSession,
    *,
    activation: AutopilotActivationRequest,
    vehicle_request: VehicleRequest,
    request: Request,
) -> tuple[
    AutopilotOutreachRun,
    AutopilotDealerTargetSet,
    AutopilotTargetEnvelopeSet,
    ApprovalGate,
]:
    payment = (
        await db.execute(
            select(AutopilotActivationPayment)
            .where(
                AutopilotActivationPayment.activation_request_id
                == activation.id
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if (
        payment is None
        or payment.status != "paid"
        or payment.paid_at is None
        or payment.refunded_at is not None
        or payment.credit_issued_at is not None
    ):
        raise HTTPException(
            status_code=409,
            detail="Payment is required before the outreach plan can be prepared",
        )

    await run_autopilot_automated_policy_review(
        db,
        activation=activation,
        vehicle_request=vehicle_request,
        route=request.url.path,
    )
    buyer = await db.get(Buyer, activation.buyer_id)
    if buyer is None:
        raise HTTPException(status_code=404, detail="Buyer not found")

    run, run_created = await _create_system_autopilot_outreach_run(
        db,
        activation=activation,
        vehicle_request=vehicle_request,
    )
    target_set = await latest_autopilot_dealer_target_set_for_run(
        db,
        outreach_run_id=run.id,
    )
    target_created = False
    if target_set is None:
        try:
            target_set, target_created = await build_autopilot_dealer_target_set(
                db,
                run=run,
                activation=activation,
                vehicle_request=vehicle_request,
                buyer=buyer,
                created_by_operator_id=None,
                require_execution_readiness=False,
            )
        except AutopilotTargetingError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
    if target_set.status != "ready":
        raise HTTPException(
            status_code=409,
            detail="No eligible dealers are available for this outreach plan",
        )

    envelope_set = await latest_autopilot_target_envelope_set_for_target_set(
        db,
        target_set_id=target_set.id,
    )
    envelope_created = False
    if envelope_set is None:
        try:
            envelope_set, envelope_created = (
                await build_autopilot_target_envelope_set(
                    db,
                    target_set=target_set,
                    created_by_operator_id=None,
                    allow_unapproved_target_set=True,
                    require_execution_readiness=False,
                )
            )
        except AutopilotEnvelopeError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
    if envelope_set.status != "prepared":
        raise HTTPException(
            status_code=409,
            detail="The dealer messages are not ready for review",
        )

    gate = await _autopilot_outreach_plan_gate(
        db,
        envelope_set=envelope_set,
    )
    if gate is not None and gate.status in {
        GateStatus.PENDING,
        GateStatus.APPROVED,
    }:
        current_scope = await build_autopilot_dispatch_approval_scope(
            db,
            envelope_set=envelope_set,
        )
        if gate.status == GateStatus.APPROVED:
            digest_record = (
                await db.execute(
                    select(AutopilotApprovalDigest).where(
                        AutopilotApprovalDigest.approval_gate_id == gate.id
                    )
                )
            ).scalar_one_or_none()
            plan_matches_gate = validate_persisted_autopilot_approval_digest(
                approval_gate=gate,
                approval_digest_record=digest_record,
                current_scope=current_scope,
            ).valid
        else:
            expected_digest = build_autopilot_approval_digest(current_scope)
            gate_metadata = (
                gate.metadata_json
                if isinstance(gate.metadata_json, dict)
                else {}
            )
            plan_matches_gate = gate_metadata.get(
                AUTOPILOT_DISPATCH_APPROVAL_METADATA_KEY
            ) == expected_digest.gate_metadata[
                AUTOPILOT_DISPATCH_APPROVAL_METADATA_KEY
            ]
        if not plan_matches_gate:
            if gate.status == GateStatus.PENDING:
                superseded_at = utc_now()
                gate.status = GateStatus.REJECTED
                gate.resolved_at = superseded_at
                gate.decided_at = superseded_at
                gate.decision_reason = "autopilot_outreach_plan_superseded_by_drift"
            gate = None
    gate_created = False
    if gate is None:
        approval_scope = await build_autopilot_dispatch_approval_scope(
            db,
            envelope_set=envelope_set,
        )
        approval_digest = build_autopilot_approval_digest(approval_scope)
        gate = ApprovalGate(
            buyer_id=activation.buyer_id,
            vehicle_request_id=activation.vehicle_request_id,
            conversation_id=None,
            message_id=None,
            gate_type=GateType.OUTBOUND_MESSAGE,
            summary=(
                "Review your dealer list, first emails, target price, and "
                "walk-away price. Approve once to start policy-checked outreach."
            ),
            metadata_json={
                "kind": AUTOPILOT_DISPATCH_APPROVAL_KIND,
                "plan_version": AUTOPILOT_OUTREACH_PLAN_VERSION,
                "activation_request_id": activation.id,
                "vehicle_request_id": vehicle_request.id,
                "outreach_run_id": run.id,
                "target_set_id": target_set.id,
                "envelope_set_id": envelope_set.id,
                "outbound_records_created": False,
                "external_provider_called": False,
                **approval_digest.gate_metadata,
            },
            status=GateStatus.PENDING,
        )
        db.add(gate)
        await db.flush()
        await enqueue_pending_approval_notification(
            db,
            approval_gate=gate,
        )
        gate_created = True

    run.approval_gate_id = gate.id
    run.authorization_snapshot_json = {
        **dict(run.authorization_snapshot_json or {}),
        "status": (
            "approved"
            if gate.status == GateStatus.APPROVED
            else "rejected"
            if gate.status == GateStatus.REJECTED
            else "plan_review_required"
        ),
        "authorization_status": (
            "approved"
            if gate.status == GateStatus.APPROVED
            else "rejected"
            if gate.status == GateStatus.REJECTED
            else "plan_review_required"
        ),
        "approval_gate_id": gate.id,
        "approval_gate_status": enum_value(gate.status),
        "source": AUTOPILOT_OUTREACH_PLAN_VERSION,
    }
    preflight = await db.get(AutopilotPreflightReport, run.preflight_report_id)
    if preflight is not None:
        preflight.approval_gate_id = gate.id
    activation.kickoff_plan_json = {
        **_activation_plan(activation),
        "staged_outreach_run": outreach_run_plan_snapshot(run),
        "outreach_plan": {
            "status": enum_value(gate.status),
            "outreach_run_id": run.id,
            "target_set_id": target_set.id,
            "envelope_set_id": envelope_set.id,
            "approval_gate_id": gate.id,
        },
    }
    activation.updated_at = utc_now()

    if target_created:
        await record_autopilot_dealer_target_set_events(
            db,
            request,
            operator_email="system",
            target_set=target_set,
            created=True,
        )
    if envelope_created:
        await record_autopilot_target_envelope_set_events(
            db,
            request,
            operator_email="system",
            envelope_set=envelope_set,
            created=True,
        )
    if run_created or target_created or envelope_created or gate_created:
        event_payload = {
            "buyer_id": activation.buyer_id,
            "vehicle_request_id": vehicle_request.id,
            "activation_request_id": activation.id,
            "outreach_run_id": run.id,
            "target_set_id": target_set.id,
            "envelope_set_id": envelope_set.id,
            "approval_gate_id": gate.id,
            "dealer_count": int(envelope_set.prepared_count or 0),
            "payment_status": payment.status,
            "operator_step_required": False,
            "outbound_records_created": False,
            "external_provider_called": False,
        }
        await record_audit_event(
            db,
            actor_type="system",
            actor_id="autopilot_plan_builder",
            event_type="autopilot.outreach_plan_prepared",
            entity_type="approval_gate",
            entity_id=str(gate.id),
            payload=event_payload,
        )
        await record_product_event(
            db,
            event_name="autopilot_outreach_plan_prepared",
            actor_type="system",
            buyer_id=activation.buyer_id,
            vehicle_request_id=vehicle_request.id,
            entity_type="approval_gate",
            entity_id=gate.id,
            source="autopilot_plan_builder",
            route=request.url.path,
            properties=event_payload,
        )
    await db.flush()
    return run, target_set, envelope_set, gate


async def _autopilot_outreach_plan_recipient(
    db: AsyncSession,
    *,
    target: AutopilotDealerTarget,
) -> str:
    if target.contact_point_id is not None:
        contact_point = await db.get(DealerContactPoint, target.contact_point_id)
        if (
            contact_point is not None
            and contact_point.dealer_id == target.dealer_id
            and contact_point.channel == "email"
            and contact_point.is_active
        ):
            return str(contact_point.contact_value or "").strip().lower()
    dealer = await db.get(Dealer, target.dealer_id)
    return (
        str(dealer.contact_email or "").strip().lower()
        if dealer is not None
        else ""
    )


async def serialize_autopilot_outreach_plan(
    db: AsyncSession,
    *,
    vehicle_request: VehicleRequest,
    activation: AutopilotActivationRequest | None,
    context: tuple[
        AutopilotOutreachRun,
        AutopilotDealerTargetSet,
        AutopilotTargetEnvelopeSet,
        ApprovalGate,
    ]
    | None,
    dispatch_status: str | None = None,
    dispatch_count: int = 0,
    queued_for_dispatch: bool = False,
) -> AutopilotOutreachPlanOut:
    if activation is None or context is None:
        return AutopilotOutreachPlanOut(
            vehicle_request_id=vehicle_request.id,
            activation_request_id=activation.id if activation else None,
            plan_status="not_ready",
            target_otd=vehicle_request.target_otd,
            walk_away_otd=vehicle_request.walk_away_otd,
            buyer_safe_explanation=(
                "Complete payment so OTDZEN can prepare your dealer list and "
                "first outreach emails."
            ),
        )
    run, target_set, envelope_set, gate = context
    targets = {
        target.id: target
        for target in await load_autopilot_dealer_targets(
            db,
            target_set_id=target_set.id,
        )
    }
    dealers: list[AutopilotOutreachPlanDealerOut] = []
    for envelope in await load_autopilot_target_envelopes(
        db,
        envelope_set_id=envelope_set.id,
    ):
        if envelope.status != "prepared":
            continue
        target = targets.get(envelope.target_id)
        if target is None or target.dealer_id is None:
            continue
        dealers.append(
            AutopilotOutreachPlanDealerOut(
                dealer_id=target.dealer_id,
                dealer_name=envelope.dealer_name,
                recommended_order=target.recommended_order,
                channel="email",
                recipient=await _autopilot_outreach_plan_recipient(
                    db,
                    target=target,
                ),
                subject=str(envelope.subject_preview or ""),
                body=ensure_disclosure(envelope.body_preview),
            )
        )

    if gate.status == GateStatus.APPROVED:
        plan_status = "approved"
        try:
            current_scope = await build_autopilot_dispatch_approval_scope(
                db,
                envelope_set=envelope_set,
                require_staged_run=False,
            )
            digest_record = (
                await db.execute(
                    select(AutopilotApprovalDigest).where(
                        AutopilotApprovalDigest.approval_gate_id == gate.id
                    )
                )
            ).scalar_one_or_none()
            validation = validate_persisted_autopilot_approval_digest(
                approval_gate=gate,
                approval_digest_record=digest_record,
                current_scope=current_scope,
            )
            if not validation.valid:
                plan_status = "drifted"
        except (HTTPException, AutopilotApprovalDigestError):
            plan_status = "drifted"
    elif gate.status == GateStatus.REJECTED:
        plan_status = "rejected"
    else:
        plan_status = "pending_approval"

    explanations = {
        "pending_approval": (
            "Review the dealers, exact first emails, target price, and "
            "walk-away price. One approval starts policy-checked outreach."
        ),
        "approved": (
            "Your outreach plan is approved and ready for safe dispatch."
        ),
        "rejected": (
            "Your outreach plan is on hold. No dealer outreach was sent."
        ),
        "drifted": (
            "This plan changed after approval and must be reviewed again "
            "before any dealer outreach can be sent."
        ),
    }
    return AutopilotOutreachPlanOut(
        vehicle_request_id=vehicle_request.id,
        activation_request_id=activation.id,
        outreach_run_id=run.id,
        target_set_id=target_set.id,
        envelope_set_id=envelope_set.id,
        plan_status=plan_status,
        approval_gate_id=gate.id,
        approval_gate_status=enum_value(gate.status),
        target_otd=vehicle_request.target_otd,
        walk_away_otd=vehicle_request.walk_away_otd,
        dealer_count=len(dealers),
        dealers=dealers,
        dispatch_status=dispatch_status,
        dispatch_count=dispatch_count,
        queued_for_dispatch=queued_for_dispatch,
        network_delivery=False,
        external_provider_called=False,
        buyer_safe_explanation=explanations[plan_status],
        created_at=gate.created_at,
        decided_at=gate.decided_at,
    )


def serialize_autopilot_target_envelope(
    envelope: AutopilotTargetEnvelope,
) -> AutopilotTargetEnvelopeOut:
    return AutopilotTargetEnvelopeOut(
        id=envelope.id,
        envelope_set_id=envelope.envelope_set_id,
        target_id=envelope.target_id,
        dealer_id=envelope.dealer_id,
        dealer_name=envelope.dealer_name,
        channel=envelope.channel,
        status=envelope.status,
        subject_preview=envelope.subject_preview,
        body_preview=envelope.body_preview,
        webform_preview=envelope.webform_preview,
        template_id=envelope.template_id,
        template_version=envelope.template_version,
        draft_fingerprint=envelope.draft_fingerprint,
        policy_decision_json=envelope.policy_decision_json or {},
        launch_eligibility_status=envelope.launch_eligibility_status,
        blocking_reasons_json=list(envelope.blocking_reasons_json or []),
        warnings_json=list(envelope.warnings_json or []),
        metadata_json=envelope.metadata_json or {},
        created_at=envelope.created_at,
    )


async def serialize_autopilot_target_envelope_set(
    db: AsyncSession,
    envelope_set: AutopilotTargetEnvelopeSet,
) -> AutopilotTargetEnvelopeSetOut:
    envelopes = await load_autopilot_target_envelopes(
        db, envelope_set_id=envelope_set.id
    )
    gate = await autopilot_target_envelope_review_gate(db, envelope_set=envelope_set)
    review_status = autopilot_target_envelope_review_status_for_gate(gate)
    return AutopilotTargetEnvelopeSetOut(
        id=envelope_set.id,
        buyer_id=envelope_set.buyer_id,
        vehicle_request_id=envelope_set.vehicle_request_id,
        activation_request_id=envelope_set.activation_request_id,
        outreach_run_id=envelope_set.outreach_run_id,
        target_set_id=envelope_set.target_set_id,
        target_review_gate_id=envelope_set.target_review_gate_id,
        status=envelope_set.status,
        idempotency_key=envelope_set.idempotency_key,
        envelope_count=int(envelope_set.envelope_count or 0),
        prepared_count=int(envelope_set.prepared_count or 0),
        blocked_count=int(envelope_set.blocked_count or 0),
        missing_context_count=int(envelope_set.missing_context_count or 0),
        side_effect_counts_json=envelope_set.side_effect_counts_json or {},
        forbidden_side_effects_confirmed=bool(
            envelope_set.forbidden_side_effects_confirmed
        ),
        created_by_operator_id=envelope_set.created_by_operator_id,
        buyer_review_status=review_status,
        approval_gate_id=gate.id if gate is not None else None,
        approval_gate_status=enum_value(gate.status) if gate is not None else None,
        approval_gate_summary=gate.summary if gate is not None else None,
        buyer_review_requested_at=gate.created_at if gate is not None else None,
        buyer_review_decided_at=gate.decided_at if gate is not None else None,
        created_at=envelope_set.created_at,
        updated_at=envelope_set.updated_at,
        envelopes=[
            serialize_autopilot_target_envelope(envelope) for envelope in envelopes
        ],
    )


async def record_autopilot_target_envelope_set_events(
    db: AsyncSession,
    request: Request,
    *,
    operator_email: str,
    envelope_set: AutopilotTargetEnvelopeSet,
    created: bool,
) -> None:
    if not created:
        return
    event_suffix = "prepared" if envelope_set.status == "prepared" else "blocked"
    side_effect_counts = envelope_set.side_effect_counts_json or {}
    payload = {
        "buyer_id": envelope_set.buyer_id,
        "vehicle_request_id": envelope_set.vehicle_request_id,
        "activation_request_id": envelope_set.activation_request_id,
        "outreach_run_id": envelope_set.outreach_run_id,
        "target_set_id": envelope_set.target_set_id,
        "target_review_gate_id": envelope_set.target_review_gate_id,
        "envelope_set_id": envelope_set.id,
        "status": envelope_set.status,
        "envelope_count": int(envelope_set.envelope_count or 0),
        "prepared_count": int(envelope_set.prepared_count or 0),
        "blocked_count": int(envelope_set.blocked_count or 0),
        "missing_context_count": int(envelope_set.missing_context_count or 0),
        "side_effect_delta": side_effect_counts.get("delta", {}),
        "forbidden_side_effects_confirmed": bool(
            envelope_set.forbidden_side_effects_confirmed
        ),
        "outbound_records_created": not bool(
            envelope_set.forbidden_side_effects_confirmed
        ),
        "outreach_triggered": False,
        "conversations_created": False,
        "messages_created": False,
        "emails_sent": False,
        "webforms_submitted": False,
        "sms_sent": False,
        "voice_calls_placed": False,
        "contact_discovery_started": False,
    }
    await record_audit_event(
        db,
        actor_type="operator",
        actor_id=operator_email,
        event_type=f"autopilot.target_envelope_set_{event_suffix}",
        entity_type="autopilot_target_envelope_set",
        entity_id=str(envelope_set.id),
        payload=payload,
    )
    await record_product_event(
        db,
        event_name=f"autopilot_target_envelope_set_{event_suffix}",
        actor_type="operator",
        buyer_id=envelope_set.buyer_id,
        vehicle_request_id=envelope_set.vehicle_request_id,
        entity_type="autopilot_target_envelope_set",
        entity_id=envelope_set.id,
        source="operator_autopilot_queue",
        route=request.url.path,
        properties=payload,
    )


def serialize_autopilot_noop_execution_item(
    item: AutopilotNoopExecutionItem,
) -> AutopilotNoopExecutionItemOut:
    return AutopilotNoopExecutionItemOut(
        id=item.id,
        report_id=item.report_id,
        target_envelope_id=item.target_envelope_id,
        dealer_id=item.dealer_id,
        dealer_name=item.dealer_name,
        channel=item.channel,
        status=item.status,
        policy_decision_json=item.policy_decision_json or {},
        launch_eligibility_status=item.launch_eligibility_status,
        template_id=item.template_id,
        template_version=item.template_version,
        draft_fingerprint=item.draft_fingerprint,
        simulated_provider_result_json=item.simulated_provider_result_json or {},
        blocking_reasons_json=[
            str(reason) for reason in (item.blocking_reasons_json or [])
        ],
        warnings_json=[str(warning) for warning in (item.warnings_json or [])],
        created_at=item.created_at,
    )


async def serialize_autopilot_noop_execution_report(
    db: AsyncSession,
    report: AutopilotNoopExecutionReport,
) -> AutopilotNoopExecutionReportOut:
    items = await load_autopilot_noop_execution_items(db, report_id=report.id)
    return AutopilotNoopExecutionReportOut(
        id=report.id,
        buyer_id=report.buyer_id,
        vehicle_request_id=report.vehicle_request_id,
        activation_request_id=report.activation_request_id,
        outreach_run_id=report.outreach_run_id,
        envelope_set_id=report.envelope_set_id,
        status=report.status,
        idempotency_key=report.idempotency_key,
        adapter_name=report.adapter_name,
        final_readiness_snapshot_json=report.final_readiness_snapshot_json or {},
        target_count=int(report.target_count or 0),
        simulated_success_count=int(report.simulated_success_count or 0),
        simulated_blocked_count=int(report.simulated_blocked_count or 0),
        simulated_missing_context_count=int(
            report.simulated_missing_context_count or 0
        ),
        side_effect_counts_json=report.side_effect_counts_json or {},
        forbidden_side_effects_confirmed=bool(report.forbidden_side_effects_confirmed),
        created_by_operator_id=report.created_by_operator_id,
        created_at=report.created_at,
        updated_at=report.updated_at,
        items=[serialize_autopilot_noop_execution_item(item) for item in items],
    )


async def record_autopilot_noop_execution_events(
    db: AsyncSession,
    request: Request,
    *,
    operator_email: str,
    report: AutopilotNoopExecutionReport,
    created: bool,
) -> None:
    if not created:
        return
    items = await load_autopilot_noop_execution_items(db, report_id=report.id)
    payload = noop_execution_event_payload(report, items)
    event_suffix = "completed" if report.status == "completed" else "blocked"
    await record_audit_event(
        db,
        actor_type="operator",
        actor_id=operator_email,
        event_type=f"autopilot.noop_execution_{event_suffix}",
        entity_type="autopilot_noop_execution_report",
        entity_id=str(report.id),
        payload=payload,
    )
    try:
        await record_product_event(
            db,
            event_name=f"autopilot_noop_execution_{event_suffix}",
            actor_type="operator",
            buyer_id=report.buyer_id,
            vehicle_request_id=report.vehicle_request_id,
            entity_type="autopilot_noop_execution_report",
            entity_id=report.id,
            source="operator_autopilot_queue",
            route=request.url.path,
            properties=payload,
        )
    except Exception:
        logger.warning("autopilot_noop_execution_product_event_failed", exc_info=True)


async def get_autopilot_outreach_run_by_key(
    db: AsyncSession,
    *,
    idempotency_key: str,
) -> AutopilotOutreachRun | None:
    result = await db.execute(
        select(AutopilotOutreachRun)
        .where(AutopilotOutreachRun.idempotency_key == idempotency_key)
        .limit(1)
    )
    return result.scalar_one_or_none()


async def latest_autopilot_outreach_run(
    db: AsyncSession,
    *,
    activation_id: int,
) -> AutopilotOutreachRun | None:
    result = await db.execute(
        select(AutopilotOutreachRun)
        .where(AutopilotOutreachRun.activation_request_id == activation_id)
        .order_by(
            AutopilotOutreachRun.created_at.desc(), AutopilotOutreachRun.id.desc()
        )
        .limit(1)
    )
    return result.scalar_one_or_none()


async def filter_visible_operator_autopilot_outreach_runs(
    db: AsyncSession,
    runs: list[AutopilotOutreachRun],
) -> list[AutopilotOutreachRun]:
    lookup = await build_internal_record_lookup(
        db,
        buyer_ids=[run.buyer_id for run in runs if run.buyer_id],
        request_ids=[run.vehicle_request_id for run in runs if run.vehicle_request_id],
    )
    activation_ids = list(
        dict.fromkeys(
            run.activation_request_id for run in runs if run.activation_request_id
        )
    )
    activations_by_id: dict[int, AutopilotActivationRequest] = {}
    if activation_ids:
        result = await db.execute(
            select(AutopilotActivationRequest).where(
                AutopilotActivationRequest.id.in_(activation_ids)
            )
        )
        activations_by_id = {
            activation.id: activation for activation in result.scalars().all()
        }
    visible_activation_ids = {
        activation.id
        for activation in await filter_visible_operator_autopilot_activations(
            db, list(activations_by_id.values())
        )
    }
    return [
        run
        for run in runs
        if run.buyer_id not in lookup.buyer_ids
        and run.vehicle_request_id not in lookup.request_ids
        and run.activation_request_id in visible_activation_ids
        and (
            activations_by_id[run.activation_request_id].buyer_id == run.buyer_id
            and activations_by_id[run.activation_request_id].vehicle_request_id
            == run.vehicle_request_id
        )
    ]


async def ensure_visible_operator_autopilot_outreach_run(
    db: AsyncSession,
    run_id: int,
) -> tuple[AutopilotOutreachRun, AutopilotActivationRequest]:
    run = await db.get(AutopilotOutreachRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Autopilot outreach run not found")
    visible_runs = await filter_visible_operator_autopilot_outreach_runs(db, [run])
    if not visible_runs:
        raise HTTPException(status_code=404, detail="Autopilot outreach run not found")
    activation = await ensure_visible_operator_autopilot_activation(
        db, run.activation_request_id
    )
    if (
        activation.buyer_id != run.buyer_id
        or activation.vehicle_request_id != run.vehicle_request_id
    ):
        raise HTTPException(
            status_code=400,
            detail="Autopilot outreach run is not attached to its activation context",
        )
    return run, activation


async def ensure_operator_autopilot_outreach_run_evidence_access(
    db: AsyncSession,
    run_id: int,
    *,
    operator_role: str,
) -> tuple[AutopilotOutreachRun, AutopilotActivationRequest]:
    """Allow admins to inspect a redacted internal-comp canary evidence pack."""

    run = await db.get(AutopilotOutreachRun, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Autopilot outreach run not found")

    visible_runs = await filter_visible_operator_autopilot_outreach_runs(db, [run])
    if visible_runs:
        activation = await ensure_visible_operator_autopilot_activation(
            db, run.activation_request_id
        )
        return run, activation

    if operator_role != "admin":
        raise HTTPException(status_code=404, detail="Autopilot outreach run not found")

    activation = await db.get(
        AutopilotActivationRequest, run.activation_request_id
    )
    buyer = await db.get(Buyer, run.buyer_id)
    vehicle_request = await db.get(VehicleRequest, run.vehicle_request_id)
    payment = (
        (
            await db.execute(
                select(AutopilotActivationPayment)
                .where(
                    AutopilotActivationPayment.activation_request_id
                    == run.activation_request_id
                )
                .order_by(AutopilotActivationPayment.id.desc())
                .limit(1)
            )
        )
        .scalars()
        .first()
    )
    if (
        activation is None
        or buyer is None
        or vehicle_request is None
        or activation.buyer_id != run.buyer_id
        or activation.vehicle_request_id != run.vehicle_request_id
        or vehicle_request.buyer_id != run.buyer_id
        or not is_internal_comp_buyer_record(buyer)
        or not is_internal_comp_activation_payment(payment)
    ):
        raise HTTPException(status_code=404, detail="Autopilot outreach run not found")
    return run, activation


async def ensure_visible_operator_autopilot_dealer_target_set(
    db: AsyncSession,
    target_set_id: int,
) -> tuple[AutopilotDealerTargetSet, AutopilotOutreachRun, AutopilotActivationRequest]:
    target_set = await db.get(AutopilotDealerTargetSet, target_set_id)
    if target_set is None:
        raise HTTPException(
            status_code=404, detail="Autopilot dealer target set not found"
        )
    run, activation = await ensure_visible_operator_autopilot_outreach_run(
        db, target_set.outreach_run_id
    )
    if (
        run.activation_request_id != target_set.activation_request_id
        or run.vehicle_request_id != target_set.vehicle_request_id
        or run.buyer_id != target_set.buyer_id
        or activation.id != target_set.activation_request_id
    ):
        raise HTTPException(
            status_code=400,
            detail="Dealer target set is not attached to its staged run context",
        )
    return target_set, run, activation


async def ensure_visible_operator_autopilot_target_envelope_set(
    db: AsyncSession,
    envelope_set_id: int,
) -> tuple[
    AutopilotTargetEnvelopeSet,
    AutopilotDealerTargetSet,
    AutopilotOutreachRun,
    AutopilotActivationRequest,
]:
    envelope_set = await db.get(AutopilotTargetEnvelopeSet, envelope_set_id)
    if envelope_set is None:
        raise HTTPException(
            status_code=404, detail="Autopilot target envelope set not found"
        )
    (
        target_set,
        run,
        activation,
    ) = await ensure_visible_operator_autopilot_dealer_target_set(
        db, envelope_set.target_set_id
    )
    if (
        target_set.id != envelope_set.target_set_id
        or target_set.activation_request_id != envelope_set.activation_request_id
        or target_set.outreach_run_id != envelope_set.outreach_run_id
        or target_set.vehicle_request_id != envelope_set.vehicle_request_id
        or target_set.buyer_id != envelope_set.buyer_id
    ):
        raise HTTPException(
            status_code=400,
            detail="Autopilot target envelope set is not attached to its staged context",
        )
    return envelope_set, target_set, run, activation


async def ensure_visible_operator_autopilot_noop_execution_report(
    db: AsyncSession,
    report_id: int,
) -> tuple[
    AutopilotNoopExecutionReport, AutopilotOutreachRun, AutopilotActivationRequest
]:
    report = await db.get(AutopilotNoopExecutionReport, report_id)
    if report is None:
        raise HTTPException(
            status_code=404, detail="Autopilot no-op execution report not found"
        )
    run, activation = await ensure_visible_operator_autopilot_outreach_run(
        db, report.outreach_run_id
    )
    if (
        run.activation_request_id != report.activation_request_id
        or run.vehicle_request_id != report.vehicle_request_id
        or run.buyer_id != report.buyer_id
    ):
        raise HTTPException(
            status_code=400,
            detail="Autopilot no-op execution report is not attached to its staged run context",
        )
    return report, run, activation


async def latest_visible_operator_autopilot_outreach_run(
    db: AsyncSession,
    *,
    activation_id: int | None = None,
) -> AutopilotOutreachRun | None:
    query = select(AutopilotOutreachRun).order_by(
        AutopilotOutreachRun.created_at.desc(),
        AutopilotOutreachRun.id.desc(),
    )
    if activation_id is not None:
        query = query.where(AutopilotOutreachRun.activation_request_id == activation_id)
    offset = 0
    batch_size = 50
    while True:
        result = await db.execute(query.offset(offset).limit(batch_size))
        batch = result.scalars().all()
        if not batch:
            return None
        visible_runs = await filter_visible_operator_autopilot_outreach_runs(db, batch)
        if visible_runs:
            return visible_runs[0]
        offset += len(batch)


async def resolve_visible_operator_pre_live_context(
    db: AsyncSession,
    *,
    activation_id: int | None,
    outreach_run_id: int | None,
) -> tuple[int | None, int | None]:
    if outreach_run_id is not None:
        run, activation = await ensure_visible_operator_autopilot_outreach_run(
            db, outreach_run_id
        )
        if activation_id is not None and activation.id != activation_id:
            raise HTTPException(
                status_code=404, detail="Pre-live Autopilot context not found"
            )
        return activation.id, run.id
    if activation_id is not None:
        activation = await ensure_visible_operator_autopilot_activation(
            db, activation_id
        )
        run = await latest_visible_operator_autopilot_outreach_run(
            db, activation_id=activation.id
        )
        return activation.id, run.id if run is not None else None
    run = await latest_visible_operator_autopilot_outreach_run(db)
    if run is None:
        return 0, None
    return run.activation_request_id, run.id


async def ensure_visible_operator_pre_live_snapshot(
    db: AsyncSession,
    snapshot_id: int,
) -> AutopilotPreLiveReleaseCandidateSnapshot:
    snapshot = await db.get(AutopilotPreLiveReleaseCandidateSnapshot, snapshot_id)
    if snapshot is None:
        raise HTTPException(
            status_code=404, detail="Pre-live release candidate snapshot not found"
        )
    if snapshot.outreach_run_id is not None:
        run, activation = await ensure_visible_operator_autopilot_outreach_run(
            db, snapshot.outreach_run_id
        )
        if (
            snapshot.activation_request_id is not None
            and snapshot.activation_request_id != activation.id
        ) or (
            snapshot.vehicle_request_id is not None
            and snapshot.vehicle_request_id != run.vehicle_request_id
        ):
            raise HTTPException(
                status_code=400,
                detail="Pre-live release candidate snapshot context is inconsistent",
            )
        return snapshot
    if snapshot.activation_request_id is not None:
        activation = await ensure_visible_operator_autopilot_activation(
            db, snapshot.activation_request_id
        )
        if (
            snapshot.vehicle_request_id is not None
            and snapshot.vehicle_request_id != activation.vehicle_request_id
        ):
            raise HTTPException(
                status_code=400,
                detail="Pre-live release candidate snapshot context is inconsistent",
            )
        return snapshot
    if snapshot.vehicle_request_id is not None:
        lookup = await build_internal_record_lookup(
            db, request_ids=[snapshot.vehicle_request_id]
        )
        if snapshot.vehicle_request_id in lookup.request_ids:
            raise HTTPException(
                status_code=404, detail="Pre-live release candidate snapshot not found"
            )
    return snapshot


async def filter_visible_operator_pre_live_snapshot_payloads(
    db: AsyncSession,
    snapshots: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    visible_snapshots: list[dict[str, Any]] = []
    for snapshot in snapshots:
        snapshot_id = snapshot.get("id")
        if not isinstance(snapshot_id, int):
            visible_snapshots.append(snapshot)
            continue
        try:
            await ensure_visible_operator_pre_live_snapshot(db, snapshot_id)
        except HTTPException as exc:
            if exc.status_code == 404:
                continue
            raise
        visible_snapshots.append(snapshot)
    return visible_snapshots


def outreach_run_plan_snapshot(run: AutopilotOutreachRun) -> dict[str, Any]:
    dealer_plan = (
        run.dealer_channel_plan_json
        if isinstance(run.dealer_channel_plan_json, dict)
        else {}
    )
    return {
        "id": run.id,
        "status": run.status,
        "preflight_report_id": run.preflight_report_id,
        "approval_gate_id": run.approval_gate_id,
        "recommended_first_channel": run.recommended_first_channel,
        "forbidden_side_effects_confirmed": bool(run.forbidden_side_effects_confirmed),
        "side_effect_counts": run.side_effect_counts_json or {},
        "staged_at": run.staged_at.isoformat() if run.staged_at is not None else None,
        "expires_at": run.expires_at.isoformat()
        if run.expires_at is not None
        else None,
        "cancelled_at": run.cancelled_at.isoformat()
        if run.cancelled_at is not None
        else None,
        "cancel_reason": run.cancel_reason,
        "last_lifecycle_action": (
            dealer_plan.get("last_lifecycle_action")
            if isinstance(dealer_plan.get("last_lifecycle_action"), dict)
            else {}
        ),
        "last_revalidation": (
            dealer_plan.get("last_revalidation")
            if isinstance(dealer_plan.get("last_revalidation"), dict)
            else {}
        ),
    }


def autopilot_outreach_run_key(
    *,
    activation_id: int,
    preflight_report_id: int,
    status: str,
) -> str:
    return f"autopilot-outreach-run:{activation_id}:{preflight_report_id}:{status}"


AUTOPILOT_OUTREACH_RUN_MUTABLE_STATUSES = {
    "staged",
    "blocked",
    "sent",
    "partially_sent",
}


def refresh_activation_outreach_run_snapshot(
    activation: AutopilotActivationRequest,
    run: AutopilotOutreachRun,
) -> None:
    plan = _activation_plan(activation)
    activation.kickoff_plan_json = {
        **plan,
        "staged_outreach_run": outreach_run_plan_snapshot(run),
        "outreach_triggered": False,
    }
    activation.updated_at = utc_now()


def update_outreach_run_lifecycle_snapshot(
    run: AutopilotOutreachRun,
    *,
    action: str,
    result: dict[str, Any],
    blocked_reasons: list[str],
    side_effect_counts: dict[str, Any],
    checks: dict[str, bool] | None = None,
) -> None:
    dealer_plan = (
        run.dealer_channel_plan_json
        if isinstance(run.dealer_channel_plan_json, dict)
        else {}
    )
    recorded_at = utc_now().isoformat()
    lifecycle_action = {
        "action": action,
        "status": run.status,
        "result_status": result.get("status"),
        "blocked_reasons": blocked_reasons,
        "checks": checks or {},
        "side_effect_counts": side_effect_counts,
        "recorded_at": recorded_at,
        "outreach_triggered": False,
        "outbound_records_created": not bool(side_effect_counts.get("all_zero")),
    }
    next_plan = {
        **dealer_plan,
        "last_lifecycle_action": lifecycle_action,
        "execution_enabled": False,
        "stage_only": True,
    }
    if action == "revalidate":
        next_plan["last_revalidation"] = {
            **lifecycle_action,
            "revalidated_at": recorded_at,
        }
    run.dealer_channel_plan_json = next_plan
    run.updated_at = utc_now()


async def persist_autopilot_outreach_run_event(
    db: AsyncSession,
    request: Request,
    *,
    actor_id: str,
    activation: AutopilotActivationRequest,
    run: AutopilotOutreachRun | None,
    event_suffix: str,
    status: str,
    blocked_reasons: list[str],
    side_effect_counts: dict[str, Any],
) -> None:
    entity_type = (
        "autopilot_outreach_run" if run is not None else "autopilot_activation_request"
    )
    entity_id = str(run.id if run is not None else activation.id)
    await record_audit_event(
        db,
        actor_type="operator",
        actor_id=actor_id,
        event_type=f"autopilot.outreach_run_{event_suffix}",
        entity_type=entity_type,
        entity_id=entity_id,
        payload={
            "buyer_id": activation.buyer_id,
            "vehicle_request_id": activation.vehicle_request_id,
            "activation_request_id": activation.id,
            "outreach_run_id": run.id if run is not None else None,
            "preflight_report_id": run.preflight_report_id if run is not None else None,
            "status": status,
            "blocked_reasons": blocked_reasons,
            "side_effect_delta": side_effect_counts.get("delta", {}),
            "forbidden_side_effects_confirmed": bool(
                side_effect_counts.get("all_zero")
            ),
            "outreach_triggered": False,
            "outbound_records_created": not bool(side_effect_counts.get("all_zero")),
        },
    )
    await record_product_event(
        db,
        event_name=f"autopilot_outreach_run_{event_suffix}",
        actor_type="operator",
        buyer_id=activation.buyer_id,
        vehicle_request_id=activation.vehicle_request_id,
        entity_type=entity_type,
        entity_id=run.id if run is not None else activation.id,
        source="operator_autopilot_queue",
        route=request.url.path,
        properties={
            "status": status,
            "blocked_reason_count": len(blocked_reasons),
            "forbidden_side_effects_confirmed": bool(
                side_effect_counts.get("all_zero")
            ),
            "outbound_records_created": not bool(side_effect_counts.get("all_zero")),
            "recommended_first_channel_present": bool(
                run and run.recommended_first_channel
            ),
        },
    )


async def prepare_admin_autopilot_kickoff_draft(
    activation_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotActivationRequestOut:
    operator_email, _, _ = require_operator(request)
    activation = await ensure_visible_operator_autopilot_activation(db, activation_id)
    vehicle_request = await db.get(VehicleRequest, activation.vehicle_request_id)
    if vehicle_request is None:
        raise HTTPException(status_code=404, detail="Request not found")

    plan = activation.kickoff_plan_json or {}
    existing_packet = (
        plan.get("kickoff_draft_packet")
        if isinstance(plan.get("kickoff_draft_packet"), dict)
        else None
    )
    if existing_packet:
        return await serialize_autopilot_activation(db, activation)

    dealer_set_summary = await build_autopilot_dealer_set_summary(
        db, vehicle_request=vehicle_request
    )
    packet = build_autopilot_kickoff_draft(
        vehicle_request=vehicle_request,
        dealer_set_summary=dealer_set_summary,
        prepared_at=utc_now().isoformat(),
        activation_request_id=activation.id,
    )
    quote_context = await quote_context_summary(
        db, vehicle_request_id=vehicle_request.id
    )
    event_suffix = packet["draft_status"]

    if packet["draft_status"] != "missing_context":
        try:
            policy_decision = await policy_service.evaluate_outbound_message(
                subject=packet["subject"],
                body=packet["body_text"],
                channel="email",
                quote_data_available=bool(quote_context["quote_data_available"]),
                verified_quote_available=bool(
                    quote_context["verified_quote_available"]
                ),
            )
            decision_payload = policy_decision_payload(policy_decision)
        except Exception as exc:
            decision_payload = {
                "allowed": False,
                "requires_buyer_approval": False,
                "reason": "Policy service error while preparing kickoff draft",
                "blocked_terms": [],
                "matched_terms": [],
                "severity": "block",
                "reasons": ["policy_service_error"],
                "audit_payload": {"error_type": exc.__class__.__name__},
            }
        checked_at = utc_now().isoformat()
        decision_payload = apply_autopilot_policy_check_metadata(
            packet, decision_payload, checked_at=checked_at
        )
        if not bool(decision_payload.get("allowed")):
            packet["draft_status"] = "blocked"
            packet["blocking_reasons"] = list(
                decision_payload.get("reasons") or []
            ) or [str(decision_payload.get("reason") or "Policy blocked the draft.")]
        event_suffix = packet["draft_status"]

    plan = {
        **plan,
        "kickoff_draft_packet": packet,
        "draft_only": True,
        "outreach_triggered": False,
    }
    activation.kickoff_plan_json = plan
    activation.updated_at = utc_now()
    activation.reviewed_at = activation.reviewed_at or activation.updated_at
    activation.reviewed_by_operator_id = (
        activation.reviewed_by_operator_id
        or await operator_user_id_for_email(db, operator_email)
    )

    event_type = f"autopilot.kickoff_draft_{event_suffix}"
    event_name = f"autopilot_kickoff_draft_{event_suffix}"
    await record_audit_event(
        db,
        actor_type="operator",
        actor_id=operator_email,
        event_type=event_type,
        entity_type="autopilot_activation_request",
        entity_id=str(activation.id),
        payload={
            "buyer_id": activation.buyer_id,
            "vehicle_request_id": activation.vehicle_request_id,
            "draft_status": packet["draft_status"],
            "subject": packet["subject"],
            "template_id": packet.get("template_id"),
            "template_version": packet.get("template_version"),
            "draft_fingerprint": packet.get("draft_fingerprint"),
            "policy_checked_template_id": packet.get("policy_checked_template_id"),
            "policy_checked_template_version": packet.get(
                "policy_checked_template_version"
            ),
            "policy_checked_draft_fingerprint": packet.get(
                "policy_checked_draft_fingerprint"
            ),
            "dealer_set_summary": dealer_set_summary,
            "policy_decision": packet.get("policy_decision_json") or {},
            "blocking_reasons": packet.get("blocking_reasons") or [],
            "forbidden_side_effects_confirmed": True,
            "outbound_records_created": False,
        },
    )
    await record_product_event(
        db,
        event_name=event_name,
        actor_type="operator",
        buyer_id=activation.buyer_id,
        vehicle_request_id=activation.vehicle_request_id,
        entity_type="autopilot_activation_request",
        entity_id=activation.id,
        source="operator_autopilot_queue",
        route=request.url.path,
        properties={
            "draft_status": packet["draft_status"],
            "template_id": packet.get("template_id"),
            "template_version": packet.get("template_version"),
            "draft_fingerprint": packet.get("draft_fingerprint"),
            "policy_allowed": bool(
                (packet.get("policy_decision_json") or {}).get("allowed")
            ),
            "blocking_reason_count": len(packet.get("blocking_reasons") or []),
            "available_dealer_count": dealer_set_summary.get("available_dealer_count"),
            "forbidden_side_effects_confirmed": True,
            "outbound_records_created": False,
        },
    )
    await db.commit()
    await db.refresh(activation)
    return await serialize_autopilot_activation(db, activation)


async def request_admin_autopilot_buyer_authorization(
    activation_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotActivationRequestOut:
    operator_email, _, _ = require_operator(request)
    activation = await ensure_visible_operator_autopilot_activation(db, activation_id)
    if activation.status == "cancelled":
        raise HTTPException(status_code=400, detail="Autopilot activation is cancelled")
    vehicle_request = await db.get(VehicleRequest, activation.vehicle_request_id)
    if vehicle_request is None:
        raise HTTPException(status_code=404, detail="Request not found")
    packet = _kickoff_draft_packet(activation)
    if packet is None:
        raise HTTPException(
            status_code=400,
            detail="Prepared kickoff draft is required before buyer authorization",
        )
    if packet.get("draft_status") != "prepared":
        raise HTTPException(
            status_code=400,
            detail="Only prepared kickoff drafts can request buyer authorization",
        )

    gates = await autopilot_authorization_gates(db, activation=activation)
    existing_gate = choose_autopilot_authorization_gate(gates)
    if existing_gate is not None and existing_gate.status in {
        GateStatus.PENDING,
        GateStatus.APPROVED,
    }:
        scope = (
            existing_gate.metadata_json
            if isinstance(existing_gate.metadata_json, dict)
            else {}
        )
        update_activation_authorization_snapshot(
            activation,
            gate=existing_gate,
            status=autopilot_authorization_status_for_gate(activation, existing_gate),
            scope=scope,
        )
        await db.commit()
        await db.refresh(activation)
        return await serialize_autopilot_activation(db, activation)

    scope = build_autopilot_authorization_scope(
        activation=activation,
        vehicle_request=vehicle_request,
        kickoff_draft_packet=packet,
    )
    gate = ApprovalGate(
        buyer_id=activation.buyer_id,
        vehicle_request_id=activation.vehicle_request_id,
        conversation_id=None,
        message_id=None,
        gate_type=AUTOPILOT_AUTHORIZATION_GATE_TYPE,
        summary="Review and approve Autopilot outreach authorization for this vehicle request.",
        metadata_json=scope,
        status=GateStatus.PENDING,
    )
    db.add(gate)
    await db.flush()
    update_activation_authorization_snapshot(
        activation,
        gate=gate,
        status=autopilot_authorization_status_for_gate(activation, gate),
        scope=scope,
    )
    activation.reviewed_at = activation.reviewed_at or utc_now()
    activation.reviewed_by_operator_id = (
        activation.reviewed_by_operator_id
        or await operator_user_id_for_email(db, operator_email)
    )
    await record_audit_event(
        db,
        actor_type="operator",
        actor_id=operator_email,
        event_type="autopilot.authorization_requested",
        entity_type="approval_gate",
        entity_id=str(gate.id),
        payload={
            "buyer_id": activation.buyer_id,
            "vehicle_request_id": activation.vehicle_request_id,
            "activation_request_id": activation.id,
            "approval_gate_id": gate.id,
            "gate_type": enum_value(gate.gate_type),
            "scope": scope,
            "outreach_triggered": False,
            "outbound_records_created": False,
        },
    )
    await record_product_event(
        db,
        event_name="autopilot_authorization_requested",
        actor_type="operator",
        buyer_id=activation.buyer_id,
        vehicle_request_id=activation.vehicle_request_id,
        entity_type="approval_gate",
        entity_id=gate.id,
        source="operator_autopilot_queue",
        route=request.url.path,
        properties={
            "status": "pending_buyer_authorization",
            "gate_status": enum_value(gate.status),
            "gate_type": enum_value(gate.gate_type),
            "allowed_channel_count": len(scope.get("allowed_channels_preview") or []),
            "forbidden_side_effect_count": len(
                scope.get("forbidden_side_effects") or []
            ),
            "outreach_triggered": False,
            "outbound_records_created": False,
        },
    )
    await db.commit()
    await db.refresh(activation)
    return await serialize_autopilot_activation(db, activation)


async def run_admin_autopilot_final_preflight(
    activation_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotPreflightRunOut:
    operator_email, _, _ = require_operator(request)
    operator_user_id = await operator_user_id_for_email(db, operator_email)
    before_counts = await autopilot_side_effect_counts(db)
    activation = await ensure_visible_operator_autopilot_activation(db, activation_id)
    vehicle_request = await db.get(VehicleRequest, activation.vehicle_request_id)
    if vehicle_request is None:
        raise HTTPException(status_code=404, detail="Request not found")
    buyer = await db.get(Buyer, activation.buyer_id)
    if buyer is None:
        raise HTTPException(status_code=404, detail="Buyer not found")

    plan = _activation_plan(activation)
    packet = _kickoff_draft_packet(activation)
    gate = await autopilot_authorization_gate(db, activation=activation)
    authorization_status = autopilot_authorization_status_for_gate(activation, gate)
    authorization_snapshot = (
        plan.get("autopilot_authorization")
        if isinstance(plan.get("autopilot_authorization"), dict)
        else {}
    )
    dealer_set_summary = await build_autopilot_dealer_set_summary(
        db, vehicle_request=vehicle_request
    )
    readiness = await build_autopilot_readiness_response(
        db, buyer=buyer, vehicle_request=vehicle_request
    )
    readiness_snapshot = readiness.model_dump(mode="json")
    health = await build_automation_health(
        db, vehicle_request=vehicle_request, config=automation_runtime_config()
    )
    channel_health_snapshot = health.model_dump(mode="json")
    quote_context = await quote_context_summary(
        db, vehicle_request_id=vehicle_request.id
    )
    launch_eligibility = await evaluate_launch_eligibility_for_request(
        db,
        vehicle_request=vehicle_request,
        buyer=buyer,
    )
    launch_eligibility_payload = launch_eligibility.to_payload()

    policy_payload: dict[str, Any] = {
        "allowed": False,
        "reason": "Kickoff draft is missing.",
        "severity": "block",
        "reasons": ["kickoff_draft_missing"],
    }
    if packet is not None:
        try:
            policy_decision = await policy_service.evaluate_outbound_message(
                subject=str(packet.get("subject") or ""),
                body=str(packet.get("body_text") or ""),
                channel="email",
                quote_data_available=bool(quote_context["quote_data_available"]),
                verified_quote_available=bool(
                    quote_context["verified_quote_available"]
                ),
            )
            policy_payload = policy_decision_payload(policy_decision)
        except Exception as exc:
            policy_payload = {
                "allowed": False,
                "reason": "Policy service error while running final preflight",
                "severity": "block",
                "reasons": ["policy_service_error"],
                "audit_payload": {"error_type": exc.__class__.__name__},
            }
        policy_payload = with_autopilot_policy_check_metadata(
            policy_payload,
            packet=packet,
            checked_at=utc_now().isoformat(),
        )

    pending_gate_result = await db.execute(
        select(ApprovalGate)
        .where(
            ApprovalGate.buyer_id == activation.buyer_id,
            ApprovalGate.vehicle_request_id == activation.vehicle_request_id,
            ApprovalGate.status == GateStatus.PENDING,
        )
        .order_by(ApprovalGate.created_at.desc(), ApprovalGate.id.desc())
    )
    pending_blocking_gates = [
        pending_gate
        for pending_gate in pending_gate_result.scalars().all()
        if gate is None or pending_gate.id != gate.id
    ]

    recommended_first_channel = (
        str(packet.get("recommended_first_channel") or "").strip()
        if packet is not None
        else str(plan.get("recommended_first_channel") or "").strip()
    ) or None
    checks = {
        "activation_exists": True,
        "request_exists": True,
        "kickoff_plan_exists": bool(plan),
        "kickoff_draft_exists": packet is not None,
        "kickoff_draft_status_prepared": bool(
            packet and packet.get("draft_status") == "prepared"
        ),
        "buyer_authorization_approved": autopilot_outreach_authorization_satisfied(
            authorization_status
        ),
        "autopilot_readiness_ready": bool(readiness.ready),
        "policy_allows_draft": autopilot_policy_allows_with_authorization(
            policy_payload,
            authorization_status=authorization_status,
        ),
        "dealer_or_sourcing_context_available": bool(
            dealer_set_summary.get("dealer_context_present")
        ),
        "recommended_first_channel_present": bool(recommended_first_channel),
        "channel_health_available": bool(
            channel_health_snapshot.get("channel_count", 0)
        ),
        "launch_eligibility_allowed": bool(launch_eligibility.allowed),
        "no_pending_blocking_approval_gates_except_authorization": len(
            pending_blocking_gates
        )
        == 0,
    }
    blocked_reasons: list[str] = []
    warnings: list[str] = []
    if not checks["kickoff_plan_exists"]:
        blocked_reasons.append("Kickoff plan is missing.")
    if not checks["kickoff_draft_exists"]:
        blocked_reasons.append("Kickoff draft packet is missing.")
    elif not checks["kickoff_draft_status_prepared"]:
        blocked_reasons.append("Kickoff draft is not prepared.")
    if not checks["buyer_authorization_approved"]:
        blocked_reasons.append("Autopilot outreach authorization is not satisfied.")
    if not checks["autopilot_readiness_ready"]:
        blocked_reasons.extend(
            readiness.blocking_reasons or ["Autopilot readiness no longer passes."]
        )
        warnings.extend(readiness.warnings or [])
    if not checks["policy_allows_draft"]:
        blocked_reasons.append(
            str(policy_payload.get("reason") or "Policy blocked the kickoff draft.")
        )
    if not checks["dealer_or_sourcing_context_available"]:
        blocked_reasons.append(
            "No non-internal dealer or sourcing context is available."
        )
    if not checks["recommended_first_channel_present"]:
        blocked_reasons.append("Recommended first channel is missing.")
    if not checks["channel_health_available"]:
        blocked_reasons.append("Channel health snapshot is unavailable.")
    if not checks["launch_eligibility_allowed"]:
        blocked_reasons.append(launch_eligibility.operator_message)
    if pending_blocking_gates:
        blocked_reasons.append(
            "Pending approval gates remain before outreach can be considered."
        )

    after_counts = await autopilot_side_effect_counts(db)
    side_effect_counts = autopilot_side_effect_delta(before_counts, after_counts)
    forbidden_side_effects_confirmed = bool(side_effect_counts.get("all_zero"))
    if not forbidden_side_effects_confirmed:
        blocked_reasons.append("Dry run changed outbound/channel side-effect counts.")

    if (
        not checks["kickoff_draft_exists"]
        or not checks["recommended_first_channel_present"]
        or not checks["dealer_or_sourcing_context_available"]
    ):
        status = "missing_context"
    elif not checks["buyer_authorization_approved"]:
        status = "authorization_required"
    elif not checks["policy_allows_draft"]:
        status = "policy_blocked"
    elif blocked_reasons or not forbidden_side_effects_confirmed:
        status = "blocked"
    else:
        status = "passed"

    kickoff_draft_snapshot = autopilot_kickoff_draft_snapshot(
        packet=packet,
        recommended_first_channel=recommended_first_channel,
        dealer_set_summary=dealer_set_summary,
        policy_payload=policy_payload,
    )
    report = AutopilotPreflightReport(
        buyer_id=activation.buyer_id,
        vehicle_request_id=activation.vehicle_request_id,
        activation_request_id=activation.id,
        approval_gate_id=gate.id if gate is not None else None,
        status=status,
        readiness_snapshot_json={
            **readiness_snapshot,
            "checks": checks,
            "launch_eligibility": launch_eligibility_payload,
        },
        kickoff_draft_snapshot_json=kickoff_draft_snapshot,
        authorization_snapshot_json={
            **authorization_snapshot,
            "authorization_status": authorization_status,
            "approval_gate_status": enum_value(gate.status)
            if gate is not None
            else None,
        },
        channel_health_snapshot_json=channel_health_snapshot,
        policy_decision_json=policy_payload,
        recommended_first_channel=recommended_first_channel,
        blocked_reasons_json=blocked_reasons,
        warnings_json=warnings,
        forbidden_side_effects_confirmed=forbidden_side_effects_confirmed,
        side_effect_counts_json=side_effect_counts,
        created_by_operator_id=operator_user_id,
    )
    db.add(report)
    await db.flush()
    activation.kickoff_plan_json = {
        **plan,
        "final_preflight_report": preflight_report_plan_snapshot(report),
        "outreach_triggered": False,
    }
    activation.updated_at = utc_now()

    event_suffix = (
        "passed"
        if status == "passed"
        else "missing_context"
        if status == "missing_context"
        else "blocked"
    )
    await record_audit_event(
        db,
        actor_type="operator",
        actor_id=operator_email,
        event_type=f"autopilot.final_preflight_{event_suffix}",
        entity_type="autopilot_preflight_report",
        entity_id=str(report.id),
        payload={
            "buyer_id": activation.buyer_id,
            "vehicle_request_id": activation.vehicle_request_id,
            "activation_request_id": activation.id,
            "approval_gate_id": report.approval_gate_id,
            "status": status,
            "checks": checks,
            "blocked_reasons": blocked_reasons,
            "warnings": warnings,
            "launch_eligibility": launch_eligibility_payload,
            "side_effect_delta": side_effect_counts.get("delta", {}),
            "forbidden_side_effects_confirmed": forbidden_side_effects_confirmed,
            "outreach_triggered": False,
        },
    )
    await record_launch_eligibility_events(
        db,
        request,
        actor_id=operator_email,
        buyer_id=activation.buyer_id,
        vehicle_request_id=activation.vehicle_request_id,
        entity_type="autopilot_preflight_report",
        entity_id=report.id,
        decision=launch_eligibility,
    )
    await record_product_event(
        db,
        event_name=f"autopilot_final_preflight_{event_suffix}",
        actor_type="operator",
        buyer_id=activation.buyer_id,
        vehicle_request_id=activation.vehicle_request_id,
        entity_type="autopilot_preflight_report",
        entity_id=report.id,
        source="operator_autopilot_queue",
        route=request.url.path,
        properties={
            "status": status,
            "blocked_reason_count": len(blocked_reasons),
            "warning_count": len(warnings),
            "forbidden_side_effects_confirmed": forbidden_side_effects_confirmed,
            "outbound_records_created": not forbidden_side_effects_confirmed,
            "recommended_first_channel_present": bool(recommended_first_channel),
            "launch_eligibility_status": launch_eligibility.status,
            "launch_eligibility_allowed": launch_eligibility.allowed,
        },
    )
    await db.commit()
    await db.refresh(report)
    await db.refresh(activation)
    return AutopilotPreflightRunOut(
        activation=await serialize_autopilot_activation(db, activation),
        report=serialize_autopilot_preflight_report(report),
    )


@app.get(
    "/api/admin/autopilot-activations/{activation_id}/preflight-reports",
    response_model=list[AutopilotPreflightReportOut],
)
async def list_admin_autopilot_preflight_reports(
    activation_id: int,
    request: Request,
    limit: int = Query(default=10, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
) -> list[AutopilotPreflightReportOut]:
    require_operator(request)
    activation = await ensure_visible_operator_autopilot_activation(db, activation_id)
    result = await db.execute(
        select(AutopilotPreflightReport)
        .where(AutopilotPreflightReport.activation_request_id == activation.id)
        .order_by(
            AutopilotPreflightReport.created_at.desc(),
            AutopilotPreflightReport.id.desc(),
        )
        .limit(limit)
    )
    return [
        serialize_autopilot_preflight_report(report)
        for report in result.scalars().all()
    ]


async def stage_admin_autopilot_outreach_run(
    activation_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotOutreachRunStageOut:
    operator_email, _, _ = require_operator(request)
    operator_user_id = await operator_user_id_for_email(db, operator_email)
    before_counts = await autopilot_side_effect_counts(db)
    activation = await ensure_visible_operator_autopilot_activation(db, activation_id)
    vehicle_request = await db.get(VehicleRequest, activation.vehicle_request_id)
    if vehicle_request is None:
        raise HTTPException(status_code=404, detail="Request not found")

    plan = _activation_plan(activation)
    packet = _kickoff_draft_packet(activation)
    gate = await autopilot_authorization_gate(db, activation=activation)
    authorization_status = autopilot_authorization_status_for_gate(activation, gate)
    authorization_snapshot = (
        plan.get("autopilot_authorization")
        if isinstance(plan.get("autopilot_authorization"), dict)
        else {}
    )
    dealer_set_summary = await build_autopilot_dealer_set_summary(
        db, vehicle_request=vehicle_request
    )
    preflight_report = await latest_autopilot_preflight_report(
        db, activation_id=activation.id
    )

    after_counts = await autopilot_side_effect_counts(db)
    side_effect_counts = autopilot_side_effect_delta(before_counts, after_counts)
    own_side_effects_confirmed = bool(side_effect_counts.get("all_zero"))

    blocked_reasons: list[str] = []
    if activation.status == "cancelled":
        blocked_reasons.append("Autopilot activation is cancelled.")
    if packet is None:
        blocked_reasons.append(
            "Prepared kickoff draft is required before staging outreach."
        )
    elif packet.get("draft_status") != "prepared":
        blocked_reasons.append(
            "Only prepared kickoff drafts can be staged for outreach review."
        )
    if not autopilot_outreach_authorization_satisfied(authorization_status):
        blocked_reasons.append("Autopilot outreach authorization is not satisfied.")
    if preflight_report is None:
        blocked_reasons.append(
            "Passed final preflight is required before staging outreach."
        )
        await persist_autopilot_outreach_run_event(
            db,
            request,
            actor_id=operator_email,
            activation=activation,
            run=None,
            event_suffix="blocked",
            status="blocked",
            blocked_reasons=blocked_reasons,
            side_effect_counts=side_effect_counts,
        )
        await db.commit()
        raise HTTPException(
            status_code=400,
            detail="Passed final preflight is required before staging outreach",
        )
    if preflight_report.status != "passed":
        blocked_reasons.append("Latest final preflight did not pass.")
    if not bool(preflight_report.forbidden_side_effects_confirmed):
        blocked_reasons.append(
            "Latest final preflight did not confirm zero forbidden side effects."
        )
    if not own_side_effects_confirmed:
        blocked_reasons.append("Staging changed outbound/channel side-effect counts.")

    recommended_first_channel = (
        str(preflight_report.recommended_first_channel or "").strip()
        or (
            str(packet.get("recommended_first_channel") or "").strip()
            if packet is not None
            else ""
        )
        or (str(plan.get("recommended_first_channel") or "").strip())
    ) or None
    if not recommended_first_channel:
        blocked_reasons.append("Recommended first channel is missing.")

    status = "blocked" if blocked_reasons else "staged"
    idempotency_key = autopilot_outreach_run_key(
        activation_id=activation.id,
        preflight_report_id=preflight_report.id,
        status=status,
    )
    existing = await get_autopilot_outreach_run_by_key(
        db, idempotency_key=idempotency_key
    )
    if existing is not None:
        activation.kickoff_plan_json = {
            **plan,
            "staged_outreach_run": outreach_run_plan_snapshot(existing),
            "outreach_triggered": False,
        }
        activation.updated_at = utc_now()
        await db.commit()
        await db.refresh(activation)
        return AutopilotOutreachRunStageOut(
            activation=await serialize_autopilot_activation(db, activation),
            run=serialize_autopilot_outreach_run(existing),
        )

    preflight_snapshot = preflight_report_plan_snapshot(preflight_report)
    preflight_policy_payload = (
        preflight_report.policy_decision_json
        if isinstance(preflight_report.policy_decision_json, dict)
        else {}
    )
    kickoff_draft_snapshot = autopilot_kickoff_draft_snapshot(
        packet=packet,
        recommended_first_channel=recommended_first_channel,
        dealer_set_summary=dealer_set_summary,
        policy_payload=preflight_policy_payload,
    )
    current_authorization_snapshot = {
        **authorization_snapshot,
        "authorization_status": authorization_status,
        "approval_gate_id": gate.id if gate is not None else None,
        "approval_gate_status": enum_value(gate.status) if gate is not None else None,
        "outreach_triggered": False,
    }
    preflight_readiness_snapshot = (
        preflight_report.readiness_snapshot_json
        if isinstance(preflight_report.readiness_snapshot_json, dict)
        else {}
    )
    launch_eligibility_snapshot = (
        preflight_readiness_snapshot.get("launch_eligibility")
        if isinstance(preflight_readiness_snapshot.get("launch_eligibility"), dict)
        else {}
    )
    dealer_channel_plan = {
        "stage_only": True,
        "execution_enabled": False,
        "recommended_first_channel": recommended_first_channel,
        "dealer_set_summary": dealer_set_summary,
        "launch_eligibility": launch_eligibility_snapshot,
        "forbidden_side_effects": [
            "no dealer email send",
            "no webform submit",
            "no SMS send",
            "no voice call",
            "no live chat",
            "no contact discovery",
            "no conversation bootstrap",
            "no message creation",
        ],
    }
    run = AutopilotOutreachRun(
        buyer_id=activation.buyer_id,
        vehicle_request_id=activation.vehicle_request_id,
        activation_request_id=activation.id,
        preflight_report_id=preflight_report.id,
        approval_gate_id=gate.id
        if gate is not None
        else preflight_report.approval_gate_id,
        status=status,
        idempotency_key=idempotency_key,
        recommended_first_channel=recommended_first_channel,
        kickoff_draft_snapshot_json=kickoff_draft_snapshot,
        preflight_snapshot_json=preflight_snapshot,
        authorization_snapshot_json=current_authorization_snapshot,
        dealer_channel_plan_json=dealer_channel_plan,
        policy_decision_json=preflight_report.policy_decision_json or {},
        forbidden_side_effects_confirmed=own_side_effects_confirmed,
        side_effect_counts_json=side_effect_counts,
        staged_by_operator_id=operator_user_id,
        staged_at=utc_now(),
        expires_at=(utc_now() + timedelta(hours=24)) if status == "staged" else None,
    )
    db.add(run)
    await db.flush()
    activation.kickoff_plan_json = {
        **plan,
        "staged_outreach_run": outreach_run_plan_snapshot(run),
        "outreach_triggered": False,
    }
    activation.updated_at = utc_now()
    activation.reviewed_at = activation.reviewed_at or activation.updated_at
    activation.reviewed_by_operator_id = (
        activation.reviewed_by_operator_id or operator_user_id
    )
    await persist_autopilot_outreach_run_event(
        db,
        request,
        actor_id=operator_email,
        activation=activation,
        run=run,
        event_suffix="staged" if status == "staged" else "blocked",
        status=status,
        blocked_reasons=blocked_reasons,
        side_effect_counts=side_effect_counts,
    )
    await db.commit()
    await db.refresh(run)
    await db.refresh(activation)
    return AutopilotOutreachRunStageOut(
        activation=await serialize_autopilot_activation(db, activation),
        run=serialize_autopilot_outreach_run(run),
    )


@app.get(
    "/api/admin/autopilot-outreach-runs", response_model=list[AutopilotOutreachRunOut]
)
async def list_admin_autopilot_outreach_runs(
    request: Request,
    status: str | None = Query(default=None),
    activation_id: int | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> list[AutopilotOutreachRunOut]:
    require_operator(request)
    query = select(AutopilotOutreachRun)
    if status:
        query = query.where(AutopilotOutreachRun.status == status)
    if activation_id is not None:
        query = query.where(AutopilotOutreachRun.activation_request_id == activation_id)
    query = query.order_by(
        AutopilotOutreachRun.created_at.desc(), AutopilotOutreachRun.id.desc()
    )
    visible_runs: list[AutopilotOutreachRun] = []
    offset = 0
    batch_size = max(limit * 3, 50)
    while len(visible_runs) < limit:
        result = await db.execute(query.offset(offset).limit(batch_size))
        batch = result.scalars().all()
        if not batch:
            break
        visible_runs.extend(
            await filter_visible_operator_autopilot_outreach_runs(db, batch)
        )
        offset += len(batch)
    return [serialize_autopilot_outreach_run(run) for run in visible_runs[:limit]]


@app.get(
    "/api/admin/autopilot-outreach-runs/{run_id}",
    response_model=AutopilotOutreachRunOut,
)
async def get_admin_autopilot_outreach_run(
    run_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotOutreachRunOut:
    require_operator(request)
    run, _activation = await ensure_visible_operator_autopilot_outreach_run(db, run_id)
    return serialize_autopilot_outreach_run(run)


@app.get(
    "/api/admin/autopilot-outreach-runs/{run_id}/evidence-pack",
    response_model=AutopilotEvidencePackOut,
)
async def get_admin_autopilot_outreach_run_evidence_pack(
    run_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotEvidencePackOut:
    operator_email, _, operator_role = require_operator(request)
    run, activation = await ensure_operator_autopilot_outreach_run_evidence_access(
        db,
        run_id,
        operator_role=operator_role,
    )
    pack = await build_autopilot_evidence_pack(
        db, activation=activation, staged_run=run
    )
    await record_autopilot_evidence_pack_viewed(
        db,
        request,
        operator_email=operator_email,
        activation=activation,
        evidence_pack=pack,
        entity_type="autopilot_outreach_run",
        entity_id=run.id,
    )
    await db.commit()
    return AutopilotEvidencePackOut.model_validate(pack)


@app.get(
    "/api/admin/autopilot-outreach-runs/{run_id}/execution-readiness",
    response_model=AutopilotExecutionReadinessOut,
)
async def get_admin_autopilot_outreach_run_execution_readiness(
    run_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotExecutionReadinessOut:
    require_operator(request)
    run, activation = await ensure_visible_operator_autopilot_outreach_run(db, run_id)
    payload = await build_autopilot_execution_readiness(
        db, activation=activation, staged_run=run
    )
    return AutopilotExecutionReadinessOut.model_validate(payload)


@app.get(
    "/api/admin/autopilot-outreach-runs/{run_id}/final-outreach-readiness",
    response_model=AutopilotFinalOutreachReadinessOut,
)
async def get_admin_autopilot_outreach_run_final_outreach_readiness(
    run_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotFinalOutreachReadinessOut:
    require_operator(request)
    await ensure_visible_operator_autopilot_outreach_run(db, run_id)
    payload = await evaluate_autopilot_final_outreach_readiness(
        db, outreach_run_id=run_id
    )
    if payload is None:
        raise HTTPException(status_code=404, detail="Autopilot outreach run not found")
    return AutopilotFinalOutreachReadinessOut.model_validate(payload)


@app.post(
    "/api/admin/autopilot-outreach-runs/{run_id}/live-execution/run",
)
async def run_admin_autopilot_live_execution_gate(
    run_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    operator_email, _, _ = require_operator(request)
    stub_dispatch_enabled = (
        os.getenv("OTDZEN_AUTOPILOT_STUB_DISPATCH_ENABLED", "")
        .strip()
        .lower()
        in {"1", "true", "yes", "on"}
    )
    requested_provider = requested_autopilot_execution_provider()
    if (
        requested_provider in AUTOPILOT_STUB_PROVIDER_NAMES
        and not stub_dispatch_enabled
    ):
        raise HTTPException(
            status_code=409,
            detail="Autopilot stub dispatch is disabled",
        )
    try:
        transport = resolve_autopilot_execution_transport(
            requested_provider
        )
    except LiveExecutionProviderBlocked as exc:
        raise HTTPException(
            status_code=409,
            detail=exc.reason_code,
        ) from exc
    try:
        result = await execute_autopilot_run(
            db,
            outreach_run_id=run_id,
            transport=transport,
        )
    except AutopilotDispatchBlocked as exc:
        raise HTTPException(status_code=409, detail=exc.reason_code) from exc
    if result.status == "blocked":
        raise HTTPException(
            status_code=409,
            detail=result.blocked_reason or "Autopilot dispatch was blocked",
        )

    dispatches = [
        {
            "status": dispatch.status,
            "dispatch_id": dispatch.dispatch_id,
            "target_envelope_id": dispatch.target_envelope_id,
            "conversation_id": dispatch.conversation_id,
            "message_id": dispatch.message_id,
            "replayed": dispatch.replayed,
            "redacted_receipt": dispatch.redacted_receipt,
        }
        for dispatch in result.dispatches
    ]
    external_provider_called = any(
        dispatch.redacted_receipt.get("external_provider_called") is True
        for dispatch in result.dispatches
        if not dispatch.replayed
    )
    network_delivery = bool(
        transport.network_delivery and external_provider_called
    )
    payload = {
        "outreach_run_id": result.outreach_run_id,
        "status": result.status,
        "transport": transport.provider,
        "network_delivery": network_delivery,
        "dispatches": dispatches,
        "dispatch_count": len(dispatches),
        "replayed_count": sum(
            1 for dispatch in result.dispatches if dispatch.replayed
        ),
        "new_dispatch_count": sum(
            1 for dispatch in result.dispatches if not dispatch.replayed
        ),
        "blocked_reason": result.blocked_reason,
        "external_provider_called": external_provider_called,
        "outreach_triggered": any(
            not dispatch.replayed for dispatch in result.dispatches
        ),
    }
    executed_run = await db.get(AutopilotOutreachRun, run_id)
    await record_audit_event(
        db,
        actor_type="operator",
        actor_id=operator_email,
        event_type=(
            "autopilot.stub_dispatch_completed"
            if transport.provider == "stub"
            else "autopilot.dispatch_completed"
        ),
        entity_type="autopilot_outreach_run",
        entity_id=str(run_id),
        payload={
            "status": payload["status"],
            "transport": transport.provider,
            "network_delivery": network_delivery,
            "dispatch_count": payload["dispatch_count"],
            "replayed_count": payload["replayed_count"],
            "new_dispatch_count": payload["new_dispatch_count"],
            "external_provider_called": external_provider_called,
            "outbound_record_created": payload["new_dispatch_count"] > 0,
            "outreach_triggered": payload["outreach_triggered"],
            "raw_sensitive_payload_stored": False,
        },
    )
    await record_product_event(
        db,
        event_name=(
            "autopilot_outreach_sent"
            if payload["new_dispatch_count"] > 0
            else "autopilot_outreach_dispatch_replayed"
        ),
        actor_type="operator",
        buyer_id=executed_run.buyer_id if executed_run is not None else None,
        vehicle_request_id=(
            executed_run.vehicle_request_id
            if executed_run is not None
            else None
        ),
        entity_type="autopilot_outreach_run",
        entity_id=run_id,
        source="operator_autopilot_queue",
        route=request.url.path,
        properties={
            "status": payload["status"],
            "transport": transport.provider,
            "network_delivery": network_delivery,
            "dispatch_count": payload["dispatch_count"],
            "replayed_count": payload["replayed_count"],
            "new_dispatch_count": payload["new_dispatch_count"],
            "external_provider_called": external_provider_called,
            "outbound_record_created": payload["new_dispatch_count"] > 0,
            "outreach_triggered": payload["outreach_triggered"],
        },
    )
    await db.commit()
    return payload


@app.get(
    "/api/admin/autopilot-pre-live-runbook",
    response_model=AutopilotPreLiveRunbookOut,
)
async def get_admin_autopilot_pre_live_runbook(
    request: Request,
    activation_id: int | None = Query(default=None, ge=1),
    outreach_run_id: int | None = Query(default=None, ge=1),
    db: AsyncSession = Depends(get_db),
) -> AutopilotPreLiveRunbookOut:
    require_operator(request)
    activation_id, outreach_run_id = await resolve_visible_operator_pre_live_context(
        db,
        activation_id=activation_id,
        outreach_run_id=outreach_run_id,
    )
    payload = await build_autopilot_pre_live_runbook(
        db,
        activation_id=activation_id,
        outreach_run_id=outreach_run_id,
    )
    return AutopilotPreLiveRunbookOut.model_validate(payload)


@app.get(
    "/api/admin/autopilot-pre-live-release-candidate-snapshots",
    response_model=AutopilotPreLiveReleaseCandidateSnapshotListOut,
)
async def list_admin_autopilot_pre_live_release_candidate_snapshots(
    request: Request,
    activation_id: int | None = Query(default=None, ge=1),
    outreach_run_id: int | None = Query(default=None, ge=1),
    db: AsyncSession = Depends(get_db),
) -> AutopilotPreLiveReleaseCandidateSnapshotListOut:
    require_operator(request)
    if outreach_run_id is not None:
        (
            activation_id,
            outreach_run_id,
        ) = await resolve_visible_operator_pre_live_context(
            db,
            activation_id=activation_id,
            outreach_run_id=outreach_run_id,
        )
    elif activation_id is not None:
        activation = await ensure_visible_operator_autopilot_activation(
            db, activation_id
        )
        activation_id = activation.id
    snapshots = await list_pre_live_release_candidate_snapshots(
        db,
        activation_id=activation_id,
        outreach_run_id=outreach_run_id,
    )
    snapshots = await filter_visible_operator_pre_live_snapshot_payloads(db, snapshots)
    return AutopilotPreLiveReleaseCandidateSnapshotListOut.model_validate(
        {
            "snapshots": snapshots,
            "read_only": True,
            "non_executing": True,
            "live_outbound_enabled": False,
            "external_provider_called": False,
            "outbound_record_created": False,
        }
    )


@app.post(
    "/api/admin/autopilot-pre-live-release-candidate-snapshots",
    response_model=AutopilotPreLiveReleaseCandidateSnapshotOut,
)
async def create_admin_autopilot_pre_live_release_candidate_snapshot(
    request: Request,
    activation_id: int | None = Query(default=None, ge=1),
    outreach_run_id: int | None = Query(default=None, ge=1),
    db: AsyncSession = Depends(get_db),
) -> AutopilotPreLiveReleaseCandidateSnapshotOut:
    operator_email, _operator_name, _operator_role = require_operator(request)
    operator_user_id = await operator_user_id_for_email(db, operator_email)
    activation_id, outreach_run_id = await resolve_visible_operator_pre_live_context(
        db,
        activation_id=activation_id,
        outreach_run_id=outreach_run_id,
    )
    async with db.begin_nested():
        payload = await create_pre_live_release_candidate_snapshot(
            db,
            activation_id=activation_id,
            outreach_run_id=outreach_run_id,
            operator_user_id=operator_user_id,
        )
        await record_request_audit_event(
            db,
            request,
            event_type="autopilot.pre_live_release_candidate_snapshot_created",
            entity_type="autopilot_pre_live_release_candidate_snapshot",
            entity_id=str(payload["id"]),
            payload={
                "snapshot_key": payload["snapshot_key"],
                "fingerprint": payload["fingerprint"],
                "status": payload["status"],
                "ready_for_go_review": payload["ready_for_go_review"],
                "activation_request_id": payload["activation_request_id"],
                "outreach_run_id": payload["outreach_run_id"],
                "vehicle_request_id": payload["vehicle_request_id"],
                "read_only": True,
                "immutable": True,
                "live_outbound_enabled": False,
                "external_provider_called": False,
                "outbound_record_created": False,
            },
        )
    await db.commit()
    return AutopilotPreLiveReleaseCandidateSnapshotOut.model_validate(payload)


@app.get(
    "/api/admin/autopilot-pre-live-release-candidate-snapshots/drift-check",
    response_model=AutopilotPreLiveReleaseCandidateSnapshotDriftOut,
)
async def get_admin_autopilot_pre_live_release_candidate_snapshot_drift(
    request: Request,
    snapshot_id: int | None = Query(default=None, ge=1),
    activation_id: int | None = Query(default=None, ge=1),
    outreach_run_id: int | None = Query(default=None, ge=1),
    db: AsyncSession = Depends(get_db),
) -> AutopilotPreLiveReleaseCandidateSnapshotDriftOut:
    require_operator(request)
    if snapshot_id is not None:
        await ensure_visible_operator_pre_live_snapshot(db, snapshot_id)
    else:
        (
            activation_id,
            outreach_run_id,
        ) = await resolve_visible_operator_pre_live_context(
            db,
            activation_id=activation_id,
            outreach_run_id=outreach_run_id,
        )
    payload = await build_pre_live_release_candidate_snapshot_drift(
        db,
        snapshot_id=snapshot_id,
        activation_id=activation_id,
        outreach_run_id=outreach_run_id,
    )
    return AutopilotPreLiveReleaseCandidateSnapshotDriftOut.model_validate(payload)


@app.get(
    "/api/admin/autopilot-pre-live-release-candidate-snapshots/{snapshot_id}",
    response_model=AutopilotPreLiveReleaseCandidateSnapshotOut,
)
async def get_admin_autopilot_pre_live_release_candidate_snapshot(
    snapshot_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotPreLiveReleaseCandidateSnapshotOut:
    require_operator(request)
    snapshot = await ensure_visible_operator_pre_live_snapshot(db, snapshot_id)
    return AutopilotPreLiveReleaseCandidateSnapshotOut.model_validate(
        serialize_pre_live_release_candidate_snapshot(snapshot)
    )


@app.get(
    "/api/admin/autopilot-execution-providers",
    response_model=AutopilotExecutionProviderRegistryOut,
)
async def get_admin_autopilot_execution_providers(
    request: Request,
) -> AutopilotExecutionProviderRegistryOut:
    require_operator(request)
    providers = list_execution_provider_capabilities()
    return AutopilotExecutionProviderRegistryOut.model_validate(
        {
            "contract_version": EXECUTION_PROVIDER_CONTRACT_VERSION,
            "providers": providers,
            "registered_provider_names": [
                str(provider.get("name")) for provider in providers
            ],
            "live_outbound_enabled": any(
                bool(provider.get("live_outbound_enabled")) for provider in providers
            ),
            "external_provider_enabled": any(
                bool(provider.get("external_provider_enabled"))
                for provider in providers
            ),
            "creates_outbound_records": any(
                bool(provider.get("creates_outbound_records")) for provider in providers
            ),
            "validation_only": True,
        }
    )


def serialize_execution_provider_approval_evidence(
    record: AutopilotExecutionProviderApprovalEvidence,
) -> dict[str, Any]:
    return {
        "id": record.id,
        "provider_name": record.provider_name,
        "checklist_key": record.checklist_key,
        "status": record.status,
        "note": record.note,
        "source_ref": record.source_ref,
        "reviewer": record.reviewer,
        "reviewer_operator_id": record.reviewer_operator_id,
        "created_at": record.created_at,
        "updated_at": record.updated_at,
        "live_outbound_enabled": False,
        "external_provider_called": False,
        "outbound_record_created": False,
    }


async def load_execution_provider_approval_evidence_payloads(
    db: AsyncSession,
    *,
    provider_name: str | None = None,
) -> list[dict[str, Any]]:
    normalized_provider = (
        normalize_manifest_provider_name(provider_name) if provider_name else None
    )
    query = select(AutopilotExecutionProviderApprovalEvidence)
    if normalized_provider:
        query = query.where(
            AutopilotExecutionProviderApprovalEvidence.provider_name
            == normalized_provider
        )
    query = query.order_by(
        AutopilotExecutionProviderApprovalEvidence.provider_name.asc(),
        AutopilotExecutionProviderApprovalEvidence.checklist_key.asc(),
        AutopilotExecutionProviderApprovalEvidence.created_at.desc(),
        AutopilotExecutionProviderApprovalEvidence.id.desc(),
    )
    records = (await db.execute(query)).scalars().all()
    return [
        serialize_execution_provider_approval_evidence(record) for record in records
    ]


def execution_provider_approval_checklist_keys(provider_name: str) -> set[str]:
    validation = validate_execution_provider_approval_packet(provider_name)
    if validation is None:
        return set()
    return {item.key for item in validation.required_evidence}


@app.get(
    "/api/admin/autopilot-execution-providers/approval-packets",
    response_model=AutopilotExecutionProviderApprovalPacketListOut,
)
async def get_admin_autopilot_execution_provider_approval_packets(
    request: Request,
) -> AutopilotExecutionProviderApprovalPacketListOut:
    require_operator(request)
    packets = list_execution_provider_approval_packets()
    return AutopilotExecutionProviderApprovalPacketListOut.model_validate(
        {
            "packet_version": EXECUTION_PROVIDER_APPROVAL_PACKET_VERSION,
            "manifest_version": EXECUTION_PROVIDER_MANIFEST_VERSION,
            "packets": packets,
            "approved_provider_names": [
                str(packet.get("provider_name"))
                for packet in packets
                if packet.get("approval_status") == EXECUTION_PROVIDER_APPROVAL_APPROVED
            ],
            "blocked_provider_names": [
                str(packet.get("provider_name"))
                for packet in packets
                if packet.get("approval_status") != EXECUTION_PROVIDER_APPROVAL_APPROVED
            ],
            "read_only": True,
            "non_executing": True,
            "live_outbound_enabled": any(
                bool(packet.get("live_outbound_enabled")) for packet in packets
            ),
            "external_provider_enabled": any(
                bool(packet.get("external_provider_enabled")) for packet in packets
            ),
            "creates_outbound_records": any(
                bool(packet.get("creates_outbound_records")) for packet in packets
            ),
        }
    )


@app.get(
    "/api/admin/autopilot-execution-providers/approval-checklist-validations",
    response_model=AutopilotExecutionProviderApprovalValidationListOut,
)
async def get_admin_autopilot_execution_provider_approval_checklist_validations(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotExecutionProviderApprovalValidationListOut:
    require_operator(request)
    evidence_records = await load_execution_provider_approval_evidence_payloads(db)
    validations = list_execution_provider_approval_validations(evidence_records)
    return AutopilotExecutionProviderApprovalValidationListOut.model_validate(
        {
            "validation_version": EXECUTION_PROVIDER_APPROVAL_VALIDATION_VERSION,
            "manifest_version": EXECUTION_PROVIDER_MANIFEST_VERSION,
            "packet_version": EXECUTION_PROVIDER_APPROVAL_PACKET_VERSION,
            "validations": validations,
            "read_only": True,
            "non_executing": True,
            "live_outbound_enabled": any(
                bool(validation.get("live_outbound_enabled"))
                for validation in validations
            ),
            "external_provider_enabled": any(
                bool(validation.get("external_provider_enabled"))
                for validation in validations
            ),
            "creates_outbound_records": any(
                bool(validation.get("creates_outbound_records"))
                for validation in validations
            ),
            "external_provider_called": any(
                bool(validation.get("external_provider_called"))
                for validation in validations
            ),
            "outbound_record_created": any(
                bool(validation.get("outbound_record_created"))
                for validation in validations
            ),
        }
    )


@app.get(
    "/api/admin/autopilot-execution-providers/approval-evidence",
    response_model=AutopilotExecutionProviderApprovalEvidenceListOut,
)
async def list_admin_autopilot_execution_provider_approval_evidence(
    request: Request,
    provider_name: str | None = Query(default=None, min_length=1, max_length=64),
    db: AsyncSession = Depends(get_db),
) -> AutopilotExecutionProviderApprovalEvidenceListOut:
    require_operator(request)
    normalized_provider = (
        normalize_manifest_provider_name(provider_name) if provider_name else None
    )
    if (
        normalized_provider
        and get_execution_provider_approval_packet(normalized_provider) is None
    ):
        raise HTTPException(
            status_code=404, detail="Execution provider approval packet not found"
        )
    evidence = await load_execution_provider_approval_evidence_payloads(
        db, provider_name=normalized_provider
    )
    return AutopilotExecutionProviderApprovalEvidenceListOut.model_validate(
        {
            "provider_name": normalized_provider,
            "evidence": evidence,
            "read_only": False,
            "non_executing": True,
            "live_outbound_enabled": False,
            "external_provider_enabled": False,
            "creates_outbound_records": False,
            "external_provider_called": False,
            "outbound_record_created": False,
        }
    )


@app.post(
    "/api/admin/autopilot-execution-providers/approval-evidence",
    response_model=AutopilotExecutionProviderApprovalEvidenceOut,
)
async def create_admin_autopilot_execution_provider_approval_evidence(
    payload: AutopilotExecutionProviderApprovalEvidenceCreateRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotExecutionProviderApprovalEvidenceOut:
    operator_email, operator_name, _ = require_operator(request)
    normalized_provider = normalize_manifest_provider_name(payload.provider_name)
    packet = get_execution_provider_approval_packet(normalized_provider)
    if packet is None:
        raise HTTPException(
            status_code=404, detail="Execution provider approval packet not found"
        )

    checklist_key = payload.checklist_key.strip()
    if checklist_key not in execution_provider_approval_checklist_keys(
        normalized_provider
    ):
        raise HTTPException(
            status_code=400, detail="Checklist key is not required for this provider"
        )

    status = payload.status.strip().lower()
    if status not in EXECUTION_PROVIDER_APPROVAL_EVIDENCE_ALLOWED_STATUSES:
        raise HTTPException(status_code=400, detail="Unsupported evidence status")

    reviewer = operator_name or operator_email
    if (
        operator_name
        and operator_email
        and operator_name.strip().lower() != operator_email
    ):
        reviewer = f"{operator_name} <{operator_email}>"
    operator_user_id = await operator_user_id_for_email(db, operator_email)
    evidence = AutopilotExecutionProviderApprovalEvidence(
        provider_name=normalized_provider,
        checklist_key=checklist_key,
        status=status,
        note=payload.note.strip() if payload.note else None,
        source_ref=payload.source_ref.strip() if payload.source_ref else None,
        reviewer=reviewer,
        reviewer_operator_id=operator_user_id,
    )
    db.add(evidence)
    await db.flush()
    await record_request_audit_event(
        db,
        request,
        event_type="autopilot.execution_provider_approval_evidence_recorded",
        entity_type="autopilot_execution_provider_approval_evidence",
        entity_id=str(evidence.id),
        payload={
            "provider_name": normalized_provider,
            "checklist_key": checklist_key,
            "status": status,
            "source_ref": evidence.source_ref,
            "note_length": len(evidence.note or ""),
            "approval_status_after_write": packet.approval_status,
            "registration_approved_after_write": False,
            "live_outbound_enabled": False,
            "external_provider_called": False,
            "outbound_record_created": False,
        },
    )
    await db.commit()
    await db.refresh(evidence)
    return AutopilotExecutionProviderApprovalEvidenceOut.model_validate(
        serialize_execution_provider_approval_evidence(evidence)
    )


@app.get(
    "/api/admin/autopilot-execution-providers/approval-packets/{provider_name}",
    response_model=AutopilotExecutionProviderApprovalPacketOut,
)
async def get_admin_autopilot_execution_provider_approval_packet(
    provider_name: str,
    request: Request,
) -> AutopilotExecutionProviderApprovalPacketOut:
    require_operator(request)
    packet = get_execution_provider_approval_packet(provider_name)
    if packet is None:
        raise HTTPException(
            status_code=404, detail="Execution provider approval packet not found"
        )
    return AutopilotExecutionProviderApprovalPacketOut.model_validate(
        packet.to_payload()
    )


@app.get(
    "/api/admin/autopilot-execution-providers/approval-packets/{provider_name}/validation",
    response_model=AutopilotExecutionProviderApprovalValidationOut,
)
async def get_admin_autopilot_execution_provider_approval_packet_validation(
    provider_name: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotExecutionProviderApprovalValidationOut:
    require_operator(request)
    evidence_records = await load_execution_provider_approval_evidence_payloads(
        db, provider_name=provider_name
    )
    validation = validate_execution_provider_approval_packet(
        provider_name, evidence_records
    )
    if validation is None:
        raise HTTPException(
            status_code=404,
            detail="Execution provider approval checklist validation not found",
        )
    return AutopilotExecutionProviderApprovalValidationOut.model_validate(
        validation.to_payload()
    )


@app.post(
    "/api/admin/autopilot-execution-providers/validate",
    response_model=AutopilotExecutionProviderResultOut,
)
async def validate_admin_autopilot_execution_provider(
    payload: AutopilotExecutionProviderValidateRequest,
    request: Request,
) -> AutopilotExecutionProviderResultOut:
    require_operator(request)
    result = execute_execution_provider(
        ExecutionProviderRequest(
            provider_name=payload.provider_name,
            target_envelope_id=payload.target_envelope_id,
            channel=payload.channel,
            template_id=payload.template_id,
            template_version=payload.template_version,
            draft_fingerprint=payload.draft_fingerprint,
            policy_decision=payload.policy_decision,
            launch_eligibility_status=payload.launch_eligibility_status,
            dealer_id=payload.dealer_id,
            dealer_name=payload.dealer_name,
            metadata=payload.metadata,
        )
    )
    return AutopilotExecutionProviderResultOut.model_validate(result.to_payload())


@app.post(
    "/api/admin/autopilot-outreach-runs/{run_id}/noop-execution/run",
    response_model=AutopilotNoopExecutionReportOut,
)
async def run_admin_autopilot_noop_execution(
    run_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotNoopExecutionReportOut:
    operator_email, _, _ = require_operator(request)
    operator_user_id = await operator_user_id_for_email(db, operator_email)
    await ensure_visible_operator_autopilot_outreach_run(db, run_id)
    try:
        report, created = await run_autopilot_noop_execution(
            db,
            outreach_run_id=run_id,
            created_by_operator_id=operator_user_id,
        )
    except AutopilotNoopExecutionNotFound as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except AutopilotNoopExecutionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await record_autopilot_noop_execution_events(
        db,
        request,
        operator_email=operator_email,
        report=report,
        created=created,
    )
    await db.commit()
    await db.refresh(report)
    return await serialize_autopilot_noop_execution_report(db, report)


@app.get(
    "/api/admin/autopilot-outreach-runs/{run_id}/noop-execution",
    response_model=AutopilotNoopExecutionReportOut,
)
async def get_admin_autopilot_noop_execution_for_run(
    run_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotNoopExecutionReportOut:
    require_operator(request)
    run, _activation = await ensure_visible_operator_autopilot_outreach_run(db, run_id)
    report = await latest_autopilot_noop_execution_report_for_run(
        db, outreach_run_id=run.id
    )
    if report is None:
        raise HTTPException(
            status_code=404, detail="Autopilot no-op execution report not found"
        )
    return await serialize_autopilot_noop_execution_report(db, report)


@app.get(
    "/api/admin/autopilot-noop-execution-reports/{report_id}",
    response_model=AutopilotNoopExecutionReportOut,
)
async def get_admin_autopilot_noop_execution_report(
    report_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotNoopExecutionReportOut:
    require_operator(request)
    (
        report,
        _run,
        _activation,
    ) = await ensure_visible_operator_autopilot_noop_execution_report(db, report_id)
    return await serialize_autopilot_noop_execution_report(db, report)


async def build_admin_autopilot_dealer_target_set(
    run_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotDealerTargetSetOut:
    operator_email, _, _ = require_operator(request)
    operator_user_id = await operator_user_id_for_email(db, operator_email)
    run, activation = await ensure_visible_operator_autopilot_outreach_run(db, run_id)
    vehicle_request = await db.get(VehicleRequest, run.vehicle_request_id)
    if vehicle_request is None:
        raise HTTPException(status_code=404, detail="Request not found")
    buyer = await db.get(Buyer, run.buyer_id)
    try:
        target_set, created = await build_autopilot_dealer_target_set(
            db,
            run=run,
            activation=activation,
            vehicle_request=vehicle_request,
            buyer=buyer,
            created_by_operator_id=operator_user_id,
        )
    except AutopilotTargetingError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await record_autopilot_dealer_target_set_events(
        db,
        request,
        operator_email=operator_email,
        target_set=target_set,
        created=created,
    )
    await db.commit()
    await db.refresh(target_set)
    return await serialize_autopilot_dealer_target_set(db, target_set)


@app.get(
    "/api/admin/autopilot-outreach-runs/{run_id}/dealer-target-set",
    response_model=AutopilotDealerTargetSetOut,
)
async def get_admin_autopilot_outreach_run_dealer_target_set(
    run_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotDealerTargetSetOut:
    require_operator(request)
    run, _activation = await ensure_visible_operator_autopilot_outreach_run(db, run_id)
    target_set = await latest_autopilot_dealer_target_set_for_run(
        db, outreach_run_id=run.id
    )
    if target_set is None:
        raise HTTPException(
            status_code=404, detail="Autopilot dealer target set not found"
        )
    return await serialize_autopilot_dealer_target_set(db, target_set)


@app.get(
    "/api/admin/autopilot-dealer-target-sets/{target_set_id}",
    response_model=AutopilotDealerTargetSetOut,
)
async def get_admin_autopilot_dealer_target_set(
    target_set_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotDealerTargetSetOut:
    require_operator(request)
    (
        target_set,
        _run,
        _activation,
    ) = await ensure_visible_operator_autopilot_dealer_target_set(db, target_set_id)
    return await serialize_autopilot_dealer_target_set(db, target_set)


async def request_admin_autopilot_dealer_target_set_buyer_review(
    target_set_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotDealerTargetSetOut:
    operator_email, _, _ = require_operator(request)
    (
        target_set,
        run,
        activation,
    ) = await ensure_visible_operator_autopilot_dealer_target_set(db, target_set_id)
    vehicle_request = await db.get(VehicleRequest, target_set.vehicle_request_id)
    if vehicle_request is None:
        raise HTTPException(
            status_code=404, detail="Dealer target set context not found"
        )
    if (
        activation.vehicle_request_id != target_set.vehicle_request_id
        or activation.buyer_id != target_set.buyer_id
    ):
        raise HTTPException(
            status_code=400,
            detail="Dealer target set is not attached to its activation context",
        )

    gate, created = await create_or_reuse_autopilot_target_set_review_gate(
        db, target_set=target_set
    )
    if created:
        await record_autopilot_target_set_review_event(
            db,
            request,
            event_suffix="requested",
            actor_type="operator",
            actor_id=operator_email,
            gate=gate,
            target_set=target_set,
        )
    await db.commit()
    await db.refresh(target_set)
    return await serialize_autopilot_dealer_target_set(db, target_set)


async def prepare_admin_autopilot_target_envelopes(
    target_set_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotTargetEnvelopeSetOut:
    operator_email, _, _ = require_operator(request)
    operator_user_id = await operator_user_id_for_email(db, operator_email)
    (
        target_set,
        _run,
        _activation,
    ) = await ensure_visible_operator_autopilot_dealer_target_set(db, target_set_id)
    try:
        envelope_set, created = await build_autopilot_target_envelope_set(
            db,
            target_set=target_set,
            created_by_operator_id=operator_user_id,
        )
    except AutopilotEnvelopeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await record_autopilot_target_envelope_set_events(
        db,
        request,
        operator_email=operator_email,
        envelope_set=envelope_set,
        created=created,
    )
    await db.commit()
    await db.refresh(envelope_set)
    return await serialize_autopilot_target_envelope_set(db, envelope_set)


@app.get(
    "/api/admin/autopilot-dealer-target-sets/{target_set_id}/target-envelopes",
    response_model=AutopilotTargetEnvelopeSetOut,
)
async def get_admin_autopilot_target_envelopes_for_target_set(
    target_set_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotTargetEnvelopeSetOut:
    require_operator(request)
    (
        target_set,
        _run,
        _activation,
    ) = await ensure_visible_operator_autopilot_dealer_target_set(db, target_set_id)
    envelope_set = await latest_autopilot_target_envelope_set_for_target_set(
        db, target_set_id=target_set.id
    )
    if envelope_set is None:
        raise HTTPException(
            status_code=404, detail="Autopilot target envelope set not found"
        )
    return await serialize_autopilot_target_envelope_set(db, envelope_set)


async def request_admin_autopilot_target_envelope_buyer_review(
    envelope_set_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotTargetEnvelopeSetOut:
    operator_email, _, _ = require_operator(request)
    (
        envelope_set,
        _target_set,
        _run,
        _activation,
    ) = await ensure_visible_operator_autopilot_target_envelope_set(db, envelope_set_id)
    approval_scope = await build_autopilot_dispatch_approval_scope(
        db,
        envelope_set=envelope_set,
    )
    approval_digest = build_autopilot_approval_digest(approval_scope)
    gate, created = await create_or_reuse_autopilot_target_envelope_review_gate(
        db, envelope_set=envelope_set
    )
    current_metadata = (
        dict(gate.metadata_json)
        if isinstance(gate.metadata_json, dict)
        else {}
    )
    existing_digest_metadata = current_metadata.get(
        AUTOPILOT_DISPATCH_APPROVAL_METADATA_KEY
    )
    expected_digest_metadata = approval_digest.gate_metadata[
        AUTOPILOT_DISPATCH_APPROVAL_METADATA_KEY
    ]
    if (
        not created
        and existing_digest_metadata is not None
        and existing_digest_metadata != expected_digest_metadata
    ):
        raise HTTPException(
            status_code=409,
            detail="The Autopilot plan changed after review was requested; create a fresh review",
        )
    gate.metadata_json = {
        **current_metadata,
        **approval_digest.gate_metadata,
    }
    await db.flush()
    if created:
        await record_autopilot_target_envelope_review_event(
            db,
            request,
            event_suffix="requested",
            actor_type="operator",
            actor_id=operator_email,
            gate=gate,
            envelope_set=envelope_set,
        )
    await db.commit()
    await db.refresh(envelope_set)
    return await serialize_autopilot_target_envelope_set(db, envelope_set)


@app.get(
    "/api/admin/autopilot-target-envelope-sets/{envelope_set_id}",
    response_model=AutopilotTargetEnvelopeSetOut,
)
async def get_admin_autopilot_target_envelope_set(
    envelope_set_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotTargetEnvelopeSetOut:
    require_operator(request)
    (
        envelope_set,
        _target_set,
        _run,
        _activation,
    ) = await ensure_visible_operator_autopilot_target_envelope_set(db, envelope_set_id)
    return await serialize_autopilot_target_envelope_set(db, envelope_set)


async def _record_autopilot_outreach_plan_buyer_event(
    db: AsyncSession,
    request: Request,
    *,
    buyer: Buyer,
    vehicle_request: VehicleRequest,
    gate: ApprovalGate | None,
    event_suffix: str,
    plan_status: str,
) -> None:
    payload = {
        "buyer_id": buyer.id,
        "vehicle_request_id": vehicle_request.id,
        "approval_gate_id": gate.id if gate is not None else None,
        "approval_gate_status": enum_value(gate.status)
        if gate is not None
        else None,
        "plan_status": plan_status,
        "raw_message_content_included": False,
        "raw_contact_value_included": False,
        "external_provider_called": False,
    }
    await record_audit_event(
        db,
        actor_type="buyer",
        actor_id=str(buyer.id),
        event_type=f"autopilot.outreach_plan_{event_suffix}",
        entity_type="approval_gate"
        if gate is not None
        else "vehicle_request",
        entity_id=str(gate.id if gate is not None else vehicle_request.id),
        payload=payload,
    )
    await record_product_event(
        db,
        event_name=f"autopilot_outreach_plan_{event_suffix}",
        actor_type="buyer",
        buyer_id=buyer.id,
        vehicle_request_id=vehicle_request.id,
        entity_type="approval_gate"
        if gate is not None
        else "vehicle_request",
        entity_id=gate.id if gate is not None else vehicle_request.id,
        source="buyer_workspace",
        route=request.url.path,
        properties=payload,
    )


@app.get(
    "/api/vehicle-requests/{request_id}/autopilot-outreach-plan",
    response_model=AutopilotOutreachPlanOut,
)
async def get_vehicle_request_autopilot_outreach_plan(
    request_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotOutreachPlanOut:
    buyer, vehicle_request = await ensure_buyer_request_access(
        db,
        request,
        request_id,
    )
    activation = await get_autopilot_activation_for_request(
        db,
        vehicle_request_id=vehicle_request.id,
    )
    context = None
    if activation is not None and activation.buyer_id == buyer.id:
        payment = await get_autopilot_activation_payment(
            db,
            activation_request_id=activation.id,
        )
        if (
            payment is not None
            and payment.status == "paid"
            and payment.paid_at is not None
            and payment.refunded_at is None
            and payment.credit_issued_at is None
        ):
            context = await ensure_paid_autopilot_outreach_plan(
                db,
                activation=activation,
                vehicle_request=vehicle_request,
                request=request,
            )
    response = await serialize_autopilot_outreach_plan(
        db,
        vehicle_request=vehicle_request,
        activation=activation,
        context=context,
    )
    await _record_autopilot_outreach_plan_buyer_event(
        db,
        request,
        buyer=buyer,
        vehicle_request=vehicle_request,
        gate=context[3] if context is not None else None,
        event_suffix="viewed",
        plan_status=response.plan_status,
    )
    await db.commit()
    return response


async def decide_vehicle_request_autopilot_outreach_plan(
    request_id: int,
    action: str,
    request: Request,
    db: AsyncSession,
) -> AutopilotOutreachPlanOut:
    buyer, vehicle_request = await ensure_buyer_request_access(
        db,
        request,
        request_id,
    )
    activation = await get_autopilot_activation_for_request(
        db,
        vehicle_request_id=vehicle_request.id,
    )
    if activation is None or activation.buyer_id != buyer.id:
        raise HTTPException(status_code=404, detail="Outreach plan not found")
    context = await ensure_paid_autopilot_outreach_plan(
        db,
        activation=activation,
        vehicle_request=vehicle_request,
        request=request,
    )
    run, _target_set, envelope_set, context_gate = context
    gate_result = await db.execute(
        select(ApprovalGate)
        .where(ApprovalGate.id == context_gate.id)
        .with_for_update()
    )
    gate = gate_result.scalar_one()

    if gate.status == GateStatus.PENDING:
        approval_scope = await build_autopilot_dispatch_approval_scope(
            db,
            envelope_set=envelope_set,
        )
        expected_digest = build_autopilot_approval_digest(approval_scope)
        gate_metadata = (
            dict(gate.metadata_json)
            if isinstance(gate.metadata_json, dict)
            else {}
        )
        if gate_metadata.get(AUTOPILOT_DISPATCH_APPROVAL_METADATA_KEY) != (
            expected_digest.gate_metadata[
                AUTOPILOT_DISPATCH_APPROVAL_METADATA_KEY
            ]
        ):
            raise HTTPException(
                status_code=409,
                detail=(
                    "approval_digest_invalid: approval_digest_mismatch; "
                    "the outreach plan changed after review"
                ),
            )
        now = utc_now()
        gate.status = (
            GateStatus.APPROVED
            if action == "approve"
            else GateStatus.REJECTED
        )
        gate.resolved_at = now
        gate.decided_at = now
        gate.decision_reason = f"autopilot_outreach_plan_{action}"
        if action == "approve":
            await db.flush()
            try:
                digest_values = autopilot_approval_digest_record_values(
                    approval_gate=gate,
                    scope=approval_scope,
                )
            except AutopilotApprovalDigestError as exc:
                raise HTTPException(
                    status_code=409,
                    detail=f"approval_digest_invalid: {exc}",
                ) from exc
            existing_digest = (
                await db.execute(
                    select(AutopilotApprovalDigest).where(
                        AutopilotApprovalDigest.approval_gate_id == gate.id
                    )
                )
            ).scalar_one_or_none()
            if existing_digest is None:
                db.add(AutopilotApprovalDigest(**digest_values))
        run.approval_gate_id = gate.id
        run.authorization_snapshot_json = {
            **dict(run.authorization_snapshot_json or {}),
            "status": action + "d",
            "authorization_status": action + "d",
            "approval_gate_id": gate.id,
            "approval_gate_status": enum_value(gate.status),
            "source": AUTOPILOT_OUTREACH_PLAN_VERSION,
        }
        activation.kickoff_plan_json = {
            **_activation_plan(activation),
            "outreach_plan": {
                "status": enum_value(gate.status),
                "outreach_run_id": run.id,
                "target_set_id": envelope_set.target_set_id,
                "envelope_set_id": envelope_set.id,
                "approval_gate_id": gate.id,
            },
        }
        activation.updated_at = now
        pilot = (await db.execute(select(PilotEngagement).where(PilotEngagement.activation_request_id == activation.id).with_for_update())).scalar_one_or_none()
        if pilot is not None and action == "approve":
            from services.pilot.lifecycle import bind_authorization, PilotBlocked
            pilot_envelopes = (await db.execute(select(AutopilotTargetEnvelope).where(AutopilotTargetEnvelope.envelope_set_id == envelope_set.id))).scalars().all()
            try:
                await bind_authorization(db, pilot, gate.id, [e.dealer_id for e in pilot_envelopes])
            except PilotBlocked as exc:
                raise HTTPException(409, str(exc)) from exc
        await _record_autopilot_outreach_plan_buyer_event(
            db,
            request,
            buyer=buyer,
            vehicle_request=vehicle_request,
            gate=gate,
            event_suffix="approved" if action == "approve" else "rejected",
            plan_status="approved" if action == "approve" else "rejected",
        )
        await db.commit()
    elif (
        action == "approve"
        and gate.status != GateStatus.APPROVED
    ) or (
        action == "reject"
        and gate.status != GateStatus.REJECTED
    ):
        raise HTTPException(
            status_code=409,
            detail="The outreach plan has already been decided",
        )

    dispatch_status: str | None = None
    dispatch_count = 0
    queued_for_dispatch = action == "approve"
    stub_dispatch_enabled = (
        os.getenv("OTDZEN_AUTOPILOT_STUB_DISPATCH_ENABLED", "")
        .strip()
        .lower()
        in {"1", "true", "yes", "on"}
    )
    requested_provider = requested_autopilot_execution_provider()
    dispatch_requested = bool(
        stub_dispatch_enabled
        if requested_provider in AUTOPILOT_STUB_PROVIDER_NAMES
        else True
    )
    if action == "approve" and dispatch_requested:
        resolved_transport = None
        dispatch_result = None
        try:
            resolved_transport = resolve_autopilot_execution_transport(
                requested_provider
            )
            dispatch_result = await execute_autopilot_run(
                db,
                outreach_run_id=run.id,
                transport=resolved_transport,
            )
            dispatch_status = dispatch_result.status
            dispatch_count = len(dispatch_result.dispatches)
            queued_for_dispatch = dispatch_result.status != "sent"
        except (
            AutopilotDispatchBlocked,
            LiveExecutionProviderBlocked,
        ) as exc:
            dispatch_status = f"blocked:{exc.reason_code}"
            queued_for_dispatch = True
        transport_name = (
            resolved_transport.provider
            if resolved_transport is not None
            else "blocked"
        )
        external_provider_called = bool(
            dispatch_result is not None
            and any(
                dispatch.redacted_receipt.get(
                    "external_provider_called"
                )
                is True
                for dispatch in dispatch_result.dispatches
                if not dispatch.replayed
            )
        )
        network_delivery = bool(
            resolved_transport is not None
            and resolved_transport.network_delivery
            and external_provider_called
        )
        dispatch_event_payload = {
            "buyer_id": buyer.id,
            "vehicle_request_id": vehicle_request.id,
            "activation_request_id": activation.id,
            "outreach_run_id": run.id,
            "approval_gate_id": gate.id,
            "status": dispatch_status,
            "dispatch_count": dispatch_count,
            "queued_for_dispatch": queued_for_dispatch,
            "requested_provider": requested_provider,
            "transport": transport_name,
            "network_delivery": network_delivery,
            "external_provider_called": external_provider_called,
            "raw_provider_receipt_included": False,
        }
        await record_audit_event(
            db,
            actor_type="system",
            actor_id="autopilot_plan_approval",
            event_type=(
                "autopilot.stub_dispatch_completed"
                if transport_name == "stub"
                else "autopilot.dispatch_completed"
            ),
            entity_type="autopilot_outreach_run",
            entity_id=str(run.id),
            payload=dispatch_event_payload,
        )
        await record_product_event(
            db,
            event_name=(
                "autopilot_outreach_sent"
                if dispatch_status == "sent"
                else "autopilot_outreach_dispatch_blocked"
            ),
            actor_type="system",
            buyer_id=buyer.id,
            vehicle_request_id=vehicle_request.id,
            entity_type="autopilot_outreach_run",
            entity_id=run.id,
            source="buyer_plan_approval",
            route=request.url.path,
            properties=dispatch_event_payload,
        )
        await db.commit()

    refreshed_context = (
        await db.get(AutopilotOutreachRun, run.id),
        await db.get(AutopilotDealerTargetSet, envelope_set.target_set_id),
        await db.get(AutopilotTargetEnvelopeSet, envelope_set.id),
        await db.get(ApprovalGate, gate.id),
    )
    if any(item is None for item in refreshed_context):
        raise HTTPException(status_code=409, detail="Outreach plan context changed")
    return await serialize_autopilot_outreach_plan(
        db,
        vehicle_request=vehicle_request,
        activation=activation,
        context=refreshed_context,  # type: ignore[arg-type]
        dispatch_status=dispatch_status,
        dispatch_count=dispatch_count,
        queued_for_dispatch=queued_for_dispatch,
    )


@app.post(
    "/api/vehicle-requests/{request_id}/autopilot-outreach-plan/approve",
    response_model=AutopilotOutreachPlanOut,
)
async def approve_vehicle_request_autopilot_outreach_plan(
    request_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotOutreachPlanOut:
    return await decide_vehicle_request_autopilot_outreach_plan(
        request_id,
        "approve",
        request,
        db,
    )


@app.post(
    "/api/vehicle-requests/{request_id}/autopilot-outreach-plan/reject",
    response_model=AutopilotOutreachPlanOut,
)
async def reject_vehicle_request_autopilot_outreach_plan(
    request_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotOutreachPlanOut:
    return await decide_vehicle_request_autopilot_outreach_plan(
        request_id,
        "reject",
        request,
        db,
    )


async def get_vehicle_request_autopilot_target_envelope_review(
    request_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotTargetEnvelopeReviewOut:
    _buyer, vehicle_request = await ensure_buyer_request_access(db, request, request_id)
    return await serialize_autopilot_target_envelope_review(
        db, vehicle_request=vehicle_request
    )


async def decide_autopilot_target_envelope_review(
    request_id: int,
    action: str,
    request: Request,
    db: AsyncSession,
) -> AutopilotTargetEnvelopeReviewOut:
    buyer, vehicle_request = await ensure_buyer_request_access(db, request, request_id)
    envelope_set = await latest_autopilot_target_envelope_set_for_request(
        db, vehicle_request_id=vehicle_request.id
    )
    if envelope_set is None:
        raise HTTPException(
            status_code=404, detail="Autopilot target envelope set not found"
        )
    locked_envelope_set_result = await db.execute(
        select(AutopilotTargetEnvelopeSet)
        .where(AutopilotTargetEnvelopeSet.id == envelope_set.id)
        .with_for_update()
    )
    envelope_set = locked_envelope_set_result.scalar_one()
    gate = await autopilot_target_envelope_review_gate(db, envelope_set=envelope_set)
    if gate is None or gate.status != GateStatus.PENDING:
        raise HTTPException(
            status_code=404, detail="Pending target envelope review not found"
        )
    locked_gate_result = await db.execute(
        select(ApprovalGate)
        .where(ApprovalGate.id == gate.id)
        .with_for_update()
    )
    gate = locked_gate_result.scalar_one()
    if gate.buyer_id != buyer.id:
        raise HTTPException(
            status_code=404, detail="Pending target envelope review not found"
        )
    if action == "approve":
        approval_scope = await build_autopilot_dispatch_approval_scope(
            db,
            envelope_set=envelope_set,
        )
        expected_digest = build_autopilot_approval_digest(approval_scope)
        gate_metadata = (
            dict(gate.metadata_json)
            if isinstance(gate.metadata_json, dict)
            else {}
        )
        if gate_metadata.get(AUTOPILOT_DISPATCH_APPROVAL_METADATA_KEY) != (
            expected_digest.gate_metadata[
                AUTOPILOT_DISPATCH_APPROVAL_METADATA_KEY
            ]
        ):
            raise HTTPException(
                status_code=409,
                detail="The Autopilot plan changed after buyer review was requested",
            )

    gate.status = GateStatus.APPROVED if action == "approve" else GateStatus.REJECTED
    gate.resolved_at = utc_now()
    gate.decided_at = gate.resolved_at
    gate.decision_reason = action
    if action == "approve":
        await db.flush()
        try:
            digest_values = autopilot_approval_digest_record_values(
                approval_gate=gate,
                scope=approval_scope,
            )
        except AutopilotApprovalDigestError as exc:
            raise HTTPException(
                status_code=409,
                detail=f"Autopilot approval digest validation failed: {exc}",
            ) from exc
        existing_digest = (
            await db.execute(
                select(AutopilotApprovalDigest).where(
                    AutopilotApprovalDigest.approval_gate_id == gate.id
                )
            )
        ).scalar_one_or_none()
        if existing_digest is not None:
            raise HTTPException(
                status_code=409,
                detail="An immutable Autopilot approval digest already exists",
            )
        db.add(AutopilotApprovalDigest(**digest_values))
    event_suffix = "approved" if gate.status == GateStatus.APPROVED else "rejected"
    await record_autopilot_target_envelope_review_event(
        db,
        request,
        event_suffix=event_suffix,
        actor_type="buyer",
        actor_id=str(buyer.id),
        gate=gate,
        envelope_set=envelope_set,
    )
    await db.commit()
    await db.refresh(gate)
    return await serialize_autopilot_target_envelope_review(
        db,
        vehicle_request=vehicle_request,
        envelope_set=envelope_set,
        gate=gate,
    )


async def approve_vehicle_request_autopilot_target_envelope_review(
    request_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotTargetEnvelopeReviewOut:
    return await decide_autopilot_target_envelope_review(
        request_id, "approve", request, db
    )


async def reject_vehicle_request_autopilot_target_envelope_review(
    request_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotTargetEnvelopeReviewOut:
    return await decide_autopilot_target_envelope_review(
        request_id, "reject", request, db
    )


async def get_vehicle_request_autopilot_target_set_review(
    request_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotDealerTargetSetReviewOut:
    _buyer, vehicle_request = await ensure_buyer_request_access(db, request, request_id)
    return await serialize_autopilot_target_set_review(
        db, vehicle_request=vehicle_request
    )


async def decide_autopilot_target_set_review(
    request_id: int,
    action: str,
    request: Request,
    db: AsyncSession,
) -> AutopilotDealerTargetSetReviewOut:
    buyer, vehicle_request = await ensure_buyer_request_access(db, request, request_id)
    target_set = await latest_autopilot_dealer_target_set_for_request(
        db, vehicle_request_id=vehicle_request.id
    )
    if target_set is None:
        raise HTTPException(
            status_code=404, detail="Autopilot dealer target set not found"
        )
    gate = await autopilot_target_set_review_gate(db, target_set=target_set)
    if gate is None or gate.status != GateStatus.PENDING:
        raise HTTPException(
            status_code=404, detail="Pending dealer target set review not found"
        )
    if gate.buyer_id != buyer.id:
        raise HTTPException(
            status_code=404, detail="Pending dealer target set review not found"
        )

    gate.status = GateStatus.APPROVED if action == "approve" else GateStatus.REJECTED
    gate.resolved_at = utc_now()
    gate.decided_at = gate.resolved_at
    gate.decision_reason = action
    event_suffix = "approved" if gate.status == GateStatus.APPROVED else "rejected"
    await record_autopilot_target_set_review_event(
        db,
        request,
        event_suffix=event_suffix,
        actor_type="buyer",
        actor_id=str(buyer.id),
        gate=gate,
        target_set=target_set,
    )
    await db.commit()
    await db.refresh(gate)
    return await serialize_autopilot_target_set_review(
        db,
        vehicle_request=vehicle_request,
        target_set=target_set,
        gate=gate,
    )


async def approve_vehicle_request_autopilot_target_set_review(
    request_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotDealerTargetSetReviewOut:
    return await decide_autopilot_target_set_review(request_id, "approve", request, db)


async def reject_vehicle_request_autopilot_target_set_review(
    request_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotDealerTargetSetReviewOut:
    return await decide_autopilot_target_set_review(request_id, "reject", request, db)


@app.post(
    "/api/admin/autopilot-outreach-runs/{run_id}/cancel",
    response_model=AutopilotOutreachRunLifecycleOut,
)
async def cancel_admin_autopilot_outreach_run(
    run_id: int,
    payload: AutopilotOutreachRunCancelRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotOutreachRunLifecycleOut:
    operator_email, _, _ = require_operator(request)
    before_counts = await autopilot_side_effect_counts(db)
    run, activation = await ensure_visible_operator_autopilot_outreach_run(db, run_id)
    if run.status not in AUTOPILOT_OUTREACH_RUN_MUTABLE_STATUSES:
        raise HTTPException(
            status_code=400,
            detail="Only staged, blocked, or active outreach runs can be cancelled",
        )

    run.status = "cancelled"
    run.negotiation_status = "cancelled"
    run.negotiation_completed_at = utc_now()
    run.next_action_at = None
    run.cancelled_at = utc_now()
    run.cancel_reason = payload.cancel_reason.strip()
    await db.flush()
    after_counts = await autopilot_side_effect_counts(db)
    side_effect_counts = autopilot_side_effect_delta(before_counts, after_counts)
    blocked_reasons = (
        []
        if side_effect_counts.get("all_zero")
        else ["Lifecycle action changed outbound/channel side-effect counts."]
    )
    run.forbidden_side_effects_confirmed = bool(side_effect_counts.get("all_zero"))
    run.side_effect_counts_json = side_effect_counts
    result = {
        "status": "cancelled",
        "blocked_reasons": blocked_reasons,
        "side_effect_counts": side_effect_counts,
        "outreach_triggered": False,
        "outbound_records_created": not bool(side_effect_counts.get("all_zero")),
    }
    update_outreach_run_lifecycle_snapshot(
        run,
        action="cancel",
        result=result,
        blocked_reasons=blocked_reasons,
        side_effect_counts=side_effect_counts,
    )
    refresh_activation_outreach_run_snapshot(activation, run)
    await persist_autopilot_outreach_run_event(
        db,
        request,
        actor_id=operator_email,
        activation=activation,
        run=run,
        event_suffix="cancelled",
        status=run.status,
        blocked_reasons=blocked_reasons,
        side_effect_counts=side_effect_counts,
    )
    await db.commit()
    await db.refresh(run)
    await db.refresh(activation)
    return AutopilotOutreachRunLifecycleOut(
        activation=await serialize_autopilot_activation(db, activation),
        run=serialize_autopilot_outreach_run(run),
        result=result,
    )


@app.post(
    "/api/admin/autopilot-outreach-runs/{run_id}/expire",
    response_model=AutopilotOutreachRunLifecycleOut,
)
async def expire_admin_autopilot_outreach_run(
    run_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotOutreachRunLifecycleOut:
    operator_email, _, _ = require_operator(request)
    before_counts = await autopilot_side_effect_counts(db)
    run, activation = await ensure_visible_operator_autopilot_outreach_run(db, run_id)
    if run.status not in AUTOPILOT_OUTREACH_RUN_MUTABLE_STATUSES:
        raise HTTPException(
            status_code=400,
            detail="Only staged, blocked, or active outreach runs can be expired",
        )

    run.status = "expired"
    run.negotiation_status = "cancelled"
    run.negotiation_completed_at = utc_now()
    run.next_action_at = None
    run.expires_at = run.expires_at or utc_now()
    await db.flush()
    after_counts = await autopilot_side_effect_counts(db)
    side_effect_counts = autopilot_side_effect_delta(before_counts, after_counts)
    blocked_reasons = (
        []
        if side_effect_counts.get("all_zero")
        else ["Lifecycle action changed outbound/channel side-effect counts."]
    )
    run.forbidden_side_effects_confirmed = bool(side_effect_counts.get("all_zero"))
    run.side_effect_counts_json = side_effect_counts
    result = {
        "status": "expired",
        "blocked_reasons": blocked_reasons,
        "side_effect_counts": side_effect_counts,
        "outreach_triggered": False,
        "outbound_records_created": not bool(side_effect_counts.get("all_zero")),
    }
    update_outreach_run_lifecycle_snapshot(
        run,
        action="expire",
        result=result,
        blocked_reasons=blocked_reasons,
        side_effect_counts=side_effect_counts,
    )
    refresh_activation_outreach_run_snapshot(activation, run)
    await persist_autopilot_outreach_run_event(
        db,
        request,
        actor_id=operator_email,
        activation=activation,
        run=run,
        event_suffix="expired",
        status=run.status,
        blocked_reasons=blocked_reasons,
        side_effect_counts=side_effect_counts,
    )
    await db.commit()
    await db.refresh(run)
    await db.refresh(activation)
    return AutopilotOutreachRunLifecycleOut(
        activation=await serialize_autopilot_activation(db, activation),
        run=serialize_autopilot_outreach_run(run),
        result=result,
    )


@app.post(
    "/api/admin/autopilot-outreach-runs/{run_id}/revalidate",
    response_model=AutopilotOutreachRunLifecycleOut,
)
async def revalidate_admin_autopilot_outreach_run(
    run_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutopilotOutreachRunLifecycleOut:
    operator_email, _, _ = require_operator(request)
    before_counts = await autopilot_side_effect_counts(db)
    run, activation = await ensure_visible_operator_autopilot_outreach_run(db, run_id)
    if run.status != "staged":
        raise HTTPException(
            status_code=400, detail="Only staged outreach runs can be revalidated"
        )
    vehicle_request = await db.get(VehicleRequest, run.vehicle_request_id)
    if vehicle_request is None:
        raise HTTPException(status_code=404, detail="Request not found")
    buyer = await db.get(Buyer, run.buyer_id)
    if buyer is None:
        raise HTTPException(status_code=404, detail="Buyer not found")

    plan = _activation_plan(activation)
    packet = _kickoff_draft_packet(activation)
    gate = await autopilot_authorization_gate(db, activation=activation)
    authorization_status = autopilot_authorization_status_for_gate(activation, gate)
    authorization_snapshot = (
        plan.get("autopilot_authorization")
        if isinstance(plan.get("autopilot_authorization"), dict)
        else {}
    )
    dealer_set_summary = await build_autopilot_dealer_set_summary(
        db, vehicle_request=vehicle_request
    )
    readiness = await build_autopilot_readiness_response(
        db, buyer=buyer, vehicle_request=vehicle_request
    )
    readiness_snapshot = readiness.model_dump(mode="json")
    health = await build_automation_health(
        db, vehicle_request=vehicle_request, config=automation_runtime_config()
    )
    channel_health_snapshot = health.model_dump(mode="json")
    quote_context = await quote_context_summary(
        db, vehicle_request_id=vehicle_request.id
    )
    launch_eligibility = await evaluate_launch_eligibility_for_request(
        db,
        vehicle_request=vehicle_request,
        buyer=buyer,
    )
    launch_eligibility_payload = launch_eligibility.to_payload()

    policy_payload: dict[str, Any] = {
        "allowed": False,
        "reason": "Kickoff draft is missing.",
        "severity": "block",
        "reasons": ["kickoff_draft_missing"],
    }
    if packet is not None:
        try:
            policy_decision = await policy_service.evaluate_outbound_message(
                subject=str(packet.get("subject") or ""),
                body=str(packet.get("body_text") or ""),
                channel="email",
                quote_data_available=bool(quote_context["quote_data_available"]),
                verified_quote_available=bool(
                    quote_context["verified_quote_available"]
                ),
            )
            policy_payload = policy_decision_payload(policy_decision)
        except Exception as exc:
            policy_payload = {
                "allowed": False,
                "reason": "Policy service error while revalidating staged outreach run",
                "severity": "block",
                "reasons": ["policy_service_error"],
                "audit_payload": {"error_type": exc.__class__.__name__},
            }
        policy_payload = with_autopilot_policy_check_metadata(
            policy_payload,
            packet=packet,
            checked_at=utc_now().isoformat(),
        )

    pending_gate_result = await db.execute(
        select(ApprovalGate)
        .where(
            ApprovalGate.buyer_id == activation.buyer_id,
            ApprovalGate.vehicle_request_id == activation.vehicle_request_id,
            ApprovalGate.status == GateStatus.PENDING,
        )
        .order_by(ApprovalGate.created_at.desc(), ApprovalGate.id.desc())
    )
    pending_blocking_gates = [
        pending_gate
        for pending_gate in pending_gate_result.scalars().all()
        if gate is None or pending_gate.id != gate.id
    ]
    newer_pending_blocking_gates = [
        pending_gate
        for pending_gate in pending_blocking_gates
        if gate is None
        or gate.created_at is None
        or pending_gate.created_at is None
        or pending_gate.created_at >= gate.created_at
    ]
    recommended_first_channel = (
        str(run.recommended_first_channel or "").strip()
        or (
            str(packet.get("recommended_first_channel") or "").strip()
            if packet is not None
            else ""
        )
        or str(plan.get("recommended_first_channel") or "").strip()
    ) or None
    stored_snapshot = (
        run.kickoff_draft_snapshot_json
        if isinstance(run.kickoff_draft_snapshot_json, dict)
        else {}
    )
    checks = {
        "run_status_staged": run.status == "staged",
        "stored_kickoff_snapshot_present": bool(stored_snapshot),
        "kickoff_draft_still_prepared": bool(
            packet and packet.get("draft_status") == "prepared"
        ),
        "buyer_authorization_approved": autopilot_outreach_authorization_satisfied(
            authorization_status
        ),
        "autopilot_readiness_ready": bool(readiness.ready),
        "policy_allows_stored_draft": autopilot_policy_allows_with_authorization(
            policy_payload,
            authorization_status=authorization_status,
        ),
        "dealer_or_sourcing_context_available": bool(
            dealer_set_summary.get("dealer_context_present")
        ),
        "recommended_first_channel_present": bool(recommended_first_channel),
        "channel_health_available": bool(
            channel_health_snapshot.get("channel_count", 0)
        ),
        "launch_eligibility_allowed": bool(launch_eligibility.allowed),
        "no_pending_blocking_approval_gates_except_authorization": len(
            pending_blocking_gates
        )
        == 0,
        "no_newer_blocking_approval_gates": len(newer_pending_blocking_gates) == 0,
    }
    blocked_reasons: list[str] = []
    warnings: list[str] = []
    if not checks["stored_kickoff_snapshot_present"]:
        blocked_reasons.append("Stored kickoff snapshot is missing.")
    if not checks["kickoff_draft_still_prepared"]:
        blocked_reasons.append("Kickoff draft is no longer prepared.")
    if not checks["buyer_authorization_approved"]:
        blocked_reasons.append("Autopilot outreach authorization is not satisfied.")
    if not checks["autopilot_readiness_ready"]:
        blocked_reasons.extend(
            readiness.blocking_reasons or ["Autopilot readiness no longer passes."]
        )
        warnings.extend(readiness.warnings or [])
    if not checks["policy_allows_stored_draft"]:
        blocked_reasons.append(
            str(
                policy_payload.get("reason")
                or "Policy blocked the stored kickoff draft."
            )
        )
    if not checks["dealer_or_sourcing_context_available"]:
        blocked_reasons.append(
            "No non-internal dealer or sourcing context is available."
        )
    if not checks["recommended_first_channel_present"]:
        blocked_reasons.append("Recommended first channel is missing.")
    if not checks["channel_health_available"]:
        blocked_reasons.append("Channel health snapshot is unavailable.")
    if not checks["launch_eligibility_allowed"]:
        blocked_reasons.append(launch_eligibility.operator_message)
    if pending_blocking_gates:
        blocked_reasons.append(
            "Pending approval gates remain before outreach can be considered."
        )
    if newer_pending_blocking_gates:
        blocked_reasons.append(
            "A newer pending approval gate exists after the Autopilot authorization."
        )

    after_counts = await autopilot_side_effect_counts(db)
    side_effect_counts = autopilot_side_effect_delta(before_counts, after_counts)
    forbidden_side_effects_confirmed = bool(side_effect_counts.get("all_zero"))
    checks["forbidden_side_effects_zero"] = forbidden_side_effects_confirmed
    if not forbidden_side_effects_confirmed:
        blocked_reasons.append(
            "Revalidation changed outbound/channel side-effect counts."
        )

    result_status = "blocked" if blocked_reasons else "passed"
    if result_status == "blocked":
        run.status = "blocked"
    run.recommended_first_channel = recommended_first_channel
    run.authorization_snapshot_json = {
        **authorization_snapshot,
        "authorization_status": authorization_status,
        "approval_gate_id": gate.id if gate is not None else None,
        "approval_gate_status": enum_value(gate.status) if gate is not None else None,
        "outreach_triggered": False,
    }
    run.policy_decision_json = policy_payload
    run.forbidden_side_effects_confirmed = forbidden_side_effects_confirmed
    run.side_effect_counts_json = side_effect_counts
    result = {
        "status": result_status,
        "checks": checks,
        "blocked_reasons": blocked_reasons,
        "warnings": warnings,
        "policy_decision": {
            "allowed": bool(policy_payload.get("allowed")),
            "severity": policy_payload.get("severity"),
            "reason": policy_payload.get("reason"),
            "requires_buyer_approval": bool(
                policy_payload.get("requires_buyer_approval")
            ),
            "gate_type": policy_payload.get("gate_type"),
        },
        "channel_health": {
            "channel_count": channel_health_snapshot.get("channel_count"),
            "total_stuck_count": channel_health_snapshot.get("total_stuck_count"),
            "total_policy_blocked_count": channel_health_snapshot.get(
                "total_policy_blocked_count"
            ),
        },
        "launch_eligibility": launch_eligibility_payload,
        "side_effect_counts": side_effect_counts,
        "outreach_triggered": False,
        "outbound_records_created": not forbidden_side_effects_confirmed,
    }
    update_outreach_run_lifecycle_snapshot(
        run,
        action="revalidate",
        result=result,
        blocked_reasons=blocked_reasons,
        side_effect_counts=side_effect_counts,
        checks=checks,
    )
    refresh_activation_outreach_run_snapshot(activation, run)
    event_suffix = (
        "revalidated" if result_status == "passed" else "revalidation_blocked"
    )
    await record_launch_eligibility_events(
        db,
        request,
        actor_id=operator_email,
        buyer_id=activation.buyer_id,
        vehicle_request_id=activation.vehicle_request_id,
        entity_type="autopilot_outreach_run",
        entity_id=run.id,
        decision=launch_eligibility,
    )
    await persist_autopilot_outreach_run_event(
        db,
        request,
        actor_id=operator_email,
        activation=activation,
        run=run,
        event_suffix=event_suffix,
        status=run.status,
        blocked_reasons=blocked_reasons,
        side_effect_counts=side_effect_counts,
    )
    await db.commit()
    await db.refresh(run)
    await db.refresh(activation)
    return AutopilotOutreachRunLifecycleOut(
        activation=await serialize_autopilot_activation(db, activation),
        run=serialize_autopilot_outreach_run(run),
        result=result,
    )


async def record_recovery_action_audit(
    db: AsyncSession,
    request: Request,
    action: AutomationRecoveryAction,
    *,
    event_type: str,
    payload: dict[str, Any] | None = None,
) -> None:
    event = await record_request_audit_event(
        db,
        request,
        event_type=event_type,
        entity_type="automation_recovery_action",
        entity_id=str(action.id),
        payload={
            "action_type": action.action_type,
            "channel": action.channel,
            "status": action.status,
            "vehicle_request_id": action.vehicle_request_id,
            "conversation_id": action.conversation_id,
            "dealer_id": action.dealer_id,
            "message_id": action.message_id,
            "idempotency_key": action.idempotency_key,
            **(payload or {}),
        },
    )
    action.audit_event_id = event.id


async def load_recovery_context(
    db: AsyncSession,
    *,
    vehicle_request_id: int | None,
    conversation_id: int | None,
    dealer_id: int | None,
) -> tuple[VehicleRequest | None, Conversation | None, Dealer | None]:
    conversation = (
        await db.get(Conversation, conversation_id)
        if conversation_id is not None
        else None
    )
    if conversation is not None:
        vehicle_request_id = vehicle_request_id or conversation.vehicle_request_id
        dealer_id = dealer_id or conversation.dealer_id
    vehicle_request = (
        await db.get(VehicleRequest, vehicle_request_id)
        if vehicle_request_id is not None
        else None
    )
    dealer = await db.get(Dealer, dealer_id) if dealer_id is not None else None
    return vehicle_request, conversation, dealer


async def latest_recoverable_outbound_message(
    db: AsyncSession,
    *,
    conversation_id: int,
) -> Message | None:
    result = await db.execute(
        select(Message)
        .where(
            Message.conversation_id == conversation_id,
            Message.direction == MessageDirection.OUTBOUND,
            Message.sent_at.is_(None),
            Message.delivery_status.in_(
                ["draft", "queued", "send_failed", "failed", "retrying"]
            ),
        )
        .order_by(Message.created_at.desc(), Message.id.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def block_recovery_action(
    db: AsyncSession,
    request: Request,
    action: AutomationRecoveryAction,
    *,
    reason: str,
    policy_decision: dict[str, Any] | None = None,
) -> AutomationRecoveryActionOut:
    action.status = "blocked"
    action.result_json = {"blocked_reason": reason}
    if policy_decision is not None:
        action.policy_decision_json = policy_decision
    action.updated_at = utc_now()
    await record_recovery_action_audit(
        db,
        request,
        action,
        event_type="automation_recovery.blocked",
        payload={"blocked_reason": reason, "policy_decision": policy_decision or {}},
    )
    await db.commit()
    await db.refresh(action)
    return serialize_recovery_action(action)


@app.post(
    "/api/admin/automation-health/recovery-plan",
    response_model=AutomationRecoveryActionOut,
)
async def plan_automation_recovery(
    req: AutomationRecoveryPlanRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutomationRecoveryActionOut:
    operator_email, _, _ = require_operator(request)
    plan = build_recovery_plan(req.action_type, channel=req.channel, reason=req.reason)
    plan_json = recovery_plan_payload(plan, req.metadata)
    action, created = await create_or_get_recovery_action(
        db,
        idempotency_key=req.idempotency_key,
        action_type=plan.action_type,
        channel=plan.channel,
        status=plan.status,
        operator_email=operator_email,
        dry_run=True,
        reason=plan.reason,
        plan_json=plan_json,
        vehicle_request_id=req.vehicle_request_id,
        conversation_id=req.conversation_id,
        dealer_id=req.dealer_id,
        message_id=req.message_id,
    )
    if created:
        await record_product_event(
            db,
            event_name="automation_recovery_action_created",
            actor_type="operator",
            vehicle_request_id=action.vehicle_request_id,
            entity_type="automation_recovery_action",
            entity_id=action.id,
            source="operator_automation",
            route=request.url.path,
            properties={
                "action_type": action.action_type,
                "channel": action.channel,
                "status": action.status,
                "dry_run": True,
                "conversation_id": action.conversation_id,
                "dealer_id": action.dealer_id,
                "message_id": action.message_id,
                "idempotency_key_present": bool(action.idempotency_key),
            },
        )
        await record_recovery_action_audit(
            db,
            request,
            action,
            event_type="automation_recovery.plan_created",
            payload={"dry_run": True, "plan": plan_json},
        )
        await db.commit()
        await db.refresh(action)
    return serialize_recovery_action(action)


@app.get(
    "/api/admin/automation-health/recovery-actions",
    response_model=list[AutomationRecoveryActionOut],
)
async def list_automation_recovery_actions(
    request: Request,
    vehicle_request_id: int | None = Query(default=None),
    status: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
) -> list[AutomationRecoveryActionOut]:
    require_operator(request)
    query = (
        select(AutomationRecoveryAction)
        .order_by(
            AutomationRecoveryAction.created_at.desc(),
            AutomationRecoveryAction.id.desc(),
        )
        .limit(limit)
    )
    if vehicle_request_id is not None:
        query = query.where(
            AutomationRecoveryAction.vehicle_request_id == vehicle_request_id
        )
    if status:
        query = query.where(AutomationRecoveryAction.status == status.strip().lower())
    result = await db.execute(query)
    return [serialize_recovery_action(action) for action in result.scalars().all()]


@app.post(
    "/api/admin/automation-health/recovery-actions",
    response_model=AutomationRecoveryActionOut,
)
async def execute_automation_recovery_action(
    req: AutomationRecoveryExecuteRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> AutomationRecoveryActionOut:
    operator_email, _, _ = require_operator(request)
    plan = build_recovery_plan(req.action_type, channel=req.channel, reason=req.reason)
    plan_json = recovery_plan_payload(plan, req.metadata)
    action, created = await create_or_get_recovery_action(
        db,
        idempotency_key=req.idempotency_key,
        action_type=plan.action_type,
        channel=plan.channel,
        status=plan.status,
        operator_email=operator_email,
        dry_run=False,
        reason=plan.reason,
        plan_json=plan_json,
        vehicle_request_id=req.vehicle_request_id,
        conversation_id=req.conversation_id,
        dealer_id=req.dealer_id,
        message_id=req.message_id,
    )
    if created:
        await record_product_event(
            db,
            event_name="automation_recovery_action_created",
            actor_type="operator",
            vehicle_request_id=action.vehicle_request_id,
            entity_type="automation_recovery_action",
            entity_id=action.id,
            source="operator_automation",
            route=request.url.path,
            properties={
                "action_type": action.action_type,
                "channel": action.channel,
                "status": action.status,
                "dry_run": False,
                "conversation_id": action.conversation_id,
                "dealer_id": action.dealer_id,
                "message_id": action.message_id,
                "idempotency_key_present": bool(action.idempotency_key),
            },
        )
    if not created and action.status in {"executed", "blocked", "failed"}:
        return serialize_recovery_action(action)

    action.dry_run = False
    action.plan_json = action.plan_json or plan_json
    action.updated_at = utc_now()

    if not plan.executable:
        return await block_recovery_action(
            db,
            request,
            action,
            reason=plan.reason,
        )

    vehicle_request, conversation, dealer = await load_recovery_context(
        db,
        vehicle_request_id=req.vehicle_request_id or action.vehicle_request_id,
        conversation_id=req.conversation_id or action.conversation_id,
        dealer_id=req.dealer_id or action.dealer_id,
    )

    if plan.action_type == "refresh_route_strategy":
        if conversation is None or dealer is None:
            return await block_recovery_action(
                db,
                request,
                action,
                reason="refresh_route_strategy requires a conversation and dealer",
            )
        try:
            strategy, contact_point = await select_route_strategy(
                db, conversation=conversation, dealer=dealer
            )
        except ValueError as exc:
            return await block_recovery_action(db, request, action, reason=str(exc))
        action.vehicle_request_id = conversation.vehicle_request_id
        action.conversation_id = conversation.id
        action.dealer_id = dealer.id
        action.status = "executed"
        action.executed_at = utc_now()
        action.result_json = {
            "strategy": serialize_route_strategy(strategy),
            "contact_point": serialize_dealer_contact_point(contact_point),
        }
        await record_recovery_action_audit(
            db,
            request,
            action,
            event_type="automation_recovery.executed",
            payload={"result": action.result_json},
        )
        await db.commit()
        await db.refresh(action)
        return serialize_recovery_action(action)

    if plan.action_type == "prepare_email_retry_draft":
        if conversation is None and req.message_id is not None:
            message_for_context = await db.get(Message, req.message_id)
            conversation = (
                await db.get(Conversation, message_for_context.conversation_id)
                if message_for_context
                else None
            )
        if conversation is None:
            return await block_recovery_action(
                db,
                request,
                action,
                reason="prepare_email_retry_draft requires a conversation or message",
            )
        dealer = dealer or await db.get(Dealer, conversation.dealer_id)
        message = (
            await db.get(Message, req.message_id or action.message_id)
            if (req.message_id or action.message_id) is not None
            else None
        )
        if message is None:
            message = await latest_recoverable_outbound_message(
                db, conversation_id=conversation.id
            )
        if message is None:
            return await block_recovery_action(
                db,
                request,
                action,
                reason="No recoverable draft or failed outbound message was found",
            )
        if message.direction != MessageDirection.OUTBOUND:
            return await block_recovery_action(
                db, request, action, reason="Only outbound messages can be recovered"
            )
        if not (message.body_text or "").strip():
            return await block_recovery_action(
                db,
                request,
                action,
                reason="Recovery blocked because the outbound message body is empty",
            )
        pending_gate_result = await db.execute(
            select(ApprovalGate)
            .where(
                ApprovalGate.message_id == message.id,
                ApprovalGate.status == GateStatus.PENDING,
            )
            .limit(1)
        )
        pending_gate = pending_gate_result.scalar_one_or_none()
        if pending_gate is not None or message.requires_buyer_approval:
            return await block_recovery_action(
                db,
                request,
                action,
                reason="Buyer approval is pending; recovery cannot bypass the approval gate",
            )
        action.vehicle_request_id = conversation.vehicle_request_id
        action.conversation_id = conversation.id
        action.dealer_id = dealer.id if dealer is not None else conversation.dealer_id
        action.message_id = message.id
        await record_recovery_action_audit(
            db,
            request,
            action,
            event_type="automation_recovery.policy_check_started",
            payload={"message_id": message.id},
        )
        policy_result = await prepare_outbound_message_via_policy(
            db,
            request,
            message=message,
            conversation=conversation,
            dealer=dealer,
        )
        action.policy_decision_json = policy_result.get("policy_decision") or {}
        action.result_json = {
            "policy_status": policy_result.get("status"),
            "message_id": message.id,
            "delivery_status": message.delivery_status,
        }
        action.status = (
            "blocked" if policy_result.get("status") == "blocked" else "executed"
        )
        action.executed_at = utc_now()
        action.updated_at = utc_now()
        await record_recovery_action_audit(
            db,
            request,
            action,
            event_type="automation_recovery.executed"
            if action.status == "executed"
            else "automation_recovery.blocked",
            payload={
                "result": action.result_json,
                "policy_decision": action.policy_decision_json,
            },
        )
        await db.commit()
        await db.refresh(action)
        return serialize_recovery_action(action)

    if plan.action_type in {
        "policy_blocked_no_action",
        "wait_for_dealer",
        "operator_review",
    }:
        action.vehicle_request_id = (
            vehicle_request.id
            if vehicle_request is not None
            else action.vehicle_request_id
        )
        action.conversation_id = (
            conversation.id if conversation is not None else action.conversation_id
        )
        action.dealer_id = dealer.id if dealer is not None else action.dealer_id
        action.status = "executed"
        action.executed_at = utc_now()
        action.result_json = {"operator_record_only": True, "reason": plan.reason}
        await record_recovery_action_audit(
            db,
            request,
            action,
            event_type="automation_recovery.executed",
            payload={"result": action.result_json},
        )
        await db.commit()
        await db.refresh(action)
        return serialize_recovery_action(action)

    return await block_recovery_action(
        db, request, action, reason=f"No safe execution path for {plan.action_type}"
    )


@app.get("/api/admin/messaging/health")
async def get_messaging_health(
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    require_admin_operator(request)
    last_inbound_result = await db.execute(
        select(Message.received_at)
        .where(Message.direction == MessageDirection.INBOUND)
        .order_by(Message.received_at.desc(), Message.id.desc())
        .limit(1)
    )
    last_delivery_result = await db.execute(
        select(EmailDeliveryEvent.occurred_at)
        .order_by(EmailDeliveryEvent.occurred_at.desc(), EmailDeliveryEvent.id.desc())
        .limit(1)
    )
    last_imap_poll_result = await db.execute(
        select(AuditEvent.created_at)
        .where(
            AuditEvent.entity_type == "messaging",
            AuditEvent.entity_id == "imap",
            AuditEvent.event_type == "messaging.imap_poll",
        )
        .order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc())
        .limit(1)
    )
    pending_parse_result = await db.execute(
        select(func.count(Message.id)).where(
            Message.direction == MessageDirection.INBOUND,
            Message.parse_status.in_(["queued", "needs_clarification"]),
        )
    )
    unsent_outbound_result = await db.execute(
        select(func.count(Message.id)).where(
            Message.direction == MessageDirection.OUTBOUND,
            Message.sent_at.is_(None),
        )
    )
    return {
        "provider": email_adapter.provider,
        "outbound_configured": email_adapter.is_configured(),
        "twilio_outbound_configured": twilio_outbound_configured(),
        "twilio_signature_validation": twilio_validate_signature(),
        "twilio_webhook_base_url": twilio_webhook_base_url() or None,
        "twilio_phone_number": twilio_phone_number() or None,
        "twilio_phone_number_sid": twilio_phone_number_sid() or None,
        "twilio_messaging_service_sid_configured": bool(twilio_messaging_service_sid()),
        "twilio_voice_enabled": twilio_voice_enabled(),
        "twilio_voice_number": twilio_voice_number() or None,
        "twilio_voice_outbound_configured": twilio_voice_outbound_configured(),
        "twilio_conversation_relay_enabled": conversation_relay_enabled(),
        "sendgrid_parse_enabled": email_adapter.parse_enabled,
        "sendgrid_event_signing_key_configured": bool(
            email_adapter.event_webhook_public_key
        ),
        "sendgrid_parse_signing_key_configured": bool(
            email_adapter.parse_webhook_public_key
        ),
        "sendgrid_parse_hostname_configured": bool(email_adapter.parse_hostname),
        "sendgrid_event_allow_unsigned": email_adapter.event_allow_unsigned,
        "sendgrid_parse_allow_unsigned": email_adapter.parse_allow_unsigned,
        "imap_ingest_enabled": email_adapter.imap_enabled,
        "openai_configured": llm_parser_has_api_key(),
        "llm_parser_requested": llm_parser_requested(),
        "llm_parser_enabled": llm_parser_enabled(),
        "llm_parser_model": llm_parser_model() if llm_parser_enabled() else None,
        "reply_mode": "sendgrid_parse"
        if email_adapter.parse_enabled
        else "mailbox_reply_to",
        "imap_poll_seconds": email_adapter.imap_poll_seconds
        if email_adapter.imap_enabled
        else None,
        "last_inbound_received_at": last_inbound_result.scalar_one_or_none(),
        "last_delivery_event_at": last_delivery_result.scalar_one_or_none(),
        "last_imap_sync_at": last_imap_poll_result.scalar_one_or_none(),
        "pending_inbound_count": int(pending_parse_result.scalar_one() or 0),
        "unsent_outbound_count": int(unsent_outbound_result.scalar_one() or 0),
    }


@app.post("/api/admin/messaging/reprocess-inbound/{message_id}")
async def reprocess_inbound_message(
    message_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    require_admin_operator(request)
    message = await db.get(Message, message_id)
    if message is None:
        raise HTTPException(status_code=404, detail="Message not found")
    if message.direction != MessageDirection.INBOUND:
        raise HTTPException(
            status_code=400, detail="Only inbound messages can be reprocessed"
        )

    conversation = await db.get(Conversation, message.conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")

    attachment_result = await db.execute(
        select(MessageAttachment)
        .where(MessageAttachment.message_id == message.id)
        .order_by(MessageAttachment.id.asc())
    )
    attachments = attachment_result.scalars().all()
    artifacts_by_id = await load_artifacts_by_id(
        db,
        [
            attachment.artifact_id
            for attachment in attachments
            if attachment.artifact_id
        ],
    )
    attachment_artifacts: list[Artifact] = []
    for attachment in attachments:
        if attachment.artifact_id:
            artifact = artifacts_by_id.get(attachment.artifact_id)
            if artifact is not None:
                attachment_artifacts.append(artifact)

    parse_source_text = build_parse_source_text(
        message, attachment_artifacts=attachment_artifacts
    )
    created_quote, parsed = await parse_inbound_message(
        db,
        request=request,
        conversation=conversation,
        message=message,
        attachment_artifacts=attachment_artifacts,
        parse_source_text=parse_source_text,
    )
    buyer = (
        await db.get(Buyer, conversation.buyer_id) if conversation.buyer_id else None
    )
    await persist_detected_dealer_tags(
        db,
        conversation=conversation,
        message=message,
        created_quote=created_quote,
        parsed=parsed,
        raw_text=parse_source_text,
        buyer=buyer,
    )
    await record_request_audit_event(
        db,
        request,
        event_type="message.reprocessed",
        entity_type="message",
        entity_id=str(message.id),
        payload={
            "conversation_id": conversation.id,
            "parse_status": message.parse_status,
            "quote_id": created_quote.id if created_quote else None,
            "parse_confidence": parsed.parse_confidence if parsed else None,
        },
    )
    await db.commit()
    return {
        "status": message.parse_status,
        "message": await serialize_message(db, message),
        "quote": await serialize_quote(db, created_quote) if created_quote else None,
    }


@app.get("/api/approvals")
async def get_approvals(
    request: Request,
    include_resolved: bool = Query(default=False),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    buyer = await current_buyer(request, db)
    operator_session = has_operator_session(request)
    if buyer is None and not operator_session:
        raise HTTPException(status_code=401, detail="Buyer authentication required")
    visible_statuses = [GateStatus.PENDING]
    if include_resolved:
        visible_statuses.extend(
            [GateStatus.APPROVED, GateStatus.REJECTED, GateStatus.EXPIRED]
        )
    query = (
        select(ApprovalGate)
        .where(ApprovalGate.status.in_(visible_statuses))
        .order_by(ApprovalGate.created_at.desc(), ApprovalGate.id.desc())
    )
    if buyer is not None:
        query = query.where(ApprovalGate.buyer_id == buyer.id)
    result = await db.execute(query)
    gates = result.scalars().all()
    if operator_session and buyer is None:
        gates = await filter_visible_operator_approval_gates(db, gates)
    return [serialize_model(gate) for gate in gates]


@app.get("/api/vehicle-requests/{request_id}/approvals")
async def get_vehicle_request_approvals(
    request_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    vehicle_request = await ensure_request_access(db, request, request_id)
    result = await db.execute(
        select(ApprovalGate)
        .where(
            ApprovalGate.buyer_id == vehicle_request.buyer_id,
            or_(
                ApprovalGate.vehicle_request_id == request_id,
                ApprovalGate.conversation_id.in_(
                    select(Conversation.id).where(
                        Conversation.vehicle_request_id == request_id
                    )
                ),
            ),
        )
        .order_by(ApprovalGate.created_at.desc(), ApprovalGate.id.desc())
    )
    return [serialize_model(gate) for gate in result.scalars().all()]


@app.post("/api/approvals/{gate_id}/resolve")
async def resolve_gate(
    gate_id: int,
    req: ResolveGateRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    gate = (
        await db.execute(
            select(ApprovalGate)
            .where(ApprovalGate.id == gate_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if gate is None:
        raise HTTPException(status_code=404, detail="Gate not found")

    buyer = await current_buyer(request, db)
    operator_session = has_operator_session(request)
    if buyer is None and not operator_session:
        raise HTTPException(status_code=401, detail="Buyer authentication required")
    if buyer is not None and gate.buyer_id != buyer.id:
        raise HTTPException(status_code=404, detail="Gate not found")
    if buyer is None and operator_session:
        visible_gates = await filter_visible_operator_approval_gates(db, [gate])
        if not visible_gates:
            raise HTTPException(status_code=404, detail="Gate not found")
    if gate.status != GateStatus.PENDING:
        raise HTTPException(status_code=409, detail="Approval gate already resolved")

    gate_metadata = gate.metadata_json if isinstance(gate.metadata_json, dict) else {}
    if (
        gate_metadata.get("kind") == AUTOPILOT_POLICY_REQUIRED_APPROVAL_KIND
        and buyer is None
    ):
        raise HTTPException(status_code=401, detail="Buyer authentication required")
    # High-risk approvals (deposit, credit, contract, identity release) carry
    # a live Stripe Identity requirement recorded on the gate. Re-check it at
    # decision time rather than trusting the stored snapshot.
    if (
        req.action == "approve"
        and gate_metadata.get("identity_verification_required")
        and gate.vehicle_request_id
    ):
        identity_record = await get_identity_verification(
            db,
            buyer_id=gate.buyer_id,
            vehicle_request_id=gate.vehicle_request_id,
        )
        if not identity_gate_summary(identity_record)["identity_release_allowed"]:
            raise HTTPException(
                status_code=409,
                detail="Identity verification must pass before this approval can be granted.",
            )

    gate.status = (
        GateStatus.APPROVED if req.action == "approve" else GateStatus.REJECTED
    )
    gate.resolved_at = utc_now()
    gate.decided_at = gate.resolved_at
    gate.decision_reason = req.reason or req.action
    await record_request_audit_event(
        db,
        request,
        event_type="approval_gate.resolved",
        entity_type="approval_gate",
        entity_id=str(gate.id),
        payload={
            "action": req.action,
            "new_status": gate.status.value
            if hasattr(gate.status, "value")
            else str(gate.status),
            "conversation_id": gate.conversation_id,
            "message_id": gate.message_id,
        },
    )
    await record_request_audit_event(
        db,
        request,
        event_type="approval_gate_approved"
        if gate.status == GateStatus.APPROVED
        else "approval_gate_rejected",
        entity_type="approval_gate",
        entity_id=str(gate.id),
        payload={
            "buyer_id": gate.buyer_id,
            "vehicle_request_id": gate.vehicle_request_id,
            "conversation_id": gate.conversation_id,
            "message_id": gate.message_id,
            "gate_type": gate.gate_type.value
            if hasattr(gate.gate_type, "value")
            else str(gate.gate_type),
        },
    )
    await record_product_event(
        db,
        event_name="approval_gate_decided",
        actor_type="buyer" if buyer is not None else "operator",
        buyer_id=gate.buyer_id,
        vehicle_request_id=gate.vehicle_request_id,
        entity_type="approval_gate",
        entity_id=gate.id,
        source="approval_center",
        route=request.url.path,
        properties={
            "action": req.action,
            "status": enum_value(gate.status),
            "gate_type": enum_value(gate.gate_type),
            "conversation_id": gate.conversation_id,
            "message_id": gate.message_id,
        },
    )
    if gate_metadata.get("kind") == AUTOPILOT_AUTHORIZATION_KIND:
        activation_id = int(gate_metadata.get("activation_request_id") or 0)
        activation = (
            await db.get(AutopilotActivationRequest, activation_id)
            if activation_id
            else None
        )
        if activation is not None:
            status = autopilot_authorization_status_for_gate(activation, gate)
            update_activation_authorization_snapshot(
                activation, gate=gate, status=status, scope=gate_metadata
            )
            event_suffix = (
                "approved" if gate.status == GateStatus.APPROVED else "rejected"
            )
            await record_audit_event(
                db,
                actor_type="buyer" if buyer is not None else "operator",
                actor_id=str(buyer.id) if buyer is not None else None,
                event_type=f"autopilot.authorization_{event_suffix}",
                entity_type="approval_gate",
                entity_id=str(gate.id),
                payload={
                    "buyer_id": gate.buyer_id,
                    "vehicle_request_id": gate.vehicle_request_id,
                    "activation_request_id": activation.id,
                    "approval_gate_id": gate.id,
                    "gate_type": enum_value(gate.gate_type),
                    "new_status": enum_value(gate.status),
                    "outreach_triggered": False,
                    "outbound_records_created": False,
                },
            )
            await record_product_event(
                db,
                event_name=f"autopilot_authorization_{event_suffix}",
                actor_type="buyer" if buyer is not None else "operator",
                buyer_id=gate.buyer_id,
                vehicle_request_id=gate.vehicle_request_id,
                entity_type="approval_gate",
                entity_id=gate.id,
                source="approval_center",
                route=request.url.path,
                properties={
                    "status": status,
                    "gate_status": enum_value(gate.status),
                    "gate_type": enum_value(gate.gate_type),
                    "outreach_triggered": False,
                    "outbound_records_created": False,
                },
            )
    if gate_metadata.get("kind") == AUTOPILOT_POLICY_REQUIRED_APPROVAL_KIND:
        activation_id = int(gate_metadata.get("activation_request_id") or 0)
        activation = (
            await db.get(AutopilotActivationRequest, activation_id)
            if activation_id
            else None
        )
        vehicle_request = (
            await db.get(VehicleRequest, activation.vehicle_request_id)
            if activation is not None
            else None
        )
        packet = _kickoff_draft_packet(activation) if activation is not None else None
        if (
            activation is not None
            and vehicle_request is not None
            and packet is not None
        ):
            policy_payload = (
                packet.get("policy_decision_json")
                if isinstance(packet.get("policy_decision_json"), dict)
                else {}
            )
            if gate.status == GateStatus.APPROVED:
                status = "approved_no_outreach_started"
            elif gate.status == GateStatus.REJECTED:
                status = "rejected_or_on_hold"
            else:
                status = AUTOPILOT_POLICY_REQUIRED_AUTHORIZATION_STATUS
            scope = _autopilot_authorization_snapshot_from_policy_review(
                activation=activation,
                vehicle_request=vehicle_request,
                packet=packet,
                policy_payload=policy_payload,
                status=status,
                checked_at=utc_now().isoformat(),
                approval_gate=gate,
            ).get("scope_summary", {})
            update_activation_authorization_snapshot(
                activation, gate=gate, status=status, scope=scope
            )
            plan = _activation_plan(activation)
            review_snapshot = (
                plan.get("automated_policy_review")
                if isinstance(plan.get("automated_policy_review"), dict)
                else {}
            )
            activation.kickoff_plan_json = {
                **plan,
                "automated_policy_review": {
                    **review_snapshot,
                    "status": status,
                    "approval_gate_status": enum_value(gate.status),
                    "decided_at": gate.decided_at.isoformat()
                    if gate.decided_at is not None
                    else None,
                    "outreach_triggered": False,
                    "outbound_records_created": False,
                },
                "outreach_triggered": False,
            }
            event_suffix = (
                "approved" if gate.status == GateStatus.APPROVED else "rejected"
            )
            await record_audit_event(
                db,
                actor_type="buyer" if buyer is not None else "operator",
                actor_id=str(buyer.id) if buyer is not None else None,
                event_type=f"autopilot.policy_required_approval_{event_suffix}",
                entity_type="approval_gate",
                entity_id=str(gate.id),
                payload={
                    "buyer_id": gate.buyer_id,
                    "vehicle_request_id": gate.vehicle_request_id,
                    "activation_request_id": activation.id,
                    "approval_gate_id": gate.id,
                    "gate_type": enum_value(gate.gate_type),
                    "new_status": enum_value(gate.status),
                    "outreach_triggered": False,
                    "outbound_records_created": False,
                },
            )
            await record_product_event(
                db,
                event_name=f"autopilot_policy_required_approval_{event_suffix}",
                actor_type="buyer" if buyer is not None else "operator",
                buyer_id=gate.buyer_id,
                vehicle_request_id=gate.vehicle_request_id,
                entity_type="approval_gate",
                entity_id=gate.id,
                source="approval_center",
                route=request.url.path,
                properties={
                    "status": status,
                    "gate_status": enum_value(gate.status),
                    "gate_type": enum_value(gate.gate_type),
                    "outreach_triggered": False,
                    "outbound_records_created": False,
                },
            )
    if gate_metadata.get("kind") == AUTOPILOT_TARGET_SET_REVIEW_KIND:
        target_set_id = int(gate_metadata.get("target_set_id") or 0)
        target_set = (
            await db.get(AutopilotDealerTargetSet, target_set_id)
            if target_set_id
            else None
        )
        if target_set is not None:
            event_suffix = (
                "approved" if gate.status == GateStatus.APPROVED else "rejected"
            )
            await record_autopilot_target_set_review_event(
                db,
                request,
                event_suffix=event_suffix,
                actor_type="buyer" if buyer is not None else "operator",
                actor_id=str(buyer.id) if buyer is not None else None,
                gate=gate,
                target_set=target_set,
            )
    await db.commit()
    return {"status": "success", "gate_id": gate.id, "new_status": gate.status.value}


@app.post("/api/approvals/{gate_id}/approve")
async def approve_gate(
    gate_id: int,
    request: Request,
    req: ApprovalDecisionRequest | None = Body(default=None),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await resolve_gate(
        gate_id,
        ResolveGateRequest(action="approve", reason=req.reason if req else None),
        request,
        db,
    )


@app.post("/api/approvals/{gate_id}/reject")
async def reject_gate(
    gate_id: int,
    request: Request,
    req: ApprovalDecisionRequest | None = Body(default=None),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await resolve_gate(
        gate_id,
        ResolveGateRequest(action="reject", reason=req.reason if req else None),
        request,
        db,
    )


@app.post("/api/messages/{message_id}/send")
async def send_draft_message(
    message_id: int,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    message = await db.get(Message, message_id)
    if message is None:
        raise HTTPException(status_code=404, detail="Message not found")
    if message.sent_at:
        raise HTTPException(status_code=400, detail="Message already sent")
    if message.autopilot_outreach_run_id is not None:
        raise HTTPException(
            status_code=409,
            detail="Autopilot-managed messages must use the dispatch executor",
        )

    conversation = await db.get(Conversation, message.conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")

    vehicle_request = await ensure_request_access(
        db, request, conversation.vehicle_request_id
    )
    await require_package_entitlement(
        db,
        buyer_id=vehicle_request.buyer_id,
        capability=CAPABILITY_AUTOPILOT_REQUEST,
        vehicle_request_id=vehicle_request.id,
    )
    dealer = await db.get(Dealer, conversation.dealer_id)
    if dealer is None or not resolve_conversation_email_target(conversation, dealer):
        raise HTTPException(
            status_code=400, detail="Dealer contact email is not configured"
        )
    if message.direction != MessageDirection.OUTBOUND:
        raise HTTPException(status_code=400, detail="Only outbound drafts can be sent")

    try:
        response = await send_message_via_policy(
            db, request, message=message, conversation=conversation, dealer=dealer
        )
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail="Failed to send email") from exc

    vehicle_request.status = RequestStatus.AWAITING_RESPONSE
    await db.commit()
    return response


@app.post("/api/approvals/{conversation_id}/action")
async def execute_gated_action(
    conversation_id: int,
    action: str,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    conversation = await db.get(Conversation, conversation_id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")

    await ensure_request_access(db, request, conversation.vehicle_request_id)
    policy_request = PolicyEvalRequest(
        actor="buyer", action_type=action, target_id=str(conversation_id), payload={}
    )
    policy_result = await policy_service.evaluate_action(policy_request)
    if not policy_result.allowed:
        gate = await create_or_update_approval_gate(
            db,
            buyer_id=conversation.buyer_id,
            conversation_id=conversation_id,
            message_id=None,
            gate_type=GateType(policy_result.gate_required),
            summary=f"Action blocked: {action}. Buyer approval required.",
            metadata={"matched_terms": policy_result.matched_terms},
        )
        await record_request_audit_event(
            db,
            request,
            event_type="approval_gate.created",
            entity_type="approval_gate",
            entity_id=str(gate.id),
            payload={
                "conversation_id": conversation_id,
                "gate_type": gate.gate_type.value,
            },
        )
        await db.commit()
        raise HTTPException(
            status_code=403,
            detail={
                "message": policy_result.reason,
                "gate_required": policy_result.gate_required,
            },
        )

    return {
        "status": "success",
        "action": action,
        "conversation": conversation_id,
        "message": "Policy passed.",
    }


@app.post("/api/conversations/bootstrap")
async def start_conversation(
    request: Request,
    req: ConversationBootstrapRequest | None = Body(default=None),
    request_id: int | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    if req is not None:
        buyer = await require_buyer(request, db)
        vehicle_request = await ensure_request_access(
            db, request, req.vehicle_request_id
        )
        dealer = (
            await db.get(Dealer, req.dealer_id) if req.dealer_id is not None else None
        )
        if dealer is None:
            normalized_email = (req.email or "").strip().lower() or None
            normalized_domain = (req.domain or "").strip().lower() or None
            dealer_query = select(Dealer).where(Dealer.active.is_(True))
            if normalized_email:
                dealer_query = dealer_query.where(
                    Dealer.contact_email == normalized_email
                )
            elif normalized_domain:
                dealer_query = dealer_query.where(
                    Dealer.primary_domain == normalized_domain
                )
            else:
                dealer_query = dealer_query.where(
                    Dealer.rooftop_name == (req.dealer_name or "Buyer supplied dealer"),
                    Dealer.state
                    == (
                        normalize_us_state_code(req.state)
                        or vehicle_request.purchase_state
                        or buyer.home_state
                    ),
                )
            dealer = (await db.execute(dealer_query.limit(1))).scalar_one_or_none()

        if dealer is None:
            dealer = Dealer(
                rooftop_name=req.dealer_name or "Buyer supplied dealer",
                group_name=req.group_name or "",
                state=normalize_us_state_code(req.state)
                or vehicle_request.purchase_state
                or buyer.home_state
                or "NA",
                city=req.city or vehicle_request.search_city or "",
                franchise_brand=req.franchise or vehicle_request.make or "",
                primary_domain=(req.domain or "").strip().lower(),
                contact_email=(req.email or "").strip().lower() or None,
                response_score=0.0,
                active=True,
            )
            db.add(dealer)
            await db.flush()

        rendered = render_initial_quote_request(vehicle_request)
        subject = req.subject or rendered.subject
        body = req.body or rendered.body_text
        conversation = Conversation(
            buyer_id=buyer.id,
            dealer_id=dealer.id,
            vehicle_request_id=vehicle_request.id,
            channel=ConversationChannel.EMAIL,
            state=ConversationState.DRAFTING,
            subject_line=subject,
            dealer_email=dealer.contact_email,
            disclosure_version=OUTBOUND_TEMPLATE_VERSION,
            policy_snapshot_id="bootstrap-stub-v1",
            policy_snapshot_json={"delivery": "none", "adapter": "stub"},
        )
        db.add(conversation)
        await db.flush()
        message = Message(
            conversation_id=conversation.id,
            buyer_id=buyer.id,
            direction=MessageDirection.OUTBOUND,
            channel=ConversationChannel.EMAIL,
            provider="stub",
            subject=subject,
            body_text=body,
            body_html=None if req.body else rendered.body_html,
            to_address=dealer.contact_email,
            raw_payload=template_payload(
                rendered.template_name,
                {
                    **rendered.render_metadata,
                    "source": "conversation_bootstrap",
                    "delivery_adapter": "stub",
                },
            ),
            delivery_status="draft",
            parse_status="not_applicable",
            policy_status="pending",
        )
        db.add(message)
        await db.flush()
        await record_request_audit_event(
            db,
            request,
            event_type="conversation_bootstrapped",
            entity_type="conversation",
            entity_id=str(conversation.id),
            payload={
                "buyer_id": buyer.id,
                "vehicle_request_id": vehicle_request.id,
                "dealer_id": dealer.id,
                "message_id": message.id,
                "delivery": "none",
            },
        )
        await db.commit()
        return await serialize_conversation(db, conversation)

    if request_id is None:
        raise HTTPException(status_code=400, detail="request_id is required")
    vehicle_request = await ensure_request_access(db, request, request_id)
    bootstrapped_count = await source_dealers_for_request(vehicle_request, db)
    sent_count = 0
    try:
        sent_count = await auto_send_bootstrapped_messages(
            db, request, request_id=vehicle_request.id
        )
    except RuntimeError:
        sent_count = 0
    await record_request_audit_event(
        db,
        request,
        event_type="conversations.bootstrapped",
        entity_type="vehicle_request",
        entity_id=str(vehicle_request.id),
        payload={"bootstrapped_count": bootstrapped_count, "sent_count": sent_count},
    )
    await db.commit()
    return {
        "status": vehicle_request.status.value
        if hasattr(vehicle_request.status, "value")
        else str(vehicle_request.status),
        "bootstrapped_count": bootstrapped_count,
        "sent_count": sent_count,
    }


@app.post("/api/vehicle-requests/{request_id}/search-area")
async def update_vehicle_request_search_area(
    request_id: int,
    req: UpdateVehicleRequestSearchAreaRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    vehicle_request = await ensure_request_access(db, request, request_id)
    purchase_state = normalize_us_state_code(
        req.purchase_state
    ) or normalize_us_state_code(vehicle_request.purchase_state)
    search_city = (
        normalize_market_city(req.search_city)
        if req.search_city is not None
        else normalize_market_city(vehicle_request.search_city)
    )
    if purchase_state is None:
        raise HTTPException(status_code=400, detail="Purchase state is required")
    if req.radius_miles < 25 or req.radius_miles > 1000:
        raise HTTPException(
            status_code=400, detail="Radius must be between 25 and 1000 miles"
        )

    vehicle_request.purchase_state = purchase_state
    vehicle_request.search_city = search_city
    vehicle_request.radius_miles = int(req.radius_miles)
    if vehicle_request.status in {
        RequestStatus.NO_DEALER_COVERAGE,
        RequestStatus.SOURCING,
    }:
        vehicle_request.status = RequestStatus.SOURCING

    bootstrapped_count = await source_dealers_for_request(vehicle_request, db)
    sent_count = 0
    try:
        sent_count = await auto_send_bootstrapped_messages(
            db, request, request_id=vehicle_request.id
        )
    except RuntimeError:
        sent_count = 0

    await record_request_audit_event(
        db,
        request,
        event_type="vehicle_request.search_area_updated",
        entity_type="vehicle_request",
        entity_id=str(vehicle_request.id),
        payload={
            "purchase_state": vehicle_request.purchase_state,
            "search_city": vehicle_request.search_city,
            "radius_miles": vehicle_request.radius_miles,
            "bootstrapped_count": bootstrapped_count,
            "sent_count": sent_count,
        },
    )
    await db.commit()
    await db.refresh(vehicle_request)
    serialized_request = await serialize_vehicle_request_summary(db, vehicle_request)
    serialized_request["bootstrapped_count"] = bootstrapped_count
    serialized_request["sent_count"] = sent_count
    return serialized_request
