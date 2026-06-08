"use client";

import { useEffect, useState } from "react";
import { CheckCircle2, CircleAlert, IdCard, Loader2, MessageSquareText, ShieldCheck } from "lucide-react";
import LocalTimestamp from "@/components/LocalTimestamp";
import { getApiUrl } from "@/lib/api";
import type {
  AutopilotActivationCheckoutRecord,
  AutopilotAuthorizationRecord,
  AutopilotDealerTargetSetReviewRecord,
  AutopilotIdentityGateRecord,
  AutopilotPaymentGateRecord,
  AutopilotReadinessRecord,
  AutopilotTargetEnvelopeReviewRecord,
  StripeIdentityStatusRecord,
} from "@/lib/types";

type ApiErrorPayload = { detail?: string };

export default function AutopilotReadinessPanel({
  requestId,
  initialReadiness,
  initialAuthorization,
  initialTargetSetReview,
  initialTargetEnvelopeReview,
  initialWalkAwayOtd,
  initialTargetOtd,
}: {
  requestId: number;
  initialReadiness: AutopilotReadinessRecord | null;
  initialAuthorization: AutopilotAuthorizationRecord | null;
  initialTargetSetReview: AutopilotDealerTargetSetReviewRecord | null;
  initialTargetEnvelopeReview: AutopilotTargetEnvelopeReviewRecord | null;
  initialWalkAwayOtd?: number | null;
  initialTargetOtd?: number | null;
}) {
  const [readiness, setReadiness] = useState(initialReadiness);
  const [authorization, setAuthorization] = useState(initialAuthorization);
  const [targetSetReview, setTargetSetReview] = useState(initialTargetSetReview);
  const [targetEnvelopeReview, setTargetEnvelopeReview] = useState(initialTargetEnvelopeReview);
  const [isRequesting, setIsRequesting] = useState(false);
  const [authorizationAction, setAuthorizationAction] = useState<"approve" | "reject" | null>(null);
  const [targetSetAction, setTargetSetAction] = useState<"approve" | "reject" | null>(null);
  const [targetEnvelopeAction, setTargetEnvelopeAction] = useState<"approve" | "reject" | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [paymentGateState, setPaymentGateState] = useState<AutopilotPaymentGateRecord | null>(
    asPaymentGate(initialReadiness?.activation?.payment_gate),
  );
  const [identityGateState, setIdentityGateState] = useState<AutopilotIdentityGateRecord | null>(
    asIdentityGate(initialReadiness?.activation?.identity_gate),
  );
  const [isLoadingIdentityGate, setIsLoadingIdentityGate] = useState(false);
  const [isStartingPayment, setIsStartingPayment] = useState(false);

  const [walkAwayOtd, setWalkAwayOtd] = useState<string>(
    initialWalkAwayOtd !== null && initialWalkAwayOtd !== undefined
      ? String(initialWalkAwayOtd)
      : stringifyMoneyInput(checklistMoneyValue(initialReadiness, "walkaway_otd"))
  );
  const [targetOtd, setTargetOtd] = useState<string>(
    initialTargetOtd !== null && initialTargetOtd !== undefined
      ? String(initialTargetOtd)
      : stringifyMoneyInput(checklistMoneyValue(initialReadiness, "target_otd"))
  );
  const [isEditingWalkaway, setIsEditingWalkaway] = useState(false);
  const [isEditingTarget, setIsEditingTarget] = useState(false);
  const [isUpdatingField, setIsUpdatingField] = useState(false);
  const [fieldError, setFieldError] = useState<string | null>(null);

  async function handleUpdateField(fieldName: "walk_away_otd" | "target_otd", value: string) {
    const parsed = parseFloat(value);
    if (isNaN(parsed) || parsed <= 0) {
      setFieldError("Please enter a valid price greater than 0.");
      return;
    }

    const currentTarget = parseFloat(targetOtd);
    const currentWalkAway = parseFloat(walkAwayOtd);

    if (fieldName === "walk_away_otd" && !isNaN(currentTarget) && parsed < currentTarget) {
      setFieldError("Walk-away OTD must be greater than or equal to Target OTD.");
      return;
    }
    if (fieldName === "target_otd" && !isNaN(currentWalkAway) && parsed > currentWalkAway) {
      setFieldError("Target OTD must be less than or equal to Walk-away OTD.");
      return;
    }

    setIsUpdatingField(true);
    setFieldError(null);

    try {
      const response = await fetch(getApiUrl(`/api/vehicle-requests/${requestId}`), {
        method: "PATCH",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          [fieldName]: parsed,
        }),
      });

      if (!response.ok) {
        const payload = (await response.json().catch(() => null)) as ApiErrorPayload | null;
        setFieldError(payload?.detail ?? `Failed to update ${fieldName === "walk_away_otd" ? "walk-away" : "target"} price.`);
        return;
      }

      const readinessRes = await fetch(getApiUrl(`/api/vehicle-requests/${requestId}/autopilot-readiness`));
      if (readinessRes.ok) {
        const readinessData = await readinessRes.json() as AutopilotReadinessRecord;
        setReadiness(readinessData);
        setPaymentGateState(asPaymentGate(readinessData.activation?.payment_gate));
        setIdentityGateState(asIdentityGate(readinessData.activation?.identity_gate));
      }

      if (fieldName === "walk_away_otd") {
        setIsEditingWalkaway(false);
      } else {
        setIsEditingTarget(false);
      }

      window.location.reload();
    } catch (err) {
      console.error(err);
      setFieldError("A network error occurred while updating the price.");
    } finally {
      setIsUpdatingField(false);
    }
  }

  const isReady = readiness?.ready === true;
  const activation = readiness?.activation ?? null;
  const isRequested = readiness?.activation_requested === true || Boolean(activation) || readiness?.status === "requested";
  const paymentGate = paymentGateState ?? asPaymentGate(activation?.payment_gate);
  const identityGate = identityGateState ?? asIdentityGate(activation?.identity_gate);
  const missingItems = readiness?.checklist.filter((item) => item.required && item.status !== "complete") ?? [];
  const warnings = readiness?.warnings ?? [];
  const targetDisplayOtd = checklistMoneyValue(readiness, "target_otd") ?? asNumber(initialTargetOtd);
  const walkAwayDisplayOtd = checklistMoneyValue(readiness, "walkaway_otd") ?? asNumber(initialWalkAwayOtd);

  useEffect(() => {
    if (!isRequested) {
      return;
    }
    void refreshIdentityGate();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isRequested, requestId]);

  async function refreshIdentityGate() {
    setIsLoadingIdentityGate(true);
    try {
      const response = await fetch(getApiUrl(`/api/identity/status?vehicle_request_id=${requestId}`), {
        credentials: "same-origin",
      });
      if (response.ok) {
        const payload = (await response.json()) as StripeIdentityStatusRecord;
        setIdentityGateState(payload.identity_gate);
      }
    } catch (error) {
      console.error(error);
    } finally {
      setIsLoadingIdentityGate(false);
    }
  }

  async function requestAutopilot() {
    if (!readiness || !isReady || isRequested) {
      return;
    }

    setIsRequesting(true);
    setStatusMessage(null);

    try {
      const response = await fetch(getApiUrl(`/api/vehicle-requests/${requestId}/request-autopilot`), {
        method: "POST",
        headers: { "content-type": "application/json" },
      });
      const payload = (await response.json().catch(() => null)) as AutopilotReadinessRecord | ApiErrorPayload | null;
      if (!response.ok || !payload || isApiErrorPayload(payload)) {
        setStatusMessage((isApiErrorPayload(payload) ? payload.detail : null) ?? "Could not record Autopilot intent.");
        return;
      }

      setReadiness(payload);
      setPaymentGateState(asPaymentGate(payload.activation?.payment_gate));
      setIdentityGateState(asIdentityGate(payload.activation?.identity_gate));
      setStatusMessage(
        payload.activation_requested
          ? "Autopilot intent recorded. No dealer outreach has started from this action."
          : payload.recommended_next_action,
      );
    } catch (error) {
      console.error(error);
      setStatusMessage("Could not record Autopilot intent.");
    } finally {
      setIsRequesting(false);
    }
  }

  async function decideAuthorization(action: "approve" | "reject") {
    if (!authorization || authorization.authorization_status !== "pending_buyer_authorization") {
      return;
    }

    setAuthorizationAction(action);
    setStatusMessage(null);

    try {
      const response = await fetch(getApiUrl(`/api/vehicle-requests/${requestId}/autopilot-authorization/${action}`), {
        method: "POST",
        headers: { "content-type": "application/json" },
      });
      const payload = (await response.json().catch(() => null)) as AutopilotAuthorizationRecord | ApiErrorPayload | null;
      if (!response.ok || !payload || isApiErrorPayload(payload)) {
        setStatusMessage((isApiErrorPayload(payload) ? payload.detail : null) ?? "Could not record Autopilot authorization decision.");
        return;
      }

      setAuthorization(payload);
      setStatusMessage(
        action === "approve"
          ? "Autopilot authorization approved. No dealer outreach was started by this approval."
          : "Autopilot authorization is on hold. No dealer outreach was started.",
      );
    } catch (error) {
      console.error(error);
      setStatusMessage("Could not record Autopilot authorization decision.");
    } finally {
      setAuthorizationAction(null);
    }
  }

  async function decideTargetSetReview(action: "approve" | "reject") {
    if (!targetSetReview || targetSetReview.review_status !== "pending_buyer") {
      return;
    }

    setTargetSetAction(action);
    setStatusMessage(null);

    try {
      const response = await fetch(getApiUrl(`/api/vehicle-requests/${requestId}/autopilot-target-set-review/${action}`), {
        method: "POST",
        headers: { "content-type": "application/json" },
      });
      const payload = (await response.json().catch(() => null)) as AutopilotDealerTargetSetReviewRecord | ApiErrorPayload | null;
      if (!response.ok || !payload || isApiErrorPayload(payload)) {
        setStatusMessage((isApiErrorPayload(payload) ? payload.detail : null) ?? "Could not record dealer target review decision.");
        return;
      }

      setTargetSetReview(payload);
      setStatusMessage(
        action === "approve"
          ? "Dealer target set approved for a future policy-checked step only. No outreach was started."
          : "Dealer target set is on hold. No outreach was started.",
      );
    } catch (error) {
      console.error(error);
      setStatusMessage("Could not record dealer target review decision.");
    } finally {
      setTargetSetAction(null);
    }
  }

  async function decideTargetEnvelopeReview(action: "approve" | "reject") {
    if (!targetEnvelopeReview || targetEnvelopeReview.review_status !== "pending_buyer") {
      return;
    }

    setTargetEnvelopeAction(action);
    setStatusMessage(null);

    try {
      const response = await fetch(getApiUrl(`/api/vehicle-requests/${requestId}/autopilot-target-envelope-review/${action}`), {
        method: "POST",
        headers: { "content-type": "application/json" },
      });
      const payload = (await response.json().catch(() => null)) as AutopilotTargetEnvelopeReviewRecord | ApiErrorPayload | null;
      if (!response.ok || !payload || isApiErrorPayload(payload)) {
        setStatusMessage((isApiErrorPayload(payload) ? payload.detail : null) ?? "Could not record message-preview review decision.");
        return;
      }

      setTargetEnvelopeReview(payload);
      setStatusMessage(
        action === "approve"
          ? "Message previews approved for a future policy-checked step only. No outreach was started."
          : "Message previews are on hold. No outreach was started.",
      );
    } catch (error) {
      console.error(error);
      setStatusMessage("Could not record message-preview review decision.");
    } finally {
      setTargetEnvelopeAction(null);
    }
  }

  async function startAutopilotPayment() {
    if (!activation || !paymentGate?.checkout_available) {
      return;
    }

    setIsStartingPayment(true);
    setStatusMessage(null);

    try {
      const response = await fetch(getApiUrl(`/api/vehicle-requests/${requestId}/autopilot-payment-gate/checkout`), {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({}),
      });
      const payload = (await response.json().catch(() => null)) as AutopilotActivationCheckoutRecord | ApiErrorPayload | null;
      if (!response.ok || !payload || isApiErrorPayload(payload)) {
        setStatusMessage((isApiErrorPayload(payload) ? payload.detail : null) ?? "Could not start Autopilot beta activation.");
        return;
      }

      setPaymentGateState(payload.payment_gate);
      if (payload.checkout_url) {
        window.location.assign(payload.checkout_url);
        return;
      }
      setStatusMessage(
        payload.blocked_reasons.length > 0
          ? payload.blocked_reasons[0]
          : "Autopilot beta activation is not available yet.",
      );
    } catch (error) {
      console.error(error);
      setStatusMessage("Could not start Autopilot beta activation.");
    } finally {
      setIsStartingPayment(false);
    }
  }

  return (
    <section className="rounded-[1.15rem] border border-[var(--border-soft)] bg-white p-4 shadow-[0_1px_2px_rgba(15,23,42,0.05)] sm:rounded-[1.35rem] sm:p-6">
      <div className="flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between">
        <div className="flex items-start gap-3">
          <div className="rounded-xl bg-[var(--brand-teal)]/10 p-3 text-[var(--brand-teal)]">
            <ShieldCheck className="h-5 w-5" />
          </div>
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.2em] text-[var(--brand-teal)]">
              Autopilot readiness
            </p>
            <h2 className="mt-1 text-xl font-semibold text-[var(--brand-navy)] sm:text-2xl">
              {isRequested ? "Autopilot activation requested" : isReady ? "Ready for buyer intent" : "Complete missing items"}
            </h2>
            <div className="mt-3 space-y-1 text-sm leading-6 text-[var(--brand-slate)]">
              <p>Autopilot has not contacted dealers yet.</p>
              <p>You stay in control.</p>
              <p>No subscription is required to record intent, and OTDZEN does not take dealer kickbacks.</p>
              <p>Nothing involving money, credit, title, trade, deposit, contract, or signature happens without your approval.</p>
            </div>
          </div>
        </div>
        <span className={statusBadgeClassName(readiness?.status)}>
          {readiness ? formatStatusLabel(readiness.status) : "Unavailable"}
        </span>
      </div>

      {readiness ? (
        <>
          <div className="mt-5 grid gap-3 md:grid-cols-2 xl:grid-cols-5">
            {readiness.checklist.map((item) => (
              <div key={item.key} className="rounded-xl border border-[var(--border-soft)] bg-[#f8fafc] p-3 flex flex-col justify-between min-h-[9rem]">
                <div>
                  <div className="flex items-center gap-2">
                    {item.status === "complete" ? (
                      <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
                    ) : (
                      <CircleAlert className="h-4 w-4 shrink-0 text-amber-600" />
                    )}
                    <p className="text-sm font-semibold text-[var(--brand-navy)]">{item.label}</p>
                  </div>
                  <p className="mt-2 text-xs leading-5 text-[var(--brand-slate)]">{item.message}</p>
                </div>

                {item.key === "walkaway_otd" && (
                  <div className="mt-3 pt-2 border-t border-[var(--border-soft)]">
                    {isEditingWalkaway ? (
                      <div className="flex flex-col gap-1.5">
                        <input
                          type="number"
                          value={walkAwayOtd}
                          onChange={(e) => setWalkAwayOtd(e.target.value)}
                          placeholder="e.g. 42500"
                          disabled={isUpdatingField}
                          className="w-full rounded-lg border border-[var(--border-soft)] bg-white px-2 py-1 text-xs text-[var(--brand-navy)] focus:outline-none focus:ring-1 focus:ring-[var(--brand-teal)]"
                        />
                        <div className="flex gap-2">
                          <button
                            type="button"
                            onClick={() => handleUpdateField("walk_away_otd", walkAwayOtd)}
                            disabled={isUpdatingField}
                            className="rounded bg-[var(--brand-navy)] px-2 py-1 text-[10px] font-semibold text-white hover:bg-[#17233a]"
                          >
                            Save
                          </button>
                          <button
                            type="button"
                            onClick={() => setIsEditingWalkaway(false)}
                            disabled={isUpdatingField}
                            className="rounded border border-[var(--border-soft)] px-2 py-1 text-[10px] font-semibold text-[var(--brand-slate)] hover:bg-white"
                          >
                            Cancel
                          </button>
                        </div>
                        {fieldError && <p className="text-[10px] font-medium text-rose-600">{fieldError}</p>}
                      </div>
                    ) : (
                      <div className="flex items-center justify-between text-xs">
                        <span className="font-medium text-[var(--brand-slate)]">
                          {formatMoney(walkAwayDisplayOtd)}
                        </span>
                        <button
                          type="button"
                          onClick={() => {
                            setWalkAwayOtd(stringifyMoneyInput(walkAwayDisplayOtd));
                            setIsEditingWalkaway(true);
                            setFieldError(null);
                          }}
                          className="text-[var(--brand-teal)] hover:underline font-semibold"
                        >
                          {walkAwayDisplayOtd !== null ? "Edit" : "Set price"}
                        </button>
                      </div>
                    )}
                  </div>
                )}

                {item.key === "target_otd" && (
                  <div className="mt-3 pt-2 border-t border-[var(--border-soft)]">
                    {isEditingTarget ? (
                      <div className="flex flex-col gap-1.5">
                        <input
                          type="number"
                          value={targetOtd}
                          onChange={(e) => setTargetOtd(e.target.value)}
                          placeholder="e.g. 41000"
                          disabled={isUpdatingField}
                          className="w-full rounded-lg border border-[var(--border-soft)] bg-white px-2 py-1 text-xs text-[var(--brand-navy)] focus:outline-none focus:ring-1 focus:ring-[var(--brand-teal)]"
                        />
                        <div className="flex gap-2">
                          <button
                            type="button"
                            onClick={() => handleUpdateField("target_otd", targetOtd)}
                            disabled={isUpdatingField}
                            className="rounded bg-[var(--brand-navy)] px-2 py-1 text-[10px] font-semibold text-white hover:bg-[#17233a]"
                          >
                            Save
                          </button>
                          <button
                            type="button"
                            onClick={() => setIsEditingTarget(false)}
                            disabled={isUpdatingField}
                            className="rounded border border-[var(--border-soft)] px-2 py-1 text-[10px] font-semibold text-[var(--brand-slate)] hover:bg-white"
                          >
                            Cancel
                          </button>
                        </div>
                        {fieldError && <p className="text-[10px] font-medium text-rose-600">{fieldError}</p>}
                      </div>
                    ) : (
                      <div className="flex items-center justify-between text-xs">
                        <span className="font-medium text-[var(--brand-slate)]">
                          {formatMoney(targetDisplayOtd)}
                        </span>
                        <button
                          type="button"
                          onClick={() => {
                            setTargetOtd(stringifyMoneyInput(targetDisplayOtd));
                            setIsEditingTarget(true);
                            setFieldError(null);
                          }}
                          className="text-[var(--brand-teal)] hover:underline font-semibold"
                        >
                          {targetDisplayOtd !== null ? "Edit" : "Set price"}
                        </button>
                      </div>
                    )}
                  </div>
                )}
              </div>
            ))}
          </div>

          {missingItems.length > 0 ? (
            <div className="mt-4 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
              <p className="font-semibold">Missing before activation</p>
              <ul className="mt-2 space-y-1">
                {missingItems.map((item) => (
                  <li key={item.key}>{item.message}</li>
                ))}
              </ul>
            </div>
          ) : null}

          {warnings.length > 0 ? (
            <div className="mt-4 rounded-xl border border-[var(--border-soft)] bg-[#f8fafc] px-4 py-3 text-sm text-[var(--brand-slate)]">
              <p className="font-semibold text-[var(--brand-navy)]">Review notes</p>
              <ul className="mt-2 space-y-1">
                {warnings.map((warning) => (
                  <li key={warning}>{warning}</li>
                ))}
              </ul>
            </div>
          ) : null}

          {activation ? (
            <div className="mt-4 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-800">
              <p className="font-semibold">Activation queue status: {formatStatusLabel(activation.status)}</p>
              <p className="mt-1 leading-6">
                Your request is queued for automated policy review. No dealer email, webform, SMS, call, live chat, or contact
                discovery has started from this action.
              </p>
            </div>
          ) : null}

          {activation && paymentGate ? (
            <AutopilotPaymentGatePanel
              paymentGate={paymentGate}
              isStartingPayment={isStartingPayment}
              onStart={startAutopilotPayment}
            />
          ) : null}

          {activation ? (
            <AutopilotIdentityGatePanel
              requestId={requestId}
              identityGate={identityGate}
              isLoading={isLoadingIdentityGate}
            />
          ) : null}

          {authorization ? (
            <AutopilotAuthorizationPanel
              authorization={authorization}
              busyAction={authorizationAction}
              onDecide={decideAuthorization}
            />
          ) : null}

          {targetSetReview && targetSetReview.review_status !== "not_available" ? (
            <AutopilotTargetSetReviewPanel
              review={targetSetReview}
              busyAction={targetSetAction}
              onDecide={decideTargetSetReview}
            />
          ) : null}

          {targetEnvelopeReview && targetEnvelopeReview.review_status !== "not_available" ? (
            <AutopilotTargetEnvelopeReviewPanel
              review={targetEnvelopeReview}
              busyAction={targetEnvelopeAction}
              onDecide={decideTargetEnvelopeReview}
            />
          ) : null}

          <div className="mt-5 flex flex-col gap-3 border-t border-[var(--border-soft)] pt-4 md:flex-row md:items-center md:justify-between">
            <p className="text-sm leading-6 text-[var(--brand-slate)]">{readiness.recommended_next_action}</p>
            <button
              type="button"
              onClick={requestAutopilot}
              disabled={!isReady || isRequested || isRequesting}
              className="inline-flex shrink-0 items-center justify-center gap-2 rounded-xl border border-[var(--brand-navy)] bg-[var(--brand-navy)] px-4 py-3 text-sm font-semibold text-white transition hover:bg-[#17233a] disabled:cursor-not-allowed disabled:opacity-50"
            >
              {isRequesting ? <Loader2 className="h-4 w-4 animate-spin" /> : <ShieldCheck className="h-4 w-4" />}
              {isRequested ? "Autopilot activation requested" : isReady ? "Request Autopilot activation" : "Complete missing items"}
            </button>
          </div>
        </>
      ) : (
        <div className="mt-5 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
          Autopilot readiness could not be loaded. Review the request details, then refresh this page.
        </div>
      )}

      {statusMessage ? (
        <div className="mt-4 rounded-xl border border-[var(--border-soft)] bg-[#f8fafc] px-4 py-3 text-sm text-[var(--brand-slate)]">
          {statusMessage}
        </div>
      ) : null}
    </section>
  );
}

function AutopilotPaymentGatePanel({
  paymentGate,
  isStartingPayment,
  onStart,
}: {
  paymentGate: AutopilotPaymentGateRecord;
  isStartingPayment: boolean;
  onStart: () => void;
}) {
  const copy = asStringArray(asRecord(paymentGate.policy_summary).buyer_copy);
  const statusClassName = paymentGate.eligible_for_live_outreach
    ? "border-emerald-200 bg-emerald-50 text-emerald-700"
    : paymentGate.checkout_available
      ? "border-[var(--brand-teal)]/25 bg-[var(--brand-teal)]/10 text-[var(--brand-teal)]"
      : "border-amber-200 bg-amber-50 text-amber-700";

  return (
    <div className="mt-4 rounded-xl border border-[var(--brand-teal)]/25 bg-[#f8fafc] p-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <p className="text-sm font-semibold text-[var(--brand-navy)]">Founding Autopilot Beta</p>
          <p className="mt-1 text-sm leading-6 text-[var(--brand-slate)]">
            Activation gate: {paymentGate.amount_label ?? "Not configured"} · {paymentGate.label}
          </p>
        </div>
        <span className={`inline-flex shrink-0 rounded-full border px-3 py-1 text-xs font-semibold ${statusClassName}`}>
          {paymentGate.label}
        </span>
      </div>
      <div className="mt-3 space-y-1 text-sm leading-6 text-[var(--brand-slate)]">
        {(copy.length > 0
          ? copy
          : [
              "Autopilot Beta is live dealer outreach, not a guaranteed quote service.",
              "We only contact dealers after you approve the dealer set and message scope.",
              "Your activation payment keeps the system from being used casually and helps cover live outreach costs.",
              "If no verified dealer response or quote is received within the beta window, OTDZEN will apply the posted refund or credit policy.",
              "Money, credit, title, trade, deposit, contract, and signature steps always require your separate approval.",
            ]
        ).map((line) => (
          <p key={line}>{line}</p>
        ))}
      </div>
      <div className="mt-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <p className="text-xs leading-5 text-[var(--brand-slate)]">
          Refund or credit review window: {paymentGate.refund_or_credit_window_hours ?? 72} hours.
          {paymentGate.refund_or_credit_window_ends_at ? (
            <>
              {" "}Review after{" "}
              <LocalTimestamp value={paymentGate.refund_or_credit_window_ends_at} fallback="deadline pending" />.
            </>
          ) : null}
          {paymentGate.refund_credit_eligibility_status !== "not_evaluated" ? (
            <> Status: {paymentGate.refund_credit_eligibility_status.replaceAll("_", " ")}.</>
          ) : null}
        </p>
        <button
          type="button"
          onClick={onStart}
          disabled={!paymentGate.checkout_available || isStartingPayment}
          className="inline-flex items-center justify-center gap-2 rounded-xl border border-[var(--brand-navy)] bg-[var(--brand-navy)] px-4 py-3 text-sm font-semibold text-white transition hover:bg-[#17233a] disabled:cursor-not-allowed disabled:opacity-50"
        >
          {isStartingPayment ? <Loader2 className="h-4 w-4 animate-spin" /> : <ShieldCheck className="h-4 w-4" />}
          {paymentGate.eligible_for_live_outreach
            ? "Activation complete"
            : paymentGate.checkout_available
              ? "Start beta activation"
              : "Stripe activation disabled until beta opens"}
        </button>
      </div>
    </div>
  );
}

function AutopilotIdentityGatePanel({
  requestId,
  identityGate,
  isLoading,
}: {
  requestId: number;
  identityGate: AutopilotIdentityGateRecord | null;
  isLoading: boolean;
}) {
  if (!identityGate) {
    return (
      <div className="mt-4 rounded-xl border border-[var(--border-soft)] bg-[#f8fafc] p-4 text-sm text-[var(--brand-slate)]">
        {isLoading ? "Loading Identity gate..." : "Identity gate status is not available yet."}
      </div>
    );
  }

  const rows = [
    {
      key: "identity",
      label: "Identity",
      value: identityGate.label,
      complete: identityGate.identity_status === "verified",
      icon: <IdCard className="h-4 w-4" />,
    },
    {
      key: "email",
      label: "Email",
      value: identityGate.email_verified ? "Verified" : "Pending",
      complete: identityGate.email_verified,
      icon: <ShieldCheck className="h-4 w-4" />,
    },
    {
      key: "phone",
      label: "Phone",
      value: identityGate.phone_verified ? "Verified" : "Pending",
      complete: identityGate.phone_verified,
      icon: <ShieldCheck className="h-4 w-4" />,
    },
    {
      key: "sms",
      label: "SMS",
      value: formatStatusLabel(identityGate.sms_consent_status),
      complete: identityGate.sms_consent_decided,
      icon: <MessageSquareText className="h-4 w-4" />,
    },
  ];
  const badgeClassName = identityGate.autopilot_activation_allowed
    ? "border-emerald-200 bg-emerald-50 text-emerald-700"
    : "border-amber-200 bg-amber-50 text-amber-700";

  return (
    <div className="mt-4 rounded-xl border border-[var(--border-soft)] bg-[#f8fafc] p-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <p className="text-sm font-semibold text-[var(--brand-navy)]">Identity and SMS gate</p>
          <p className="mt-1 text-sm leading-6 text-[var(--brand-slate)]">
            Live dealer outreach remains blocked until Identity verification and SMS preference are recorded.
          </p>
        </div>
        <span className={`inline-flex shrink-0 rounded-full border px-3 py-1 text-xs font-semibold ${badgeClassName}`}>
          {identityGate.autopilot_activation_allowed ? "Gate complete" : "Gate pending"}
        </span>
      </div>

      <div className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
        {rows.map((row) => (
          <div key={row.key} className="min-h-[5.75rem] rounded-lg border border-[var(--border-soft)] bg-white p-3">
            <div className={`flex items-center gap-2 text-xs font-semibold ${row.complete ? "text-emerald-700" : "text-amber-700"}`}>
              {row.complete ? <CheckCircle2 className="h-4 w-4" /> : row.icon}
              {row.label}
            </div>
            <p className="mt-2 text-sm font-semibold text-[var(--brand-navy)]">{row.value}</p>
          </div>
        ))}
      </div>

      {identityGate.blocked_reasons.length > 0 ? (
        <div className="mt-4 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800">
          <p className="font-semibold">Still needed</p>
          <ul className="mt-2 space-y-1">
            {identityGate.blocked_reasons.slice(0, 4).map((reason) => (
              <li key={reason}>{reason}</li>
            ))}
          </ul>
        </div>
      ) : null}

      <div className="mt-4 flex flex-col gap-3 sm:flex-row">
        <a
          href={`/autopilot/identity/start?request_id=${requestId}`}
          className="inline-flex items-center justify-center gap-2 rounded-xl border border-[var(--brand-navy)] bg-[var(--brand-navy)] px-4 py-3 text-sm font-semibold text-white transition hover:bg-[#17233a]"
        >
          <IdCard className="h-4 w-4" />
          Verify Identity
        </a>
        <a
          href={`/autopilot/sms-preferences?request_id=${requestId}`}
          className="inline-flex items-center justify-center gap-2 rounded-xl border border-[var(--border-soft)] bg-white px-4 py-3 text-sm font-semibold text-[var(--brand-navy)] transition hover:border-[var(--brand-navy)]"
        >
          <MessageSquareText className="h-4 w-4" />
          SMS preference
        </a>
      </div>
    </div>
  );
}

function AutopilotAuthorizationPanel({
  authorization,
  busyAction,
  onDecide,
}: {
  authorization: AutopilotAuthorizationRecord;
  busyAction: "approve" | "reject" | null;
  onDecide: (action: "approve" | "reject") => void;
}) {
  const draft = asRecord(authorization.draft_summary);
  const scope = asRecord(authorization.scope_summary);
  const channels = asStringArray(scope.allowed_channels_preview);
  const forbiddenSideEffects = asStringArray(scope.forbidden_side_effects);
  const isPending = authorization.authorization_status === "pending_buyer_authorization";
  const isApproved = authorization.authorization_status === "approved_no_outreach_started";
  const isPolicySafe = authorization.authorization_status === "policy_safe_outreach_ready";
  const needsPolicyBuyerApproval = authorization.authorization_status === "pending_policy_buyer_approval";
  const isRejected = authorization.authorization_status === "rejected_or_on_hold";

  return (
    <div className="mt-4 rounded-xl border border-[var(--border-soft)] bg-[#f8fafc] p-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <p className="text-sm font-semibold text-[var(--brand-navy)]">Autopilot authorization</p>
          <p className="mt-1 text-sm leading-6 text-[var(--brand-slate)]">{authorization.buyer_safe_explanation}</p>
        </div>
        <span className={authorizationBadgeClassName(authorization.authorization_status)}>
          {authorizationStatusLabel(authorization.authorization_status)}
        </span>
      </div>

      {authorization.authorization_status === "no_draft_yet" ? (
        <p className="mt-3 rounded-lg border border-dashed border-[var(--border-soft)] bg-white p-3 text-sm text-[var(--brand-slate)]">
          A policy-checked draft must be generated before you can review Autopilot outreach authorization.
        </p>
      ) : (
        <div className="mt-4 grid gap-3 lg:grid-cols-2">
          <div className="rounded-lg border border-[var(--border-soft)] bg-white p-3">
            <p className="text-sm font-semibold text-[var(--brand-navy)]">Draft preview</p>
            <p className="mt-2 text-xs font-semibold uppercase tracking-[0.16em] text-[#7a8697]">Subject</p>
            <p className="mt-1 text-sm text-[var(--brand-slate)]">{String(draft.subject ?? "No subject prepared.")}</p>
            <p className="mt-3 text-xs font-semibold uppercase tracking-[0.16em] text-[#7a8697]">Body</p>
            <p className="mt-1 whitespace-pre-wrap text-sm leading-6 text-[var(--brand-slate)]">
              {String(draft.body_preview ?? "No body preview prepared.")}
            </p>
          </div>
          <div className="rounded-lg border border-[var(--border-soft)] bg-white p-3">
            <p className="text-sm font-semibold text-[var(--brand-navy)]">Scope</p>
            <div className="mt-2 space-y-2 text-sm text-[var(--brand-slate)]">
              <p>Target OTD: {formatMoney(asNumber(scope.target_otd))}</p>
              <p>Walk-away OTD: {formatMoney(asNumber(scope.walkaway_otd))}</p>
              <p>Finance mode: {String(scope.finance_mode ?? "not set").replaceAll("_", " ")}</p>
              <p>Proposed channels: {channels.length > 0 ? channels.join(", ") : "not ready yet"}</p>
            </div>
            <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800">
              <p className="font-semibold">{isPolicySafe ? "This review does not authorize:" : "This approval does not authorize:"}</p>
              <ul className="mt-2 space-y-1">
                {(forbiddenSideEffects.length > 0
                  ? forbiddenSideEffects
                  : ["money, credit, title, trade, deposit, contract, or signature actions"]
                ).map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
            </div>
          </div>
        </div>
      )}

      {isPolicySafe ? (
        <p className="mt-4 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm leading-6 text-emerald-800">
          Automated AI/policy review cleared a policy-safe dealer outreach strategy. No dealer outreach has been started by that
          review, and sensitive actions still need explicit buyer approval.
        </p>
      ) : null}

      {needsPolicyBuyerApproval ? (
        <p className="mt-4 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm leading-6 text-amber-800">
          Buyer approval is required because policy detected a sensitive action in the proposed outreach strategy. No dealer outreach
          has been started.
        </p>
      ) : null}

      {isPending ? (
        <div className="mt-4 flex flex-col gap-3 sm:flex-row">
          <button
            type="button"
            onClick={() => onDecide("approve")}
            disabled={busyAction !== null}
            className="inline-flex items-center justify-center gap-2 rounded-xl border border-[var(--brand-navy)] bg-[var(--brand-navy)] px-4 py-3 text-sm font-semibold text-white transition hover:bg-[#17233a] disabled:cursor-not-allowed disabled:opacity-50"
          >
            {busyAction === "approve" ? <Loader2 className="h-4 w-4 animate-spin" /> : <ShieldCheck className="h-4 w-4" />}
            Approve Autopilot authorization
          </button>
          <button
            type="button"
            onClick={() => onDecide("reject")}
            disabled={busyAction !== null}
            className="inline-flex items-center justify-center gap-2 rounded-xl border border-[var(--border-soft)] bg-white px-4 py-3 text-sm font-semibold text-[var(--brand-navy)] transition hover:border-[var(--brand-navy)] disabled:cursor-not-allowed disabled:opacity-50"
          >
            {busyAction === "reject" ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            Hold for now
          </button>
        </div>
      ) : null}

      {isApproved ? (
        <p className="mt-4 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">
          Approved. Outreach is still not started by this approval action.
        </p>
      ) : null}

      {isRejected ? (
        <p className="mt-4 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800">
          Autopilot outreach authorization is on hold.
        </p>
      ) : null}
    </div>
  );
}

function AutopilotTargetSetReviewPanel({
  review,
  busyAction,
  onDecide,
}: {
  review: AutopilotDealerTargetSetReviewRecord;
  busyAction: "approve" | "reject" | null;
  onDecide: (action: "approve" | "reject") => void;
}) {
  const isPending = review.review_status === "pending_buyer";
  const isApproved = review.review_status === "approved";
  const isRejected = review.review_status === "rejected";

  return (
    <div className="mt-4 rounded-xl border border-sky-200 bg-sky-50 p-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <p className="text-sm font-semibold text-sky-950">Autopilot dealer review</p>
          <p className="mt-1 text-sm leading-6 text-sky-900">{review.buyer_safe_explanation}</p>
        </div>
        <span className={authorizationBadgeClassName(review.review_status)}>{targetSetReviewStatusLabel(review.review_status)}</span>
      </div>

      <div className="mt-4 grid gap-3 md:grid-cols-4">
        <div className="rounded-lg border border-sky-200 bg-white p-3 text-sm">
          <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[#7a8697]">Dealers</p>
          <p className="mt-1 font-semibold text-[var(--brand-navy)]">{review.target_count}</p>
        </div>
        <div className="rounded-lg border border-sky-200 bg-white p-3 text-sm">
          <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[#7a8697]">Included</p>
          <p className="mt-1 font-semibold text-[var(--brand-navy)]">{review.included_target_count}</p>
        </div>
        <div className="rounded-lg border border-sky-200 bg-white p-3 text-sm">
          <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[#7a8697]">Needs context</p>
          <p className="mt-1 font-semibold text-[var(--brand-navy)]">{review.missing_context_target_count}</p>
        </div>
        <div className="rounded-lg border border-sky-200 bg-white p-3 text-sm">
          <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[#7a8697]">Gate</p>
          <p className="mt-1 font-semibold text-[var(--brand-navy)]">
            {review.approval_gate_id ? `#${review.approval_gate_id}` : "Not requested"}
          </p>
        </div>
      </div>

      <div className="mt-4 overflow-x-auto rounded-lg border border-sky-200 bg-white">
        <table className="min-w-full divide-y divide-[var(--border-soft)] text-sm">
          <thead className="bg-[#f8fafc] text-left text-xs uppercase tracking-[0.12em] text-[var(--brand-slate)]">
            <tr>
              <th className="px-3 py-2">Dealer</th>
              <th className="px-3 py-2">Channel</th>
              <th className="px-3 py-2">Status</th>
              <th className="px-3 py-2">Why</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[var(--border-soft)]">
            {review.targets.map((target) => (
              <tr key={target.id}>
                <td className="px-3 py-3">
                  <p className="font-semibold text-[var(--brand-navy)]">{target.dealer_name}</p>
                  <p className="text-xs text-[var(--brand-slate)]">Launch: {formatStatusLabel(target.launch_eligibility_status ?? "unknown")}</p>
                </td>
                <td className="px-3 py-3 text-[var(--brand-slate)]">{formatStatusLabel(target.channel)}</td>
                <td className="px-3 py-3">
                  <span className={authorizationBadgeClassName(target.status)}>{formatStatusLabel(target.status)}</span>
                </td>
                <td className="px-3 py-3 text-xs leading-5 text-[var(--brand-slate)]">
                  {target.blocking_reasons_json.length > 0
                    ? target.blocking_reasons_json.join("; ")
                    : target.warnings_json.length > 0
                      ? target.warnings_json.join("; ")
                      : "Included from existing dealer, quote, route, and launch-policy evidence."}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="mt-4 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800">
        <p className="font-semibold">This approval does not authorize:</p>
        <ul className="mt-2 space-y-1">
          {(review.forbidden_side_effects.length > 0
            ? review.forbidden_side_effects
            : ["money, credit, title, trade, deposit, contract, or signature actions"]
          ).map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
      </div>

      {isPending ? (
        <div className="mt-4 flex flex-col gap-3 sm:flex-row">
          <button
            type="button"
            onClick={() => onDecide("approve")}
            disabled={busyAction !== null}
            className="inline-flex items-center justify-center gap-2 rounded-xl border border-[var(--brand-navy)] bg-[var(--brand-navy)] px-4 py-3 text-sm font-semibold text-white transition hover:bg-[#17233a] disabled:cursor-not-allowed disabled:opacity-50"
          >
            {busyAction === "approve" ? <Loader2 className="h-4 w-4 animate-spin" /> : <ShieldCheck className="h-4 w-4" />}
            Approve target set
          </button>
          <button
            type="button"
            onClick={() => onDecide("reject")}
            disabled={busyAction !== null}
            className="inline-flex items-center justify-center gap-2 rounded-xl border border-[var(--border-soft)] bg-white px-4 py-3 text-sm font-semibold text-[var(--brand-navy)] transition hover:border-[var(--brand-navy)] disabled:cursor-not-allowed disabled:opacity-50"
          >
            {busyAction === "reject" ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            Hold target set
          </button>
        </div>
      ) : null}

      {isApproved ? (
        <p className="mt-4 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">
          Approved for future policy-checked outreach review only. No outreach was started.
        </p>
      ) : null}

      {isRejected ? (
        <p className="mt-4 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800">
          Target set is on hold. No outreach was started.
        </p>
      ) : null}
    </div>
  );
}

function AutopilotTargetEnvelopeReviewPanel({
  review,
  busyAction,
  onDecide,
}: {
  review: AutopilotTargetEnvelopeReviewRecord;
  busyAction: "approve" | "reject" | null;
  onDecide: (action: "approve" | "reject") => void;
}) {
  const isPending = review.review_status === "pending_buyer";
  const isApproved = review.review_status === "approved";
  const isRejected = review.review_status === "rejected";

  return (
    <div className="mt-4 rounded-xl border border-emerald-200 bg-emerald-50 p-4">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <p className="text-sm font-semibold text-emerald-950">Autopilot message-preview review</p>
          <p className="mt-1 text-sm leading-6 text-emerald-900">{review.buyer_safe_explanation}</p>
          <div className="mt-3 space-y-1 text-sm leading-6 text-emerald-900">
            <p>Review the message previews.</p>
            <p>No dealer has been contacted yet.</p>
            <p>Approving these previews only approves the proposed per-dealer message previews for a future policy-checked outreach step.</p>
            <p>It does not send email, submit webforms, send SMS, place calls, start live chat, or start contact discovery.</p>
            <p>It does not authorize money, credit, title, trade, deposit, contract, or signature actions.</p>
          </div>
        </div>
        <span className={authorizationBadgeClassName(review.review_status)}>{targetEnvelopeReviewStatusLabel(review.review_status)}</span>
      </div>

      <div className="mt-4 grid gap-3 md:grid-cols-4">
        <div className="rounded-lg border border-emerald-200 bg-white p-3 text-sm">
          <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[#7a8697]">Previews</p>
          <p className="mt-1 font-semibold text-[var(--brand-navy)]">{review.envelope_count}</p>
        </div>
        <div className="rounded-lg border border-emerald-200 bg-white p-3 text-sm">
          <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[#7a8697]">Prepared</p>
          <p className="mt-1 font-semibold text-[var(--brand-navy)]">{review.prepared_count}</p>
        </div>
        <div className="rounded-lg border border-emerald-200 bg-white p-3 text-sm">
          <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[#7a8697]">Blocked</p>
          <p className="mt-1 font-semibold text-[var(--brand-navy)]">{review.blocked_count}</p>
        </div>
        <div className="rounded-lg border border-emerald-200 bg-white p-3 text-sm">
          <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[#7a8697]">Gate</p>
          <p className="mt-1 font-semibold text-[var(--brand-navy)]">
            {review.approval_gate_id ? `#${review.approval_gate_id}` : "Not requested"}
          </p>
        </div>
      </div>

      <div className="mt-4 overflow-x-auto rounded-lg border border-emerald-200 bg-white">
        <table className="min-w-full divide-y divide-[var(--border-soft)] text-sm">
          <thead className="bg-[#f8fafc] text-left text-xs uppercase tracking-[0.12em] text-[var(--brand-slate)]">
            <tr>
              <th className="px-3 py-2">Dealer</th>
              <th className="px-3 py-2">Channel</th>
              <th className="px-3 py-2">Policy</th>
              <th className="px-3 py-2">Launch</th>
              <th className="px-3 py-2">Template</th>
              <th className="px-3 py-2">Preview</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-[var(--border-soft)]">
            {review.envelopes.map((envelope) => {
              const policy = asRecord(envelope.policy_decision_json);
              return (
                <tr key={envelope.id}>
                  <td className="px-3 py-3">
                    <p className="font-semibold text-[var(--brand-navy)]">{envelope.dealer_name}</p>
                    <p className="text-xs text-[var(--brand-slate)]">Envelope #{envelope.id}</p>
                  </td>
                  <td className="px-3 py-3 text-[var(--brand-slate)]">{formatStatusLabel(envelope.channel)}</td>
                  <td className="px-3 py-3 text-xs leading-5 text-[var(--brand-slate)]">
                    <p className={policy.allowed === true ? "font-semibold text-emerald-700" : "font-semibold text-amber-700"}>
                      {policy.allowed === true ? "Allowed preview" : "Blocked preview"}
                    </p>
                    <p>{String(policy.reason ?? "No policy reason recorded.")}</p>
                  </td>
                  <td className="px-3 py-3 text-[var(--brand-slate)]">
                    {formatStatusLabel(envelope.launch_eligibility_status ?? "unknown")}
                  </td>
                  <td className="px-3 py-3 text-xs leading-5 text-[var(--brand-slate)]">
                    <p>{envelope.template_version || "Missing version"}</p>
                    <p className="max-w-[14rem] break-all">{envelope.draft_fingerprint || "Missing fingerprint"}</p>
                  </td>
                  <td className="px-3 py-3">
                    <p className="max-w-[24rem] text-sm font-semibold text-[var(--brand-navy)]">
                      {envelope.subject_preview || "No subject preview."}
                    </p>
                    <p className="mt-2 max-w-[24rem] whitespace-pre-wrap text-xs leading-5 text-[var(--brand-slate)]">
                      {truncateText(envelope.body_preview || envelope.webform_preview || "No message preview.", 520)}
                    </p>
                    {envelope.blocking_reasons_json.length > 0 ? (
                      <p className="mt-2 text-xs text-amber-700">{envelope.blocking_reasons_json.join("; ")}</p>
                    ) : null}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <div className="mt-4 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800">
        <p className="font-semibold">This review does not authorize:</p>
        <ul className="mt-2 space-y-1">
          {(review.forbidden_side_effects.length > 0
            ? review.forbidden_side_effects
            : ["money, credit, title, trade, deposit, contract, or signature actions"]
          ).map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
      </div>

      {isPending ? (
        <div className="mt-4 flex flex-col gap-3 sm:flex-row">
          <button
            type="button"
            onClick={() => onDecide("approve")}
            disabled={busyAction !== null}
            className="inline-flex items-center justify-center gap-2 rounded-xl border border-[var(--brand-navy)] bg-[var(--brand-navy)] px-4 py-3 text-sm font-semibold text-white transition hover:bg-[#17233a] disabled:cursor-not-allowed disabled:opacity-50"
          >
            {busyAction === "approve" ? <Loader2 className="h-4 w-4 animate-spin" /> : <ShieldCheck className="h-4 w-4" />}
            Approve message previews
          </button>
          <button
            type="button"
            onClick={() => onDecide("reject")}
            disabled={busyAction !== null}
            className="inline-flex items-center justify-center gap-2 rounded-xl border border-[var(--border-soft)] bg-white px-4 py-3 text-sm font-semibold text-[var(--brand-navy)] transition hover:border-[var(--brand-navy)] disabled:cursor-not-allowed disabled:opacity-50"
          >
            {busyAction === "reject" ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            Hold previews
          </button>
        </div>
      ) : null}

      {isApproved ? (
        <p className="mt-4 rounded-lg border border-emerald-200 bg-white p-3 text-sm text-emerald-800">
          Message previews approved. Outreach is still not started by this approval action.
        </p>
      ) : null}

      {isRejected ? (
        <p className="mt-4 rounded-lg border border-amber-200 bg-white p-3 text-sm text-amber-800">
          Message previews are on hold. No outreach was started.
        </p>
      ) : null}
    </div>
  );
}

function isApiErrorPayload(payload: unknown): payload is ApiErrorPayload {
  return Boolean(payload && typeof payload === "object" && "detail" in payload);
}

function formatStatusLabel(status: string) {
  if (status === "requested") {
    return "Requested";
  }
  if (status === "ready_for_operator_review") {
    return "Ready for automated policy review";
  }
  if (status === "ready") {
    return "Ready";
  }
  if (status === "needs_input") {
    return "Not ready";
  }
  return status.replaceAll("_", " ");
}

function authorizationStatusLabel(status: string) {
  if (status === "no_draft_yet") {
    return "No draft yet";
  }
  if (status === "authorization_not_requested") {
    return "Not requested";
  }
  if (status === "pending_buyer_authorization") {
    return "Pending buyer authorization";
  }
  if (status === "policy_safe_outreach_ready") {
    return "AI/policy reviewed - outreach ready";
  }
  if (status === "pending_policy_buyer_approval") {
    return "Buyer approval required";
  }
  if (status === "approved_no_outreach_started") {
    return "Approved - outreach not started";
  }
  if (status === "rejected_or_on_hold") {
    return "On hold";
  }
  return status.replaceAll("_", " ");
}

function targetSetReviewStatusLabel(status: string) {
  if (status === "pending_buyer") {
    return "Pending buyer review";
  }
  if (status === "approved") {
    return "Approved - outreach not started";
  }
  if (status === "rejected") {
    return "On hold";
  }
  if (status === "not_requested") {
    return "Not requested";
  }
  return status.replaceAll("_", " ");
}

function targetEnvelopeReviewStatusLabel(status: string) {
  if (status === "pending_buyer") {
    return "Pending preview review";
  }
  if (status === "approved") {
    return "Approved - outreach not started";
  }
  if (status === "rejected") {
    return "On hold";
  }
  if (status === "not_requested") {
    return "Not requested";
  }
  return status.replaceAll("_", " ");
}

function statusBadgeClassName(status: string | undefined) {
  const base = "inline-flex rounded-full border px-3 py-1 text-xs font-semibold";
  if (status === "requested") {
    return `${base} border-emerald-200 bg-emerald-50 text-emerald-700`;
  }
  if (status === "ready") {
    return `${base} border-[var(--brand-teal)]/25 bg-[var(--brand-teal)]/10 text-[var(--brand-teal)]`;
  }
  return `${base} border-amber-200 bg-amber-50 text-amber-700`;
}

function authorizationBadgeClassName(status: string | undefined) {
  const base = "inline-flex rounded-full border px-3 py-1 text-xs font-semibold";
  if (status === "approved_no_outreach_started" || status === "approved" || status === "policy_safe_outreach_ready") {
    return `${base} border-emerald-200 bg-emerald-50 text-emerald-700`;
  }
  if (status === "pending_buyer_authorization" || status === "pending_buyer" || status === "pending_policy_buyer_approval") {
    return `${base} border-amber-200 bg-amber-50 text-amber-700`;
  }
  if (status === "rejected_or_on_hold" || status === "rejected") {
    return `${base} border-slate-200 bg-white text-slate-700`;
  }
  return `${base} border-[var(--brand-teal)]/25 bg-[var(--brand-teal)]/10 text-[var(--brand-teal)]`;
}

function asRecord(value: unknown): Record<string, unknown> {
  return value && typeof value === "object" && !Array.isArray(value) ? (value as Record<string, unknown>) : {};
}

function asPaymentGate(value: unknown): AutopilotPaymentGateRecord | null {
  const record = asRecord(value);
  if (!record.status) {
    return null;
  }
  return record as unknown as AutopilotPaymentGateRecord;
}

function asIdentityGate(value: unknown): AutopilotIdentityGateRecord | null {
  const record = asRecord(value);
  if (!record.identity_status) {
    return null;
  }
  return record as unknown as AutopilotIdentityGateRecord;
}

function asStringArray(value: unknown): string[] {
  return Array.isArray(value) ? value.map(String) : [];
}

function asNumber(value: unknown): number | null {
  if (typeof value === "number" && Number.isFinite(value)) {
    return value;
  }
  if (typeof value === "string" && value.trim()) {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : null;
  }
  return null;
}

function checklistMoneyValue(readiness: AutopilotReadinessRecord | null, key: string): number | null {
  const item = readiness?.checklist.find((entry) => entry.key === key);
  return asNumber(item?.value);
}

function stringifyMoneyInput(value: number | null) {
  return value !== null ? String(value) : "";
}

function formatMoney(value: number | null) {
  if (value === null) {
    return "Not set";
  }
  return new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 }).format(value);
}

function truncateText(value: string, limit: number) {
  if (value.length <= limit) {
    return value;
  }
  return `${value.slice(0, limit - 1).trimEnd()}...`;
}
