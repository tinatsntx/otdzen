"use client";

import type { FormEvent } from "react";
import { useMemo, useState } from "react";
import { CheckCircle2, Loader2, Send } from "lucide-react";
import { growthEvents, trackGrowthEvent } from "@/lib/growth-events";
import type { LaunchPricingPackage } from "@/lib/launch-pricing";
import type { LaunchInterestResponse } from "@/lib/types";
import { buttonClassName, StatusChip, Surface } from "@otdzen/ui";

const confirmationMessage =
  "Your application is recorded. No payment was collected. No subscription was started. We'll email you when checkout opens.";

type FoundingAccessFormProps = {
  packages: LaunchPricingPackage[];
};

export function FoundingAccessForm({ packages }: FoundingAccessFormProps) {
  const waitlistPackages = useMemo(
    () => packages.filter((pricingPackage) => pricingPackage.availability === "waitlist"),
    [packages],
  );
  const defaultPackageId = waitlistPackages[0]?.id ?? "";
  const [packageId, setPackageId] = useState(defaultPackageId);
  const [email, setEmail] = useState("");
  const [zipOrState, setZipOrState] = useState("");
  const [vehicleYearMakeModel, setVehicleYearMakeModel] = useState("");
  const [timing, setTiming] = useState("");
  const [website, setWebsite] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [result, setResult] = useState<LaunchInterestResponse | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  if (!waitlistPackages.length) {
    return null;
  }

  async function submitInterest(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    trackGrowthEvent(growthEvents.PACKAGE_INTEREST_START, {
      source_page: "homepage",
      location: "pricing",
      package_key: packageId,
    });
    setIsSubmitting(true);
    setResult(null);
    setErrorMessage(null);

    try {
      const response = await fetch("/api/launch-interest", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          email,
          package_id: packageId,
          zip_or_state: zipOrState,
          vehicle_year_make_model: vehicleYearMakeModel || null,
          timing: timing || null,
          source: "homepage-pricing",
          website,
        }),
      });
      const payload = (await response.json().catch(() => null)) as LaunchInterestResponse | { detail?: string } | null;
      if (!response.ok) {
        setErrorMessage((payload as { detail?: string } | null)?.detail ?? "Founding access request could not be recorded.");
        return;
      }
      setResult(payload as LaunchInterestResponse);
      trackGrowthEvent(growthEvents.PACKAGE_INTEREST_COMPLETED, {
        source_page: "homepage",
        location: "pricing",
        package_key: packageId,
      });
    } catch (error) {
      console.error(error);
      setErrorMessage("Founding access request could not be recorded.");
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <Surface id="founding-access" tone="muted" padding="lg" className="mt-8">
      <div className="grid gap-8 lg:grid-cols-[0.86fr_1.14fr]">
        <div>
          <StatusChip tone="info">Apply</StatusChip>
          <h3 className="mt-4 text-2xl font-semibold text-[var(--brand-navy)]">
            Apply for the $99 Texas pilot
          </h3>
          <p className="mt-4 text-sm leading-7 text-[var(--brand-slate)]">
            The packages listed here are not open for checkout yet. This form only records your application. Paid outreach stays off until qualified Texas legal review and operational acceptance are recorded.
          </p>
          <div className="mt-5 grid gap-2 text-sm leading-7 text-[var(--brand-slate)]">
            <p>No payment is collected.</p>
            <p>No subscription starts.</p>
            <p>No dealer outreach starts from this form.</p>
          </div>
        </div>

        <form className="grid gap-4" onSubmit={submitInterest}>
          <div className="grid gap-4 sm:grid-cols-2">
            <label className="grid gap-2 text-sm font-medium text-[var(--brand-navy)]">
              Package
              <select
                value={packageId}
                onChange={(event) => setPackageId(event.target.value)}
                className="min-h-12 rounded-[0.875rem] border border-[var(--border-soft)] bg-white px-4 text-sm text-[var(--brand-navy)] outline-none transition focus:border-[var(--brand-teal)] focus:ring-2 focus:ring-[rgba(18,181,203,0.18)]"
              >
                {waitlistPackages.map((pricingPackage) => (
                  <option key={pricingPackage.id} value={pricingPackage.id}>
                    {pricingPackage.name}
                  </option>
                ))}
              </select>
            </label>
            <label className="grid gap-2 text-sm font-medium text-[var(--brand-navy)]">
              Email
              <input
                type="email"
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                required
                autoComplete="email"
                placeholder="you@example.com"
                className="min-h-12 rounded-[0.875rem] border border-[var(--border-soft)] bg-white px-4 text-sm text-[var(--brand-navy)] outline-none transition placeholder:text-[color:rgba(99,114,139,0.62)] focus:border-[var(--brand-teal)] focus:ring-2 focus:ring-[rgba(18,181,203,0.18)]"
              />
            </label>
          </div>

          <div className="grid gap-4 sm:grid-cols-2">
            <label className="grid gap-2 text-sm font-medium text-[var(--brand-navy)]">
              ZIP or state
              <input
                value={zipOrState}
                onChange={(event) => setZipOrState(event.target.value)}
                required
                autoComplete="postal-code"
                placeholder="75201 or TX"
                className="min-h-12 rounded-[0.875rem] border border-[var(--border-soft)] bg-white px-4 text-sm text-[var(--brand-navy)] outline-none transition placeholder:text-[color:rgba(99,114,139,0.62)] focus:border-[var(--brand-teal)] focus:ring-2 focus:ring-[rgba(18,181,203,0.18)]"
              />
            </label>
            <label className="grid gap-2 text-sm font-medium text-[var(--brand-navy)]">
              Timing
              <input
                value={timing}
                onChange={(event) => setTiming(event.target.value)}
                placeholder="This month, 60 days, browsing"
                className="min-h-12 rounded-[0.875rem] border border-[var(--border-soft)] bg-white px-4 text-sm text-[var(--brand-navy)] outline-none transition placeholder:text-[color:rgba(99,114,139,0.62)] focus:border-[var(--brand-teal)] focus:ring-2 focus:ring-[rgba(18,181,203,0.18)]"
              />
            </label>
          </div>

          <label className="grid gap-2 text-sm font-medium text-[var(--brand-navy)]">
            Vehicle
            <input
              value={vehicleYearMakeModel}
              onChange={(event) => setVehicleYearMakeModel(event.target.value)}
              placeholder="2026 Toyota Camry XSE"
              className="min-h-12 rounded-[0.875rem] border border-[var(--border-soft)] bg-white px-4 text-sm text-[var(--brand-navy)] outline-none transition placeholder:text-[color:rgba(99,114,139,0.62)] focus:border-[var(--brand-teal)] focus:ring-2 focus:ring-[rgba(18,181,203,0.18)]"
            />
          </label>

          <div className="hidden" aria-hidden="true">
            <label>
              Website
              <input
                tabIndex={-1}
                autoComplete="off"
                value={website}
                onChange={(event) => setWebsite(event.target.value)}
              />
            </label>
          </div>

          <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
            <button
              type="submit"
              disabled={isSubmitting}
              className={buttonClassName({ tone: "primary", size: "lg" })}
            >
              {isSubmitting ? <Loader2 className="h-4 w-4 animate-spin" /> : <Send className="h-4 w-4" />}
              Request founding access
            </button>
            <p className="text-xs leading-6 text-[var(--brand-slate)]">
              Buyer-paid, dealer-independent package interest only.
            </p>
          </div>

          <div aria-live="polite">
            {result ? (
              <div className="rounded-[0.875rem] border border-[rgba(18,181,203,0.28)] bg-white px-4 py-3 text-sm leading-7 text-[var(--brand-slate)]">
                <div className="flex items-start gap-2 font-medium text-[var(--brand-navy)]">
                  <CheckCircle2 className="mt-1 h-4 w-4 shrink-0 text-[var(--brand-teal)]" />
                  <p>{confirmationMessage}</p>
                </div>
              </div>
            ) : null}
            {errorMessage ? (
              <p
                role="alert"
                className="rounded-[0.875rem] border border-red-200 bg-red-50 px-4 py-3 text-sm leading-7 text-red-700"
              >
                {errorMessage}
              </p>
            ) : null}
          </div>
        </form>
      </div>
    </Surface>
  );
}
