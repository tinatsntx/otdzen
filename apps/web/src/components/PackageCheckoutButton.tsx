"use client";

import { useState } from "react";
import { Loader2 } from "lucide-react";
import { useRouter } from "next/navigation";
import type { LaunchPricingPackage } from "@/lib/launch-pricing";
import { buttonClassName, ButtonLink } from "@otdzen/ui";

const GENERIC_CHECKOUT_PACKAGE_IDS = new Set(["deal_check_pass", "closing_shield_only"]);
const CHECKOUT_ATTEMPT_STORAGE_PREFIX = "otdzen.package-checkout.attempt.";
const LATEST_CHECKOUT_PACKAGE_STORAGE_KEY = "otdzen.package-checkout.latest-package";

type CheckoutSessionResponse = {
  purchase: {
    id: number;
  };
  checkout_url: string | null;
  checkout_available: boolean;
};

type StoredCheckoutAttempt = {
  idempotencyKey: string;
  purchaseId?: number;
};

type PackageCheckoutButtonProps = {
  pricingPackage: LaunchPricingPackage;
  tone?: "primary" | "secondary";
  size?: "sm" | "md" | "lg";
  fullWidth?: boolean;
};

export function PackageCheckoutButton({
  pricingPackage,
  tone = pricingPackage.is_primary ? "primary" : "secondary",
  size = "md",
  fullWidth = false,
}: PackageCheckoutButtonProps) {
  const router = useRouter();
  const [isStarting, setIsStarting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  if (!GENERIC_CHECKOUT_PACKAGE_IDS.has(pricingPackage.id)) {
    return (
      <ButtonLink href={pricingPackage.href} tone={tone} size={size} fullWidth={fullWidth}>
        {pricingPackage.cta_label}
      </ButtonLink>
    );
  }

  async function startCheckout() {
    setIsStarting(true);
    setErrorMessage(null);
    const attempt = readOrCreateCheckoutAttempt(pricingPackage.id);

    try {
      const response = await fetch("/api/checkout-sessions", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          package_id: pricingPackage.id,
          idempotency_key: attempt.idempotencyKey,
        }),
      });
      const payload = (await response.json().catch(() => null)) as
        | CheckoutSessionResponse
        | { detail?: string }
        | null;

      if (response.status === 401) {
        router.push(`/auth?mode=create&next=${encodeURIComponent("/app/account")}`);
        return;
      }

      if (!response.ok) {
        setErrorMessage(checkoutErrorMessage(response.status, payload as { detail?: string } | null));
        return;
      }

      const checkout = payload as CheckoutSessionResponse;
      if (!checkout.checkout_available || !checkout.checkout_url) {
        setErrorMessage("Checkout is not available right now. Your card has not been charged.");
        return;
      }
      if (!isSafeStripeCheckoutUrl(checkout.checkout_url)) {
        setErrorMessage("Checkout returned an invalid payment link. Your card has not been charged.");
        return;
      }

      writeCheckoutAttempt(pricingPackage.id, {
        ...attempt,
        purchaseId: checkout.purchase.id,
      });
      window.location.assign(checkout.checkout_url);
    } catch {
      setErrorMessage("Checkout could not be reached. Your card has not been charged. Please try again.");
    } finally {
      setIsStarting(false);
    }
  }

  return (
    <div className={fullWidth ? "w-full" : undefined}>
      <button
        type="button"
        disabled={isStarting}
        onClick={startCheckout}
        className={buttonClassName({ tone, size, fullWidth })}
      >
        {isStarting ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
        {isStarting ? "Opening checkout…" : pricingPackage.cta_label}
      </button>
      {errorMessage ? (
        <p role="alert" className="mt-3 text-sm leading-6 text-red-700">
          {errorMessage}
        </p>
      ) : null}
    </div>
  );
}

function checkoutErrorMessage(status: number, payload: { detail?: string } | null): string {
  const detail = payload?.detail?.trim();
  if (status === 503) {
    return "Checkout is not available right now. Your card has not been charged.";
  }
  if (detail) {
    return `Checkout could not start: ${detail}`;
  }
  return "Checkout could not start. Your card has not been charged. Please try again.";
}

function isSafeStripeCheckoutUrl(value: string): boolean {
  try {
    const url = new URL(value);
    return url.protocol === "https:" && (url.hostname === "checkout.stripe.com" || url.hostname.endsWith(".stripe.com"));
  } catch {
    return false;
  }
}

function readOrCreateCheckoutAttempt(packageId: string): StoredCheckoutAttempt {
  const stored = readCheckoutAttempt(packageId);
  if (stored) {
    return stored;
  }
  const attempt = { idempotencyKey: createIdempotencyKey() };
  writeCheckoutAttempt(packageId, attempt);
  return attempt;
}

export function readCheckoutAttempt(packageId: string): StoredCheckoutAttempt | null {
  try {
    const raw = window.sessionStorage.getItem(`${CHECKOUT_ATTEMPT_STORAGE_PREFIX}${packageId}`);
    if (!raw) {
      return null;
    }
    const parsed = JSON.parse(raw) as Partial<StoredCheckoutAttempt>;
    if (typeof parsed.idempotencyKey !== "string" || parsed.idempotencyKey.length < 8) {
      return null;
    }
    return {
      idempotencyKey: parsed.idempotencyKey,
      purchaseId: typeof parsed.purchaseId === "number" ? parsed.purchaseId : undefined,
    };
  } catch {
    return null;
  }
}

function writeCheckoutAttempt(packageId: string, attempt: StoredCheckoutAttempt) {
  try {
    window.sessionStorage.setItem(`${CHECKOUT_ATTEMPT_STORAGE_PREFIX}${packageId}`, JSON.stringify(attempt));
    window.sessionStorage.setItem(LATEST_CHECKOUT_PACKAGE_STORAGE_KEY, packageId);
  } catch {
    // Session storage is a convenience for retries and the return status only.
  }
}

export function readLatestCheckoutAttempt(): StoredCheckoutAttempt | null {
  try {
    const packageId = readLatestCheckoutPackageId();
    return packageId ? readCheckoutAttempt(packageId) : null;
  } catch {
    return null;
  }
}

export function readLatestCheckoutPackageId(): string | null {
  try {
    return window.sessionStorage.getItem(LATEST_CHECKOUT_PACKAGE_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function clearLatestCheckoutAttempt(expectedPurchaseId?: number) {
  try {
    const packageId = readLatestCheckoutPackageId();
    if (!packageId) {
      return;
    }
    const attempt = readCheckoutAttempt(packageId);
    if (expectedPurchaseId !== undefined && attempt?.purchaseId !== expectedPurchaseId) {
      return;
    }
    window.sessionStorage.removeItem(`${CHECKOUT_ATTEMPT_STORAGE_PREFIX}${packageId}`);
    window.sessionStorage.removeItem(LATEST_CHECKOUT_PACKAGE_STORAGE_KEY);
  } catch {
    // A stale client-side attempt must never prevent a checkout retry.
  }
}

function createIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return `package-checkout-${crypto.randomUUID()}`;
  }
  return `package-checkout-${Date.now()}-${Math.random().toString(36).slice(2)}`;
}
