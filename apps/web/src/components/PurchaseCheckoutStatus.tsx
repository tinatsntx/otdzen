"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import {
  clearLatestCheckoutAttempt,
  readCheckoutAttempt,
  readLatestCheckoutAttempt,
} from "@/components/PackageCheckoutButton";

type PurchaseStatus = {
  id: number;
  package_id: string;
  status: string;
  entitlement_status: string;
};

export function PurchaseCheckoutStatus() {
  const searchParams = useSearchParams();
  const checkout = searchParams.get("checkout");
  const sessionId = searchParams.get("session_id");
  const packageId = searchParams.get("package");
  return (
    <CheckoutReturn
      key={JSON.stringify([checkout, sessionId, packageId])}
      checkout={checkout}
      sessionId={sessionId}
      packageId={packageId}
    />
  );
}

function CheckoutReturn({ checkout, sessionId, packageId }: {
  checkout: string | null;
  sessionId: string | null;
  packageId: string | null;
}) {
  const [purchase, setPurchase] = useState<PurchaseStatus | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const purchaseIdRef = useRef<number | undefined>(undefined);
  const requestSequence = useRef(0);

  const loadPurchase = useCallback(async () => {
    if (checkout !== "success") {
      return;
    }
    // Use storage only for legacy returns without a session ID. A failed explicit
    // session lookup must never silently display a different stored purchase.
    const attempt = sessionId === null
      ? (packageId ? readCheckoutAttempt(packageId) : readLatestCheckoutAttempt())
      : null;
    const purchaseId = purchaseIdRef.current ?? attempt?.purchaseId;
    if (sessionId === null && !purchaseId) {
      setErrorMessage("We could not match this checkout return to a purchase. Your account was not changed here.");
      return;
    }

    const sequence = ++requestSequence.current;
    setIsLoading(true);
    setErrorMessage(null);
    setPurchase(null);
    try {
      const response = sessionId !== null
        ? await fetch(`/api/checkout-sessions/purchase?session_id=${encodeURIComponent(sessionId)}`, { cache: "no-store" })
        : await fetch(`/api/purchases/${purchaseId}`, { cache: "no-store" });
      const payload = (await response.json().catch(() => null)) as PurchaseStatus | { detail?: string } | null;
      if (sequence !== requestSequence.current) return;
      if (!response.ok) {
        setErrorMessage(response.status === 401
          ? "Sign in with the account used at checkout, then check this return again."
          : response.status === 404 || response.status === 422
            ? "We could not find this checkout in your account. Check the account used at checkout or contact support before paying again."
            : "Purchase status could not be loaded. Check again shortly before starting another checkout.");
        return;
      }
      const loadedPurchase = payload as PurchaseStatus;
      if (!loadedPurchase || !Number.isInteger(loadedPurchase.id) || typeof loadedPurchase.status !== "string") {
        setErrorMessage("Purchase status could not be loaded. Please check again shortly.");
        return;
      }
      purchaseIdRef.current = loadedPurchase.id;
      setPurchase(loadedPurchase);
      if (["paid", "refunded", "failed", "expired"].includes(loadedPurchase.status)) {
        clearLatestCheckoutAttempt(loadedPurchase.id);
      }
    } catch {
      if (sequence !== requestSequence.current) return;
      setErrorMessage("Purchase status could not be loaded. Your card may still be processing; check again shortly.");
    } finally {
      if (sequence === requestSequence.current) setIsLoading(false);
    }
  }, [checkout, sessionId, packageId]);

  useEffect(() => {
    if (checkout === "cancelled") {
      clearLatestCheckoutAttempt();
      return;
    }
    void loadPurchase();
    return () => { requestSequence.current += 1; };
  }, [checkout, loadPurchase]);

  if (checkout !== "success" && checkout !== "cancelled") {
    return null;
  }

  return (
    <section aria-live="polite" className="rounded-[1.15rem] border border-[rgba(18,181,203,0.26)] bg-[var(--surface-ice-soft)] px-5 py-4">
      <p className="text-sm font-semibold text-[var(--brand-navy)]">
        {checkout === "cancelled" ? "Checkout canceled" : "Checkout return received"}
      </p>
      <p className="mt-2 text-sm leading-7 text-[var(--brand-slate)]">
        {checkout === "cancelled"
          ? "No purchase was completed from this return. You can start again when you are ready."
          : purchase
            ? purchaseSummary(purchase)
            : "We are confirming your payment status. This can take a moment after checkout."}
      </p>
      {errorMessage ? <p role="alert" className="mt-3 text-sm leading-6 text-red-700">{errorMessage}</p> : null}
      {purchase?.status === "paid" && ["active", "available"].includes(purchase.entitlement_status) ? (
        <a href="/app" className="mt-3 block text-sm font-semibold text-[var(--brand-teal)] hover:text-[var(--brand-navy)]">
          Continue to your workspace
        </a>
      ) : null}
      {checkout === "success" ? (
        <button
          type="button"
          onClick={() => void loadPurchase()}
          disabled={isLoading}
          className="mt-3 text-sm font-semibold text-[var(--brand-teal)] hover:text-[var(--brand-navy)] disabled:opacity-60"
        >
          {isLoading ? "Checking payment status…" : "Check payment status"}
        </button>
      ) : null}
    </section>
  );
}

function purchaseSummary(purchase: PurchaseStatus): string {
  if (purchase.status === "paid" && ["active", "available"].includes(purchase.entitlement_status)) {
    return "Payment confirmed. Your package entitlement is now available in your account.";
  }
  if (purchase.status === "refunded") {
    return "This purchase was refunded and its entitlement is no longer active.";
  }
  if (["failed", "expired"].includes(purchase.status)) {
    return "This checkout did not complete. No entitlement was activated.";
  }
  return "Your payment is still being confirmed. Refresh this status shortly before starting the paid feature.";
}
