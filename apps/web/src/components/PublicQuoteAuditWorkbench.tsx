"use client";

import type { ChangeEvent, ReactNode } from "react";
import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import {
  AlertTriangle,
  ArrowRight,
  Camera,
  CheckCircle2,
  ClipboardPaste,
  Copy,
  FileUp,
  Loader2,
  PlayCircle,
  RefreshCcw,
  Save,
  ShieldCheck,
} from "lucide-react";
import { quoteAuditCopy } from "@/content/marketingCopy";
import { getPublicApiUrl } from "@/lib/api";
import { requestPublicAuditJson } from "@/lib/public-audit-request";
import {
  type GrowthEventProperties,
  growthEvents,
  trackGrowthEvent,
} from "@/lib/growth-events";
import { sampleTeardown } from "@/lib/marketing/sampleTeardown";
import type {
  PublicAuditLineItem,
  PublicQuoteAuditResponse,
} from "@/lib/types";

type InputMode = "idle" | "upload" | "camera" | "paste";
type FileValidationCode = "unsupported_file" | "heic_unsupported" | "file_too_large";
type SubmitErrorCode = FileValidationCode | "missing_content" | "network" | "parse_failed";

const supportedFileAccept =
  ".pdf,.png,.jpg,.jpeg,.webp,.txt,.eml,.html,.htm,application/pdf,image/png,image/jpeg,image/jpg,image/webp,text/plain,text/html,message/rfc822";
const cameraAccept = "image/*";
const minimumPasteLength = 40;
const maxClientUploadBytes = 10 * 1024 * 1024;
const replyBody =
  "Thanks. Before I come in, can you confirm the complete itemized out-the-door price for this VIN/stock number, including taxes, registration, doc fee, dealer-installed products, and any rebates or financing conditions? Please also mark which add-ons are optional versus mandatory.";

const loadingSteps = [...quoteAuditCopy.loadingSteps];

const sampleAudit: PublicQuoteAuditResponse = {
  audit_session_id: null,
  source_type: "sample",
  source_kind: "sample",
  source_filename: null,
  vehicle_hint: sampleTeardown.vehicle,
  dealer_name: "Sample dealer",
  quoted_otd: sampleTeardown.displayedQuote.displayedOtd,
  clean_otd: sampleTeardown.cleanComparable.cleanOtd,
  delta_from_clean: sampleTeardown.displayedQuote.displayedOtd - sampleTeardown.cleanComparable.cleanOtd,
  sale_price: sampleTeardown.displayedQuote.salePrice,
  incentives: [
    {
      category: "incentive",
      label: "Finance-conditioned rebate",
      amount: sampleTeardown.displayedQuote.conditionalRebate,
      is_mandatory: false,
      is_suspicious: true,
      evidence_ref: "sample-rebate",
    },
  ],
  fees: [
    {
      category: "fee",
      label: "Doc fee",
      amount: sampleTeardown.displayedQuote.docFee,
      is_mandatory: true,
      is_suspicious: false,
      evidence_ref: "sample-doc-fee",
    },
  ],
  taxes: {
    amount: sampleTeardown.displayedQuote.taxTitleRegistration,
    evidence_ref: "sample-tax-title",
  },
  registration: {
    amount: null,
    evidence_ref: null,
  },
  add_ons: [
    {
      category: "add_on",
      label: "Protection package",
      amount: 895,
      is_mandatory: false,
      is_suspicious: true,
      evidence_ref: "sample-protection",
    },
    {
      category: "add_on",
      label: "Accessory bundle",
      amount: 399,
      is_mandatory: false,
      is_suspicious: true,
      evidence_ref: "sample-accessory",
    },
  ],
  missing_lines: [
    {
      field: "VIN or stock number",
      detail: "Sample data leaves the exact unit unclear, so the quote is weaker for comparison.",
    },
    {
      field: "Rebate condition",
      detail: "The sample rebate may depend on dealer financing or a specific lender.",
    },
  ],
  suspicious_flags: sampleTeardown.flags.map((flag) => ({
    code: flag.classification.toLowerCase().replaceAll(" ", "_"),
    title: flag.label,
    explanation: flag.explanation,
    severity: flag.severity,
    amount: flag.amount,
    evidence_ref: `sample-${flag.label.toLowerCase().replaceAll(" ", "-")}`,
  })),
  assumptions: [
    "Sample data is illustrative and not a real dealer quote.",
    "Clean comparable OTD separates dealer-controlled add-ons before comparing the offer.",
  ],
  confidence: {
    score: 0.82,
    tier: "medium",
    reasons: [
      sampleTeardown.cleanComparable.reason,
      "Sample VIN, stock, and rebate details still need confirmation.",
    ],
  },
  evidence: sampleTeardown.messyQuoteLines.map((line, index) => ({
    id: `sample-evidence-${index + 1}`,
    field: line.label.toLowerCase().replaceAll(" ", "_"),
    snippet: `${line.label}: ${formatMoney(line.amount)}. ${line.note}`,
    source_type: "sample",
    source_filename: null,
  })),
  recommended_reply: {
    subject: "Confirm complete itemized out-the-door price",
    body: replyBody,
  },
  clarification: {
    question: "Can the dealer confirm the VIN or stock number and which add-ons are optional?",
    fields_blocked: ["VIN or stock number", "optional add-ons", "rebate condition"],
    why_it_matters:
      "Those details decide whether the clean OTD number is comparable to another written offer.",
  },
  import_path: null,
  workspace_seed: {
    year_range: "2025",
    make: "Toyota",
    model: "Camry",
    trim: "XSE AWD",
    notes: "Sample teardown only. Replace with a real uploaded or pasted quote before creating a workspace.",
  },
  extracted_text_preview: null,
  parse_confidence: 0.82,
  confidence_label: "Medium confidence",
  comparable_score: 0.82,
  verdict: "flagged",
  summary:
    "Sample data: OTDZEN separated the sale price, doc fee, tax/title estimate, add-ons, and rebate condition.",
  next_step_recommendation:
    "Use the example reply to ask for a complete itemized OTD number before visiting.",
  copyable_reply_subject: "Confirm complete itemized out-the-door price",
  copyable_reply_body: replyBody,
  missing_items: ["VIN or stock number", "Rebate condition"],
  red_flags: ["Protection package", "Accessory bundle", "Finance-conditioned rebate"],
  suspicious_fee_labels: ["Protection package", "Accessory bundle"],
  totals: {
    vehicle_price: sampleTeardown.displayedQuote.salePrice,
    dealer_discount: 0,
    manufacturer_incentives: Math.abs(sampleTeardown.displayedQuote.conditionalRebate),
    dealer_addons_total: sampleTeardown.displayedQuote.dealerAddons,
    doc_fee: sampleTeardown.displayedQuote.docFee,
    tax: sampleTeardown.displayedQuote.taxTitleRegistration,
    registration: 0,
    other_fees_total: 0,
    quoted_otd: sampleTeardown.displayedQuote.displayedOtd,
    clean_otd: sampleTeardown.cleanComparable.cleanOtd,
    suspicious_fees_total: sampleTeardown.displayedQuote.dealerAddons,
    mandatory_fees_total:
      sampleTeardown.displayedQuote.docFee + sampleTeardown.displayedQuote.taxTitleRegistration,
  },
  parsed_quote: {
    comparable_score: 0.82,
    parse_confidence: 0.82,
    out_the_door_total: sampleTeardown.displayedQuote.displayedOtd,
    vehicle_price: sampleTeardown.displayedQuote.salePrice,
    dealer_discount: 0,
    manufacturer_incentives: Math.abs(sampleTeardown.displayedQuote.conditionalRebate),
    fees: [
      {
        type: "doc_fee",
        label: "Doc fee",
        amount: sampleTeardown.displayedQuote.docFee,
        is_mandatory: true,
        is_suspicious: false,
      },
      {
        type: "add_on",
        label: "Protection package",
        amount: 895,
        is_mandatory: false,
        is_suspicious: true,
      },
      {
        type: "add_on",
        label: "Accessory bundle",
        amount: 399,
        is_mandatory: false,
        is_suspicious: true,
      },
    ],
    is_ambiguous: true,
  },
};

async function fetchPublicAudit(sessionId: string, signal: AbortSignal) {
  const { response, payload } = await requestPublicAuditJson<PublicQuoteAuditResponse | { detail?: string }>(
    getPublicApiUrl(`/api/public/quote-audit/${encodeURIComponent(sessionId)}`),
    { method: "GET", cache: "no-store" },
    signal,
  );
  if (!response.ok) {
    // Server-provided detail is intentional copy, not raw browser/network text.
    // Mark it so callers can show it while still mapping fetch/timeout failures
    // to the approved recovery copy.
    const httpError = new Error(
      (payload as { detail?: string } | null)?.detail ?? "Saved audit could not be loaded.",
    ) as Error & { isPublicAuditHttpError: boolean };
    httpError.isPublicAuditHttpError = true;
    throw httpError;
  }
  return payload as PublicQuoteAuditResponse;
}

export default function PublicQuoteAuditWorkbench({ searchParamKey = "" }: { searchParamKey?: string }) {
  const router = useRouter();
  const searchParams = useMemo(() => new URLSearchParams(searchParamKey), [searchParamKey]);
  const savedAuditSessionId = searchParams.get("session");
  const safeTrafficProperties = useMemo(
    () => getSafeTrafficProperties(new URLSearchParams(searchParamKey)),
    [searchParamKey],
  );
  const [rawText, setRawText] = useState("");
  const [vehicleHint, setVehicleHint] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [activeMode, setActiveMode] = useState<InputMode>("idle");
  const [audit, setAudit] = useState<PublicQuoteAuditResponse | null>(null);
  const [isSampleResult, setIsSampleResult] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [errorCode, setErrorCode] = useState<SubmitErrorCode | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [progressStep, setProgressStep] = useState(0);
  const [showSlowMessage, setShowSlowMessage] = useState(false);
  const [copyState, setCopyState] = useState<"idle" | "copied">("idle");
  const [copyLinkState, setCopyLinkState] = useState<"idle" | "copied">("idle");
  const [isLoadingSavedAudit, setIsLoadingSavedAudit] = useState(false);
  const [showStickyCta, setShowStickyCta] = useState(false);
  const loadedSessionIdRef = useRef<string | null>(null);
  const submitControllerRef = useRef<AbortController | null>(null);
  const savedControllerRef = useRef<AbortController | null>(null);
  const [savedRetry, setSavedRetry] = useState(0);

  useEffect(() => () => submitControllerRef.current?.abort(), []);
  const hasTrackedFormStartRef = useRef(false);
  const hasTrackedPasteStartRef = useRef(false);
  const hasTrackedStickyViewRef = useRef(false);
  const actionCardRef = useRef<HTMLFormElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const cameraInputRef = useRef<HTMLInputElement | null>(null);
  const pasteTextAreaRef = useRef<HTMLTextAreaElement | null>(null);

  function eventProperties(sourceSection: string, extra: GrowthEventProperties = {}): GrowthEventProperties {
    return {
      route: "/audit",
      source_page: "audit",
      source_section: sourceSection,
      device_category: getDeviceCategory(),
      viewport_bucket: getViewportBucket(),
      ...safeTrafficProperties,
      ...extra,
    };
  }

  function trackFormStarted(sourceSection: string) {
    if (hasTrackedFormStartRef.current) {
      return;
    }
    hasTrackedFormStartRef.current = true;
    trackGrowthEvent(growthEvents.AUDIT_FORM_STARTED, eventProperties(sourceSection));
  }

  function setError(code: SubmitErrorCode, fallback?: string) {
    setErrorCode(code);
    setErrorMessage(setErrorMessageForCode(code, fallback));
  }

  useEffect(() => {
    trackGrowthEvent(growthEvents.AUDIT_PAGE_VIEW, eventProperties("page_view"));
    trackGrowthEvent(growthEvents.QUOTE_AUDIT_VIEW, eventProperties("page_view"));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const node = actionCardRef.current;
    if (!node || typeof IntersectionObserver === "undefined") {
      return;
    }

    const observer = new IntersectionObserver(
      ([entry]) => {
        const shouldShow = !entry.isIntersecting;
        setShowStickyCta(shouldShow);
        if (shouldShow && !hasTrackedStickyViewRef.current) {
          hasTrackedStickyViewRef.current = true;
          trackGrowthEvent(growthEvents.AUDIT_MOBILE_STICKY_CTA_VIEW, eventProperties("sticky_cta"));
        }
      },
      { rootMargin: "-72px 0px 0px 0px", threshold: 0 },
    );
    observer.observe(node);

    return () => {
      observer.disconnect();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    let cancelled = false;

    if (!savedAuditSessionId || loadedSessionIdRef.current === savedAuditSessionId) {
      return () => {
        cancelled = true;
      };
    }

    const controller = new AbortController();
    savedControllerRef.current = controller;

    const loadSavedAudit = async () => {
      setIsLoadingSavedAudit(true);
      setErrorMessage(null);
      setErrorCode(null);
      try {
        const payload = await fetchPublicAudit(savedAuditSessionId, controller.signal);
        if (!cancelled && !controller.signal.aborted) {
          if (!payload?.confidence || !Array.isArray(payload.missing_lines)) {
            setAudit(null);
            setError("parse_failed");
            return;
          }
          loadedSessionIdRef.current = savedAuditSessionId;
          setAudit(payload);
          setIsSampleResult(false);
          trackGrowthEvent(
            growthEvents.AUDIT_RESULT_VIEW,
            eventProperties("saved_audit", {
              parse_confidence_bucket: getConfidenceBucket(payload.confidence.tier),
            }),
          );
        }
      } catch (error) {
        if (!cancelled && !controller.signal.aborted) {
          setAudit(null);
          if (
            typeof error === "object" &&
            error !== null &&
            (error as { isPublicAuditHttpError?: unknown }).isPublicAuditHttpError === true &&
            typeof (error as { message?: unknown }).message === "string"
          ) {
            setError("network", (error as { message: string }).message);
          } else {
            setError("network");
          }
        }
      } finally {
        if (!cancelled) {
          setIsLoadingSavedAudit(false);
        }
      }
    };

    void loadSavedAudit();
    return () => {
      cancelled = true;
      controller.abort();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [savedAuditSessionId, savedRetry]);

  useEffect(() => {
    if (!isSubmitting) {
      setProgressStep(0);
      setShowSlowMessage(false);
      return;
    }

    const intervalId = window.setInterval(() => {
      setProgressStep((current) => Math.min(current + 1, loadingSteps.length - 1));
    }, 1300);
    const slowTimerId = window.setTimeout(() => {
      setShowSlowMessage(true);
    }, 12000);

    return () => {
      window.clearInterval(intervalId);
      window.clearTimeout(slowTimerId);
    };
  }, [isSubmitting]);

  async function submitAudit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitControllerRef.current) return;
    const trimmedText = rawText.trim();
    const inputType = getAuditInputType(trimmedText, file);
    const fileCategory = getFileTypeCategory(file);
    const fileSizeBucket = getFileSizeBucket(file);

    setErrorMessage(null);
    setErrorCode(null);

    if (!file && !trimmedText) {
      setError("missing_content", quoteAuditCopy.missingContent);
      trackGrowthEvent(growthEvents.AUDIT_SUBMIT_ERROR, eventProperties("form", { error_code: "missing_content" }));
      return;
    }

    if (!file && trimmedText.length < minimumPasteLength) {
      setError("missing_content", quoteAuditCopy.missingContent);
      trackGrowthEvent(growthEvents.AUDIT_SUBMIT_ERROR, eventProperties("paste", { error_code: "missing_content" }));
      return;
    }

    if (file) {
      const validationError = validateSelectedFile(file);
      if (validationError) {
        setError(validationError.code, validationError.message);
        trackGrowthEvent(
          growthEvents.AUDIT_SUBMIT_ERROR,
          eventProperties("file_validation", {
            error_code: validationError.code,
            file_type_category: fileCategory,
            file_size_bucket: fileSizeBucket,
          }),
        );
        return;
      }
    }

    trackGrowthEvent(
      growthEvents.AUDIT_SUBMIT_CLICK,
      eventProperties("form", {
        input_type: inputType,
        file_type_category: fileCategory,
        file_size_bucket: fileSizeBucket,
      }),
    );
    trackGrowthEvent(
      growthEvents.QUOTE_UPLOAD_START,
      eventProperties("form", {
        input_type: inputType,
        file_type_category: fileCategory,
        file_size_bucket: fileSizeBucket,
      }),
    );

    savedControllerRef.current?.abort();
    setIsLoadingSavedAudit(false);
    const controller = new AbortController();
    submitControllerRef.current = controller;
    setIsSubmitting(true);
    setAudit(null);
    setIsSampleResult(false);

    try {
      const formData = new FormData();
      if (trimmedText) {
        formData.set("raw_text", trimmedText);
      }
      if (vehicleHint.trim()) {
        formData.set("vehicle_hint", vehicleHint.trim());
      }
      if (file) {
        formData.set("file", file);
      }

      const { response, payload } = await requestPublicAuditJson<PublicQuoteAuditResponse | { detail?: string }>(
        getPublicApiUrl("/api/public/quote-audit"),
        { method: "POST", body: formData },
        controller.signal,
      );
      if (controller.signal.aborted) return;
      if (!response.ok) {
        const submitError = getSubmitErrorFromResponse(response.status, payload);
        trackGrowthEvent(
          growthEvents.AUDIT_SUBMIT_ERROR,
          eventProperties("api", {
            input_type: inputType,
            file_type_category: fileCategory,
            file_size_bucket: fileSizeBucket,
            error_code: submitError.code,
          }),
        );
        trackGrowthEvent(
          growthEvents.QUOTE_PARSE_FAILED,
          eventProperties("api", {
            input_type: inputType,
            file_type_category: fileCategory,
            file_size_bucket: fileSizeBucket,
            error_code: submitError.code,
          }),
        );
        setError(submitError.code, submitError.message);
        return;
      }

      const resolvedAudit = payload as PublicQuoteAuditResponse;
      if (!resolvedAudit?.confidence || !Array.isArray(resolvedAudit.missing_lines)) {
        trackGrowthEvent(
          growthEvents.AUDIT_SUBMIT_ERROR,
          eventProperties("api", {
            input_type: inputType,
            file_type_category: fileCategory,
            file_size_bucket: fileSizeBucket,
            error_code: "parse_failed",
          }),
        );
        trackGrowthEvent(
          growthEvents.QUOTE_PARSE_FAILED,
          eventProperties("api", {
            input_type: inputType,
            file_type_category: fileCategory,
            file_size_bucket: fileSizeBucket,
            error_code: "parse_failed",
          }),
        );
        setError("parse_failed");
        return;
      }
      const confidenceBucket = getConfidenceBucket(resolvedAudit.confidence.tier);
      setAudit(resolvedAudit);
      setIsSampleResult(false);

      trackGrowthEvent(
        growthEvents.AUDIT_SUBMIT_SUCCESS,
        eventProperties("api", {
          input_type: inputType,
          file_type_category: fileCategory,
          file_size_bucket: fileSizeBucket,
          parse_confidence_bucket: confidenceBucket,
        }),
      );
      trackGrowthEvent(
        growthEvents.AUDIT_RESULT_VIEW,
        eventProperties("result", {
          parse_confidence_bucket: confidenceBucket,
        }),
      );
      trackGrowthEvent(
        growthEvents.QUOTE_UPLOAD_SUCCESS,
        eventProperties("api", {
          input_type: inputType,
          file_type_category: fileCategory,
          file_size_bucket: fileSizeBucket,
        }),
      );
      trackGrowthEvent(
        growthEvents.QUOTE_PARSE_COMPLETED,
        eventProperties("api", {
          input_type: inputType,
          file_type_category: fileCategory,
          file_size_bucket: fileSizeBucket,
          confidence_bucket: resolvedAudit.confidence.tier,
          parse_confidence_bucket: confidenceBucket,
          missing_lines_count: resolvedAudit.missing_lines.length,
        }),
      );
      if (resolvedAudit.clean_otd !== null) {
        trackGrowthEvent(
          growthEvents.CLEAN_OTD_VIEWED,
          eventProperties("result", {
            confidence_bucket: resolvedAudit.confidence.tier,
            parse_confidence_bucket: confidenceBucket,
            missing_lines_count: resolvedAudit.missing_lines.length,
          }),
        );
      }
      if (resolvedAudit.audit_session_id) {
        loadedSessionIdRef.current = resolvedAudit.audit_session_id;
        const nextSearchParams = new URLSearchParams(searchParams.toString());
        nextSearchParams.set("session", resolvedAudit.audit_session_id);
        router.replace(`/audit?${nextSearchParams.toString()}`, { scroll: false });
      }
    } catch {
      if (controller.signal.aborted) return;
      trackGrowthEvent(
        growthEvents.AUDIT_SUBMIT_ERROR,
        eventProperties("api", {
          input_type: inputType,
          file_type_category: fileCategory,
          file_size_bucket: fileSizeBucket,
          error_code: "network",
        }),
      );
      trackGrowthEvent(
        growthEvents.QUOTE_PARSE_FAILED,
        eventProperties("api", {
          input_type: inputType,
          file_type_category: fileCategory,
          file_size_bucket: fileSizeBucket,
          error_code: "network",
        }),
      );
      setError("network");
    } finally {
      if (submitControllerRef.current === controller) {
        submitControllerRef.current = null;
        setIsSubmitting(false);
      }
    }
  }

  function retrySavedAudit() {
    // A successful load leaves loadedSessionIdRef matching the saved session, so the
    // load effect would guard out a retry. Clear it so the retry actually refetches.
    loadedSessionIdRef.current = null;
    setSavedRetry((value) => value + 1);
  }

  function cancelPendingAudit() {
    submitControllerRef.current?.abort();
    submitControllerRef.current = null;
    savedControllerRef.current?.abort();
    setIsSubmitting(false);
    setIsLoadingSavedAudit(false);
  }

  function openUploadPicker() {
    // Do not cancel a pending submit/saved load here: the native picker can be
    // dismissed with no selection, which must leave the current state intact.
    // Cancellation happens in handleFileChange, when a file is actually chosen.
    setActiveMode("upload");
    trackGrowthEvent(growthEvents.AUDIT_UPLOAD_CTA_CLICK, eventProperties("action_card"));
    fileInputRef.current?.click();
  }

  function openCameraPicker() {
    // See openUploadPicker: defer cancellation until a file is actually chosen.
    setActiveMode("camera");
    trackGrowthEvent(growthEvents.AUDIT_TAKE_PHOTO_CLICK, eventProperties("action_card"));
    cameraInputRef.current?.click();
  }

  function openPasteFlow() {
    cancelPendingAudit();
    setFile(null);
    if (fileInputRef.current) fileInputRef.current.value = "";
    if (cameraInputRef.current) cameraInputRef.current.value = "";
    setActiveMode("paste");
    setErrorMessage(null);
    setErrorCode(null);
    trackGrowthEvent(growthEvents.AUDIT_PASTE_CTA_CLICK, eventProperties("action_card"));
    window.setTimeout(() => pasteTextAreaRef.current?.focus(), 80);
  }

  function runSampleTeardown() {
    cancelPendingAudit();
    setAudit(sampleAudit);
    setIsSampleResult(true);
    setErrorMessage(null);
    setErrorCode(null);
    setIsSubmitting(false);
    trackGrowthEvent(growthEvents.AUDIT_SAMPLE_TEARDOWN_CLICK, eventProperties("action_card"));
    trackGrowthEvent(
      growthEvents.AUDIT_RESULT_VIEW,
      eventProperties("sample_result", {
        parse_confidence_bucket: "medium",
      }),
    );
    window.setTimeout(() => {
      document.getElementById("audit-sample-result")?.scrollIntoView({ behavior: "smooth", block: "start" });
    }, 60);
  }

  function handleFileChange(event: ChangeEvent<HTMLInputElement>, mode: Extract<InputMode, "upload" | "camera">) {
    const selectedFile = event.target.files?.[0] ?? null;
    if (!selectedFile) {
      return;
    }
    // A file was actually selected: now supersede any pending submit/saved load.
    cancelPendingAudit();
    setActiveMode(mode);
    setAudit(null);
    setIsSampleResult(false);
    setErrorMessage(null);
    setErrorCode(null);
    trackFormStarted(mode);

    const fileCategory = getFileTypeCategory(selectedFile);
    const fileSizeBucket = getFileSizeBucket(selectedFile);
    trackGrowthEvent(
      growthEvents.AUDIT_FILE_SELECTED,
      eventProperties(mode, {
        file_type_category: fileCategory,
        file_size_bucket: fileSizeBucket,
      }),
    );

    const validationError = validateSelectedFile(selectedFile);
    if (validationError) {
      setFile(null);
      event.target.value = "";
      setError(validationError.code, validationError.message);
      trackGrowthEvent(
        growthEvents.AUDIT_SUBMIT_ERROR,
        eventProperties(mode, {
          error_code: validationError.code,
          file_type_category: fileCategory,
          file_size_bucket: fileSizeBucket,
        }),
      );
      return;
    }

    setFile(selectedFile);
  }

  function handleRawTextChange(value: string) {
    setRawText(value);
    if (value.trim()) {
      trackFormStarted("paste");
      if (!hasTrackedPasteStartRef.current) {
        hasTrackedPasteStartRef.current = true;
        trackGrowthEvent(growthEvents.AUDIT_PASTE_STARTED, eventProperties("paste"));
      }
    }
  }

  async function copyReply() {
    if (!audit) {
      return;
    }
    const replyText = [audit.recommended_reply.subject ? `Subject: ${audit.recommended_reply.subject}` : null, getReplyBody(audit)]
      .filter(Boolean)
      .join("\n\n");
    try {
      await navigator.clipboard.writeText(replyText);
    } catch {
      return;
    }
    trackGrowthEvent(growthEvents.AUDIT_COPY_REPLY_CLICK, eventProperties("result"));
    setCopyState("copied");
    window.setTimeout(() => setCopyState("idle"), 1500);
  }

  async function copyAuditLink() {
    if (!audit?.audit_session_id) {
      return;
    }
    const url = new URL(window.location.href);
    url.searchParams.set("session", audit.audit_session_id);
    await navigator.clipboard.writeText(url.toString());
    trackGrowthEvent(growthEvents.AUDIT_SAVE_AUDIT_CLICK, eventProperties("result"));
    setCopyLinkState("copied");
    window.setTimeout(() => setCopyLinkState("idle"), 1500);
  }

  function resetForAnotherQuote() {
    cancelPendingAudit();
    loadedSessionIdRef.current = null;
    if (fileInputRef.current) fileInputRef.current.value = "";
    if (cameraInputRef.current) cameraInputRef.current.value = "";
    setAudit(null);
    setIsSampleResult(false);
    setRawText("");
    setFile(null);
    setActiveMode("idle");
    setErrorMessage(null);
    setErrorCode(null);
    hasTrackedFormStartRef.current = false;
    hasTrackedPasteStartRef.current = false;
    router.replace("/audit", { scroll: false });
    trackGrowthEvent(growthEvents.POST_AUDIT_UPLOAD_ANOTHER_CLICK, eventProperties("result"));
    window.setTimeout(() => actionCardRef.current?.scrollIntoView({ behavior: "smooth", block: "start" }), 80);
  }

  const addOnTotal = sumLineAmounts(audit?.add_ons ?? []);
  const workspaceImportPath = audit?.import_path ?? "/app/requests/new";
  const createWorkspaceHref = `/auth?mode=create&next=${encodeURIComponent(workspaceImportPath)}`;
  const currentProgressCopy = loadingSteps[progressStep] ?? quoteAuditCopy.loadingState;
  const hasSelectedInput = Boolean(file || rawText.trim());
  const pasteIsActive = activeMode === "paste";
  const stickyCtaVisible = showStickyCta && !audit && !pasteIsActive && !isSubmitting;

  return (
    <div className="grid gap-5 lg:grid-cols-[minmax(0,0.86fr)_minmax(0,1.14fr)] lg:items-start">
      <form
        ref={actionCardRef}
        id="audit-actions"
        onSubmit={submitAudit}
        className="audit-action-card rounded-lg border border-[var(--border-soft)] bg-white p-3 shadow-[0_22px_64px_rgba(15,23,42,0.08)] sm:p-6"
      >
        <div className="flex items-start gap-3">
          <div className="hidden rounded-lg bg-[rgba(18,181,203,0.12)] p-3 text-[var(--brand-teal)] sm:block" aria-hidden="true">
            <FileUp className="h-5 w-5" />
          </div>
          <div className="min-w-0">
            <p className="hidden text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)] sm:block">
              Free dealer quote audit
            </p>
            <h2 className="text-xl font-semibold leading-tight text-[var(--brand-navy)] sm:mt-2 sm:text-2xl">
              Start with the quote you already have.
            </h2>
            <p className="mt-2 hidden text-sm leading-7 text-[var(--brand-slate)] min-[390px]:block sm:mt-3">
              Upload a worksheet, email, screenshot, PDF, or paste the offer. The first teardown can run before you create a buyer account.
            </p>
          </div>
        </div>

        <div className="mt-3 grid gap-2 sm:mt-5 sm:gap-3">
          <ActionButton
            icon={<FileUp className="h-5 w-5" />}
            label="Upload file or photo"
            description="PDF, screenshot, worksheet, email, or saved image"
            onClick={openUploadPicker}
          />
          <ActionButton
            icon={<Camera className="h-5 w-5" />}
            label="Take photo"
            description="Photograph the worksheet, price sheet, or dealer quote"
            onClick={openCameraPicker}
          />
          <ActionButton
            icon={<ClipboardPaste className="h-5 w-5" />}
            label="Paste quote text"
            description="Paste the dealer email, worksheet text, or offer details"
            onClick={openPasteFlow}
          />
          <button
            id="run-sample-teardown"
            type="button"
            onClick={runSampleTeardown}
            className="inline-flex min-h-11 w-full items-center justify-center gap-2 rounded-lg border border-[var(--border-soft)] bg-[var(--surface-ice)] px-4 py-2 text-sm font-semibold text-[var(--brand-navy)] transition hover:border-[var(--brand-teal)] hover:text-[var(--brand-teal)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[rgba(18,181,203,0.35)] sm:min-h-12 sm:py-3"
          >
            <PlayCircle className="h-5 w-5" />
            Run sample teardown
          </button>
        </div>

        <input
          ref={fileInputRef}
          id="public-audit-file-upload"
          type="file"
          accept={supportedFileAccept}
          onChange={(event) => handleFileChange(event, "upload")}
          className="sr-only"
          aria-describedby={errorMessage ? "audit-error" : "audit-file-help"}
        />
        <input
          ref={cameraInputRef}
          id="public-audit-camera-upload"
          type="file"
          accept={cameraAccept}
          capture="environment"
          onChange={(event) => handleFileChange(event, "camera")}
          className="sr-only"
          aria-describedby={errorMessage ? "audit-error" : "audit-file-help"}
        />

        <div className="mt-4 rounded-lg border border-[var(--border-soft)] bg-[var(--surface-ice)] px-4 py-3 sm:mt-5">
          <div className="flex items-start gap-3">
            <ShieldCheck className="mt-0.5 h-4 w-4 shrink-0 text-[var(--brand-teal)]" aria-hidden="true" />
            <div className="text-xs leading-6 text-[var(--brand-slate)]">
              <p className="font-semibold text-[var(--brand-navy)]">{quoteAuditCopy.privacyNote}</p>
              <p id="audit-file-help" className="mt-1">
                {quoteAuditCopy.acceptedFormats}
              </p>
            </div>
          </div>
        </div>

        {file ? (
          <div className="mt-4 rounded-lg border border-[rgba(34,197,94,0.24)] bg-emerald-50 px-4 py-3 text-sm leading-6 text-emerald-800">
            File ready. Tap Audit selected quote to start the teardown.
          </div>
        ) : null}

        <div className="mt-4 space-y-4 sm:mt-5">
          <label className="block space-y-2">
            <span className="text-sm font-medium text-[var(--brand-navy)]">Vehicle, optional</span>
            <input
              value={vehicleHint}
              onChange={(event) => setVehicleHint(event.target.value)}
              placeholder="Example: 2026 Lexus LX 600 Luxury"
              className={inputClassName}
              autoComplete="off"
            />
          </label>

          <div className={pasteIsActive || rawText ? "block" : "hidden"}>
            <label className="block space-y-2">
              <span className="text-sm font-medium text-[var(--brand-navy)]">
                Paste the dealer offer or email here
              </span>
              <textarea
                ref={pasteTextAreaRef}
                value={rawText}
                onChange={(event) => handleRawTextChange(event.target.value)}
                placeholder="Example: selling price, rebates, doc fee, add-ons, taxes, registration, dealer notes, or the full email from the salesperson."
                rows={8}
                className={`${inputClassName} min-h-[12rem] resize-y leading-7`}
                aria-describedby={errorMessage ? "audit-error" : "audit-paste-helper"}
              />
            </label>
            <p id="audit-paste-helper" className="mt-2 text-xs leading-6 text-[var(--brand-slate)]">
              {quoteAuditCopy.documentSafety}
            </p>
          </div>
        </div>

        {isSubmitting ? (
          <div
            className="mt-4 rounded-lg border border-[rgba(18,181,203,0.22)] bg-[rgba(234,246,248,0.72)] px-4 py-3 text-sm leading-6 text-[var(--brand-navy)]"
            aria-live="polite"
          >
            <div className="flex items-center gap-2 font-semibold">
              <Loader2 className="h-4 w-4 animate-spin text-[var(--brand-teal)]" />
              {currentProgressCopy}
            </div>
            {showSlowMessage ? (
              <p className="mt-2 text-[var(--brand-slate)]">{quoteAuditCopy.slowLoadingState}</p>
            ) : null}
            <button type="button" onClick={cancelPendingAudit} className="mt-2 font-semibold underline underline-offset-4">
              Cancel and keep input
            </button>
          </div>
        ) : null}

        {errorMessage ? (
          <div
            id="audit-error"
            className="mt-4 rounded-lg border border-[rgba(220,38,38,0.18)] bg-[rgba(239,68,68,0.08)] px-4 py-3 text-sm leading-6 text-[var(--red-deep)]"
            aria-live="polite"
          >
            <div className="flex items-start gap-2">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
              <div>
                <p>{errorMessage}</p>
                {savedAuditSessionId && !audit ? (
                  <button type="button" onClick={retrySavedAudit} className="mt-2 mr-4 font-semibold underline underline-offset-4">
                    Retry saved audit
                  </button>
                ) : null}
                {errorCode === "heic_unsupported" || errorCode === "network" || errorCode === "parse_failed" ? (
                  <button
                    type="button"
                    onClick={openPasteFlow}
                    className="mt-2 text-sm font-semibold text-[var(--brand-navy)] underline underline-offset-4"
                  >
                    Paste the offer text instead
                  </button>
                ) : null}
              </div>
            </div>
          </div>
        ) : null}

        <button
          type="submit"
          disabled={isSubmitting}
          className="mt-4 inline-flex min-h-12 w-full items-center justify-center gap-2 rounded-lg bg-[var(--brand-navy)] px-5 py-3 text-sm font-semibold text-white transition hover:bg-[var(--ink-ocean)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[rgba(15,23,42,0.32)] disabled:cursor-not-allowed disabled:opacity-55 sm:mt-5"
        >
          {isSubmitting ? <Loader2 className="h-4 w-4 animate-spin" /> : <ShieldCheck className="h-4 w-4" />}
          {rawText.trim() && !file ? "Audit pasted quote" : hasSelectedInput ? "Audit selected quote" : "Audit this quote"}
        </button>
      </form>

      <section
        id={isSampleResult ? "audit-sample-result" : undefined}
        className="rounded-lg border border-[var(--border-soft)] bg-[linear-gradient(180deg,rgba(255,255,255,0.97),rgba(239,250,251,0.97))] p-4 shadow-[0_20px_56px_rgba(15,23,42,0.06)] sm:p-6"
      >
        {audit ? (
          <AuditResult
            audit={audit}
            addOnTotal={addOnTotal}
            copyState={copyState}
            copyLinkState={copyLinkState}
            createWorkspaceHref={createWorkspaceHref}
            isSampleResult={isSampleResult}
            onCopyAuditLink={copyAuditLink}
            onCopyReply={copyReply}
            onReset={resetForAnotherQuote}
            onTrackCreateWorkspace={() =>
              trackGrowthEvent(growthEvents.AUDIT_CREATE_WORKSPACE_CLICK, eventProperties("result"))
            }
            onTrackStartAutopilot={() =>
              trackGrowthEvent(growthEvents.AUDIT_START_AUTOPILOT_CLICK, eventProperties("result"))
            }
          />
        ) : (
          <div className="flex h-full min-h-[20rem] flex-col justify-center rounded-lg border border-dashed border-[var(--border-soft)] bg-white/65 px-4 py-8 text-center sm:px-6">
            {isLoadingSavedAudit ? (
              <>
                <Loader2 className="mx-auto h-6 w-6 animate-spin text-[var(--brand-teal)]" />
                <p className="mt-4 text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
                  Restoring saved audit
                </p>
                <p className="mt-3 text-sm leading-7 text-[var(--brand-slate)]">
                  Reloading the saved quote teardown from the shareable audit link.
                </p>
              </>
            ) : (
              <>
                <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
                  What you get
                </p>
                <h2 className="mt-3 text-2xl font-semibold leading-tight text-[var(--brand-navy)] sm:text-3xl">
                  Clean OTD math before you create an account.
                </h2>
                <div className="mt-6 grid gap-3 text-left sm:grid-cols-3">
                  <EmptyStateCard
                    title="Evidence-backed totals"
                    body="Numbers map back to quote lines instead of a hand-wavy summary."
                  />
                  <EmptyStateCard
                    title="Fee flags"
                    body="Dealer-controlled add-ons, doc fees, rebates, and unclear charges are pulled forward."
                  />
                  <EmptyStateCard
                    title="Copyable reply"
                    body="Leave with the next calm written question to ask before you walk in."
                  />
                </div>
              </>
            )}
          </div>
        )}
      </section>

      {stickyCtaVisible ? (
        <div className="fixed inset-x-0 bottom-0 z-50 border-t border-[var(--border-soft)] bg-white/95 px-3 py-3 pb-[calc(0.75rem+env(safe-area-inset-bottom))] shadow-[0_-14px_34px_rgba(15,23,42,0.12)] backdrop-blur md:hidden">
          <div className="mx-auto grid max-w-md grid-cols-[1fr_auto] gap-2">
            <button
              type="button"
              onClick={openUploadPicker}
              className="inline-flex min-h-12 items-center justify-center gap-2 rounded-lg bg-[var(--brand-navy)] px-4 text-sm font-semibold text-white"
            >
              <FileUp className="h-4 w-4" />
              Upload quote
            </button>
            <button
              type="button"
              onClick={openPasteFlow}
              className="inline-flex min-h-12 items-center justify-center rounded-lg border border-[var(--border-soft)] bg-white px-4 text-sm font-semibold text-[var(--brand-navy)]"
            >
              Paste
            </button>
          </div>
        </div>
      ) : null}
    </div>
  );
}

function AuditResult({
  audit,
  addOnTotal,
  copyState,
  copyLinkState,
  createWorkspaceHref,
  isSampleResult,
  onCopyAuditLink,
  onCopyReply,
  onReset,
  onTrackCreateWorkspace,
  onTrackStartAutopilot,
}: {
  audit: PublicQuoteAuditResponse;
  addOnTotal: number;
  copyState: "idle" | "copied";
  copyLinkState: "idle" | "copied";
  createWorkspaceHref: string;
  isSampleResult: boolean;
  onCopyAuditLink: () => void;
  onCopyReply: () => void;
  onReset: () => void;
  onTrackCreateWorkspace: () => void;
  onTrackStartAutopilot: () => void;
}) {
  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
            {isSampleResult ? "Sample data · Not a real dealer quote" : "Audit result"}
          </p>
          <h2 className="mt-2 text-3xl font-semibold leading-tight text-[var(--brand-navy)]">
            Your clean OTD teardown is ready.
          </h2>
          {isSampleResult ? (
            <p className="mt-2 text-sm font-semibold leading-7 text-[var(--brand-navy)]">
              See how OTDZEN turns a messy quote into a clean OTD board.
            </p>
          ) : null}
          <p className="mt-2 text-sm font-medium text-[var(--brand-slate)]">
            {audit.vehicle_hint ?? "Dealer quote review"} · {formatSourceType(audit.source_type)}
          </p>
          <p className="mt-3 max-w-2xl text-sm leading-7 text-[var(--brand-slate)]">
            {audit.summary} {audit.next_step_recommendation}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <div className={confidenceBadgeClassName(audit.confidence.tier)}>
            Confidence {Math.round(audit.confidence.score * 100)}%
          </div>
          <div className={verdictBadgeClassName(audit.verdict)}>
            {audit.verdict === "clean_enough" ? <CheckCircle2 className="h-4 w-4" /> : <AlertTriangle className="h-4 w-4" />}
            {formatVerdictLabel(audit.verdict)}
          </div>
        </div>
      </div>

      {audit.confidence.tier === "low" ? (
        <Panel title="Low confidence parsing" tone="warning">
          <p className="text-sm leading-7 text-[var(--brand-slate)]">{quoteAuditCopy.lowConfidence}</p>
        </Panel>
      ) : null}

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
        <MetricCard
          label="Quoted total"
          value={formatMoney(audit.quoted_otd ?? audit.sale_price)}
          detail={audit.quoted_otd === null ? "Quoted price found, total unclear" : "Dealer-stated or evidence-backed"}
        />
        <MetricCard
          label="Clean OTD"
          value={formatMoney(audit.clean_otd)}
          detail={audit.clean_otd === null ? "Held until clarification" : "Comparable total"}
        />
        <MetricCard
          label="Add-ons surfaced"
          value={formatMoney(addOnTotal)}
          detail={`${audit.add_ons.length} item${audit.add_ons.length === 1 ? "" : "s"}`}
        />
        <MetricCard
          label="Unclear lines"
          value={String(audit.missing_lines.length)}
          detail={audit.missing_lines.length === 0 ? "No major gaps" : "Review before using reply"}
        />
        <MetricCard
          label="Confidence level"
          value={audit.confidence.tier}
          detail={`${Math.round(audit.confidence.score * 100)}% parse confidence`}
        />
      </div>

      <div className="grid gap-4 lg:grid-cols-[1.02fr_0.98fr]">
        <Panel title="Clean OTD breakdown">
          <DetailRow label="Sale price" value={formatMoney(audit.sale_price)} />
          <DetailRow label="Incentives" value={formatMoney(sumLineAmounts(audit.incentives))} />
          <DetailRow label="Doc fee" value={formatMoney(audit.totals.doc_fee)} />
          <DetailRow label="Tax" value={formatMoney(audit.taxes?.amount ?? audit.totals.tax)} />
          <DetailRow label="Registration" value={formatMoney(audit.registration?.amount ?? audit.totals.registration)} />
          <DetailRow label="Dealer-controlled add-ons" value={formatMoney(addOnTotal)} />
          <DetailRow label="Other fees" value={formatMoney(audit.totals.other_fees_total)} />
          <DetailRow label="Clean comparable OTD" value={formatMoney(audit.clean_otd)} />
        </Panel>

        <Panel title="Fee flags">
          {audit.suspicious_flags.length > 0 ? (
            <ul className="space-y-3">
              {audit.suspicious_flags.map((flag) => (
                <li key={`${flag.code}-${flag.title}`} className="rounded-lg bg-white/75 px-3 py-3">
                  <p className="text-sm font-semibold text-[var(--brand-navy)]">{flag.title}</p>
                  <p className="mt-1 text-sm leading-7 text-[var(--brand-slate)]">{flag.explanation}</p>
                  {flag.amount !== null ? (
                    <p className="mt-2 text-xs font-semibold uppercase tracking-[0.14em] text-[var(--brand-slate)]">
                      Amount {formatMoney(flag.amount)}
                    </p>
                  ) : null}
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm leading-7 text-[var(--brand-slate)]">
              No obvious dealer-controlled fee trap was detected in this quote.
            </p>
          )}
        </Panel>
      </div>

      <div className="grid gap-4 lg:grid-cols-[0.98fr_1.02fr]">
        <Panel title="Missing or unclear information">
          {audit.missing_lines.length > 0 ? (
            <div className="space-y-3">
              {audit.missing_lines.map((item) => (
                <div key={item.field} className="rounded-lg border border-[var(--border-soft)] bg-white/75 px-3 py-3">
                  <p className="text-sm font-semibold text-[var(--brand-navy)]">{item.field}</p>
                  <p className="mt-1 text-sm leading-7 text-[var(--brand-slate)]">{item.detail}</p>
                </div>
              ))}
            </div>
          ) : (
            <p className="text-sm leading-7 text-[var(--brand-slate)]">
              The quote includes the core pricing lines needed for a first comparison.
            </p>
          )}
          {audit.clarification ? (
            <div className="mt-4 rounded-lg border border-[rgba(245,158,11,0.24)] bg-[rgba(255,247,237,0.82)] px-4 py-4">
              <p className="text-sm font-semibold text-[var(--brand-navy)]">{audit.clarification.question}</p>
              <p className="mt-2 text-sm leading-7 text-[var(--brand-slate)]">
                {audit.clarification.why_it_matters}
              </p>
            </div>
          ) : null}
        </Panel>

        <Panel title="Ask for the clean number">
          <div className="rounded-lg bg-white/80 px-4 py-4">
            {audit.recommended_reply.subject ? (
              <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--brand-slate)]">
                {audit.recommended_reply.subject}
              </p>
            ) : null}
            <p className="mt-3 text-sm leading-7 text-[var(--brand-slate)]">{getReplyBody(audit)}</p>
          </div>
          <button
            type="button"
            onClick={onCopyReply}
            className="mt-3 inline-flex min-h-11 w-full items-center justify-center gap-2 rounded-lg border border-[var(--border-soft)] bg-white px-4 text-sm font-semibold text-[var(--brand-navy)] transition hover:border-[var(--brand-teal)] hover:text-[var(--brand-teal)] sm:w-auto"
          >
            <Copy className="h-4 w-4" />
            {copyState === "copied" ? "Copied" : "Copy dealer reply"}
          </button>
        </Panel>
      </div>

      <Panel title="Next best action">
        <p className="text-sm leading-7 text-[var(--brand-slate)]">
          {quoteAuditCopy.resultBridge} Nothing has been sent to a dealer yet.
        </p>
        <ul className="mt-3 grid gap-2 text-sm leading-6 text-[var(--brand-slate)] sm:grid-cols-3">
          <li>No subscription required.</li>
          <li>No dealer kickbacks.</li>
          <li>Buyer approval stays visible.</li>
        </ul>
        <div className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          <button
            type="button"
            onClick={onReset}
            className="inline-flex min-h-11 items-center justify-center gap-2 rounded-lg border border-[var(--border-soft)] bg-white px-4 text-sm font-semibold text-[var(--brand-navy)] transition hover:border-[var(--brand-teal)] hover:text-[var(--brand-teal)]"
          >
            <RefreshCcw className="h-4 w-4" />
            Upload another quote
          </button>
          <button
            type="button"
            onClick={onCopyAuditLink}
            disabled={!audit.audit_session_id}
            className="inline-flex min-h-11 items-center justify-center gap-2 rounded-lg border border-[var(--border-soft)] bg-white px-4 text-sm font-semibold text-[var(--brand-navy)] transition hover:border-[var(--brand-teal)] hover:text-[var(--brand-teal)] disabled:cursor-not-allowed disabled:opacity-50"
          >
            <Save className="h-4 w-4" />
            {copyLinkState === "copied" ? "Audit link copied" : "Save this audit"}
          </button>
          <Link
            href={createWorkspaceHref}
            onClick={onTrackCreateWorkspace}
            className="inline-flex min-h-11 items-center justify-center gap-2 rounded-lg bg-[var(--brand-navy)] px-4 text-sm font-semibold text-white transition hover:bg-[var(--ink-ocean)]"
          >
            Create workspace
            <ArrowRight className="h-4 w-4" />
          </Link>
          <Link
            href={createWorkspaceHref}
            onClick={onTrackStartAutopilot}
            className="inline-flex min-h-11 items-center justify-center gap-2 rounded-lg border border-[var(--border-soft)] bg-white px-4 text-sm font-semibold text-[var(--brand-navy)] transition hover:border-[var(--brand-teal)] hover:text-[var(--brand-teal)]"
          >
            Start Autopilot Buy when ready
          </Link>
        </div>
      </Panel>

      {audit.evidence.length > 0 ? (
        <details className="rounded-lg border border-[var(--border-soft)] bg-white/65 p-4">
          <summary className="cursor-pointer text-sm font-semibold text-[var(--brand-navy)]">
            Review evidence lines
          </summary>
          <ul className="mt-4 space-y-2 text-sm leading-7 text-[var(--brand-slate)]">
            {audit.evidence.map((item) => (
              <li key={item.id} className="rounded-lg bg-white/75 px-3 py-3">
                <p className="text-xs font-semibold uppercase tracking-[0.14em] text-[var(--brand-teal)]">
                  {humanizeField(item.field)}
                </p>
                <p className="mt-2 whitespace-pre-wrap">{item.snippet}</p>
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </div>
  );
}

function ActionButton({
  icon,
  label,
  description,
  onClick,
}: {
  icon: ReactNode;
  label: string;
  description: string;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="inline-flex min-h-12 w-full items-center gap-3 rounded-lg border border-[var(--border-soft)] bg-white px-3 py-2 text-left transition hover:border-[var(--brand-teal)] hover:bg-[var(--surface-ice)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[rgba(18,181,203,0.35)] sm:min-h-14 sm:px-4 sm:py-3"
    >
      <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-[rgba(18,181,203,0.1)] text-[var(--brand-teal)] sm:h-9 sm:w-9" aria-hidden="true">
        {icon}
      </span>
      <span className="min-w-0">
        <span className="block text-sm font-semibold text-[var(--brand-navy)]">{label}</span>
        <span className="mt-0.5 hidden text-xs leading-5 text-[var(--brand-slate)] sm:block">{description}</span>
      </span>
    </button>
  );
}

function MetricCard({
  label,
  value,
  detail,
}: {
  label: string;
  value: string;
  detail?: string;
}) {
  return (
    <div className="rounded-lg border border-[var(--border-soft)] bg-white px-4 py-4">
      <p className="text-[0.7rem] font-semibold uppercase tracking-[0.14em] text-[var(--brand-slate)]">
        {label}
      </p>
      <p className="mt-3 text-2xl font-semibold text-[var(--brand-navy)]">{value}</p>
      {detail ? <p className="mt-2 text-xs leading-5 text-[var(--brand-slate)]">{detail}</p> : null}
    </div>
  );
}

function Panel({
  title,
  children,
  tone = "default",
}: {
  title: string;
  children: ReactNode;
  tone?: "default" | "warning";
}) {
  return (
    <section
      className={`rounded-lg border p-4 ${
        tone === "warning"
          ? "border-[rgba(245,158,11,0.22)] bg-[rgba(255,247,237,0.82)]"
          : "border-[var(--border-soft)] bg-[rgba(255,255,255,0.72)]"
      }`}
    >
      <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--brand-slate)]">{title}</p>
      <div className="mt-4">{children}</div>
    </section>
  );
}

function DetailRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-center justify-between gap-4 border-b border-[rgba(148,163,184,0.18)] py-2 text-sm last:border-b-0">
      <span className="text-[var(--brand-slate)]">{label}</span>
      <span className="font-medium text-[var(--brand-navy)]">{value}</span>
    </div>
  );
}

function EmptyStateCard({ title, body }: { title: string; body: string }) {
  return (
    <div className="rounded-lg border border-[var(--border-soft)] bg-white px-4 py-4">
      <p className="text-sm font-semibold text-[var(--brand-navy)]">{title}</p>
      <p className="mt-2 text-sm leading-7 text-[var(--brand-slate)]">{body}</p>
    </div>
  );
}

function setErrorMessageForCode(code: SubmitErrorCode, fallback?: string) {
  if (fallback) {
    return fallback;
  }
  if (code === "unsupported_file") {
    return quoteAuditCopy.unsupportedFile;
  }
  if (code === "heic_unsupported") {
    return quoteAuditCopy.heicUnsupported;
  }
  if (code === "file_too_large") {
    return quoteAuditCopy.fileTooLarge;
  }
  if (code === "missing_content") {
    return quoteAuditCopy.missingContent;
  }
  if (code === "network") {
    return quoteAuditCopy.networkFailure;
  }
  return quoteAuditCopy.parseFailure;
}

function formatVerdictLabel(verdict: string) {
  if (verdict === "clean_enough") {
    return "Comparable";
  }
  if (verdict === "flagged") {
    return "Needs pushback";
  }
  return "Needs clarification";
}

function verdictBadgeClassName(verdict: string) {
  const base = "inline-flex items-center gap-2 rounded-full border px-4 py-2 text-sm font-semibold";
  if (verdict === "clean_enough") {
    return `${base} border-emerald-200 bg-emerald-50 text-emerald-700`;
  }
  if (verdict === "flagged") {
    return `${base} border-amber-200 bg-amber-50 text-amber-700`;
  }
  return `${base} border-rose-200 bg-rose-50 text-rose-700`;
}

function confidenceBadgeClassName(tier: string) {
  const base = "inline-flex items-center rounded-full border px-3 py-2 text-xs font-semibold uppercase tracking-[0.14em]";
  if (tier === "high") {
    return `${base} border-emerald-200 bg-emerald-50 text-emerald-700`;
  }
  if (tier === "medium") {
    return `${base} border-sky-200 bg-sky-50 text-sky-700`;
  }
  return `${base} border-amber-200 bg-amber-50 text-amber-700`;
}

function formatMoney(value: number | null | undefined) {
  if (value === null || value === undefined) {
    return "--";
  }
  return `$${value.toLocaleString()}`;
}

function sumLineAmounts(lines: PublicAuditLineItem[]) {
  return lines.reduce((total, line) => total + (line.amount ?? 0), 0);
}

function humanizeField(field: string) {
  return field.replaceAll("_", " ");
}

function formatSourceType(sourceType: string) {
  if (sourceType === "sample") {
    return "Sample data";
  }
  if (sourceType === "pdf") {
    return "PDF upload";
  }
  if (sourceType === "image") {
    return "Screenshot or image";
  }
  if (sourceType === "email") {
    return "Dealer email";
  }
  if (sourceType === "html") {
    return "HTML source";
  }
  return "Pasted text";
}

function getAuditInputType(rawText: string, file: File | null) {
  if (rawText && file) {
    return "mixed";
  }
  if (file) {
    return "file";
  }
  return "paste";
}

function getReplyBody(audit: PublicQuoteAuditResponse) {
  return audit.copyable_reply_body || audit.recommended_reply.body || replyBody;
}

function validateSelectedFile(file: File): { code: FileValidationCode; message: string } | null {
  if (isHeicFile(file)) {
    return { code: "heic_unsupported", message: quoteAuditCopy.heicUnsupported };
  }
  if (file.size > maxClientUploadBytes) {
    return { code: "file_too_large", message: quoteAuditCopy.fileTooLarge };
  }
  if (getFileTypeCategory(file) === "unknown") {
    return { code: "unsupported_file", message: quoteAuditCopy.unsupportedFile };
  }
  return null;
}

function isHeicFile(file: File) {
  const fileType = file.type.toLowerCase();
  const fileName = file.name.toLowerCase();
  return fileType.includes("heic") || fileType.includes("heif") || fileName.endsWith(".heic") || fileName.endsWith(".heif");
}

function getFileTypeCategory(file: File | null) {
  if (!file) {
    return undefined;
  }
  const fileType = file.type.toLowerCase();
  const fileName = file.name.toLowerCase();
  if (fileType === "application/pdf" || fileName.endsWith(".pdf")) {
    return "pdf";
  }
  if (fileType.startsWith("image/") || /\.(png|jpe?g|webp)$/i.test(fileName)) {
    return "image";
  }
  if (fileType === "message/rfc822" || fileName.endsWith(".eml")) {
    return "email";
  }
  if (fileType === "text/html" || fileName.endsWith(".html") || fileName.endsWith(".htm")) {
    return "html";
  }
  if (fileType.startsWith("text/") || /\.(txt|csv|md|log)$/i.test(fileName)) {
    return "text";
  }
  return "unknown";
}

function getFileSizeBucket(file: File | null) {
  if (!file) {
    return undefined;
  }
  if (file.size < 2 * 1024 * 1024) {
    return "<2mb";
  }
  if (file.size <= maxClientUploadBytes) {
    return "2-10mb";
  }
  return ">10mb";
}

function getConfidenceBucket(tier: string | null | undefined) {
  if (tier === "high" || tier === "medium" || tier === "low") {
    return tier;
  }
  return "unknown";
}

function getDeviceCategory() {
  if (typeof window === "undefined") {
    return "unknown";
  }
  return window.innerWidth < 768 ? "mobile" : window.innerWidth < 1024 ? "tablet" : "desktop";
}

function getViewportBucket() {
  if (typeof window === "undefined") {
    return "unknown";
  }
  const width = window.innerWidth;
  if (width <= 360) {
    return "360";
  }
  if (width <= 375) {
    return "375";
  }
  if (width <= 390) {
    return "390";
  }
  if (width <= 414) {
    return "414";
  }
  if (width <= 430) {
    return "430";
  }
  if (width < 768) {
    return "mobile-wide";
  }
  return "desktop";
}

function getSafeTrafficProperties(searchParams: { get(name: string): string | null }): GrowthEventProperties {
  const properties: GrowthEventProperties = {};
  for (const key of ["utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term", "fbclid"] as const) {
    const value = searchParams.get(key);
    if (value) {
      properties[key] = value.slice(0, 160);
    }
  }
  return properties;
}

function getSubmitErrorFromResponse(
  status: number,
  payload: PublicQuoteAuditResponse | { detail?: string } | null,
): { code: SubmitErrorCode; message: string } {
  const detailValue = (payload as { detail?: unknown } | null)?.detail;
  const detail = typeof detailValue === "string" ? detailValue.toLowerCase() : "";
  if (status === 413) {
    return { code: "file_too_large", message: quoteAuditCopy.fileTooLarge };
  }
  if (detail.includes("file type") || detail.includes("unsupported")) {
    return { code: "unsupported_file", message: quoteAuditCopy.unsupportedFile };
  }
  if (detail.includes("empty") || detail.includes("paste quote text")) {
    return { code: "missing_content", message: quoteAuditCopy.missingContent };
  }
  return { code: "parse_failed", message: quoteAuditCopy.parseFailure };
}

const inputClassName =
  "w-full rounded-lg border border-[var(--border-soft)] bg-[var(--surface-ice)] px-4 py-3 text-[var(--brand-navy)] transition focus:border-[rgba(18,181,203,0.4)] focus:outline-none focus:ring-2 focus:ring-[rgba(18,181,203,0.14)]";
