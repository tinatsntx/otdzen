"use client";

import { useEffect, useState, type ReactNode } from "react";
import { CheckCircle2, CircleAlert, Loader2, Mail, ShieldCheck, Store, Target } from "lucide-react";
import { getApiUrl } from "@/lib/api";
import type {
  AutopilotActivationCheckoutRecord,
  AutopilotOutreachPlanRecord,
  AutopilotPaymentGateRecord,
  AutopilotReadinessRecord,
} from "@/lib/types";

type ApiErrorPayload = { detail?: string };

export default function AutopilotReadinessPanel({
  requestId,
  initialReadiness,
  initialOutreachPlan,
  initialWalkAwayOtd,
  initialTargetOtd,
}: {
  requestId: number;
  initialReadiness: AutopilotReadinessRecord | null;
  initialOutreachPlan: AutopilotOutreachPlanRecord | null;
  initialWalkAwayOtd?: number | null;
  initialTargetOtd?: number | null;
}) {
  const [readiness, setReadiness] = useState(initialReadiness);
  const [outreachPlan, setOutreachPlan] = useState(initialOutreachPlan);
  const [payment, setPayment] = useState<AutopilotPaymentGateRecord | null>(
    initialReadiness?.activation?.payment_gate ?? null,
  );
  const [isSettingUp, setIsSettingUp] = useState(false);
  const [isStartingPayment, setIsStartingPayment] = useState(false);
  const [isApproving, setIsApproving] = useState(false);
  const [isRefreshingPlan, setIsRefreshingPlan] = useState(false);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);

  const activation = readiness?.activation ?? null;
  const isActivated =
    readiness?.activation_requested === true ||
    Boolean(activation) ||
    readiness?.status === "requested";
  const isReadyForSetup = readiness?.ready === true;
  const missingItems =
    readiness?.checklist.filter((item) => item.required && item.status !== "complete") ?? [];
  const targetOtd = outreachPlan?.target_otd ?? initialTargetOtd ?? checklistMoneyValue(readiness, "target_otd");
  const walkAwayOtd =
    outreachPlan?.walk_away_otd ?? initialWalkAwayOtd ?? checklistMoneyValue(readiness, "walkaway_otd");

  useEffect(() => {
    if (!isActivated) {
      return;
    }
    void refreshOutreachPlan();
    if (outreachPlan && outreachPlan.plan_status !== "not_ready") {
      return;
    }
    const poller = window.setInterval(() => {
      void refreshOutreachPlan();
    }, 5000);
    return () => window.clearInterval(poller);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [isActivated, requestId, outreachPlan?.plan_status]);

  useEffect(() => {
    const refreshAfterAcceptance = () => { void refreshOutreachPlan(); };
    const eventName = `otdzen:pilot-contract-accepted:${requestId}`;
    window.addEventListener(eventName, refreshAfterAcceptance);
    return () => window.removeEventListener(eventName, refreshAfterAcceptance);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [requestId]);

  async function refreshOutreachPlan() {
    setIsRefreshingPlan(true);
    try {
      const [planResponse, readinessResponse] = await Promise.all([
        fetch(
          getApiUrl(`/api/vehicle-requests/${requestId}/autopilot-outreach-plan`),
          { credentials: "same-origin" },
        ),
        fetch(
          getApiUrl(`/api/vehicle-requests/${requestId}/autopilot-readiness`),
          { credentials: "same-origin" },
        ),
      ]);
      if (planResponse.ok) {
        setOutreachPlan((await planResponse.json()) as AutopilotOutreachPlanRecord);
      }
      if (readinessResponse.ok) {
        const nextReadiness =
          (await readinessResponse.json()) as AutopilotReadinessRecord;
        setReadiness(nextReadiness);
        setPayment(nextReadiness.activation?.payment_gate ?? null);
      }
    } catch (error) {
      console.error(error);
    } finally {
      setIsRefreshingPlan(false);
    }
  }

  async function setUpAutopilot() {
    if (!readiness || !isReadyForSetup || isActivated) {
      return;
    }

    setIsSettingUp(true);
    setStatusMessage(null);
    try {
      const response = await fetch(
        getApiUrl(`/api/vehicle-requests/${requestId}/request-autopilot`),
        {
          method: "POST",
          headers: { "content-type": "application/json" },
        },
      );
      const payload = (await response.json().catch(() => null)) as
        | AutopilotReadinessRecord
        | ApiErrorPayload
        | null;
      if (!response.ok || !payload || isApiErrorPayload(payload)) {
        setStatusMessage(
          (isApiErrorPayload(payload) ? payload.detail : null) ??
            "We could not start your pilot application. Please try again.",
        );
        return;
      }

      setReadiness(payload);
      setPayment(payload.activation?.payment_gate ?? null);
      setStatusMessage("Your pilot application is started. The $99 Texas pilot is not open yet.");
      await refreshOutreachPlan();
    } catch (error) {
      console.error(error);
      setStatusMessage("We could not start your pilot application. Please try again.");
    } finally {
      setIsSettingUp(false);
    }
  }

  async function startPayment() {
    if (!activation || !payment?.checkout_available) {
      return;
    }

    setIsStartingPayment(true);
    setStatusMessage(null);
    try {
      const response = await fetch(
        getApiUrl(`/api/vehicle-requests/${requestId}/autopilot-payment-gate/checkout`),
        {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({}),
        },
      );
      const payload = (await response.json().catch(() => null)) as
        | AutopilotActivationCheckoutRecord
        | ApiErrorPayload
        | null;
      if (!response.ok || !payload || isApiErrorPayload(payload)) {
        setStatusMessage(
          (isApiErrorPayload(payload) ? payload.detail : null) ??
            "We could not start payment. Please try again.",
        );
        return;
      }

      setPayment(payload.payment_gate);
      if (payload.checkout_url) {
        window.location.assign(payload.checkout_url);
        return;
      }
      setStatusMessage(
        payload.blocked_reasons[0] === "pilot_contract_acceptance_required"
          ? "Accept the Texas pilot contract before starting payment."
          : payload.blocked_reasons[0] === "pilot_contract_version_stale"
            ? "The Texas pilot terms changed. Review and accept the current terms before paying."
          : payload.blocked_reasons[0] === "checkout_session_contract_unchecked"
            ? "An earlier payment session was closed. Start payment again to use the accepted terms."
          : payload.blocked_reasons[0] ??
            "Payment is not available for this request yet.",
      );
    } catch (error) {
      console.error(error);
      setStatusMessage("We could not start payment. Please try again.");
    } finally {
      setIsStartingPayment(false);
    }
  }

  async function approveOutreachPlan() {
    if (outreachPlan?.plan_status !== "pending_approval") {
      return;
    }

    setIsApproving(true);
    setStatusMessage(null);
    try {
      const response = await fetch(
        getApiUrl(`/api/vehicle-requests/${requestId}/autopilot-outreach-plan/approve`),
        {
          method: "POST",
          headers: { "content-type": "application/json" },
        },
      );
      const payload = (await response.json().catch(() => null)) as
        | AutopilotOutreachPlanRecord
        | ApiErrorPayload
        | null;
      if (!response.ok || !payload || isApiErrorPayload(payload)) {
        setStatusMessage(
          (isApiErrorPayload(payload) ? payload.detail : null) ??
            "We could not approve this plan. Refresh it and try again.",
        );
        await refreshOutreachPlan();
        return;
      }

      setOutreachPlan(payload);
      setStatusMessage(
        payload.dispatch_status === "sent"
          ? "Your outreach plan is approved and safe processing has started."
          : payload.plan_status === "approved"
          ? "Your outreach plan is approved and queued for safe processing."
          : payload.buyer_safe_explanation,
      );
    } catch (error) {
      console.error(error);
      setStatusMessage("We could not approve this plan. Refresh it and try again.");
    } finally {
      setIsApproving(false);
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
              Autopilot
            </p>
            <h2 className="mt-1 text-xl font-semibold text-[var(--brand-navy)] sm:text-2xl">
              {panelHeading(readiness, outreachPlan)}
            </h2>
            <p className="mt-2 max-w-3xl text-sm leading-6 text-[var(--brand-slate)]">
              Pay once, review the dealers and exact first email, then approve that plan.
              OTDZEN cannot change the approved plan without asking you to review it again.
            </p>
          </div>
        </div>
        <span className={planStatusClassName(outreachPlan?.plan_status)}>
          {planStatusLabel(outreachPlan?.plan_status, payment)}
        </span>
      </div>

      <div className="mt-5 grid gap-3 md:grid-cols-3">
        <ProgressStep
          number="1"
          label="Pay"
          detail={
            payment?.status === "paid"
              ? "Payment complete"
              : "One-time Autopilot purchase"
          }
          complete={payment?.status === "paid"}
        />
        <ProgressStep
          number="2"
          label="Review"
          detail="Dealers, first email, target and walk-away price"
          complete={
            outreachPlan?.plan_status === "pending_approval" ||
            outreachPlan?.plan_status === "approved"
          }
        />
        <ProgressStep
          number="3"
          label="Approve"
          detail="One approval for the exact plan shown"
          complete={outreachPlan?.plan_status === "approved"}
        />
      </div>

      {readiness ? (
        <>
          {missingItems.length > 0 ? (
            <div className="mt-4 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
              <p className="font-semibold">Complete these request details first</p>
              <ul className="mt-2 space-y-1">
                {missingItems.map((item) => (
                  <li key={item.key}>{item.message}</li>
                ))}
              </ul>
            </div>
          ) : null}

          {!isActivated ? (
            <div className="mt-5 flex flex-col gap-3 border-t border-[var(--border-soft)] pt-4 sm:flex-row sm:items-center sm:justify-between">
              <p className="text-sm leading-6 text-[var(--brand-slate)]">
                We will prepare the outreach plan automatically after payment.
              </p>
              <button
                type="button"
                data-autopilot-buyer-action="setup"
                onClick={setUpAutopilot}
                disabled={!isReadyForSetup || isSettingUp}
                className="inline-flex shrink-0 items-center justify-center gap-2 rounded-xl border border-[var(--brand-navy)] bg-[var(--brand-navy)] px-4 py-3 text-sm font-semibold text-white transition hover:bg-[var(--ink-deep)] disabled:cursor-not-allowed disabled:opacity-50"
              >
                {isSettingUp ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <ShieldCheck className="h-4 w-4" />
                )}
                {isReadyForSetup ? "Start pilot application" : "Complete request details"}
              </button>
            </div>
          ) : null}

          {isActivated && payment ? (
            <PaymentPanel
              payment={payment}
              isStarting={isStartingPayment}
              onStart={startPayment}
            />
          ) : null}

          {isActivated ? (
            <OutreachPlanPanel
              plan={outreachPlan}
              fallbackTargetOtd={targetOtd}
              fallbackWalkAwayOtd={walkAwayOtd}
              isRefreshing={isRefreshingPlan}
              isApproving={isApproving}
              onApprove={approveOutreachPlan}
            />
          ) : null}
        </>
      ) : (
        <div className="mt-5 rounded-xl border border-amber-200 bg-amber-50 px-4 py-3 text-sm text-amber-800">
          Autopilot could not be loaded. Refresh the page and try again.
        </div>
      )}

      {statusMessage ? (
        <div
          role="status"
          className="mt-4 rounded-xl border border-[var(--border-soft)] bg-[var(--surface-faint)] px-4 py-3 text-sm text-[var(--brand-slate)]"
        >
          {statusMessage}
        </div>
      ) : null}
    </section>
  );
}

function ProgressStep({
  number,
  label,
  detail,
  complete,
}: {
  number: string;
  label: string;
  detail: string;
  complete: boolean;
}) {
  return (
    <div
      className={`rounded-xl border p-4 ${
        complete
          ? "border-emerald-200 bg-emerald-50"
          : "border-[var(--border-soft)] bg-[var(--surface-faint)]"
      }`}
    >
      <div className="flex items-center gap-2">
        {complete ? (
          <CheckCircle2 className="h-5 w-5 text-emerald-600" />
        ) : (
          <span className="flex h-5 w-5 items-center justify-center rounded-full border border-[var(--brand-slate)] text-xs font-semibold text-[var(--brand-slate)]">
            {number}
          </span>
        )}
        <p className="font-semibold text-[var(--brand-navy)]">{label}</p>
      </div>
      <p className="mt-2 text-sm leading-5 text-[var(--brand-slate)]">{detail}</p>
    </div>
  );
}

function PaymentPanel({
  payment,
  isStarting,
  onStart,
}: {
  payment: AutopilotPaymentGateRecord;
  isStarting: boolean;
  onStart: () => void;
}) {
  const paid = payment.status === "paid";
  const contractReview = payment.payment_hold_reason === "pilot_contract_payment_review_required";
  const expiryReview = payment.payment_hold_reason === "checkout_expiration_requires_review";
  const refundPending = payment.payment_hold_reason === "pilot_refund_queued";
  const refunded = payment.status === "refunded";
  const settled = paid || refunded;

  return (
    <div className="mt-4 rounded-xl border border-[var(--brand-teal)]/25 bg-[var(--brand-teal)]/5 p-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <p className="font-semibold text-[var(--brand-navy)]">
            {contractReview ? "Payment review required"
              : expiryReview ? "Checkout review required"
              : refundPending ? "Refund in progress"
              : refunded ? "Refunded" : paid ? "Payment complete" : "Autopilot payment"}
          </p>
          <p className="mt-1 text-sm leading-6 text-[var(--brand-slate)]">
            {contractReview
              ? "Payment received. Operator review is required before dealer outreach."
              : expiryReview
                ? "Checkout expiration requires review before dealer outreach."
              : refundPending
                ? "Your contractual refund is being processed. You can still view your completed report."
              : refunded
                ? "Your payment was refunded. You can still view your completed report."
              : paid
                ? "Your one-time purchase is linked to this request."
              : `${payment.amount_label ?? "Price unavailable"} for this vehicle request. Payment does not approve dealer outreach.`}
          </p>
        </div>
        {!settled ? (
          <button
            type="button"
            data-autopilot-buyer-action="pay"
            onClick={onStart}
            disabled={!payment.checkout_available || isStarting}
            className="inline-flex shrink-0 items-center justify-center gap-2 rounded-xl border border-[var(--brand-navy)] bg-[var(--brand-navy)] px-4 py-3 text-sm font-semibold text-white transition hover:bg-[var(--ink-deep)] disabled:cursor-not-allowed disabled:opacity-50"
          >
            {isStarting ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
            {payment.checkout_available ? "Pay for $99 Texas pilot" : "Payment unavailable"}
          </button>
        ) : (
          refundPending ? <CircleAlert className="h-6 w-6 shrink-0 text-amber-600" />
            : <CheckCircle2 className="h-6 w-6 shrink-0 text-emerald-600" />
        )}
      </div>
    </div>
  );
}

function OutreachPlanPanel({
  plan,
  fallbackTargetOtd,
  fallbackWalkAwayOtd,
  isRefreshing,
  isApproving,
  onApprove,
}: {
  plan: AutopilotOutreachPlanRecord | null;
  fallbackTargetOtd: number | null;
  fallbackWalkAwayOtd: number | null;
  isRefreshing: boolean;
  isApproving: boolean;
  onApprove: () => void;
}) {
  if (!plan || plan.plan_status === "not_ready") {
    return (
      <div className="mt-4 rounded-xl border border-[var(--border-soft)] bg-[var(--surface-faint)] p-4">
        <div className="flex items-start gap-3">
          {isRefreshing ? (
            <Loader2 className="mt-0.5 h-5 w-5 animate-spin text-[var(--brand-teal)]" />
          ) : (
            <CircleAlert className="mt-0.5 h-5 w-5 text-amber-600" />
          )}
          <div>
            <p className="font-semibold text-[var(--brand-navy)]">
              {isRefreshing ? "Preparing your outreach plan" : "Your outreach plan is not ready yet"}
            </p>
            <p className="mt-1 text-sm leading-6 text-[var(--brand-slate)]">
              Once payment is confirmed, OTDZEN automatically selects eligible dealers and prepares the first email for your review.
            </p>
            {!isRefreshing ? (
              <p className="mt-2 text-xs text-[var(--brand-slate)]">
                This page checks automatically while your plan is being prepared.
              </p>
            ) : null}
          </div>
        </div>
      </div>
    );
  }

  const pending = plan.plan_status === "pending_approval";
  const approved = plan.plan_status === "approved";
  const drifted = plan.plan_status === "drifted";

  return (
    <div className="mt-4 rounded-xl border border-sky-200 bg-sky-50 p-4">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <p className="text-sm font-semibold uppercase tracking-[0.16em] text-sky-800">
            Review your outreach plan
          </p>
          <h3 className="mt-1 text-xl font-semibold text-[var(--brand-navy)]">
            Confirm the dealers, message and price limits
          </h3>
          <p className="mt-2 max-w-3xl text-sm leading-6 text-[var(--brand-slate)]">
            {plan.buyer_safe_explanation}
          </p>
        </div>
        <span className={planStatusClassName(plan.plan_status)}>
          {planStatusLabel(plan.plan_status, null)}
        </span>
      </div>

      {drifted ? (
        <div className="mt-4 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm leading-6 text-amber-800">
          This plan changed after your previous review, so that approval is no longer valid.
          Review the current dealers, message and price limits before approving again.
        </div>
      ) : null}

      <div className="mt-4 grid gap-3 sm:grid-cols-3">
        <PlanMetric icon={<Store className="h-4 w-4" />} label="Dealers" value={String(plan.dealer_count)} />
        <PlanMetric
          icon={<Target className="h-4 w-4" />}
          label="Target price"
          value={formatMoney(plan.target_otd ?? fallbackTargetOtd)}
        />
        <PlanMetric
          icon={<ShieldCheck className="h-4 w-4" />}
          label="Walk-away price"
          value={formatMoney(plan.walk_away_otd ?? fallbackWalkAwayOtd)}
        />
      </div>

      <div className="mt-4 space-y-4">
        {plan.dealers.map((dealer, index) => (
          <article key={`${dealer.dealer_id ?? dealer.dealer_name}-${dealer.recommended_order}`} className="rounded-xl border border-sky-200 bg-white p-4">
            <div className="flex flex-col gap-2 sm:flex-row sm:items-start sm:justify-between">
              <div>
                <p className="text-xs font-semibold uppercase tracking-[0.14em] text-[var(--brand-slate)]">
                  Dealer {index + 1}
                </p>
                <h4 className="mt-1 text-lg font-semibold text-[var(--brand-navy)]">{dealer.dealer_name}</h4>
              </div>
              <span className="inline-flex w-fit rounded-full border border-sky-200 bg-sky-50 px-3 py-1 text-xs font-semibold text-sky-800">
                Email
              </span>
            </div>
            <div className="mt-4 rounded-lg border border-[var(--border-soft)] bg-[var(--surface-faint)] p-4">
              <div className="flex items-center gap-2 text-sm font-semibold text-[var(--brand-navy)]">
                <Mail className="h-4 w-4 text-[var(--brand-teal)]" />
                Exact first email
              </div>
              <dl className="mt-3 grid gap-2 text-sm">
                <div className="grid gap-1 sm:grid-cols-[5rem_1fr]">
                  <dt className="font-semibold text-[var(--brand-slate)]">To</dt>
                  <dd className="break-all text-[var(--brand-navy)]">{dealer.recipient}</dd>
                </div>
                <div className="grid gap-1 sm:grid-cols-[5rem_1fr]">
                  <dt className="font-semibold text-[var(--brand-slate)]">Subject</dt>
                  <dd className="text-[var(--brand-navy)]">{dealer.subject}</dd>
                </div>
              </dl>
              <div className="mt-3 whitespace-pre-wrap border-t border-[var(--border-soft)] pt-3 text-sm leading-6 text-[var(--brand-slate)]">
                {dealer.body}
              </div>
            </div>
          </article>
        ))}
      </div>

      <div className="mt-4 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm leading-6 text-amber-800">
        <p className="font-semibold">What this approval covers</p>
        <p className="mt-1">
          Only the dealer emails and price limits shown above. It does not authorize a deposit, purchase, financing, credit check,
          trade, title, contract, signature or release of identity information.
        </p>
        <p className="mt-1">
          It does not authorize text messages. Any future SMS requires consent and must include HELP and STOP instructions.
        </p>
      </div>

      {pending || drifted ? (
        <div className="mt-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <p className="text-sm leading-6 text-[var(--brand-slate)]">
            Approving locks this exact plan. If any dealer, message or price changes, OTDZEN will require a new review.
          </p>
          <button
            type="button"
            data-autopilot-buyer-action="approve"
            onClick={onApprove}
            disabled={isApproving || plan.dealers.length === 0}
            className="inline-flex shrink-0 items-center justify-center gap-2 rounded-xl border border-[var(--brand-navy)] bg-[var(--brand-navy)] px-4 py-3 text-sm font-semibold text-white transition hover:bg-[var(--ink-deep)] disabled:cursor-not-allowed disabled:opacity-50"
          >
            {isApproving ? (
              <Loader2 className="h-4 w-4 animate-spin" />
            ) : (
              <ShieldCheck className="h-4 w-4" />
            )}
            Approve this outreach plan
          </button>
        </div>
      ) : null}

      {approved ? (
        <div className="mt-4 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">
          <p className="font-semibold">Plan approved</p>
          <p className="mt-1">This exact plan is ready for processing. Safety checks still run before every message.</p>
        </div>
      ) : null}

      {plan.plan_status === "rejected" ? (
        <div className="mt-4 rounded-lg border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800">
          This plan is paused. OTDZEN will not process it unless a new plan is prepared and approved.
        </div>
      ) : null}
    </div>
  );
}

function PlanMetric({
  icon,
  label,
  value,
}: {
  icon: ReactNode;
  label: string;
  value: string;
}) {
  return (
    <div className="rounded-lg border border-sky-200 bg-white p-3">
      <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.12em] text-[var(--brand-slate)]">
        {icon}
        {label}
      </div>
      <p className="mt-2 text-lg font-semibold text-[var(--brand-navy)]">{value}</p>
    </div>
  );
}

function panelHeading(
  readiness: AutopilotReadinessRecord | null,
  plan: AutopilotOutreachPlanRecord | null,
) {
  if (plan?.plan_status === "approved") {
    return "Your outreach plan is approved";
  }
  if (plan?.plan_status === "pending_approval" || plan?.plan_status === "drifted") {
    return "Review your outreach plan";
  }
  if (readiness?.activation_requested) {
    return "Pilot application started";
  }
  if (readiness?.ready) {
    return "Ready to start your pilot application";
  }
  return "Complete your request details";
}

function planStatusLabel(
  status: string | undefined,
  payment: AutopilotPaymentGateRecord | null,
) {
  if (status === "approved") {
    return "Approved";
  }
  if (status === "pending_approval") {
    return "Ready for review";
  }
  if (status === "drifted") {
    return "Review again";
  }
  if (status === "rejected") {
    return "Paused";
  }
  if (payment?.eligible_for_live_outreach) {
    return "Preparing plan";
  }
  return "Setup";
}

function planStatusClassName(status: string | undefined) {
  if (status === "approved") {
    return "inline-flex h-fit shrink-0 rounded-full border border-emerald-200 bg-emerald-50 px-3 py-1 text-xs font-semibold text-emerald-700";
  }
  if (status === "drifted" || status === "rejected") {
    return "inline-flex h-fit shrink-0 rounded-full border border-amber-200 bg-amber-50 px-3 py-1 text-xs font-semibold text-amber-700";
  }
  return "inline-flex h-fit shrink-0 rounded-full border border-sky-200 bg-sky-50 px-3 py-1 text-xs font-semibold text-sky-700";
}

function isApiErrorPayload(payload: unknown): payload is ApiErrorPayload {
  return Boolean(payload && typeof payload === "object" && "detail" in payload);
}

function checklistMoneyValue(
  readiness: AutopilotReadinessRecord | null,
  key: string,
) {
  const value = readiness?.checklist.find((item) => item.key === key)?.value;
  if (typeof value === "number") {
    return Number.isFinite(value) ? value : null;
  }
  if (typeof value === "string" && value.trim()) {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : null;
  }
  return null;
}

function formatMoney(value: number | null | undefined) {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "Not set";
  }
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 0,
  }).format(value);
}
