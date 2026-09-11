"use client";

import { useCallback, useEffect, useState } from "react";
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
  const [purchase, setPurchase] = useState<PurchaseStatus | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(false);

  const loadPurchase = useCallback(async () => {
    if (checkout !== "success") {
      return;
    }
    const packageId = searchParams.get("package");
    const attempt = packageId ? readCheckoutAttempt(packageId) : readLatestCheckoutAttempt();
    const purchaseId = purchase?.id ?? attempt?.purchaseId;
    if (!purchaseId) {
      setErrorMessage("We could not match this checkout return to a purchase. Your account was not changed here.");
      return;
    }

    setIsLoading(true);
    setErrorMessage(null);
    try {
      const response = await fetch(`/api/purchases/${purchaseId}`, { cache: "no-store" });
      const payload = (await response.json().catch(() => null)) as PurchaseStatus | { detail?: string } | null;
      if (!response.ok) {
        setErrorMessage((payload as { detail?: string } | null)?.detail ?? "Purchase status could not be loaded.");
        return;
      }
      const loadedPurchase = payload as PurchaseStatus;
      setPurchase(loadedPurchase);
      if (["paid", "refunded", "failed", "expired"].includes(loadedPurchase.status)) {
        clearLatestCheckoutAttempt(loadedPurchase.id);
      }
    } catch {
      setErrorMessage("Purchase status could not be loaded. Your card may still be processing; check again shortly.");
    } finally {
      setIsLoading(false);
    }
  }, [checkout, purchase?.id, searchParams]);

  useEffect(() => {
    if (checkout === "cancelled") {
      clearLatestCheckoutAttempt();
      return;
    }
    void loadPurchase();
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
