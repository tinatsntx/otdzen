"use client";

import type { FormEvent } from "react";
import { useEffect, useMemo, useState } from "react";
import { Calculator, Upload } from "lucide-react";
import { MarketingTrackedLink } from "@/components/marketing/MarketingTrackedLink";
import { growthEvents, trackGrowthEvent } from "@/lib/growth-events";
import { buttonClassName, Surface } from "@otdzen/ui";

const calculatorFields = [
  {
    key: "salePrice",
    label: "Sale price",
    helper: "The written selling price before taxes and fees.",
  },
  {
    key: "dealerAddons",
    label: "Dealer add-ons",
    helper: "Protection package, accessories, tint, nitrogen, or similar products.",
  },
  {
    key: "docFee",
    label: "Doc fee",
    helper: "Dealer documentation or processing fee.",
  },
  {
    key: "taxesEstimate",
    label: "Taxes estimate",
    helper: "Use the dealer quote or your best state/local estimate.",
  },
  {
    key: "titleRegistrationEstimate",
    label: "Title/registration estimate",
    helper: "Title, registration, plates, and government filing estimates.",
  },
  {
    key: "rebatesIncentives",
    label: "Rebates/incentives",
    helper: "Enter rebates as a positive number; the calculator subtracts them.",
  },
  {
    key: "otherFees",
    label: "Other fees",
    helper: "Any other itemized fee on the written quote.",
  },
] as const;

type CalculatorFieldKey = (typeof calculatorFields)[number]["key"];
type CalculatorValues = Record<CalculatorFieldKey, number>;

const initialValues: CalculatorValues = {
  salePrice: 38_740,
  dealerAddons: 1_294,
  docFee: 699,
  taxesEstimate: 2_130,
  titleRegistrationEstimate: 391,
  rebatesIncentives: 750,
  otherFees: 0,
};

const clarificationChecklist = [
  "Ask whether every dealer-installed product is optional or required.",
  "Confirm whether rebates require dealer financing, a specific lender, or eligibility proof.",
  "Ask for tax, title, and registration to be itemized instead of bundled.",
  "Request a written itemized OTD total for the exact vehicle before visiting.",
];

export function OtdCalculator() {
  const [values, setValues] = useState<CalculatorValues>(initialValues);
  const totals = useMemo(() => calculateOtd(values), [values]);

  useEffect(() => {
    trackGrowthEvent(growthEvents.OTD_CALCULATOR_VIEW, {
      route: "/out-the-door-price-calculator",
      source_section: "calculator",
    });
  }, []);

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    trackGrowthEvent(growthEvents.OTD_CALCULATOR_CALCULATE, {
      route: "/out-the-door-price-calculator",
      source_section: "calculator",
    });
  };

  const updateValue = (key: CalculatorFieldKey, rawValue: string) => {
    const nextValue = Number(rawValue);
    setValues((current) => ({
      ...current,
      [key]: Number.isFinite(nextValue) ? Math.max(nextValue, 0) : 0,
    }));
  };

  return (
    <Surface tone="default" padding="lg" className="grid gap-8 lg:grid-cols-[1.02fr_0.98fr]">
      <form onSubmit={handleSubmit} className="space-y-5">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-[var(--brand-teal)]">
            Estimate builder
          </p>
          <h2 className="mt-3 text-2xl font-semibold text-[var(--brand-navy)]">
            Build the OTD number from the written lines.
          </h2>
          <p className="mt-3 text-sm leading-7 text-[var(--brand-slate)]">
            The math stays local in your browser. Upload the actual dealer quote when you want fee
            flags, conditions, and a cleaner breakdown.
          </p>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          {calculatorFields.map((field) => (
            <label key={field.key} className="block rounded-[1.1rem] border border-[var(--border-soft)] bg-white px-4 py-3">
              <span className="text-sm font-semibold text-[var(--brand-navy)]">{field.label}</span>
              <span className="mt-1 block text-xs leading-5 text-[var(--brand-slate)]">{field.helper}</span>
              <span className="mt-3 flex min-h-11 items-center rounded-[0.9rem] border border-[var(--border-soft)] bg-[var(--surface-ice)] px-3 focus-within:border-[var(--brand-teal)]">
                <span className="mr-2 text-sm font-semibold text-[var(--brand-slate)]">$</span>
                <input
                  type="number"
                  min="0"
                  step="1"
                  inputMode="decimal"
                  value={values[field.key]}
                  onChange={(event) => updateValue(field.key, event.target.value)}
                  className="w-full bg-transparent py-2 text-sm font-semibold text-[var(--brand-navy)] outline-none"
                  aria-label={field.label}
                />
              </span>
            </label>
          ))}
        </div>

        <div className="flex flex-wrap gap-3">
          <button type="submit" className={buttonClassName({ size: "lg" })}>
            <Calculator className="h-4 w-4" />
            Update estimate
          </button>
          <MarketingTrackedLink
            href="/audit"
            eventName={growthEvents.OTD_CALCULATOR_UPLOAD_CLICK}
            eventProperties={{
              route: "/out-the-door-price-calculator",
              cta_label: "Upload quote for clean OTD scan",
              source_section: "calculator",
            }}
            tone="secondary"
            size="lg"
          >
            <Upload className="h-4 w-4" />
            Upload quote for clean OTD scan
          </MarketingTrackedLink>
        </div>
      </form>

      <div className="space-y-5" aria-live="polite">
        <div className="rounded-[1.35rem] bg-[var(--brand-navy)] p-6 text-white shadow-[0_24px_60px_rgba(12,21,48,0.18)]">
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-white/70">
            Estimated OTD
          </p>
          <p className="mt-3 text-5xl font-semibold leading-none">{formatMoney(totals.estimatedOtd)}</p>
          <p className="mt-4 text-sm leading-7 text-white/76">
            Sale price + add-ons + doc fee + taxes + title/registration + other fees - rebates.
          </p>
        </div>

        <div className="grid gap-4 sm:grid-cols-2">
          <div className="rounded-[1.1rem] border border-[var(--border-soft)] bg-[var(--surface-ice)] p-4">
            <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--brand-slate)]">
              Dealer-controlled fees subtotal
            </p>
            <p className="mt-2 text-2xl font-semibold text-[var(--brand-navy)]">
              {formatMoney(totals.dealerControlledFees)}
            </p>
          </div>
          <div className="rounded-[1.1rem] border border-[rgba(18,181,203,0.2)] bg-[rgba(18,181,203,0.08)] p-4">
            <p className="text-xs font-semibold uppercase tracking-[0.16em] text-[var(--brand-slate)]">
              Rebates subtracted
            </p>
            <p className="mt-2 text-2xl font-semibold text-[var(--brand-navy)]">
              {formatMoney(values.rebatesIncentives)}
            </p>
          </div>
        </div>

        <Surface tone="muted" padding="md">
          <h2 className="text-lg font-semibold text-[var(--brand-navy)]">
            Conditions and clarifications checklist
          </h2>
          <ul className="mt-4 space-y-3 text-sm leading-7 text-[var(--brand-slate)]">
            {clarificationChecklist.map((item) => (
              <li key={item} className="flex gap-3">
                <span className="mt-2 h-2 w-2 shrink-0 rounded-full bg-[var(--brand-teal)]" />
                <span>{item}</span>
              </li>
            ))}
          </ul>
        </Surface>
      </div>
    </Surface>
  );
}

function calculateOtd(values: CalculatorValues) {
  const dealerControlledFees = values.dealerAddons + values.docFee + values.otherFees;
  const estimatedOtd =
    values.salePrice +
    dealerControlledFees +
    values.taxesEstimate +
    values.titleRegistrationEstimate -
    values.rebatesIncentives;

  return {
    dealerControlledFees,
    estimatedOtd,
  };
}

function formatMoney(value: number) {
  return new Intl.NumberFormat("en-US", {
    currency: "USD",
    maximumFractionDigits: 0,
    style: "currency",
  }).format(value);
}
